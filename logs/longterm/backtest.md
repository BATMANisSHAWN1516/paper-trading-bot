# Long-term trader backtest

From 2017-01-04 to 2026-12-17, starting with $1,000. Prices include dividends. Trades fill at the next day's open with 0.05% slippage.

| | End value | Total | Per year | Worst drop |
| --- | --- | --- | --- | --- |
| Long-term trader | $5,597 | +460% | +18.9% | -25% |
| Just holding SPY | $3,679 | +268% | +14.0% | -34% |
| Holding all 37 stocks, equal amounts | $6,860 | +586% | +21.4% | -32% |

- Closed trades: 248, winners: 146 (59%), about 25 a year
- Holding stocks on 100% of days
- Exits: Dropped out of the top 8 195, Trailing stop 53

## By year

| Year | Long-term trader | SPY |
| --- | --- | --- |
| 2017 | +38.7% | +20.1% |
| 2018 | +2.1% | -5.0% |
| 2019 | +19.3% | +31.1% |
| 2020 | +20.7% | +18.5% |
| 2021 | +25.2% | +28.6% |
| 2022 | -13.2% | -18.2% |
| 2023 | +34.9% | +26.2% |
| 2024 | +70.5% | +24.9% |
| 2025 | +11.7% | +17.7% |
| 2026 | -1.8% | +6.3% |

## Other versions tried

| Version | End value | Per year | Worst drop | Trades |
| --- | --- | --- | --- | --- |
| Without the 20% trailing stop | $6,771 | +21.2% | -32% | 228 |
| With the market filter (cash when SPY is under its 200-day average) | $4,193 | +15.5% | -29% | 244 |
| With the market filter, without the trailing stop | $4,449 | +16.2% | -36% | 233 |

## Read this before trusting it

- The stock list is today's big winners, picked with hindsight, so any strategy on it looks better than it would have in real time. Compare against the equal-amounts line above, which has the same bias.
- Past results don't predict future ones.
