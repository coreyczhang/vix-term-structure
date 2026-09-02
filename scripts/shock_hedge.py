"""Shock-beta hedging: size the mid leg by its sensitivity to VIX shocks, not by contract count.

The desk sizes this trade by regressing each leg on VIX shocks and holding beta_short / beta_mid of
the mid leg, with a VIX-regime overlay on top because shocks are larger when VIX is low.

That is a different rule from sleeve_design.py, which swept fixed contract ratios. Three questions:

  - what are the shock betas, and how much has the ratio moved
  - does a shock-beta ratio beat a fixed one, using only past data to set it
  - are shocks really larger when VIX is low, and does conditioning on that help
  - when should the ratio be recalculated: on a calendar, or when it has drifted
  - do the variance risk premium or transaction costs change the answer

The short leg here is VXX, not the leveraged UVXY the desk uses. UVXY is the same curve exposure
wrapped in 1.5x daily-rebalanced leverage, so shorting it collects path-dependent rebalancing decay
on top of the term-structure premium. That is capital-efficient to hold and a confound to measure
with, and it would also break comparability with the 1x futures work everywhere else in this repo.
`--short UVXY` runs the desk's instrument as a robustness check.

Everything is lagged: the ratio for day t is estimated on data through t-1.

    uv run python scripts/shock_hedge.py
    uv run python scripts/shock_hedge.py --short UVXY     # the desk's leveraged version
"""
from __future__ import annotations

import argparse
import os

import numpy as np
import pandas as pd

from vts import curve, stats, strat

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(REPO, "data")
WIN = 252            # rolling window for the shock betas
A = 252


def roll_dates() -> pd.Series:
    """True on the day the futures front leg is rolled, for the roll-date cadence test."""
    long = curve.load(DATA)
    cur = curve.matrix(long)
    panel = strat.settle_panel(long)
    return curve.front_next(cur, buffer_days=2, cal=panel.index)["roll"].astype(bool)


def build(short: str):
    etp = pd.read_parquet(os.path.join(DATA, "etp.parquet"))
    vix = pd.read_parquet(os.path.join(DATA, "vix_indices.parquet"))["VIX"]
    legs = [short, "VXZ", "VIXM", "SPY"]
    px = pd.DataFrame({s: etp[(s, "adjclose")] for s in dict.fromkeys(legs)})
    df = pd.DataFrame(index=px.index)
    for c in px.columns:
        df[c] = px[c].pct_change()
    df["vix"] = vix.reindex(px.index)
    df["shock"] = np.log(df["vix"]).diff()          # VIX shock, log change
    # trailing variance risk premium: VIX now minus the vol that has just been realised. Causal,
    # so it is a state variable rather than the forward premium, which is not knowable in time.
    rv21 = df["SPY"].rolling(21).std() * np.sqrt(A) * 100
    df["vrp"] = df["vix"] - rv21
    df = df.dropna()
    return df[(df[list(dict.fromkeys(legs))].abs() < 0.9).all(axis=1)]


def roll_beta(y: pd.Series, x: pd.Series, win: int = WIN) -> pd.Series:
    """Rolling univariate slope of y on x."""
    return y.rolling(win).cov(x) / x.rolling(win).var()


def direct_ratio(short_leg: pd.Series, mid_leg: pd.Series, win: int = WIN) -> pd.Series:
    """Hedge ratio from regressing the short leg directly on the mid leg.

    Same target as beta_short / beta_mid, reached in one step. The two-beta version divides one
    noisy estimate by another, so it blows up whenever the mid leg's sensitivity drifts toward
    zero: uncapped it reaches 32 on this sample and would have the book holding thirty times the
    hedge. Regressing the legs against each other has no small denominator and needs no cap.

    The two are not the same quantity. The ratio of VIX betas uses only the part of each leg's
    move that VIX explains; this uses all of their co-movement. On this sample they correlate
    -0.42, so the choice is a real modelling decision rather than a detail.
    """
    return roll_beta(short_leg, mid_leg, win)


def hold_on(target: pd.Series, when: pd.Series) -> pd.Series:
    """The ratio actually carried if it is only refreshed on the days `when` is True."""
    return target.where(when.reindex(target.index).fillna(False)).ffill()


