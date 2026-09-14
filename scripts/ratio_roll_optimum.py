"""Choosing the hedge ratio and its update frequency together, net of costs.

shock_hedge.py answered these one at a time: what ratio, and separately, how often to refresh
it. That is the wrong shape for the question, because the two choices only interact through one
channel, turnover, and turnover is the only way costs enter. A ratio that looks best gross can
lose to a smaller one once the monthly roll of 1 + k units is paid for, and a refresh rule that
tracks the target best is also the one that trades most.

So this searches the two together, and reports the result as a frontier rather than a single
optimum, because the trade has two objectives that pull apart:

  net Sharpe      what the book earns after frictions
  crash beta      the reason the hedge exists at all

Maximising net Sharpe on its own tends to shrink the hedge, which is exactly the wrong answer:
sleeve_design.py already found that Sharpe is flat across ratios while crash exposure is not, so
a cost-optimal ratio chosen on Sharpe alone would quietly give up the protection the structure
is for. The useful output is which ratio and cadence sit on the frontier at a given cost level.

Where the variance risk premium comes in. Not as a signal: shock_hedge.py section 6 showed that
tilting the ratio by trailing VRP is a lag-selection artefact, and that result stands. VRP enters
here as the budget frictions are paid from. The premium harvested is what funds the turnover, so
the economically meaningful number is not the cost in basis points but the fraction of the gross
premium it consumes, and that is reported for every cell.

Everything is lagged: the ratio for day t uses data through t-1.

    uv run python scripts/ratio_roll_optimum.py
    uv run python scripts/ratio_roll_optimum.py --short UVXY
"""
from __future__ import annotations

import argparse
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from vts import curve, stats, strat

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(REPO, "data")
WIN = 252
A = 252
KCLIP = (0.5, 8.0)


def build(short: str):
    etp = pd.read_parquet(os.path.join(DATA, "etp.parquet"))
    vix = pd.read_parquet(os.path.join(DATA, "vix_indices.parquet"))["VIX"]
    legs = list(dict.fromkeys([short, "VXZ", "SPY"]))
    px = pd.DataFrame({s: etp[(s, "adjclose")] for s in legs})
    df = pd.DataFrame(index=px.index)
    for c in px.columns:
        df[c] = px[c].pct_change()
    df["vix"] = vix.reindex(px.index)
    df["shock"] = np.log(df["vix"]).diff()
    rv21 = df["SPY"].rolling(21).std() * np.sqrt(A) * 100
    df["vrp"] = df["vix"] - rv21
    df = df.dropna()
    return df[(df[legs].abs() < 0.9).all(axis=1)]


def roll_beta(y: pd.Series, x: pd.Series, win: int = WIN) -> pd.Series:
    cov = y.rolling(win).cov(x)
    return cov / x.rolling(win).var()


def direct_ratio(short_leg: pd.Series, mid_leg: pd.Series, win: int = WIN) -> pd.Series:
    """Regress the short leg on the mid leg directly, rather than dividing two VIX betas."""
    cov = short_leg.rolling(win).cov(mid_leg)
    return cov / mid_leg.rolling(win).var()


def hold_on(target: pd.Series, when: pd.Series) -> pd.Series:
    return target.where(when.reindex(target.index).fillna(False)).ffill()


def hold_band(target: pd.Series, band: float) -> pd.Series:
    """Refresh only once the target has drifted more than `band` (relative) from what is held."""
    out = np.full(len(target), np.nan)
    held = np.nan
    for i, x in enumerate(target.to_numpy()):
        if np.isfinite(x) and (not np.isfinite(held)
                               or abs(x - held) > band * max(abs(held), 1e-9)):
            held = x
        out[i] = held
    return pd.Series(out, index=target.index)


def roll_flag(index) -> pd.Series:
    long = curve.load(DATA)
    cur = curve.matrix(long)
    panel = strat.settle_panel(long)
    r = curve.front_next(cur, buffer_days=2, cal=panel.index)["roll"].astype(bool)
    return r.reindex(index).fillna(False)


