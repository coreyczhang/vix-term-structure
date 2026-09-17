"""Three changes to the vol ladder test: range target, tail classifier, tree structure.

VOL_LADDER.md reports what these produced. This file records why each change was made and how it
is set up, which is the part that does not belong in a results document.


1. RANGE AS THE TARGET
======================
WHAT   Predict the range of the next H seconds, highest mid minus lowest, in ticks, instead of
       forward realized volatility.

WHY    They are different questions. Realized volatility accumulates every price change inside the
       window. Range measures only the distance between the extremes, so a path that runs ten
       ticks up and ten ticks back scores high on the first and near zero on the second.

       Range is also the quantity a desk is exposed to. An order working in the market fills
       somewhere between the extremes and a bracket is set against them, so range is closer to
       what an execution actually costs than a statistical summary of the path.

       It turned out to matter for a second reason that was not the motivation. Seconds carrying
       no quote are forward filled and contribute a zero return, so forward realized volatility
       partly measures how many seconds carried a quote at all, and a ten-minute trailing window
       predicts that almost mechanically. That is why the +0.51 this script reports on rvfwd is
       not a result. Range is unaffected, because repeating a price moves neither extreme.

HOW    Walk-forward by session: training rows never come from a session that is later scored.
       Model class held fixed across arms, so a difference is attributable to the columns rather
       than to tuning. Arms are the ladder as the store stops today (1s, 5s, 10s) against that
       plus the two long rungs (120s, 600s).

       NOTE ON THE BASELINE. This runs on the 1-second archive, which carries only top-of-book
       price, so there are no order-flow columns in either arm. The +0.0334 reported in
       VOL_LADDER.md clears a baseline of 67 features that already includes the flow block. The
       gains here clear three volatility rungs. They are not the same bar and should not be
       quoted as though they were. Whether the long rungs still earn their place alongside flow
       is untested on this target.


2. A CLASSIFIER ON THE TAILS
============================
WHAT   Two binary classifiers, one per tail, in place of a regressor on the value.

           spike   target above the training distribution's 84.13th percentile
           calm    target below the training distribution's 15.87th percentile

WHY    A forecast of ordinary activity does not change a decision. Acting happens when the next
       window will be unusually busy or unusually quiet. A regression spends most of its capacity
       fitting the dense middle of the distribution, which is the part no decision rests on.

       Both tails are fitted rather than just the spike, because reporting one would be a
       selection: the gain differs between them by about a factor of two.

HOW    The percentiles are where one standard deviation falls under a normal, so this is the
       one-sigma cut asked for, defined so that a skewed target cannot distort it.

       Mean plus or minus one SD does not work here, and the reason is worth recording. Both
       targets are bounded below and can be exactly zero: over 120 seconds about 1.5% of seconds
       see no change in the midpoint. On a log scale a zero becomes a large negative outlier,
       which inflates the standard deviation enough to push the upper cut past the maximum of the
       data. An earlier version of this script did that and silently labelled nothing as a spike
       on some training windows.

       The cut is estimated on TRAINING SESSIONS ONLY and carried forward unchanged, so no window
       is labelled using its own distribution. That is what makes this a forecast rather than a
       description, and it is why realized base rates sit near but not exactly at 15.87%.

       Scored with ROC AUC, where 0.50 is a coin flip, and with average precision, read against
       the base rate printed beside it rather than against 0.5.


3. TREE STRUCTURE
=================
WHAT   Report how deep the trees go, how often they split, and which column is tested at each
       depth, rather than which columns rank as important.

WHY    An importance ranking establishes that a column matters. It cannot distinguish a column
       that sets the regime near the root from one making small corrections near the leaves, and
       those are different arguments for carrying it. A regime split at the root is the part that
       cannot be rebuilt from the fast columns.

HOW    Walk the fitted `_predictors`, take the non-leaf nodes, and tabulate `feature_idx` against
       `depth`. Reported for the first training window only, since the structure is the same shape
       at every horizon.


ASSUMPTIONS, AND WHERE THEY BITE
================================
  Seconds with no quote are forward filled, which is the rvfwd problem described above.

  The file is not a clean one-second grid: a session carries about 42,000 duplicate timestamps.
  Those all sit outside regular hours. Inside the 08:30 to 15:00 window it runs at exactly 1.00
  rows per second, so a row offset there really is a second. The resample is kept anyway, to make
  the horizon a wall-clock quantity by construction. It is a safety net, not a correction.

  Regular hours only. The opening dislocation documented in HFT_REPORT.md is worst outside it.

  The last H seconds of each session are dropped, so no target reaches past the close.

  Sessions are treated as independent in the per-arm means. Consecutive scored sessions share most
  of their training window, so any t computed downstream runs high.

  The tails are defined per training window, so the threshold moves with the volatility regime. A
  fixed threshold across the whole sample would label 2020 as one long spike and say nothing.

  The classifier has never been shown a calendar. Scheduled events are tested separately in
  `fomc_spike_test.py`, where the model assigns 4.5% going into windows that spike 43% of the
  time.

    uv run python scripts/ladder_range_classifier.py
    uv run python scripts/ladder_range_classifier.py --sessions 120 --horizons 30,120
"""
from __future__ import annotations

