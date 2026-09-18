"""
Frozen design + pre-declared checks on one period.

    python scripts/04_evaluate.py val
    python scripts/04_evaluate.py holdout      # once, after val
"""
import importlib.util
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from perp import backtest as bt, design, panel, universe   # noqa: E402

spec = importlib.util.spec_from_file_location("grid", ROOT / "scripts" / "03_dev_grid.py")
grid = importlib.util.module_from_spec(spec); spec.loader.exec_module(grid)

if __name__ == "__main__":
    which = sys.argv[1]
    lo, hi = {"dev": panel.DEV, "val": panel.VAL, "holdout": panel.HOLDOUT}[which]
    out = ROOT / "results" / which
    out.mkdir(parents=True, exist_ok=True)
    d = universe.tag(pd.read_parquet(ROOT / "data" / "panel.parquet"))

    runs = {
        "alt book (design)": (design.rule(), {}),
        "BTC+ETH baseline": (bt.fixed(design.BASELINE), {}),
        "alt book, slippage x2": (design.rule(), {"costs": bt.Costs(mult=2.0)}),
        "alt book, maker fees": (design.rule(), {"costs": bt.Costs(fee_mult=0.4)}),
        "alt book, lag 1 day": (design.rule(), {"lag": 1}),
        "alt book, top 30": (design.rule(n=30), {}),
        "BTC+ETH baseline, lag 1 day": (bt.fixed(design.BASELINE), {"lag": 1}),
    }
    rows, curves, squeeze = [], {}, {}
    for name, (rule, kw) in runs.items():
        r = bt.run(d, rule, lo, hi, **kw)
        rows.append(r.summary().rename(name))
        curves[name] = r.daily["net"]
        if name in ("alt book (design)", "BTC+ETH baseline"):
            squeeze[name] = grid.squeeze_risk(d, r)
            r.daily.to_csv(out / f"daily_{'alt' if 'alt' in name else 'baseline'}.csv")
    t = pd.DataFrame(rows)
    pd.set_option("display.width", 220)
    print(f"== {which}: {lo} .. {hi}")
    print(t.round(3).to_string())
    print("intraday short-perp spikes on held name-days:", squeeze)
    t.to_csv(out / "summary.csv")
    pd.DataFrame(squeeze).T.to_csv(out / "squeeze_risk.csv")
    c = pd.DataFrame(curves)
    c.to_csv(out / "daily_net_all_runs.csv")
    print((c[["alt book (design)", "BTC+ETH baseline"]] / 1.33).groupby(c.index.year).sum().round(3))
