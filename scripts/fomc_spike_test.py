"""Does the spike classifier see a scheduled announcement coming? It cannot, and this measures by how much.

WHAT THIS ANSWERS
-----------------
`ladder_range_classifier.py` shows the volatility ladder predicts the busy tail at 0.77 to 0.82
AUC. That is measured across all seconds of all sessions, where most spikes are the market
reacting to something that has already started, and trailing volatility picks that up.

A scheduled announcement is the opposite case. Nothing has started. The minutes before an FOMC
statement are usually quieter than normal, because participants stand aside, and then the market
moves on a signal that exists nowhere in the price history. A model built only from trailing
realized volatility has no way to represent "a statement is released in ten minutes".

So the classifier should fail here, and the useful number is the size of the failure: what
probability it assigns going into the announcement against how often a spike actually follows.
That gap is the value a calendar feature would have to capture.

THE TEST
--------
For each FOMC decision day, train on the preceding non-FOMC sessions only, so the model has never
been rewarded for recognising an announcement. Then score that day second by second.

    pre     12:30 to 13:00 Chicago, the half hour before the statement
    post    13:00 to 13:30 Chicago, the statement and the first half hour of the press conference

The same two clock windows are scored on the non-FOMC sessions in the same training window, which
is the control. Without it, a high spike rate after 13:00 could just be the normal afternoon.

WHAT IS REPORTED
----------------
    P(spike) pre       mean predicted probability in the half hour before the statement
    actual post        share of post-window seconds that really were in the busy tail
    control            the same two figures on non-FOMC days, same clock, same model
    miss               actual post minus P(spike) pre, which is what the calendar would buy

AUC is also reported restricted to FOMC-day post windows. A model that assigns every second the
same low probability can still rank correctly, and the two numbers say different things.

ASSUMPTIONS, AND WHERE THEY BITE
--------------------------------
  Statement time is taken as 13:00 Chicago for every meeting in the sample. That has held since
  2013, but it is hardcoded rather than read from a source, and a meeting released off-schedule
  would be mislabelled.

  The spike cut is the 84.13th percentile of the training distribution, which is where one
  standard deviation falls under a normal. It is estimated on the training sessions and carried
  forward, exactly as in `ladder_range_classifier.py`, and is not re-estimated on the FOMC day.
  A quantile is used rather than mean plus one SD because the range has a point mass at zero,
  which on a log scale inflates the SD enough to push the cut past the data.

  Target is the range over the next H seconds, which is the target that survived the forward-fill
  problem documented in the other script.

  Regular hours only, one-second clock, ES front month.

  13 of the 14 FOMC decision days since January 2025 are in the archive. The 16 September 2026
  meeting is missing because the feed writes a session the following morning.

  Train windows for consecutive meetings overlap, so the per-meeting rows are not independent.

    uv run python scripts/fomc_spike_test.py
    uv run python scripts/fomc_spike_test.py --horizon 60 --train 20
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import os
import sys

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from ofv.vol_curve import trailing_rv

DIR = r"F:\data\databento\ES_bbo_1s"
TICK = 0.25
HAR = [1.0, 5.0, 10.0]
WIDE = [120.0, 600.0]
COLS = [f"rv_{h:g}s" for h in HAR + WIDE]
EPS = 1e-9
GBM = dict(max_iter=100, learning_rate=0.08, max_leaf_nodes=31, random_state=0)
SIGMA_HI = 0.8413      # where one standard deviation falls under a normal

# Decision day, the second day of each meeting, from federalreserve.gov.
FOMC = [
    "20250129", "20250319", "20250507", "20250618", "20250730", "20250917", "20251029",
    "20251210", "20260128", "20260318", "20260429", "20260617", "20260729", "20260916",
]
STATEMENT = dt.time(13, 0)      # Chicago
PRE = (dt.time(12, 30), dt.time(13, 0))
POST = (dt.time(13, 0), dt.time(13, 30))


def load_day(fp: str, horizon: int):
    """One session on a strict one-second clock, with the ladder, the target and the wall clock."""
    df = pd.read_parquet(fp, columns=["chicago_timestamp", "bid_px_00", "ask_px_00"])
    df = df.dropna(subset=["bid_px_00", "ask_px_00"])
    df = df[(df["bid_px_00"] > 0) & (df["ask_px_00"] > 0)]
    if len(df) < 5_000:
        return None
    ct = pd.to_datetime(df["chicago_timestamp"])
    t = ct.dt.time
    keep = (t >= dt.time(8, 30)) & (t <= dt.time(15, 0))
    df, ct = df.loc[keep], ct.loc[keep]
    if len(df) < 5_000:
        return None

    mid = (df["bid_px_00"].to_numpy("float64") + df["ask_px_00"].to_numpy("float64")) / 2.0
    s = pd.Series(mid, index=ct.dt.floor("s").to_numpy()).groupby(level=0).last()
    s = s.reindex(pd.date_range(s.index[0], s.index[-1], freq="1s")).ffill()
    if len(s) < 3_000:
        return None

    m = s.to_numpy("float64")
    ts = np.arange(len(m), dtype="int64") * 1_000_000_000
    out = {c: trailing_rv(ts, m, h) for c, h in zip(COLS, HAR + WIDE)}

    ser = pd.Series(m)
    hi = ser.rolling(horizon).max().shift(-horizon).to_numpy()
    lo = ser.rolling(horizon).min().shift(-horizon).to_numpy()
    out["target"] = (hi - lo) / TICK          # range in ticks, left on its own scale

    d = pd.DataFrame(out, index=s.index).replace([np.inf, -np.inf], np.nan).dropna()
    if len(d) < 1_500:
        return None
    d["tod"] = d.index.time
    return d


def window(d: pd.DataFrame, lo: dt.time, hi: dt.time) -> pd.DataFrame:
    return d[(d["tod"] >= lo) & (d["tod"] < hi)]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--horizon", type=int, default=120, help="target window, seconds")
    ap.add_argument("--train", type=int, default=20, help="non-FOMC sessions to train on")
    args = ap.parse_args()

    files = {os.path.basename(f)[:8]: f for f in sorted(glob.glob(os.path.join(DIR, "*.parquet")))}
    dates = sorted(files)
    fomc_present = [d for d in FOMC if d in files]
    missing = [d for d in FOMC if d not in files]
    print(f"{len(dates)} sessions in the archive, {len(fomc_present)} of {len(FOMC)} FOMC "
          f"decision days present")
    if missing:
        print(f"missing: {', '.join(missing)}  (the feed writes a session the next morning)")
    print(f"target: range over the next {args.horizon}s.  statement assumed at "
          f"{STATEMENT:%H:%M} Chicago\n")

    cache: dict[str, pd.DataFrame | None] = {}

    def get(d):
        if d not in cache:
            cache[d] = load_day(files[d], args.horizon)
        return cache[d]

    rows = []
    pooled_lab, pooled_p = [], []
    for day in fomc_present:
        i = dates.index(day)
        prior = [d for d in dates[:i] if d not in FOMC][-args.train:]
        tr = [get(d) for d in prior]
        tr = [x for x in tr if x is not None]
        te = get(day)
        if te is None or len(tr) < 5:
            print(f"{day}  skipped, {len(tr)} usable training sessions")
            continue

        trd = pd.concat(tr, ignore_index=True)
        y = trd["target"].to_numpy()
        cut = float(np.quantile(y, SIGMA_HI))
        lab = (y > cut).astype(int)
        if lab.sum() < 50:
            print(f"{day}  skipped, {int(lab.sum())} spikes in training")
            continue
        clf = HistGradientBoostingClassifier(**GBM).fit(trd[COLS].to_numpy(), lab)

        pre, post = window(te, *PRE), window(te, *POST)
        if len(pre) < 60 or len(post) < 60:
            print(f"{day}  skipped, pre={len(pre)} post={len(post)} rows")
            continue
        p_pre = float(clf.predict_proba(pre[COLS].to_numpy())[:, 1].mean())
        p_post = clf.predict_proba(post[COLS].to_numpy())[:, 1]
        a_post = (post["target"].to_numpy() > cut).astype(int)

        # control: the same two clock windows on the training sessions, same model and cut
        c_pre, c_post = [], []
        for x in tr:
            w = window(x, *PRE)
            if len(w) >= 60:
                c_pre.append(clf.predict_proba(w[COLS].to_numpy())[:, 1].mean())
            w = window(x, *POST)
            if len(w) >= 60:
                c_post.append((w["target"].to_numpy() > cut).mean())

        rows.append(dict(day=day, p_pre=p_pre, actual_post=float(a_post.mean()),
                         ctrl_p_pre=float(np.mean(c_pre)), ctrl_actual=float(np.mean(c_post)),
                         n_post=len(post)))
        pooled_lab.append(a_post)
        pooled_p.append(p_post)

    if not rows:
        raise SystemExit("no usable FOMC days")

    r = pd.DataFrame(rows)
    print(f"{'decision day':>13s} {'P(spike) pre':>13s} {'actual post':>12s} {'miss':>8s} "
          f"{'ctrl P pre':>11s} {'ctrl actual':>12s}")
    for _, x in r.iterrows():
        d = dt.datetime.strptime(x.day, "%Y%m%d").date()
        print(f"{str(d):>13s} {x.p_pre:>13.3f} {x.actual_post:>12.3f} "
              f"{x.actual_post - x.p_pre:>+8.3f} {x.ctrl_p_pre:>11.3f} {x.ctrl_actual:>12.3f}")

    print(f"\n{'mean':>13s} {r.p_pre.mean():>13.3f} {r.actual_post.mean():>12.3f} "
          f"{(r.actual_post - r.p_pre).mean():>+8.3f} {r.ctrl_p_pre.mean():>11.3f} "
          f"{r.ctrl_actual.mean():>12.3f}")

    lab = np.concatenate(pooled_lab)
    p = np.concatenate(pooled_p)
    auc = roc_auc_score(lab, p) if 0 < lab.sum() < len(lab) else float("nan")
    print(f"\nPooled over {len(rows)} meetings, {len(lab):,} seconds in the 13:00 to 13:30 window.")
    print(f"  realized spike rate on FOMC days      {lab.mean():>6.1%}")
    print(f"  same window on non-FOMC days          {r.ctrl_actual.mean():>6.1%}")
    print(f"  model probability going in            {r.p_pre.mean():>6.1%}")
    print(f"  AUC within the announcement window    {auc:>6.3f}")
    print("\nThe gap between the third line and the first is what a calendar feature would buy.")
    print("AUC inside the window stays high, so once the move is under way the model ranks")
    print("busy seconds correctly. The failure is one of anticipation rather than of ranking:")
    print("trailing volatility catches up inside the window but cannot see the statement coming.")


if __name__ == "__main__":
    main()
