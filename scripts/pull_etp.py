"""Pull VXX and VIXM daily bars for the liquid ETF version of the VIX term-structure trade.

The futures calendar spread (short front / long next) works but pays two-leg costs. VXX (iPath Series
B, front ~1-2 month VIX futures) and VIXM (ProShares mid-term, ~4-7 month) let us run the same
short-front / long-mid term-structure trade in liquid ETFs, sidestepping the futures' depth and
two-leg cost problem. Short VXX earns the fast front-month roll; long VIXM hedges the vol-level.

These are US equities, a different Databento dataset than the CME/Cboe futures the firm's plan
covers -- if US equities are not entitled, this fails and we need another source. Daily bars are
tiny.

Run it YOURSELF with your key (read from the environment; I never handle it):

    $env:DATABENTO_API_KEY = '<your key>'
    uv run --extra databento python scripts/pull_etp.py

Output: etp/etp_ohlcv_1d.parquet (gitignored). If the dataset code errors, paste it and I'll adjust.
"""
from __future__ import annotations

import argparse
import os
import time


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--start", default="2023-03-28", help="YYYY-MM-DD (DBEQ.BASIC starts 2023-03-28)")
    ap.add_argument("--end", default="2026-08-07", help="YYYY-MM-DD, exclusive")
    ap.add_argument("--dataset", default="DBEQ.BASIC", help="US equities dataset (adjust if it errors)")
    ap.add_argument("--symbols", default="VXX,VIXM,VXZ",
                    help="comma-separated tickers: VXX (front), VIXM + VXZ (mid-term)")
    ap.add_argument("--out", default="etp", help="output directory")
    args = ap.parse_args()

    import databento as db  # lazy

    key = os.environ.get("DATABENTO_API_KEY")
    if not key:
        raise SystemExit("set DATABENTO_API_KEY in the environment first (use your own key)")
    client = db.Historical(key)
    os.makedirs(args.out, exist_ok=True)
    syms = [s.strip() for s in args.symbols.split(",")]
    path = os.path.join(args.out, "etp_ohlcv_1d.parquet")
    print(f"pulling {syms} daily bars {args.start}..{args.end} from {args.dataset}", flush=True)

    last = None
    for attempt in range(1, 4):
        try:
            df = client.timeseries.get_range(
                dataset=args.dataset, schema="ohlcv-1d", symbols=syms,
                stype_in="raw_symbol", start=args.start, end=args.end).to_df()
            df.to_parquet(path)
            print(f"wrote {path}: {len(df):,} rows | columns: {list(df.columns)}", flush=True)
            print("next: scripts/etp_term_structure.py builds the short-VXX / long-VIXM trade.", flush=True)
            return
        except Exception as e:  # noqa: BLE001
            last = e
            print(f"  attempt {attempt}/3 failed: {e}", flush=True)
            if attempt < 3:
                time.sleep(5 * attempt)
    raise SystemExit(f"pull failed: {last}  (if it is an entitlement/dataset error, tell me the "
                     f"message and I will switch the dataset or source)")


if __name__ == "__main__":
    main()
