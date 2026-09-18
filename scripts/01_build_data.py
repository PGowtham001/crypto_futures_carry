"""
Archive zips -> parquet -> daily research panel.

    python data/fetch_binance.py      # once; resumable
    python scripts/01_build_data.py   # ~2 min
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from perp import load, panel   # noqa: E402

if __name__ == "__main__":
    f, p, s = load.build()
    print(f"funding {len(f):,} prints / {f.symbol.nunique()} perps; perp bars {len(p):,}; spot bars {len(s):,}")
    d = panel.add_forward(panel.build())
    d.to_parquet(ROOT / "data" / "panel.parquet")
    print(f"panel {len(d):,} rows, {d.date.min().date()} .. {d.date.max().date()}")
