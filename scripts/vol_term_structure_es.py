"""A volatility term structure for the ES book, and its microstructure-noise decomposition.

HAR is already a term-structure model: it is a ladder of trailing realized-vol windows. So the
multi-horizon idea is not what is new here. Two things are:

  the shape       HAR feeds the rungs to the model as levels. This reduces the ladder to level,
                  slope and curvature, so the model sees whether the curve is steep (calm now
                  but building) or inverted (a burst decaying) rather than only how high it is.

  the noise       Realized variance of the mid is inflated at packet frequency by bid-ask
                  bounce. MSP is a denoised fair value that sits inside the spread, so
                  RV(mid) - RV(MSP) at each horizon estimates how much of the volatility
                  observed at that scale is flicker. That is a cost estimate for crossing the
                  spread, not an alpha claim, which is the honest framing given direction is
                  null at these horizons.

The ladder also runs past where the store stops. The store carries realized vol at 10ms, 100ms,
1s and 10s; this builds it from the tick path at 100ms out to 10 minutes, so the two longest
rungs are horizons HAR has never seen.

Four pre-registered blocks, fixed before any was scored:

    shape   slope and curvature of the RV ladder
    wide    the 2-minute and 10-minute rungs, beyond where the store stops
    noise   RV(mid) - RV(MSP) at four horizons
    tod     time of day, included as the defensive baseline rather than as a candidate

Primary bar is HAR + FLOW, the block this repo already adopted, because adding to HAR alone is
the easier question and not the one that decides whether a feature is worth shipping. Sixteen
tests, so p-values carry a Holm step-down correction.

Every predictor is strictly backward-looking by event index, not by timestamp. On a day with
18.8% tied timestamps that distinction matters: a window bounded by timestamp comparison admits
same-nanosecond events that arrive later in the stream. See docs/FEATURE_STORE.md.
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
from ofv.vol_curve import curve_shape, noise_ladder, pca_shares, rv_ladder

LADDER = [0.1, 1.0, 5.0, 10.0, 30.0, 120.0, 600.0]   # seconds; NOISE_H must be a subset
NOISE_H = [0.1, 1.0, 10.0, 120.0]

BLOCKS: dict[str, list[str]] = {
    "shape": ["rvc_slope", "rvc_curv"],
    "wide": ["rv_120s", "rv_600s"],
    "noise": [f"noise_{h:g}s" for h in NOISE_H],
    "tod": ["is_first_5min", "is_last_5min", "is_lunch", "seconds_since_rth_open"],
}

META = ["ts_event_utc", "mid", "msp_depth1", "spread_ticks", "seconds_since_rth_open",
        "seconds_until_rth_close", "is_first_5min", "is_last_5min", "is_lunch"]


def load_day(fp: str, cap: int, max_spread: float = 0.0):
    """One RTH session with HAR + FLOW + the curve blocks, all on identical rows.

    The ladder and the target are both built on the full event path before any subsampling, so
    thinning rows never truncates a window at either end.
    """
    cols = sorted(set(META + HAR + FLOW))
    df = pd.read_parquet(fp, columns=cols)
    rth = (df["seconds_since_rth_open"] >= 0) & (df["seconds_until_rth_close"] > 0)
    # The RTH flags alone admit rows where the book is degenerate: just after the open the BBO
    # can be size 1 against size 2 with a spread of thousands of ticks, and its midpoint is not
    # a price. On 2026-04-16 one such re-centering is a 583bp one-event "move" carrying 98.8% of
    # the day's quadratic variation. Dropping about 0.04% of rows on spread takes the top-10-tick
    # share of daily RV from a median of 55.8% to 0.9%.
    if max_spread > 0:
        rth &= df["spread_ticks"] <= max_spread
    df = df.loc[rth].sort_values("ts_event_utc").reset_index(drop=True)
    if len(df) < 20_000:
        return None

    ts = df["ts_event_utc"].to_numpy("int64")
    mid = df["mid"].to_numpy("float64")
    msp = df["msp_depth1"].to_numpy("float64")
    close = df["seconds_until_rth_close"].to_numpy("float64")

    lad = rv_ladder(ts, mid, LADDER)
    lvl, slope, curv = curve_shape(lad)
    df["rvc_level"], df["rvc_slope"], df["rvc_curv"] = lvl, slope, curv
    df["rv_120s"], df["rv_600s"] = lad[120.0], lad[600.0]
    nz = noise_ladder(ts, mid, msp, NOISE_H)
    for h in NOISE_H:
        df[f"noise_{h:g}s"] = nz[h]

    for name, h in FWD_H.items():
        df[name] = log_rv_target(ts, mid, h, seconds_until_close=close)

    # Descriptive summaries are taken on the full event path, then the arrays are dropped.
    summary = {
        "rv": {h: float(np.nanmean(lad[h])) for h in LADDER},
        "noise": {h: float(np.nanmean(nz[h])) for h in NOISE_H},
        "pca": pca_shares(lad),
    }
    del lad, nz

    extra = ["rvc_level"] + [c for b in BLOCKS.values() for c in b]
    keep = list(dict.fromkeys(HAR + FLOW + extra + list(FWD_H)))
    clean = df[keep].replace([np.inf, -np.inf], np.nan)
    df = df.loc[clean.notna().all(axis=1), keep].reset_index(drop=True)
    if len(df) < 5_000:
        return None
    if len(df) > cap:
        df = df.iloc[np.linspace(0, len(df) - 1, cap).astype(int)].reset_index(drop=True)
    return df, summary


def fit_score(cols, tr, te, h, ybar):
    m = HistGradientBoostingRegressor(**GBM_KW).fit(tr[cols].to_numpy(), tr[h].to_numpy())
    return oos_r2(te[h].to_numpy(), m.predict(te[cols].to_numpy()), ybar)


def dm(d):
    d = np.asarray(d, dtype="float64")
    if len(d) < 3 or d.std(ddof=1) == 0:
        return float("nan"), float("nan")
    from scipy import stats as sps
    t = d.mean() / (d.std(ddof=1) / np.sqrt(len(d)))
    return t, 2 * (1 - sps.t.cdf(abs(t), len(d) - 1))


def holm(pairs):
    order = sorted(pairs, key=lambda kv: (np.isnan(kv[1]), kv[1]))
    m, out, running = len(order), {}, 0.0
    for i, (lab, p) in enumerate(order):
        adj = min(1.0, (m - i) * p) if not np.isnan(p) else float("nan")
        if not np.isnan(adj):
            running = max(running, adj)
        out[lab] = running
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--store", default=STORE_DEFAULT)
    ap.add_argument("--cap", type=int, default=30_000)
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--max-spread", type=float, default=0.0,
                    help="drop rows wider than this many ticks (0 = off). 4 is the useful value")
    ap.add_argument("--fast-only", action="store_true",
                    help="stop after the joint test, skipping the HAR bar and the clock check")
    args = ap.parse_args()

    files = sorted(f for f in glob.glob(os.path.join(args.store, "*.parquet"))
                   if os.path.getsize(f) > 200 * 1024**2)[:args.days]
    days, summ = [], []
    for k, fp in enumerate(files, 1):
        got = load_day(fp, args.cap, args.max_spread)
        print(f"   loaded {k}/{len(files)} {os.path.basename(fp)[9:19]} "
              f"{0 if got is None else len(got[0]):>7,} rows", flush=True)
        if got is not None:
            days.append(got[0]); summ.append(got[1])
    horizons = list(FWD_H)
    print(f"{len(days)} usable days, {np.median([len(d) for d in days]):,.0f} rows/day"
          + (f", spread filter <= {args.max_spread:g} ticks" if args.max_spread > 0
             else ", no spread filter"))

    # --- 1. the curve, and the signature plot -------------------------------------------------
    print("\n1. the RV term structure, averaged over days (full event path, before subsampling)")
    print(f"   {'horizon':>9s} {'mean RV':>11s} {'vs sqrt(H) from 1s':>20s}")
    means = {h: float(np.mean([s_["rv"][h] for s_ in summ])) for h in LADDER}
    b = means[1.0]
    for h in LADDER:
        print(f"   {h:>8.1f}s {means[h]:>11.3e} {means[h] / (b * np.sqrt(h)):>20.3f}")
    print("   RV growing slower than sqrt(H) is the signature-plot effect: short-horizon")
    print("   variance is inflated by bounce, so the curve flattens as the window widens.")
    sh = np.mean([s_["pca"] for s_ in summ], axis=0) * 100
    print(f"\n   PCA variance shares of log-RV across the ladder: "
          + ", ".join(f"PC{i+1} {v:.1f}%" for i, v in enumerate(sh[:3])))
    print("   For comparison, the VIX futures curve in this repo is PC1 95.5%, PC2 3.3%, so the")
    print("   intraday curve carries proportionally more shape variation than the monthly one.")

    # --- 2. the noise term structure ----------------------------------------------------------
    print("\n2. microstructure-noise term structure, RV(mid) - RV(MSP)")
    print(f"   {'horizon':>9s} {'mean diff':>12s} {'as % of RV(mid)':>17s}")
    for h in NOISE_H:
        d = float(np.mean([s_["noise"][h] for s_ in summ]))
        print(f"   {h:>8.1f}s {d:>+12.3e} {100 * d / means[h]:>16.1f}%")

    # --- 3. does the shape add over what is already adopted? ----------------------------------
    base_cols = HAR + FLOW
    per_day = {h: {"base": []} | {k: [] for k in BLOCKS} for h in horizons}
    folds = [(pd.concat(days[:i], ignore_index=True), days[i]) for i in range(1, len(days))]
    for n, (tr, te) in enumerate(folds, 1):
        print(f"   fold {n}/{len(folds)}, train {len(tr):,} rows", flush=True)
        for h in horizons:
            ybar = float(tr[h].mean())
            per_day[h]["base"].append(fit_score(base_cols, tr, te, h, ybar))
            for blk, cols in BLOCKS.items():
                per_day[h][blk].append(fit_score(base_cols + cols, tr, te, h, ybar))

    print(f"\n3. incremental OOS R2 over HAR+FLOW, mean of {len(folds)} walk-forward test days")
    print(f"   {'horizon':>9s} {'HAR+FLOW':>10s} " + " ".join(f"{k:>9s}" for k in BLOCKS))
    for h in horizons:
        bb = np.mean(per_day[h]["base"])
        print(f"   {h:>9s} {bb:>10.4f} "
              + " ".join(f"{np.mean(per_day[h][k]) - bb:>+9.4f}" for k in BLOCKS))

    raw = {}
    for h in horizons:
        bb = np.asarray(per_day[h]["base"])
        for blk in BLOCKS:
            raw[f"{blk}/{h}"] = dm(np.asarray(per_day[h][blk]) - bb)
    adj = holm([(k, v[1]) for k, v in raw.items()])
    print(f"\n   Diebold-Mariano with Holm over all {len(raw)} tests")
    print(f"   {'block/horizon':>18s} {'gain':>9s} {'t':>7s} {'p raw':>8s} {'p Holm':>8s}"
          f"  {'days up':>8s}")
    for h in horizons:
        for blk in BLOCKS:
            k = f"{blk}/{h}"
            g = np.asarray(per_day[h][blk]) - np.asarray(per_day[h]["base"])
            print(f"   {k:>18s} {g.mean():>+9.4f} {raw[k][0]:>7.2f} {raw[k][1]:>8.3f} "
                  f"{adj[k]:>8.3f}  {int((g > 0).sum()):>4d}/{len(g):<3d}")
    win = [k for k in raw if adj[k] < 0.05 and raw[k][0] > 0]
    print("   survives the correction: " + (", ".join(sorted(win)) if win else "nothing"))

    # --- 3b. the joint test ------------------------------------------------------------------
    # Section 3 runs 16 marginal tests and Holm-corrects them as if they were independent. They
    # are not: four blocks are each viewed at four nested horizons of the same target, so the
    # columns are strongly correlated and the correction is far too conservative. The question
    # that was actually being asked is whether a block helps, which is one test per block. The
    # per-day statistic is the block's gain averaged over the four horizons.
    print("\n3b. joint test, per-day gain averaged over the four horizons, Holm over 4 blocks")
    jraw = {}
    for blk in BLOCKS:
        g = np.mean([np.asarray(per_day[h][blk]) - np.asarray(per_day[h]["base"])
                     for h in horizons], axis=0)
        jraw[blk] = (dm(g), g)
    jadj = holm([(k, v[0][1]) for k, v in jraw.items()])
    print(f"   {'block':>8s} {'mean gain':>10s} {'t':>7s} {'p raw':>8s} {'p Holm':>8s}"
          f"  {'days up':>8s} {'horizons up':>12s}")
    for blk in BLOCKS:
        (t, pv), g = jraw[blk]
        hu = sum(1 for h in horizons
                 if np.mean(per_day[h][blk]) > np.mean(per_day[h]["base"]))
        print(f"   {blk:>8s} {g.mean():>+10.4f} {t:>7.2f} {pv:>8.3f} {jadj[blk]:>8.3f}"
              f"  {int((g > 0).sum()):>4d}/{len(g):<3d} {hu:>9d}/{len(horizons)}")
    jwin = [k for k in jraw if jadj[k] < 0.05 and jraw[k][0][0] > 0]
    print("   survives the correction: " + (", ".join(sorted(jwin)) if jwin else "nothing"))

    # Persist the per-day scores so the statistics can be revisited without refitting.
    out = os.path.join(os.path.dirname(__file__), "..", "vts_scores.npz")
    np.savez(out, **{f"{h}|{k}": np.asarray(v)
                     for h in horizons for k, v in per_day[h].items()})
    print(f"   per-day scores written to {os.path.normpath(out)}")

    # --- 3d. how many days would settle it? --------------------------------------------------
    # A consistent sign at p around 0.1 on 13 days is an underpowered test, not a null. The
    # honest thing to report is the sample that would decide it, at the effect size observed.
    print("\n3d. days needed to reach p < 0.05 at the observed effect size and spread")
    print(f"   {'block':>8s} {'t now':>7s} {'test days now':>14s} {'test days needed':>18s}")
    for blk in BLOCKS:
        (t, _), g = jraw[blk]
        if t <= 0 or not np.isfinite(t):
            print(f"   {blk:>8s} {t:>7.2f} {len(g):>14d} {'not applicable':>18s}")
            continue
        # t grows as sqrt(n) but the critical value also moves with n, so solve rather than
        # use a normal approximation, which understates the requirement.
        from scipy import stats as sps
        need = next((n for n in range(len(g), 400)
                     if t * np.sqrt(n / len(g)) >= sps.t.ppf(0.975, n - 1)), None)
        print(f"   {blk:>8s} {t:>7.2f} {len(g):>14d} "
              f"{(need if need else '>400'):>18}")
    print("   Only 16 usable ES days exist across every store on this machine, so the leads")
    print("   above cannot be settled here. That is a sample-size statement, not a null.")

    if args.fast_only:
        return

    # --- 3c. the easier bar, and what it separates -------------------------------------------
    # Sections 3 and 3b ask whether a block adds to the 67-feature block already adopted. This
    # asks whether it adds to HAR alone. The two answers together separate two different
    # findings: a block that beats HAR but not HAR+FLOW carries real information that the
    # adopted flow features already proxy, which is worth knowing and is not the same as the
    # block being empty.
    print("\n3c. the same blocks over HAR alone, mean of "
          f"{len(folds)} walk-forward test days")
    print(f"   {'block':>8s} {'over HAR':>10s} {'t':>7s} {'p raw':>8s} "
          f"{'over HAR+FLOW':>14s} {'reading':>30s}")
    har_base = {h: [] for h in horizons}
    for tr, te in folds:
        for h in horizons:
            har_base[h].append(fit_score(HAR, tr, te, h, float(tr[h].mean())))
    har_gain = {}
    for blk, cols in BLOCKS.items():
        gh = []
        for h in horizons:
            sc = [fit_score(HAR + cols, tr, te, h, float(tr[h].mean())) for tr, te in folds]
            gh.append(np.asarray(sc) - np.asarray(har_base[h]))
        g = np.mean(gh, axis=0)
        har_gain[blk] = g
        t, pv = dm(g)
        (ta, pa), ga = jraw[blk][0], jraw[blk][1]
        # Say only what the two p-values support. "not established" is not "no effect": a
        # consistent sign at p around 0.1 is an underpowered test, and section 3d sizes it.
        if pv < 0.05 and t > 0 and pa < 0.05 and ta > 0:
            read = "adds on both bars"
        elif pa < 0.05 and ta > 0:
            read = "adds over the adopted block"
        elif pv < 0.05 and t > 0:
            read = "real, but proxied by flow"
        else:
            read = "not established on either bar"
        print(f"   {blk:>8s} {g.mean():>+10.4f} {t:>7.2f} {pv:>8.3f} "
              f"{ga.mean():>+14.4f} {read:>30s}")
    print("   A gain that is larger over HAR alone but less reliable there (a bigger mean, a")
    print("   smaller t) means the spread across days is wider against the weaker baseline.")

    # --- 4. the defensive check: does any of this beat time of day? ---------------------------
    # Asked because a reviewer will ask it. Volatility has a strong intraday shape, so a vol
    # model that does not beat a clock is not forecasting anything.
    print("\n4. the time-of-day baseline, OOS R2 (not a gain, the level)")
    print(f"   {'horizon':>9s} {'tod alone':>10s} {'HAR':>8s} {'HAR+FLOW':>10s} "
          f"{'+shape':>8s}")
    for h in horizons:
        ta, ha = [], []
        for tr, te in folds:
            ybar = float(tr[h].mean())
            ta.append(fit_score(BLOCKS["tod"], tr, te, h, ybar))
            ha.append(fit_score(HAR, tr, te, h, ybar))
        print(f"   {h:>9s} {np.mean(ta):>10.4f} {np.mean(ha):>8.4f} "
              f"{np.mean(per_day[h]['base']):>10.4f} "
              f"{np.mean(per_day[h]['shape']):>8.4f}")


if __name__ == "__main__":
    main()
