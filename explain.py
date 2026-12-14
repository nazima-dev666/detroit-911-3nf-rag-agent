"""Plain-language SQL explanation and a short answer without the LLM (fallback when Gemini is not available)."""
from __future__ import annotations

import re

import pandas as pd

TABLE_NAMES = {
    "emergency_calls": "calls",
    "dispatch_shifts": "date and hour",
    "locations": "places and precinct areas",
    "incident_addresses": "addresses",
    "call_types": "call types",
    "call_dispositions": "call outcomes",
    "responding_units": "police units",
    "response_metrics": "response times",
}

COLUMN_LABELS = {
    "calls": "Calls", "call_hour": "Hour", "call_date": "Date", "month": "Month",
    "day_of_week": "Day of week", "precinct_sca": "Precinct area", "category": "Call type",
    "priority_level": "Priority level", "priority": "Priority", "agency": "Agency",
    "incident_address": "Address", "unit_code": "Unit", "primary_agency": "Agency", "disposition": "Outcome",
    "avg_response_min": "Avg response, min", "avg_total_response_min": "Avg total response, min",
    "avg_intake_min": "Avg call intake, min", "avg_dispatch_min": "Avg wait for a car, min",
    "avg_travel_min": "Avg travel, min", "avg_on_scene_min": "Avg time on scene, min",
    "slow_priority1_calls": "Priority 1 calls > 30 min", "pct_of_all_calls": "Share of all calls, %",
    "pct_calls": "Share of calls, %", "pct_officer_initiated": "Officer-initiated, %",
    "arrests": "Arrests", "calls_handled": "Calls handled", "calls_with_outcome": "Calls with outcome",
    "pct_no_problem": "'No problem found', %", "family_trouble_calls": "Family trouble calls",
    "avg_time_on_scene_min": "Avg time on scene, min", "assault_calls": "Assault calls",
    "burglary_calls": "Burglaries", "robbery_calls": "Robberies", "tickets": "Tickets issued",
    "pct_night_calls": "Night calls, %", "day_type": "Day type", "no_problem_found": "'No problem found'",
    "latitude": "Latitude", "longitude": "Longitude",
}


def col_label(c: str) -> str:
    if c in COLUMN_LABELS:
        return COLUMN_LABELS[c]
    s = c.replace("_", " ")
    s = re.sub(r"^pct ", "% ", s)
    s = re.sub(r" min$", ", min", s)
    return s[:1].upper() + s[1:]


def fmt(v) -> str:
    if isinstance(v, float) and v.is_integer() and abs(v) >= 100:
        v = int(v)
    if isinstance(v, float):
        return f"{v:,.1f}"
    if isinstance(v, int) or (hasattr(v, "dtype") and "int" in str(v.dtype)):
        return f"{int(v):,}"
    return str(v)


def _val(df, c, i):
    v = df[c].iloc[i] if isinstance(i, int) and i < len(df) and df.index[i] == i else df[c].loc[i]
    return v.item() if hasattr(v, "item") else v


def quick_summary(df: pd.DataFrame) -> str:
    if df.empty:
        return "The query ran, but no matching data was found."
    if len(df) == 1:
        parts = [f"**{col_label(c)}**: {fmt(_val(df, c, 0))}" for c in df.columns]
        return "Answer: " + ", ".join(parts) + "."
    first = {c: _val(df, c, 0) for c in df.columns}
    is_dim = lambda c: (not pd.api.types.is_numeric_dtype(df[c])) or bool(re.search(r"(_level|_sca|_code|_id)$", c))
    label_cols = [c for c in df.columns if is_dim(c)]
    num_cols = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c]) and not is_dim(c)]
    tcol = next((c for c in df.columns if c in ("call_hour", "hour", "month", "call_date")), None)
    n_dims = len([c for c in df.columns if c not in num_cols or c in ("call_hour", "hour")])
    if tcol and n_dims == 1 and len(df) >= 3:
        y = [c for c in num_cols if c != tcol][-1]
        hi, lo = df[y].idxmax(), df[y].idxmin()
        unit = ":00" if "hour" in tcol else ""
        return (f"Peak: **{fmt(_val(df, tcol, hi))}{unit}**, {col_label(y).lower()}: {fmt(_val(df, y, hi))}. "
                f"Lowest: {fmt(_val(df, tcol, lo))}{unit} ({fmt(_val(df, y, lo))}).")
    if label_cols and num_cols:
        lab = " / ".join((col_label(c) + " " if c.endswith("_level") else "") + fmt(first[c]) for c in label_cols)
        vals = ", ".join(f"{col_label(c).lower()}: {fmt(first[c])}" for c in num_cols[:3])
        return f"{len(df)} rows. First place: **{lab}** ({vals})."
    return f"{len(df)} rows. See the table and the chart for details."


