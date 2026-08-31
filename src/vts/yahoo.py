"""Daily total-return-adjusted prices for the equity and ETP legs, free and keyless.

Covers the underlying (SPY as the ES proxy, for realized vol and the equity-beta test) and the vol
ETPs where the actual traded wrapper is wanted rather than the synthetic replica built from the
futures curve in `curve.py`. The synthetic carries the longer, cleaner history; the traded prices
are the check on it.
"""
from __future__ import annotations

import json
import os
import time

import pandas as pd
import requests

CHART = ("https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
         "?period1=0&period2=9999999999&interval=1d&events=div%2Csplit")

UA = {"User-Agent": "Mozilla/5.0 (research; github.com/CoreyZhang76/vix-term-structure)"}


def fetch(sym: str, rawdir: str, timeout: int = 45) -> pd.DataFrame | None:
    """One symbol's full daily history: open/high/low/close plus split/dividend-adjusted close."""
    cache = os.path.join(rawdir, f"{sym.replace('^', '_')}.json")
    if os.path.exists(cache) and os.path.getsize(cache) > 0:
        with open(cache, encoding="utf-8") as fh:
            blob = json.load(fh)
    else:
        r = requests.get(CHART.format(sym=sym), headers=UA, timeout=timeout)
        if r.status_code in (403, 404):
            return None
        r.raise_for_status()
        blob = r.json()
        os.makedirs(rawdir, exist_ok=True)
        with open(cache, "w", encoding="utf-8") as fh:
            json.dump(blob, fh)
        time.sleep(0.4)

    res = (blob.get("chart") or {}).get("result")
    if not res:
        return None
    res = res[0]
    idx = pd.to_datetime(pd.Series(res["timestamp"]), unit="s", utc=True).dt.tz_convert(
        "America/New_York").dt.normalize().dt.tz_localize(None)
    q = res["indicators"]["quote"][0]
    out = pd.DataFrame({k: q.get(k) for k in ("open", "high", "low", "close", "volume")},
                       index=idx)
    adj = (res["indicators"].get("adjclose") or [{}])[0].get("adjclose")
    out["adjclose"] = adj if adj is not None else out["close"]
    return out[~out.index.duplicated(keep="last")].sort_index().dropna(subset=["close"])


def fetch_many(syms, rawdir: str) -> dict[str, pd.DataFrame]:
    got = {}
    for s in syms:
        df = fetch(s, rawdir)
        if df is not None and not df.empty:
            got[s] = df
    return got
