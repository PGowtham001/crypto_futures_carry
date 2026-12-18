# Perpetual funding carry on Binance

Can a delta-neutral book (long spot, short the USD-M perpetual) collect the funding rate,
and does choosing the highest-funding alts beat simply doing it on BTC and ETH? In
short:

- **Funding carry was a real, large premium in 2020–24** and has mostly gone in 2025–26.
- **Picking alts never beat BTC+ETH after costs**, and it carries about 7× the
  intraday liquidation risk per position-day.
- **High funding does not predict price direction.**

This is the companion to [`nse_futures_carry`](https://github.com/PGowtham001/nse_futures_carry). Both study the
price of leverage: the stock-futures basis in India and the perp funding rate in crypto.
The two markets are compared at the end.

Full reasoning, including the dead ends: [`RESEARCH_LOG.md`](RESEARCH_LOG.md).

---

## The trade

```
daily P&L per unit notional = funding received on the short perp
                            + (ret_spot − ret_perp)        basis change, ~0 on average
                            − fees, slippage, daily re-hedge
```

Funding is the price leveraged longs pay to stay long without borrowing dollars. The
book sells them that leverage. For it to persist, the balance sheet willing to run
the hedge has to stay small relative to leveraged-long demand. Stablecoin designs that
are structurally short perps (from 2024) are that balance sheet growing. That was
written down as the thing that would kill the premium *before* the holdout was run.

<img src="results/figures/01_funding_over_time.png" width="720">

## Results (frozen design, each out-of-sample period run once)

**Design:** hold the top 20 perps by trailing 7-day funding (at least 10% annualised)
that also have a Binance spot market. Exit when a name drops below rank 60 or its
funding turns negative. Equal notional, re-hedged daily.

**Baseline:** the same trade on BTC and ETH only, always on.

| return on capital p.a. (capital = 1.33 × notional) | DEV 2020–23H1 | VAL 2023H2–24 | HOLDOUT 2025–26 |
|---|---|---|---|
| **alt book** | 12.7% | 7.8% | **−0.2%** |
| **BTC+ETH always on** | 12.7% | 8.3% | **2.8%** |
| alt book: funding collected (on notional) | 20.7% | 16.9% | 3.2% |
| alt book: costs | 3.9% | 7.4% | 3.8% |
| alt book: turnover × / yr | 17 | 32 | 17 |
| alt book: intraday perp spikes > 33% per 1,000 held name-days | 5.4 | 4.7 | 6.8 |
| BTC+ETH: same | 0.8 | 0 | 0 |

<img src="results/figures/02_equity.png" width="720">

Reading it:

- **Alt selection works on the gross number.** It collects 3–6 points more funding in
  every period, then spends all of it on turnover. Funding spells are short: the median
  run above 10% annualised lasts 2 days, while a round trip across four legs costs about
  36 bp.
- **Sharpe ratios of 6–9 come out of the backtest and mean nothing.** Daily-close
  volatility of a hedged book is ~2% a year. The real risks are intraday squeezes (a
  +33% perp spike liquidates an un-topped-up 3× short, leaving you long spot and
  unhedged) and the exchange itself. They're reported as counts because daily P&L
  cannot see them.
- **2025–26:** BTC+ETH funding averaged 3.8% on notional, below the cash rate. At retail
  fees there is currently nothing to collect.

<img src="results/figures/03_dev_quintiles.png" width="520"> <img src="results/figures/04_squeeze_risk.png" width="420">

## Directional question: do crowded longs underperform?

No. Trailing funding against the next 30 days of perp returns gives an IC of −0.023
(Newey-West t −1.4). With momentum and volatility controls (Fama-MacBeth) the funding
coefficient is +25 bp, t 0.7.

## Same idea, two markets

| | NSE stock futures | Binance perps |
|---|---|---|
| price of leverage | futures basis vs cross-section | funding rate |
| why it exists | almost no stock lending, so shorts must use futures | leveraged longs don't borrow dollars |
| collecting the premium | cheap-futures leg positive in all 3 periods (not the primary design) | premium real 2020–24, gone 2025–26 |
| betting against the crowd | rich-basis short leg failed in VAL and HOLDOUT | no predictive power at all |
| what kills it after costs | monthly roll forces ~48× turnover | short funding spells force churn |
| tail risk the daily data hides | ban periods, demergers | intraday squeezes, venue failure |

In both markets the premium goes to the side that **supplies** the leverage. Neither
market pays you to bet against the people demanding it.

## Data problems that had to be solved

| problem | effect if missed | handling |
|---|---|---|
| spot kline timestamps ms → **µs** from Jan-2025 | every 2025+ spot bar silently drops out of joins | unit detected per value |
| funding interval 8h / 4h / 1h (57% of prints are 4h) | "×3 per day" overstates or understates funding | sum the actual prints |
| funding `calc_time` sometimes 1 ms past the hour | off-by-one print at day boundaries | floor to the second |
| `1000PEPEUSDT` perp vs `PEPEUSDT` spot | hedge ratio off by 1000× | multiplier from the ticker, checked against prices |
| delisted perps keep emitting frozen, zero-volume bars | a short that never moves looks riskless | zero-volume rows dropped |
| a daily ±5% perp/spot filter | hides FTT 2022-11-10 (−42% for a carry book) | trailing 30-day median check instead |
| the last archive day is missing the next day's 00:00 print | last day under-counted for every symbol | dropped; found by the live-vs-panel check below |
| ticker reuse (LUNA spot after May-2022 is a different chain) | a wrong hedge | same trailing price check |

## Checked against the live exchange

- **`scripts/05_validate_vs_rest.py`** compares the archive to `/fapi/v1/fundingRate`
  and `/fapi/v1/klines`: 16 symbol-months, every print and close identical.
- **`scripts/06_live_snapshot.py`** builds today's book from live REST data using the
  frozen rule. `--asof <date>` rebuilds a past day and diffs it against the research
  panel: 58/58 symbols match to 1e-15. The first run failed on 57/58, and that failure
  exposed the last-archive-day bug above.

## What this doesn't show

- **Execution:** maker fills and queue position aren't modelled. Maker fees alone lift
  the holdout alt book to +0.7%.
- **Margin:** VIP tiers, portfolio margin, and margin top-ups during squeezes aren't
  modelled.
- **Idle cash:** assumed to earn 0. It should earn the USDT rate, which raises the
  hurdle further.
- **Venues:** Binance only. OKX and Bybit alt funding often differs.

## Data in this repo

| path | what |
|---|---|
| `data/funding.parquet` | every funding print, 865 USDT perps, 2020-01 → 2026-08 (2.6M rows) |
| `data/perp_1d.parquet` | daily perp bars (00:00 UTC) |
| `data/spot_1d.parquet` | daily spot bars, keyed by the perp they hedge, multiplier applied |
| `data/raw/symbol_map.csv` | perp → spot ticker and contract multiplier |

With these, `python -c "from perp import panel; panel.add_forward(panel.build()).to_parquet('data/panel.parquet')"`
rebuilds the research panel (~1 min) and every script after `01` runs. The raw archive zips
(63k files, same data) and the 130 MB panel are not committed; `data/fetch_binance.py` re-downloads the zips.

## Reproduce

```bash
pip install -r requirements.txt
python data/fetch_binance.py          # ~63k monthly zips from data.binance.vision (resumable)
python scripts/01_build_data.py       # -> data/{funding,perp_1d,spot_1d,panel}.parquet
python scripts/02_explore_dev.py
python scripts/03_dev_grid.py
python scripts/04_evaluate.py dev|val|holdout
python scripts/05_validate_vs_rest.py
python scripts/06_live_snapshot.py [--asof YYYY-MM-DD]
python scripts/07_figures.py
```

```
perp/
  load.py        archive zips -> parquet (units, headers, multipliers)
  panel.py       00:00 UTC daily panel, funding day convention, features, splits
  universe.py    point-in-time liquidity / listing-age / pair filters
  backtest.py    delta-neutral carry engine: fees, slippage, re-hedge, delistings, lag
  design.py      the frozen design (log entry 5)
  stats.py       Newey-West, IC, Fama-MacBeth
scripts/         numbered, run in order
results/{dev,val,holdout}/
```
