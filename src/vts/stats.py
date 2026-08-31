"""Scoring returns, with error bars.

Two Sharpes 0.2 apart on a decade of dailies are usually not distinguishable, so a point estimate
says little. Comparisons use a paired test on the difference, not two levels side by side.

  sharpe_se     Lo (2002), IID
  sharpe_se_nw  Newey-West, for autocorrelated returns
  bootstrap_ci  stationary block bootstrap, keeps the vol clustering
  paired_diff   is A's Sharpe distinguishable from B's on the same dates?
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

A = 252


def _clean(r) -> np.ndarray:
    r = np.asarray(pd.Series(r).astype("float64").dropna())
    return r


def ann_return(r) -> float:
    r = _clean(r)
    return float(r.mean() * A) if len(r) else np.nan


def ann_vol(r) -> float:
    r = _clean(r)
    return float(r.std(ddof=1) * np.sqrt(A)) if len(r) > 1 else np.nan


def sharpe(r) -> float:
    r = _clean(r)
    if len(r) < 2 or r.std(ddof=1) == 0:
        return np.nan
    return float(r.mean() / r.std(ddof=1) * np.sqrt(A))


def sharpe_se(r) -> float:
    """Lo (2002) analytic standard error of an annualised Sharpe, IID returns."""
    r = _clean(r)
    n = len(r)
    if n < 30:
        return np.nan
    s = sharpe(r) / np.sqrt(A)                      # per-period
    return float(np.sqrt((1 + 0.5 * s ** 2) / n) * np.sqrt(A))


def sharpe_se_nw(r, lags: int | None = None) -> float:
    """Newey-West SE of the annualised Sharpe. Widens the bar when returns autocorrelate."""
    r = _clean(r)
    n = len(r)
    if n < 30:
        return np.nan
    if lags is None:
        lags = int(np.floor(4 * (n / 100) ** (2 / 9)))
    x = r - r.mean()
    mu, sig = r.mean(), r.std(ddof=1)
    # score of the per-period Sharpe wrt (mean, var), sandwich estimator
    g = np.column_stack([x / sig, -0.5 * mu * (x ** 2 - sig ** 2) / sig ** 3])
    S = g.T @ g / n
    for L in range(1, lags + 1):
        w = 1 - L / (lags + 1)
        G = g[L:].T @ g[:-L] / n
        S += w * (G + G.T)
    var = float(S.sum())                            # d(mu/sig) already folded into g
    return float(np.sqrt(max(var, 0) / n) * np.sqrt(A))


def max_drawdown(r) -> float:
    """Compounded max drawdown. Undefined once a day loses more than the whole notional."""
    r = _clean(r)
    if not len(r):
        return np.nan
    if (r <= -1).any():
        return np.nan            # ruin: see max_drawdown_add and ruin_days
    eq = np.cumprod(1 + r)
    return float((eq / np.maximum.accumulate(eq) - 1).min())


def max_drawdown_add(r) -> float:
    """Max drawdown on constant notional (cumulative sum, no compounding).

    This is the drawdown measure that stays well-defined for an unlevered futures book. It has to
    be: on 5 Feb 2018 the front VX future rose 113% in a day, so a one-contract naked short lost
    more than its gross notional and a compounded equity curve goes negative and stops meaning
    anything. Constant notional is also the truer picture of how a futures sleeve is actually run --
    you size in contracts against a capital base, you do not re-lever into the loss every night.
    """
    r = _clean(r)
    if not len(r):
        return np.nan
    eq = np.cumsum(r)
    return float((eq - np.maximum.accumulate(eq)).min())


def ruin_days(r) -> int:
    """Days that lost the entire gross notional or more -- an unrecoverable, career-ending day."""
    return int((_clean(r) <= -1).sum())


def drawdown_series(r: pd.Series) -> pd.Series:
    eq = (1 + r.fillna(0)).cumprod()
    return eq / eq.cummax() - 1


def beta(r, bench) -> float:
    df = pd.concat([pd.Series(r), pd.Series(bench)], axis=1).dropna()
    if len(df) < 30 or df.iloc[:, 1].var() == 0:
        return np.nan
    return float(np.cov(df.iloc[:, 0], df.iloc[:, 1])[0, 1] / df.iloc[:, 1].var(ddof=1))


def downside_beta(r, bench, q: float = 0.05) -> float:
    """Beta measured only on the benchmark's worst `q` of days -- the crash exposure that counts."""
    df = pd.concat([pd.Series(r), pd.Series(bench)], axis=1).dropna()
    if len(df) < 60:
        return np.nan
    cut = df.iloc[:, 1].quantile(q)
    d = df[df.iloc[:, 1] <= cut]
    if len(d) < 10 or d.iloc[:, 1].var() == 0:
        return np.nan
    return float(np.cov(d.iloc[:, 0], d.iloc[:, 1])[0, 1] / d.iloc[:, 1].var(ddof=1))