import argparse
import glob
import os
import sys
from collections import Counter, defaultdict

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.metrics import average_precision_score, roc_auc_score

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from ofv.arms import oos_r2
from ofv.vol_curve import trailing_rv

DIR = r"F:\data\databento\ES_bbo_1s"
TICK = 0.25
HAR = [1.0, 5.0, 10.0]
WIDE = [120.0, 600.0]
EPS = 1e-9

ARMS = {
    "har": [f"rv_{h:g}s" for h in HAR],
    "har_wide": [f"rv_{h:g}s" for h in HAR + WIDE],
}
GBM = dict(max_iter=100, learning_rate=0.08, max_leaf_nodes=31, random_state=0)
# One standard deviation under a normal is the 15.87th and 84.13th percentile.
SIGMA_LO, SIGMA_HI = 0.1587, 0.8413


# ------------------------------------------------------------------ data
def load_day(fp: str, horizons, cap: int):
    """One session on a strict one-second clock, with the ladder and both targets attached."""
    df = pd.read_parquet(fp, columns=["chicago_timestamp", "bid_px_00", "ask_px_00"])
    df = df.dropna(subset=["bid_px_00", "ask_px_00"])
    df = df[(df["bid_px_00"] > 0) & (df["ask_px_00"] > 0)]
    if len(df) < 5_000:
        return None

    ct = pd.to_datetime(df["chicago_timestamp"])
    t = ct.dt.time
    df = df.loc[(t >= pd.Timestamp("08:30").time()) & (t <= pd.Timestamp("15:00").time())]
    if len(df) < 5_000:
        return None
    ct = pd.to_datetime(df["chicago_timestamp"])

    # Strict one-second clock. Inside regular hours the file already runs at one row a second,
    # so this changes almost nothing; it is here so the horizon is a wall-clock quantity by
    # construction rather than by a property of the file.
    mid = (df["bid_px_00"].to_numpy("float64") + df["ask_px_00"].to_numpy("float64")) / 2.0
    s = pd.Series(mid, index=ct.dt.floor("s").to_numpy())
    s = s.groupby(level=0).last()
    full = pd.date_range(s.index[0], s.index[-1], freq="1s")
    s = s.reindex(full).ffill()
    if len(s) < 3_000:
        return None

    m = s.to_numpy("float64")
    ts = np.arange(len(m), dtype="int64") * 1_000_000_000  # the grid is exact, so this is the clock
    out = {f"rv_{h:g}s": trailing_rv(ts, m, h) for h in HAR + WIDE}

    n = len(m)
    r = np.zeros(n)
    good = (m[1:] > 0) & (m[:-1] > 0)
    r[1:][good] = np.log(m[1:][good] / m[:-1][good])
    csum = np.concatenate([[0.0], np.cumsum(r ** 2)])
    ser = pd.Series(m)
    for H in horizons:
        # forward realized volatility over (t, t+H]
        rv = np.full(n, np.nan)
        rv[: n - H] = np.sqrt(np.clip(csum[H:][: n - H] - csum[: n - H], 0.0, None))
        out[f"rvfwd_{H}"] = np.log(rv + EPS)
        # forward range over (t, t+H], in ticks. rolling(H) then shift(-H) lands the window
        # that starts one second after t, which is what "the next H seconds" has to mean.
        hi = ser.rolling(H).max().shift(-H).to_numpy()
        lo = ser.rolling(H).min().shift(-H).to_numpy()
        out[f"range_{H}"] = (hi - lo) / TICK

    d = pd.DataFrame(out).replace([np.inf, -np.inf], np.nan).dropna().reset_index(drop=True)
    if len(d) < 1_500:
        return None
    if len(d) > cap:
        d = d.iloc[np.linspace(0, len(d) - 1, cap).astype(int)].reset_index(drop=True)
    return d


