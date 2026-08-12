"""Plot the average VIX futures term structure as an SVG figure.

Reads vx_term/ (the whole VX curve, 2018-2026), averages the futures close by months to expiry,
and writes docs/figures/vix_term_structure.svg: the upward-sloping, concave contango curve that
motivates trading the term structure (it rises fast at the front and flattens further out, so it
lies above the straight chord between its ends). Dependency-free, hand-built SVG.

    uv run python scripts/plot_term_curve.py
"""
from __future__ import annotations

import os
import re
from collections import defaultdict

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VXDIR = os.path.join(REPO, "vx_term")
MONTHLY = re.compile(r"^VX/[FGHJKMNQUVXZ][0-9]$")


def load_curve():
    dfd = pd.read_parquet(os.path.join(VXDIR, "vx_definition.parquet"),
                          columns=["instrument_id", "raw_symbol", "expiration"])
    dfd = dfd[dfd["raw_symbol"].astype(str).str.match(MONTHLY)]
    expd = pd.to_datetime(dfd.dropna(subset=["expiration"]).groupby("instrument_id")["expiration"]
                          .first()).dt.strftime("%Y%m%d").to_dict()
    dfo = pd.read_parquet(os.path.join(VXDIR, "vx_ohlcv_1d.parquet"),
                          columns=["instrument_id", "close", "volume", "symbol"])
    dfo = dfo[dfo["symbol"].astype(str).str.match(MONTHLY)].copy()
    dfo["date"] = pd.to_datetime(dfo.index).strftime("%Y%m%d")
    dfo = dfo[dfo["instrument_id"].isin(expd)]
    dfo["exp"] = dfo["instrument_id"].map(expd)
    dfo = dfo.sort_values("volume").groupby(["date", "exp"], as_index=False).last()
    dates = sorted(dfo["date"].unique())
    by_date = {d: sorted([e for e in g["exp"].tolist() if e > d]) for d, g in dfo.groupby("date")}
    close = {(r.date, r.exp): r.close for r in dfo.itertuples()}
    return dates, by_date, close


def main():
    dates, by_date, close = load_curve()
    buckets = defaultdict(list)
    for d in dates:
        for e in by_date[d]:
            mte = (pd.Timestamp(e) - pd.Timestamp(d)).days / 30.44
            b = int(round(mte))
            if 1 <= b <= 8:
                c = close.get((d, e))
                if c and c > 0:
                    buckets[b].append(c)
    xs = sorted(buckets)
    ys = [float(np.mean(buckets[b])) for b in xs]
    print("months to expiry:", xs)
    print("average VIX:      ", [round(y, 2) for y in ys])

    W, H = 660, 380
    L, R, T, B = 74, 612, 54, 312
    m0, m1 = xs[0], xs[-1]
    ylo = min(ys) - (max(ys) - min(ys)) * 0.35 - 0.4
    yhi = max(ys) + (max(ys) - min(ys)) * 0.30 + 0.4

    def X(m):
        return L + (R - L) * (m - m0) / (m1 - m0)

    def Y(v):
        return B - (B - T) * (v - ylo) / (yhi - ylo)

    pts = [(X(m), Y(v)) for m, v in zip(xs, ys)]
    poly = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)

    ticks = np.linspace(round(min(ys) - 0.5), round(max(ys) + 0.5), 4)
    grid = "".join(
        f'<line x1="{L}" y1="{Y(t):.1f}" x2="{R}" y2="{Y(t):.1f}" stroke="#eceff1" stroke-width="1"/>'
        f'<text x="{L-8:.0f}" y="{Y(t)+4:.1f}" text-anchor="end" font-size="11" fill="#8a9096" '
        f'font-family="Arial,sans-serif">{t:.0f}</text>' for t in ticks)
    xlabels = "".join(
        f'<text x="{X(m):.1f}" y="{B+20:.0f}" text-anchor="middle" font-size="11" fill="#8a9096" '
        f'font-family="Arial,sans-serif">{m}</text>' for m in xs)
    markers = "".join(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.6" fill="#009cde"/>' for x, y in pts)

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="Arial,sans-serif">
<rect x="0" y="0" width="{W}" height="{H}" fill="#ffffff"/>
<text x="{L}" y="28" font-size="15" font-weight="600" fill="#012643">VIX futures term structure (average, 2018 to 2026)</text>
<text x="{L}" y="44" font-size="12" fill="#5a5a5a">upward and concave: it rises fast at the front, then flattens further out</text>
{grid}
<line x1="{L}" y1="{T}" x2="{L}" y2="{B}" stroke="#c9d2d7" stroke-width="1.5"/>
<line x1="{L}" y1="{B}" x2="{R}" y2="{B}" stroke="#c9d2d7" stroke-width="1.5"/>
<line x1="{pts[0][0]:.1f}" y1="{pts[0][1]:.1f}" x2="{pts[-1][0]:.1f}" y2="{pts[-1][1]:.1f}" stroke="#d9776a" stroke-width="1.4" stroke-dasharray="5 4"/>
<text x="{(pts[0][0]+pts[-1][0])/2:.0f}" y="{(pts[0][1]+pts[-1][1])/2 - 10:.0f}" text-anchor="middle" font-size="11" fill="#c05a48">straight line between the ends</text>
<polyline points="{poly}" fill="none" stroke="#009cde" stroke-width="2.4"/>
{markers}
<text x="{X(1):.1f}" y="{pts[0][1]+22:.0f}" text-anchor="middle" font-size="11" fill="#012643">front (short)</text>
<text x="{X(5):.1f}" y="{Y(ys[min(4,len(ys)-1)])-14:.0f}" text-anchor="middle" font-size="11" fill="#012643">mid ETFs sit here</text>
<text x="{(L+R)/2:.0f}" y="{H-8}" text-anchor="middle" font-size="12" fill="#5a5a5a">months to expiry</text>
</svg>
'''
    outdir = os.path.join(REPO, "docs", "figures")
    os.makedirs(outdir, exist_ok=True)
    out = os.path.join(outdir, "vix_term_structure.svg")
    open(out, "w", encoding="utf-8").write(svg)
    print("wrote", os.path.relpath(out, REPO))


if __name__ == "__main__":
    main()
