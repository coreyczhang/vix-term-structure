"""Where each column is tested, by depth, as one chart.

The table this replaces has to choose between showing every level and staying readable, and it
cannot show two things at once: how many splits sit at each depth, and what those splits test.

A bar per depth carries both. Bar length is the number of splits at that level, so the shape down
the page is the depth distribution. The segments are which column each split tests, so the
left-hand edge is what the tree asks first.

The reversal between the root and the level below it is the finding, and in a table it is two
numbers a reader has to hold in their head. Here it is the top two bars.

Numbers are from `ladder_range_classifier.py`, spike classifier on range at 120 seconds, first
training window: 100 trees, 30 splits each, 3,000 splits in total.

    uv run python scripts/plot_tree_depth.py
"""
from __future__ import annotations

import os

# depth: (splits, {column: share of splits at that depth})
ROWS = [
    (0, 100, [8, 4, 13, 72, 3]),
    (1, 190, [6, 9, 10, 23, 52]),
    (2, 330, [9, 7, 13, 26, 46]),
    (3, 446, [10, 7, 13, 27, 42]),
    (4, 465, [14, 7, 15, 21, 43]),
    (5, 402, [13, 11, 14, 25, 36]),
    (6, 358, [19, 11, 15, 24, 32]),
    (7, 262, [15, 10, 15, 27, 32]),
    (8, 177, [17, 10, 14, 28, 32]),
    (9, 125, [21, 17, 14, 23, 26]),
    (10, 73, [12, 22, 18, 22, 26]),
    (11, 39, [15, 23, 10, 13, 38]),
    (12, 16, [12, 19, 6, 44, 19]),
    (13, 9, [0, 11, 11, 44, 33]),
    (14, 6, [0, 33, 33, 33, 0]),
    (15, 2, [0, 0, 50, 0, 50]),
]
# Short rungs in greys, the two long rungs in the house colours, so the eye separates them
# without reading the legend.
COLS = [("rv_1s", "#cbd5dc"), ("rv_5s", "#adbcc7"), ("rv_10s", "#8ea2b1"),
        ("rv_120s", "#009cde"), ("rv_600s", "#012643")]

W, H = 780, 560
L, R, T, B = 74, 96, 74, 58
MAXS = max(r[1] for r in ROWS)
BARH = (H - T - B) / len(ROWS)


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;")


def main():
    p = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" '
         'font-family="system-ui, sans-serif">' % (W, H, W, H)]
    p.append('<text x="%d" y="26" font-size="15" font-weight="600" fill="#888">'
             'Which column the tree tests, by depth</text>' % L)
    p.append('<text x="%d" y="45" font-size="11.5" fill="#888" fill-opacity="0.85">'
             'Bar length is the number of splits at that level. Segments are the column each '
             'split tests.</text>' % L)

    # legend
    x = L
    for name, col in COLS:
        p.append('<rect x="%.1f" y="56" width="11" height="11" fill="%s"/>' % (x, col))
        p.append('<text x="%.1f" y="65" font-size="11" fill="#888">%s</text>' % (x + 15, name))
        x += 15 + len(name) * 6.6 + 16

    for i, (depth, splits, shares) in enumerate(ROWS):
        y = T + i * BARH
        bh = BARH - 3
        full = (W - L - R) * splits / MAXS
        p.append('<text x="%d" y="%.1f" font-size="11.5" fill="#888" text-anchor="end">%d</text>'
                 % (L - 9, y + bh * 0.72, depth))
        cx = L
        for (name, col), sh in zip(COLS, shares):
            if not sh:
                continue
            seg = full * sh / 100.0
            p.append('<rect x="%.1f" y="%.1f" width="%.2f" height="%.1f" fill="%s"/>'
                     % (cx, y, seg, bh, col))
            # label the segment only where it is wide enough to hold the text
            if seg > 34 and sh >= 20:
                tc = "#ffffff" if col in ("#009cde", "#012643") else "#3d4a54"
                p.append('<text x="%.1f" y="%.1f" font-size="10.5" fill="%s" '
                         'text-anchor="middle">%d%%</text>' % (cx + seg / 2, y + bh * 0.70, tc, sh))
            cx += seg
        p.append('<text x="%.1f" y="%.1f" font-size="10.5" fill="#888" fill-opacity="0.8">%d</text>'
                 % (cx + 7, y + bh * 0.70, splits))

    p.append('<text x="18" y="%d" font-size="12" fill="#888" text-anchor="middle" '
             'transform="rotate(-90 18 %d)">depth below the root</text>'
             % ((T + H - B) // 2, (T + H - B) // 2))
    p.append('<text x="%d" y="%d" font-size="11" fill="#888">'
             'Figures at the right are the number of splits at that depth. 3,000 splits across '
             '100 trees.</text>' % (L, H - 26))
    p.append('<text x="%d" y="%d" font-size="11" fill="#888" fill-opacity="0.8">'
             'The root tests rv_120s in 72%% of trees. One level down that reverses to rv_600s at '
             '52%%.</text>' % (L, H - 10))
    p.append("</svg>")

    out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "docs", "tree_depth.svg")
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(p) + "\n")
    print("wrote", out)


if __name__ == "__main__":
    main()
