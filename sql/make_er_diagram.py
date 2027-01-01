"""Draws docs/er_diagram.png straight from the live database (information_schema), so the diagram always matches the schema.
Needs Graphviz (https://graphviz.org/download/) and a filled .env.   Run: python sql/make_er_diagram.py"""
import os
import subprocess
from pathlib import Path

import pymysql
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
con = pymysql.connect(host=os.getenv("MYSQL_HOST", "localhost"), port=int(os.getenv("MYSQL_PORT", "3306")),
                      user=os.getenv("MYSQL_USER", "root"), password=os.getenv("MYSQL_PASSWORD", ""),
                      database=os.getenv("MYSQL_DATABASE", "detroit_911_db"))
cur = con.cursor()
q = lambda sql: (cur.execute(sql), cur.fetchall())[1]

tables = [r[0] for r in q("SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_TYPE = 'BASE TABLE'")]
cols = q("""SELECT TABLE_NAME, COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE, COLUMN_KEY FROM information_schema.COLUMNS
            WHERE TABLE_SCHEMA = DATABASE() ORDER BY TABLE_NAME, ORDINAL_POSITION""")
fks = q("""SELECT TABLE_NAME, COLUMN_NAME, REFERENCED_TABLE_NAME, REFERENCED_COLUMN_NAME FROM information_schema.KEY_COLUMN_USAGE
           WHERE TABLE_SCHEMA = DATABASE() AND REFERENCED_TABLE_NAME IS NOT NULL""")
uniq = {(t, c) for t, c in q("""SELECT s.TABLE_NAME, s.COLUMN_NAME FROM information_schema.STATISTICS s
                                WHERE s.TABLE_SCHEMA = DATABASE() AND s.NON_UNIQUE = 0 AND s.INDEX_NAME <> 'PRIMARY'""")}
idx = {(t, c) for t, c in q("""SELECT TABLE_NAME, COLUMN_NAME FROM information_schema.STATISTICS
                               WHERE TABLE_SCHEMA = DATABASE() AND NON_UNIQUE = 1""")}
rows = {t: q(f"SELECT COUNT(*) FROM `{t}`")[0][0] for t in tables}
fkset = {(t, c) for t, c, _, _ in fks}
nullable_fk = {(t, c) for t, c, _, n, _ in cols if (t, c) in fkset and n == "YES"}

HEAD = {"emergency_calls": "#c0392b"}
dot = ["digraph ER {", 'graph [rankdir=LR, splines=spline, nodesep=0.5, ranksep=1.4, bgcolor="white", pad=0.3, fontname="Helvetica"];',
       'node [shape=plain, fontname="Helvetica", fontsize=11];', 'edge [fontname="Helvetica", fontsize=10, color="#555555", arrowsize=0.8];',
       'labelloc="t"; fontsize=18; label=<<b>Detroit 911 Calls — 3NF schema (detroit_911_db)</b><br/><font point-size="11">PK primary key · FK foreign key · UQ unique · IX index</font>>;']
for t in tables:
    color = HEAD.get(t, "#1f4e79")
    lines = [f'<tr><td bgcolor="{color}" colspan="3"><font color="white"><b>{t}</b></font>  <font color="#dddddd" point-size="9">{rows[t]:,} rows</font></td></tr>']
    for tt, c, typ, nullable, key in cols:
        if tt != t:
            continue
        tags = [x for x, ok in (("PK", key == "PRI"), ("FK", (t, c) in fkset), ("UQ", (t, c) in uniq), ("IX", (t, c) in idx and (t, c) not in fkset)) if ok]
        name = f"<b>{c}</b>" if key == "PRI" else c
        tag_cell = f'<font color="#c0392b">{" ".join(tags)}</font>' if tags else " "
        nn = "" if nullable == "YES" else " NOT NULL"
        lines.append(f'<tr><td align="left" port="{c}">{name}</td>'
                     f'<td align="left"><font color="#666666">{typ}{nn}</font></td><td align="left" port="{c}_out">{tag_cell}</td></tr>')
    dot.append(f'{t} [label=<<table border="0" cellborder="1" cellspacing="0" cellpadding="4">{"".join(lines)}</table>>];')
for t, c, rt, rc in fks:
    one_to_one = (t, c) in uniq
    # parent (one side, |) on the left -> child (many side, crow foot / zero-or-one side) on the right
    dot.append(f'{rt}:{rc}_out:e -> {t}:{c}:w [dir=both, arrowtail=teetee, arrowhead={"teeodot" if one_to_one else "crowodot" if (t, c) in nullable_fk else "crowtee"}, '
               f'taillabel="1", headlabel="{"0..1" if one_to_one else "N"}", labeldistance=1.6];')
dot.append("}")
out = ROOT / "docs" / "er_diagram"
(out.with_suffix(".dot")).write_text("\n".join(dot), encoding="utf-8")
subprocess.run(["dot", "-Tpng", "-Gdpi=150", str(out.with_suffix(".dot")), "-o", str(out.with_suffix(".png"))], check=True)
print("written", out.with_suffix(".png"))
