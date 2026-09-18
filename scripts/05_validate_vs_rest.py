"""
Cross-check the archive against Binance's live REST API.

The whole study rests on data.binance.vision. If its funding prints or daily closes
disagree with what the exchange serves today, everything downstream inherits it.
Samples a few symbols (incl. a 1000x contract and a 1h/4h-interval alt) over a few
months and compares print by print.

    GET /fapi/v1/fundingRate   symbol, startTime, endTime, limit<=1000
    GET /fapi/v1/klines        interval=1d
"""
import sys
import time
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
FAPI = "https://fapi.binance.com"
SAMPLE = ["BTCUSDT", "ETHUSDT", "1000PEPEUSDT", "SOLUSDT", "DOGEUSDT", "WIFUSDT"]
WINDOWS = [("2023-03-01", "2023-04-01"), ("2024-11-01", "2024-12-01"), ("2026-06-01", "2026-07-01")]


def ms(s):
    return int(pd.Timestamp(s, tz="UTC").timestamp() * 1000)


def rest_funding(sym, lo, hi):
    r = requests.get(f"{FAPI}/fapi/v1/fundingRate", params=dict(symbol=sym, startTime=ms(lo),
                     endTime=ms(hi) - 1, limit=1000), timeout=20)
    r.raise_for_status()
    x = pd.DataFrame(r.json())
    if x.empty:
        return x
    return pd.DataFrame({"ts": pd.to_datetime(x["fundingTime"].astype("int64"), unit="ms", utc=True).dt.floor("s"),
                         "rate_rest": x["fundingRate"].astype(float)})


def rest_close(sym, lo, hi):
    r = requests.get(f"{FAPI}/fapi/v1/klines", params=dict(symbol=sym, interval="1d", startTime=ms(lo),
                     endTime=ms(hi) - 1, limit=100), timeout=20)
    r.raise_for_status()
    x = pd.DataFrame(r.json())
    return pd.DataFrame({"date": pd.to_datetime(x[0], unit="ms"), "close_rest": x[4].astype(float)})


if __name__ == "__main__":
    fund = pd.read_parquet(ROOT / "data" / "funding.parquet")
    perp = pd.read_parquet(ROOT / "data" / "perp_1d.parquet")
    rows = []
    for sym in SAMPLE:
        for lo, hi in WINDOWS:
            a = fund[(fund.symbol == sym) & (fund.ts >= pd.Timestamp(lo, tz="UTC")) & (fund.ts < pd.Timestamp(hi, tz="UTC"))]
            if a.empty:
                continue
            b = rest_funding(sym, lo, hi)
            m = a.merge(b, on="ts", how="outer", indicator=True)
            both = m[m["_merge"] == "both"]
            k = perp[(perp.symbol == sym) & (perp.date >= lo) & (perp.date < hi)][["date", "close"]]
            kc = k.merge(rest_close(sym, lo, hi), on="date")
            rows.append({"symbol": sym, "window": lo[:7],
                         "prints_archive": len(a), "prints_rest": len(b),
                         "only_archive": int((m["_merge"] == "left_only").sum()),
                         "only_rest": int((m["_merge"] == "right_only").sum()),
                         "max_abs_diff": (both["rate"] - both["rate_rest"]).abs().max(),
                         "closes_compared": len(kc),
                         "close_max_rel_diff": (kc["close"] / kc["close_rest"] - 1).abs().max()})
            time.sleep(0.3)
    t = pd.DataFrame(rows)
    pd.set_option("display.width", 200)
    print(t.to_string(index=False))
    t.to_csv(ROOT / "results" / "archive_vs_rest.csv", index=False)
    bad = t[(t.only_archive > 0) | (t.only_rest > 0) | (t.max_abs_diff > 1e-9) | (t.close_max_rel_diff > 1e-9)]
    print("\nmismatching windows:", len(bad))
    sys.exit(1 if len(bad) else 0)
