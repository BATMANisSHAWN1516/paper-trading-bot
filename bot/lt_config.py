"""Settings for the long-term practice trader. Change a number here to change the bot.

Strategy in one line: once a month, hold the 8 strongest stocks of the last year (from a list of large,
established companies spread across sectors), but only stocks that are above their 200-day average.
Sell a holding early if it falls 20% from its best close. Unfilled slots sit in cash.
"""

STARTING_EQUITY = 1000.0     # its own pretend pot
MONTHLY_DEPOSIT = 0.0        # pretend money added at each monthly check (0 = none)
GOAL_PER_MONTH = 500.0       # profit the trader aims to move into the dividend portfolio each month
MAX_HOLDINGS = 8             # each new position starts at 1/8 of the pot
MAX_PER_SECTOR = 2           # spread across sectors
MAX_WEIGHT = 0.25            # trim a winner back to 1/8 if it grows past 25% of the pot
TREND_DAYS = 200             # "uptrend" = price above its 200-day average
MOMENTUM_DAYS = 252          # rank by the last 12 months' gain...
MOMENTUM_SKIP = 21           # ...leaving out the most recent month (it tends to reverse)
TRAILING_STOP = 0.20         # sell if a holding closes 20% below its best close since we bought it
SLIPPAGE = 0.0005            # pretend fills are 0.05% worse than the open price
DRAWDOWN_HALT = 0.25         # stop buying (needs a person) if the pot falls 25% below its start
MARKET = "SPY"
USE_MARKET_FILTER = False    # True = go to cash when SPY is below its 200-day average (cost return in the 2017-2026 backtest)

# Large, established companies across all 11 sectors. Includes the 14 from the monthly dividend watchlist.
UNIVERSE = {
    "Technology": ["AAPL", "MSFT", "NVDA", "AVGO", "TXN", "CSCO"],
    "Communication": ["GOOGL", "META", "VZ"],
    "Consumer discretionary": ["AMZN", "HD", "MCD"],
    "Consumer staples": ["PG", "KO", "COST", "MO"],
    "Health care": ["LLY", "JNJ", "ABBV", "MRK", "UNH"],
    "Financials": ["JPM", "V", "MA", "MAIN"],
    "Industrials": ["CAT", "LMT", "GE", "HON"],
    "Energy": ["XOM", "CVX"],
    "Utilities": ["DUK", "NEE"],
    "Real estate": ["O", "PLD"],
    "Materials": ["LIN", "SHW"],
}
# Profits feed the dividend portfolio: at each monthly check, anything above the money put in is taken out of the
# trading pot and used to buy the dividend stock the dividend portfolio holds least of. Their dividends
# are reinvested in the dividend portfolio. Set SWEEP_PROFITS = False to let profits compound instead.
SWEEP_PROFITS = True
MIN_SWEEP = 10.0             # don't bother moving less than $10
DIVIDEND_STOCKS = ["TXN", "HD", "JPM", "ABBV", "LMT", "CSCO", "MO", "MRK", "PG", "O", "MAIN", "XOM", "DUK", "VZ"]

SECTOR = {sym: sector for sector, syms in UNIVERSE.items() for sym in syms}
SYMBOLS = list(SECTOR)
