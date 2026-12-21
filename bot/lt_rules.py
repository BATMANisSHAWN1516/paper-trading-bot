"""Long-term trader rules and its pretend ledger. No network calls, so the live bot, the backtest
and the tests all run exactly the same logic.

Timing is honest: decisions use a day's closing prices, and the trades fill at the NEXT day's open.
"""
import math

from bot import lt_config as C


def r2(x):
    return round(x + 1e-9, 2)


def sma(closes, n):
    if len(closes) < n:
        return None
    return sum(closes[-n:]) / n


def momentum(closes, lookback=C.MOMENTUM_DAYS, skip=C.MOMENTUM_SKIP):
    """Gain from a year ago to a month ago."""
    if len(closes) < lookback + 1:
        return None
    start, end = closes[-lookback - 1], closes[-skip - 1]
    return end / start - 1 if start > 0 else None


def market_ok(market_closes):
    avg = sma(market_closes, C.TREND_DAYS)
    return avg is not None and market_closes[-1] > avg


def pick_targets(history, sectors=C.SECTOR):
    """history: symbol -> list of closes up to today (oldest first).
    Returns up to MAX_HOLDINGS symbols, strongest first, at most MAX_PER_SECTOR per sector."""
    ranked = []
    for sym, closes in history.items():
        if sym not in sectors or not closes:
            continue
        avg, mom = sma(closes, C.TREND_DAYS), momentum(closes)
        if avg is None or mom is None or mom <= 0 or closes[-1] <= avg:
            continue
        ranked.append((mom, sym))
    ranked.sort(reverse=True)
    picked, per_sector = [], {}
    for _, sym in ranked:
        sec = sectors[sym]
        if per_sector.get(sec, 0) >= C.MAX_PER_SECTOR:
            continue
        picked.append(sym)
        per_sector[sec] = per_sector.get(sec, 0) + 1
        if len(picked) == C.MAX_HOLDINGS:
            break
    return picked


class Book:
    """The pretend account: cash, holdings and orders waiting for the next open."""

    def __init__(self, cash=C.STARTING_EQUITY, holdings=None, pending=None, dividends=0.0, halted=False):
        self.cash = cash
        self.holdings = holdings or {}   # sym -> {shares, cost (avg price), entry_date, high}
        self.pending = pending or []     # [{symbol, side, shares|dollars, reason}]
        self.dividends = dividends
        self.halted = halted

    def to_dict(self):
        return {"cash": round(self.cash, 4), "holdings": self.holdings, "pending": self.pending,
                "dividends": round(self.dividends, 4), "halted": self.halted}

    @classmethod
    def from_dict(cls, d):
        return cls(d.get("cash", C.STARTING_EQUITY), d.get("holdings"), d.get("pending"),
                   d.get("dividends", 0.0), d.get("halted", False))

    def equity(self, prices):
        return self.cash + sum(h["shares"] * prices.get(s, h["cost"]) for s, h in self.holdings.items())

    def fill(self, opens, day):
        """Fill waiting orders at today's open. Sells first, then buys with whatever cash there is.
        Returns closed-trade rows for the log."""
        closed = []
        sells = [o for o in self.pending if o["side"] == "sell"]
        buys = [o for o in self.pending if o["side"] == "buy"]
        keep = []
        for o in sells:
            sym, h = o["symbol"], self.holdings.get(o["symbol"])
            if not h:
                continue
            if sym not in opens:
                keep.append(o)  # no price today, try again tomorrow
                continue
            px = opens[sym] * (1 - C.SLIPPAGE)
            shares = min(o["shares"], h["shares"])
            self.cash += shares * px
            closed.append({"date": day, "symbol": sym, "shares": round(shares, 4), "entry": r2(h["cost"]),
                           "exit": r2(px), "pl": r2((px - h["cost"]) * shares),
                           "pct": round((px / h["cost"] - 1) * 100, 2), "held_since": h["entry_date"],
                           "exit_reason": o["reason"]})
            h["shares"] = round(h["shares"] - shares, 6)
            if h["shares"] <= 1e-6:
                self.holdings.pop(sym)
        want = sum(o["dollars"] for o in buys if o["symbol"] in opens)
        scale = min(1.0, self.cash / want) if want > 0 else 0
        for o in buys:
            sym = o["symbol"]
            if sym not in opens:
                continue  # skip; next rebalance will try again
            dollars = o["dollars"] * scale
            px = opens[sym] * (1 + C.SLIPPAGE)
            shares = math.floor(dollars / px * 10000) / 10000  # round down so cash never goes below zero
            if shares <= 0:
                continue
            self.cash -= shares * px
            h = self.holdings.get(sym)
            if h:
                total = h["shares"] + shares
                h["cost"] = (h["cost"] * h["shares"] + px * shares) / total
                h["shares"] = total
            else:
                self.holdings[sym] = {"shares": shares, "cost": px, "entry_date": day, "high": opens[sym]}
        self.pending = keep
        return closed

    def decide(self, history, market_closes, rebalance):
        """Look at today's closes and queue orders for the next open. Returns notes on what it decided."""
        notes = []
        prices = {s: c[-1] for s, c in history.items() if c}
        selling = set()
        for sym, h in self.holdings.items():
            px = prices.get(sym)
            if px is None:
                continue
            h["high"] = max(h["high"], px)
            if px <= h["high"] * (1 - C.TRAILING_STOP):
                self.pending.append({"symbol": sym, "side": "sell", "shares": h["shares"], "reason": "Trailing stop"})
                selling.add(sym)
                notes.append(f"{sym}: closed {(px / h['high'] - 1) * 100:.1f}% under its best, selling at the open")

        equity = self.equity(prices)
        if not self.halted and equity <= C.STARTING_EQUITY * (1 - C.DRAWDOWN_HALT):
            self.halted = True
            notes.append("HALTED: pot is 25% below its start. Set halted to false in state/longterm.json to restart.")

        if not rebalance:
            return notes
        if C.USE_MARKET_FILTER and not market_ok(market_closes):
            targets, why = [], "Market below its 200-day average"
            notes.append("Monthly check: market is below its 200-day average, moving to cash")
        else:
            targets, why = pick_targets(history), "Dropped out of the top 8"
            notes.append(f"Monthly check: top picks {', '.join(targets) or 'none'}")
        for sym, h in self.holdings.items():
            if sym in selling:
                continue
            if sym not in targets:
                self.pending.append({"symbol": sym, "side": "sell", "shares": h["shares"], "reason": why})
                selling.add(sym)
        if self.halted:
            return notes
        slot = equity / C.MAX_HOLDINGS
        for sym in targets:
            h = self.holdings.get(sym)
            if sym in selling:
                continue
            if h is None:
                self.pending.append({"symbol": sym, "side": "buy", "dollars": round(slot, 2), "reason": "New pick"})
            elif h["shares"] * prices[sym] > C.MAX_WEIGHT * equity:
                extra = h["shares"] - slot / prices[sym]
                self.pending.append({"symbol": sym, "side": "sell", "shares": round(extra, 4), "reason": "Trim to 1/8"})
        return notes

    def apply_split(self, sym, ratio):
        """ratio = new shares per old share (2.0 for a 2-for-1 split)."""
        h = self.holdings.get(sym)
        if h and ratio > 0:
            h["shares"] = round(h["shares"] * ratio, 6)
            h["cost"] /= ratio
            h["high"] /= ratio


def max_drawdown(values):
    peak, worst = values[0], 0.0
    for v in values:
        peak = max(peak, v)
        worst = min(worst, v / peak - 1)
    return worst
