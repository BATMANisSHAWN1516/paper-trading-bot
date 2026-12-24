# Practice trading bot

A day-trading bot that trades **pretend money** in an [Alpaca](https://alpaca.markets) paper account, following Claude's day trading rulebook. It is a test: the trading client is hard-coded to paper trading and there is no live switch.

Not financial advice. Most day traders lose money; this exists to find out whether these rules work before any real money is used.

## What it does

GitHub Actions runs `bot/main.py` every 5 minutes on weekdays while the market is open. Each pass:

1. **Settles** trades whose stop or target filled and logs them to `logs/trades.csv`.
2. **Manages** open trades: once a trade is up 1x its risk, the stop is raised to the entry price.
3. **Finds** up to 8 candidates after 9:45 AM ET: the day's top gainers and most-active stocks plus a watchlist, kept only if they have news in the last 24 hours or gapped up 3%+.
4. **Buys** opening-range breakouts: price breaks above the 9:30-9:45 high (but not more than 0.5% past it). Every buy is a bracket order, so the stop and target sit with Alpaca and fill instantly, even between runs.
5. **Closes everything** at 3:50 PM ET. Nothing is held overnight.

## Limits (in `bot/config.py`)

| Rule | Value |
| --- | --- |
| Risk per trade | 1% of the account |
| Largest position | 50% of the account |
| Stop | Opening-range low, never more than 3% under entry |
| Target | 2x the risk |
| Trades per day / open at once | 3 / 2 |
| Stop for the day | down 3%, or 2 losses in a row |
| No new longs | SPY down 1.5%+, or after 2:30 PM ET |
| Halt until a person restarts | week down 6%, or account 15% under $1,000 |

To restart after a halt, set `"halted": false` in `state/state.json`.

## Long-term trader

A slower bot (`bot/longterm.py`) whose profits feed a dividend portfolio. It **never sends orders**, not even paper ones: it reads Alpaca prices and keeps its own pretend ledger in `state/longterm.json`.

- **When:** GitHub Actions runs it once each weekday at 9:30 PM UTC, after the close.
- **Money in:** a pretend $1,000 (`STARTING_EQUITY`). `MONTHLY_DEPOSIT` can add money each month; it's 0 now.
- **Goal:** earn $500 of profit a month (`GOAL_PER_MONTH`) for the dividend portfolio. The summary shows each month's progress.
- **What it holds:** once a month, the 8 strongest stocks of the last 12 months (leaving out the latest month) from 37 large companies across all 11 sectors. A stock must be above its 200-day average, and at most 2 come from one sector. Each starts at 1/8 of the pot; fractional shares are fine.
- **When it sells:** a stock drops out of the top 8, or closes 20% under its best close since it was bought. A holding past 25% of the pot is trimmed back to 1/8.
- **Profit to dividends:** at each monthly check, anything the pot holds above the money put in is moved into the 14 dividend stocks from the monthly dividend watchlist, buying whichever one the dividend portfolio holds least of. Their dividends are reinvested in the dividend portfolio. Set `SWEEP_PROFITS = False` to let profits compound instead.
- **Fills:** decisions use a day's close; trades fill at the next day's open, 0.05% worse. Dividends are added on their pay date, and splits are handled.
- **Halt:** stops buying if the pot falls 25% under the money put in. Set `"halted": false` in `state/longterm.json` to restart.
- **Where to look:** `logs/longterm/summary.md`, `logs/longterm/trades.csv`, `logs/longterm/runs.log`, and `logs/longterm/backtest.md`.

Settings are in `bot/lt_config.py`. To re-run the backtest, open the Actions tab, pick "Long-term backtest", then Run workflow.

## Setup

1. Make a free account at [alpaca.markets](https://alpaca.markets) and open the **Paper Trading** dashboard.
2. Any paper balance works. The bot sizes every trade from its own pretend $1,000 pot ($1,000 plus closed-trade profit), not from Alpaca's balance.
3. Generate paper API keys: on the paper account's Home page, find the API Keys box on the right and click Generate New Keys. Copy both; the secret is shown only once.
4. In this repo: Settings, Secrets and variables, Actions, New repository secret. Add `ALPACA_API_KEY` and `ALPACA_SECRET_KEY`.
5. Make the repo public (Settings, General, Change visibility) so Actions minutes are free. The keys stay secret either way.
6. Actions tab: enable workflows if asked, then run "Practice trading bot" once by hand to check it.

## Where to look

- `logs/summary.md`: account value, win rate, average win and loss.
- `logs/trades.csv`: every closed trade.
- `logs/runs.log`: what the bot did and why.

## Known gaps

- No earnings calendar on Alpaca's free plan, so it can't skip stocks reporting that night (it sells by 3:50 PM anyway).
- Free market data is IEX only (a slice of all trading), so volume filters are rough and quotes can differ a little from the full market.
- GitHub can start scheduled runs several minutes late when it's busy.
