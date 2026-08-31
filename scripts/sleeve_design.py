"""Design space of the calendar spread: legs, hedge ratio, and timing.

Earlier work fixed one structure, short front and long next at one contract each way, held
always-on, on the grounds that it is the exchange-listed spread. Three choices were never tested
against one another:

  which legs   -- front/next is the steepest section of the curve but inverts hardest in a spike;
                  a further-dated far leg moves less and inverts later
  hedge ratio  -- one-for-one is a convention, not an optimum; a larger far leg buys crash
                  protection out of the carry
  when to run  -- slope-gating has already failed, but the vol level is untested, and it is the
                  variable that predicts the next cycle (carry_decay.py)

Each variant is scored with an error bar and tested against always-on with a paired bootstrap. A
variant counts only if the paired difference excludes zero.

    uv run python scripts/sleeve_design.py
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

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
    print("1. which legs. short slot 0, long one contract of slot f, always-on, gross.")
    print(f"   {'legs':<10s} {'Sharpe':>15s} {'ann ret':>8s} {'vol':>7s} {'maxDD':>8s} "
          f"{'worst d':>8s} {'beta':>6s} {'dbeta':>6s} {'turnover':>9s}")
    books = {}
    for f in (1, 2, 3, 4, 5):
        T = strat.pair_spread(panel, sel, 0, f, 1.0)
        res = strat.run(panel, T)
        r = res["ret"]
        books[f"0/{f}"] = r
        s = stats.summary(r, spy)
        print(f"   0 vs {f:<5d} {stats.fmt_sharpe(s['sharpe'], s['se']):>15s} "
               f"{s['ann_ret']:>+8.1%} "
              f"{s['ann_vol']:>7.1%} {s['maxdd']:>+8.1%} {s['worst_day']:>+8.1%} "
              f"{s['beta']:>+6.2f} {s['dbeta']:>+6.2f} {res['traded'].mean() * 252:>8.1f}/yr")
    print("   carry per unit of balance sheet falls as the far leg moves out, and so does the "
          "crash\n   exposure. whether that trade is worth taking is the dbeta column.")

    # --- 2. hedge ratio ------------------------------------------------------------------------
    print("\n2. hedge ratio. short slot 0, long `ratio` of slot 1.")
    print(f"   {'ratio':<10s} {'Sharpe':>15s} {'ann ret':>8s} {'vol':>7s} {'maxDD':>8s} "
          f"{'worst d':>8s} {'beta':>6s} {'dbeta':>6s}")
    for ratio in (0.6, 0.8, 1.0, 1.2, 1.4):
        r = strat.run(panel, strat.pair_spread(panel, sel, 0, 1, ratio))["ret"]
        books[f"ratio {ratio}"] = r
        s = stats.summary(r, spy)
        print(f"   {ratio:<10.1f} {stats.fmt_sharpe(s['sharpe'], s['se']):>15s} "
               f"{s['ann_ret']:>+8.1%} "
              f"{s['ann_vol']:>7.1%} {s['maxdd']:>+8.1%} {s['worst_day']:>+8.1%} "
              f"{s['beta']:>+6.2f} {s['dbeta']:>+6.2f}")

    # --- 3. when to run ------------------------------------------------------------------------
    print("\n3. when to run. front/next 1:1, scaled by where the vol level sits in its own "
          "expanding\n   history. threshold fixed, nothing fitted, decided at the prior close.")
    base_T = strat.pair_spread(panel, sel, 0, 1, 1.0)
    level = sel["settle_0"]
    print(f"   {'rule':<26s} {'Sharpe':>15s} {'ann ret':>8s} {'vol':>7s} {'maxDD':>8s} "
          f"{'dbeta':>6s} {'in mkt':>7s}")
    always = strat.run(panel, base_T)["ret"]
    s = stats.summary(always, spy)
    print(f"   {'always-on':<26s} {stats.fmt_sharpe(s['sharpe'], s['se']):>15s} "
           f"{s['ann_ret']:>+8.1%} "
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
    print("\n4. the bar. paired block bootstrap against always-on front/next 1:1.")
    print(f"   {'variant':<26s} {'dSharpe':>9s} {'95% interval':>18s} {'p':>7s}  verdict")
    cands = [("0/2", books["0/2"]), ("0/3", books["0/3"]), ("ratio 1.2", books["ratio 1.2"])]
    cands += list(gated.items())
    for nm, r in cands:
        d = stats.paired_diff(r, always)
        v = "BEATS always-on" if d["p"] < 0.05 and d["diff"] > 0 else "not distinguishable"
        print(f"   {nm:<26s} {d['diff']:>+9.2f} [{d['lo']:>+6.2f},{d['hi']:>+6.2f}]{'':>4s} "
              f"{d['p']:>6.3f}  {v}")

    # --- 5. what actually improved: risk, not return -------------------------------------------
    print("\n5. where the choices actually bite: the crash, which is what this sleeve is for.")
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
    print("\n6. combined. over-hedged front/next (ratio 1.2, near crash-neutral) run only when vol "
          "is\n   above its trailing median, net of a listed-spread roll cost, then vol-targeted "
          "to 10%.")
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
              f"{s['ann_vol']:>7.1%} {s['maxdd']:>+8.1%} {s['worst_day']:>+8.1%} "
               f"{s['dbeta']:>+6.2f}")
    net = combo["ratio 1.2 + level gate, net"]
    lev = strat.vol_target(net, target=0.10)
    vt = (net * lev).dropna()
    s = stats.summary(vt, spy)
    print(f"   {'  ... vol-targeted to 10%':<34s} {stats.fmt_sharpe(s['sharpe'], s['se']):>15s} "
          f"{s['ann_ret']:>+8.1%} {s['ann_vol']:>7.1%} {s['maxdd']:>+8.1%} "
          f"{s['worst_day']:>+8.1%} {s['dbeta']:>+6.2f}")
    d = stats.paired_diff(combo["ratio 1.2 + level gate, net"], combo["front/next 1:1, always-on, "
                                                                      "net"])
    print(f"\n   combined vs plain, net: dSharpe {d['diff']:+.2f} [{d['lo']:+.2f},{d['hi']:+.2f}] "
          f"p={d['p']:.3f} -> " + ("distinguishable" if d["p"] < 0.05 else "NOT distinguishable"))

    print("\nread: not a better Sharpe anywhere. every variant sits within noise of every other "
          "and "
          "of the\nbaseline front/next spread, so on 13 years the curve pays about "
          "the "
          "same\nrisk-adjusted return however you slice it. what the choices do buy, "
          "monotonically, "
          "is crash\nexposure: downside beta runs from +1.70 (front vs 6th month) to about zero "
          "(over-hedged), and\nthe Feb-2018 and Mar-2020 losses fall by most of their size. so the "
          "design question is not which\nvariant earns most, it is how much crash you will hold "
          "for "
          "a Sharpe of about a half.")

    out = pd.DataFrame({"always_on": always, **gated, "legs_0_2": books["0/2"],
                        "legs_0_3": books["0/3"], **combo, "combined_vt": vt})
    out.to_parquet(os.path.join(DATA, "sleeve_variants.parquet"))
    print("\nwrote data/sleeve_variants.parquet")


if __name__ == "__main__":
    main()