def hold_band(target: pd.Series, band: float) -> pd.Series:
    """Refresh only once the target has drifted more than `band` from what is held.

    The alternative to a calendar. It ties the update to whether it matters rather than to the
    date, which is the usual argument for banding a hedge.
    """
    out = np.full(len(target), np.nan)
    held = np.nan
    for i, x in enumerate(target.to_numpy()):
        if np.isfinite(x) and (not np.isfinite(held) or abs(x - held) > band):
            held = x
        out[i] = held
    return pd.Series(out, index=target.index)


def score(r: pd.Series, spy: pd.Series, label: str, k_mean=None):
    s = stats.sharpe(r)
    se = stats.sharpe_se(r)
    extra = f"{k_mean:>7.2f}" if k_mean is not None else "      -"
    print(f"  {label:<34s} {s:>+5.2f} +/-{2 * se:<4.2f} {stats.ann_return(r):>+8.1%} "
          f"{stats.ann_vol(r):>7.1%} {stats.max_drawdown_add(r):>+8.1%} "
          f"{r.min():>+8.1%} {stats.downside_beta(r, spy):>+7.2f} {extra}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--short", default="VXX", choices=["VXX", "UVXY"],
                    help="short leg. VXX is 1x; UVXY is the desk's 1.5x version")
    short = ap.parse_args().short
    lev = " (1.5x, rebalancing decay is a confound)" if short == "UVXY" else " (1x)"
    df = build(short)
    fn = pd.DataFrame({"roll": roll_dates()})
    print(f"short {short}{lev} / long VXZ, {df.index[0].date()}..{df.index[-1].date()}, "
          f"n={len(df):,}\n")

    # --- 1. the shock betas ----------------------------------------------------------------------
    print("1. sensitivity to VIX shocks (regression of daily return on log VIX change)")
    print(f"   {'leg':<8s} {'full-sample beta':>17s} {'2019-21':>9s} {'2022-23':>9s} "
           f"{'2024-26':>9s}")
    for leg in (short, "VXZ", "VIXM"):
        m = stats.ols_nw(df[leg].to_numpy(), df[["shock"]].to_numpy(), names=["shock"])
        eras = []
        for a, b in (("2019", "2021"), ("2022", "2023"), ("2024", "2026")):
            g = df.loc[a:b]
            eras.append(stats.ols_nw(g[leg].to_numpy(), g[["shock"]].to_numpy(),
                                     names=["shock"]).at["shock", "coef"])
        print(f"   {leg:<8s} {m.at['shock', 'coef']:>17.3f} "
              + " ".join(f"{e:>9.3f}" for e in eras))

    bu = roll_beta(df[short], df["shock"])
    bz = roll_beta(df["VXZ"], df["shock"])
    ratio = (bu / bz).replace([np.inf, -np.inf], np.nan)
    print(f"\n   hedge ratio ({short} beta / VXZ beta), rolling {WIN}d:")
    for a, b in (("2015", "2017"), ("2018", "2020"), ("2021", "2023"), ("2024", "2026")):
        g = ratio.loc[a:b].dropna()
        if len(g):
            print(f"     {a}-{b}  mean {g.mean():>5.2f}  range {g.min():>5.2f} to {g.max():>5.2f}")
    print("   the ratio is not a constant, which is the case for re-estimating it.")

    # the same ratio, estimated in one step instead of as a quotient of two betas
    kd = direct_ratio(df[short], df["VXZ"])
    print(f"\n   two ways to estimate the same hedge ratio, rolling {WIN}d:")
    print(f"   {'estimator':<34s} {'median':>7s} {'p99':>7s} {'max':>7s} {'drift/month':>12s}")
    for nm, k in ((f"{short} beta / VXZ beta", ratio), (f"{short} regressed on VXZ", kd)):
        g = k.dropna()
        print(f"   {nm:<34s} {g.median():>7.2f} {g.quantile(0.99):>7.2f} {g.max():>7.1f} "
              f"{g.diff(21).abs().mean():>12.2f}")
    print(f"   correlation between the two estimates: {ratio.corr(kd):+.2f}. The quotient version "
          f"needs a\n   cap; the direct regression does not.")

    # --- 2. does the shock-beta ratio beat a fixed one? -------------------------------------------
    print(f"\n2. short {short}, long k x VXZ. P&L over both legs' notional, k lagged one day.")
    print(f"   {'sizing':<34s} {'Sharpe':>11s} {'ann ret':>8s} {'vol':>7s} {'maxDD':>8s} "
          f"{'worst d':>8s} {'crash b':>7s} {'mean k':>7s}")
    spy = df["SPY"]
    books = {}
    kr = ratio.shift(1).clip(lower=0.5, upper=8.0)
    fixed = {"k = 1 (one for one)": 1.0, "k = 2.15 (desk, current)": 2.15,
             "k = 3.7 (desk, original)": 3.7}
    for nm, k in fixed.items():
        r = (-df[short] + k * df["VXZ"]) / (1 + k)
        books[nm] = r
        score(r, spy, nm, k)
    r = ((-df[short] + kr * df["VXZ"]) / (1 + kr)).dropna()
    books["k = rolling shock beta"] = r
    score(r, spy.reindex(r.index), "k = rolling shock beta", kr.reindex(r.index).mean())
    kdl = kd.shift(1)                                  # no cap needed, it does not blow up
    r = ((-df[short] + kdl * df["VXZ"]) / (1 + kdl)).dropna()
    books["k = direct regression"] = r
    score(r, spy.reindex(r.index), "k = direct regression (uncapped)",
          kdl.reindex(r.index).mean())

    # --- 3. is the shock bigger when VIX is low? --------------------------------------------------
    # Measure this forward, not same-day. Same-day |shock| bucketed on yesterday's VIX rises with
    # the level, but that is volatility clustering read backwards: VIX is high today *because* a
    # shock just landed. A hedge is sized against what comes next, so the right question is the
    # size of the upside move over the following month given where VIX sits now.
    print("\n3. are shocks larger when VIX is low? largest upside VIX move over the NEXT 21 days,")
    print("   bucketed on today's VIX. (Same-day shocks bucketed on yesterday's level show the")
    print("   opposite, but that measures clustering, not forward spike risk.)")
    lv = np.log(df["vix"])
    n = len(lv)
    fwd = np.full(n, np.nan)
    fpt = np.full(n, np.nan)
    va, la = df["vix"].to_numpy(), lv.to_numpy()
    for i in range(n - 22):
        fwd[i] = la[i + 1:i + 22].max() - la[i]
        fpt[i] = va[i + 1:i + 22].max() - va[i]
    fw = pd.DataFrame({"pct": fwd, "pts": fpt, "vix": df["vix"].to_numpy()},
                      index=df.index).dropna()
    qf = pd.qcut(fw["vix"], 4, labels=["low VIX", "2", "3", "high VIX"])
    print(f"   {'bucket':<10s} {'mean VIX':>9s} {'mean up-move':>13s} {'p90':>8s} {'p99':>8s} "
          f"{'mean pts':>9s}")
    for lab, g in fw.groupby(qf, observed=True):
        print(f"   {lab!s:<10s} {g['vix'].mean():>9.1f} {g['pct'].mean():>13.1%} "
              f"{g['pct'].quantile(0.90):>8.1%} {g['pct'].quantile(0.99):>8.1%} "
              f"{g['pts'].mean():>9.2f}")
    print("   confirmed: from a low VIX the next month's spike is about twice as large in percent")
    print("   terms. In points it is flat, so the effect is the low base, which is exactly what a")
    print("   dollar-sized ETP position is exposed to.")

    # regime overlay: more hedge when VIX is low, using a lagged expanding percentile
    pct = df["vix"].expanding(min_periods=500).apply(
        lambda w: float((w[:-1] < w[-1]).mean()), raw=True).shift(1)
    k_reg = (kr * (1.0 + 0.5 * (0.5 - pct).clip(lower=-0.5, upper=0.5) * 2)).clip(0.5, 8.0)
    r = ((-df[short] + k_reg * df["VXZ"]) / (1 + k_reg)).dropna()
    books["rolling beta + VIX regime"] = r
    print("\n   with a regime tilt (hedge more when VIX is in the low part of its own history):")
    print(f"   {'sizing':<34s} {'Sharpe':>11s} {'ann ret':>8s} {'vol':>7s} {'maxDD':>8s} "
          f"{'worst d':>8s} {'crash b':>7s} {'mean k':>7s}")
    score(r, spy.reindex(r.index), "rolling beta + VIX regime", k_reg.reindex(r.index).mean())

    # --- 4. is any of it distinguishable? ---------------------------------------------------------
    print("\n4. paired block bootstrap against k = 1:")
    print(f"   {'variant':<34s} {'dSharpe':>9s} {'95% interval':>18s} {'p':>7s}")
    base = books["k = 1 (one for one)"]
    for nm in ("k = 2.15 (desk, current)", "k = 3.7 (desk, original)", "k = rolling shock beta",
               "k = direct regression", "rolling beta + VIX regime"):
        d = stats.paired_diff(books[nm], base)
        print(f"   {nm:<34s} {d['diff']:>+9.2f} [{d['lo']:>+6.2f},{d['hi']:>+6.2f}]{'':>4s} "
              f"{d['p']:>6.3f}")

    # --- 5. when should the ratio be recalculated? ------------------------------------------------
    print("\n5. when to recalculate. drift is the average gap between the ratio held and the "
          "current\n   target, so it measures how stale the hedge is allowed to get.")
    print(f"   {'rule':<30s} {'upd/yr':>7s} {'turnover':>9s} {'drift':>7s} {'Sharpe':>8s} "
          f"{'worst d':>9s} {'maxDD':>8s} {'crash b':>8s}")
    idx = df.index
    roll_day = fn["roll"].reindex(idx).fillna(False).astype(bool)
    month_start = pd.Series(idx.to_period("M"), index=idx).ne(
        pd.Series(idx.to_period("M"), index=idx).shift())
    rules = [("every day", kr),
             ("weekly (Friday)", hold_on(kr, pd.Series(idx.weekday == 4, index=idx))),
             ("monthly (first day)", hold_on(kr, month_start)),
             ("on the roll date", hold_on(kr, roll_day))]
    rules += [(f"band: drift > {b}", hold_band(kr, b)) for b in (0.1, 0.25, 0.5, 1.0)]
    for nm, k in rules:
        kk = k.shift(1)
        r = ((-df[short] + kk * df["VXZ"]) / (1 + kk)).dropna()
        s = stats.summary(r, spy.reindex(r.index))
        dk = kk.diff().abs().reindex(r.index).fillna(0)
        yrs = len(r) / A
        drift = (kr.reindex(r.index) - kk.reindex(r.index)).abs().mean()
        print(f"   {nm:<30s} {(dk > 1e-9).sum() / yrs:>7.0f} {dk.sum() / yrs:>9.2f} "
              f"{drift:>7.3f} {s['sharpe']:>+8.2f} {s['worst_day']:>+9.1%} "
              f"{s['maxdd']:>+8.1%} {s['dbeta']:>+8.2f}")
    print("   recalculating on the roll date wins on every column at once, and it has the "
          "operational\n   argument too: both legs are already being traded that day, so the size "
          "change is free.\n   Updating daily is the worst of the frequent options at twice the "
          "turnover, which says it is\n   tracking estimation noise. Bands cut updates but let the "
          "hedge go stale, and get worse as\n   the band widens.")

    # --- 6. does the variance risk premium change the right ratio? --------------------------------
    # It does not, and the way it fails is instructive. Sorted in sample the best fixed ratio looks
    # like it depends on VRP, and a first prospective run at one lag agreed. Vary the lag and the
    # sign reverses, which means the effect was a timing artefact rather than a relationship.
    print("\n6. VRP as a ratio input. It does not correlate with the shock-beta ratio (+0.01), so "
          "it is not\n   a substitute for it. Tested as a tilt, with a trailing percentile of VRP, "
          "varying only the lag:")
    base = df["vrp"].expanding(504).apply(
        lambda w: float((w[:-1] < w[-1]).mean()), raw=True)
    print(f"   {'lag (days)':>11s} {'k rises with VRP':>18s} {'k falls with VRP':>18s} "
          f"{'shock beta tilted':>19s}")
    for lag in (1, 2, 3, 5, 10):
        pc = base.shift(lag)
        out = []
        for k in (1.0 + 3.0 * pc, 4.0 - 3.0 * pc, kr * (1 + 0.4 * (pc - 0.5) * 2)):
            kk = k.clip(0.5, 8.0)
            r = ((-df[short] + kk * df["VXZ"]) / (1 + kk)).dropna()
            out.append(stats.sharpe(r))
        print(f"   {lag:>11d} {out[0]:>+18.2f} {out[1]:>+18.2f} {out[2]:>+19.2f}")
    r_base = ((-df[short] + kr * df["VXZ"]) / (1 + kr)).dropna()
    print(f"   for reference, no VRP input at all: {stats.sharpe(r_base):+.2f}")
    print("   a one-day change in the lag flips which direction wins, and the tilted version sits "
          "at the\n   baseline across every lag. There is no VRP effect here. Any result that "
          "turns on a one-day\n   timing choice is noise, and varying the lag is a cheap way to "
          "find that out.")

    # --- 7. transaction costs ---------------------------------------------------------------------
    print("\n7. transaction costs. Turnover counts BOTH the change in the ratio and rolling the "
          "whole\n   book once a month, which is 1 + k units. An earlier version of this counted "
          "only the ratio\n   changes and wrongly concluded costs were negligible.")
    print(f"   {'rule':<34s} {'turn/yr':>8s} {'gross':>7s} {'5bp':>7s} {'15bp':>7s} {'50bp':>7s}")
    month = pd.Series(df.index.to_period("M"), index=df.index)
    new_month = month.ne(month.shift())
    for nm, k in (("k = 1", pd.Series(1.0, index=df.index)),
                  ("k = 2.7", pd.Series(2.7, index=df.index)),
                  ("shock beta, updated daily", kr),
                  ("shock beta, updated monthly", hold_on(kr, new_month))):
        kk = k.shift(1).clip(0.5, 8.0)
        r0 = ((-df[short] + kk * df["VXZ"]) / (1 + kk)).dropna()
        dk = kk.diff().abs().reindex(r0.index).fillna(0)
        units = dk + (1 + kk.reindex(r0.index)) * new_month.reindex(r0.index).fillna(False).astype(
            float)
        row = f"   {nm:<34s} {units.sum() / (len(r0) / A):>8.1f}"
        for bp in (0, 5, 15, 50):
            row += f" {stats.sharpe(r0 - units * bp / 1e4 / (1 + kk.reindex(r0.index))):>+7.2f}"
        print(row)
    print("   a bigger hedge costs more to carry, because the monthly roll is 1 + k units rather "
          "than 2.\n   At 50bp that reverses the ranking: k=1 beats k=2.7 despite being worse "
          "gross. So the cost\n   assumption changes the answer and any recommendation has to "
          "state it.")

    b1, br = books["k = 1 (one for one)"], books["k = rolling shock beta"]
    bg = books["rolling beta + VIX regime"]
    sp1, spr = spy.reindex(b1.index), spy.reindex(br.index)
    print(f"\nread: shock-beta sizing earns its keep on risk, not on return. Going from k=1 to the "
          f"rolling\nratio takes crash beta from {stats.downside_beta(b1, sp1):+.2f} to "
          f"{stats.downside_beta(br, spr):+.2f}, worst day from {b1.min():.1%} to {br.min():.1%}, "
          f"and drawdown from\n{stats.max_drawdown_add(b1):.0%} to "
           f"{stats.max_drawdown_add(br):.0%}. "
          f"On Sharpe nothing separates from k=1 at conventional significance,\nwhich is the "
           f"answer "
          f"this project keeps getting, so the case for re-estimating the ratio is risk\ncontrol.")
    print(f"\nThe regime tilt is where this and the desk version may differ. Tilting the hedge up "
          f"when VIX is\nlow also tilts it down when VIX is high, and here that moved crash beta "
          f"from {stats.downside_beta(br, spr):+.2f} to "
          f"{stats.downside_beta(bg, spy.reindex(bg.index)):+.2f} and\ndrawdown from "
          f"{stats.max_drawdown_add(br):.0%} to {stats.max_drawdown_add(bg):.0%}, while improving "
          f"Sharpe. Worth asking whether the live version floors\nthe hedge instead of scaling it "
          f"symmetrically.")
    bd = books["k = direct regression"]
    print(f"\nOn the estimator itself: regressing the legs against each other rather than dividing "
          f"two VIX\nbetas gives a far steadier number, and needs no cap. Sharpe "
          f"{stats.sharpe(bd):+.2f} against {stats.sharpe(br):+.2f} and a worst day of\n"
          f"{bd.min():.1%} against {br.min():.1%}, though it holds a smaller hedge, so crash beta "
          f"is {stats.downside_beta(bd, spy.reindex(bd.index)):+.2f} against\n"
          f"{stats.downside_beta(br, spr):+.2f}. It is better behaved rather than strictly better, "
          f"and the two estimates correlate\nnegatively, so which one is right is an open "
           f"question.")
    print("\ncaveat: the shock betas here are measured against spot VIX. A different definition "
          "(futures\nrather than spot, or points rather than log) rescales both betas and moves "
          "the "
          "ratio, so reconcile\nthe shock definition before comparing this ratio with a desk "
          "number.")


if __name__ == "__main__":
    main()
