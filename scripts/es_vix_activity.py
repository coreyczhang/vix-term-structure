"""Does ES order-book activity forecast the VIX beyond the VIX's own recent vol?

The first pass (es_vix_leadlag.py) returned a null on direction: ES flow is contemporaneous with the
front future at -0.12 to -0.15 but predicts the next 1 to 5 minutes at about +0.01, with an
out-of-sample sign hit of 51.6% against a 52-53% bar.

That pass also reported ES quote activity at +0.13 against the size of the next minute's move. Two
problems make the figure uninterpretable:

  - sample inflation. 46.5M ES event windows were aligned onto a 1-minute VIX grid, so thousands of
    rows share each VIX observation, and 22 days contain only a few thousand independent minutes.
    Standard errors implied by the row count are wrong by orders of magnitude. ES is aggregated to
    the minute here.
  - no benchmark. Volatility clusters, so the VIX's own recent movement predicts its next, and ES
    activity correlates with contemporaneous VIX activity and inherits that predictability without
    adding to it. The standing rule is a same-model benchmark: the comparison is a HAR ladder of the
    VIX's own absolute returns, not zero.

Bar, fixed before running: +0.005 OOS R2 over the VIX-only baseline at two or more horizons.

    uv run python scripts/es_vix_activity.py
"""
from __future__ import annotations

import glob
import os

import numpy as np
import pandas as pd

FEAT = "F:/czhang/features/ES-2026-04-full/*.parquet"
VIXDIR = "F:/data/databento/VIX_minute"
DIR_SIG = ["ofi_1s", "signed_volume_1s"]
ACT_SIG = ["n_bbo_changes_1s", "trade_count_1s"]
HOR = [1, 2, 5]
LAGS = [1, 5, 30]                  # the VIX-only HAR ladder, in minutes


def _read(f, **kw):
    try:
        return pd.read_parquet(f, **kw)
    except Exception:  # noqa: BLE001 - a corrupt or partial parquet is expected; skip the file
        return None


def load_es_minute() -> pd.DataFrame:
    """ES features collapsed to one row per minute. Aggregated per file to bound memory."""
    cols = ["ts_event_utc"] + DIR_SIG + ACT_SIG
    out = []
    for f in sorted(glob.glob(FEAT)):
        d = _read(f, columns=None)
        if d is None or not len(d):
            continue
        keep = [c for c in cols if c in d.columns]
        d = d[keep].copy()
        d["t"] = pd.to_datetime(d["ts_event_utc"], utc=True).dt.floor("1min")
        agg = {c: "mean" for c in keep if c != "ts_event_utc"}
        g = d.groupby("t").agg(agg)
        g["es_windows"] = d.groupby("t").size()
        out.append(g)
    es = pd.concat(out).groupby(level=0).mean()
    return es.sort_index()


def load_vix(lo: str, hi: str) -> pd.Series:
    files = [f for f in sorted(glob.glob(os.path.join(VIXDIR, "*.parquet")))
             if lo <= os.path.basename(f)[:8] <= hi]
    dfs = [d for f in files
           if (d := _read(f, columns=["close", "utc_timestamp"])) is not None and len(d)]
    v = pd.concat(dfs, ignore_index=True)
    v["t"] = pd.to_datetime(v["utc_timestamp"], utc=True)
    v = v.dropna(subset=["t", "close"]).drop_duplicates("t").set_index("t").sort_index()
    return v["close"].resample("1min").last().ffill()


def wf_by_day(df: pd.DataFrame, xcols: list[str], ycol: str, train_frac: float = 0.6):
    """Fit on the earlier days, score on the later ones. Returns OOS R2."""
    days = np.array(sorted(df["day"].unique()))
    cut = days[int(len(days) * train_frac)]
    tr, te = df[df["day"] <= cut], df[df["day"] > cut]
    if len(tr) < 200 or len(te) < 200:
        return np.nan, 0, 0
    Xtr = np.column_stack([np.ones(len(tr))] + [tr[c].to_numpy() for c in xcols])
    Xte = np.column_stack([np.ones(len(te))] + [te[c].to_numpy() for c in xcols])
    b = np.linalg.lstsq(Xtr, tr[ycol].to_numpy(), rcond=None)[0]
    pred = Xte @ b
    y = te[ycol].to_numpy()
    r2 = 1 - ((y - pred) ** 2).sum() / ((y - tr[ycol].mean()) ** 2).sum()
    return float(r2), tr["day"].nunique(), te["day"].nunique()


