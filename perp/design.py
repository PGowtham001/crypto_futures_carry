"""Frozen design - RESEARCH_LOG entry 5. Change it and you are back in DEV."""
from . import backtest as bt

SIGNAL = "fund_7d"
N = 20
ENTRY = 0.10          # annualised trailing funding needed to open a name
EXIT_RANK = 60
EXIT_LEVEL = 0.0
BASELINE = {"BTCUSDT": 0.5, "ETHUSDT": 0.5}


def rule(n=N, signal=SIGNAL):
    return bt.top_n(signal, n=n, min_level=ENTRY, exit_rank=3 * n if n != N else EXIT_RANK,
                    exit_level=EXIT_LEVEL)
