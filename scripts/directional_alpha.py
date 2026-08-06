"""Is the directional predictability tradable, or is it sub-spread?

The signed-return test showed strong statistical direction at short horizons. This checks whether
it survives the spread. Predict the signed forward move in TICKS from the flow features, then
"trade" only when the predicted move exceeds the spread, and net the realized move against the
cost of crossing it. Gross edge minus cost is the honest alpha question.

    uv run python scripts/directional_alpha.py --days 14
"""
from __future__ import annotations

import argparse
import glob
import os

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from ofv.arms import GBM_KW
from ofv.features import STORE_DEFAULT

DIR_FEATS = ["ofi_1ms", "ofi_10ms", "ofi_100ms", "ofi_1s",
             "signed_volume_10ms", "signed_volume_100ms", "signed_volume_1s",
             "imbalance_l1", "imbalance_l3", "weighted_imbalance_lam03", "book_pressure",
             "micro_minus_mid_ticks", "mid_ewm_drift_10ms", "mid_ewm_drift_100ms"]
TARGETS = ["signed_ticks_10ms", "signed_ticks_100ms", "signed_ticks_1s"]
META = ["seconds_since_rth_open", "seconds_until_rth_close", "spread_ticks"]


def load_day(fp, cap):
    df = pd.read_parquet(fp, columns=sorted(set(META + DIR_FEATS + TARGETS)))
    rth = (df["seconds_since_rth_open"] >= 0) & (df["seconds_until_rth_close"] > 0)
    df = df.loc[rth].replace([np.inf, -np.inf], np.nan).dropna(subset=DIR_FEATS + TARGETS + ["spread_ticks"])
    if len(df) < 20_000:
        return None
    if len(df) > cap:
        df = df.iloc[np.linspace(0, len(df) - 1, cap).astype(int)]
    return df.reset_index(drop=True)


def band(x):
    x = np.asarray(x, dtype="float64")
    m = x.mean()
    s = x.std(ddof=1) / np.sqrt(len(x)) if len(x) > 1 else float("nan")
    return m, m - 2 * s, m + 2 * s


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--store", default=STORE_DEFAULT)
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--cap", type=int, default=120_000)
    args = ap.parse_args()

    files = sorted(f for f in glob.glob(os.path.join(args.store, "*.parquet"))
                   if os.path.getsize(f) > 200 * 1024**2)[:args.days]
    days = [d for d in (load_day(f, args.cap) for f in files) if d is not None]
    print(f"{len(days)} days, mean spread {np.mean([d['spread_ticks'].mean() for d in days]):.2f} ticks")

    rec = {h: {"gross": [], "net": [], "traded": [], "netpos": []} for h in TARGETS}
    for i in range(1, len(days)):
        tr = pd.concat(days[:i], ignore_index=True)
        te = days[i]
        Xtr, Xte = tr[DIR_FEATS].to_numpy(), te[DIR_FEATS].to_numpy()
        cost = te["spread_ticks"].to_numpy().astype("float64")   # crossing the spread, in ticks
        for h in TARGETS:
            m = HistGradientBoostingRegressor(**GBM_KW).fit(Xtr, tr[h].to_numpy())
            p = m.predict(Xte)
            y = te[h].to_numpy()
            rec[h]["gross"].append(float(np.mean(np.sign(p) * y)))          # raw edge, ticks/event
            trade = np.abs(p) > cost                                        # only if edge beats spread
            if trade.sum() > 50:
                net = np.sign(p[trade]) * y[trade] - cost[trade]
                rec[h]["net"].append(float(net.mean()))
                rec[h]["traded"].append(float(trade.mean()))
                rec[h]["netpos"].append(float(np.mean(net > 0)))

    print(f"\n{'horizon':>16} {'gross edge':>12} {'net/trade':>20} {'traded':>8} {'win%':>6}")
    for h in TARGETS:
        g, _, _ = band(rec[h]["gross"])
        nm, nlo, nhi = band(rec[h]["net"]) if rec[h]["net"] else (float("nan"),) * 3
        tr = np.mean(rec[h]["traded"]) if rec[h]["traded"] else 0
        wr = np.mean(rec[h]["netpos"]) * 100 if rec[h]["netpos"] else float("nan")
        print(f"  {h:>14} {g:>+9.3f}t {nm:>+7.3f}t [{nlo:>+.3f},{nhi:>+.3f}] {tr*100:>7.1f}% {wr:>5.0f}%")
    print("\ngross edge = mean signed realized move in the predicted direction, ticks per event. "
          "net/trade = that minus the spread crossed, only on events where the predicted move beat "
          "the spread. If net/trade is not clearly positive, the direction is real but not tradable.")


if __name__ == "__main__":
    main()
