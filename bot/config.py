"""Limits from Claude's day trading rulebook. Change a number here to change the bot."""

# Shawn stopped day trading on Dec 21, 2026. While False the bot only sells anything still held, then does nothing.
DAY_TRADING_ENABLED = False

RISK_PER_TRADE = 0.01        # 1% of equity lost if the stop is hit
MAX_POSITION = 0.50          # one position is at most 50% of equity
MAX_TRADES_PER_DAY = 3
MAX_OPEN_POSITIONS = 2
DAILY_LOSS_STOP = 0.03       # no new trades once the day is down 3%
MAX_CONSECUTIVE_LOSSES = 2   # no new trades after 2 losses in a row
WEEKLY_LOSS_STOP = 0.06      # halt (needs a person) after a 6% week
DRAWDOWN_STOP = 0.15         # halt (needs a person) 15% below the start
STARTING_EQUITY = 1000.0     # what the test is measured against

MIN_PRICE, MAX_PRICE = 10.0, 1000.0
MIN_AVG_VOLUME = 3_000_000   # shares a day
MIN_GAP = 0.03               # a 3% gap from yesterday's close counts as a catalyst
MAX_SPREAD = 0.002           # skip if the bid/ask spread is over 0.2% of price
MAX_STOP_DISTANCE = 0.03     # stop never more than 3% under entry
REWARD_MULTIPLE = 2.0        # target = entry + 2 x risk
MAX_CHASE = 0.005            # skip if price already ran 0.5% past the trigger
ENTRY_LIMIT_BUFFER = 0.001   # limit order up to 0.1% over the trigger
ENTRY_ORDER_TTL_MIN = 10     # cancel unfilled entries after 10 minutes
SPY_DOWN_NO_LONGS = -0.015   # no new longs if SPY is down 1.5% on the day
MAX_CANDIDATES = 8

# Eastern-time clock (hour, minute)
OPENING_RANGE_END = (9, 45)
LAST_ENTRY = (14, 30)
CLOSE_OUT = (15, 50)

# Always considered when they have news or a gap, on top of the day's movers.
WATCHLIST = ["CRDO", "TTMI", "FLEX", "KLAC", "AMKR", "MU", "AMD", "AVGO", "SHOP", "CHWY", "NKE", "AAPL", "MSFT", "AMZN", "META", "GOOGL", "TSLA"]

# Never trade these: leveraged and inverse ETFs move 2-3x the market and break the 1% risk math.
EXCLUDE = {"SOXL", "SOXS", "NVDL", "NVDX", "NVDU", "TQQQ", "SQQQ", "UPRO", "SPXU", "SPXL", "SPXS",
           "TSLL", "TSLQ", "TSLZ", "LABU", "LABD", "FNGU", "FNGD", "TNA", "TZA", "UVXY", "SVXY",
           "MSTU", "MSTX", "CONL", "AMDL", "AAPU", "METU", "GGLL", "AMZU", "MSFU", "BITX", "ETHU",
           "TECL", "TECS", "USD", "SSO", "QLD", "YINN", "YANG", "BOIL", "KOLD", "NUGT", "DUST"}
