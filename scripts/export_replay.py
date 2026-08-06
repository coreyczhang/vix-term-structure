"""Export one real ES RTH session as a compact sequence for the replay demo.

Row = [minutes_since_open, 7 features (natural units, MODEL order), busy(0/1)].
busy = forward 10s vol is in the top tercile, threshold taken from earlier days (the model's
target), so the replay shows the model's call against the real outcome.
"""
import glob
import json
import os

import numpy as np
import pandas as pd

from ofv.features import STORE_DEFAULT, load_day

FEATS = ["realized_vol_10s", "realized_vol_1s", "trade_count_1s", "n_bbo_changes_1s",
         "add_count_bid_1s", "bbo_bid_queue_count", "ofi_1s"]
H = "rv_fwd_10s"
N = 600
N_DAYS = 5


def rnd(name, v):
    if name.startswith("realized_vol"):
        return float(f"{v:.6g}")
    return round(v)


def main():
    files = sorted(f for f in glob.glob(os.path.join(STORE_DEFAULT, "*.parquet"))
                   if os.path.getsize(f) > 200 * 1024**2)
    dfs = [(os.path.basename(f).split("_")[1],
            load_day(f, cap=120_000, keep_extra=FEATS + ["seconds_since_rth_open"]))
           for f in files]
    dfs = [(dt, d) for dt, d in dfs if d is not None]
    thr = np.quantile(pd.concat([d for _, d in dfs[:4]])[H].to_numpy(), 2 / 3)

    # spread the picks across the window for variety
    pick = np.linspace(0, len(dfs) - 1, N_DAYS).astype(int)
    days = []
    for p in pick:
        dt, d = dfs[p]
        d = d.sort_values("seconds_since_rth_open").reset_index(drop=True)
        d = d.iloc[np.linspace(0, len(d) - 1, N).astype(int)].reset_index(drop=True)
        t = d["seconds_since_rth_open"].to_numpy() / 60.0
        busy = (d[H].to_numpy() > thr).astype(int)
        rows = [[round(float(t[i]), 2)] + [rnd(f, d[f].iloc[i]) for f in FEATS] + [int(busy[i])]
                for i in range(len(d))]
        days.append({"date": dt, "busy_rate": round(float(busy.mean()), 3), "rows": rows})

    out = {"feats": FEATS, "days": days}
    with open(os.path.join(os.path.dirname(__file__), "..", "web", "replay.json"), "w") as fh:
        json.dump(out, fh, separators=(",", ":"))
    print("wrote replay.json:", ", ".join(f"{d['date']}({d['busy_rate']})" for d in days))


if __name__ == "__main__":
    main()
