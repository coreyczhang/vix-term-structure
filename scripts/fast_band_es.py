"""Does the sub-10ms band of the book add to the forecast we already use?

The adopted feature block (FLOW in src/ofv/features.py) reads the book at 100ms and 1s. The
store also carries the same order-event and trade counters at 1ms and 10ms, and those columns
have never been tested. This asks whether that faster band adds anything over the block we
already adopted, which is a stricter bar than adding over HAR alone.

Four pre-registered candidate families, chosen before any of them was scored:

    fast         order events, trades and VPIN at 1ms and 10ms (the sub-10ms band)
    microdrift   EWM drift of the microprice, where the adopted block uses the mid
    lastaction   whether the last book action at the BBO was an add or a cancel
    tod          the open, lunch and close flags

Baseline is HAR + FLOW. Same GBM on both sides of every comparison, so a gain is the features
and not the model class. Walk-forward by day, expanding: train on earlier days, test on the
next one, roll. Sixteen tests in total (four families times four horizons), so the p-values
carry a Holm step-down correction; without it, one nominal winner out of sixteen is what noise
looks like.

Every predictor here is backward-looking as of the event. The store's 143 forward columns are
excluded by construction; see docs/FEATURE_STORE.md for why that matters.

Run with --ladder to measure the same gain at several subsample densities. That check is worth
running on any result from this store: the measured gain here moves between +0.0034 and +0.0067
depending on the density and on which grid is thinned, which is about the size of the effect.
"""
from __future__ import annotations

import argparse
import glob
import os
import sys

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from ofv.arms import GBM_KW, oos_r2
from ofv.features import FLOW, FWD_H, HAR, STORE_DEFAULT
from ofv.forward_rv import log_rv_target

_SIDES = ("bid", "ask")

CANDIDATES: dict[str, list[str]] = {
    "fast": (
        ["vpin_1ms", "vpin_10ms", "n_bbo_changes_1ms", "n_bbo_changes_10ms",
         "trade_count_1ms", "trade_volume_1ms", "signed_volume_1ms",
         "buy_volume_1ms", "sell_volume_1ms"]
        + [f"{a}_count_{s}_{w}" for a in ("add", "cancel", "modify")
           for s in _SIDES for w in ("1ms", "10ms")]
    ),
    "microdrift": ["micro_ewm_drift_1ms", "micro_ewm_drift_10ms",
                   "micro_ewm_drift_100ms", "micro_ewm_drift_1s", "mid_ewm_drift_1ms"],
    "lastaction": ["last_action_add_at_bbo", "last_action_cancel_at_bbo"],
    "tod": ["is_first_5min", "is_last_5min", "is_lunch"],
}

# Split of the fast family, for attributing a gain to a mechanism rather than to 21 columns
# at once. vpin is separated because it is volume-synchronized rather than clock-windowed: on
# 2026-04-07 vpin_1ms correlates +0.333 with the trailing 1ms event count and +0.361 with the
# forward one, so its window is not really 1ms and a gain resting on it would need more work.
# The other fast columns are unambiguously trailing (n_bbo_changes_1ms is +0.993 against the
# trailing count, +0.388 against the forward one).
FAST_PARTS: dict[str, list[str]] = {
    "quotes": ["n_bbo_changes_1ms", "n_bbo_changes_10ms"],
    "trades": ["trade_count_1ms", "trade_volume_1ms", "signed_volume_1ms",
               "buy_volume_1ms", "sell_volume_1ms"],
    "events": [f"{a}_count_{s}_{w}" for a in ("add", "cancel", "modify")
               for s in _SIDES for w in ("1ms", "10ms")],
    "vpin": ["vpin_1ms", "vpin_10ms"],
}
FAST_PARTS["fast minus vpin"] = [c for c in CANDIDATES["fast"] if not c.startswith("vpin")]

FOCUS = "rv_fwd_1s"   # where a sub-10ms family should act if it acts anywhere

META = ["ts_event_utc", "mid", "seconds_since_rth_open", "seconds_until_rth_close"]


def load_day(fp: str, cap: int):
    """One RTH session with HAR + FLOW + every candidate column on identical rows.

    Rows are dropped once, on the union of all feature sets, so every arm below is scored on
    exactly the same observations. The target is rebuilt from the raw mid path rather than read
    from the store's fwd_ columns.
    """
    extra = [c for cols in CANDIDATES.values() for c in cols]
    cols = sorted(set(META + HAR + FLOW + extra))
    df = pd.read_parquet(fp, columns=cols)
    rth = (df["seconds_since_rth_open"] >= 0) & (df["seconds_until_rth_close"] > 0)
    df = df.loc[rth].sort_values("ts_event_utc").reset_index(drop=True)
    if len(df) < 20_000:
        return None

    ts = df["ts_event_utc"].to_numpy("int64")
    mid = df["mid"].to_numpy("float64")
    close = df["seconds_until_rth_close"].to_numpy("float64")
    for name, h in FWD_H.items():
        df[name] = log_rv_target(ts, mid, h, seconds_until_close=close)

    keep = HAR + FLOW + extra + list(FWD_H)
    clean = df[keep].replace([np.inf, -np.inf], np.nan)
    df = df.loc[clean.notna().all(axis=1), keep].reset_index(drop=True)
    if len(df) < 5_000:
        return None
    if len(df) > cap:
        df = df.iloc[np.linspace(0, len(df) - 1, cap).astype(int)].reset_index(drop=True)
    return df