def _clause(sql: str, start: str, ends: list[str]) -> str:
    m = re.search(start + r"\s+(.*?)(?=\b(?:" + "|".join(ends) + r")\b|$)", sql, re.I | re.S)
    return m.group(1).strip() if m else ""


def _cond_text(c: str) -> str:
    c = c.strip()
    rules = [
        (r"priority BETWEEN 10 AND 19", "only the most urgent calls (priority 1)"),
        (r"priority BETWEEN 20 AND 29", "only priority 2 calls"),
        (r"officer_initiated\s*=\s*0", "only calls from citizens (not started by officers)"),
        (r"tot_response_time\s*>\s*0", "only calls with a known response time"),
        (r"tot_response_time\s*>\s*(\d+)", r"response time over \1 minutes"),
        (r"travel_time\s*>\s*0", "only calls with a known travel time"),
        (r"precinct_sca IS NOT NULL", "only calls with a known precinct area"),
        (r"call_date BETWEEN '([\d-]+)' AND '([\d-]+)'", r"dates from \1 to \2"),
        (r"category\s*=\s*'([^']+)'", r"call type '\1'"),
        (r"disposition\s*=\s*'([^']+)'", r"outcome '\1'"),
    ]
    for pat, text in rules:
        if re.search(pat, c, re.I):
            return re.sub(r".*" + pat + r".*", text, c, flags=re.I | re.S)
    return f"condition `{c}`"


def explain_sql(sql: str) -> str:
    s = " ".join(sql.split())
    tables = [t for t in TABLE_NAMES if re.search(r"\b" + t + r"\b", s)]
    out = []
    if tables:
        main, rest = tables[0], tables[1:]
        line = f"• Take the {TABLE_NAMES[main]} table ({main})"
        if rest:
            line += " and join it with " + ", ".join(f"{TABLE_NAMES[t]} ({t})" for t in rest)
        out.append(line + ".")
    where = _clause(s, "WHERE", ["GROUP BY", "HAVING", "ORDER BY", "LIMIT"])
    if where:
        conds = re.split(r"\s+AND\s+(?![^()]*\))(?<!BETWEEN \d\d AND )", where, flags=re.I)
        merged = []                     # glue "BETWEEN x AND y" back together
        for c in conds:
            if merged and re.search(r"BETWEEN\s+\S+$", merged[-1], re.I):
                merged[-1] += " AND " + c
            else:
                merged.append(c)
        out.append("• Keep " + "; ".join(_cond_text(c) for c in merged) + ".")
    group = _clause(s, "GROUP BY", ["HAVING", "ORDER BY", "LIMIT"])
    if group:
        cols = [g.strip().split(".")[-1] for g in group.split(",")]
        out.append("• Group by " + ", ".join(col_label(c).lower() for c in cols) + ".")
    aggs = []
    if re.search(r"COUNT\(", s, re.I): aggs.append("count the calls")
    if re.search(r"AVG\(", s, re.I): aggs.append("compute the average time")
    if re.search(r"SUM\(", s, re.I): aggs.append("add up values")
    if re.search(r"100\s*\*", s): aggs.append("turn it into a percentage")
    if aggs:
        out.append("• In each group " + ", ".join(aggs) + ".")
    having = _clause(s, "HAVING", ["ORDER BY", "LIMIT"])
    m = re.search(r"COUNT\(\*\)\s*>=\s*(\d+)", having)
    if m:
        out.append(f"• Drop small groups (fewer than {m.group(1)} calls) so the averages are reliable.")
    order = _clause(s, "ORDER BY", ["LIMIT"])
    if order:
        col = order.split(",")[0].split()[0].split(".")[-1]
        desc = "DESC" in order.upper().split(",")[0]
        out.append(f"• Sort by {col_label(col).lower()}, " + ("largest first." if desc else "smallest first."))
    m = re.search(r"LIMIT\s+(\d+)", s, re.I)
    if m:
        out.append(f"• Show the first {m.group(1)} rows.")
    return "\n".join(out) or "• A simple read-only query."
