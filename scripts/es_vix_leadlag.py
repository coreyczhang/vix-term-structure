"""Does ES order flow LEAD the VIX term structure intraday? (the high-signal question)

Hypothesis: equity order flow moves SPX first, and the VIX futures curve reprices with a lag, so a
causal ES order-flow signal at minute t should predict the VIX front future's return over the next few
minutes, beyond the contemporaneous move. If real, that is a proprietary micro-to-macro link, not a
textbook trade. If null, it is a rigorous null on a hard question.

Data (on F:, the analyst machine, not the repo):
  ES features   F:/czhang/features/ES-2026-04-full/*.parquet  (~549 event windows/day, ts_event_utc,
                order-flow signals ofi_1s, signed_volume_1s, imbalance_l5, activity n_bbo_changes_1s...)
  VIX front     F:/data/databento/VIX_minute/2026*.parquet    (VX.n.0 1-minute close, ~24h)

Method (all causal): align each ES window at time t to the 1-minute VIX grid, take the VIX front
forward return over the next k minutes, and measure the lead-lag. Directional flow (OFI, signed volume,
imbalance) is tested against signed VIX returns (ES buying -> SPX up -> VIX down, so expect negative);
activity (quote/trade intensity) against |VIX return| (vol beget vol). Lead vs lag: compare the
correlation with FUTURE VIX returns to PAST ones; ES leads only if future >> past. Then an out-of-sample
sign-hit split by day. Bar: a signal predicts future intraday VIX beyond the contemporaneous move, OOS.

    uv run python scripts/es_vix_leadlag.py
"""
from __future__ import annotations

import glob

import numpy as np
import pandas as pd

FEAT = "F:/czhang/features/ES-2026-04-full/*.parquet"
VIXDIR = "F:/data/databento/VIX_minute"
DIR_SIG = ["ofi_1s", "signed_volume_1s", "imbalance_l5"]
ACT_SIG = ["n_bbo_changes_1s", "trade_count_1s"]
HOR = [1, 2, 5]                                         # forward horizons, minutes


def load_es():
    files = sorted(glob.glob(FEAT))
    cols = ["ts_event_utc"] + DIR_SIG + ACT_SIG
    dfs = []
    for f in files:
        d = _read(f)
        if d is None or not len(d):
            continue
        keep = [c for c in cols if c in d.columns]
        dfs.append(d[keep])
    es = pd.concat(dfs, ignore_index=True)
    es["t"] = pd.to_datetime(es["ts_event_utc"], utc=True)
    return es.dropna(subset=["t"]).sort_values("t").reset_index(drop=True)


def _read(f, **kw):
    try:
        return pd.read_parquet(f, **kw)
    except Exception:
        return None


def load_vix(dmin, dmax):
    import os
    lo, hi = dmin.strftime("%Y%m%d"), dmax.strftime("%Y%m%d")
    files = [f for f in sorted(glob.glob(os.path.join(VIXDIR, "*.parquet")))
             if lo <= os.path.basename(f)[:8] <= hi]
    dfs = [d for f in files
           if (d := _read(f, columns=["close", "utc_timestamp", "symbol"])) is not None and len(d)]
    v = pd.concat(dfs, ignore_index=True)
    v["t"] = pd.to_datetime(v["utc_timestamp"], utc=True)
    v = v.dropna(subset=["t", "close"]).drop_duplicates("t").set_index("t").sort_index()
    grid = v["close"].resample("1min").last().ffill()   # regular 1-min front-future grid
    return grid


def z(s):
    s = pd.Series(s, dtype="float64")
    return (s - s.mean()) / (s.std(ddof=0) + 1e-12)


def main():
    es = load_es()
    vix = load_vix(es["t"].min() - pd.Timedelta(days=2), es["t"].max() + pd.Timedelta(days=2))
    lr = np.log(vix).diff()                              # 1-min log returns of VX.n.0
    grid = pd.DataFrame({"vix": vix, "r": lr})
    # forward and past cumulative returns at each minute
    for k in HOR:
        grid[f"fwd{k}"] = np.log(grid["vix"].shift(-k) / grid["vix"])
        grid[f"past{k}"] = np.log(grid["vix"] / grid["vix"].shift(k))
    grid = grid.reset_index().rename(columns={"index": "t", "t": "t"})

    m = pd.merge_asof(es, grid, on="t", direction="backward", tolerance=pd.Timedelta("2min")).dropna(subset=["vix"])
    print(f"aligned {len(m):,} ES windows to VIX minutes, {m['t'].dt.date.nunique()} days "
          f"{m['t'].min().date()}..{m['t'].max().date()}\n")

    print("DIRECTIONAL flow vs signed VIX return (ES buying -> VIX down, so negative is the sign):")
    print(f"  {'signal':16s} {'now':>7s} {'fwd1':>7s} {'fwd2':>7s} {'fwd5':>7s} {'past1':>7s}")
    for s in [c for c in DIR_SIG if c in m.columns]:
        zz = z(m[s])
        now = np.corrcoef(zz, m["r"].fillna(0))[0, 1]
        row = f"  {s:16s} {now:>+7.3f}"
        for k in HOR:
            row += f" {np.corrcoef(zz, m[f'fwd{k}'].fillna(0))[0,1]:>+7.3f}"
        row += f" {np.corrcoef(zz, m['past1'].fillna(0))[0,1]:>+7.3f}"
        print(row)

    print("\nACTIVITY vs |VIX return| (does ES intensity precede VIX moves):")
    print(f"  {'signal':16s} {'now':>7s} {'fwd1':>7s} {'fwd2':>7s} {'fwd5':>7s}")
    for s in [c for c in ACT_SIG if c in m.columns]:
        zz = z(m[s])
        now = np.corrcoef(zz, m["r"].abs().fillna(0))[0, 1]
        row = f"  {s:16s} {now:>+7.3f}"
        for k in HOR:
            row += f" {np.corrcoef(zz, m[f'fwd{k}'].abs().fillna(0))[0,1]:>+7.3f}"
        print(row)

    # OOS sign hit for the strongest directional signal at fwd1, split by day
    best = max([c for c in DIR_SIG if c in m.columns],
               key=lambda s: abs(np.corrcoef(z(m[s]), m["fwd1"].fillna(0))[0, 1]))
    m2 = m.dropna(subset=["fwd1"]).copy()
    m2["day"] = m2["t"].dt.date
    days = sorted(m2["day"].unique())
    cut = days[int(len(days) * 0.6)]
    tr, te = m2[m2["day"] <= cut], m2[m2["day"] > cut]
    sign = np.sign(np.corrcoef(z(tr[best]), tr["fwd1"])[0, 1])
    pred = sign * z(te[best])
    hit = float(((pred > 0) == (te["fwd1"] > 0)).mean())
    print(f"\nOOS (train {tr['day'].nunique()}d, test {te['day'].nunique()}d): best directional signal "
          f"'{best}' predicts sign of next-minute VIX return {hit:.1%} of the time (50% = no edge).")
    print("\nread: ES leads the VIX front only if the fwd correlations clearly beat 'now'/'past' and the "
          "OOS hit is above ~52-53%. Otherwise the vol curve is not lagging equity flow at this scale, "
          "and it is a clean null. First pass, one month (Apr 2026), minute grid.")


if __name__ == "__main__":
    main()
