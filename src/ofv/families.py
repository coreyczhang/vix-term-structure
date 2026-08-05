"""Named families of backward order-flow features, grouped by what they describe.

Shared by the scripts that ablate features (flow_families_es.py, curated_block_es.py) so the
groupings live in one place. Every column here is backward or contemporaneous as of the event.
"""
from __future__ import annotations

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

# Every family column, de-duplicated, for reading the store once.
ALL_FLOW = sorted({c for cols in FAMILIES.values() for c in cols})
