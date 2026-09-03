"""Pull the VX (VIX futures) term structure as DAILY bars, for a tradable VRP carry backtest.

We already have front-month VX.n.0 daily (local VIX_minute). What's missing for a real short-vol
carry is the rest of the curve, so we can measure the roll (front vs next / constant-maturity) and
model holding+rolling a contract. This pulls, over the full history:

  1. definition   every listed VX contract and its expiry (to identify front/next by days-to-expiry)
  2. ohlcv-1d     daily open/high/low/close/volume for ALL VX contracts (parent symbology VX.FUT)

Daily bars for the whole curve are small and cheap. Parent symbology (VX.FUT) is used because the
continuous resolver (VX.c/n) has timed out server-side before. All term-structure construction
(front, next, 30-day constant maturity, roll carry) is then done OFFLINE from these two files --
no further API calls -- so you only pay for one pull.

Run it YOURSELF with your own (rotated) Databento key -- this script reads the key from the
environment and I never handle it:

    $env:DATABENTO_API_KEY = '<your key>'                    # PowerShell
    uv run --extra databento python scripts/pull_vix_term.py --start 2018-11-06 --end 2026-08-07

Output: vx_term/vx_definition.parquet, vx_term/vx_ohlcv_1d.parquet (gitignored). Then I'll build
the carry backtest against the real schema. That backtest now lives in scripts/vrp_net.py and
src/vts/strat.py; the old vrp_carry.py is gone.
"""
from __future__ import annotations

import argparse
import os
import time


def _fetch(client, outdir, name, **kw):
    last = None
    for attempt in range(1, 4):
        try:
            print(f"{name}: requesting (attempt {attempt}/3)...", flush=True)
            df = client.timeseries.get_range(**kw).to_df()
            df.to_parquet(os.path.join(outdir, name))
            print(f"wrote {name}: {len(df):,} rows | columns: {list(df.columns)}", flush=True)
            return df
        except Exception as e:  # noqa: BLE001 - retry on any transient pull error
            last = e
            print(f"  {name}: attempt {attempt}/3 failed: {e}", flush=True)
            if attempt < 3:
                time.sleep(5 * attempt)
    print(f"  gave up on {name}: {last}", flush=True)
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--start", default="2018-11-06", help="YYYY-MM-DD (matches local VX.n.0 history)")
    ap.add_argument("--end", default="2026-08-07", help="YYYY-MM-DD, exclusive")
    ap.add_argument("--out", default="vx_term", help="output directory for parquet")
    args = ap.parse_args()

    import databento as db  # lazy: only needed for the pull

    key = os.environ.get("DATABENTO_API_KEY")
    if not key:
        raise SystemExit("set DATABENTO_API_KEY in the environment first (use your own rotated key)")
    client = db.Historical(key)
    os.makedirs(args.out, exist_ok=True)
    print(f"pulling VX term structure (daily) {args.start} to {args.end} into {args.out}/", flush=True)

    base = {"dataset": "XCBF.PITCH", "symbols": ["VX.FUT"], "stype_in": "parent",
            "start": args.start, "end": args.end}
    _fetch(client, args.out, "vx_definition.parquet", schema="definition", **base)
    _fetch(client, args.out, "vx_ohlcv_1d.parquet", schema="ohlcv-1d", **base)

    print("done. next (offline, no API): identify front/next per day by expiry from the definition, "
          "build the 30-day constant-maturity level and the roll, and run the short-vol carry with "
          "the forecast-calm regime filter. Tell me when vx_term/ is populated and I'll write "
          "scripts/vrp_net.py against the real columns.", flush=True)


if __name__ == "__main__":
    main()
