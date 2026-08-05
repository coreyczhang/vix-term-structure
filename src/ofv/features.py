"""Feature sets and day loader for the ES-2026-04 store.

HAR is the standard volatility-forecasting benchmark: a ladder of backward realized-vol
windows. FLOW is the order-flow block we test on top of it. Everything here is backward or
contemporaneous as of the event; the forward target lives in forward_rv.py.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .families import FAMILIES
from .forward_rv import log_rv_target

STORE_DEFAULT = r"F:\czhang\features\ES-2026-04-full"

# Backward realized-vol ladder: the intraday HAR benchmark.
HAR = ["realized_vol_10ms", "realized_vol_100ms", "realized_vol_1s", "realized_vol_10s"]

# The first order-flow block we used (15 features). Kept for the ablation comparison in
# curated_block_es.py; superseded by the curated block below.
FLOW_LEGACY15 = [
    "ofi_100ms", "ofi_1s", "vpin_100ms", "vpin_1s",
    "signed_volume_1s", "trade_volume_1s", "trade_count_1s", "n_bbo_changes_1s",
    "spread_ticks", "imbalance_l1", "book_pressure", "book_revision_burst_5ms",
    "time_since_last_trade_us", "consecutive_same_side_trades", "tick_runs_n100",
]

# The adopted order-flow block (curated6): the families that added over HAR in the ablation,
# dropping the level-like MSP features that extrapolate. See FINDINGS.md sections 7 and 8.
FLOW = list(dict.fromkeys(
    FAMILIES["queue"] + FAMILIES["trade_flow"] + FAMILIES["order_events"]
    + FAMILIES["imbalance"] + FAMILIES["book_shape"] + FAMILIES["ofi"]))

FWD_H = {"rv_fwd_1s": 1.0, "rv_fwd_5s": 5.0, "rv_fwd_10s": 10.0, "rv_fwd_30s": 30.0}
EPS = 1e-9

_META = ["ts_event_utc", "mid", "seconds_since_rth_open", "seconds_until_rth_close"]
NEEDED = sorted(set(_META + HAR + FLOW))


def load_day(fp: str, cap: int = 120_000, eps: float = EPS, keep_extra: list[str] | None = None):
    """Load one RTH session, build the forward log-RV targets, drop non-finite rows.

    Subsampling happens AFTER the target is built, so truncating rows never truncates a
    forward window. Returns a DataFrame with HAR + FLOW + the FWD_H target columns, plus any
    passthrough columns named in keep_extra (for example "mid" for economic translation).
    """
    read = sorted(set(NEEDED) | set(keep_extra or []))
    df = pd.read_parquet(fp, columns=read)
    rth = (df["seconds_since_rth_open"] >= 0) & (df["seconds_until_rth_close"] > 0)
    df = df.loc[rth].sort_values("ts_event_utc").reset_index(drop=True)
    if len(df) < 20_000:
        return None

    ts = df["ts_event_utc"].to_numpy("int64")
    mid = df["mid"].to_numpy("float64")
    close = df["seconds_until_rth_close"].to_numpy("float64")
    for name, h in FWD_H.items():
        df[name] = log_rv_target(ts, mid, h, seconds_until_close=close, eps=eps)

    cols = HAR + FLOW + list(FWD_H) + list(keep_extra or [])
    clean = df[cols].replace([np.inf, -np.inf], np.nan)
    df = df.loc[clean.notna().all(axis=1)].reset_index(drop=True)
    if len(df) > cap:
        df = df.iloc[np.linspace(0, len(df) - 1, cap).astype(int)].reset_index(drop=True)
    return df
