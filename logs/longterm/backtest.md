# Long-term trader backtest

From 2017-01-04 to 2026-12-21 (10 years). Starts with $1,000, adds nothing after that, so $1,000 goes in. Each month, profit above the money put in moves into the 14 dividend stocks, and their dividends are reinvested there. Trades fill at the next day's open with 0.05% slippage.

## Where the money ended up

| | Value at the end |
| --- | --- |
| Money put in | $1,000 |
| Trading pot | $923 |
| Dividend portfolio (profit moved in: $1,689, dividends reinvested: $233) | $3,274 |
| **Total** | **$4,197** |
| Same money into SPY instead | $3,755 |
| Same rules, keeping profits in the trading pot | $4,836 |

## Profit moved to dividends, against the $500 a month goal

| Year | Profit moved | Per month | Dividends earned |
| --- | --- | --- | --- |
| 2017 | $315 | $26 | $2 |
| 2018 | $230 | $19 | $9 |
| 2019 | $0 | $0 | $15 |
| 2020 | $201 | $17 | $15 |
| 2021 | $126 | $11 | $21 |
| 2022 | $39 | $3 | $24 |
| 2023 | $68 | $6 | $27 |
| 2024 | $498 | $41 | $36 |
| 2025 | $149 | $12 | $40 |
| 2026 | $62 | $5 | $43 |

- Months that moved $500 or more: 0 of 120. Many months move nothing, because the pot first has to climb back above the money put in after a drop.
- Closed trades: 389, winners: 276 (71%)
- Worst drop in the trading pot: -31%
- Dividend data starts 2016-01-04.
- These rules made about 17.1% a year when profits stayed in the pot. At that rate, an average of $500 a month takes a trading pot of about **$34,999**, and some years would still fall short or lose money.

## Read this before trusting it

- The stock list is today's big, successful companies, picked with hindsight, so this looks better than it would have in real time.
- Past results don't predict future ones.
