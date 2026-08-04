"""Pull VIX futures (VX) from Databento for the cross-asset step.

Dataset: XCBF.PITCH (Cboe Futures Exchange). Root: VX. Continuous symbology, calendar roll:
VX.c.0 is the front month and VX.c.1 is the next. This pulls three things over the date range
of the ES store:

  1. definition   contract expiries, so we can get days-to-expiry for the constant-maturity blend
  2. ohlcv-1s     1-second bars for the level (close), for front and next
  3. trades + mbp-1 (optional, --flow)  the VX order flow, for the peer flow features

It needs DATABENTO_API_KEY in the environment and makes paid historical requests, so run it
deliberately. It has not been run here, since there is no key in this environment.

    export DATABENTO_API_KEY=...
    uv run --extra databento python scripts/pull_vix_databento.py --start 2026-04-06 --end 2026-04-25
"""
from __future__ import annotations

import argparse
import os


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--start", required=True, help="YYYY-MM-DD, match the ES store window")
    ap.add_argument("--end", required=True, help="YYYY-MM-DD, exclusive")
    ap.add_argument("--out", default="peer_vx", help="output directory for parquet")
    ap.add_argument("--flow", action="store_true", help="also pull trades and mbp-1 for VX.c.0")
    args = ap.parse_args()

    import databento as db  # lazy: only needed for the pull

    key = os.environ.get("DATABENTO_API_KEY")
    if not key:
        raise SystemExit("set DATABENTO_API_KEY in the environment first")
    client = db.Historical(key)
    os.makedirs(args.out, exist_ok=True)

    dataset = "XCBF.PITCH"
    front_next = ["VX.c.0", "VX.c.1"]
    common = {"dataset": dataset, "symbols": front_next, "stype_in": "continuous",
              "start": args.start, "end": args.end}

    # 1. expiries, for days-to-expiry in the constant-maturity blend
    defs = client.timeseries.get_range(schema="definition", **common).to_df()
    defs.to_parquet(os.path.join(args.out, "vx_definition.parquet"))

    # 2. level: 1-second bars, front and next
    lvl = client.timeseries.get_range(schema="ohlcv-1s", **common).to_df()
    lvl.to_parquet(os.path.join(args.out, "vx_ohlcv_1s.parquet"))

    # 3. optional: front-month order flow
    if args.flow:
        front = {"dataset": dataset, "symbols": ["VX.c.0"], "stype_in": "continuous",
                 "start": args.start, "end": args.end}
        client.timeseries.get_range(schema="trades", **front).to_df().to_parquet(
            os.path.join(args.out, "vx_trades.parquet"))
        client.timeseries.get_range(schema="mbp-1", **front).to_df().to_parquet(
            os.path.join(args.out, "vx_mbp1.parquet"))

    print(f"wrote to {args.out}: definition, ohlcv-1s"
          + (", trades, mbp-1" if args.flow else ""))
    print("next: build the constant-maturity level with ofv.peer.constant_maturity_level using "
          "the expiries, then as-of align it to ES event times with ofv.align.asof_align.")


if __name__ == "__main__":
    main()
