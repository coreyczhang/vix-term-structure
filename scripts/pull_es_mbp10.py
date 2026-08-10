"""Pull ES front-month MBP-10 (10-level book) for the execution-fill simulator.

The execution-timing result (~29% less vol traded through, FINDINGS section 3/10) is measured at
the feature level. To turn it into realized fills / basis points we replay a real book: a parent
order scheduled uniformly vs tilted to the forecast-calm windows, POV-sized, measuring shortfall.

We hold raw ES MBO locally, but hand-reconstructing the CME book stalled at ~78% L1 accuracy, so we
let Databento reconstruct it server-side (mbp-10 IS the 10-level book, correct by construction).

Sizing: full-session ES mbp-10 is >5 GB/day, so by default we pull ONE regular-trading-hours session
(one contract) and STREAM it straight to a .dbn.zst file (path=...) rather than into memory -- enough
to build and validate the fill sim. Widen later once the mechanics are proven.

Run it YOURSELF with your Databento key (read from the environment; I never handle it):

    $env:DATABENTO_API_KEY = '<your key>'
    uv run --extra databento python scripts/pull_es_mbp10.py            # one RTH session, ~2026-05-14
    # widen: --start 2026-05-13T13:30 --end 2026-05-15T20:00

Output: es_mbp10/es_mbp10.dbn.zst (gitignored). Then scripts/exec_sim.py replays it.
"""
from __future__ import annotations

import argparse
import os
import time


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    # default = one RTH session on 2026-05-14 (CDT 08:30-15:00 = 13:30-20:00 UTC)
    ap.add_argument("--start", default="2026-05-14T13:30:00", help="UTC start (date or timestamp)")
    ap.add_argument("--end", default="2026-05-14T20:00:00", help="UTC end, exclusive")
    ap.add_argument("--symbol", default="ESM6", help="front ES outright for the window")
    ap.add_argument("--out", default="es_mbp10", help="output directory")
    args = ap.parse_args()

    import databento as db  # lazy

    key = os.environ.get("DATABENTO_API_KEY")
    if not key:
        raise SystemExit("set DATABENTO_API_KEY in the environment first (use your own key)")
    client = db.Historical(key)
    os.makedirs(args.out, exist_ok=True)
    path = os.path.join(args.out, "es_mbp10.dbn.zst")
    print(f"streaming {args.symbol} mbp-10 {args.start}..{args.end} -> {path}", flush=True)

    last = None
    for attempt in range(1, 4):
        try:
            client.timeseries.get_range(
                dataset="GLBX.MDP3", schema="mbp-10", symbols=[args.symbol],
                stype_in="raw_symbol", start=args.start, end=args.end, path=path)  # streams to disk
            mb = os.path.getsize(path) / 1024**2
            print(f"done: wrote {path} ({mb:.0f} MB). next: scripts/exec_sim.py replays it.", flush=True)
            return
        except Exception as e:  # noqa: BLE001
            last = e
            print(f"  attempt {attempt}/3 failed: {e}", flush=True)
            if attempt < 3:
                time.sleep(5 * attempt)
    raise SystemExit(f"pull failed: {last}")


if __name__ == "__main__":
    main()
