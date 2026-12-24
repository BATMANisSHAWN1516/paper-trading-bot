"""Replay the long-term rules over past years with the same code the live bot uses.

Run: python -m bot.lt_backtest [start-date]   (needs ALPACA_API_KEY and ALPACA_SECRET_KEY)
Uses split-adjusted prices plus the real cash dividends each stock paid, so dividend income is counted
the same way the live bot counts it. Includes the monthly deposit and the move of profit into dividend stocks.
"""
import os
import sys
from datetime import date, datetime
from pathlib import Path

from alpaca.data.enums import Adjustment
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.historical.corporate_actions import CorporateActionsClient
from alpaca.data.requests import CorporateActionsRequest

from bot import lt_config as C
from bot.lt_data import ET, daily_bars
from bot.lt_rules import Book, max_drawdown

OUT = Path(__file__).resolve().parent.parent / "logs" / "longterm" / "backtest.md"


def dividends_by_day(ca, symbols, start, end):
    """day -> [(symbol, dividend per share in today's split-adjusted shares)]."""
    res = ca.get_corporate_actions(CorporateActionsRequest(symbols=symbols, start=start, end=end))
    data = res.data if hasattr(res, "data") else {}
    splits = [(a.symbol, a.ex_date.isoformat(), a.new_rate / a.old_rate)
              for k in ("forward_splits", "reverse_splits") for a in data.get(k, [])]
    out = {}
    for a in data.get("cash_dividends", []):
        ex = a.ex_date.isoformat()
        factor = 1.0
        for sym, sx, ratio in splits:
            if sym == a.symbol and sx > ex:
                factor *= ratio
        out.setdefault(ex, []).append((a.symbol, float(a.rate) / factor))
    return out


def simulate(bars, sessions, start_index, divs=None, sweep=None):
    """Returns (dates, trading pot values, dividend portfolio values, closed trades, book)."""
    saved = C.SWEEP_PROFITS
    if sweep is not None:
        C.SWEEP_PROFITS = sweep
    try:
        syms = [s for s in C.SYMBOLS if s in bars]
        closes = {s: [] for s in syms + [C.MARKET]}
        book, dates, values, income_values, trades = Book(), [], [], [], []
        for i, day in enumerate(sessions):
            for s in closes:
                if day in bars.get(s, {}):
                    closes[s].append(bars[s][day][1])
            if i < start_index:
                continue
            for sym, rate in (divs or {}).get(day, []):
                book.pay_dividend(sym, rate, day)  # owned before today's open
            opens = {s: bars[s][day][0] for s in closes if day in bars.get(s, {})}
            trades += book.fill(opens, day)
            prices = {s: c[-1] for s, c in closes.items() if c}
            rebalance = i == start_index or day[:7] != sessions[i - 1][:7]
            hist = {s: c for s, c in closes.items() if s != C.MARKET and day in bars.get(s, {})}
            book.decide(hist, closes[C.MARKET], rebalance, deposit=i != start_index)
            dates.append(day)
            values.append(book.equity(prices))
            income_values.append(book.income_value(prices))
        return dates, values, income_values, trades, book
    finally:
        C.SWEEP_PROFITS = saved


def spy_with_deposits(spy_total_return, dates):
    """Put the same money into SPY on the same days (dividends reinvested)."""
    shares, out, put_in = 0.0, [], 0.0
    for i, d in enumerate(dates):
        px = spy_total_return.get(d, (None, None))[1]
        if px and (i == 0 or d[:7] != dates[i - 1][:7]):
            amt = C.STARTING_EQUITY if i == 0 else C.MONTHLY_DEPOSIT
            shares += amt / px
            put_in += amt
        out.append(shares * px if px else (out[-1] if out else 0))
    return out, put_in


