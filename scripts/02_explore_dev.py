"""
DEV (2020-01 .. 2023-06) only.

Carry questions
  1. How persistent is funding? A carry book pays ~25-40bp to put a position on and
     take it off; at 20%/yr funding that is 5-7 days of carry, so the whole trade is a
     bet that funding stays up for weeks, not days.
  2. What does the delta-neutral trade actually earn by trailing-funding bucket, and how
     much of it is funding vs basis convergence?
Directional question (the mirror of the NSE short leg)
  3. Does high funding (crowded leveraged longs) predict lower perp returns, beyond
     momentum?
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from perp import panel, stats, universe   # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "dev"
d = universe.tag(pd.read_parquet(ROOT / "data" / "panel.parquet"))
dev = panel.period(d, "dev")
c = dev[dev["univ_carry"]]
print(f"carry universe: {c.date.nunique()} days, {c.symbol.nunique()} names, "
      f"median {c.groupby('date').size().median():.0f}/day")

# 1. persistence: does trailing funding forecast next-30d funding?
rows = []
for sig in ("fund_1d", "fund_3d", "fund_7d", "fund_30d"):
    x = c[[sig, "fwd_fund_30", "date"]].dropna()
    fwd_ann = x["fwd_fund_30"] / 30 * 365
    b = np.polyfit(x[sig], fwd_ann, 1)
    ic = stats.daily_ic(c, sig, "fwd_fund_30")
    rows.append({"signal": sig, "pooled_slope": b[0], "pooled_corr": np.corrcoef(x[sig], fwd_ann)[0, 1],
                 "xs_rank_ic": ic.mean()})
t = pd.DataFrame(rows); print(t.round(3).to_string(index=False)); t.to_csv(OUT / "funding_persistence.csv", index=False)

# how long does a high-funding spell last? runs of fund_1d > 10% annualised
x = c.sort_values(["symbol", "date"])
hi = (x["fund_1d"] > 0.10).astype(int)
run_id = (hi != hi.groupby(x["symbol"]).shift()).cumsum()
runs = hi[hi == 1].groupby([x["symbol"], run_id]).size()
print("high-funding spell length (days): median", runs.median(), " p75", runs.quantile(.75), " p90", runs.quantile(.9))

# 2. carry trade by trailing 7d funding quintile, next 30d, non-overlapping sample
days = sorted(c.date.unique())[::30]
s = c[c.date.isin(days)].dropna(subset=["fund_7d", "fwd_carry_30"]).copy()
s["q"] = s.groupby("date")["fund_7d"].transform(lambda v: pd.qcut(v.rank(method="first"), 5, labels=False))
s["basis_part"] = s["fwd_carry_30"] - s["fwd_fund_30"]
tab = s.groupby("q").agg(fund_7d_ann=("fund_7d", "median"),
                         fwd_funding_bp=("fwd_fund_30", lambda v: v.mean() * 1e4),
                         basis_bp=("basis_part", lambda v: v.mean() * 1e4),
                         carry_bp=("fwd_carry_30", lambda v: v.mean() * 1e4),
                         carry_p5_bp=("fwd_carry_30", lambda v: v.quantile(.05) * 1e4),
                         n=("symbol", "size"))
print(tab.round(1)); tab.to_csv(OUT / "carry_by_quintile_30d.csv")

# 3. directional: funding vs forward perp return, with momentum control
p = dev[dev["univ_perp"]]
rows = []
for sig in ("fund_7d", "mom_7", "mom_30"):
    for h in (7, 30):
        ic = stats.daily_ic(p, sig, f"fwd_perp_{h}")
        rows.append({"signal": sig, "h": h, "ic": ic.mean(), "t_nw": stats.nw_tstat(ic, h)})
t = pd.DataFrame(rows); print(t.round(3).to_string(index=False)); t.to_csv(OUT / "directional_ic.csv", index=False)
fm = stats.fama_macbeth(p, "fwd_perp_30", ["fund_7d", "mom_7", "mom_30", "vol_30"], 29)
print(fm.round(2)); fm.to_csv(OUT / "directional_fm.csv")
