"""
Parse the Binance archive zips into three tidy parquet files.

    funding.parquet   symbol, ts (UTC), rate, interval_h
    perp_1d.parquet   symbol, date, open, high, low, close, quote_volume, taker_buy_quote
    spot_1d.parquet   same, keyed by the PERP symbol it hedges, prices x multiplier

Traps handled here (each one bit on first contact):
  * headers: some monthly files have a header row, older ones do not.
  * spot kline timestamps switch from milliseconds to MICROseconds in Jan-2025. Read
    naively, every 2025+ spot bar lands in the year 58,000 and silently drops out of
    any join on date.
  * funding calc_time is occasionally 1 ms past the hour (1785542400001). Floored to
    the second so events line up with the interval grid.
  * 1000PEPEUSDT on the perp is PEPEUSDT on spot, 1000x lower. Spot prices are
    multiplied by the contract multiplier so both legs are in perp units.
  * funding interval is not always 8h: Binance moved many alts to 4h (and some to 1h)
    during volatile periods. The rate column is per interval, so a daily sum is correct
    as long as each print is counted once - never multiply an 8h assumption by 3.
"""
import io
import zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data"
KCOLS = ["open_time", "open", "high", "low", "close", "volume", "close_time",
         "quote_volume", "count", "taker_buy_volume", "taker_buy_quote", "ignore"]


def _read_zip_csv(path, names):
    with zipfile.ZipFile(path) as z:
        raw = z.read(z.namelist()[0])
    first = raw[:200].decode(errors="ignore").splitlines()[0]
    has_header = not first[:1].isdigit()
    # always use our own names: the header, when present, spells some columns differently
    # (taker_buy_quote_volume vs taker_buy_quote)
    return pd.read_csv(io.BytesIO(raw), header=None, names=names, skiprows=1 if has_header else 0)


def _to_utc(ms_or_us):
    x = np.asarray(ms_or_us, dtype="int64")
    # anything above ~year 2286 in ms is really microseconds
    x = np.where(x > 10 ** 14, x // 1000, x)
    return pd.to_datetime(x, unit="ms", utc=True)


def _funding(sym):
    files = sorted((RAW / "futures/um/monthly/fundingRate" / sym).glob("*.zip"))
    if not files:
        return None
    df = pd.concat([_read_zip_csv(f, ["calc_time", "funding_interval_hours", "last_funding_rate"])
                    for f in files])
    ts = _to_utc(df["calc_time"]).floor("s")
    return pd.DataFrame({"symbol": sym, "ts": ts,
                         "rate": df["last_funding_rate"].astype(float).values,
                         "interval_h": df["funding_interval_hours"].astype(float).values})


def _klines(sym, market, spot_sym=None, mult=1):
    sub = f"futures/um/monthly/klines/{sym}/1d" if market == "perp" else f"spot/monthly/klines/{spot_sym}/1d"
    files = sorted((RAW / sub).glob("*.zip"))
    if not files:
        return None
    df = pd.concat([_read_zip_csv(f, KCOLS) for f in files])
    out = pd.DataFrame({
        "symbol": sym,
        "date": _to_utc(df["open_time"]).tz_localize(None).normalize(),
        "open": df["open"].astype(float) * mult,
        "high": df["high"].astype(float) * mult,
        "low": df["low"].astype(float) * mult,
        "close": df["close"].astype(float) * mult,
        "quote_volume": df["quote_volume"].astype(float),
        "taker_buy_quote": df["taker_buy_quote"].astype(float),
    })
    return out.drop_duplicates(["symbol", "date"]).sort_values("date")


def _one(args):
    perp, spot, mult = args
    return _funding(perp), _klines(perp, "perp"), _klines(perp, "spot", spot, mult)


def build():
    m = pd.read_csv(RAW / "symbol_map.csv")
    with ProcessPoolExecutor(32) as ex:
        res = list(ex.map(_one, m[["perp", "spot", "multiplier"]].itertuples(index=False, name=None),
                          chunksize=4))
    fund = pd.concat([r[0] for r in res if r[0] is not None], ignore_index=True)
    perp = pd.concat([r[1] for r in res if r[1] is not None], ignore_index=True)
    spot = pd.concat([r[2] for r in res if r[2] is not None], ignore_index=True)
    fund = fund.drop_duplicates(["symbol", "ts"]).sort_values(["symbol", "ts"])
    fund.to_parquet(OUT / "funding.parquet")
    perp.to_parquet(OUT / "perp_1d.parquet")
    spot.to_parquet(OUT / "spot_1d.parquet")
    return fund, perp, spot


if __name__ == "__main__":
    f, p, s = build()
    print("funding", f.shape, f.ts.min(), f.ts.max(), f.symbol.nunique())
    print("perp   ", p.shape, p.date.min(), p.date.max(), p.symbol.nunique())
    print("spot   ", s.shape, s.date.min(), s.date.max(), s.symbol.nunique())
