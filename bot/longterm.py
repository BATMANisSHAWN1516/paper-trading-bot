"""One daily pass of the long-term practice trader. GitHub Actions runs it after the market closes.

PRACTICE ONLY: this bot never sends an order to Alpaca, not even a paper one. It only reads prices and
keeps its own pretend ledger in state/longterm.json, so it can't touch the day trader's positions.
"""
import csv
import json
import os
from datetime import date, timedelta
from pathlib import Path

from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.historical.corporate_actions import CorporateActionsClient
from alpaca.data.requests import CorporateActionsRequest

from bot import lt_config as C
from bot.lt_data import daily_bars, now_et
from bot.lt_rules import Book, r2

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state" / "longterm.json"
LOGS = ROOT / "logs" / "longterm"
TRADES = LOGS / "trades.csv"
EQUITY = LOGS / "equity.csv"
RUNLOG = LOGS / "runs.log"
SUMMARY = LOGS / "summary.md"
TRADE_FIELDS = ["date", "symbol", "shares", "entry", "exit", "pl", "pct", "held_since", "exit_reason"]


def log(msg, day=None):
    line = f"{day or now_et().date().isoformat()}  {msg}"
    print(line)
    LOGS.mkdir(parents=True, exist_ok=True)
    with RUNLOG.open("a") as f:
        f.write(line + "\n")


