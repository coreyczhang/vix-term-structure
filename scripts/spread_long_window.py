"""Does the calendar-spread result survive a 13-year window and an error bar?

The project's headline was a front/next VX calendar spread at Sharpe 0.73 against a naked short's
0.48, measured 2018-2026 on vendor data. Two things were never settled. First, 0.73 was a point
estimate: on eight years of daily data the standard error on a Sharpe is roughly 0.35, so 0.73 and
0.48 may not be distinguishable at all, and the whole claim ("more carry at a quarter of the crash
beta") rests on the comparison. Second, the window opened in 2018, just after Volmageddon, and
missed Aug-2015 entirely.

This rebuilds both trades on Cboe's own settlements from 2013, prices the roll by named expiry, and
reports every Sharpe with a Newey-West standard error and a block-bootstrap interval. The
spread-vs-short comparison is a *paired* bootstrap on the difference, which is the test that
actually bears on the claim.

    uv run python scripts/spread_long_window.py
"""
from __future__ import annotations

import os
import sys

import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from vts import curve, stats, strat

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(REPO, "data")


def load():
    long = curve.load(DATA)
    cur = curve.matrix(long)
    panel = strat.settle_panel(long)
    fn = curve.front_next(cur, buffer_days=2, cal=panel.index)
    spy = pd.read_parquet(os.path.join(DATA, "etp.parquet"))[("SPY", "adjclose")]
    spy = spy.pct_change().reindex(fn.index)
    return long, cur, panel, fn, spy


def row(name, r, spy):
    s = stats.summary(r, spy)
    lo, hi = stats.bootstrap_ci(r)
    ruin = f"  WIPED OUT x{s['ruin']}" if s["ruin"] else ""
    return (f"  {name:<30s} {s['sharpe']:>+5.2f} +/-{2 * s['se']:<4.2f} "
            f"[{lo:>+5.2f},{hi:>+5.2f}] {s['ann_ret']:>+8.1%} {s['ann_vol']:>7.1%} "
            f"{s['maxdd']:>+8.1%} {s['worst_day']:>+8.1%} {s['beta']:>+6.2f} "
            f"{s['dbeta']:>+6.2f}{ruin}")


