"""The shape and noise blocks against the full adopted block, on the clean shared store.

This is the test the earlier two could not do.

`vol_term_structure_es.py` had the right bar, HAR plus the 67-feature adopted flow block at
packet frequency, but only 14 sessions of a contaminated local extract, so nothing resolved.
`vol_shape_1s.py` had 370 clean sessions and adequate power, but a six-rung RV ladder as its
baseline and no MSP column, so it could only answer the easy question. It found the shape worth
about +0.0007 R2 there, real and negligible.

This runs the strict bar on the maintained store:

    \\htaanas02\\volume1\\flashdata\\intraday\\htmicro_features\\ES-2026-04  and  ES-2026-05

41 sessions, 524 columns, zero stray rows, against 14 sessions and 311 columns in the local copy.
That clears the 18-to-23-session requirement the power calculation asked for.

Three filters, each for a measured reason rather than a guess:

    recv latency   Drops rows whose receive time is implausibly far from their event time. Real
                   rows sit at 0.1ms; the local extract's stale rows sat at hours. The shared
                   store has none, so this is a guard rather than a fix.
    opening instant  Drops the first seconds after 08:30. On 10 to 14% of shared-store sessions
                   a handful of rows at 08:30:00.001 carry a book with a ~400-tick spread, and
                   because variance is a sum of squares those few rows reach 62% of session
                   variance and inflate it by up to 38%. Latency on them is normal, so this is a
                   real book state and a bad price, not corrupt data.
    spread         A backstop on the same problem.

Blocks are the same four as before so the results are comparable. Refit on a rolling window and
score each following session on its own, which buys per-session gain observations without
refitting every fold.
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
from ofv.features import FLOW, FWD_H, HAR
from ofv.forward_rv import log_rv_target
from ofv.vol_curve import curve_shape, noise_ladder, rv_ladder

STORES = [r"F:\intraday\htmicro_features\ES-2026-04",
          r"F:\intraday\htmicro_features\ES-2026-05"]

LADDER = [0.1, 1.0, 5.0, 10.0, 30.0, 120.0, 600.0]
NOISE_H = [0.1, 1.0, 10.0, 120.0]

_SHAPE = ["rvc_slope", "rvc_curv"]
_WIDE = ["rv_120s", "rv_600s"]
_NOISE = [f"noise_{h:g}s" for h in NOISE_H]

# The four pre-registered blocks, plus nested combinations. All three real blocks come off the
# same RV ladder and are correlated, so a marginal gain measured against HAR+FLOW alone does not
# say whether they are substitutes. The nested arms answer that: if shape adds nothing over wide,
# the recommendation is just "extend the ladder" and the shape reduction is decoration.
BLOCKS = {
    # Single rungs, to see whether the whole gain is one horizon rather than the pair.
    "rv120only": ["rv_120s"],
    "rv600only": ["rv_600s"],
    "shape": _SHAPE,
    "wide": _WIDE,
    "noise": _NOISE,
    "tod": ["is_first_5min", "is_last_5min", "is_lunch", "seconds_since_rth_open"],
    "wide+shape": _WIDE + _SHAPE,
    "wide+noise": _WIDE + _NOISE,
    "wide+shape+noise": _WIDE + _SHAPE + _NOISE,
}

META = ["ts_event_utc", "ts_recv_utc", "mid", "msp_depth1", "spread_ticks",
        "seconds_since_rth_open", "seconds_until_rth_close",
        "is_first_5min", "is_last_5min", "is_lunch"]


def load_day(fp: str, cap: int, max_spread: float, skip_open: float, max_lat_ms: float):
    df = pd.read_parquet(fp, columns=sorted(set(META + HAR + FLOW)))
    keep = (df["seconds_since_rth_open"] >= skip_open) & (df["seconds_until_rth_close"] > 0)
    if max_spread > 0:
        keep &= df["spread_ticks"] <= max_spread
    if max_lat_ms > 0:
        lat = df["ts_recv_utc"].astype("int64") - df["ts_event_utc"].astype("int64")
        keep &= lat.between(0, int(max_lat_ms * 1e6))
    df = df.loc[keep].sort_values("ts_event_utc").reset_index(drop=True)
    if len(df) < 20_000:
        return None

    ts = df["ts_event_utc"].to_numpy("int64")
    mid = df["mid"].to_numpy("float64")
    msp = df["msp_depth1"].to_numpy("float64")
    close = df["seconds_until_rth_close"].to_numpy("float64")

    lad = rv_ladder(ts, mid, LADDER)
    _, slope, curv = curve_shape(lad)
    df["rvc_slope"], df["rvc_curv"] = slope, curv
    df["rv_120s"], df["rv_600s"] = lad[120.0], lad[600.0]
    nz = noise_ladder(ts, mid, msp, NOISE_H)
    for h in NOISE_H:
        df[f"noise_{h:g}s"] = nz[h]
    for name, h in FWD_H.items():
        df[name] = log_rv_target(ts, mid, h, seconds_until_close=close)

    extra = [c for b in BLOCKS.values() for c in b]
    cols = list(dict.fromkeys(HAR + FLOW + extra + list(FWD_H)))
    clean = df[cols].replace([np.inf, -np.inf], np.nan)
    df = df.loc[clean.notna().all(axis=1), cols].reset_index(drop=True)
    if len(df) < 5_000:
        return None
    if len(df) > cap:
        df = df.iloc[np.linspace(0, len(df) - 1, cap).astype(int)].reset_index(drop=True)
    return df


def dm(d):
    d = np.asarray(d, dtype="float64")
    if len(d) < 3 or d.std(ddof=1) == 0:
        return float("nan"), float("nan")
    from scipy import stats as sps
    t = d.mean() / (d.std(ddof=1) / np.sqrt(len(d)))
    return t, 2 * (1 - sps.t.cdf(abs(t), len(d) - 1))


def holm(pairs):
    order = sorted(pairs, key=lambda kv: (np.isnan(kv[1]), kv[1]))
    m, out, run = len(order), {}, 0.0
    for i, (lab, p) in enumerate(order):
        adj = min(1.0, (m - i) * p) if not np.isnan(p) else float("nan")
        if not np.isnan(adj):
            run = max(run, adj)
        out[lab] = run
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cap", type=int, default=50_000)
    ap.add_argument("--train", type=int, default=14, help="rolling train window, sessions")
    ap.add_argument("--step", type=int, default=2, help="sessions scored per refit")
    ap.add_argument("--max-spread", type=float, default=4.0)
    ap.add_argument("--skip-open", type=float, default=5.0,
                    help="seconds after 08:30 to drop; the dislocation is inside the first one")
    ap.add_argument("--max-lat-ms", type=float, default=1000.0)
    args = ap.parse_args()

    files = []
    for st in STORES:
        files += [f for f in sorted(glob.glob(os.path.join(st, "*.parquet")))
                  if os.path.getsize(f) > 200 * 1024**2]
    files.sort(key=lambda f: os.path.basename(f)[9:19])

    days, labels = [], []
    for k, fp in enumerate(files, 1):
        d = load_day(fp, args.cap, args.max_spread, args.skip_open, args.max_lat_ms)
        if d is not None:
            days.append(d)
            labels.append(os.path.basename(fp)[9:19])
        print(f"   loaded {k}/{len(files)} {os.path.basename(fp)[9:19]} "
              f"{0 if d is None else len(d):>7,}", flush=True)
    print(f"\n{len(days)} sessions, {np.median([len(d) for d in days]):,.0f} rows each, "
          f"{labels[0]} to {labels[-1]}")
    print(f"filters: spread <= {args.max_spread:g} ticks, first {args.skip_open:g}s after the "
          f"open dropped, recv latency <= {args.max_lat_ms:g} ms")
    print(f"baseline HAR+FLOW = {len(HAR) + len(FLOW)} features\n")

    horizons = list(FWD_H)
    per = {h: {"base": [], **{b: [] for b in BLOCKS}} for h in horizons}
    base_cols = HAR + FLOW
    for start in range(args.train, len(days), args.step):
        tr = pd.concat(days[max(0, start - args.train):start], ignore_index=True)
        test = days[start:start + args.step]
        for h in horizons:
            ybar = float(tr[h].mean())
            fits = {"base": HistGradientBoostingRegressor(**GBM_KW)
                    .fit(tr[base_cols].to_numpy(), tr[h].to_numpy())}
            for b, cols in BLOCKS.items():
                fits[b] = HistGradientBoostingRegressor(**GBM_KW).fit(
                    tr[base_cols + cols].to_numpy(), tr[h].to_numpy())
            for te in test:
                y = te[h].to_numpy()
                per[h]["base"].append(oos_r2(y, fits["base"].predict(te[base_cols].to_numpy()), ybar))
                for b, cols in BLOCKS.items():
                    per[h][b].append(
                        oos_r2(y, fits[b].predict(te[base_cols + cols].to_numpy()), ybar))
        print(f"   refit at session {start}, scored {len(per[horizons[0]]['base'])}", flush=True)

    n = len(per[horizons[0]]["base"])
    print(f"\n1. incremental OOS R2 over HAR+FLOW, mean of {n} scored sessions")
    print(f"   {'horizon':>10s} {'HAR+FLOW':>10s} " + " ".join(f"{b:>10s}" for b in BLOCKS))
    for h in horizons:
        b0 = np.mean(per[h]["base"])
        print(f"   {h:>10s} {b0:>10.4f} "
              + " ".join(f"{np.mean(per[h][b]) - b0:>+10.4f}" for b in BLOCKS))

    print(f"\n2. Diebold-Mariano, Holm over {len(horizons) * len(BLOCKS)} tests")
    raw = {}
    for h in horizons:
        b0 = np.asarray(per[h]["base"])
        for b in BLOCKS:
            raw[f"{b}/{h}"] = dm(np.asarray(per[h][b]) - b0)
    adj = holm([(k, v[1]) for k, v in raw.items()])
    print(f"   {'block/horizon':>20s} {'gain':>9s} {'t':>7s} {'p raw':>9s} {'p Holm':>9s}"
          f"  {'up':>9s}")
    for h in horizons:
        for b in BLOCKS:
            k = f"{b}/{h}"
            g = np.asarray(per[h][b]) - np.asarray(per[h]["base"])
            print(f"   {k:>20s} {g.mean():>+9.4f} {raw[k][0]:>7.2f} {raw[k][1]:>9.2e} "
                  f"{adj[k]:>9.2e}  {int((g > 0).sum()):>4d}/{len(g):<4d}")

    print("\n3. joint test across horizons, Holm over the four blocks")
    jr = {}
    for b in BLOCKS:
        g = np.mean([np.asarray(per[h][b]) - np.asarray(per[h]["base"]) for h in horizons], axis=0)
        jr[b] = (dm(g), g)
    ja = holm([(k, v[0][1]) for k, v in jr.items()])
    print(f"   {'block':>8s} {'gain':>10s} {'t':>7s} {'p raw':>9s} {'p Holm':>9s}  {'up':>9s}"
          f" {'horizons up':>12s}")
    for b in BLOCKS:
        (t, p), g = jr[b]
        hu = sum(1 for h in horizons if np.mean(per[h][b]) > np.mean(per[h]["base"]))
        print(f"   {b:>8s} {g.mean():>+10.4f} {t:>7.2f} {p:>9.2e} {ja[b]:>9.2e}"
              f"  {int((g > 0).sum()):>4d}/{len(g):<4d} {hu:>9d}/{len(horizons)}")
    win = [b for b in jr if ja[b] < 0.05 and jr[b][0][0] > 0]
    print("   survives: " + (", ".join(sorted(win)) if win else "nothing"))

    print("\n4. do shape and noise add anything OVER wide? gains measured against wide, not base")
    wb = {h: np.asarray(per[h]["wide"]) for h in horizons}
    print(f"   {'arm':>18s} {'vs base':>10s} {'vs wide':>10s} {'t vs wide':>10s} "
          f"{'p vs wide':>10s}  {'up':>9s}")
    for arm in ("wide", "wide+shape", "wide+noise", "wide+shape+noise"):
        gb = np.mean([np.asarray(per[h][arm]) - np.asarray(per[h]["base"]) for h in horizons], axis=0)
        gw = np.mean([np.asarray(per[h][arm]) - wb[h] for h in horizons], axis=0)
        t, p = dm(gw) if arm != "wide" else (float("nan"), float("nan"))
        tw = f"{t:>10.2f}" if arm != "wide" else f"{'-':>10s}"
        pw = f"{p:>10.2e}" if arm != "wide" else f"{'-':>10s}"
        up = f"{int((gw > 0).sum()):>4d}/{len(gw):<4d}" if arm != "wide" else f"{'-':>9s}"
        print(f"   {arm:>18s} {gb.mean():>+10.4f} {gw.mean():>+10.4f} {tw} {pw}  {up}")
    print("   If the vs-wide column is flat, extending the ladder is the whole effect and the")
    print("   shape and noise constructions are not earning their complexity.")

    out = os.path.join(os.path.dirname(__file__), "..", "vol_shape_shared_scores.npz")
    np.savez(out, **{f"{h}|{k}": np.asarray(v) for h in horizons for k, v in per[h].items()})
    print(f"\n   per-session scores written to {os.path.normpath(out)}")


if __name__ == "__main__":
    main()
