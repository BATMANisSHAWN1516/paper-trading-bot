from datetime import date, timedelta

from bot import lt_config as C
from bot.lt_rules import Book, market_ok, max_drawdown, momentum, pick_targets, sma
from bot.lt_backtest import simulate


def rising(n, start=100.0, step=0.001):
    return [start * (1 + step) ** i for i in range(n)]


def test_sma_and_momentum():
    assert sma([1, 2, 3, 4], 2) == 3.5
    assert sma([1], 2) is None
    closes = list(range(1, 300))
    # a year ago (index -253) to a month ago (index -22)
    assert momentum(closes) == closes[-22] / closes[-253] - 1
    assert momentum(closes[:100]) is None


def test_market_filter():
    assert market_ok(rising(250))
    assert not market_ok(list(reversed(rising(250))))


def test_picks_strongest_uptrends_with_sector_cap():
    hist = {
        "AAPL": rising(300, step=0.004), "MSFT": rising(300, step=0.003), "NVDA": rising(300, step=0.005),
        "XOM": rising(300, step=0.001), "DUK": list(reversed(rising(300))),  # downtrend: never picked
    }
    picks = pick_targets(hist)
    assert picks[:2] == ["NVDA", "AAPL"]  # only 2 Technology names allowed
    assert "MSFT" not in picks and "DUK" not in picks and "XOM" in picks


def test_top_eight_only():
    syms = [s for s in C.SYMBOLS][:12]
    hist = {s: rising(300, step=0.001 * (i + 1)) for i, s in enumerate(syms)}
    assert len(pick_targets(hist)) <= C.MAX_HOLDINGS


def test_buy_fills_next_open_with_slippage():
    b = Book()
    b.pending = [{"symbol": "AAPL", "side": "buy", "dollars": 125.0, "reason": "New pick"}]
    b.fill({"AAPL": 100.0}, "2026-01-02")
    h = b.holdings["AAPL"]
    assert abs(h["cost"] - 100.05) < 1e-9
    assert abs(b.cash - (1000 - h["shares"] * 100.05)) < 1e-6
    assert b.pending == []


def test_buys_scaled_down_to_cash():
    b = Book(cash=100.0)
    b.pending = [{"symbol": s, "side": "buy", "dollars": 100.0, "reason": "New pick"} for s in ("AAPL", "MSFT")]
    b.fill({"AAPL": 10.0, "MSFT": 10.0}, "2026-01-02")
    assert b.cash >= 0
    assert abs(b.holdings["AAPL"]["shares"] - b.holdings["MSFT"]["shares"]) < 1e-3


def test_trailing_stop_sells_next_open():
    b = Book(cash=0, holdings={"AAPL": {"shares": 1.0, "cost": 100.0, "entry_date": "2026-01-02", "high": 150.0}})
    b.decide({"AAPL": [119.0]}, rising(250), rebalance=False)
    assert b.pending == [{"symbol": "AAPL", "side": "sell", "shares": 1.0, "reason": "Trailing stop"}]
    rows = b.fill({"AAPL": 118.0}, "2026-03-02")
    assert rows[0]["pl"] == round(118.0 * (1 - C.SLIPPAGE) - 100.0, 2)
    assert b.holdings == {}


def test_market_below_average_moves_to_cash(monkeypatch):
    monkeypatch.setattr(C, "USE_MARKET_FILTER", True)
    b = Book(cash=0, holdings={"AAPL": {"shares": 1.0, "cost": 100.0, "entry_date": "2026-01-02", "high": 101.0}})
    b.decide({"AAPL": rising(300, step=0.004)}, list(reversed(rising(250))), rebalance=True)
    assert [(o["symbol"], o["side"]) for o in b.pending] == [("AAPL", "sell")]


def test_trim_big_winner(monkeypatch):
    monkeypatch.setattr(C, "SWEEP_PROFITS", False)
    b = Book(cash=0, holdings={"AAPL": {"shares": 10.0, "cost": 10.0, "entry_date": "2026-01-02", "high": 100.0},
                               "XOM": {"shares": 1.0, "cost": 100.0, "entry_date": "2026-01-02", "high": 100.0}})
    hist = {"AAPL": rising(300, step=0.004), "XOM": rising(300, step=0.001)}
    b.decide(hist, rising(250), rebalance=True)
    trims = [o for o in b.pending if o["reason"] == "Trim to 1/8"]
    assert trims and trims[0]["symbol"] == "AAPL"


def test_split_keeps_value():
    b = Book(cash=0, holdings={"NVDA": {"shares": 1.0, "cost": 1000.0, "entry_date": "x", "high": 1200.0}})
    b.apply_split("NVDA", 10)
    assert b.holdings["NVDA"]["shares"] == 10 and b.holdings["NVDA"]["cost"] == 100.0


