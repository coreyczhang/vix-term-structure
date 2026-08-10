"""Pull ES front-month MBP-10 (10-level book) for the execution-fill simulator.

The execution-timing result (~29% less vol traded through, FINDINGS section 3/10) is measured at
the feature level. To turn it into realized fills / basis points we need to WALK a real book: an
order-book replay of a parent order scheduled uniformly vs tilted to the forecast-calm windows,
with POV sizing, measuring implementation shortfall.

We hold raw ES MBO locally, but hand-reconstructing the CME book stalled at ~78% L1 accuracy
(subtle Trade/Fill/aggressor normalization). Rather than ship a subtly-wrong book into a P&L, we
let Databento reconstruct it server-side: the mbp-10 schema IS the 10-level book, correct by
construction. We pull just the front contract (ESM6, June-2026) over the days we have MBO for.

Run it YOURSELF with your Databento key (this script reads it from the environment; I never handle
it). mbp-10 event-level for one contract over ~1 week is moderate but not tiny.

    $env:DATABENTO_API_KEY = '<your key>'
    uv run --extra databento python scripts/pull_es_mbp10.py --start 2026-05-11 --end 2026-05-17

Output: es_mbp10/es_mbp10.parquet (gitignored). Then scripts/exec_sim.py builds the fill sim.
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
        except Exception as e:  # noqa: BLE001
            last = e
            print(f"  {name}: attempt {attempt}/3 failed: {e}", flush=True)
            if attempt < 3:
                time.sleep(5 * attempt)
    print(f"  gave up on {name}: {last}", flush=True)
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--start", default="2026-05-11", help="YYYY-MM-DD (days we hold ES MBO for)")
    ap.add_argument("--end", default="2026-05-17", help="YYYY-MM-DD, exclusive")
    ap.add_argument("--symbol", default="ESM6", help="front ES outright for the window")
    ap.add_argument("--out", default="es_mbp10", help="output directory")
    args = ap.parse_args()

    import databento as db  # lazy

    key = os.environ.get("DATABENTO_API_KEY")
    if not key:
        raise SystemExit("set DATABENTO_API_KEY in the environment first (use your own key)")
    client = db.Historical(key)
    os.makedirs(args.out, exist_ok=True)
    print(f"pulling {args.symbol} mbp-10 {args.start}..{args.end} into {args.out}/", flush=True)

    _fetch(client, args.out, "es_mbp10.parquet", dataset="GLBX.MDP3", schema="mbp-10",
           symbols=[args.symbol], stype_in="raw_symbol", start=args.start, end=args.end)

    print("done. next (offline): scripts/exec_sim.py replays this book, schedules a parent order "
          "uniformly vs tilted to forecast-calm windows with POV sizing, and reports realized "
          "implementation shortfall in basis points for the two schedules.", flush=True)


if __name__ == "__main__":
    main()