def main():
    es = load_es_minute()
    lo = es.index.min().strftime("%Y%m%d")
    hi = es.index.max().strftime("%Y%m%d")
    vix = load_vix(lo, hi)
    r = np.log(vix).diff()

    g = pd.DataFrame({"vix": vix, "r": r, "absr": r.abs()})
    for k in HOR:
        g[f"fwd{k}"] = np.log(g["vix"].shift(-k) / g["vix"])
        g[f"afwd{k}"] = g[f"fwd{k}"].abs()
    for L in LAGS:                                  # the VIX-only baseline: its own past movement
        g[f"har{L}"] = g["absr"].rolling(L).mean()

    m = g.join(es, how="inner").dropna(subset=["r"])
    m["day"] = m.index.tz_convert("America/New_York").date
    # keep RTH-ish minutes with real ES activity, avoiding an empty overnight grid
    m = m[m["es_windows"] > 0]
    print(f"one observation = one minute. {len(m):,} minutes over {m['day'].nunique()} days "
          f"({min(m['day'])}..{max(m['day'])})")
    print(f"the first pass used 46,556,648 rows for the same information, a factor of "
          f"{46_556_648 / max(len(m), 1):,.0f} of duplication.\n")

    act = [c for c in ACT_SIG if c in m.columns]
    dirs = [c for c in DIR_SIG if c in m.columns]

    # --- 1. the honest correlations, at minute resolution ---------------------------------------
    print("1. correlations at minute resolution, with an SE that reflects the real n.")
    print(f"   {'signal':18s} {'target':>8s} {'corr':>8s} {'2-SE':>7s}  significant?")
    for s in act:
        for k in HOR:
            d = m[[s, f"afwd{k}"]].dropna()
            c = d.corr().iloc[0, 1]
            se = 1 / np.sqrt(len(d))
            print(f"   {s:18s} {'|fwd' + str(k) + '|':>8s} {c:>+8.3f} {2 * se:>7.3f}  "
                  f"{'yes' if abs(c) > 2 * se else 'no'}")
    for s in dirs:
        d = m[[s, "fwd1"]].dropna()
        c = d.corr().iloc[0, 1]
        se = 1 / np.sqrt(len(d))
        print(f"   {s:18s} {'fwd1':>8s} {c:>+8.3f} {2 * se:>7.3f}  "
              f"{'yes' if abs(c) > 2 * se else 'no'}")

    # --- 2. the test that matters: does ES add over the VIX's own past? -------------------------
    print("\n2. the bar. OOS R2 on |forward VIX return|, fitted on earlier days only. baseline is "
          "the VIX's\n   own absolute-return ladder (1, 5, 30 min); '+ES' adds ES activity. the "
          "increment is what ES\n   contributes that the VIX did not already know.")
    har = [f"har{L}" for L in LAGS]
    print(f"   {'horizon':>8s} {'VIX-only HAR':>13s} {'+ ES activity':>14s} {'adds':>8s}  "
          f"{'train/test days':>16s}")
    adds = []
    for k in HOR:
        d = m.dropna(subset=har + act + [f"afwd{k}"])
        rb, ntr, nte = wf_by_day(d, har, f"afwd{k}")
        rf, _, _ = wf_by_day(d, har + act, f"afwd{k}")
        adds.append(rf - rb)
        print(f"   {k:>5d}min {rb:>+13.4f} {rf:>+14.4f} {rf - rb:>+8.4f}  "
              f"{f'{ntr}/{nte}':>16s}")

    # --- 3. and the same for direction, properly aggregated ------------------------------------
    print("\n3. direction, re-tested at minute resolution (the first pass said null).")
    print(f"   {'horizon':>8s} {'flow-only OOS R2':>17s} {'sign hit':>10s}")
    for k in HOR:
        d = m.dropna(subset=dirs + [f"fwd{k}"])
        r2, _, _ = wf_by_day(d, dirs, f"fwd{k}")
        days = np.array(sorted(d["day"].unique()))
        cut = days[int(len(days) * 0.6)]
        tr, te = d[d["day"] <= cut], d[d["day"] > cut]
        sgn = np.sign(np.corrcoef(tr[dirs[0]], tr[f"fwd{k}"])[0, 1])
        hit = float(((sgn * te[dirs[0]] > 0) == (te[f"fwd{k}"] > 0)).mean())
        print(f"   {k:>5d}min {r2:>+17.4f} {hit:>9.1%}")

    # The bar, stated as a number so it cannot be argued down after the fact: a material increment
    # (0.005 OOS R2, about a 3% relative gain on a 0.15 baseline) at more than one horizon.
    MATERIAL = 0.005
    pos = sum(1 for a in adds if a > MATERIAL)
    print(f"\nbar: OOS R2 increment above {MATERIAL:+.3f} at 2 or more horizons, met at {pos} of "
          f"{len(HOR)}.")
    if pos >= 2:
        print("read: ES activity clears the bar, so the link is real for the size of the next VIX "
              "move but\nnot its direction. one month, one contract, so repeat on another month "
              "and "
              "a spike window\nbefore reporting it up.")
    else:
        print(f"read: does not clear it. increments are {', '.join(f'{a:+.4f}' for a in adds)} at "
              f"1, 2 and 5 minutes, so one\nnegative, one at zero, one small. the first pass's "
               f"+0.13 "
              f"was measured against zero rather than\nagainst the VIX's own vol -- vol clusters, "
               f"ES "
              f"activity correlates with current VIX activity, so it\ninherits that without adding "
              f"to it. put the VIX's own ladder in the model (it explains 11 to 17%\nof the "
               f"forward "
              f"move on its own) and the ES contribution is gone. direction is null too, and\nmore "
              f"clearly: sign hits of 52.6%, 47.5% and 47.3% straddle 50%. so at the minute scale "
              f"the book\ndoes not tell you anything about the next few minutes of the VIX that "
               f"the "
              f"VIX has not already\ntold you. do not quote the +0.13 anywhere.")
    print(f"\ncaveat: the ES store holds event windows, not a continuous grid, so 22 days collapse "
          f"to\n{len(m):,} distinct minutes, about {len(m) / m['day'].nunique():.0f} a day rather "
          f"than 390. that is the right sample for this question but it\nis thin and skewed toward "
          f"active minutes. a continuous-grid pull would test it properly.")


if __name__ == "__main__":
    main()
