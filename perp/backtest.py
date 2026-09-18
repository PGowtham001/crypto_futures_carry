"""
Delta-neutral funding carry: long spot, short the USD-M perpetual, equal notional.

Daily P&L of one name with notional w (per unit of book):
    w * (ret_spot - ret_perp + funding)
funding > 0 means longs pay shorts, so the short perp receives it.

Accounting choices, stated because they move the answer:
  * The hedge is re-balanced to equal notional every day (the two legs drift apart by
    ret_spot - ret_perp). That re-hedge trades |ret_spot - ret_perp| * w and is charged.
  * Fees are Binance VIP0 with the BNB discount: spot 7.5bp taker, USD-M 4.5bp taker.
    Maker fills would be cheaper; assuming taker keeps the result honest for a strategy
    that must get both legs on at once.
  * Slippage per leg by liquidity bucket (30d median perp volume), stress-tested.
  * Entering a name = buy spot + sell perp (2 legs), exiting = 2 more. Round trip on a
    mid-liquidity alt ~ 2*(7.5+4.5) + 4*3 = 36bp.
  * Delisting: when a held name's bars stop, the position is closed at the last print
    with normal costs. Binance settles delisted perps near the index, so this is close.
  * Returns are on NOTIONAL. The spot leg is fully paid; the short perp needs margin on
    top. `capital_per_notional` (default 1.33, i.e. perp at 3x) converts to return on
    capital for the headline table.
"""
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

SPOT_FEE = 7.5e-4
PERP_FEE = 4.5e-4


@dataclass
class Costs:
    slip_bps: dict = field(default_factory=lambda: {1e9: 1.0, 2e8: 3.0, 0: 6.0})  # adv floor -> bp/leg
    mult: float = 1.0
    fee_mult: float = 1.0

    def slip(self, adv):
        out = np.full(np.shape(adv), 6.0)
        for floor, bps in sorted(self.slip_bps.items()):
            out = np.where(np.nan_to_num(adv) >= floor, bps, out)
        return out * self.mult / 1e4

    def per_leg_pair(self, adv):
        """Cost of trading one unit of notional in BOTH legs (spot + perp)."""
        return (SPOT_FEE + PERP_FEE) * self.fee_mult + 2 * self.slip(adv)


@dataclass
class Result:
    daily: pd.DataFrame
    holdings: pd.DataFrame

    def summary(self, capital_per_notional=1.33):
        r = self.daily["net"] / capital_per_notional
        eq = (1 + r).cumprod()
        yrs = len(r) / 365
        return pd.Series({
            "ann_ret_on_capital": r.mean() * 365,
            "ann_vol": r.std() * np.sqrt(365),
            "sharpe": r.mean() / r.std() * np.sqrt(365) if r.std() > 0 else np.nan,
            "max_dd": (eq / eq.cummax() - 1).min(),
            "worst_day": r.min(),
            "funding_ann": self.daily["funding"].mean() * 365,
            "basis_ann": self.daily["basis"].mean() * 365,
            "cost_ann": self.daily["cost"].mean() * 365,
            "turnover_ann": self.daily["traded"].sum() / yrs,
            "avg_names": self.daily["n"].mean(),
            "avg_gross": self.daily["gross_notional"].mean(),
        })


