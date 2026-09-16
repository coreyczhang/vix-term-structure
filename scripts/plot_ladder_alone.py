"""Chart of what the 2-minute column explains on its own, by horizon and contract.

The table this replaces is hard to read because the horizons are logarithmic and the three
contracts separate at the long end rather than the short one. A chart makes both visible at a
glance.

Numbers come from `ladder_in_sample_stats.py` on raw kb2. Target is the absolute midpoint change
over h events. The feature is `rv_120s` alone, with no other column present.

The second axis label matters as much as the curves. Event horizons span very little clock time,
so the whole grid sits below one second, which is where the column was separately shown to start
working. That is why every value here is small.

    uv run python scripts/plot_ladder_alone.py
"""
from __future__ import annotations

import math
import os

H = [1, 3, 5, 10, 20, 50, 100, 200]
SECS = {1: 0.003, 3: 0.008, 5: 0.014, 10: 0.011, 20: 0.06, 50: 0.14, 100: 0.275, 200: 0.581}
ALONE = {
    "NQ": ([0.0025, 0.0056, 0.0061, 0.0078, 0.0079, 0.0104, 0.0115, 0.0109], "#2f6fb5"),
    "ES": ([0.0012, 0.0029, 0.0038, 0.0041, 0.0045, 0.0049, 0.0057, 0.0064], "#b5532f"),
    "RTY": ([0.0008, 0.0016, 0.0023, 0.0026, 0.0029, 0.0025, 0.0024, 0.0019], "#3f8f5f"),
}
# The four existing rungs together, so the chart shows the level as well as the ratio.
LADDER = {
    "NQ": [0.0055, 0.0119, 0.0136, 0.0206, 0.0172, 0.0203, 0.0238, 0.0219],
    "ES": [0.0166, 0.0326, 0.0344, 0.0332, 0.0301, 0.0270, 0.0276, 0.0316],
    "RTY": [0.0028, 0.0055, 0.0072, 0.0085, 0.0111, 0.0140, 0.0154, 0.0154],
}

W, HT = 760, 400
L, R, T, B = 74, 128, 60, 66
YMAX = 0.04


def x(h):
    lo, hi = math.log(H[0]), math.log(H[-1])
    return L + (math.log(h) - lo) / (hi - lo) * (W - L - R)


def y(v):
    return HT - B - (v / YMAX) * (HT - T - B)


def main():
    p = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" '
         'viewBox="0 0 %d %d" font-family="system-ui, sans-serif">' % (W, HT, W, HT)]
    p.append('<text x="%d" y="22" font-size="15" font-weight="600" fill="#888">'
             'What the 2-minute column explains, against all four existing rungs</text>' % L)
    p.append('<text x="%d" y="40" font-size="11.5" fill="#888" fill-opacity="0.85">'
             'Solid is the one column alone. Dashed is all four together. '
             'Nothing here exceeds 3.5%% of variation explained.</text>' % L)

    for i in range(5):
        v = YMAX * i / 4
        yy = y(v)
        p.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="#888" stroke-opacity="0.18"/>'
                 % (L, yy, W - R, yy))
        p.append('<text x="%d" y="%.1f" font-size="11" fill="#888" text-anchor="end">%.1f%%</text>'
                 % (L - 8, yy + 4, v * 100))

    for h in H:
        xx = x(h)
        p.append('<line x1="%.1f" y1="%d" x2="%.1f" y2="%d" stroke="#888" stroke-opacity="0.10"/>'
                 % (xx, T, xx, HT - B))
        p.append('<text x="%.1f" y="%d" font-size="11" fill="#888" text-anchor="middle">%d</text>'
                 % (xx, HT - B + 18, h))
        p.append('<text x="%.1f" y="%d" font-size="10" fill="#888" fill-opacity="0.75" '
                 'text-anchor="middle">%.2fs</text>' % (xx, HT - B + 33, SECS[h]))

    for name, (vals, col) in ALONE.items():
        lad = LADDER[name]
        p.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="1.4" '
                 'stroke-dasharray="5 4" stroke-opacity="0.65"/>'
                 % (" ".join("%.1f,%.1f" % (x(h), y(v)) for h, v in zip(H, lad)), col))
        pts = " ".join("%.1f,%.1f" % (x(h), y(v)) for h, v in zip(H, vals))
        p.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="2.4"/>' % (pts, col))
        for h, v in zip(H, vals):
            p.append('<circle cx="%.1f" cy="%.1f" r="3" fill="%s"/>' % (x(h), y(v), col))
        p.append('<text x="%.1f" y="%.1f" font-size="13" font-weight="600" fill="%s">%s</text>'
                 % (x(H[-1]) + 10, y(vals[-1]) + 4, col, name))
        p.append('<text x="%.1f" y="%.1f" font-size="10" fill="%s" fill-opacity="0.7">%s all 4</text>'
                 % (x(H[-1]) + 10, y(lad[-1]) + 4, col, name))

    p.append('<text x="%d" y="%d" font-size="12" fill="#888" text-anchor="middle">'
             'horizon in events, with the median clock time it spans</text>'
             % ((L + W - R) // 2, HT - 8))
    p.append('<text x="18" y="%d" font-size="12" fill="#888" text-anchor="middle" '
             'transform="rotate(-90 18 %d)">R2, absolute mid move</text>'
             % ((T + HT - B) // 2, (T + HT - B) // 2))
    p.append("</svg>")

    out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "docs", "ladder_alone.svg")
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(p) + "\n")
    print("wrote", out)


if __name__ == "__main__":
    main()
