"""Which families of order-flow features add to the vol forecast over HAR?

We only used about 15 of the store's ~300 columns. This groups the backward features into
families and measures each family's same-model marginal R2 over HAR, walk-forward, with 2-SEM
bands. The point is to learn which kinds of flow carry vol information, not to throw everything
in. All families are backward or contemporaneous; nothing forward is read.

    uv run python scripts/flow_families_es.py --days 14
"""
from __future__ import annotations

import argparse
import glob
import os

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from ofv.arms import GBM_KW, oos_r2
from ofv.features import FWD_H, HAR, STORE_DEFAULT
from ofv.forward_rv import log_rv_target

FAMILIES = {
    "imbalance": ["imbalance_l1", "imbalance_l3", "imbalance_l5", "imbalance_l10",
                  "weighted_imbalance_lam03", "weighted_imbalance_lam10", "book_pressure",
                  "micro_minus_mid_ticks"],
    "book_shape": ["depth_ratio_1", "depth_ratio_3", "depth_ratio_5", "depth_ratio_10",
                   "slope_bid", "slope_ask", "convexity_bid", "convexity_ask", "n_levels_bid",
                   "n_levels_ask", "price_gap_above_l1_ticks", "price_gap_below_l1_ticks",
                   "log_bid_sz", "log_ask_sz", "log_sz_ratio"],
    "queue": ["bbo_bid_queue_count", "bbo_ask_queue_count", "bbo_bid_avg_age_us",
              "bbo_ask_avg_age_us", "bbo_bid_oldest_age_us", "bbo_ask_oldest_age_us",
              "bbo_bid_size_entropy", "bbo_ask_size_entropy", "head_of_queue_size_bid",
              "head_of_queue_size_ask"],
    "trade_flow": ["trade_count_10ms", "trade_count_100ms", "trade_count_1s", "trade_volume_10ms",
                   "trade_volume_100ms", "trade_volume_1s", "signed_volume_10ms",
                   "signed_volume_100ms", "signed_volume_1s", "buy_volume_1s", "sell_volume_1s",
                   "vpin_100ms", "vpin_1s"],
    "ofi": ["ofi_1ms", "ofi_10ms", "ofi_100ms", "ofi_1s"],
    "order_events": ["add_count_bid_100ms", "add_count_ask_100ms", "cancel_count_bid_100ms",
                     "cancel_count_ask_100ms", "modify_count_bid_100ms", "modify_count_ask_100ms",
                     "add_count_bid_1s", "add_count_ask_1s", "cancel_count_bid_1s",
                     "cancel_count_ask_1s", "n_bbo_changes_100ms", "n_bbo_changes_1s",
                     "book_revision_burst_5ms"],
    "dynamics": ["tick_runs_n20", "tick_runs_n100", "tick_runs_n500", "mid_ewm_drift_10ms",
                 "mid_ewm_drift_100ms", "mid_ewm_drift_1s", "time_since_last_trade_us",
                 "time_since_last_bbo_change_us", "consecutive_same_side_trades"],
    "msp": ["msp_depth1", "msp_depth3", "msp_depth10", "msp_depth3_minus_msp_depth1",
            "msp_depth10_minus_msp_depth3", "msp_l1_minus_ema_msp_l1_1s",
            "msp_l1_minus_ema_msp_l1_10s", "msp_depth3_minus_ema_msp_depth3_10s",
            "msp_depth10_minus_ema_msp_depth10_10s"],
}
HORIZONS = ["rv_fwd_1s", "rv_fwd_10s"]
ALL_FLOW = sorted({c for cols in FAMILIES.values() for c in cols})
META = ["ts_event_utc", "mid", "seconds_since_rth_open", "seconds_until_rth_close"]


def load_ext(fp, cap):
    need = sorted(set(META + HAR + ALL_FLOW))
    df = pd.read_parquet(fp, columns=need)
    rth = (df["seconds_since_rth_open"] >= 0) & (df["seconds_until_rth_close"] > 0)
    df = df.loc[rth].sort_values("ts_event_utc").reset_index(drop=True)
    if len(df) < 20_000:
        return None
    ts = df["ts_event_utc"].to_numpy("int64")
    mid = df["mid"].to_numpy("float64")
    close = df["seconds_until_rth_close"].to_numpy("float64")
    for name, h in FWD_H.items():
        if name in HORIZONS:
            df[name] = log_rv_target(ts, mid, h, seconds_until_close=close)
    cols = HAR + ALL_FLOW + HORIZONS
    clean = df[cols].replace([np.inf, -np.inf], np.nan)
    df = df.loc[clean.notna().all(axis=1)].reset_index(drop=True)
    if len(df) > cap:
        df = df.iloc[np.linspace(0, len(df) - 1, cap).astype(int)].reset_index(drop=True)
    return df


def r2_of(tr, te, cols, h, ybar):
    m = HistGradientBoostingRegressor(**GBM_KW).fit(tr[cols].to_numpy(), tr[h].to_numpy())
    return oos_r2(te[h].to_numpy(), m.predict(te[cols].to_numpy()), ybar)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--store", default=STORE_DEFAULT)
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--cap", type=int, default=60_000)
    args = ap.parse_args()

    files = sorted(f for f in glob.glob(os.path.join(args.store, "*.parquet"))
                   if os.path.getsize(f) > 200 * 1024**2)[:args.days]
    days = [d for d in (load_ext(f, args.cap) for f in files) if d is not None]
    print(f"{len(days)} days, cap {args.cap}")

    arms = list(FAMILIES) + ["ALL"]
    gain = {h: {a: [] for a in arms} for h in HORIZONS}
    for i in range(1, len(days)):
        tr = pd.concat(days[:i], ignore_index=True)
        te = days[i]
        for h in HORIZONS:
            ybar = tr[h].to_numpy().mean()
            base = r2_of(tr, te, HAR, h, ybar)
            for fam, cols in FAMILIES.items():
                gain[h][fam].append(r2_of(tr, te, HAR + cols, h, ybar) - base)
            gain[h]["ALL"].append(r2_of(tr, te, HAR + ALL_FLOW, h, ybar) - base)

    for h in HORIZONS:
        print(f"\n{h}: marginal R2 over HAR (same model, 2-SEM across {len(days)-1} folds)")
        rows = []
        for a in arms:
            g = np.array(gain[h][a])
            sem = g.std(ddof=1) / np.sqrt(len(g))
            rows.append((g.mean(), a, g.mean() - 2 * sem, g.mean() + 2 * sem, len(FAMILIES.get(a, ALL_FLOW))))
        for m, a, lo, hi, n in sorted(rows, reverse=True):
            verdict = "clears 0" if lo > 0 else ("hurts" if hi < 0 else "noise")
            print(f"  {a:>13} ({n:>2} feats) {m:>+8.4f} [{lo:>+.4f}, {hi:>+.4f}] {verdict}")
    print("\nEach family is HAR + that family, same model. ALL is HAR + every family. A family that "
          "clears zero carries vol information the HAR ladder misses.")


if __name__ == "__main__":
    main()
