"""Fit a transparent logistic surrogate of the busy-window call, export real coefficients as JSON.

Target: is the next 10s window in the top tercile of forward realized vol (a "busy" window)?
Model: logistic regression on standardized features, so the page can run it live in JS. We report
its OOS AUC next to the full GBM's 0.90 so the surrogate is labelled honestly.
"""
import glob
import json
import os

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

from ofv.features import STORE_DEFAULT, load_day

FEATS = [
    ("realized_vol_10s", "Recent volatility, 10s window", "vol"),
    ("realized_vol_1s", "Recent volatility, 1s window", "vol"),
    ("trade_count_1s", "Trade intensity, trades/sec", "count"),
    ("n_bbo_changes_1s", "Quote updates, per sec", "count"),
    ("add_count_bid_1s", "Order adds, bid side/sec", "count"),
    ("bbo_bid_queue_count", "Queue depth, bid orders at touch", "count"),
    ("ofi_1s", "Order-flow imbalance, 1s", "signed"),
]
COLS = [f[0] for f in FEATS]
H = "rv_fwd_10s"


def main():
    files = sorted(f for f in glob.glob(os.path.join(STORE_DEFAULT, "*.parquet"))
                   if os.path.getsize(f) > 200 * 1024**2)[:8]
    days = [d for d in (load_day(f, cap=100_000, keep_extra=COLS) for f in files) if d is not None]
    tr = pd.concat(days[:-2], ignore_index=True)
    te = pd.concat(days[-2:], ignore_index=True)

    Xtr, Xte = tr[COLS].to_numpy("float64"), te[COLS].to_numpy("float64")
    mean, std = Xtr.mean(0), Xtr.std(0) + 1e-12
    thr = np.quantile(tr[H].to_numpy(), 2 / 3)
    ytr = (tr[H].to_numpy() > thr).astype(int)
    yte = (te[H].to_numpy() > np.quantile(tr[H].to_numpy(), 2 / 3)).astype(int)

    clf = LogisticRegression(max_iter=2000, C=1.0)
    clf.fit((Xtr - mean) / std, ytr)
    auc = roc_auc_score(yte, clf.predict_proba((Xte - mean) / std)[:, 1])

    feats = []
    allX = np.concatenate([Xtr, Xte])
    for i, (name, label, unit) in enumerate(FEATS):
        col = allX[:, i]
        feats.append({
            "name": name, "label": label, "unit": unit,
            "p5": float(np.quantile(col, 0.05)), "p50": float(np.quantile(col, 0.5)),
            "p95": float(np.quantile(col, 0.95)),
            "mean": float(mean[i]), "std": float(std[i]), "coef": float(clf.coef_[0][i]),
        })
    out = {"intercept": float(clf.intercept_[0]), "feats": feats,
           "surrogate_auc": round(float(auc), 3), "gbm_auc": 0.901,
           "base_rate": round(float(ytr.mean()), 3)}
    print(json.dumps(out, indent=2))
    with open(os.path.join(os.path.dirname(__file__), "..", "web", "surrogate.json"), "w") as fh:
        json.dump(out, fh)
    print(f"\nsurrogate OOS AUC {auc:.3f} vs full GBM 0.901")


if __name__ == "__main__":
    main()
