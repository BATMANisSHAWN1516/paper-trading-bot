from bot import rules
from bot import config as C


def test_size_by_risk():
    # $1,000 pot, 1% = $10 risk, $0.50 risk a share -> 20 shares ($400, under the 50% cap)
    assert rules.position_size(1000, 20.00, 19.50) == 20


def test_size_capped_by_position_limit():
    # $10 risk / $0.10 = 100 shares, but 50% of $1,000 at $20 = 25 shares
    assert rules.position_size(1000, 20.00, 19.90) == 25


def test_size_zero_when_stop_above_entry():
    assert rules.position_size(1000, 20, 21) == 0


def test_breakout_plan_levels():
    p = rules.breakout_plan("ABC", 1000, or_high=50.00, or_low=49.20, last_price=50.10, bid=50.09, ask=50.11)
    assert p.limit == 50.05
    assert p.stop == 49.20
    assert p.target == round(50.05 + 2 * (50.05 - 49.20), 2)
    # risk allows floor(10 / 0.85) = 11 shares; the 50% cap allows floor(500 / 50.05) = 9
    assert p.shares == 9


def test_stop_capped_at_3_percent():
    p = rules.breakout_plan("ABC", 1000, or_high=20.00, or_low=18.00, last_price=20.05, bid=20.04, ask=20.06)
    assert p.stop == round(p.limit * 0.97, 2)


def test_no_trade_reasons():
    assert rules.breakout_plan("ABC", 1000, 50, 49, 49.9, 0, 0) == "no breakout yet"
    assert rules.breakout_plan("ABC", 1000, 50, 49, 50.5, 0, 0) == "already ran too far past the trigger"
    assert rules.breakout_plan("ABC", 1000, 50, 49, 50.1, 49.9, 50.2) == "spread too wide"
    assert rules.breakout_plan("ABC", 1000, 5, 4.9, 5.01, 0, 0) == "price out of range"
    assert rules.breakout_plan("ABC", 1000, 900, 899, 900.5, 0, 0) == "position would be under 1 share"


def test_daily_limits():
    ok = dict(day_pl=0, start_of_day_equity=1000, trades_today=0, open_positions=0, consecutive_losses=0, spy_change=0.0, halted=False)
    assert rules.can_open_new(**ok) is None
    assert rules.can_open_new(**{**ok, "day_pl": -30}) == "daily loss limit hit"
    assert rules.can_open_new(**{**ok, "consecutive_losses": 2}) == "two losses in a row"
    assert rules.can_open_new(**{**ok, "trades_today": 3}) == "daily trade limit hit"
    assert rules.can_open_new(**{**ok, "open_positions": 2}) == "too many open positions"
    assert rules.can_open_new(**{**ok, "spy_change": -0.02}) == "market down too much"
    assert rules.can_open_new(**{**ok, "halted": True}) == "halted"


def test_halts():
    assert rules.should_halt(850, 1000) == "pot is 15% below its start"
    assert rules.should_halt(930, 1000) == "week down 6%"
    assert rules.should_halt(990, 1000) is None


def test_breakeven():
    assert rules.breakeven_stop(50, 49, 50.99) is None
    assert rules.breakeven_stop(50, 49, 51.00) == 50
    assert rules.breakeven_stop(50, 50, 52) is None


def test_catalyst():
    assert rules.is_catalyst(0.035, False)
    assert rules.is_catalyst(0.0, True)
    assert not rules.is_catalyst(0.01, False)
