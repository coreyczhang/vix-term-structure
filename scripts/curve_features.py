"""Point-in-time VIX term-structure features for the engine, and how to validate them.

This is the reference implementation of the one surviving in-lane contribution: the VIX curve as a
feature. Walk-forward, these add about +0.01 to +0.03 out-of-sample R2 over a proper HAR baseline on a
forward realized-vol forecast (`scripts/curve_feature_wf.py`), biggest at the 21-day horizon. Modest
but real, and unlike the trades it has no cost problem (a feature feeds a model at low turnover).

FEATURES (each computed from data known as of that day's close):
  vix_level   front VIX future price (the market's ~1-month vol forecast)
  slope       next minus front, in vol points (contango steepness; the roll-down driver)
  slope_pct   slope / front (steepness scaled by level)
  curvature   front - 2*second + third (the bend in the curve)
  premium     front minus trailing 21-day realized vol of the underlying (the variance premium)

POINT-IN-TIME RULE (the thing that matters for the engine):
  Every value is stamped as known at that day's close. For a decision on day t+1 you must use the value
  from day t or earlier -- never same-bar. This script emits the raw as-of-close series; the consumer
  lags it to the decision horizon. `curve_feature_wf.py` already aligns them to a forward target with
  no lookahead, which is why its numbers are honest.

PRODUCTIONIZE ON THE FIRM PIPELINE:
  1. Compute these on the firm's clean VIX-futures curve and its own realized-vol series, on the same
     daily cadence and point-in-time discipline as the existing features (stamp = after the settle).
  2. Add them to the existing production model and measure INCREMENTAL out-of-sample value on the firm's
     target (forward vol / drawdown / sizing), walk-forward. Bar: they must add over the current feature
     set, not just look good alone. Hold the standing cross-regime discipline.
  3. If they clear it, they feed risk-aware sizing and regime detection. If not, they do not ship.

    uv run python scripts/curve_features.py            # compute + summary, writes feat/ (gitignored)
"""
from __future__ import annotations

import argparse
import json
import os
import re

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VXDIR = os.path.join(REPO, "vx_term")
MONTHLY = re.compile(r"^VX/[FGHJKMNQUVXZ][0-9]$")
ROLL = 3
A = 252
SQ = np.sqrt(A)


def curve_levels():
    dfd = pd.read_parquet(os.path.join(VXDIR, "vx_definition.parquet"),
                          columns=["instrument_id", "raw_symbol", "expiration"])
    dfd = dfd[dfd["raw_symbol"].astype(str).str.match(MONTHLY)]
    expd = pd.to_datetime(dfd.dropna(subset=["expiration"]).groupby("instrument_id")["expiration"]
                          .first()).dt.strftime("%Y%m%d").to_dict()
    dfo = pd.read_parquet(os.path.join(VXDIR, "vx_ohlcv_1d.parquet"),
                          columns=["instrument_id", "close", "volume", "symbol"])
    dfo = dfo[dfo["symbol"].astype(str).str.match(MONTHLY)].copy()
    dfo["date"] = pd.to_datetime(dfo.index).strftime("%Y%m%d")
    dfo = dfo[dfo["instrument_id"].isin(expd)]
    dfo["exp"] = dfo["instrument_id"].map(expd)
    dfo = dfo.sort_values("volume").groupby(["date", "exp"], as_index=False).last()
    dates = sorted(dfo["date"].unique())
    by_date = {d: sorted([e for e in g["exp"].tolist() if e > d]) for d, g in dfo.groupby("date")}
    close = {(r.date, r.exp): r.close for r in dfo.itertuples()}
    n = len(dates)
    L = np.full((n, 3), np.nan)
    for i, d in enumerate(dates):
        exps = by_date[d]
        if not exps:
            continue
        dte = [(pd.Timestamp(e) - pd.Timestamp(d)).days for e in exps]
        fi = next((j for j in range(len(exps)) if dte[j] > ROLL), 0)
        for k in range(3):
            if fi + k < len(exps):
                L[i, k] = close[(d, exps[fi + k])]
    return pd.to_datetime(dates), L


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default=os.path.join(REPO, "feat", "curve_features.parquet"))
    args = ap.parse_args()

    idx, L = curve_levels()
    f = pd.DataFrame(index=idx)
    f["vix_level"] = L[:, 0]
    f["slope"] = L[:, 1] - L[:, 0]
    f["slope_pct"] = (L[:, 1] - L[:, 0]) / L[:, 0]
    f["curvature"] = L[:, 0] - 2 * L[:, 1] + L[:, 2]

    D = json.loads(re.search(r"var DATA=(\{.*?\});",
        open(os.path.join(REPO, "web", "sizing.html"), encoding="utf-8").read()).group(1))
    es = pd.Series(D["r"], index=pd.to_datetime(D["dates"], format="%Y%m%d"), dtype="float64").sort_index()
    rv21 = (es.rolling(21).std() * SQ * 100).reindex(idx)          # trailing realized vol, causal
    f["premium"] = f["vix_level"] - rv21
    f = f.dropna(subset=["vix_level"])

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    f.to_parquet(args.out)
    print(f"computed {len(f)} days of point-in-time curve features {f.index[0].date()}..{f.index[-1].date()}")
    print(f"wrote {os.path.relpath(args.out, REPO)} (gitignored)\n")
    print("summary (each stamped as known at the day's close; lag before use in a decision):")
    print(f["vix_level slope slope_pct curvature premium".split()].describe().loc[["mean", "std", "min", "max"]]
          .round(3).to_string())
    print("\nvalidation: scripts/curve_feature_wf.py runs the walk-forward. On the firm pipeline, add "
          "these to the production model and require incremental OOS value over the existing feature set.")


if __name__ == "__main__":
    main()
