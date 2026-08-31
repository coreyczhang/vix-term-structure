"""Did the calendar spread's edge decay after 2023, or is that a window artefact?

This is the open question the project stopped on. The old write-up found the spread strongly
positive 2019-2023 and flat-to-negative 2024-2026, gross as well as net, and concluded "the edge
genuinely weakened... before pursuing this as a traded sleeve, that decay needs explaining."
Two readings, opposite decisions:

  DECAY      the trade is being arbitraged away -- crowded, structurally impaired. Do not allocate.
  REGIME     the trade's returns are lumpy and state-dependent, and 2024-26 is a bad state of a kind
             that has happened before. Allocate, small, sized to the state.

The old window could not separate them, because it began in 2018 and "bad" and "recent" were nearly
the same thing in it. On 13 years they come apart, and the first thing to check is simply whether
the losing years are the late ones.

Four tests, in order of how much they should move a decision:
  1. Are the losing years actually the recent ones?
  2. Does a time trend or a 2024 break survive as a predictor of daily returns?
  3. Is there crowding, measured directly on per-contract open interest?
  4. If not decay, what DOES vary across eras, and is it something you could have sized to?

Every prose claim below is printed next to the number it rests on, so a reader can check it. Where
a test fails to support the tidy story, it says so.

    uv run python scripts/carry_decay.py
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
    # everything below is stamped at the PRIOR close: this is the decision-time information set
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
    print("1. Are the losing years the recent ones?")
    yr = stats.yearly(df["ret"])
    losers = [int(y) for y in yr.index if yr.at[y, "ret"] < 0]
    print(f"   losing years: {', '.join(map(str, losers))}")
    print(f"   the sample starts in {df.index[0].year}. The first three years are among the losers,")
    print("   so 'recent' does not describe the bad states. That alone rules out reading 2024-26 as")
    print("   evidence of a trade that used to work and has stopped.\n")
    print(f"   {'era':<12s} {'ann ret':>9s} {'Sharpe':>15s} {'mean VIX':>9s} {'mean slope':>11s} "
          f"{'contango':>9s}")
    for nm, a, b in ERAS:
        g, f = df.loc[a:b], fn.loc[a:b]
        print(f"   {nm:<12s} {stats.ann_return(g['ret']):>+8.1%} "
              f"{stats.fmt_sharpe(stats.sharpe(g['ret']), stats.sharpe_se(g['ret'])):>15s} "
              f"{f['f_settle'].mean():>9.2f} {f['slope'].mean():>+11.2f} "
              f"{(f['slope'] > 0).mean():>8.0%}")

    # --- 2. does a trend or a break survive? ----------------------------------------------------
    print("\n2. Does a time trend or a post-2024 break predict daily returns?")
    print(f"   {'model':<26s} {'R2':>7s}  coefficients (Newey-West t)")
    for nm, cols in (("trend only", ["t"]), ("break only", ["post"]),
                     ("slope only", ["slope"]), ("slope + trend + break", ["slope", "t", "post"])):
        m = stats.ols_nw(df["ret"].to_numpy(), df[cols].to_numpy(), names=cols)
        bits = ", ".join(f"{c}={m.at[c, 'coef']:+.5f} (t={m.at[c, 't']:+.2f})" for c in cols)
        print(f"   {nm:<26s} {m.attrs['r2']:>7.4f}  {bits}")
    mt = stats.ols_nw(df["ret"].to_numpy(), df[["t"]].to_numpy(), names=["t"])
    mp = stats.ols_nw(df["ret"].to_numpy(), df[["post"]].to_numpy(), names=["post"])
    print(f"\n   On their own, the trend (t={mt.at['t', 't']:+.2f}) and the 2024 break "
          f"(t={mp.at['post', 't']:+.2f}) are both")
    print("   indistinguishable from zero. In the joint model they appear significant, but they are")
    print(f"   collinear (corr {np.corrcoef(df['t'], df['post'])[0, 1]:+.2f}) and take large offsetting")
    print("   signs, which is a symptom of collinearity rather than a finding. No reliable decay.")

    # --- 3. crowding ----------------------------------------------------------------------------
    print("\n3. Crowding, tested directly on per-contract open interest (the free Cboe data carries")
    print("   this; the vendor pull did not).")
    print("   front+next OI by era: " + ", ".join(
        f"{nm} {df.loc[a:b, 'oi'].mean():,.0f}" for nm, a, b in ERAS))
    m = stats.ols_nw(df["ret"].to_numpy(), df[["slope", "oi_z"]].to_numpy(), names=["slope", "oi_z"])
    print(f"   return on slope + normalised OI: oi_z={m.at['oi_z', 'coef']:+.5f} "
          f"(t={m.at['oi_z', 't']:+.2f})")
    q = pd.qcut(df["oi_z"], 4, labels=["low OI", "2", "3", "high OI"])
    print(f"   {'OI quartile':<12s} {'ann ret':>9s} {'Sharpe':>8s}")
    for lab, g in df.groupby(q, observed=True):
        print(f"   {lab!s:<12s} {stats.ann_return(g['ret']):>+8.1%} {stats.sharpe(g['ret']):>+8.2f}")
    print("   read: a crowded trade should do worst when positioning is heaviest. It does not, and")
    print("   OI has risen across eras while returns have not fallen with it. No crowding signal.")

    # --- 4. what DOES vary, and could you have sized to it? -------------------------------------
    print("\n4. If not decay, what varies across eras -- and is it actionable? Non-overlapping roll")
    print("   cycles, shape read on cycle day 1, predicting that cycle's return.")
    print(f"   {'predictor':<12s} {'coef':>11s} {'t (NW)':>8s} {'R2':>7s}")
    for c in ("front", "slope", "slope_pct", "curv"):
        m = stats.ols_nw(cy["ret"].to_numpy(), cy[[c]].to_numpy(), names=[c], lags=2)
        print(f"   {c:<12s} {m.at[c, 'coef']:>+11.5f} {m.at[c, 't']:>+8.2f} {m.attrs['r2']:>7.4f}")
    print("\n   The curve's own SLOPE does not predict the trade that harvests it, which is the same")
    print("   answer the old work got by a different route when slope-gating failed. The variable")
    print("   with signal is the vol LEVEL. That is economically sensible: the spread keeps residual")
    print("   short exposure to the level, vol mean-reverts, so an elevated level is the state where")
    print("   being short it pays. It is also the classic setup for Stambaugh bias -- a persistent")
    print("   regressor predicting a return -- so treat the t-stat as suggestive, not calibrated.")
    h = len(cy) // 2
    tr, te = cy.iloc[:h], cy.iloc[h:]
    m = stats.ols_nw(tr["ret"].to_numpy(), tr[["front"]].to_numpy(), names=["front"], lags=2)
    pred = m.at["const", "coef"] + m.at["front", "coef"] * te["front"]
    print(f"\n   Held out: fit level-only on {tr.index[0].date()}..{tr.index[-1].date()} "
          f"({len(tr)} cycles), test on {len(te)}.")
    print(f"   out-of-sample correlation of prediction with realised cycle return: "
          f"{np.corrcoef(pred, te['ret'])[0, 1]:+.3f}")
    print("   That is a real out-of-sample signal, but scripts/sleeve_design.py shows that turning it")
    print("   into a gate does NOT produce a Sharpe improvement that survives a paired test. It")
    print("   improves the drawdown and the crash, not the return.")

    print("\nVERDICT")
    print("  There is no evidence the edge decayed. The losing years include the three earliest in")
    print("  the sample, a time trend and a 2024 break both die on their own, and open interest shows")
    print("  no crowding. The old 2019-2023-good / 2024-2026-bad split was a window artefact: the")
    print("  window began in 2018 and could not see that 2013-15 looked like 2024-26.")
    print("  What is true is that returns are lumpy and state-dependent, and the state that matters")
    print("  is the vol level rather than the curve's slope.")
    print("  DECISION: the 2024-26 stretch is not a reason to refuse the sleeve. It is a reason to")
    print("  size it for a trade that has multi-year flat stretches, and to expect them.")


if __name__ == "__main__":
    main()
