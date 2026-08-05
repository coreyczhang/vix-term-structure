"""Pull VIX futures (VX) from Databento for the cross-asset step.

Dataset: XCBF.PITCH (Cboe Futures Exchange). Root: VX. Uses PARENT symbology (VX.FUT), which
returns every listed VX futures contract in one request. We pick the front and next month by
expiry from the definition schema, rather than relying on the continuous-symbology resolver,
which was timing out server-side (504). This pulls, over the date range of the ES store:

  1. definition   contract expiries, so we can identify front/next and get days-to-expiry
  2. bbo-1s       1-second top of book (bid/ask), all contracts, for the level and spread
                  (matches the local VIX_bbo_1s format already on the research server)
  3. trades + mbp-1 (optional, --flow)  the VX order flow, all contracts (filter to front later)

It needs DATABENTO_API_KEY in the environment and makes paid historical requests, so run it
deliberately. Each schema is saved on its own and retried on transient errors, so a timeout on
one does not lose the others.

    $env:DATABENTO_API_KEY = '...'                          # PowerShell
    uv run --extra databento python scripts/pull_vix_databento.py --start 2026-04-06 --end 2026-04-07 --flow
"""
from __future__ import annotations

import argparse
import os
import time


def _fetch(client, outdir, name, **kw):
    """get_range with a few retries on transient errors; save parquet and print the columns."""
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
    print(f"pulling VX {args.start} to {args.end} into {args.out}/", flush=True)

    base = {"dataset": "XCBF.PITCH", "symbols": ["VX.FUT"], "stype_in": "parent",
            "start": args.start, "end": args.end}

    _fetch(client, args.out, "vx_definition.parquet", schema="definition", **base)
    _fetch(client, args.out, "vx_bbo_1s.parquet", schema="bbo-1s", **base)
    if args.flow:
        _fetch(client, args.out, "vx_trades.parquet", schema="trades", **base)
        _fetch(client, args.out, "vx_mbp1.parquet", schema="mbp-1", **base)

    print("done. next: from the definitions, pick the front and next contract by expiry, blend "
          "their levels to 30 days with ofv.peer.constant_maturity_level, then as-of align to ES "
          "event times with ofv.align.asof_align.", flush=True)


if __name__ == "__main__":
    main()