# ------------------------------------------------------------------ tree structure
def tree_stats(model, cols):
    """Depth, split count and which feature splits at each depth, over every tree in the fit."""
    depths, splits, leaves = [], [], []
    by_feat = Counter()
    by_depth = defaultdict(Counter)
    for stage in model._predictors:
        for tree in stage:
            nodes = tree.nodes
            inner = nodes[~nodes["is_leaf"].astype(bool)]
            depths.append(int(tree.get_max_depth()))
            leaves.append(int(tree.get_n_leaf_nodes()))
            splits.append(len(inner))
            for f, dp in zip(inner["feature_idx"], inner["depth"]):
                by_feat[cols[int(f)]] += 1
                by_depth[int(dp)][cols[int(f)]] += 1
    return dict(n_trees=len(depths), depth_mean=float(np.mean(depths)),
                depth_max=int(np.max(depths)), splits_mean=float(np.mean(splits)),
                splits_total=int(np.sum(splits)), leaves_mean=float(np.mean(leaves)),
                by_feat=by_feat, by_depth=by_depth)


def print_tree_stats(name, st, cols):
    print(f"\n   --- {name} ---")
    print(f"   {st['n_trees']} trees, depth mean {st['depth_mean']:.2f} max {st['depth_max']}, "
          f"{st['splits_mean']:.1f} splits per tree, {st['splits_total']} splits in total, "
          f"{st['leaves_mean']:.1f} leaves per tree")
    tot = sum(st["by_feat"].values()) or 1
    print("   splits by feature:      "
          + "  ".join(f"{c} {st['by_feat'][c] / tot:.0%}" for c in cols))
    print(f"   {'depth':>5s} {'splits':>7s}  feature share at that level")
    for dp in sorted(st["by_depth"]):
        c = st["by_depth"][dp]
        n = sum(c.values())
        top = "  ".join(f"{k} {v / n:.0%}" for k, v in c.most_common())
        print(f"   {dp:>5d} {n:>7d}  {top}")


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sessions", type=int, default=250)
    ap.add_argument("--horizons", default="10,30,60,120,300")
    ap.add_argument("--cap", type=int, default=6_000)
    ap.add_argument("--train", type=int, default=20)
    ap.add_argument("--step", type=int, default=25)
    args = ap.parse_args()
    horizons = [int(x) for x in args.horizons.split(",")]

    files = sorted(glob.glob(os.path.join(DIR, "*.parquet")))[-args.sessions:]
    days = []
    for k, fp in enumerate(files, 1):
        d = load_day(fp, horizons, args.cap)
        if d is not None:
            days.append(d)
        if k % 25 == 0 or k == len(files):
            print(f"   loaded {k}/{len(files)}, kept {len(days)}", flush=True)
    if len(days) <= args.train:
        raise SystemExit("not enough usable sessions")

    print(f"\nES, {len(days)} sessions, {np.median([len(d) for d in days]):,.0f} rows each, "
          f"{os.path.basename(files[0])[:8]} to {os.path.basename(files[-1])[:8]}")
    print("targets: rvfwd = log realized vol over the next H seconds;  "
          "range = max mid - min mid over the same window, in ticks\n")

    reg = {t: {H: {a: [] for a in ARMS} for H in horizons} for t in ("rvfwd", "range")}
    clf = {t: {H: {a: {"spike": [], "calm": []} for a in ARMS} for H in horizons}
           for t in ("rvfwd", "range")}
    base = {t: {H: {"spike": [], "calm": []} for H in horizons} for t in ("rvfwd", "range")}
    trees = {}

    for start in range(args.train, len(days), args.step):
        tr = pd.concat(days[max(0, start - args.train):start], ignore_index=True)
        test = days[start:start + args.step]
        for t in ("rvfwd", "range"):
            for H in horizons:
                col = f"{t}_{H}"
                y = tr[col].to_numpy("float64")
                # One sigma by quantile. Both targets have a point mass at zero, and on a log
                # scale that becomes an outlier large enough to drag mean + 1 SD past the data.
                hi_cut = float(np.quantile(y, SIGMA_HI))
                lo_cut = float(np.quantile(y, SIGMA_LO))
                ytr_hi = (y > hi_cut).astype(int)
                ytr_lo = (y < lo_cut).astype(int)
                ybar = float(y.mean())

                fits = {}
                for a, cols in ARMS.items():
                    Xtr = tr[cols].to_numpy()
                    fits[a] = dict(
                        reg=HistGradientBoostingRegressor(**GBM).fit(Xtr, y),
                        spike=HistGradientBoostingClassifier(**GBM).fit(Xtr, ytr_hi)
                        if ytr_hi.sum() > 30 else None,
                        calm=HistGradientBoostingClassifier(**GBM).fit(Xtr, ytr_lo)
                        if ytr_lo.sum() > 30 else None)
                if (t, H) not in trees:
                    trees[(t, H)] = {
                        "regressor": tree_stats(fits["har_wide"]["reg"], ARMS["har_wide"]),
                        "spike classifier": tree_stats(fits["har_wide"]["spike"],
                                                       ARMS["har_wide"])
                        if fits["har_wide"]["spike"] is not None else None}

                for te in test:
                    yy = te[col].to_numpy("float64")
                    hi_lab, lo_lab = (yy > hi_cut).astype(int), (yy < lo_cut).astype(int)
                    base[t][H]["spike"].append(hi_lab.mean())
                    base[t][H]["calm"].append(lo_lab.mean())
                    for a, cols in ARMS.items():
                        Xte = te[cols].to_numpy()
                        reg[t][H][a].append(oos_r2(yy, fits[a]["reg"].predict(Xte), ybar))
                        for tail, lab in (("spike", hi_lab), ("calm", lo_lab)):
                            m = fits[a][tail]
                            if m is None or lab.sum() < 5 or lab.sum() == len(lab):
                                continue
                            p = m.predict_proba(Xte)[:, 1]
                            clf[t][H][a][tail].append(
                                (roc_auc_score(lab, p), average_precision_score(lab, p),
                                 float(lab.mean())))
        del tr
        print(f"   refit at session {start}", flush=True)

    # ---------------- 1. the range target against forward realized vol ----------------
    for t, label in (("rvfwd", "forward realized volatility (the old target)"),
                     ("range", "high-low RANGE over the window, in ticks (the new target)")):
        n = len(reg[t][horizons[0]]["har"])
        print(f"\n=== 1. {label} ===")
        print(f"    out-of-sample R2, mean over {n} scored sessions")
        print(f"   {'horizon':>8s} {'har':>10s} {'har_wide':>10s} {'gain':>9s} {'t':>7s} "
              f"{'sessions helped':>16s}")
        for H in horizons:
            a = np.array(reg[t][H]["har"])
            b = np.array(reg[t][H]["har_wide"])
            g = b - a
            tstat = g.mean() / (g.std(ddof=1) / np.sqrt(len(g))) if g.std(ddof=1) > 0 else np.nan
            print(f"   {f'{H}s':>8s} {a.mean():>10.4f} {b.mean():>10.4f} {g.mean():>+9.4f} "
                  f"{tstat:>7.2f} {f'{int((g > 0).sum())}/{len(g)}':>16s}")

    # ---------------- 2. the classifier ----------------
    print("\n\n=== 2. classifier on the tails, one sigma by quantile ===")
    print("    Tails are the 15.87th and 84.13th percentiles of the training distribution,")
    print("    which is where one standard deviation falls under a normal.")
    print("    AUC 0.50 is a coin flip. Average precision is read against the base rate")
    print("    beside it, which is the score a constant guess would get.\n")
    for t, label in (("range", "RANGE"), ("rvfwd", "forward realized vol")):
        for tail in ("spike", "calm"):
            print(f"   --- {label}, {tail} tail ---")
            print(f"   {'horizon':>8s} {'base':>7s} {'AUC har':>9s} {'AUC wide':>9s} "
                  f"{'AP har':>8s} {'AP wide':>8s} {'AUC gain':>9s}")
            for H in horizons:
                rows_a = clf[t][H]["har"][tail]
                rows_b = clf[t][H]["har_wide"][tail]
                if not rows_a or not rows_b:
                    print(f"   {f'{H}s':>8s}   no usable folds")
                    continue
                aa, ab = np.array(rows_a), np.array(rows_b)
                print(f"   {f'{H}s':>8s} {aa[:, 2].mean():>7.1%} {aa[:, 0].mean():>9.3f} "
                      f"{ab[:, 0].mean():>9.3f} {aa[:, 1].mean():>8.3f} {ab[:, 1].mean():>8.3f} "
                      f"{ab[:, 0].mean() - aa[:, 0].mean():>+9.3f}")
            print()

    # ---------------- 3. tree structure ----------------
    print("\n=== 3. tree structure of the har_wide fit, first training window ===")
    print("    Depth is how many questions deep the tree goes before it answers. A split is one")
    print("    question. The per-level table says which column is being asked about at that")
    print("    depth, so a tree that sets a regime first and refines it after would show one")
    print("    column dominating the top level and others taking over below it.")
    for H in horizons:
        for t in ("range", "rvfwd"):
            st = trees.get((t, H))
            if not st:
                continue
            for kind, v in st.items():
                if v:
                    print_tree_stats(f"{t} at {H}s, {kind}", v, ARMS["har_wide"])
        break  # the structure is the same shape at every horizon; one is enough to read


if __name__ == "__main__":
    main()
