"""Two charts of the calendar spread against a naked short, 2013 to 2026.

The table in TERM_STRUCTURE.md says the two earn the same per unit of risk and that the spread
carries 13% of the crash exposure. Neither fact lands from a table, because the whole argument is
about the shape of the path rather than its endpoint.

Left panel is cumulative growth of a unit of capital on a log scale, so equal slopes mean equal
compound rates whatever the level. Right panel is each strategy against the S&P on its worst 5% of
days, which is where the hedge either works or does not.

Net of 15bp on turnover. Reads `data/spread_returns.parquet`, written by spread_long_window.py.

    uv run python scripts/plot_spread_equity.py
"""
from __future__ import annotations

import math
import os

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAKED = "naked short, net of cost"
SPREAD = "calendar spread, net of cost"
W, HT = 980, 430
NAVY, RUST = "#2f6fb5", "#b5532f"


def main():
    d = pd.read_parquet(os.path.join(REPO, "data", "spread_returns.parquet"))[[NAKED, SPREAD]]
    d = d.dropna()
    eq = (1 + d).cumprod()
    # An unlevered naked short loses more than its notional on 2018-02-05, so its equity goes
    # non-positive. Ruin is the finding, so the curve stops there rather than being clipped.
    ruin = eq[NAKED][eq[NAKED] <= 0]
    ruin_at = ruin.index[0] if len(ruin) else None
    spy = pd.read_parquet(os.path.join(REPO, "data", "etp.parquet"))[("SPY", "adjclose")]
    spy = spy.pct_change().reindex(d.index).dropna()
    worst = spy[spy <= spy.quantile(0.05)]
    sub = d.reindex(worst.index)

    # ---- left panel: cumulative growth, log scale ----------------------------------------
    L, R, T, B = 66, 30, 58, 52
    PW = 540
    lo, hi = math.log(max(eq.min().min(), 0.05)), math.log(eq.max().max())
    xs = lambda i: L + i / (len(eq) - 1) * (PW - L - R)
    ys = lambda v: HT - B - (math.log(max(v, 0.05)) - lo) / (hi - lo) * (HT - T - B)

    p = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" '
         'font-family="system-ui, sans-serif">' % (W, HT, W, HT)]
    p.append('<text x="%d" y="22" font-size="15" font-weight="600" fill="#888">Calendar spread '
             'against a naked short front, 2013 to 2026, net of 15bp</text>' % L)
    p.append('<text x="%d" y="40" font-size="11.5" fill="#888" fill-opacity="0.85">The naked '
             'short loses more than its capital in one day. The spread is still running.</text>'
             % L)

    for v in (0.25, 0.5, 1, 2, 4, 8):
        if not (math.exp(lo) <= v <= math.exp(hi)):
            continue
        yy = ys(v)
        p.append('<line x1="%d" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#888" '
                 'stroke-opacity="0.16"/>' % (L, yy, PW - R, yy))
        p.append('<text x="%d" y="%.1f" font-size="10.5" fill="#888" text-anchor="end">%gx</text>'
                 % (L - 7, yy + 4, v))

    years = pd.Series(eq.index).dt.year
    for yr in range(2014, 2027, 3):
        m = years[years == yr]
        if len(m):
            xx = xs(m.index[0])
            p.append('<text x="%.1f" y="%d" font-size="10.5" fill="#888" text-anchor="middle">'
                     '%d</text>' % (xx, HT - B + 17, yr))

    for col, colour, lab in ((NAKED, RUST, "naked short"), (SPREAD, NAVY, "calendar spread")):
        series = eq[col]
        if col == NAKED and ruin_at is not None:
            series = series.loc[:ruin_at].iloc[:-1]
        step = max(1, len(series) // 900)
        pts = " ".join("%.1f,%.1f" % (xs(eq.index.get_loc(t)), ys(v))
                       for t, v in list(series.items())[::step])
        p.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="1.7"/>'
                 % (pts, colour))
        end_i = eq.index.get_loc(series.index[-1])
        p.append('<text x="%.1f" y="%.1f" font-size="12" font-weight="600" fill="%s">%s</text>'
                 % (min(xs(end_i) + 8, PW - R - 130), ys(series.iloc[-1]) - 8, colour, lab))
        if col == NAKED and ruin_at is not None:
            xx, yy = xs(end_i), ys(series.iloc[-1])
            p.append('<circle cx="%.1f" cy="%.1f" r="4.5" fill="none" stroke="%s" '
                     'stroke-width="2"/>' % (xx, yy, colour))
            p.append('<text x="%.1f" y="%.1f" font-size="11.5" font-weight="600" fill="%s">'
                     'wiped out, 5 Feb 2018</text>' % (xx + 10, yy + 16, colour))

    # ---- right panel: behaviour on the S&P's worst days -----------------------------------
    X0, XW = 620, 330
    xr = max(abs(worst.min()), abs(worst.max()))
    yr_ = max(sub.abs().max().max(), 0.02)
    sx = lambda v: X0 + (v + xr) / (2 * xr) * XW
    sy = lambda v: HT - B - (v + yr_) / (2 * yr_) * (HT - T - B)

    p.append('<text x="%d" y="22" font-size="15" font-weight="600" fill="#888">'
             'On the S&amp;P\'s worst 5%% of days</text>' % X0)
    p.append('<text x="%d" y="40" font-size="11.5" fill="#888" fill-opacity="0.85">'
             'Slope is the crash exposure. Flatter is safer.</text>' % X0)
    p.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="#888" stroke-opacity="0.3"/>'
             % (X0, sy(0), X0 + XW, sy(0)))
    p.append('<line x1="%.1f" y1="%d" x2="%.1f" y2="%d" stroke="#888" stroke-opacity="0.3"/>'
             % (sx(0), T, sx(0), HT - B))

    for col, colour in ((NAKED, RUST), (SPREAD, NAVY)):
        for xv, yv in zip(worst.values, sub[col].values):
            if np.isfinite(yv):
                p.append('<circle cx="%.1f" cy="%.1f" r="2.1" fill="%s" fill-opacity="0.5"/>'
                         % (sx(xv), sy(yv), colour))
        b = float(np.cov(sub[col].dropna(), worst.reindex(sub[col].dropna().index))[0, 1]
                  / worst.var(ddof=1))
        p.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="2"/>'
                 % (sx(-xr), sy(-xr * b), sx(xr), sy(xr * b), colour))
        p.append('<text x="%d" y="%.1f" font-size="12" font-weight="600" fill="%s">'
                 'beta %+.2f</text>' % (X0 + XW - 74, sy(-xr * b) - 6, colour, b))

    p.append('<text x="%.1f" y="%d" font-size="11" fill="#888" text-anchor="middle">'
             'S&amp;P daily return</text>' % (X0 + XW / 2, HT - 12))
    p.append("</svg>")

    out = os.path.join(REPO, "docs", "spread_equity.svg")
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(p) + "\n")
    print("wrote", out)
    print("naked  wiped out %s, worst day %.1f%%"
          % (ruin_at.date() if ruin_at is not None else "never", d[NAKED].min() * 100))
    print("spread total %.2fx   worst day %.1f%%" % (eq[SPREAD].iloc[-1], d[SPREAD].min() * 100))


if __name__ == "__main__":
    main()
