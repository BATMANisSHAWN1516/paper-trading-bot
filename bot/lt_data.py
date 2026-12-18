"""Daily price data from Alpaca for the long-term trader and its backtest."""
from datetime import datetime
from zoneinfo import ZoneInfo

from alpaca.data.enums import Adjustment, DataFeed
from alpaca.data.requests import StockBarsRequest
from alpaca.data.timeframe import TimeFrame

ET = ZoneInfo("America/New_York")


def daily_bars(data, symbols, start, end=None, adjustment=Adjustment.SPLIT):
    """symbol -> {date (YYYY-MM-DD, New York): (open, close)}.
    Tries the full-market (SIP) feed first, which the free plan allows for data older than 15 minutes,
    and falls back to IEX if it's refused."""
    last_err = None
    for feed in (DataFeed.SIP, DataFeed.IEX):
        try:
            req = StockBarsRequest(symbol_or_symbols=symbols, timeframe=TimeFrame.Day, start=start, end=end,
                                   adjustment=adjustment, feed=feed)
            bars = data.get_stock_bars(req).data
            break
        except Exception as e:  # e.g. "subscription does not permit querying recent SIP data"
            last_err = e
    else:
        raise last_err
    out = {}
    for sym, bs in bars.items():
        out[sym] = {b.timestamp.astimezone(ET).date().isoformat(): (float(b.open), float(b.close)) for b in bs}
    return out


def now_et():
    return datetime.now(ET)
