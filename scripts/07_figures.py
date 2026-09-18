"""Figures for the README; reads only results/ and data/panel.parquet."""
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt   # noqa: E402
import pandas as pd               # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from perp import panel, universe  # noqa: E402

FIG = ROOT / "results" / "figures"
plt.rcParams.update({"figure.dpi": 110, "axes.grid": True, "grid.alpha": 0.3,
                     "axes.spines.top": False, "axes.spines.right": False, "font.size": 9})


def splits(ax):
    for d, t in ((panel.VAL[0], "VAL"), (panel.HOLDOUT[0], "HOLDOUT")):
        ax.axvline(pd.Timestamp(d), color="k", lw=0.8, ls=":")
        ax.text(pd.Timestamp(d), ax.get_ylim()[1] * 0.93, " " + t, fontsize=8)


d = universe.tag(pd.read_parquet(ROOT / "data" / "panel.parquet"))

# 1. the premium over time
fig, ax = plt.subplots(figsize=(8, 3.2))
for s, c in (("BTCUSDT", "C1"), ("ETHUSDT", "C0")):
    x = d[d.symbol == s].set_index("date")["funding"].rolling(30).mean() * 365 * 100
    ax.plot(x.index, x, lw=1, color=c, label=s)
u = d[d.univ_carry].groupby("date")["funding"].median().rolling(30).mean() * 365 * 100
ax.plot(u.index, u, lw=1, color="0.4", label="median, carry universe")
ax.axhline(0, color="k", lw=0.5); ax.set_ylabel("funding, % p.a. (30d mean)"); ax.set_ylim(-20, 80)
splits(ax); ax.legend(fontsize=8, loc="upper right")
ax.set_title("The funding premium, 2020–2026: large, then small")
fig.tight_layout(); fig.savefig(FIG / "01_funding_over_time.png"); plt.close(fig)

# 2. equity, alt book vs baseline, stitched across periods
fig, ax = plt.subplots(figsize=(8, 3.2))
for f, lab, c in (("daily_alt.csv", "alt book (frozen design)", "C2"), ("daily_baseline.csv", "BTC+ETH always on", "C1")):
    r = pd.concat([pd.read_csv(ROOT / "results" / p / f, index_col=0, parse_dates=True)["net"]
                   for p in ("dev", "val", "holdout")]).sort_index() / 1.33
    ax.plot(r.index, r.cumsum() * 100, lw=1.2, label=lab, color=c)
splits(ax); ax.set_ylabel("cumulative net return on capital, %")
ax.set_title("Net of fees, slippage and re-hedging; capital = 1.33 × notional")
ax.legend(fontsize=8, loc="upper left"); fig.tight_layout(); fig.savefig(FIG / "02_equity.png"); plt.close(fig)

# 3. DEV carry by trailing-funding quintile
q = pd.read_csv(ROOT / "results" / "dev" / "carry_by_quintile_30d.csv", index_col=0)
fig, ax = plt.subplots(figsize=(6.5, 3))
ax.bar(q.index - 0.2, q["carry_bp"], 0.4, label="mean 30d carry")
ax.bar(q.index + 0.2, q["carry_p5_bp"], 0.4, label="5th percentile", color="C3")
ax.set_xticks(q.index); ax.set_xticklabels([f"Q{i+1}" for i in q.index])
ax.set_xlabel("trailing 7d funding quintile (low → high)"); ax.set_ylabel("bp per 30 days")
ax.axhline(0, color="k", lw=0.5); ax.legend(fontsize=8)
ax.set_title("DEV: high funding pays and has the thinner left tail")
fig.tight_layout(); fig.savefig(FIG / "03_dev_quintiles.png"); plt.close(fig)

# 4. squeeze risk per 1,000 held name-days
rows = {}
for p in ("dev", "val", "holdout"):
    s = pd.read_csv(ROOT / "results" / p / "squeeze_risk.csv", index_col=0)
    rows[p] = s[">33%"] / s["name_days"] * 1000
t = pd.DataFrame(rows)
fig, ax = plt.subplots(figsize=(6, 2.8))
t.T.plot.bar(ax=ax, rot=0)
ax.set_ylabel("per 1,000 held name-days")
ax.set_title("Intraday perp spikes > 33% (liquidates a 3× short)")
ax.legend(fontsize=8); fig.tight_layout(); fig.savefig(FIG / "04_squeeze_risk.png"); plt.close(fig)
print("written to", FIG)