def fit_score(cols, tr, te, h, ybar):
    """OOS R2 of a GBM on `cols` for horizon `h`, scored against the train mean."""
    m = HistGradientBoostingRegressor(**GBM_KW).fit(tr[cols].to_numpy(), tr[h].to_numpy())
    return oos_r2(te[h].to_numpy(), m.predict(te[cols].to_numpy()), ybar)


def dm(d):
    """Diebold-Mariano style t-stat on a per-day loss-differential series."""
    d = np.asarray(d, dtype="float64")
    if len(d) < 3 or d.std(ddof=1) == 0:
        return float("nan"), float("nan")
    t = d.mean() / (d.std(ddof=1) / np.sqrt(len(d)))
    from scipy import stats as sps
    return t, 2 * (1 - sps.t.cdf(abs(t), len(d) - 1))


def holm(pairs):
    """Holm step-down. pairs is [(label, p)]; returns {label: adjusted p}."""
    order = sorted(pairs, key=lambda kv: (np.isnan(kv[1]), kv[1]))
    m = len(order)
    out, running = {}, 0.0
    for i, (lab, p) in enumerate(order):
        adj = min(1.0, (m - i) * p) if not np.isnan(p) else float("nan")
        running = max(running, adj) if not np.isnan(adj) else running
        out[lab] = running
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--store", default=STORE_DEFAULT)
    ap.add_argument("--cap", type=int, default=60_000)
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--ladder", action="store_true",
                    help="only run the subsample-density curve on the focus cell")
    args = ap.parse_args()

    # Same file filter as run_vol_es.py: the store holds stubs and one 4-byte truncated file.
    files = sorted(f for f in glob.glob(os.path.join(args.store, "*.parquet"))
                   if os.path.getsize(f) > 200 * 1024**2)[:args.days]
    days = []
    for k, fp in enumerate(files, 1):
        d = load_day(fp, args.cap)
        print(f"   loaded {k}/{len(files)} {os.path.basename(fp)[9:19]} "
              f"{0 if d is None else len(d):>7,} rows", flush=True)
        if d is not None:
            days.append(d)
    horizons = list(FWD_H)
    print(f"{len(days)} usable days, {np.median([len(d) for d in days]):,.0f} rows/day "
          f"after subsampling")
    print(f"baseline HAR+FLOW = {len(HAR) + len(FLOW)} features; candidates "
          + ", ".join(f"{k} ({len(v)})" for k, v in CANDIDATES.items()))

    base_cols = HAR + FLOW

    if args.ladder:
        # How much of a measured feature gain is an artefact of thin subsampling? Each day is
        # already a linspace grid over the session, so thinning it further is the same kind of
        # grid at lower density and the comparison is clean. Loading happens once.
        print(f"\n6. subsample density against the measured gain, fast on {FOCUS}")
        print(f"   {'rows/day':>9s} {'HAR+FLOW':>10s} {'gain':>9s} {'t':>7s} {'p raw':>8s}"
              f"  {'days up':>8s}")
        for dens in (8_000, 15_000, 30_000, args.cap):
            thin = [d.iloc[np.linspace(0, len(d) - 1, min(dens, len(d))).astype(int)]
                    .reset_index(drop=True) for d in days]
            bs, fs = [], []
            for i in range(1, len(thin)):
                tr = pd.concat(thin[:i], ignore_index=True)
                te = thin[i]
                ybar = float(tr[FOCUS].mean())
                bs.append(fit_score(base_cols, tr, te, FOCUS, ybar))
                fs.append(fit_score(base_cols + CANDIDATES["fast"], tr, te, FOCUS, ybar))
            g = np.asarray(fs) - np.asarray(bs)
            t, pv = dm(g)
            print(f"   {dens:>9,} {np.mean(bs):>10.4f} {g.mean():>+9.4f} {t:>7.2f} "
                  f"{pv:>8.3f}  {int((g > 0).sum()):>4d}/{len(g):<3d}")
        print("   The baseline strengthens monotonically with density, but the gain does not")
        print("   move monotonically with it, and the t statistic swings widely. Thinning a")
        print("   different grid at the same density also moves the answer. Read that as the")
        print("   estimate being unstable under subsampling rather than as a density trend:")
        print("   the spread across arbitrary sampling choices is about the size of the effect,")
        print("   so no single density's t statistic should be trusted on its own.")
        return

    per_day = {h: {"base": []} | {k: [] for k in CANDIDATES} for h in horizons}

    for i in range(1, len(days)):
        tr = pd.concat(days[:i], ignore_index=True)
        te = days[i]
        print(f"   fold {i}/{len(days) - 1}, train {len(tr):,} rows", flush=True)
        for h in horizons:
            ybar = float(tr[h].mean())
            per_day[h]["base"].append(fit_score(base_cols, tr, te, h, ybar))
            for fam, cols in CANDIDATES.items():
                per_day[h][fam].append(fit_score(base_cols + cols, tr, te, h, ybar))

    print(f"\n1. incremental out-of-sample R2 over HAR+FLOW, mean of "
          f"{len(days) - 1} walk-forward test days")
    print(f"   {'horizon':>8s} {'HAR+FLOW':>10s} " + " ".join(f"{k:>12s}" for k in CANDIDATES))
    for h in horizons:
        b = np.mean(per_day[h]["base"])
        row = " ".join(f"{np.mean(per_day[h][k]) - b:>+12.4f}" for k in CANDIDATES)
        print(f"   {h:>8s} {b:>10.4f} {row}")

    print("\n2. Diebold-Mariano on the per-day gain, with a Holm correction over all "
          f"{len(horizons) * len(CANDIDATES)} tests")
    raw = {}
    for h in horizons:
        b = np.asarray(per_day[h]["base"])
        for fam in CANDIDATES:
            raw[f"{fam}/{h}"] = dm(np.asarray(per_day[h][fam]) - b)
    adj = holm([(k, v[1]) for k, v in raw.items()])
    print(f"   {'family/horizon':>20s} {'gain':>9s} {'t':>7s} {'p raw':>8s} {'p Holm':>8s}"
          f"  {'days up':>8s}")
    for h in horizons:
        for fam in CANDIDATES:
            k = f"{fam}/{h}"
            g = np.asarray(per_day[h][fam]) - np.asarray(per_day[h]["base"])
            t, p = raw[k]
            print(f"   {k:>20s} {g.mean():>+9.4f} {t:>7.2f} {p:>8.3f} {adj[k]:>8.3f}"
                  f"  {int((g > 0).sum()):>4d}/{len(g):<3d}")

    print("\n3. verdict")
    win = [k for k, (t, p) in raw.items() if adj[k] < 0.05 and t > 0]
    if win:
        print("   survives the correction: " + ", ".join(sorted(win)))
    else:
        print("   nothing survives the multiple-testing correction.")
        best = max(raw, key=lambda k: raw[k][0] if not np.isnan(raw[k][0]) else -9)
        t, p = raw[best]
        print(f"   the strongest nominal result is {best}, t = {t:+.2f}, raw p = {p:.3f}, "
              f"Holm p = {adj[best]:.3f}.")
        print("   Sixteen tests were run, so one nominal winner is what noise produces.")
        print("   Before reading anything into the strongest cell, run --ladder: the gain from")
        print("   this store moves by about its own size across subsample choices, so a single")
        print("   density's t statistic does not settle whether the effect is there.")


    # --- 4. attribute the fast-band gain to a mechanism -------------------------------------
    # Reported whatever section 3 concluded. The horizon is fixed at FOCUS in advance because
    # that is where a sub-10ms family should act; picking the best horizon after the fact would
    # be the same selection problem the Holm correction exists to handle.
    print(f"\n4. what inside the fast family moves {FOCUS}, same walk-forward")
    b = np.asarray(per_day[FOCUS]["base"])
    print(f"   {'subfamily':>18s} {'cols':>5s} {'gain':>9s} {'t':>7s} {'p raw':>8s}  "
          f"{'days up':>8s}")
    folds = [(pd.concat(days[:i], ignore_index=True), days[i]) for i in range(1, len(days))]
    for name, cols in FAST_PARTS.items():
        sc = np.asarray([fit_score(base_cols + cols, tr, te, FOCUS, float(tr[FOCUS].mean()))
                         for tr, te in folds])
        g = sc - b
        t, p = dm(g)
        print(f"   {name:>18s} {len(cols):>5d} {g.mean():>+9.4f} {t:>7.2f} {p:>8.3f}  "
              f"{int((g > 0).sum()):>4d}/{len(g):<3d}")

    # --- 5. is the gain a seed artefact? -----------------------------------------------------
    print(f"\n5. seed stability of fast on {FOCUS}, gain over HAR+FLOW per GBM seed")
    for seed in (0, 1, 2):
        kw = {**GBM_KW, "random_state": seed}
        g = []
        for tr, te in folds:
            ybar = float(tr[FOCUS].mean())
            sc = {}
            for lab, cols in (("base", base_cols), ("fast", base_cols + CANDIDATES["fast"])):
                m = HistGradientBoostingRegressor(**kw).fit(tr[cols].to_numpy(),
                                                            tr[FOCUS].to_numpy())
                sc[lab] = oos_r2(te[FOCUS].to_numpy(),
                                 m.predict(te[cols].to_numpy()), ybar)
            g.append(sc["fast"] - sc["base"])
        g = np.asarray(g)
        t, p = dm(g)
        print(f"   seed {seed}   gain {g.mean():>+7.4f}   t {t:>5.2f}   p {p:.3f}   "
              f"days up {int((g > 0).sum())}/{len(g)}")


if __name__ == "__main__":
    main()
