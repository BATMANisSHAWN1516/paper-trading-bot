"""Pure trading rules, no network calls, so they can be tested."""
import math
from dataclasses import dataclass
from bot import config as C


@dataclass
class Plan:
    symbol: str
    limit: float
    stop: float
    target: float
    shares: int

    @property
    def risk_per_share(self):
        return self.limit - self.stop


def r2(x):
    return round(x + 1e-9, 2)


def position_size(equity, entry, stop):
    """Shares so that hitting the stop loses about RISK_PER_TRADE of equity, capped by MAX_POSITION."""
    risk = entry - stop
    if risk <= 0 or entry <= 0:
        return 0
    by_risk = math.floor(equity * C.RISK_PER_TRADE / risk)
    by_cap = math.floor(equity * C.MAX_POSITION / entry)
    return max(0, min(by_risk, by_cap))


def breakout_plan(symbol, equity, or_high, or_low, last_price, bid, ask):
    """Opening-range breakout. Returns a Plan or a string saying why not."""
    if not (C.MIN_PRICE <= last_price <= C.MAX_PRICE):
        return "price out of range"
    if last_price <= or_high:
        return "no breakout yet"
    if last_price > or_high * (1 + C.MAX_CHASE):
        return "already ran too far past the trigger"
    if bid and ask and ask > 0 and (ask - bid) / ask > C.MAX_SPREAD:
        return "spread too wide"
    limit = r2(or_high * (1 + C.ENTRY_LIMIT_BUFFER))
    stop = r2(max(or_low, limit * (1 - C.MAX_STOP_DISTANCE)))
    if stop >= limit:
        return "no room for a stop"
    target = r2(limit + C.REWARD_MULTIPLE * (limit - stop))
    shares = position_size(equity, limit, stop)
    if shares < 1:
        return "position would be under 1 share"
    return Plan(symbol, limit, stop, target, shares)


def can_open_new(day_pl, start_of_day_equity, trades_today, open_positions, consecutive_losses, spy_change, halted):
    """Return None if a new trade is allowed, otherwise the reason it isn't."""
    if halted:
        return "halted"
    if start_of_day_equity > 0 and day_pl <= -C.DAILY_LOSS_STOP * start_of_day_equity:
        return "daily loss limit hit"
    if consecutive_losses >= C.MAX_CONSECUTIVE_LOSSES:
        return "two losses in a row"
    if trades_today >= C.MAX_TRADES_PER_DAY:
        return "daily trade limit hit"
    if open_positions >= C.MAX_OPEN_POSITIONS:
        return "too many open positions"
    if spy_change is not None and spy_change <= C.SPY_DOWN_NO_LONGS:
        return "market down too much"
    return None


def should_halt(equity, week_start_equity):
    if equity <= C.STARTING_EQUITY * (1 - C.DRAWDOWN_STOP):
        return "pot is 15% below its start"
    if week_start_equity and equity <= week_start_equity * (1 - C.WEEKLY_LOSS_STOP):
        return "week down 6%"
    return None


def breakeven_stop(entry, stop, price):
    """New stop price once a trade is up 1x its risk, else None."""
    risk = entry - stop
    if risk > 0 and stop < entry and price >= entry + risk:
        return r2(entry)
    return None


def is_catalyst(gap, has_news):
    return has_news or (gap is not None and abs(gap) >= C.MIN_GAP)


def before(now_hm, hm):
    return tuple(now_hm) < tuple(hm)
