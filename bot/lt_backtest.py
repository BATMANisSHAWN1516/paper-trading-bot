"""Replay the long-term rules over past years with the same code the live bot uses.

Run: python -m bot.lt_backtest [start-date]   (needs ALPACA_API_KEY and ALPACA_SECRET_KEY)
Prices are adjusted for splits and dividends, so dividends count as if reinvested.
"""
import os
import sys
from datetime import datetime
from pathlib import Path

from alpaca.data.enums import Adjustment
from alpaca.data.historical import StockHistoricalDataClient

from bot import lt_config as C
from bot.lt_data import ET, daily_bars
from bot.lt_rules import Book, max_drawdown

OUT = Path(__file__).resolve().parent.parent / "logs" / "longterm" / "backtest.md"


def simulate(bars, sessions, start_index):
    """Returns (dates, equity values, closed trades, days invested)."""
    syms = [s for s in C.SYMBOLS if s in bars]
    closes = {s: [] for s in syms + [C.MARKET]}
    book, dates, values, trades, invested = Book(), [], [], [], 0
    for i, day in enumerate(sessions):
        for s in closes:
            if day in bars.get(s, {}):
                closes[s].append(bars[s][day][1])
        if i < start_index:
            continue
        opens = {s: bars[s][day][0] for s in closes if day in bars.get(s, {})}
        trades += book.fill(opens, day)
        prices = {s: c[-1] for s, c in closes.items() if c}
        rebalance = i == start_index or day[:7] != sessions[i - 1][:7]
        hist = {s: c for s, c in closes.items() if s != C.MARKET and day in bars.get(s, {})}
        book.decide(hist, closes[C.MARKET], rebalance)
        dates.append(day)
        values.append(book.equity(prices))
        invested += 1 if book.holdings else 0
    return dates, values, trades, invested


def buy_and_hold(bars, syms, dates):
    """Equal dollars in each symbol on the first day, never touched."""
    first = dates[0]
    syms = [s for s in syms if first in bars.get(s, {})]
    per = C.STARTING_EQUITY / len(syms)
    shares = {s: per / bars[s][first][1] for s in syms}
    last = {s: bars[s][first][1] for s in syms}
    out = []
    for d in dates:
        for s in syms:
            if d in bars[s]:
                last[s] = bars[s][d][1]
        out.append(sum(shares[s] * last[s] for s in syms))
    return out


def stats(dates, values):
    years = (datetime.fromisoformat(dates[-1]) - datetime.fromisoformat(dates[0])).days / 365.25
    total = values[-1] / values[0] - 1
    cagr = (values[-1] / values[0]) ** (1 / years) - 1 if years > 0 else 0
    return total, cagr, max_drawdown(values)


def yearly(dates, values):
    out, prev_year, prev_val = {}, dates[0][:4], values[0]
    for d, v, nxt in zip(dates, values, dates[1:] + [None]):
        if nxt is None or nxt[:4] != d[:4]:
            out[d[:4]] = v / prev_val - 1
            prev_val = v
    return out


def main(start="2016-01-01"):
    data = StockHistoricalDataClient(os.environ["ALPACA_API_KEY"], os.environ["ALPACA_SECRET_KEY"])
    bars = daily_bars(data, C.SYMBOLS + [C.MARKET], datetime.fromisoformat(start).replace(tzinfo=ET),
                      adjustment=Adjustment.ALL)
    sessions = sorted(bars[C.MARKET])
    warmup = C.MOMENTUM_DAYS + 1
    dates, values, trades, invested = simulate(bars, sessions, warmup)
    spy = buy_and_hold(bars, [C.MARKET], dates)
    ew = buy_and_hold(bars, C.SYMBOLS, dates)
    missing = [s for s in C.SYMBOLS if s not in bars]

    rows = [("Long-term trader", values), ("Just holding SPY", spy), (f"Holding all {len(C.SYMBOLS)} stocks, equal amounts", ew)]
    wins = [t for t in trades if t["pl"] > 0]
    lines = [
        "# Long-term trader backtest", "",
        f"From {dates[0]} to {dates[-1]}, starting with ${C.STARTING_EQUITY:,.0f}. Prices include dividends. "
        "Trades fill at the next day's open with 0.05% slippage.", "",
        "| | End value | Total | Per year | Worst drop |", "| --- | --- | --- | --- | --- |",
    ]
    for name, v in rows:
        total, cagr, dd = stats(dates, v)
        lines.append(f"| {name} | ${v[-1]:,.0f} | {total * 100:+.0f}% | {cagr * 100:+.1f}% | {dd * 100:.0f}% |")
    lines += ["", f"- Closed trades: {len(trades)}, winners: {len(wins)} ({len(wins) / max(len(trades), 1) * 100:.0f}%), "
              f"about {len(trades) / max(len(dates) / 252, 1):.0f} a year",
              f"- Holding stocks on {invested / len(dates) * 100:.0f}% of days",
              f"- Exits: " + ", ".join(f"{r} {sum(1 for t in trades if t['exit_reason'] == r)}"
                                       for r in sorted({t['exit_reason'] for t in trades})),
              "", "## By year", "", "| Year | Long-term trader | SPY |", "| --- | --- | --- |"]
    variants = ["", "## Other versions tried", "",
                "| Version | End value | Per year | Worst drop | Trades |", "| --- | --- | --- | --- | --- |"]
    saved = (C.TRAILING_STOP, C.USE_MARKET_FILTER)
    for name, trail, filt in [("Without the 20% trailing stop", 1.0, saved[1]),
                              ("With the market filter (cash when SPY is under its 200-day average)", saved[0], True),
                              ("With the market filter, without the trailing stop", 1.0, True)]:
        C.TRAILING_STOP, C.USE_MARKET_FILTER = trail, filt
        d2, v2, t2, _ = simulate(bars, sessions, warmup)
        _, cagr, dd = stats(d2, v2)
        variants.append(f"| {name} | ${v2[-1]:,.0f} | {cagr * 100:+.1f}% | {dd * 100:.0f}% | {len(t2)} |")
    C.TRAILING_STOP, C.USE_MARKET_FILTER = saved
    yl, ys = yearly(dates, values), yearly(dates, spy)
    for y in yl:
        lines.append(f"| {y} | {yl[y] * 100:+.1f}% | {ys[y] * 100:+.1f}% |")
    lines += variants
    lines += ["", "## Read this before trusting it", "",
              "- The stock list is today's big winners, picked with hindsight, so any strategy on it looks better "
              "than it would have in real time. Compare against the equal-amounts line above, which has the same bias.",
              "- Past results don't predict future ones."]
    if missing:
        lines.append(f"- No data for: {', '.join(missing)}")
    text = "\n".join(lines) + "\n"
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text)
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(text)


if __name__ == "__main__":
    main(*sys.argv[1:])
