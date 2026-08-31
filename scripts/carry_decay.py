"""Post-2023 weakness in the calendar spread: genuine decay, or a sample-window artefact?

Earlier work on a 2018-2026 sample found the spread strongly positive 2019-2023 and flat to
negative afterwards, gross as well as net, and left the decay unexplained. The two readings imply
opposite decisions: an edge being arbitraged away, or a lumpy carry trade in a bad state of a kind
that recurs. A sample beginning in 2018 cannot separate them, since within it "weak" and "recent"
nearly coincide.

Four tests on the 2013-2026 rebuild:
  - whether the losing years are in fact the recent ones
  - whether a time trend or a 2024 break predicts daily returns
  - whether per-contract open interest shows crowding
  - what does vary across eras, and whether it is sizeable ex ante

    uv run python scripts/carry_decay.py
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

from vts import curve, stats, strat

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(REPO, "data")
BREAK = pd.Timestamp("2024-01-01")
ERAS = [("2013-2015", "2013", "2015"), ("2016-2018", "2016", "2018"),
        ("2019-2021", "2019", "2021"), ("2022-2023", "2022", "2023"),
        ("2024-2026", "2024", "2026")]


def build():
    long = curve.load(DATA)
    cur = curve.matrix(long)
    panel = strat.settle_panel(long)
    fn = curve.front_next(cur, buffer_days=2, cal=panel.index)
    ret = strat.run(panel, strat.calendar(panel, fn, 1.0))["ret"]
    S = cur["settle"]

    idx = ret.index
    df = pd.DataFrame(index=idx)
    df["ret"] = ret
    # everything below is stamped at the prior close: the decision-time information set
    df["slope"] = fn["slope"].reindex(idx).shift(1)
    df["front"] = fn["f_settle"].reindex(idx).shift(1)
    df["slope_pct"] = fn["slope_pct"].reindex(idx).shift(1)
    df["curv"] = (S[0] - 2 * S[1] + S[2]).reindex(idx).shift(1)
    oi = (fn["f_oi"] + fn["n_oi"]).reindex(idx)
    df["oi"] = oi.shift(1)
    df["oi_z"] = ((oi - oi.rolling(252).mean()) / oi.rolling(252).std()).shift(1)
    df["t"] = (idx - idx[0]).days / 365.25
    df["post"] = (idx >= BREAK).astype(float)

    # cycle view: one non-overlapping observation per monthly roll, shape read on day 1
    roll = fn["roll"].reindex(idx).fillna(False).astype(bool)
    rows = []
    for _, g in ret.groupby(roll.cumsum()):
        if len(g) < 10:
            continue
        f0 = df.loc[g.index[0]]
        rows.append({"start": g.index[0], "ret": g.sum(), "slope": f0["slope"],
                     "front": f0["front"], "curv": f0["curv"], "slope_pct": f0["slope_pct"]})
    cy = pd.DataFrame(rows).set_index("start").dropna()
    return df.dropna(), cy, fn


def main():
    df, cy, fn = build()
    print(f"calendar spread, {df.index[0].date()}..{df.index[-1].date()}, n={len(df):,} days, "
          f"{len(cy)} roll cycles\n")

    # --- 1. are the losing years the recent ones? -----------------------------------------------
    print("1. are the losing years the recent ones?")
    yr = stats.yearly(df["ret"])
    losers = [int(y) for y in yr.index if yr.at[y, "ret"] < 0]
    print(f"   losing years: {', '.join(map(str, losers))}")
    print(f"   sample starts {df.index[0].year}, and three of the earliest years are losers, so "
          f"'recent' does not\n   describe the bad states.\n")
    print(f"   {'era':<12s} {'ann ret':>9s} {'Sharpe':>15s} {'mean VIX':>9s} {'mean slope':>11s} "
          f"{'contango':>9s}")
    for nm, a, b in ERAS:
        g, f = df.loc[a:b], fn.loc[a:b]
        print(f"   {nm:<12s} {stats.ann_return(g['ret']):>+8.1%} "
              f"{stats.fmt_sharpe(stats.sharpe(g['ret']), stats.sharpe_se(g['ret'])):>15s} "
              f"{f['f_settle'].mean():>9.2f} {f['slope'].mean():>+11.2f} "
              f"{(f['slope'] > 0).mean():>8.0%}")

    # --- 2. does a trend or a break survive? ----------------------------------------------------
    print("\n2. does a time trend or a post-2024 break predict daily returns?")
    print(f"   {'model':<26s} {'R2':>7s}  coefficients (Newey-West t)")
    for nm, cols in (("trend only", ["t"]), ("break only", ["post"]),
                     ("slope only", ["slope"]), ("slope + trend + break", ["slope", "t", "post"])):
        m = stats.ols_nw(df["ret"].to_numpy(), df[cols].to_numpy(), names=cols)
        bits = ", ".join(f"{c}={m.at[c, 'coef']:+.5f} (t={m.at[c, 't']:+.2f})" for c in cols)
        print(f"   {nm:<26s} {m.attrs['r2']:>7.4f}  {bits}")
    mt = stats.ols_nw(df["ret"].to_numpy(), df[["t"]].to_numpy(), names=["t"])
    mp = stats.ols_nw(df["ret"].to_numpy(), df[["post"]].to_numpy(), names=["post"])
    print(f"\n   alone: trend t={mt.at['t', 't']:+.2f}, break t={mp.at['post', 't']:+.2f}, both "
          f"within noise. together they look significant,\n   but they are collinear (corr "
          f"{np.corrcoef(df['t'], df['post'])[0, 1]:+.2f}) with large offsetting signs, which is a "
          f"collinearity\n   symptom rather than a finding.")

    # --- 3. crowding ----------------------------------------------------------------------------
    print("\n3. crowding, on per-contract open interest (the free Cboe data has this, the vendor "
          "pull did not):")
    print("   front+next OI by era: " + ", ".join(
        f"{nm} {df.loc[a:b, 'oi'].mean():,.0f}" for nm, a, b in ERAS))
    m = stats.ols_nw(df["ret"].to_numpy(), df[["slope", "oi_z"]].to_numpy(),
                     names=["slope", "oi_z"])
    print(f"   return on slope + normalised OI: oi_z={m.at['oi_z', 'coef']:+.5f} "
          f"(t={m.at['oi_z', 't']:+.2f})")
    q = pd.qcut(df["oi_z"], 4, labels=["low OI", "2", "3", "high OI"])
    print(f"   {'OI quartile':<12s} {'ann ret':>9s} {'Sharpe':>8s}")
    for lab, g in df.groupby(q, observed=True):
        print(f"   {lab!s:<12s} {stats.ann_return(g['ret']):>+8.1%} "
               f"{stats.sharpe(g['ret']):>+8.2f}")
    print("   a crowded trade should do worst when positioning is heaviest. it does not, and OI "
          "has risen\n   across eras without returns falling.")

    # --- 4. what does vary, and could you size to it? -------------------------------------------
    print("\n4. what does vary, and could you size to it? non-overlapping roll cycles, shape read "
          "on day 1,\n   predicting that cycle's return:")
    print(f"   {'predictor':<12s} {'coef':>11s} {'t (NW)':>8s} {'R2':>7s}")
    for c in ("front", "slope", "slope_pct", "curv"):
        m = stats.ols_nw(cy["ret"].to_numpy(), cy[[c]].to_numpy(), names=[c], lags=2)
        print(f"   {c:<12s} {m.at[c, 'coef']:>+11.5f} {m.at[c, 't']:>+8.2f} {m.attrs['r2']:>7.4f}")
    print("\n   the slope does not predict the trade that harvests it, the same answer the old "
          "work "
          "got when\n   slope-gating failed. the level does. that makes sense: the spread keeps "
          "residual short exposure\n   to the level and vol mean-reverts, so an elevated level is "
          "where being short pays. it is also a\n   textbook Stambaugh setup (persistent "
          "regressor, "
          "return on the left), so read the t-stat as\n   suggestive, not calibrated.")
    h = len(cy) // 2
    tr, te = cy.iloc[:h], cy.iloc[h:]
    m = stats.ols_nw(tr["ret"].to_numpy(), tr[["front"]].to_numpy(), names=["front"], lags=2)
    pred = m.at["const", "coef"] + m.at["front", "coef"] * te["front"]
    print(f"\n   held out: fit level-only on {tr.index[0].date()}..{tr.index[-1].date()} "
          f"({len(tr)} cycles), test on {len(te)}.")
    print(f"   OOS correlation of prediction with realised cycle return: "
          f"{np.corrcoef(pred, te['ret'])[0, 1]:+.3f}")
    print("   a real OOS signal, but sleeve_design.py shows gating on it does not give a Sharpe "
          "gain that\n   survives a paired test. it improves drawdown and crash, not return.")

    print("\nread: no evidence the edge decayed. the losing years include the three earliest in "
          "the "
          "sample,\na trend and a 2024 break both die on their own, and open interest shows no "
          "crowding. the old\n2019-23-good / 2024-26-bad split came from a window starting in "
          "2018, "
          "which could not see that\n2013-15 looked the same. returns are lumpy and "
          "state-dependent, "
          "and the state that matters is the\nvol level, not the slope. so 2024-26 is not a reason "
          "to refuse the sleeve, it is a reason to size\nfor a trade with multi-year flat "
          "stretches "
          "and to expect them.")


if __name__ == "__main__":
    main()