def append_csv(path, fields, row):
    new = not path.exists()
    with path.open("a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        if new:
            w.writeheader()
        w.writerow(row)


def corporate_actions(ca, symbols, start, end):
    """Splits (symbol, ex_date, ratio) and cash dividends (symbol, ex_date, pay_date, rate)."""
    res = ca.get_corporate_actions(CorporateActionsRequest(symbols=symbols, start=start, end=end))
    data = res.data if hasattr(res, "data") else {}
    splits, divs = [], []
    for kind in ("forward_splits", "reverse_splits"):
        for a in data.get(kind, []):
            splits.append((a.symbol, a.ex_date.isoformat(), a.new_rate / a.old_rate))
    for a in data.get("cash_dividends", []):
        pay = (a.payable_date or a.ex_date).isoformat()
        divs.append((a.symbol, a.ex_date.isoformat(), pay, float(a.rate)))
    return splits, divs


def write_summary(s, book, prices):
    eq = book.equity(prices)
    rows = list(csv.DictReader(TRADES.open())) if TRADES.exists() else []
    wins = [r for r in rows if float(r["pl"]) > 0]
    spy_now, spy_start = prices.get(C.MARKET), s.get("spy_start")
    spy_pct = (spy_now / spy_start - 1) * 100 if spy_now and spy_start else 0.0
    inc = book.income
    inc_value = book.income_value(prices)
    year = s["last_session"][:4]
    inc_year = sum(v for m, v in inc["by_month"].items() if m.startswith(year))
    month = s["last_session"][:7]
    moved_month = inc["moved_by_month"].get(month, 0.0)
    lines = [
        "# Long-term practice trader", "",
        f"Updated {now_et():%a %b %d, %Y %I:%M %p} ET, prices as of the close on {s['last_session']}. "
        "Pretend money only; no orders are sent anywhere.", "",
        f"- Started {s['started']} with ${C.STARTING_EQUITY:,.2f}" + (f", plus ${C.MONTHLY_DEPOSIT:,.0f} added each month" if C.MONTHLY_DEPOSIT else ""),
        f"- Money put in so far: ${book.contributed:,.2f}",
        f"- Trading pot now: **${eq:,.2f}**, of which cash ${book.cash:,.2f}",
        f"- Dividends paid to the trading pot: ${book.dividends:,.2f}",
        f"- Closed trades: {len(rows)}, winners: {len(wins)}",
        f"- Halted: {'yes' if book.halted else 'no'}", "",
        "## Dividend portfolio fed by profits", "",
        f"Each month, any profit above the money put in moves into the dividend stocks, and their dividends are reinvested there. "
        f"Goal: ${C.GOAL_PER_MONTH:,.0f} of profit a month.", "",
        f"- Profit moved in {month}: ${moved_month:,.2f} of the ${C.GOAL_PER_MONTH:,.0f} goal",
        f"- Profit moved in so far: ${inc['moved_in']:,.2f}, worth ${inc_value:,.2f} now",
        f"- Dividends earned and reinvested: ${inc['paid']:,.2f} in total, ${inc_year:,.2f} in {year}",
        f"- Trading pot plus dividend portfolio: ${eq + inc_value:,.2f} "
        f"({(eq + inc_value) / book.contributed * 100 - 100:+.2f}% on the money put in)",
        f"- Just holding SPY since {s['started']}: {spy_pct:+.2f}%",
        "", "## Holdings", "",
    ]
    if book.holdings:
        lines += ["| Stock | Sector | Shares | Cost | Price | Gain | Value |", "| --- | --- | --- | --- | --- | --- | --- |"]
        for sym, h in sorted(book.holdings.items()):
            px = prices.get(sym, h["cost"])
            lines.append(f"| {sym} | {C.SECTOR.get(sym, '')} | {h['shares']:.4f} | ${h['cost']:,.2f} | ${px:,.2f} | "
                         f"{(px / h['cost'] - 1) * 100:+.1f}% | ${h['shares'] * px:,.2f} |")
    else:
        lines.append("All cash.")
    if inc["holdings"]:
        lines += ["", "## Dividend portfolio holdings", "", "| Stock | Shares | Cost | Price | Value |", "| --- | --- | --- | --- | --- |"]
        for sym, h in sorted(inc["holdings"].items()):
            px = prices.get(sym, h["cost"])
            lines.append(f"| {sym} | {h['shares']:.4f} | ${h['cost']:,.2f} | ${px:,.2f} | ${h['shares'] * px:,.2f} |")
    if book.pending:
        lines += ["", "## Waiting for the next open", ""]
        for o in book.pending:
            if o["side"] == "move":
                lines.append(f"- Move ${o['dollars']:,.2f} of profit into the dividend portfolio")
                continue
            amt = f"${o['dollars']:,.2f}" if o["side"] == "buy" else f"{o['shares']:.4f} shares"
            lines.append(f"- {o['side'].title()} {o['symbol']} ({amt}): {o['reason']}")
    SUMMARY.write_text("\n".join(lines) + "\n")


def run():
    key, secret = os.environ["ALPACA_API_KEY"], os.environ["ALPACA_SECRET_KEY"]
    data = StockHistoricalDataClient(key, secret)
    ca = CorporateActionsClient(key, secret)
    s = json.loads(STATE.read_text()) if STATE.exists() else {}
    book = Book.from_dict(s.get("book", {}))
    owed = s.get("owed_dividends", [])
    last = s.get("last_session")

    now = now_et()
    symbols = C.SYMBOLS + [C.MARKET]
    bars = daily_bars(data, symbols, now - timedelta(days=500))
    sessions = sorted(bars.get(C.MARKET, {}))
    # Only use finished days: today's bar counts once the market has closed (4:15 PM ET for safety).
    today = now.date().isoformat()
    if sessions and sessions[-1] == today and (now.hour, now.minute) < (16, 15):
        sessions.pop()
    new = [d for d in sessions if last is None or d > last]
    if last is None:
        new = new[-1:]  # first ever run: start from the latest close
    if not new:
        print("No new trading day since the last run.")
        return

    splits, divs = ([], []) if last is None else corporate_actions(
        ca, C.SYMBOLS, date.fromisoformat(last) + timedelta(days=1), date.fromisoformat(new[-1]))
    for day in new:
        hist = {sym: [bars[sym][d][1] for d in sessions if d <= day and d in bars.get(sym, {})] for sym in symbols}
        opens = {sym: bars[sym][day][0] for sym in symbols if day in bars.get(sym, {})}
        prices = {sym: c[-1] for sym, c in hist.items() if c}
        prev = max((d for d in sessions if d < day), default=None)

        if last is not None:  # the first day only sets the starting picks
            for sym, ex, ratio in splits:
                if ex == day and (sym in book.holdings or sym in book.income["holdings"]):
                    book.apply_split(sym, ratio)
                    log(f"{sym}: {ratio:g}-for-1 split, shares adjusted", day)
            for sym, ex, pay, rate in divs:
                st = book.holdings.get(sym, {}).get("shares", 0)
                si = book.income["holdings"].get(sym, {}).get("shares", 0)
                if ex == day and (st or si):  # owned before today's open
                    owed.append({"symbol": sym, "pay": pay, "rate": rate, "trading": st, "income": si})
            for d in [d for d in owed if d["pay"] <= day]:
                a, b = book.pay_dividend(d["symbol"], d["rate"], day, d.get("trading", 0), d.get("income", 0))
                owed.remove(d)
                if a:
                    log(f"{d['symbol']}: dividend ${a:.2f} paid to the trading pot", day)
                if b:
                    log(f"{d['symbol']}: dividend ${b:.2f} earned by the dividend portfolio, reinvesting at the next open", day)
            for row in book.fill(opens, day):
                append_csv(TRADES, TRADE_FIELDS, row)
                log(f"{row['symbol']}: sold {row['shares']} at ${row['exit']:.2f} ({row['exit_reason']}), "
                    f"profit ${row['pl']:+.2f}", day)
            for sym, shares, px in book.moved:
                log(f"{sym}: moved ${shares * px:.2f} of profit into the dividend portfolio ({shares} shares at ${px:.2f})", day)
            for sym, h in book.holdings.items():
                if h["entry_date"] == day:
                    log(f"{sym}: bought {h['shares']} at ${h['cost']:.2f}", day)

        rebalance = last is None or prev is None or day[:7] != prev[:7]
        # No deposit on the very first day: the $1,000 start covers it.
        for note in book.decide(hist, hist[C.MARKET], rebalance, deposit=last is not None):
            log(note, day)
        if last is None:
            s["started"], s["spy_start"] = day, prices[C.MARKET]
        last = day
        append_csv(EQUITY, ["date", "equity", "spy"], {"date": day, "equity": r2(book.equity(prices)),
                                                       "spy": prices.get(C.MARKET)})

    s.update({"book": book.to_dict(), "owed_dividends": owed, "last_session": last,
              "last_run": now.strftime("%Y-%m-%d %H:%M ET")})
    STATE.parent.mkdir(exist_ok=True)
    STATE.write_text(json.dumps(s, indent=2, sort_keys=True))
    write_summary(s, book, prices)


if __name__ == "__main__":
    try:
        run()
    except Exception as e:
        log(f"ERROR: {type(e).__name__}: {e}")
        raise
