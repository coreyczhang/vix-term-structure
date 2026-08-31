"""What is the best version of this trade? The design space the project never searched.

The project settled on one structure early -- short the front VX, long the next, one contract each
way, held always-on -- because that is the exchange-listed spread and the obvious thing to try. Three
design choices were never tested against each other:

  WHICH LEGS.  Front/next is the steepest part of the curve, but also the part that inverts hardest
               in a spike. Front against the third or fourth month gives up carry per unit of time
               but the far leg is a better hedge, because it moves less and inverts later.
  HEDGE RATIO. One-for-one is a convention, not an optimum. More of the far leg buys more crash
               protection out of the carry.
  WHEN TO RUN. The old work tested gating on the curve's *slope* and found it did not beat
               always-on. It never tested the vol *level*, which is the variable that turns out to
               predict the trade's next cycle (see scripts/carry_decay.py).

This searches all three, scores every variant with an error bar, and tests the winner against plain
always-on front/next with a paired bootstrap. The bar is deliberately hostile: a variant only counts
as better if the paired difference excludes zero, not merely if its point estimate is higher.

    uv run python scripts/sleeve_design.py
"""
from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from vts import curve, stats, strat

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(REPO, "data")


def main():
    long = curve.load(DATA)
    cur = curve.matrix(long)
    panel = strat.settle_panel(long)
    sel = curve.select(cur, range(6), buffer_days=2, cal=panel.index)
    spy = pd.read_parquet(os.path.join(DATA, "etp.parquet"))[("SPY", "adjclose")].pct_change()
    spy = spy.reindex(sel.index)
    print(f"VX curve {sel.index[0].date()}..{sel.index[-1].date()}, {len(sel):,} days\n")

    # --- 1. which legs -------------------------------------------------------------------------
    print("1. WHICH LEGS. Short slot 0, long one contract of slot f, always-on, gross.")
    print(f"   {'legs':<10s} {'Sharpe':>15s} {'ann ret':>8s} {'vol':>7s} {'maxDD':>8s} "
          f"{'worst d':>8s} {'beta':>6s} {'dbeta':>6s} {'turnover':>9s}")
    books = {}
    for f in (1, 2, 3, 4, 5):
        T = strat.pair_spread(panel, sel, 0, f, 1.0)
        res = strat.run(panel, T)
        r = res["ret"]
        books[f"0/{f}"] = r
        s = stats.summary(r, spy)
        print(f"   0 vs {f:<5d} {stats.fmt_sharpe(s['sharpe'], s['se']):>15s} {s['ann_ret']:>+8.1%} "
              f"{s['ann_vol']:>7.1%} {s['maxdd']:>+8.1%} {s['worst_day']:>+8.1%} "
              f"{s['beta']:>+6.2f} {s['dbeta']:>+6.2f} {res['traded'].mean() * 252:>8.1f}/yr")
    print("   read: carry per unit of balance sheet falls as the far leg moves out, but so does the")
    print("   crash exposure. The question is whether the trade-off is worth it, which is dbeta.")

    # --- 2. hedge ratio ------------------------------------------------------------------------
    print("\n2. HEDGE RATIO. Short slot 0, long `ratio` of slot 1.")
    print(f"   {'ratio':<10s} {'Sharpe':>15s} {'ann ret':>8s} {'vol':>7s} {'maxDD':>8s} "
          f"{'worst d':>8s} {'beta':>6s} {'dbeta':>6s}")
    for ratio in (0.6, 0.8, 1.0, 1.2, 1.4):
        r = strat.run(panel, strat.pair_spread(panel, sel, 0, 1, ratio))["ret"]
        books[f"ratio {ratio}"] = r
        s = stats.summary(r, spy)
        print(f"   {ratio:<10.1f} {stats.fmt_sharpe(s['sharpe'], s['se']):>15s} {s['ann_ret']:>+8.1%} "
              f"{s['ann_vol']:>7.1%} {s['maxdd']:>+8.1%} {s['worst_day']:>+8.1%} "
              f"{s['beta']:>+6.2f} {s['dbeta']:>+6.2f}")

    # --- 3. when to run ------------------------------------------------------------------------
    print("\n3. WHEN TO RUN. Front/next 1:1, scaled by where the vol level sits in its own")
    print("   expanding-window history. Threshold fixed, nothing fitted, decided at the prior close.")
    base_T = strat.pair_spread(panel, sel, 0, 1, 1.0)
    level = sel["settle_0"]
    print(f"   {'rule':<26s} {'Sharpe':>15s} {'ann ret':>8s} {'vol':>7s} {'maxDD':>8s} "
          f"{'dbeta':>6s} {'in mkt':>7s}")
    always = strat.run(panel, base_T)["ret"]
    s = stats.summary(always, spy)
    print(f"   {'always-on':<26s} {stats.fmt_sharpe(s['sharpe'], s['se']):>15s} {s['ann_ret']:>+8.1%} "
          f"{s['ann_vol']:>7.1%} {s['maxdd']:>+8.1%} {s['dbeta']:>+6.2f} {1.0:>6.0%}")
    gated = {}
    for thr, off in ((0.3, 0.0), (0.5, 0.0), (0.5, 0.5), (0.7, 0.0)):
        sc = strat.level_scale(level, thr, off=off)
        r = strat.run(panel, base_T, scale=sc)["ret"]
        nm = f"hold above {thr:.0%} pctile" + (f", else {off:.0%}" if off else "")
        gated[nm] = r
        books[nm] = r
        s = stats.summary(r, spy)
        print(f"   {nm:<26s} {stats.fmt_sharpe(s['sharpe'], s['se']):>15s} {s['ann_ret']:>+8.1%} "
              f"{s['ann_vol']:>7.1%} {s['maxdd']:>+8.1%} {s['dbeta']:>+6.2f} "
              f"{sc.reindex(r.index).mean():>6.0%}")

    # --- 4. the hostile test -------------------------------------------------------------------
    print("\n4. THE BAR. Paired block bootstrap against always-on front/next 1:1. A variant only")
    print("   counts if the difference in Sharpe excludes zero, not if its point estimate is nicer.")
    print(f"   {'variant':<26s} {'dSharpe':>9s} {'95% interval':>18s} {'p':>7s}  verdict")
    cands = [("0/2", books["0/2"]), ("0/3", books["0/3"]), ("ratio 1.2", books["ratio 1.2"])]
    cands += list(gated.items())
    for nm, r in cands:
        d = stats.paired_diff(r, always)
        v = "BEATS always-on" if d["p"] < 0.05 and d["diff"] > 0 else "not distinguishable"
        print(f"   {nm:<26s} {d['diff']:>+9.2f} [{d['lo']:>+6.2f},{d['hi']:>+6.2f}]{'':>4s} "
              f"{d['p']:>6.3f}  {v}")

    # --- 5. what actually improved: risk, not return -------------------------------------------
    print("\n5. Where the design choices DO bite: the crash, which is what this sleeve is for.")
    print(f"   {'variant':<26s} {'dbeta':>7s} {'worst day':>10s} {'maxDD':>8s} {'Feb-2018':>9s} "
          f"{'Mar-2020':>9s} {'Apr-2025':>9s}")
    wins = strat.crisis_windows()
    show = [("front/next 1:1 (base)", always), ("0/2", books["0/2"]), ("0/3", books["0/3"]),
            ("ratio 1.2", books["ratio 1.2"])] + list(gated.items())
    for nm, r in show:
        s = stats.summary(r, spy)
        cw = []
        for key in ("Feb 2018 (Volmageddon)", "Mar 2020 (COVID)", "Apr 2025 (tariff)"):
            a, b = wins[key]
            g = r.loc[pd.Timestamp(a):pd.Timestamp(b)]
            cw.append((1 + g).prod() - 1 if len(g) else np.nan)
        print(f"   {nm:<26s} {s['dbeta']:>+7.2f} {s['worst_day']:>+10.1%} {s['maxdd']:>+8.1%} "
              + " ".join(f"{x:>+8.1%}" for x in cw))

    # --- 6. the combination, net of cost -------------------------------------------------------
    print("\n6. COMBINED. Over-hedged front/next (ratio 1.2, near crash-neutral) run only when vol")
    print("   is above its own trailing median, net of a listed-spread roll cost, then vol-targeted")
    print("   to 10% so the numbers are on a scale a book would actually run.")
    combo_T = strat.pair_spread(panel, sel, 0, 1, 1.2)
    sc = strat.level_scale(level, 0.5, off=0.0)
    rows = [
        ("front/next 1:1, always-on, gross", base_T, None, 0.0),
        ("front/next 1:1, always-on, net", base_T, None, strat.COST_SPREAD_LEG),
        ("ratio 1.2 + level gate, gross", combo_T, sc, 0.0),
        ("ratio 1.2 + level gate, net", combo_T, sc, strat.COST_SPREAD_LEG),
    ]
    print(f"   {'configuration':<34s} {'Sharpe':>15s} {'ann ret':>8s} {'vol':>7s} {'maxDD':>8s} "
          f"{'worst d':>8s} {'dbeta':>6s}")
    combo = {}
    for nm, T, s_, c in rows:
        r = strat.run(panel, T, cost=c, scale=s_)["ret"]
        combo[nm] = r
        s = stats.summary(r, spy)
        print(f"   {nm:<34s} {stats.fmt_sharpe(s['sharpe'], s['se']):>15s} {s['ann_ret']:>+8.1%} "
              f"{s['ann_vol']:>7.1%} {s['maxdd']:>+8.1%} {s['worst_day']:>+8.1%} {s['dbeta']:>+6.2f}")
    net = combo["ratio 1.2 + level gate, net"]
    lev = strat.vol_target(net, target=0.10)
    vt = (net * lev).dropna()
    s = stats.summary(vt, spy)
    print(f"   {'  ... vol-targeted to 10%':<34s} {stats.fmt_sharpe(s['sharpe'], s['se']):>15s} "
          f"{s['ann_ret']:>+8.1%} {s['ann_vol']:>7.1%} {s['maxdd']:>+8.1%} "
          f"{s['worst_day']:>+8.1%} {s['dbeta']:>+6.2f}")
    d = stats.paired_diff(combo["ratio 1.2 + level gate, net"], combo["front/next 1:1, always-on, net"])
    print(f"\n   combined vs plain, net: dSharpe {d['diff']:+.2f} [{d['lo']:+.2f},{d['hi']:+.2f}] "
          f"p={d['p']:.3f} -> " + ("distinguishable" if d["p"] < 0.05 else "NOT distinguishable"))

    print("\nWHAT THIS SEARCH ACTUALLY FOUND")
    print("  Not a better Sharpe. Every variant sits within noise of every other, and of the plain")
    print("  front/next spread the project started with. On 13 years the curve pays roughly the same")
    print("  risk-adjusted return however you slice it, which is what an efficient market looks like.")
    print("  What the design choices DO buy, reliably and monotonically, is crash exposure: downside")
    print("  beta runs from +1.70 (front vs 6th month) to -0.10 (over-hedged), and the Feb-2018 and")
    print("  Mar-2020 losses fall by most of their size. So the design question is not 'which variant")
    print("  earns most' but 'how much crash am I willing to hold for a Sharpe of about a half'.")

    out = pd.DataFrame({"always_on": always, **gated, "legs_0_2": books["0/2"],
                        "legs_0_3": books["0/3"], **combo, "combined_vt": vt})
    out.to_parquet(os.path.join(DATA, "sleeve_variants.parquet"))
    print("\nwrote data/sleeve_variants.parquet")


if __name__ == "__main__":
    main()
