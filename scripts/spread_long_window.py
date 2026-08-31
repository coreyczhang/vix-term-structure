"""Calendar spread on a 13-year sample: does the headline survive an error bar?

Earlier work reported Sharpe 0.73 against a naked short's 0.48 on 2018-2026 vendor data. Two
issues: the figure carried no standard error, and on eight years of daily returns the SE on a
Sharpe is roughly 0.35, so the two may be indistinguishable; and the sample opened just after
Feb-2018, excluding Aug-2015.

Both trades are rebuilt on Cboe settlements from 2013 and rolled by named expiry. Every Sharpe is
reported with a Newey-West SE and a block-bootstrap interval. The spread-versus-short comparison is
a paired bootstrap on the difference, which is the test the claim rests on. Crisis windows and a
year-by-year table follow.

    uv run python scripts/spread_long_window.py
"""
from __future__ import annotations

import os

import pandas as pd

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

    print("Sharpe with 2-SEM (Newey-West) and 95% block bootstrap. maxDD on constant notional, "
          "since a\ncompounded one is undefined for a book that can lose more than its notional in "
          "a day, and one\nof these does. dbeta is beta on SPY's worst 5% of days.\n")
    print(f"  {'trade':<30s} {'Sharpe':>13s} {'boot 95%':>14s} {'ann ret':>8s} {'vol':>7s} "
          f"{'maxDD':>8s} {'worst d':>8s} {'beta':>6s} {'dbeta':>6s}")
    for nm in ("naked short front", "calendar spread (1:1)",
               "naked short, net of cost", "calendar spread, net of cost"):
        print(row(nm, books[nm], spy))
    ns = books["naked short front"]
    if stats.ruin_days(ns):
        bad = ns[ns <= -1]
        for d, v in bad.items():
            print(f"\n  {d.date()}: the short lost {abs(v):.0%} of gross notional in one day, so "
                   f"an "
                  f"unlevered\n  one-lot short front VX was wiped out. Same day XIV was terminated "
                  f"and SVXY fell ~90%.")

    # --- the comparison the claim actually rests on ---------------------------------------------
    print("\nspread vs short, paired block bootstrap on the difference (same dates, so the shared "
          "vol\nexposure cancels):")
    for a, b in (("calendar spread (1:1)", "naked short front"),
                 ("calendar spread, net of cost", "naked short, net of cost")):
        d = stats.paired_diff(books[a], books[b])
        verdict = "distinguishable" if d["p"] < 0.05 else "NOT distinguishable"
        print(f"  {a:<30s} - {b:<26s} {d['diff']:+.2f} "
              f"[{d['lo']:+.2f},{d['hi']:+.2f}] p={d['p']:.3f}  {verdict}")

    print("\ncrash exposure:")
    for a, b in (("calendar spread (1:1)", "naked short front"),):
        ba, bb = stats.beta(books[a], spy), stats.beta(books[b], spy)
        da, db = stats.downside_beta(books[a], spy), stats.downside_beta(books[b], spy)
        print(f"  beta to SPY          {bb:+.2f} (short) vs {ba:+.2f} (spread)  "
              f"= {ba / bb:.0%} of the exposure")
        print(f"  downside beta        {db:+.2f} (short) vs {da:+.2f} (spread)  "
              f"= {da / db:.0%} of the exposure")

    # --- crisis windows -------------------------------------------------------------------------
    print("\nthe episodes a short-vol sleeve has to survive (cumulative return in the window):")
    print(f"  {'episode':<32s} {'naked short':>12s} {'spread':>10s} {'SPY':>9s}")
    for nm, (a, b) in strat.crisis_windows().items():
        sl = slice(pd.Timestamp(a), pd.Timestamp(b))
        ns, cs = books["naked short front"].loc[sl], books["calendar spread (1:1)"].loc[sl]
        if not len(ns):
            continue
        f = lambda x: (1 + x).prod() - 1
        print(f"  {nm:<32s} {f(ns):>+11.1%} {f(cs):>+9.1%} {f(spy.loc[sl].dropna()):>+8.1%}")

    # --- year by year ---------------------------------------------------------------------------
    print("\nyear by year, gross:")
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
    out = pd.DataFrame(books)
    out.to_parquet(os.path.join(DATA, "spread_returns.parquet"))
    print("\nwrote data/spread_returns.parquet")

    print("\nread: the Sharpe edge over the naked short does not survive the longer window or the "
          "error\nbar, so 0.73 vs 0.48 was a point estimate inside its own noise. What does "
          "survive "
          "is the crash:\n13% of the downside beta, and the short is insolvent on one day in the "
          "sample. The losing years\n(2013-15, 2018, 2024) are not the recent ones, so the decay "
          "reading needs a second look --\ncarry_decay.py does that.")


if __name__ == "__main__":
    main()
