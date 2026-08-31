"""The VX futures curve from Cboe's free public archive: no vendor key, fully reproducible.

Cboe publishes one CSV per VIX futures contract covering that contract's whole life, with the
official daily *settlement* (not just a close), volume, and open interest. That is a better
backtest input than a vendor's close print -- settlement is the price the exchange marks
positions at, and it is what a roll actually transacts against. Open interest comes free with
it, which is what lets us test whether the carry decay is crowding.

    https://cdn.cboe.com/data/us/futures/market_statistics/historical_data/VX/VX_<expiry>.csv

The archive covers expiries from 2013 on (earlier dates return 403). Raw CSVs are cached under
data/raw/vx/ so a re-run costs nothing.

Contract spec, for the record: VIX futures settle on the Wednesday 30 days before the third
Friday of the *following* month, so that the contract's 30-day window lines up exactly with the
SPX options the VIX index is computed from. When that Wednesday is an exchange holiday it moves
one business day earlier, which is why we probe a small window around the computed date.
"""
from __future__ import annotations

import datetime as dt
import io
import os
import time

import pandas as pd
import requests

VX_URL = "https://cdn.cboe.com/data/us/futures/market_statistics/historical_data/VX/VX_{d}.csv"
IDX_URL = "https://cdn.cboe.com/api/global/us_indices/daily_prices/{sym}_History.csv"

# The Cboe index family that is itself a VIX term structure: 9-day, 1-month, 3-month, 6-month,
# 1-year. Free, and deeper history than the futures archive.
INDICES = ("VIX9D", "VIX", "VIX3M", "VIX6M", "VIX1Y")

UA = {"User-Agent": "vix-term-structure research (github.com/CoreyZhang76/vix-term-structure)"}


def third_friday(year: int, month: int) -> dt.date:
    first = dt.date(year, month, 1)
    return first + dt.timedelta(days=(4 - first.weekday()) % 7 + 14)


def vx_expiry(year: int, month: int) -> dt.date:
    """Standard final settlement date for the VX contract of `year`/`month`."""
    ny, nm = (year + 1, 1) if month == 12 else (year, month + 1)
    return third_friday(ny, nm) - dt.timedelta(days=30)


def _get(url: str, cache: str, timeout: int = 30) -> bytes | None:
    """Fetch with an on-disk cache. Returns None on 403/404 (not available)."""
    if os.path.exists(cache) and os.path.getsize(cache) > 0:
        with open(cache, "rb") as fh:
            return fh.read()
    r = requests.get(url, headers=UA, timeout=timeout)
    if r.status_code in (403, 404):
        return None
    r.raise_for_status()
    os.makedirs(os.path.dirname(cache), exist_ok=True)
    with open(cache, "wb") as fh:
        fh.write(r.content)
    time.sleep(0.15)  # be a polite guest on a free CDN
    return r.content


def fetch_contract(expiry: dt.date, rawdir: str, probe: int = 2):
    """One contract's full history. Probes a few days earlier for holiday-shifted expiries."""
    for back in range(probe + 1):
        d = (expiry - dt.timedelta(days=back)).isoformat()
        blob = _get(VX_URL.format(d=d), os.path.join(rawdir, f"VX_{d}.csv"))
        if blob is None:
            continue
        df = pd.read_csv(io.BytesIO(blob))
        if df.empty:
            continue
        df.columns = [c.strip().lower().replace(" ", "_") for c in df.columns]
        df = df.rename(columns={"trade_date": "date", "total_volume": "volume"})
        df["date"] = pd.to_datetime(df["date"])
        df["expiry"] = pd.Timestamp(d)
        keep = ["date", "expiry", "open", "high", "low", "close", "settle", "volume",
                "open_interest"]
        return df[[c for c in keep if c in df.columns]]
    return None


def fetch_curve(start_year: int, end_year: int, rawdir: str) -> pd.DataFrame:
    """Every monthly VX contract with an expiry in [start_year, end_year]. Long format."""
    frames, missing = [], []
    for y in range(start_year, end_year + 1):
        for m in range(1, 13):
            exp = vx_expiry(y, m)
            df = fetch_contract(exp, rawdir)
            if df is None:
                missing.append(exp.isoformat())
            else:
                frames.append(df)
    if not frames:
        raise RuntimeError("no VX contracts fetched; check network access to cdn.cboe.com")
    out = pd.concat(frames, ignore_index=True).sort_values(["date", "expiry"])
    out.attrs["missing"] = missing
    return out.reset_index(drop=True)


def fetch_indices(rawdir: str, syms=INDICES) -> pd.DataFrame:
    """The Cboe VIX index family, wide by symbol, closes only."""
    cols = {}
    for s in syms:
        blob = _get(IDX_URL.format(sym=s), os.path.join(rawdir, f"{s}_History.csv"))
        if blob is None:
            continue
        df = pd.read_csv(io.BytesIO(blob))
        df.columns = [c.strip().upper() for c in df.columns]
        idx = pd.to_datetime(df["DATE"], format="mixed")
        cols[s] = pd.Series(pd.to_numeric(df["CLOSE"], errors="coerce").to_numpy(), index=idx)
    return pd.DataFrame(cols).sort_index().dropna(how="all")
