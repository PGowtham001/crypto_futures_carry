"""Small statistics helpers - kept dependency-free on purpose (numpy/pandas only)."""
import numpy as np
import pandas as pd


def nw_tstat(x, lags):
    """Newey-West t-stat of the mean. Overlapping h-day returns need lags >= h-1."""
    x = pd.Series(x).dropna().values
    n = len(x)
    if n < 10:
        return np.nan
    e = x - x.mean()
    s = e @ e / n
    for L in range(1, lags + 1):
        w = 1 - L / (lags + 1)
        s += 2 * w * (e[L:] @ e[:-L]) / n
    return x.mean() / np.sqrt(s / n)


def daily_ic(df, sig, fwd, by="date"):
    """Spearman rank IC per date."""
    def one(g):
        g = g[[sig, fwd]].dropna()
        if len(g) < 20:
            return np.nan
        return g[sig].rank().corr(g[fwd].rank())
    return df.groupby(by).apply(one)


def quantile_returns(df, sig, fwd, q=5):
    """Mean forward return per signal quantile, averaged over dates."""
    x = df[[ "date", sig, fwd]].dropna().copy()
    x["q"] = x.groupby("date")[sig].transform(lambda s: pd.qcut(s.rank(method="first"), q, labels=False))
    return x.groupby(["date", "q"])[fwd].mean().unstack().mean()


def fama_macbeth(df, y, xs, lags):
    """Cross-sectional OLS per date (z-scored regressors), NW t-stats on the coefficient series."""
    coefs = []
    for dt, g in df.groupby("date"):
        g = g[[y] + xs].dropna()
        if len(g) < 30:
            continue
        X = (g[xs] - g[xs].mean()) / g[xs].std()
        X = np.c_[np.ones(len(X)), X.values]
        b, *_ = np.linalg.lstsq(X, g[y].values, rcond=None)
        coefs.append(pd.Series(b[1:], index=xs, name=dt))
    c = pd.DataFrame(coefs)
    return pd.DataFrame({"coef_bp": c.mean() * 1e4, "t_nw": [nw_tstat(c[k], lags) for k in xs]})


def sharpe(r, periods=252):
    r = pd.Series(r).dropna()
    return r.mean() / r.std() * np.sqrt(periods) if r.std() > 0 else np.nan


def max_drawdown(r):
    eq = (1 + pd.Series(r).fillna(0)).cumprod()
    return (eq / eq.cummax() - 1).min()