def main(start="2016-01-01"):
    key, secret = os.environ["ALPACA_API_KEY"], os.environ["ALPACA_SECRET_KEY"]
    data, ca = StockHistoricalDataClient(key, secret), CorporateActionsClient(key, secret)
    t0 = datetime.fromisoformat(start).replace(tzinfo=ET)
    bars = daily_bars(data, C.SYMBOLS + [C.MARKET], t0, adjustment=Adjustment.SPLIT)
    spy_tr = daily_bars(data, [C.MARKET], t0, adjustment=Adjustment.ALL)[C.MARKET]
    sessions = sorted(bars[C.MARKET])
    divs = dividends_by_day(ca, C.SYMBOLS, date.fromisoformat(start), date.fromisoformat(sessions[-1]))
    first_div = min(divs) if divs else "none"
    warmup = C.MOMENTUM_DAYS + 1

    dates, pot, inc_vals, trades, book = simulate(bars, sessions, warmup, divs)
    _, pot_keep, _, _, _ = simulate(bars, sessions, warmup, divs, sweep=False)
    spy, put_in = spy_with_deposits(spy_tr, dates)
    inc = book.income
    total = pot[-1] + inc_vals[-1]
    years = (datetime.fromisoformat(dates[-1]) - datetime.fromisoformat(dates[0])).days / 365.25
    keep_rate = (pot_keep[-1] / put_in) ** (1 / years) - 1 if not C.MONTHLY_DEPOSIT else None
    wins = [t for t in trades if t["pl"] > 0]
    deposit_text = (f"adds ${C.MONTHLY_DEPOSIT:,.0f} every month, " if C.MONTHLY_DEPOSIT else "adds nothing after that, ")
    lines = [
        "# Long-term trader backtest", "",
        f"From {dates[0]} to {dates[-1]} ({years:.0f} years). Starts with ${C.STARTING_EQUITY:,.0f}, {deposit_text}"
        f"so ${put_in:,.0f} goes in. Each month, profit above the money put in moves into the 14 dividend stocks, "
        "and their dividends are reinvested there. Trades fill at the next day's open with 0.05% slippage.", "",
        "## Where the money ended up", "",
        "| | Value at the end |", "| --- | --- |",
        f"| Money put in | ${put_in:,.0f} |",
        f"| Trading pot | ${pot[-1]:,.0f} |",
        f"| Dividend portfolio (profit moved in: ${inc['moved_in']:,.0f}, dividends reinvested: ${inc['paid']:,.0f}) | ${inc_vals[-1]:,.0f} |",
        f"| **Total** | **${total:,.0f}** |",
        f"| Same money into SPY instead | ${spy[-1]:,.0f} |",
        f"| Same rules, keeping profits in the trading pot | ${pot_keep[-1]:,.0f} |",
        "", f"## Profit moved to dividends, against the ${C.GOAL_PER_MONTH:,.0f} a month goal", "",
        "| Year | Profit moved | Per month | Dividends earned |", "| --- | --- | --- | --- |",
    ]
    moved, earned = {}, {}
    for m, v in inc["moved_by_month"].items():
        moved[m[:4]] = moved.get(m[:4], 0) + v
    for m, v in inc["by_month"].items():
        earned[m[:4]] = earned.get(m[:4], 0) + v
    for y in sorted({d[:4] for d in dates}):
        lines.append(f"| {y} | ${moved.get(y, 0):,.0f} | ${moved.get(y, 0) / 12:,.0f} | ${earned.get(y, 0):,.0f} |")
    hit = sum(1 for v in inc["moved_by_month"].values() if v >= C.GOAL_PER_MONTH)
    lines += ["",
              f"- Months that moved ${C.GOAL_PER_MONTH:,.0f} or more: {hit} of {len({d[:7] for d in dates})}. Many months move "
              "nothing, because the pot first has to climb back above the money put in after a drop.",
              f"- Closed trades: {len(trades)}, winners: {len(wins)} ({len(wins) / max(len(trades), 1) * 100:.0f}%)",
              f"- Worst drop in the trading pot: {max_drawdown(pot) * 100:.0f}%",
              f"- Dividend data starts {first_div}."]
    if keep_rate:
        need = C.GOAL_PER_MONTH * 12 / keep_rate
        lines += [f"- These rules made about {keep_rate * 100:.1f}% a year when profits stayed in the pot. At that rate, "
                  f"an average of ${C.GOAL_PER_MONTH:,.0f} a month takes a trading pot of about **${need:,.0f}**, "
                  "and some years would still fall short or lose money."]
    lines += ["", "## Read this before trusting it", "",
              "- The stock list is today's big, successful companies, picked with hindsight, so this looks better "
              "than it would have in real time.",
              "- Past results don't predict future ones."]
    text = "\n".join(lines) + "\n"
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text)
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(text)


if __name__ == "__main__":
    main(*sys.argv[1:])
