"""Is this trade correlated with the market, and is it actually a hedge?

Short vol is long equity risk wearing a different hat: you get paid while markets are calm and you
pay when they fall. So a short-vol book should be *positively* correlated with the S&P, and the
1:1 calendar spread is. It only turns into a hedge once the long leg is big enough to flip the
sign, which is what the desk's higher ratios do.

Two things a single correlation number hides, both reported here:

  asymmetry   correlation in down markets is not correlation in up markets. For short vol the
              downside number is always the worse one, which is the whole problem with using it
              as a diversifier.
  crash beta  beta on the S&P's worst 5% of days. A book can look uncorrelated on average and
              still be badly long equity risk exactly when that matters.

    uv run python scripts/market_correlation.py
"""
from __future__ import annotations

import os

import pandas as pd

from vts import curve, stats, strat

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(REPO, "data")
HDR = (f"  {'book':<28s} {'corr':>7s} {'beta':>7s} {'crash b':>8s} {'corr up':>8s} "
       f"{'corr dn':>8s} {'worst 5%':>9s}")


def row(name: str, r: pd.Series, bench: pd.Series):
    d = pd.concat([r.rename("r"), bench.rename("b")], axis=1).dropna()
    up, dn = d[d["b"] > 0], d[d["b"] < 0]
    cut = d["b"].quantile(0.05)
    print(f"  {name:<28s} {d['r'].corr(d['b']):>+7.2f} {stats.beta(d['r'], d['b']):>+7.2f} "
          f"{stats.downside_beta(d['r'], d['b']):>+8.2f} {up['r'].corr(up['b']):>+8.2f} "
          f"{dn['r'].corr(dn['b']):>+8.2f} {d[d['b'] <= cut]['r'].mean():>+8.2%}")


def main():
    long = curve.load(DATA)
    cur = curve.matrix(long)
    panel = strat.settle_panel(long)
    sel = curve.select(cur, range(3), buffer_days=2, cal=panel.index)
    etp = pd.read_parquet(os.path.join(DATA, "etp.parquet"))
    spy = etp[("SPY", "adjclose")].pct_change().reindex(sel.index)

    print(f"futures, {sel.index[0].date()}..{sel.index[-1].date()}, against SPY daily returns\n")
    print(HDR)
    naked = strat.run(panel, strat.naked_short(panel, sel.rename(
        columns={"exp_0": "f_exp"})))["ret"]
    row("naked short front", naked, spy)
    for h in (1.0, 1.2, 1.4):
        row(f"calendar spread, ratio {h}",
            strat.run(panel, strat.pair_spread(panel, sel, 0, 1, h))["ret"], spy)

    px = pd.DataFrame({s: etp[(s, "adjclose")] for s in ("VXX", "VXZ", "UVXY", "SPY")})
    px = px.pct_change().dropna()
    px = px[(px.abs() < 0.9).all(axis=1)]
    print(f"\nETP structures, {px.index[0].date()}..{px.index[-1].date()}\n")
    print(HDR)
    for k in (1.0, 2.15, 3.4):
        row(f"short VXX / +{k} VXZ", (-px["VXX"] + k * px["VXZ"]) / (1 + k), px["SPY"])
    for k in (2.15, 3.4):
        row(f"short UVXY / +{k} VXZ", (-px["UVXY"] + k * px["VXZ"]) / (1 + k), px["SPY"])
    print("\n  reference legs")
    row("long VXX (a real hedge)", px["VXX"], px["SPY"])
    row("long VXZ", px["VXZ"], px["SPY"])

    print("\nread: the 1:1 calendar spread is NOT a hedge. It correlates +0.65 with the S&P, "
          "because\nshort vol is long equity risk: you collect while markets are calm and pay when "
          "they fall. It\ncarries an eighth of a naked short's crash exposure, which is a much "
          "smaller claim than being\nnegatively correlated.")
    print("\nIt only becomes a hedge once the long leg is big enough to flip the sign. Ratio 1.4 "
          "on "
          "the\nfutures is roughly market-neutral (corr +0.03, crash beta -0.10). Short VXX "
          "against "
          "3.4 VXZ is\ngenuinely negative: corr -0.31, crash beta -0.48, and it averages +0.90% on "
          "the S&P's worst 5%\nof days. So a shock-beta ratio in that range buys a hedge, and pays "
          "for it out of the carry.")
    print("\nWatch the asymmetry. For every short-vol book here the downside correlation is worse "
          "than the\nupside one: the 1:1 spread is +0.35 with up days and +0.63 with down days. It "
          "participates less\nin rallies than in selloffs, which is the opposite of what a "
          "diversifier should do, and a single\nfull-sample correlation hides it entirely.")


if __name__ == "__main__":
    main()
