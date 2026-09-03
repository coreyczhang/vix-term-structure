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

    g.to_csv(os.path.join(REPO, "ratio_roll_grid.csv"), index=False)
    print(f"\n   grid written to {os.path.join(REPO, 'ratio_roll_grid.csv')}")


if __name__ == "__main__":
    main()
