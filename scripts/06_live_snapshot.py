"""
Today's target book from live REST data, with the frozen rule - the step between a
backtest and a paper-trading loop.

    python scripts/06_live_snapshot.py                     # as of the last 00:00 UTC close
    python scripts/06_live_snapshot.py --asof 2026-08-31   # reproduce a backtest day

--asof on a date inside the archive rebuilds the signal from REST and diffs it against
the research panel, i.e. it checks that the live path computes the same numbers as the
backtest did. That has to pass before any paper P&L means anything.

Endpoints (all public, no key):
  /fapi/v1/exchangeInfo      live perps, status
  /fapi/v1/fundingRate       per-symbol funding history
  /fapi/v1/klines 1d         perp volume + close
  /api/v3/klines 1d          spot volume + close
  /fapi/v1/premiumIndex      current mark / index / predicted next funding (context only)
"""
import argparse
import re
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from perp import design, universe   # noqa: E402

FAPI, SAPI = "https://fapi.binance.com", "https://api.binance.com"
S = requests.Session()


def get(url, **params):
    for attempt in range(4):
        r = S.get(url, params=params, timeout=20)
        if r.status_code == 200:
            return r.json()
        if r.status_code in (418, 429):            # rate limited: back off hard
            time.sleep(10 * (attempt + 1))
            continue
        r.raise_for_status()
    raise RuntimeError(f"gave up on {url}")


def ms(ts):
    return int(pd.Timestamp(ts).tz_localize("UTC").timestamp() * 1000)


def spot_of(perp):
    m = re.match(r"^(1000000|1000)(.+)$", perp)
    return (m.group(2), int(m.group(1))) if m and not perp.startswith("1000SATS") else (perp, 1)


def daily_klines(base, path, sym, end_day, n=31):
    rows = get(base + path, symbol=sym, interval="1d", endTime=ms(end_day + pd.Timedelta(days=1)) - 1, limit=n)
    if not rows:
        return pd.DataFrame()
    x = pd.DataFrame(rows)
    ts = x[0].astype("int64")
    ts = np.where(ts > 10 ** 14, ts // 1000, ts)
    return pd.DataFrame({"date": pd.to_datetime(ts, unit="ms"), "close": x[4].astype(float),
                         "qv": x[7].astype(float)})


def funding_7d(sym, day):
    """
    Mean daily funding over days day-6..day, annualised - the same number as panel.fund_7d.

    Bucketing is done HERE with the panel's exact rule (floor to the second, then (d, d+1]),
    not by passing tight startTime/endTime to the API: fundingTime is sometimes 1 ms past
    the hour, so a print at 00:00:00.001 falls on the wrong side of a millisecond bound.
    The first version did that and disagreed with the panel on 57 of 58 symbols.
    """
    rows = get(FAPI + "/fapi/v1/fundingRate", symbol=sym, startTime=ms(day - pd.Timedelta(days=8)),
               endTime=ms(day + pd.Timedelta(days=2)), limit=1000)
    x = pd.DataFrame(rows)
    ts = pd.to_datetime(x["fundingTime"].astype("int64"), unit="ms").dt.floor("s")
    bucket = (ts - pd.Timedelta(microseconds=1)).dt.floor("D")
    keep = (bucket >= day - pd.Timedelta(days=6)) & (bucket <= day)
    return x.loc[keep, "fundingRate"].astype(float).sum() / 7 * 365, int(keep.sum())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--asof", help="YYYY-MM-DD (a UTC day whose close is the signal)")
    ap.add_argument("--top", type=int, default=60, help="only price the most liquid N candidates")
    a = ap.parse_args()
    now = pd.Timestamp.now(tz="UTC").tz_localize(None)
    day = pd.Timestamp(a.asof) if a.asof else now.normalize() - pd.Timedelta(days=1)

    info = get(FAPI + "/fapi/v1/exchangeInfo")
    perps = [s["symbol"] for s in info["symbols"]
             if s["contractType"] == "PERPETUAL" and s["quoteAsset"] == "USDT"]
    onboard = {s["symbol"]: pd.to_datetime(s["onboardDate"], unit="ms") for s in info["symbols"]}
    spot_live = {s["symbol"] for s in get(SAPI + "/api/v3/exchangeInfo")["symbols"] if s["status"] == "TRADING"}
    t24 = pd.DataFrame(get(FAPI + "/fapi/v1/ticker/24hr")).set_index("symbol")["quoteVolume"].astype(float)
    cands = [p for p in perps if spot_of(p)[0] in spot_live]
    cands = sorted(cands, key=lambda p: -t24.get(p, 0))[:a.top]
    print(f"{len(perps)} live USDT perps, {len(cands)} priced (spot-hedgeable, most liquid)")

    rows = []
    for p in cands:
        sp, mult = spot_of(p)
        kp = daily_klines(FAPI, "/fapi/v1/klines", p, day)
        ks = daily_klines(SAPI, "/api/v3/klines", sp, day)
        if kp.empty or ks.empty or kp["date"].max() != day:
            continue
        f7, n = funding_7d(p, day)
        last = kp.iloc[-1]
        spot_close = ks.set_index("date")["close"].get(day, np.nan) * mult
        basis = last["close"] / spot_close - 1
        rows.append({"symbol": p, "fund_7d": f7, "prints_7d": n,
                     "perp_adv": kp["qv"].iloc[-30:].median(), "spot_adv": ks["qv"].iloc[-30:].median(),
                     # listing age gates the universe (new listings have one-way funding)
                     "age": (day - onboard[p]).days, "basis": basis,
                     "pair_ok": abs(basis) < 0.03})
        time.sleep(0.05)
    cs = pd.DataFrame(rows).set_index("symbol")
    cs = universe.tag(cs.reset_index()).set_index("symbol")
    book = design.rule()(cs[cs["univ_carry"]], held=set())
    out = cs.loc[list(book)].sort_values("fund_7d", ascending=False)
    print(f"\nbook as of close {day.date()} (fresh, no holdings carried): {len(book)} names, "
          f"{sum(book.values()):.0%} of notional deployed")
    print(out[["fund_7d", "prints_7d", "perp_adv", "spot_adv", "basis"]].round(4).to_string())

    prem = pd.DataFrame(get(FAPI + "/fapi/v1/premiumIndex")).set_index("symbol")
    for s in ("BTCUSDT", "ETHUSDT"):
        print(f"{s}: predicted next funding {float(prem.at[s, 'lastFundingRate']):+.5%} per interval")

    if a.asof:
        panel = pd.read_parquet(ROOT / "data" / "panel.parquet", columns=["symbol", "date", "fund_7d"])
        ref = panel[panel["date"] == day].set_index("symbol")["fund_7d"]
        cmp = cs[["fund_7d"]].join(ref.rename("fund_7d_panel"), how="inner")
        diff = (cmp["fund_7d"] - cmp["fund_7d_panel"]).abs()
        print(f"\nlive vs research panel on {day.date()}: {len(cmp)} symbols, "
              f"max |diff| {diff.max():.2e}, mismatches {(diff > 1e-9).sum()}")
        return 0 if (diff <= 1e-9).all() else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
