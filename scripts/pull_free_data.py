"""Pull the whole dataset from free public sources. No vendor key, no paid request.

Everything in this project used to need a Databento key, which meant nobody could check the
numbers without paying. They can now. Cboe publishes the official per-contract VIX futures
settlements, volume and open interest for free, and the VIX index family with it; Yahoo covers the
ETPs and SPY. That is enough to rebuild the entire term structure from scratch.

Two things this buys beyond reproducibility:

  1. History. The Cboe futures archive starts in 2013, so the curve now spans the Aug-2015 spike,
     Feb-2018 (Volmageddon), Mar-2020, Aug-2024 and Apr-2025. The old ETP result sat on a calm
     2023-2026 window, which was the single biggest caveat in docs/TERM_STRUCTURE.md.
  2. Open interest. Per-contract OI is what a crowding hypothesis needs, and it is what lets us
     ask why the carry decayed after 2023 instead of just noting that it did.

    uv run python scripts/pull_free_data.py            # ~5MB, cached; re-runs are free
"""
from __future__ import annotations

import argparse
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from vts import cboe, yahoo

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(REPO, "data")
RAW = os.path.join(DATA, "raw")

# SPY is the ES proxy for realized vol and the equity-beta test. The ETPs are the traded wrapper:
# VXX rides the front of the curve, VIXM/VXZ the middle, SVXY is the inverse (it is in here as the
# Feb-2018 exhibit -- it lost ~90% in a day and is the reason this project trades the shape).
TICKERS = ("SPY", "^VIX", "VXX", "VIXM", "VXZ", "SVXY")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--start-year", type=int, default=2013)
    ap.add_argument("--end-year", type=int, default=2027)
    args = ap.parse_args()
    os.makedirs(DATA, exist_ok=True)

    print("VX futures curve (Cboe, per-contract settlements)")
    vx = cboe.fetch_curve(args.start_year, args.end_year, os.path.join(RAW, "vx"))
    miss = vx.attrs.get("missing", [])
    vx.to_parquet(os.path.join(DATA, "vx_curve.parquet"))
    print(f"  {len(vx):,} contract-days, {vx['expiry'].nunique()} contracts, "
          f"{vx['date'].min().date()}..{vx['date'].max().date()}")
    print(f"  settle, volume and open interest per contract; {len(miss)} expiries unavailable"
          + (f" (first {miss[0]}, last {miss[-1]})" if miss else ""))

    print("\nVIX index family (Cboe)")
    idx = cboe.fetch_indices(os.path.join(RAW, "idx"))
    idx.to_parquet(os.path.join(DATA, "vix_indices.parquet"))
    cov = ", ".join(f"{c} from {idx[c].first_valid_index().date()}" for c in idx.columns)
    print(f"  {len(idx):,} days, {idx.index.min().date()}..{idx.index.max().date()}")
    print(f"  {cov}")

    print("\nETPs and underlying (Yahoo, split/dividend adjusted)")
    got = yahoo.fetch_many(TICKERS, os.path.join(RAW, "yahoo"))
    panel = pd.concat({k: v for k, v in got.items()}, axis=1)
    panel.to_parquet(os.path.join(DATA, "etp.parquet"))
    for k, v in got.items():
        print(f"  {k:6s} {len(v):>5,} days  {v.index.min().date()}..{v.index.max().date()}")
    if missing_t := [t for t in TICKERS if t not in got]:
        print(f"  unavailable: {', '.join(missing_t)}")

    print("\nwrote data/ (gitignored): vx_curve.parquet, vix_indices.parquet, etp.parquet")
    print("raw responses cached under data/raw/, so re-running costs nothing")


if __name__ == "__main__":
    main()