def bootstrap_ci(r, stat=sharpe, n_boot: int = 2000, block: float = 20.0,
                 alpha: float = 0.05, seed: int = 0) -> tuple[float, float]:
    """Stationary block bootstrap CI (Politis-Romano). Blocks keep the vol clustering intact."""
    r = _clean(r)
    n = len(r)
    if n < 60:
        return (np.nan, np.nan)
    rng = np.random.default_rng(seed)
    p = 1.0 / block
    vals = np.empty(n_boot)
    for b in range(n_boot):
        idx = np.empty(n, dtype=np.int64)
        i = rng.integers(n)
        for t in range(n):
            idx[t] = i
            i = rng.integers(n) if rng.random() < p else (i + 1) % n
        vals[b] = stat(r[idx])
    lo, hi = np.nanpercentile(vals, [100 * alpha / 2, 100 * (1 - alpha / 2)])
    return (float(lo), float(hi))


def paired_diff(a, b, n_boot: int = 2000, block: float = 20.0, seed: int = 0) -> dict:
    """Sharpe(a) - Sharpe(b) on common dates, with a block-bootstrap CI and p-value.

    Paired on dates, so the shared market exposure cancels and the test is about the difference
    rather than two noisy levels.
    """
    df = pd.concat([pd.Series(a), pd.Series(b)], axis=1).dropna()
    if len(df) < 60:
        return {"diff": np.nan, "lo": np.nan, "hi": np.nan, "p": np.nan, "n": len(df)}
    X = df.to_numpy()
    n = len(X)
    obs = sharpe(X[:, 0]) - sharpe(X[:, 1])
    rng = np.random.default_rng(seed)
    p = 1.0 / block
    d = np.empty(n_boot)
    for bi in range(n_boot):
        idx = np.empty(n, dtype=np.int64)
        i = rng.integers(n)
        for t in range(n):
            idx[t] = i
            i = rng.integers(n) if rng.random() < p else (i + 1) % n
        d[bi] = sharpe(X[idx, 0]) - sharpe(X[idx, 1])
    lo, hi = np.nanpercentile(d, [2.5, 97.5])
    centred = d - np.nanmean(d)
    pval = float(np.mean(np.abs(centred) >= abs(obs)))
    return {"diff": float(obs), "lo": float(lo), "hi": float(hi), "p": pval, "n": n}


def ols_nw(y, X, names=None, lags: int | None = None, const: bool = True) -> pd.DataFrame:
    """OLS with Newey-West standard errors.

    Predictive regressions on this data have two problems that make plain OLS SEs a trap: the
    residuals are heteroskedastic (vol clusters) and the regressors are highly persistent (the curve
    slope has a multi-week half-life). Newey-West handles the first and the serial correlation; it
    does not fix the Stambaugh bias from a persistent regressor, so any coefficient here is read as
    suggestive of a relationship, not as a calibrated forecast.
    """
    y = np.asarray(y, dtype="float64")
    X = np.atleast_2d(np.asarray(X, dtype="float64"))
    if X.shape[0] != len(y):
        X = X.T
    nm = list(names) if names is not None else [f"x{i}" for i in range(X.shape[1])]
    if const:
        X = np.column_stack([np.ones(len(y)), X])
        nm = ["const"] + nm
    n, _k = X.shape
    XtXi = np.linalg.pinv(X.T @ X)
    b = XtXi @ X.T @ y
    e = y - X @ b
    if lags is None:
        lags = int(np.floor(4 * (n / 100) ** (2 / 9)))
    S = (X * e[:, None]).T @ (X * e[:, None])
    for L in range(1, lags + 1):
        w = 1 - L / (lags + 1)
        G = (X[L:] * e[L:, None]).T @ (X[:-L] * e[:-L, None])
        S += w * (G + G.T)
    V = XtXi @ S @ XtXi
    se = np.sqrt(np.maximum(np.diag(V), 0))
    r2 = 1 - (e ** 2).sum() / ((y - y.mean()) ** 2).sum()
    out = pd.DataFrame({"coef": b, "se": se, "t": b / np.where(se > 0, se, np.nan)}, index=nm)
    out.attrs.update({"r2": float(r2), "n": int(n), "lags": int(lags)})
    return out