def run(d, select, start, end, costs=None, lag=0, universe_col="univ_carry"):
    """
    select(cross_section, current_holdings: set) -> dict symbol -> target notional.
    Called at each day's close. lag=0 trades right after the close (crypto is 24/7, the
    next bar opens at the same instant); lag=1 trades a full day later.
    """
    costs = costs or Costs()
    x = d[(d["date"] >= pd.Timestamp(start) - pd.Timedelta(days=lag + 1)) & (d["date"] <= end)]
    dates = sorted(x["date"].unique())
    by_date = {k: v.set_index("symbol") for k, v in x.groupby("date")}

    w = {}                       # symbol -> notional
    pending = []                 # queue of (apply_on_index, targets)
    rows, hold = [], []
    for i, day in enumerate(dates):
        today = by_date[day]
        pnl_fund = pnl_basis = traded = cost = 0.0

        # 1. earn today's carry on the book held since yesterday's close
        for sym in list(w):
            if sym not in today.index or pd.isna(today.at[sym, "ret_perp"]) or pd.isna(today.at[sym, "ret_spot"]):
                # delisted / no bar: close at the last print
                adv = np.nan
                cost += abs(w[sym]) * costs.per_leg_pair(adv)
                traded += abs(w[sym])
                del w[sym]
                continue
            r = today.loc[sym]
            pnl_fund += w[sym] * r["funding"]
            diff = r["ret_spot"] - r["ret_perp"]
            pnl_basis += w[sym] * diff
            # re-hedge: legs drifted apart by diff; trade it back on the cheaper side (perp)
            rh = abs(w[sym] * diff)
            cost += rh * (PERP_FEE * costs.fee_mult + costs.slip(r["perp_adv"]))
            traded += rh

        # 2. new targets from today's close
        if day >= pd.Timestamp(start) or lag:
            cs = today[today[universe_col].eq(True)] if universe_col else today
            # with a lag, the book this target will be traded FROM is the last queued
            # target, not today's holdings - passing set(w) made the hysteresis rule see
            # stale holdings and flip-flop (lag-1 turnover 17x -> 74x in the first version)
            held_then = set(pending[-1][1]) if pending else set(w)
            pending.append((i + lag, select(cs, held_then)))
        due = [t for k, t in pending if k == i]
        pending = [(k, t) for k, t in pending if k > i]
        if due:
            tgt = due[-1]
            for sym in set(w) | set(tgt):
                dw = tgt.get(sym, 0.0) - w.get(sym, 0.0)
                if abs(dw) < 1e-12:
                    continue
                adv = today.at[sym, "perp_adv"] if sym in today.index else np.nan
                cost += abs(dw) * costs.per_leg_pair(adv)
                traded += abs(dw)
            w = {k: v for k, v in tgt.items() if v != 0}

        if day >= pd.Timestamp(start):
            rows.append((day, pnl_fund, pnl_basis, cost, traded, len(w), sum(abs(v) for v in w.values())))
            hold.append((day, ",".join(sorted(w))))
    daily = pd.DataFrame(rows, columns=["date", "funding", "basis", "cost", "traded", "n", "gross_notional"]).set_index("date")
    daily["gross"] = daily["funding"] + daily["basis"]
    daily["net"] = daily["gross"] - daily["cost"]
    return Result(daily, pd.DataFrame(hold, columns=["date", "symbols"]).set_index("date"))


# ---- selection rules ------------------------------------------------------------------
def top_n(signal, n=10, min_level=0.0, exit_rank=None, exit_level=None):
    """
    Hold the n names with the highest `signal` (annualised funding) above `min_level`.
    With hysteresis: a name already held stays until its rank falls below `exit_rank`
    or its signal below `exit_level` - cuts the churn from names hovering around rank n.
    Equal notional, sums to 1 when full; fewer qualifying names -> part of the book idle.
    """
    exit_rank = exit_rank or n
    exit_level = min_level if exit_level is None else exit_level

    def f(cs, held):
        s = cs[signal].dropna().sort_values(ascending=False)
        rank = pd.Series(np.arange(1, len(s) + 1), index=s.index)
        keep = sorted((k for k in held if k in s.index and rank[k] <= exit_rank and s[k] > exit_level),
                      key=rank.get)[:n]
        new = [k for k in s.index if s[k] > min_level and k not in keep][:n - len(keep)]
        return {k: 1.0 / n for k in keep + new}
    return f


def fixed(weights):
    """Always-on book, e.g. {"BTCUSDT": .5, "ETHUSDT": .5} - the baseline to beat."""
    def f(cs, held):
        return {k: v for k, v in weights.items() if k in cs.index}
    return f
