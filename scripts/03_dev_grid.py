"""
DEV only. Small grid, all cells reported.

  signal   : fund_3d, fund_7d          (trailing funding, annualised)
  book     : top 10, top 20
  churn    : none (rebalance to top-n daily) | hysteresis (exit when rank > 2n or funding < 0)
= 8 configs, plus the BTC+ETH always-on baseline. min entry level 10% annualised.
"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from perp import backtest as bt, panel, universe   # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

if __name__ == "__main__":
    d = universe.tag(pd.read_parquet(ROOT / "data" / "panel.parquet"))
    lo, hi = panel.DEV
    rows = []
    base = bt.run(d, bt.fixed({"BTCUSDT": .5, "ETHUSDT": .5}), lo, hi)
    rows.append(base.summary().rename("BTC+ETH always on"))
    for sig in ("fund_3d", "fund_7d"):
        for n in (10, 20):
            for hyst in (False, True):
                rule = bt.top_n(sig, n=n, min_level=0.10,
                                exit_rank=2 * n if hyst else None, exit_level=0.0 if hyst else None)
                r = bt.run(d, rule, lo, hi)
                rows.append(r.summary().rename(f"{sig} top{n} {'hyst' if hyst else 'plain'}"))
                print(rows[-1].name, round(rows[-1].sharpe, 2))
    t = pd.DataFrame(rows)
    pd.set_option("display.width", 220)
    print(t.round(3).to_string())
    t.to_csv(ROOT / "results" / "dev" / "grid.csv")


# ---- second pass (RESEARCH_LOG entry 4): the first table said turnover decides it ----
def second_pass(d):
    lo, hi = panel.DEV
    rows = []
    for n, xr, lvl in ((20, 60, 0.0), (30, 60, 0.0), (20, 40, 0.05), (40, 80, 0.0)):
        r = bt.run(d, bt.top_n("fund_7d", n=n, min_level=0.10, exit_rank=xr, exit_level=lvl), lo, hi)
        rows.append(r.summary().rename(f"fund_7d top{n} exit>{xr} or <{lvl:.0%}"))
    return pd.DataFrame(rows)


def squeeze_risk(d, res, threshold=(0.25, 0.33, 0.50)):
    """
    How often did a held short-perp leg see an intraday spike that would have liquidated
    it at a given margin? Daily-close P&L cannot see this. Uses perp high vs prior close.
    At 3x (33% margin) a +33% intraday spike on an un-topped-up short is a liquidation.
    """
    h = res.holdings["symbols"].str.split(",").explode().dropna()
    h = h[h != ""].reset_index().rename(columns={"symbols": "symbol"})
    h["date"] = h["date"] + pd.Timedelta(days=1)       # held through the next bar
    x = d.sort_values(["symbol", "date"]).copy()
    x["spike"] = x["perp_high"] / x.groupby("symbol")["perp_close"].shift() - 1
    m = h.merge(x[["symbol", "date", "spike"]], on=["symbol", "date"], how="left")
    return {f">{int(t*100)}%": int((m["spike"] > t).sum()) for t in threshold} | {"name_days": len(m)}