def borrow_rate(df, base: float, spike: float, thresh: float = 0.90) -> pd.Series:
    """Annual borrow rate per day: `base`, rising to `base + spike` when VIX is stressed.

    Borrow on a VIX ETN is not a constant. It sits near general collateral most of the time and
    tightens when the ETN is hard to locate, which happens in the same states that make a short
    position painful. A flat rate therefore understates the cost exactly where it matters.

    Stress is a trailing percentile of VIX, expanding window, lagged, so the rate on day t is
    knowable on day t. No borrow data exists in this repo, so this is a model and the levels are
    assumptions; the breakeven table below is the part that does not depend on them.
    """
    pct = df["vix"].expanding(252).apply(lambda w: float((w[:-1] < w[-1]).mean()), raw=True)
    return pd.Series(np.where(pct.shift(1) > thresh, base + spike, base), index=df.index)


def net_of_borrow(r, kk, rate, a: int = A):
    """Subtract borrow. The short leg is 1 unit of a 1 + k book, so drag scales as 1/(1+k)."""
    return r - rate.reindex(r.index).fillna(0.0) / a / (1.0 + kk)


def evaluate(df, short, k_raw, refresh, monthly_roll):
    """Returns, turnover per year, and the cost series for one (ratio, refresh) combination."""
    k = hold_on(k_raw, refresh) if refresh is not None else k_raw
    kk = k.shift(1).clip(*KCLIP)
    r = ((-df[short] + kk * df["VXZ"]) / (1 + kk)).dropna()
    kk = kk.reindex(r.index)
    # Turnover in units of the book: the change in the ratio, plus rolling 1 + k units each month.
    dk = kk.diff().abs().fillna(0)
    units = dk + (1 + kk) * monthly_roll.reindex(r.index).fillna(False).astype(float)
    per_unit = units / (1 + kk)          # cost is charged on notional, and the book is 1 + k
    return r, units.sum() / (len(r) / A), per_unit


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--short", default="VXX", choices=["VXX", "UVXY"])
    args = ap.parse_args()
    short = args.short

    df = build(short)
    spy = df["SPY"]
    month = pd.Series(df.index.to_period("M"), index=df.index)
    monthly_roll = month.ne(month.shift())

    bs = roll_beta(df[short], df["shock"])
    bz = roll_beta(df["VXZ"], df["shock"])
    k_shock = (bs / bz).replace([np.inf, -np.inf], np.nan)
    k_direct = direct_ratio(df[short], df["VXZ"]).abs()

    ratios = {
        "fixed 1.0": pd.Series(1.0, index=df.index),
        "fixed 1.5": pd.Series(1.5, index=df.index),
        "fixed 2.0": pd.Series(2.0, index=df.index),
        "fixed 2.7": pd.Series(2.7, index=df.index),
        "fixed 4.0": pd.Series(4.0, index=df.index),
        "shock beta": k_shock,
        "direct regression": k_direct,
    }
    refreshes = {
        "daily": None,
        "weekly": pd.Series(df.index.to_period("W"), index=df.index).ne(
            pd.Series(df.index.to_period("W"), index=df.index).shift()),
        "monthly": monthly_roll,
        "roll date": roll_flag(df.index),
        "band 10%": "band:0.10",
        "band 25%": "band:0.25",
        "band 50%": "band:0.50",
    }

    print(f"short leg {short}, {df.index[0]:%Y-%m-%d} to {df.index[-1]:%Y-%m-%d}, "
          f"{len(df):,} days")
    print(f"trailing VRP: mean {df['vrp'].mean():+.2f} vol points, positive on "
          f"{100 * (df['vrp'] > 0).mean():.0f}% of days\n")

    # --- 1. the grid ---------------------------------------------------------------------------
    print("1. net Sharpe over the (ratio, refresh) grid. A fixed ratio never needs refreshing, "
          "so\n   its only turnover is the monthly roll and every cadence gives the same answer.")
    rows = []
    for rn, k_raw in ratios.items():
        fixed = k_raw.nunique(dropna=True) <= 1
        for fn, rf in refreshes.items():
            if fixed and fn != "daily":
                continue
            when = (hold_band(k_raw, float(rf.split(":")[1])) if isinstance(rf, str)
                    else k_raw if rf is None else None)
            if isinstance(rf, str):
                r, turn, per_unit = evaluate(df, short, when, None, monthly_roll)
            else:
                r, turn, per_unit = evaluate(df, short, k_raw, rf, monthly_roll)
            gross = stats.sharpe(r)
            ann = stats.ann_return(r)
            cell = dict(ratio=rn, refresh=("n/a" if fixed else fn), turn=turn,
                        gross=gross, ann=ann,
                        dbeta=stats.downside_beta(r, spy.reindex(r.index)),
                        kbar=float(k_raw.shift(1).clip(*KCLIP).reindex(r.index).mean()))
            for bp in (5, 15, 50):
                net = r - per_unit * bp / 1e4
                cell[f"net{bp}"] = stats.sharpe(net)
                cell[f"drag{bp}"] = (per_unit * bp / 1e4).sum() / (len(r) / A)
            rows.append(cell)
    g = pd.DataFrame(rows)

    print(f"   {'ratio':<19s} {'refresh':<10s} {'k':>5s} {'turn/yr':>8s} {'gross':>6s} "
          f"{'5bp':>6s} {'15bp':>6s} {'50bp':>6s} {'crash b':>8s}")
    for _, x in g.iterrows():
        print(f"   {x['ratio']:<19s} {x['refresh']:<10s} {x['kbar']:>5.2f} {x['turn']:>8.1f} "
              f"{x['gross']:>+6.2f} {x['net5']:>+6.2f} {x['net15']:>+6.2f} {x['net50']:>+6.2f} "
              f"{x['dbeta']:>+8.2f}")

    # --- 2. what frictions cost as a share of the premium ---------------------------------------
    print("\n2. frictions as a share of the gross premium, which is the number VRP actually sets.")
    print(f"   {'ratio':<19s} {'refresh':<10s} {'gross ann':>10s} "
          f"{'5bp':>8s} {'15bp':>8s} {'50bp':>8s}")
    for _, x in g.iterrows():
        if x["ann"] <= 0:
            continue
        print(f"   {x['ratio']:<19s} {x['refresh']:<10s} {x['ann']:>+10.1%} "
              + " ".join(f"{x[f'drag{bp}'] / x['ann']:>7.0%}" for bp in (5, 15, 50)))

    # --- 3. the frontier -----------------------------------------------------------------------
    # Reported rather than a single optimum, because maximising net Sharpe shrinks the hedge and
    # the hedge is the point. A cell is on the frontier if nothing else has both a better net
    # Sharpe and a lower crash beta.
    for bp in (5, 15, 50):
        col = f"net{bp}"
        front = [i for i, a in g.iterrows()
                 if not ((g[col] >= a[col]) & (g["dbeta"] <= a["dbeta"])
                         & ((g[col] > a[col]) | (g["dbeta"] < a["dbeta"]))).any()]
        f = g.loc[front].sort_values("dbeta")
        print(f"\n3. frontier at {bp}bp: nothing beats these on both net Sharpe and crash beta")
        print(f"   {'ratio':<19s} {'refresh':<10s} {'k':>5s} {'net':>6s} {'crash b':>8s} "
              f"{'turn/yr':>8s}")
        for _, x in f.iterrows():
            print(f"   {x['ratio']:<19s} {x['refresh']:<10s} {x['kbar']:>5.2f} "
                  f"{x[col]:>+6.2f} {x['dbeta']:>+8.2f} {x['turn']:>8.1f}")

    # --- 4. does banding beat a calendar once costs are paid? -----------------------------------
    print("\n4. banding against the calendar, for the two estimated ratios")
    print(f"   {'ratio':<19s} {'refresh':<10s} {'turn/yr':>8s} {'gross':>6s} {'15bp':>6s} "
          f"{'50bp':>6s} {'crash b':>8s}")
    for rn in ("shock beta", "direct regression"):
        sub = g[g["ratio"] == rn].sort_values("turn")
        for _, x in sub.iterrows():
            print(f"   {x['ratio']:<19s} {x['refresh']:<10s} {x['turn']:>8.1f} "
                  f"{x['gross']:>+6.2f} {x['net15']:>+6.2f} {x['net50']:>+6.2f} "
                  f"{x['dbeta']:>+8.2f}")
    print("   A band trades only when the ratio has actually moved, so it should dominate a "
          "calendar\n   at every cost level if the drift is what matters. If it does not, the "
          "monthly roll is the\n   turnover that counts and the refresh rule is close to "
          "irrelevant.")

    # --- 5. turnover decomposition ---------------------------------------------------------
    # Reported in HEDGE_RATIO.md and previously computed by hand. The band result rests on it,
    # so it belongs in the script.
    print("\n5. turnover decomposition for the shock-beta ratio")
    print(f"   {'refresh':>12s} {'mean k held':>12s} {'ratio-change/yr':>16s} {'roll/yr':>9s} "
          f"{'total':>7s} {'updates/yr':>11s}")
    for nm, rf in refreshes.items():
        k = (hold_band(k_shock, float(rf.split(":")[1])) if isinstance(rf, str)
             else k_shock if rf is None else hold_on(k_shock, rf))
        kk = k.shift(1).clip(*KCLIP)
        r = ((-df[short] + kk * df["VXZ"]) / (1 + kk)).dropna()
        kk = kk.reindex(r.index)
        dk = kk.diff().abs().fillna(0)
        roll = (1 + kk) * monthly_roll.reindex(r.index).fillna(False).astype(float)
        yrs = len(r) / A
        print(f"   {nm:>12s} {kk.mean():>12.2f} {dk.sum() / yrs:>16.1f} {roll.sum() / yrs:>9.1f} "
              f"{(dk.sum() + roll.sum()) / yrs:>7.1f} {int((dk > 1e-9).sum()) / yrs:>11.0f}")

    # --- 6. crash beta against k, with intervals ---------------------------------------------
    print("\n6. crash beta against fixed k, 95% block bootstrap (400 reps, 21-day blocks)")
    print(f"   {'k':>5s} {'crash beta':>11s} {'95% interval':>22s}")
    rng = np.random.default_rng(0)
    for k in (1.0, 1.5, 2.0, 2.7, 3.0, 4.0):
        r = ((-df[short] + k * df["VXZ"]) / (1 + k)).dropna()
        sp = spy.reindex(r.index)
        n, L, reps = len(r), 21, []
        for _ in range(400):
            idx = []
            while len(idx) < n:
                st = int(rng.integers(0, n))
                idx.extend(range(st, min(st + L, n)))
            idx = np.array(idx[:n])
            reps.append(stats.downside_beta(r.iloc[idx].reset_index(drop=True),
                                            sp.iloc[idx].reset_index(drop=True)))
        lo, hi = np.nanpercentile(reps, [2.5, 97.5])
        print(f"   {k:>5.2f} {stats.downside_beta(r, sp):>+11.2f} "
              f"{f'[{lo:+.2f}, {hi:+.2f}]':>22s}")

    # --- 7. borrow ---------------------------------------------------------------------------
    print("\n7. borrow on the short leg. Short leg is 1 unit of a 1 + k book, so a bigger hedge")
    print("   dilutes the drag. This opposes turnover, which grows with k.")
    arms = {
        "fixed 1.0": (pd.Series(1.0, index=df.index), None),
        "fixed 2.0": (pd.Series(2.0, index=df.index), None),
        "fixed 2.7": (pd.Series(2.7, index=df.index), None),
        "shock beta, roll": (k_shock, refreshes["roll date"]),
        "direct regr, daily": (k_direct, None),
    }
    flat = [0.0, 0.005, 0.01, 0.02, 0.05]
    print(f"   {'arm':>19s} {'k':>5s} " + " ".join(f"{f'{b:.1%}':>7s}" for b in flat)
          + f" {'1%+10% stress':>14s}")
    for nm, (k_raw, rf) in arms.items():
        r, _, per_unit = (evaluate(df, short, k_raw, rf, monthly_roll) if not isinstance(rf, str)
                          else evaluate(df, short, k_raw, None, monthly_roll))
        kk = (hold_on(k_raw, rf) if rf is not None else k_raw).shift(1).clip(*KCLIP).reindex(r.index)
        base15 = r - per_unit * 15 / 1e4                      # 15bp turnover throughout
        row = f"   {nm:>19s} {kk.mean():>5.2f} "
        row += " ".join(f"{stats.sharpe(net_of_borrow(base15, kk, pd.Series(b, index=df.index))):>+7.2f}"
                        for b in flat)
        st = borrow_rate(df, 0.01, 0.10)
        row += f" {stats.sharpe(net_of_borrow(base15, kk, st)):>+14.2f}"
        print(row)
    print("   All columns already carry 15bp of turnover cost. The last column is a state-")
    print("   dependent rate: 1% normally, 11% when VIX sits above its trailing 90th percentile.")

    # --- 8. breakeven borrow -----------------------------------------------------------------
    # The level-free result. Whatever borrow actually costs, this says where the ranking flips.
    print("\n8. breakeven borrow: the flat annual rate at which each pair swaps places, at 15bp")
    pairs = [("direct regr, daily", "shock beta, roll"), ("fixed 1.0", "fixed 2.7")]
    for a_nm, b_nm in pairs:
        def net(nm, rate):
            k_raw, rf = arms[nm]
            r, _, pu = evaluate(df, short, k_raw, rf if not isinstance(rf, str) else None,
                                monthly_roll)
            kk = (hold_on(k_raw, rf) if rf is not None else k_raw).shift(1).clip(*KCLIP).reindex(r.index)
            return stats.sharpe(net_of_borrow(r - pu * 15 / 1e4, kk,
                                              pd.Series(rate, index=df.index)))
        lo, hi = 0.0, 1.0
        d0 = net(a_nm, 0.0) - net(b_nm, 0.0)
        if d0 * (net(a_nm, hi) - net(b_nm, hi)) > 0:
            print(f"   {a_nm} vs {b_nm}: no crossing below 100%/yr "
                  f"(gap {d0:+.2f} at 0%, {net(a_nm, hi) - net(b_nm, hi):+.2f} at 100%)")
            continue
        for _ in range(40):
            mid = (lo + hi) / 2
            if (net(a_nm, mid) - net(b_nm, mid)) * d0 > 0:
                lo = mid
            else:
                hi = mid
        print(f"   {a_nm} vs {b_nm}: crosses at {(lo + hi) / 2:.1%} a year")

    # --- 9. the price of crash protection -------------------------------------------------
    # The decision-grade version of the cost result. Turnover in units grows with k, which reads
    # as a penalty on larger hedges, but cost is charged on notional and the book is 1 + k, so
    # cost per unit of capital is identical at every ratio. What actually falls with k is the
    # premium earned. The ratio therefore prices as a straight exchange of annual return for
    # crash exposure rather than as an optimisation with a sweet spot.
    print("\n9. the price of crash protection. Cost per unit of book against premium earned.")
    print(f"   {'k':>5s} {'turn units/yr':>14s} {'turn /book/yr':>14s} {'gross ann':>10s} "
          f"{'cost 15bp':>10s} {'net 15bp':>9s} {'crash b':>8s}")
    prot = []
    for k in (1.0, 1.5, 2.0, 2.15, 2.7, 3.0, 4.0, 5.25):
        kk = pd.Series(k, index=df.index)
        r = ((-df[short] + kk * df["VXZ"]) / (1 + kk)).dropna()
        kkr = kk.reindex(r.index)
        units = (1 + kkr) * monthly_roll.reindex(r.index).fillna(False).astype(float)
        per_unit = units / (1 + kkr)
        yrs = len(r) / A
        gross = stats.ann_return(r)
        drag = (per_unit * 15 / 1e4).sum() / yrs
        db = stats.downside_beta(r, spy.reindex(r.index))
        prot.append((k, gross - drag, db))
        print(f"   {k:>5.2f} {units.sum() / yrs:>14.1f} {per_unit.sum() / yrs:>14.1f} "
              f"{gross:>+10.1%} {drag:>10.2%} {gross - drag:>+9.1%} {db:>+8.2f}")

    base_net, base_db = prot[0][1], prot[0][2]
    print("\n   Cost per unit of book does not move with k. The premium does, so the ratio is an")
    print("   exchange of return for crash exposure. That exchange rate, from k = 1.0:")
    print(f"   {'to k':>6s} {'give up ann':>12s} {'crash b removed':>17s} {'rate':>8s}")
    for k, net, db in prot[1:]:
        d_ret, d_db = base_net - net, base_db - db
        print(f"   {k:>6.2f} {d_ret:>12.1%} {d_db:>17.2f} {d_ret / d_db:>8.1%}")
    print("   A flat rate means there is no optimal ratio to solve for. There is only a price,")
    print("   and the question is how much crash exposure the book wants to buy at it.")

    g.to_csv(os.path.join(REPO, "ratio_roll_grid.csv"), index=False)
    print(f"\n   grid written to {os.path.join(REPO, 'ratio_roll_grid.csv')}")


if __name__ == "__main__":
    main()