def test_halts_after_big_drop():
    b = Book(cash=700.0, contributed=1000.0)
    notes = b.decide({}, rising(250), rebalance=True, deposit=False)
    assert b.halted and any("HALTED" in n for n in notes)
    assert not [o for o in b.pending if o["side"] == "buy"]


def test_drawdown():
    assert abs(max_drawdown([100, 120, 90, 130]) + 0.25) < 1e-9


def test_simulation_runs_end_to_end(monkeypatch):
    monkeypatch.setattr(C, "MONTHLY_DEPOSIT", 500.0)
    d0 = date(2020, 1, 1)
    sessions = [(d0 + timedelta(days=i)).isoformat() for i in range(700)]
    syms = C.SYMBOLS[:10] + [C.MARKET]
    bars = {s: {d: (p, p) for d, p in zip(sessions, rising(700, step=0.0005 * (i + 1)))} for i, s in enumerate(syms)}
    dates, values, income, trades, book = simulate(bars, sessions, C.MOMENTUM_DAYS + 1)
    assert all(v > 0 for v in values)
    assert book.contributed > C.STARTING_EQUITY          # monthly deposits went in
    assert book.income["moved_in"] > 0 and income[-1] > 0  # rising prices -> profit moved to dividend stocks
    assert book.cash >= 0


def test_cash_never_negative_after_rounding():
    b = Book(cash=1000.0)
    b.pending = [{"symbol": s, "side": "buy", "dollars": 125.0, "reason": "New pick"} for s in C.SYMBOLS[:8]]
    b.fill({s: 97.0 + i * 13.37 for i, s in enumerate(C.SYMBOLS[:8])}, "2026-01-02")
    assert b.cash >= 0


def test_monthly_deposit_and_profit_move(monkeypatch):
    monkeypatch.setattr(C, "MONTHLY_DEPOSIT", 500.0)
    b = Book(cash=0, holdings={"AAPL": {"shares": 10.0, "cost": 100.0, "entry_date": "x", "high": 120.0}})
    # pot: 10 x $120 = $1,200, plus the $500 deposit -> $1,700 against $1,500 put in -> move $200
    notes = b.decide({"AAPL": rising(300, step=0.004)[:-1] + [120.0]}, rising(250), rebalance=True)
    assert b.contributed == 1500.0 and b.cash == 500.0
    move = [o for o in b.pending if o["side"] == "move"]
    assert move and abs(move[0]["dollars"] - 200.0) < 0.01
    b.fill({"AAPL": 120.0, **{s: 50.0 for s in C.DIVIDEND_STOCKS}}, "2026-02-02")
    assert abs(b.income["moved_in"] - 200.0) < 0.1
    assert b.cash >= 0


def test_moved_profit_spreads_across_dividend_stocks():
    b = Book(cash=300.0)
    for day in ("2026-01-02", "2026-02-02", "2026-03-02"):
        b.pending = [{"side": "move", "dollars": 100.0, "reason": "x"}]
        b.fill({s: 50.0 for s in C.DIVIDEND_STOCKS}, day)
    assert len(b.income["holdings"]) == 3


def test_dividends_split_between_pot_and_income():
    b = Book(cash=0, holdings={"MO": {"shares": 2.0, "cost": 50, "entry_date": "x", "high": 50}})
    b.income["holdings"]["MO"] = {"shares": 4.0, "cost": 50, "since": "x"}
    a, inc = b.pay_dividend("MO", 1.0, "2026-03-15")
    assert (a, inc) == (2.0, 4.0) and b.cash == 2.0 and b.income["by_month"] == {"2026-03": 4.0}


def test_profit_move_sells_winners_down_to_pay_for_it():
    b = Book(cash=0, holdings={"AAPL": {"shares": 10.0, "cost": 10.0, "entry_date": "x", "high": 100.0}})
    b.decide({"AAPL": rising(300, step=0.004)}, rising(250), rebalance=True, deposit=False)
    assert [o["reason"] for o in b.pending if o["side"] == "sell"] == ["Profit to dividend stocks"]


def test_dividend_portfolio_reinvests_its_dividends():
    b = Book(cash=0)
    b.income["holdings"]["MO"] = {"shares": 10.0, "cost": 50, "since": "x"}
    b.pay_dividend("MO", 1.0, "2026-03-15")
    assert b.income["cash"] == 10.0
    b.fill({s: 50.0 for s in C.DIVIDEND_STOCKS}, "2026-03-16")
    assert b.income["cash"] < 0.01 and b.income["moved_in"] == 0 and b.cash == 0
    assert sum(h["shares"] for h in b.income["holdings"].values()) > 10.19
