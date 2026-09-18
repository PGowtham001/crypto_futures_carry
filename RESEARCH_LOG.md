# Research log — perpetual funding carry (Binance USD-M)

Newest entries at the bottom. Numbers come from the scripts named next to them.

---

### 1. Question and splits (before any result)

**Observation.** A perpetual swap has no expiry, so it's kept close to spot by the
funding rate. When leveraged longs outnumber shorts, longs pay shorts every 8h (4h or
1h on many alts). Over 2020–26 BTC funding summed to 17%, 31%, 4%, 8%, 12% and 5% a year.

**Hypothesis.** Funding is the price of leverage for people who can't or won't borrow
dollars against their coins. A delta-neutral book (long spot, short perp) sells them
that leverage and collects the rate. For this to persist, the balance sheet that
can run the hedge has to stay scarce relative to leveraged-long demand. Stablecoin
issuers that are structurally short perps (Ethena's USDe from 2024) are exactly that
balance sheet growing, so the premium should shrink when they do.

**Second question, the mirror of the NSE project.** In India the "rich basis → sell"
leg failed out of sample. Here shorting is free and 24/7. Does high funding (crowded
longs) predict lower perp returns?

**Splits:** DEV 2020-01 → 2023-06 · VAL 2023-07 → 2024-12 · HOLDOUT 2025-01 → 2026-08.

### 2. Data (`perp/load.py`, `perp/panel.py`)

The public archive (data.binance.vision) keeps delisted contracts, which is why it's
used instead of the REST API, whose exchangeInfo only lists what trades today. 865
USDT perps, 476 of which have a Binance spot market to hedge with. 153 names were
delisted during the sample and are kept in.

Traps found:

- **Timestamp units.** Spot kline timestamps switch from ms to **µs** in Jan-2025. Read
  naively, every 2025+ spot bar lands in the far future and silently drops out of joins.
- **Funding timestamps.** `calc_time` is sometimes 1 ms past the hour.
- **Funding interval.** It isn't always 8h: 1.5M of 2.6M prints are 4h and 79k are 1h.
  The rate is per interval, so the daily sum is right only if each print is counted
  once. Anything that multiplies by 3 is wrong for most alts.
- **Contract multipliers.** `1000PEPEUSDT` perp is `PEPEUSDT` spot ×1000. Checked: 0.003401
  vs 0.00340.
- **Frozen bars after delisting.** The archive keeps emitting 1d bars with a frozen price
  and zero volume (RAYUSDT perp at 0.248 for two years, SCUSDT, FTT). Short one of those
  and a backtest books a riskless flat position forever. Rows with zero volume are dropped.
- **Pair check.** The first version dropped any day with |perp/spot − 1| > 5%. That also
  hid FTT on 2022-11-09/10 (perp −67% then +97% vs spot −59% then +54%), i.e. a real
  −42% one-day loss for a carry book. Replaced with a *trailing 30d median* check:
  mapping errors persist, dislocations don't.
- **Clock.** Bar d closes at d+1 00:00 UTC. The funding print at d+1 00:00 belongs to
  whoever held through it, so day d's funding is prints in (d, d+1].

### 3. DEV exploration (`02_explore_dev.py`)

- **Funding is persistent in rank, mean-reverting in level.** Trailing 7d funding ranks
  next-30d funding with IC 0.56. Pooled slope 0.38, so tomorrow's level is shrunk ~60%
  toward the mean. The median spell above 10% annualised lasts **2 days**; p90 is 20.
- **Carry by trailing-funding quintile, next 30d, non-overlapping:** top quintile
  +167bp (≈20%/yr), almost all funding; basis contributes ~0. The *bottom* quintile has
  the fat left tail (p5 −458bp): blowups arrive after funding has gone negative.
- **Directional: no.** Funding vs forward perp return IC −0.023 at 30d (t −1.4); Fama-
  MacBeth with momentum and vol +25bp (t 0.7). Crowded longs do not reliably
  underperform. Same verdict as the NSE short leg, in a market where shorting is free.

### 4. DEV backtests (`03_dev_grid.py`)

- 8 cells (fund_3d/7d × top 10/20 × plain/hysteresis) + BTC+ETH always-on baseline.
- **Turnover decides everything.** Plain top-10 on 3d funding trades 167× a year and
  loses 7.5%. Hysteresis (hold until rank > 2n or funding < 0) halves turnover every
  time. Widening the exit to rank > 60 takes top-20 from 27× to 17×.
- **The baseline is hard to beat.** BTC+ETH always-on: 12.7%/yr on capital at ~0 cost.
  The best alt book matches it (12.7%) because the extra funding it collects (20.7% vs
  17.3% on notional) is spent on turnover.
- **Sharpe is the wrong yardstick here.** Daily-close vol is ~2%/yr, so Sharpe comes
  out at 6–9, which no one should believe. The risks are intraday and operational:
  - **Squeeze.** Held alt name-days with an intraday perp spike > 33% (a liquidation
    for an un-topped-up 3× short): **102 of 18,911** (and 22 above 50%). BTC+ETH: 2
    of 2,494.
  - **Exchange.** Running this book on FTX in 2022 loses everything; no backtest shows it.
- Engine bug found here: with an execution lag the hysteresis rule saw stale holdings
  and flip-flopped (lag-1 turnover 74×). Fixed; lag-1 is now 12.2% vs 12.7%.

### 5. Frozen design (before VAL)

| | |
|---|---|
| universe | USDT perps with a Binance spot market; 30d median perp volume ≥ $20M, spot ≥ $5M; listed ≥ 30 days; perp/spot mapping passes the trailing check; delisted names included |
| signal | trailing 7-day funding, annualised |
| entry | top 20 with signal ≥ 10% |
| exit | rank > 60 or signal < 0 |
| book | equal notional per name (1/20), long spot / short perp, re-hedged daily; idle when < 20 qualify |
| costs | VIP0 taker + BNB: spot 7.5bp, perp 4.5bp; slippage 1/3/6bp per leg by liquidity; re-hedge charged |
| capital | notional × 1.33 (spot fully paid, perp at 3×) |
| baseline | BTC+ETH 50/50, always on |

**Pre-declared checks:** slippage ×2, maker fees, 1-day lag, top-30, intraday squeeze
counts, and alt book minus baseline.

---

### 6. VAL, run once (`04_evaluate.py val`), 2023-07 → 2024-12

| | alt book | BTC+ETH |
|---|---|---|
| return on capital p.a. | 7.8% | 8.3% |
| funding collected (on notional) | 16.9% | 11.2% |
| cost | 7.4% | 0.1% |
| turnover | 32× | 0.7× |
| spikes > 33% / held name-days | 47 / 9,979 | 0 / 1,100 |

The premium is still there (8% on capital for BTC+ETH). Selecting alts collects 5.7
points more funding and spends 7.3 points on it. Turnover doubled against DEV because
funding was more dispersed and flipped rank more often in 2024. Maker fees would give
9.6%; top-30 gives 8.6% (fewer switches).

### 7. HOLDOUT, run once (`04_evaluate.py holdout`), 2025-01 → 2026-08

| | alt book | BTC+ETH |
|---|---|---|
| return on capital p.a. | **−0.2%** | **2.8%** |
| funding collected | 3.2% | 3.8% |
| names qualifying (of 20) | 9 | — |

**The premium has mostly gone.** BTC+ETH funding at 3.8% on notional (2.8% on capital)
is below what idle USDT or T-bills paid over the same stretch, so at retail fees the
trade no longer earns its risk. Most days fewer than half the alt slots qualify at 10%.

**Rerun note.** The holdout was re-run once, after the data fix in entry 8. That fix
removed only the final day (2026-08-31); the result moved from −0.3%/2.8% to
−0.2%/2.8%. Nothing about the design changed.

### 8. Validation against the exchange (`05_validate_vs_rest.py`, `06_live_snapshot.py`)

- **Archive vs REST:** 16 symbol-months (BTC, ETH, SOL, DOGE, 1000PEPE, WIF on 4h
  funding; 2023/2024/2026), every funding print and daily close identical, no missing
  or extra prints.
- **Live signal path vs research panel:** the first comparison disagreed on 57 of 58
  symbols. Two causes:
  1. Funding prints stamped 1 ms past the hour fell outside tight REST time bounds.
     Fixed by bucketing client-side with the panel's rule.
  2. More importantly, a **real panel bug**: day d's funding includes the d+1 00:00
     print, which lives in next month's archive file. On the archive's final day that
     file doesn't exist, so the last day was short a print for every symbol. The
     panel now drops it.

  After both fixes: 58/58 symbols match to 1e-15, on a mid-month date and on the
  boundary date. The live path also needed the real listing age (`onboardDate`); a
  placeholder would have let a 2-day-old listing through the 30-day filter.

### 9. Where this leaves it

**Supported:**
- Funding carry was a large, real premium in 2020–24 (BTC+ETH 12.7% → 8.3% on
  capital), with an economic reason.
- Its decline in 2025–26 is what the "who supplies the hedge" hypothesis predicts
  once structurally short-perp balance sheets grew.
- High funding does not predict perp direction. That's consistent with the NSE result,
  where the rich-basis leg also failed out of sample.

**Not supported:** cross-sectional alt selection. It collects more funding in every
period and gives all of it back in turnover. It also carries ~5–7 liquidation-size
intraday spikes per 1,000 name-days, against ~1 per 1,000 for BTC+ETH, and the
daily-close P&L never shows them.

**Unresolved / not modelled:**
- Maker execution: fills and queue position are unknown, and maker fees alone flip the
  holdout alt book to +0.7%.
- VIP fee tiers.
- Portfolio-margin mechanics: spot collateral against the perp short.
- Exchange counterparty risk.
- Other venues: OKX/Bybit funding is often higher on alts and could be tested with the
  same code.
- Idle cash in the book is assumed to earn 0; in practice it earns the USDT rate.

**Next, if this were continued:**
1. Treat idle cash properly (earn the USDT rate) and compare every period against that
   hurdle, not against zero.
2. Maker-first execution with a taker fallback, measured on a forward paper book with
   `06_live_snapshot.py` running daily.
3. A conditional version: stay flat unless BTC+ETH 7d funding is above the cash rate
   plus a cost hurdle. 2025–26 says most days it isn't.
