"""Tests the agent against hand-written gold SQL.

    python evaluate.py                      # all 41 tests (30 examples + 11 hold-out)
    python evaluate.py --set holdout        # one set: examples | holdout
    python evaluate.py --only h04,h06       # selected tests
    python evaluate.py --resume             # skip tests that already passed in the last run
    python evaluate.py --gold-only          # no Gemini: only checks that every gold query runs

Results: testing/results/agent_test_results.csv and testing/results/test_report.md.

How a data test passes: the agent's query runs and returns the same numbers as the gold query.
Column names, column order, extra columns and row order do not matter. Numbers may differ by rounding (0.1).
Three more cases also count as the same answer, because they answer the question in the same way:
  - "which X has the most": gold returns 1 row, the agent returns a ranked list whose first row is that row;
  - the agent returns the first rows of the gold ranking (e.g. LIMIT 1 instead of the full ranking);
  - rows tied with the last gold row (equal value at the LIMIT boundary) may be swapped.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
import time
from pathlib import Path

import pandas as pd

import agent

BASE = Path(__file__).resolve().parent
OUT = BASE / "testing" / "results"
SETS = {"examples": BASE / "rag/sql_examples.json", "holdout": BASE / "testing/holdout_questions.json"}


# ---------------------------------------------------------------- comparing results
def _norm(v):
    if v is None or (isinstance(v, float) and math.isnan(v)) or str(v) in ("<NA>", "NaT", "nan", "None"):
        return None
    if hasattr(v, "item"):
        v = v.item()
    if isinstance(v, bool):
        return float(v)
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    try:
        return float(s)
    except ValueError:
        pass
    s = re.sub(r"^(\d+) days? ", "", s)                    # MySQL TIME as timedelta
    s = re.sub(r"^0(\d:\d\d:\d\d)$", r"\1", s)             # 08:01:02 -> 8:01:02
    return s.upper()


def _eq(a, b) -> bool:
    if isinstance(a, float) and isinstance(b, float):
        return abs(a - b) <= 0.11 + abs(b) * 1e-9
    return a == b


def _rows(df: pd.DataFrame) -> list[tuple]:
    return [tuple(_norm(v) for v in r) for r in df.itertuples(index=False)]


def _col(df, i):
    return [_norm(v) for v in df.iloc[:, i].tolist()]


def _overlap(gold_vals, agent_vals) -> float:
    if not gold_vals:
        return 1.0
    pool = list(agent_vals)
    hit = 0
    for g in gold_vals:
        for j, a in enumerate(pool):
            if _eq(g, a):
                hit += 1
                pool.pop(j)
                break
    return hit / len(gold_vals)


_LABEL_COLS: set = set()


def _map_columns(gold: pd.DataFrame, ag: pd.DataFrame) -> list[int] | None:
    """For every gold column, the agent column with the same values (each agent column used once)."""
    n = min(len(gold), len(ag))
    used, mapping = set(), []
    for gi in range(gold.shape[1]):
        gv = _col(gold, gi)[:n] if len(gold) > len(ag) else _col(gold, gi)
        best, best_score = None, 0.0
        for ai in range(ag.shape[1]):
            if ai in used:
                continue
            score = _overlap(gv, _col(ag, ai))
            if score > best_score + 1e-9:
                best, best_score = ai, score
        if best is None or best_score < 0.5:
            mapping.append(None)                # matched later as a label column, or the test fails
            continue
        used.add(best)
        mapping.append(best)
    # A text column of group labels the query invented itself ('weekend'/'weekday', 'days 1-15'...) may be
    # worded differently by the agent. It is accepted when the agent has an unused text column with the
    # same number of distinct values and every numeric gold column was matched.
    for gi, ai in enumerate(mapping):
        if ai is not None:
            continue
        gv = _col(gold, gi)
        if any(isinstance(v, float) for v in gv if v is not None) or len(gold) > 12:
            return None
        cand = [j for j in range(ag.shape[1]) if j not in used
                and all(not isinstance(v, float) for v in _col(ag, j) if v is not None)
                and len(set(_col(ag, j))) == len(set(gv))]
        if not cand:
            return None
        used.add(cand[0])
        mapping[gi] = cand[0]
        _LABEL_COLS.add(gi)
    return mapping


def _same_multiset(a: list[tuple], b: list[tuple]) -> bool:
    if len(a) != len(b):
        return False
    pool = list(b)
    for r in a:
        for j, s in enumerate(pool):
            if all(_eq(x, y) for x, y in zip(r, s)):
                pool.pop(j)
                break
        else:
            return False
    return True


def _in(row, rows) -> bool:
    return any(all(_eq(x, y) for x, y in zip(row, s)) for s in rows)


def same_answer(ag: pd.DataFrame, gold: pd.DataFrame, gold_sql: str = "") -> tuple[bool, str]:
    if ag is None:
        return False, "no result"
    if gold.empty:
        return ag.empty, "gold is empty"
    if ag.empty:
        return False, "agent returned no rows"
    _LABEL_COLS.clear()
    mapping = _map_columns(gold, ag)
    if mapping is None:
        return False, "the agent's columns do not contain the gold values"
    keep = [i for i in range(len(mapping)) if i not in _LABEL_COLS]
    proj = ag.iloc[:, [mapping[i] for i in keep]]
    g, a = _rows(gold.iloc[:, keep]), _rows(proj)
    if _same_multiset(a, g):
        return True, "same result"
    if len(g) == 1 and len(a) > 1 and all(_eq(x, y) for x, y in zip(a[0], g[0])):
        return True, "gold row is the first row of the agent's ranking"
    if len(a) < len(g) and all(all(_eq(x, y) for x, y in zip(r, s)) for r, s in zip(a, g[:len(a)])):
        return True, "agent returned the top rows of the gold ranking"
    if len(a) > len(g) and re.search(r"ORDER BY", gold_sql, re.I) and _same_multiset(a[:len(g)], g):
        return True, "agent returned a longer ranking that starts with the gold rows"
    # ties at the LIMIT boundary: run the gold query without its limit and allow swapping equal rows
    m = re.search(r"LIMIT\s+(\d+)\s*$", gold_sql.strip(), re.I)
    if m and len(a) == len(g):
        wide = agent.run_sql(re.sub(r"LIMIT\s+\d+\s*$", f"LIMIT {int(m.group(1)) + 200}", gold_sql.strip(), flags=re.I))
        w = _rows(wide)
        last = g[-1]
        missing = [r for r in g if not _in(r, a)]
        extra = [r for r in a if not _in(r, g)]
        nums = [i for i, v in enumerate(last) if isinstance(v, float)]
        if nums and all(_in(r, w) for r in extra) and all(_eq(r[nums[-1]], last[nums[-1]]) for r in missing + extra):
            return True, "same result (rows tied at the limit swapped)"
    return False, "different numbers"


# ---------------------------------------------------------------- runner
def load(sets, only):
    tests = []
    for name in sets:
        for t in json.load(open(SETS[name], encoding="utf-8")):
            t = dict(t, set=name)
            if not only or t["id"] in only:
                tests.append(t)
    return tests


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", default="all", choices=["all", *SETS])
    ap.add_argument("--only", default="")
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--gold-only", action="store_true")
    ap.add_argument("--delay", type=float, default=4.0, help="seconds between tests (Gemini free tier: about 15 requests a minute)")
    args = ap.parse_args()
    sets = list(SETS) if args.set == "all" else [args.set]
    only = {x.strip() for x in args.only.split(",") if x.strip()}
    tests = load(sets, only)
    OUT.mkdir(parents=True, exist_ok=True)
    csv = OUT / ("gold_check.csv" if args.gold_only else "agent_test_results.csv")

    done = {}
    if args.resume and csv.exists():
        prev = pd.read_csv(csv, dtype=str, keep_default_na=False)
        # keep passed tests; answers that came from the offline example (no Gemini) are run again
        done = {r["id"]: r.to_dict() for _, r in prev.iterrows()
                if r["correct"] == "True" and r.get("model")}

    if not args.gold_only and not agent.GEMINI_KEY:
        sys.exit("GEMINI_API_KEY is not set (.env). Use --gold-only to check the gold queries without Gemini.")
    print(f"Backend: {agent.DB_BACKEND}. Tests: {len(tests)}" + ("" if args.gold_only else f", model: {agent.GEMINI_MODEL}"))

    rows = []
    for i, t in enumerate(tests, 1):
        if t["id"] in done:
            rows.append(done[t["id"]])
            continue
        r = {"set": t["set"], "id": t["id"], "business_problem": t.get("business_problem", ""), "question": t["question"]}
        try:
            gold = agent.run_sql(t["sql"])
            if args.gold_only:
                ok, why = (not gold.empty), f"{len(gold)} rows"
                r.update(correct=ok, reason=why)
            else:
                a = agent.ask(t["question"], explain=False)
                if a.df is None:
                    ok, why = False, a.error or a.message or f"kind={a.kind}"
                else:
                    ok, why = same_answer(a.df, gold, t["sql"])
                r.update(correct=ok, reason=why, agent_kind=a.kind, agent_sql=a.sql, gold_sql=t["sql"],
                         error=a.error, seconds=round(a.seconds, 1), model=a.model, mode=a.mode)
        except Exception as e:
            r.update(correct=False, reason=f"test crashed: {e}")
        rows.append(r)
        print(f"[{i}/{len(tests)}] {'PASS' if r['correct'] else 'FAIL'} {t['id']}: {r['reason'][:100]}", flush=True)
        pd.DataFrame(rows).to_csv(csv, index=False)
        if not args.gold_only:
            time.sleep(args.delay)

    df = pd.DataFrame(rows)
    df["correct"] = df["correct"].astype(str) == "True"
    df.to_csv(csv, index=False)
    report(df, args.gold_only)


def report(df: pd.DataFrame, gold_only: bool):
    by_set = df.groupby("set")["correct"].agg(["sum", "count"])
    lines = ["# Test report", "", f"Run: {time.strftime('%Y-%m-%d %H:%M')}, backend {agent.DB_BACKEND}"
             + ("" if gold_only else f", model {agent.GEMINI_MODEL}"), "",
             "| Set | Passed | Total |", "|---|---|---|"]
    for s, r in by_set.iterrows():
        lines.append(f"| {s} | {int(r['sum'])} | {int(r['count'])} |")
    lines.append(f"| **all** | **{int(df['correct'].sum())}** | **{len(df)}** |")
    if "model" in df.columns:
        used = df["model"].fillna("").replace("", "no Gemini answer (offline fallback)").value_counts()
        lines += ["", "Models that answered: " + ", ".join(f"{m} ({n})" for m, n in used.items())]
        off = df[df["model"].fillna("").eq("") & df["correct"]]
        if len(off):
            lines += ["", f"Not really tested: {len(off)} passed tests were answered without Gemini (offline copy of a "
                      "verified example, e.g. daily quota used up). Run them again with `--resume`: "
                      + ", ".join(off["id"])]
    bp = df[df["business_problem"].astype(str).str.startswith("BP")]
    if len(bp):
        lines += ["", "| Business problem | Passed | Total |", "|---|---|---|"]
        g = bp.groupby("business_problem")["correct"].agg(["sum", "count"])
        for k in sorted(g.index, key=lambda x: int(x[2:])):
            lines.append(f"| {k} | {int(g.loc[k, 'sum'])} | {int(g.loc[k, 'count'])} |")
    bad = df[~df["correct"]]
    lines += ["", f"## Failed tests: {len(bad)}", ""]
    for _, r in bad.iterrows():
        lines.append(f"- **{r['id']}** {r['question']} - {r.get('reason', '')}")
    (OUT / ("gold_check.md" if gold_only else "test_report.md")).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[:12 + len(by_set)]))


if __name__ == "__main__":
    main()