def main():
    _long, _cur, panel, fn, spy = load()
    print(f"VX curve {fn.index[0].date()}..{fn.index[-1].date()}, {len(fn):,} trading days, "
          f"roll buffer 2 trading days\n")

    short_t = strat.naked_short(panel, fn)
    cal_t = strat.calendar(panel, fn, 1.0)

    books = {}
    for nm, T, c in (("naked short front", short_t, 0.0),
                     ("calendar spread (1:1)", cal_t, 0.0)):
        books[nm] = strat.run(panel, T, cost=c)["ret"]
    # net versions: the naked short rolls one outright leg, the spread rolls as a listed spread
    books["naked short, net of cost"] = strat.run(panel, short_t,
                                                  cost=strat.COST_OUTRIGHT)["ret"]
    books["calendar spread, net of cost"] = strat.run(panel, cal_t,
                                                      cost=strat.COST_SPREAD_LEG)["ret"]

    print("Sharpe with 2-SEM (Newey-West) and 95% block-bootstrap interval. maxDD is on constant")
    print("notional, because a compounded one is undefined for a book that can lose more than its")
    print("notional in a day -- and one of these does. dbeta is beta on SPY's worst 5% of days.\n")
    print(f"  {'trade':<30s} {'Sharpe':>13s} {'boot 95%':>14s} {'ann ret':>8s} {'vol':>7s} "
          f"{'maxDD':>8s} {'worst d':>8s} {'beta':>6s} {'dbeta':>6s}")
    for nm in ("naked short front", "calendar spread (1:1)",
               "naked short, net of cost", "calendar spread, net of cost"):
        print(row(nm, books[nm], spy))
    ns = books["naked short front"]
    if stats.ruin_days(ns):
        bad = ns[ns <= -1]
        for d, v in bad.items():
            print(f"\n  !! {d.date()}: the naked short lost {abs(v):.0%} of its gross notional in a")
            print("     single day. Not a drawdown -- an unlevered one-lot short front VX was")
            print("     insolvent. This is the day XIV was terminated and SVXY fell ~90%.")

    # --- the comparison the claim actually rests on ---------------------------------------------
    print("\nIs the spread's Sharpe distinguishable from the naked short's? Paired block bootstrap")
    print("on the difference, same dates, so shared vol exposure cancels.")
    for a, b in (("calendar spread (1:1)", "naked short front"),
                 ("calendar spread, net of cost", "naked short, net of cost")):
        d = stats.paired_diff(books[a], books[b])
        verdict = "distinguishable" if d["p"] < 0.05 else "NOT distinguishable"
        print(f"  {a:<30s} - {b:<26s} {d['diff']:+.2f} "
              f"[{d['lo']:+.2f},{d['hi']:+.2f}] p={d['p']:.3f}  {verdict}")

    print("\nAnd the claim that really survives -- the crash exposure:")
    for a, b in (("calendar spread (1:1)", "naked short front"),):
        ba, bb = stats.beta(books[a], spy), stats.beta(books[b], spy)
        da, db = stats.downside_beta(books[a], spy), stats.downside_beta(books[b], spy)
        print(f"  beta to SPY          {bb:+.2f} (short) vs {ba:+.2f} (spread)  "
              f"= {ba / bb:.0%} of the exposure")
        print(f"  downside beta        {db:+.2f} (short) vs {da:+.2f} (spread)  "
              f"= {da / db:.0%} of the exposure")

    # --- crisis windows -------------------------------------------------------------------------
    print("\nEvery episode a short-vol sleeve has to survive (cumulative return in the window):")
    print(f"  {'episode':<32s} {'naked short':>12s} {'spread':>10s} {'SPY':>9s}")
    for nm, (a, b) in strat.crisis_windows().items():
        sl = slice(pd.Timestamp(a), pd.Timestamp(b))
        ns, cs = books["naked short front"].loc[sl], books["calendar spread (1:1)"].loc[sl]
        if not len(ns):
            continue
        f = lambda x: (1 + x).prod() - 1
        print(f"  {nm:<32s} {f(ns):>+11.1%} {f(cs):>+9.1%} {f(spy.loc[sl].dropna()):>+8.1%}")

    # --- year by year ---------------------------------------------------------------------------
    print("\nYear by year (gross), the question the old write-up flagged and could not answer:")
    ys = stats.yearly(books["naked short front"], spy)
    yc = stats.yearly(books["calendar spread (1:1)"], spy)
    print(f"  {'year':>5s} {'days':>5s} {'short Sharpe':>15s} {'spread Sharpe':>15s} "
          f"{'spread ret':>11s} {'spread maxDD':>13s} {'mean slope':>11s}")
    for y in yc.index:
        sl = fn.index.year == y
        print(f"  {y:>5d} {int(yc.at[y, 'n']):>5d} "
              f"{stats.fmt_sharpe(ys.at[y, 'sharpe'], ys.at[y, 'se']):>15s} "
              f"{stats.fmt_sharpe(yc.at[y, 'sharpe'], yc.at[y, 'se']):>15s} "
              f"{yc.at[y, 'ret']:>+10.1%} {yc.at[y, 'maxdd']:>+12.1%} "
              f"{fn.loc[sl, 'slope'].mean():>+10.2f}")
    print("\n  Note the years that lost money: 2013, 2014, 2015, 2018, 2024. The old write-up read")
    print("  2024-26 as the edge decaying, because its window started in 2018 and could not see")
    print("  that 2013-15 looked the same. Sorted by mean slope, not by date, the pattern is a")
    print("  carry-level story -- which scripts/carry_decay.py takes apart.")

    out = pd.DataFrame(books)
    out.to_parquet(os.path.join(DATA, "spread_returns.parquet"))
    print("\nwrote data/spread_returns.parquet for the downstream scripts")


if __name__ == "__main__":
    main()