def dm_test(err_a, err_b, horizon: int = 1) -> dict:
    """Diebold-Mariano: is forecast A more accurate than B, or is the gap noise?

    Two out-of-sample R2 numbers side by side say nothing about whether the better one is really
    better. This tests the mean difference in squared errors against zero, with Newey-West at
    horizon-1 lags because h-step-ahead forecasts on daily data overlap and their errors are
    autocorrelated by construction. Negative stat means A beats B.
    """
    d = (np.asarray(err_a, dtype="float64") ** 2) - (np.asarray(err_b, dtype="float64") ** 2)
    d = d[np.isfinite(d)]
    n = len(d)
    if n < 30:
        return {"stat": np.nan, "p": np.nan, "n": n}
    lags = max(horizon - 1, int(np.floor(4 * (n / 100) ** (2 / 9))))
    x = d - d.mean()
    var = float((x @ x) / n)
    for L in range(1, min(lags, n - 1) + 1):
        w = 1 - L / (lags + 1)
        var += 2 * w * float(x[L:] @ x[:-L]) / n
    if var <= 0:
        return {"stat": np.nan, "p": np.nan, "n": n}
    stat = float(d.mean() / np.sqrt(var / n))
    # two-sided normal p-value without scipy
    p = float(math.erfc(abs(stat) / np.sqrt(2)))
    return {"stat": stat, "p": p, "n": n, "mean_diff": float(d.mean())}


def summary(r: pd.Series, bench: pd.Series | None = None, nw: bool = True) -> dict:
    out = {
        "n": int(_clean(r).size),
        "ann_ret": ann_return(r),
        "ann_vol": ann_vol(r),
        "sharpe": sharpe(r),
        "se": sharpe_se_nw(r) if nw else sharpe_se(r),
        "maxdd": max_drawdown_add(r),
        "maxdd_comp": max_drawdown(r),
        "ruin": ruin_days(r),
        "skew": float(pd.Series(_clean(r)).skew()),
        "worst_day": float(np.min(_clean(r))) if _clean(r).size else np.nan,
    }
    out["calmar"] = out["ann_ret"] / abs(out["maxdd"]) if out["maxdd"] else np.nan
    if bench is not None:
        out["beta"] = beta(r, bench)
        out["dbeta"] = downside_beta(r, bench)
    return out


def yearly(r: pd.Series, bench: pd.Series | None = None) -> pd.DataFrame:
    r = pd.Series(r).dropna()
    rows = []
    for y, g in r.groupby(r.index.year):
        row = {"year": y, "n": len(g), "ret": ann_return(g), "sharpe": sharpe(g),
               "se": sharpe_se(g), "maxdd": max_drawdown_add(g), "ruin": ruin_days(g)}
        if bench is not None:
            row["beta"] = beta(g, bench)
        rows.append(row)
    return pd.DataFrame(rows).set_index("year")


def fmt_sharpe(s: float, se: float) -> str:
    """Sharpe with a 2-SEM band. ASCII only -- these tables get pasted into Windows terminals."""
    if np.isnan(s):
        return "n/a"
    return f"{s:+.2f}" + (f" +/-{2 * se:.2f}" if not np.isnan(se) else "")
