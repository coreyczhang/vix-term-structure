"""Pull VIX options (the implied-vol surface): the next frontier beyond the futures curve.

The VIX FUTURES curve is picked over: the calendar carry decayed after 2023, the curvature trade is a
cost mirage, regime conditioning does not rescue it, and weekly futures are delisted. The next real
frontier is the VIX OPTIONS surface, which the futures curve does not contain:

  - the term structure of *implied* vol (each expiry's IV, not just the futures price),
  - the skew, i.e. how richly the market prices crash protection (out-of-the-money puts/calls),
  - vol-of-vol (how much the whole surface moves), a proxy for VVIX.

Surface-based ideas to test offline once this is pulled: is the skew systematically rich (a crash-hedge
overlay), does the IV term-structure slope predict anything the futures slope does not, and can a
defined-risk options structure harvest the premium with a capped tail (the tail hedge the futures trade
lacked).

This pulls, over a chosen window:
  1. definition   every listed VIX option (root VIX): strike, expiry, call/put, contract id
  2. ohlcv-1d     daily open/high/low/close/volume per option contract

Everything downstream (implied vol from each price using the matching VIX future as the forward, skew,
term structure) is then built OFFLINE from these two files, so you pay for one pull.

IMPORTANT, read before running:
  - VIX options live on OPRA, which is LARGE and metered. Do NOT pull full history first. Start with a
    SHORT window (the default is one recent year) to gauge contract count, size, and cost.
  - Verify the dataset and parent symbol against your Databento catalog. Best guess is dataset
    "OPRA.PILLAR" with parent symbol "VIX.OPT" (stype_in="parent"); the exact names can differ, and the
    script prints what it used so you can adjust. Pull the definition FIRST (small) to confirm the
    symbology resolves before requesting ohlcv.
  - You will also need the VIX futures already in vx_term/ as the forward for each expiry when computing
    implied vol offline; no extra pull needed for that.

Run it YOURSELF with your own (rotated) key; this script reads the key from the environment and never
exposes it:

    $env:DATABENTO_API_KEY = '<your key>'                         # PowerShell
    uv run --extra databento python scripts/pull_vix_options.py --start 2024-08-01 --end 2025-08-01
    uv run --extra databento python scripts/pull_vix_options.py --definition-only   # cheap dry run first

Output: vix_opt/vix_opt_definition.parquet, vix_opt/vix_opt_ohlcv_1d.parquet (gitignored). Tell me when
vix_opt/ is populated and I will build the surface (implied vol, skew, IV term structure) offline.
"""
from __future__ import annotations

import argparse
import os
import time

DATASET = "OPRA.PILLAR"          # verify in your catalog; VIX options are disseminated on OPRA
PARENT = "VIX.OPT"               # parent symbology for all VIX option contracts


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
    ap.add_argument("--start", default="2024-08-01", help="YYYY-MM-DD (keep the first pull short)")
    ap.add_argument("--end", default="2025-08-01", help="YYYY-MM-DD, exclusive")
    ap.add_argument("--out", default="vix_opt", help="output directory for parquet")
    ap.add_argument("--definition-only", action="store_true",
                    help="pull only the (small) definition to confirm symbology and count contracts")
    args = ap.parse_args()

    import databento as db  # lazy: only needed for the pull

    key = os.environ.get("DATABENTO_API_KEY")
    if not key:
        raise SystemExit("set DATABENTO_API_KEY in the environment first (use your own rotated key)")
    client = db.Historical(key)
    os.makedirs(args.out, exist_ok=True)
    base = {"dataset": DATASET, "symbols": [PARENT], "stype_in": "parent",
            "start": args.start, "end": args.end}
    print(f"pulling VIX options {args.start} to {args.end} from {DATASET} / {PARENT} into {args.out}/",
          flush=True)

    dfd = _fetch(client, args.out, "vix_opt_definition.parquet", schema="definition", **base)
    if dfd is not None:
        print(f"  definition resolved: {len(dfd):,} contract-rows. Inspect strike/expiry coverage "
              f"before pulling ohlcv (OPRA is metered).", flush=True)
    if args.definition_only:
        print("definition-only run complete; re-run without --definition-only to pull daily bars.",
              flush=True)
        return
    _fetch(client, args.out, "vix_opt_ohlcv_1d.parquet", schema="ohlcv-1d", **base)
    print("done. next (offline, no API): compute implied vol per contract using the matching VIX future "
          "as the forward, then build the skew and the IV term structure and test the surface ideas.",
          flush=True)


if __name__ == "__main__":
    main()
