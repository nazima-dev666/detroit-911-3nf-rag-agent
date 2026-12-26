"""Picks a chart type that fits the query result."""
from __future__ import annotations

import re

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from explain import col_label

# Colour-blind safe categorical palette (fixed order)
PALETTE = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
MAIN = "#1f4e79"          # one series: the dark blue of the interface
TEXT, MUTED, GRID = "#1c2530", "#55606e", "#e3e6eb"

TIME_COLS = re.compile(r"^(call_hour|hour|month|call_date|date|week|day)$", re.I)
DIM_NUMERIC = re.compile(r"(_level|_id|_code|hour|_sca|year|^priority$)$", re.I)
DAY_ORDER = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _style(fig: go.Figure, height: int = 420) -> go.Figure:
    fig.update_layout(
        template="plotly_white", height=height, margin=dict(l=10, r=20, t=30, b=10),
        font=dict(family="IBM Plex Sans, Segoe UI, sans-serif", size=13, color=TEXT),
        hoverlabel=dict(bgcolor="white", font_size=13, bordercolor=GRID),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, title_text=""),
        plot_bgcolor="white", paper_bgcolor="white", barcornerradius=2, bargap=0.25, separators=". ",
    )
    fig.update_xaxes(showgrid=False, linecolor=GRID, tickfont_color=MUTED, title_font_color=MUTED)
    fig.update_yaxes(gridcolor=GRID, zeroline=False, tickfont_color=MUTED, title_font_color=MUTED)
    return fig


def _measure(df: pd.DataFrame, nums: list[str], sql: str) -> list[str]:
    """Which numeric columns to plot: the ORDER BY column, then avg_ columns, else the last one."""
    m = re.search(r"ORDER BY\s+([\w.]+)", sql or "", re.I)
    if m and m.group(1).split(".")[-1] in nums:
        return [m.group(1).split(".")[-1]]
    avgs = [c for c in nums if c.startswith("avg_")]
    if len(avgs) >= 2:
        return avgs[:4]
    if avgs:
        return avgs
    return [nums[-1]]


