"""
Daily research panel on a 00:00 UTC grid.

Clock. Binance 1d bars open at 00:00 UTC and close at 23:59:59.999, so bar d's close is
the price at the start of day d+1. Funding prints at 00:00/08:00/16:00 (8h names),
every 4h, or hourly. A position opened just after the 00:00 print of day d and held
to the next 00:00 collects the prints in (d 00:00, d+1 00:00] - the 00:00 print that
opens day d belongs to whoever held through it, i.e. the previous day.

    funding_d = sum of prints with ts in (d, d+1]
    ret_perp_d, ret_spot_d = close_d / close_{d-1} - 1      (both at d+1 00:00)

A signal on row d uses information up to d's close (d+1 00:00) - including the
funding print at d+1 00:00. The position it drives earns row d+1 onwards.
"""
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"

DEV = ("2020-01-01", "2023-06-30")
VAL = ("2023-07-01", "2024-12-31")
HOLDOUT = ("2025-01-01", "2026-12-31")

STABLES = {"USDCUSDT", "BUSDUSDT", "TUSDUSDT", "USDPUSDT", "FDUSDUSDT", "DAIUSDT",
           "USTCUSDT", "EURUSDT", "AEURUSDT", "USD1USDT", "XUSDUSDT"}


def daily_funding(f):
    # (d, d+1] -> a print exactly at 00:00 of d+1 belongs to day d
    day = (f["ts"] - pd.Timedelta(microseconds=1)).dt.floor("D").dt.tz_localize(None)
    g = f.assign(date=day).groupby(["symbol", "date"])
    return pd.DataFrame({
        "funding": g["rate"].sum(),
        "n_prints": g["rate"].size(),
        "interval_h": g["interval_h"].min(),
        "funding_max_abs": g["rate"].apply(lambda s: s.abs().max()),
    }).reset_index()


def build():
    f = pd.read_parquet(DATA / "funding.parquet")
    perp = pd.read_parquet(DATA / "perp_1d.parquet")
    spot = pd.read_parquet(DATA / "spot_1d.parquet")

    fd = daily_funding(f)
    # After a delisting the archive keeps emitting 1d bars with the last price frozen and
    # zero volume (RAYUSDT perp sits at 0.248 for two years). Those rows are not a market.
    perp = perp[perp["quote_volume"] > 0]
    spot = spot[spot["quote_volume"] > 0]
    p = perp.rename(columns={c: f"perp_{c}" for c in perp.columns if c not in ("symbol", "date")})
    s = spot.rename(columns={c: f"spot_{c}" for c in spot.columns if c not in ("symbol", "date")})
    d = p.merge(fd, on=["symbol", "date"], how="left").merge(s, on=["symbol", "date"], how="left")
    d = d[~d["symbol"].isin(STABLES)].sort_values(["symbol", "date"]).reset_index(drop=True)
    # Day d's funding includes the print at d+1 00:00, which lives in NEXT month's file.
    # On the archive's last day that file doesn't exist yet, so the day is short one
    # print. Found when the live REST path disagreed with the panel on 57 of 58 symbols
    # for 2026-08-31 - drop the day rather than carry a truncated value.
    last_complete = f["ts"].max().tz_localize(None).floor("D") - pd.Timedelta(days=1)
    d = d[d["date"] <= last_complete]

    g = d.groupby("symbol")
    gap = (d["date"] - g["date"].shift()).dt.days
    d["ret_perp"] = d["perp_close"] / g["perp_close"].shift() - 1
    d["ret_spot"] = d["spot_close"] / g["spot_close"].shift() - 1
    # a missing bar (delisting gap, maintenance) must not become a multi-day "daily" return
    d.loc[gap != 1, ["ret_perp", "ret_spot"]] = np.nan
    d["basis"] = d["perp_close"] / d["spot_close"] - 1

    # spot and perp are the same asset only if they trade at the same price. Tickers get
    # reused (LUNA after May-2022 is a different chain on spot), so check, don't assume.
    # The check is a TRAILING 30d median: a one-day -21% dislocation (FTT, 9-Nov-2022) is
    # a real risk the carry book carries and must stay in; a mapping error does not revert.
    med_abs = d.groupby("symbol")["basis"].transform(
        lambda s: s.abs().rolling(30, min_periods=5).median())
    d["pair_ok"] = med_abs < 0.03
    d["funding"] = d["funding"].fillna(0.0)

    # --- features, all known at d's close --------------------------------------------
    g = d.groupby("symbol")
    for w in (1, 3, 7, 30):
        d[f"fund_{w}d"] = g["funding"].transform(lambda s: s.rolling(w, min_periods=w).mean()) * 365
    d["mom_7"] = g["ret_perp"].transform(lambda s: np.log1p(s).rolling(7).sum())
    d["mom_30"] = g["ret_perp"].transform(lambda s: np.log1p(s).rolling(30).sum())
    d["vol_30"] = g["ret_perp"].transform(lambda s: s.rolling(30, min_periods=20).std()) * np.sqrt(365)
    d["perp_adv"] = g["perp_quote_volume"].transform(lambda s: s.rolling(30, min_periods=10).median())
    d["spot_adv"] = g["spot_quote_volume"].transform(lambda s: s.rolling(30, min_periods=10).median())
    d["age"] = g.cumcount()
    return d


def add_forward(d, horizons=(1, 7, 30)):
    """Evaluation only. Forward sums over d+1..d+h."""
    d = d.sort_values(["symbol", "date"]).copy()
    g = d.groupby("symbol")
    carry_day = d["ret_spot"] - d["ret_perp"] + d["funding"]       # long spot / short perp
    for h in horizons:
        d[f"fwd_fund_{h}"] = g["funding"].transform(lambda s: s.rolling(h).sum().shift(-h))
        d[f"fwd_perp_{h}"] = g["ret_perp"].transform(lambda s: np.log1p(s).rolling(h).sum().shift(-h))
        d[f"fwd_carry_{h}"] = carry_day.groupby(d["symbol"]).transform(lambda s: s.rolling(h).sum().shift(-h))
    return d


def period(df, which):
    lo, hi = {"dev": DEV, "val": VAL, "holdout": HOLDOUT}[which]
    return df[(df["date"] >= lo) & (df["date"] <= hi)]
