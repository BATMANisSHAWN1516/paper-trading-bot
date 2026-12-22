# Long-term trader backtest

From 2017-01-04 to 2026-12-21 (10 years). Starts with $1,000 and adds $500 every month, so $60,500 goes in over the whole run. Each month, profit above the money put in moves into the 14 dividend stocks, and their dividends are paid out as income. Trades fill at the next day's open with 0.05% slippage.

## Where the money ended up

| | Value at the end |
| --- | --- |
| Money put in | $60,500 |
| Trading pot | $56,011 |
| Dividend portfolio (profit moved in: $49,933) | $81,257 |
| Dividend income paid out | $4,345 |
| **Total** | **$141,613** |
| Same deposits into SPY instead | $128,641 |
| Same rules, keeping profits in the trading pot | $140,431 |

## Dividend income by year

| Year | Income | Dividend portfolio at year end |
| --- | --- | --- |
| 2017 | $3.73 | $976 |
| 2018 | $22.11 | $2,386 |
| 2019 | $32.45 | $2,724 |
| 2020 | $82.46 | $9,065 |
| 2021 | $211.82 | $15,324 |
| 2022 | $267.36 | $16,015 |
| 2023 | $359.20 | $20,686 |
| 2024 | $949.06 | $48,795 |
| 2025 | $1,186.24 | $62,604 |
| 2026 | $1,230.58 | $81,257 |

- In 2025, dividends came in 12 of 12 months.
- Closed trades: 342, winners: 229 (67%)
- Worst drop in the trading pot: -21% (deposits soften this number)
- Dividend data starts 2016-01-04.

## Read this before trusting it

- The stock list is today's big, successful companies, picked with hindsight, so this looks better than it would have in real time.
- Moving profit out each month means less of it compounds in the trading pot. Compare the total with the last row of the table: steady income now against a bigger pot later.
- Past results don't predict future ones.