def make_chart(df: pd.DataFrame, sql: str = ""):
    """Returns (kind, figure). kind is 'kpi', 'line', 'bar', 'map' or None."""
    if df is None or df.empty:
        return None, None
    df = df.copy()
    nums = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
    cols = list(df.columns)

    # 1) a single value -> big number, no chart
    if len(df) == 1 and len(nums) == len(cols):
        return "kpi", None
    if not nums:
        return None, None

    # 2) coordinates -> map
    lat = next((c for c in cols if c.lower() in ("latitude", "lat")), None)
    lon = next((c for c in cols if c.lower() in ("longitude", "lon", "lng")), None)
    if lat and lon:
        d = df.dropna(subset=[lat, lon])
        size = next((c for c in nums if c not in (lat, lon)), None)
        fig = px.scatter_map(d, lat=lat, lon=lon, size=size, zoom=10, height=480,
                             color_discrete_sequence=[MAIN], hover_data=cols, map_style="carto-positron")
        fig.update_layout(margin=dict(l=0, r=0, t=0, b=0))
        return "map", fig

    # dimensions: everything non-numeric plus numeric codes (hour, priority level)
    dims = [c for c in cols if c not in nums or DIM_NUMERIC.search(c)]
    measures = [c for c in nums if c not in dims]
    if not measures:
        return None, None
    if not dims:
        return None, None
    ys = _measure(df, measures, sql)
    labels = {c: col_label(c) for c in cols}

    # 3) time -> line
    tcol = next((c for c in dims if TIME_COLS.match(c)), None)
    if tcol and len(df) >= 3 and len(dims) == 1:
        df = df.sort_values(tcol)
        fig = go.Figure()
        colors = [MAIN] if len(ys) == 1 else PALETTE
        for i, y in enumerate(ys):
            fig.add_scatter(x=df[tcol], y=df[y], name=col_label(y), mode="lines+markers",
                            line=dict(width=2.5, color=colors[i], shape="linear"),
                            marker=dict(size=8, color=colors[i], line=dict(width=2, color="white")),
                            hovertemplate=f"{col_label(tcol)}: %{{x}}<br>{col_label(y)}: %{{y:,}}<extra></extra>")
        if len(ys) == 1:
            fig.add_scatter(x=df[tcol], y=df[ys[0]], fill="tozeroy", mode="none", showlegend=False,
                            fillcolor="rgba(31,78,121,0.08)", hoverinfo="skip")
            fig.update_layout(showlegend=False)
        fig.update_xaxes(title=col_label(tcol))
        if tcol.endswith("hour"):
            fig.update_xaxes(dtick=1, range=[-0.5, 23.5])
        fig.update_yaxes(title=col_label(ys[0]) if len(ys) == 1 else "")
        return "line", _style(fig)

    # 4) categories -> bars
    if len(dims) > 1:  # join several dimensions into one label
        df["_label"] = df[dims].astype(str).agg(" · ".join, axis=1)
        dim = "_label"; labels["_label"] = " · ".join(col_label(d) for d in dims)
    else:
        dim = dims[0]
    if dim == "day_of_week" or set(df[dim].astype(str)) <= set(DAY_ORDER):
        df[dim] = df[dim].astype(str)
    df[dim] = df[dim].astype(str)
    df = df.head(30)

    long_labels = df[dim].str.len().max() > 10 or len(df) > 8
    if len(ys) == 1:
        y = ys[0]
        fig = px.bar(df, x=y if long_labels else dim, y=dim if long_labels else y,
                     orientation="h" if long_labels else "v", labels=labels,
                     color_discrete_sequence=[MAIN], text=y)
        fig.update_traces(texttemplate="%{text:,}", textposition="outside", cliponaxis=False,
                          textfont=dict(color=MUTED, size=12),
                          hovertemplate="%{y}<br>" + col_label(y) + ": %{x:,}<extra></extra>" if long_labels
                          else "%{x}<br>" + col_label(y) + ": %{y:,}<extra></extra>")
    else:
        long = df.melt(id_vars=[dim], value_vars=ys, var_name="metric", value_name="value")
        long["metric"] = long["metric"].map(col_label)
        fig = px.bar(long, x="value" if long_labels else dim, y=dim if long_labels else "value",
                     color="metric", barmode="group", orientation="h" if long_labels else "v",
                     color_discrete_sequence=PALETTE, labels={**labels, "value": "Minutes", "metric": ""})
        fig.update_layout(bargroupgap=0.08)
    if long_labels:
        fig.update_yaxes(autorange="reversed", title="", type="category")
        fig.update_xaxes(showgrid=True, gridcolor=GRID)
        fig.update_yaxes(showgrid=False)
        h = max(320, 34 * len(df) * (1 if len(ys) == 1 else len(ys) * 0.7) + 80)
        return "bar", _style(fig, int(min(h, 900)))
    fig.update_xaxes(type="category")
    return "bar", _style(fig)


def calls_by_hour(df: pd.DataFrame) -> go.Figure:
    """Start screen chart: 24 bars, the busiest hour is dark and labelled."""
    top = df["calls"].idxmax()
    fig = go.Figure(go.Bar(
        x=df["call_hour"], y=df["calls"],
        marker_color=[MAIN if i == top else "#a9bccf" for i in df.index],
        text=[f"{v:,}" if i == top else "" for i, v in df["calls"].items()],
        textposition="outside", constraintext="none", textangle=0, cliponaxis=False, textfont=dict(color=TEXT, size=13),
        hovertemplate="%{x}:00<br>%{y:,} calls<extra></extra>"))
    _style(fig, 300)
    fig.update_layout(margin=dict(l=0, r=0, t=24, b=0), showlegend=False)
    fig.update_xaxes(tickvals=list(range(0, 24, 3)), ticktext=[f"{h}:00" for h in range(0, 24, 3)])
    return fig
