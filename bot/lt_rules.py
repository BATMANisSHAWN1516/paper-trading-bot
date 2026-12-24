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

    def __init__(self, cash=C.STARTING_EQUITY, holdings=None, pending=None, dividends=0.0, halted=False,
                 income=None, contributed=None):
        self.cash = cash
        self.holdings = holdings or {}   # sym -> {shares, cost (avg price), entry_date, high}
        self.pending = pending or []     # [{symbol, side, shares|dollars, reason}]
        self.dividends = dividends       # dividends paid on the trading pot's own holdings (kept as cash)
        self.halted = halted
        # The dividend portfolio fed by trading profits: holdings, profit moved in (total and by month),
        # dividends earned (total and by month, reinvested at the next open) and cash waiting to reinvest.
        self.income = income or {}
        for k, v in {"holdings": {}, "moved_in": 0.0, "paid": 0.0, "by_month": {}, "moved_by_month": {}, "cash": 0.0}.items():
            self.income.setdefault(k, v)
        self.moved = []                  # dividend stocks bought with profit at the last fill
        self.contributed = contributed if contributed is not None else C.STARTING_EQUITY  # money put in

    def to_dict(self):
        return {"cash": round(self.cash, 4), "holdings": self.holdings, "pending": self.pending,
                "dividends": round(self.dividends, 4), "halted": self.halted, "income": self.income,
                "contributed": round(self.contributed, 2)}

    @classmethod
    def from_dict(cls, d):
        return cls(d.get("cash", C.STARTING_EQUITY), d.get("holdings"), d.get("pending"),
                   d.get("dividends", 0.0), d.get("halted", False), d.get("income"),
                   d.get("contributed", C.STARTING_EQUITY))

    def income_value(self, prices):
        return self.income["cash"] + sum(h["shares"] * prices.get(s, h["cost"]) for s, h in self.income["holdings"].items())

    def pay_dividend(self, sym, rate, day, shares_trading=None, shares_income=None):
        """Credit a cash dividend of `rate` per share. Share counts default to what is held now.
        Returns (to the trading pot, to dividend income)."""
        st = shares_trading if shares_trading is not None else self.holdings.get(sym, {}).get("shares", 0)
        si = shares_income if shares_income is not None else self.income["holdings"].get(sym, {}).get("shares", 0)
        a, b = st * rate, si * rate
        self.cash += a
        self.dividends += a
        self.income["paid"] += b
        self.income["cash"] += b
        if b:
            m = day[:7]
            self.income["by_month"][m] = round(self.income["by_month"].get(m, 0) + b, 4)
        return a, b

    def _buy_income_stock(self, dollars, opens, day, reinvest=False):
        """Put moved profit (or reinvested dividends) into the dividend stock the dividend portfolio holds least of."""
        hold = self.income["holdings"]
        choices = [s for s in C.DIVIDEND_STOCKS if s in opens]
        if not choices or dollars <= 0:
            return None
        sym = min(choices, key=lambda s: (hold.get(s, {}).get("shares", 0) * opens[s], C.DIVIDEND_STOCKS.index(s)))
        px = opens[sym] * (1 + C.SLIPPAGE)
        shares = math.floor(dollars / px * 10000) / 10000
        if shares <= 0:
            return None
        h = hold.setdefault(sym, {"shares": 0.0, "cost": px, "since": day})
        h["cost"] = (h["cost"] * h["shares"] + px * shares) / (h["shares"] + shares)
        h["shares"] = round(h["shares"] + shares, 6)
        if reinvest:
            self.income["cash"] -= shares * px
        else:
            self.cash -= shares * px
            self.income["moved_in"] += shares * px
            m = day[:7]
            self.income["moved_by_month"][m] = round(self.income["moved_by_month"].get(m, 0) + shares * px, 2)
        return sym, shares, px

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
        self.moved = []
        if self.income["cash"] >= 1:
            self._buy_income_stock(self.income["cash"], opens, day, reinvest=True)
        for o in [o for o in self.pending if o["side"] == "move"]:
            got = self._buy_income_stock(min(o["dollars"], self.cash), opens, day)
            if got:
                self.moved.append(got)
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

    def decide(self, history, market_closes, rebalance, deposit=True):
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

        if rebalance and deposit and C.MONTHLY_DEPOSIT > 0:
            self.cash += C.MONTHLY_DEPOSIT
            self.contributed += C.MONTHLY_DEPOSIT
            notes.append(f"Added the monthly ${C.MONTHLY_DEPOSIT:,.0f} deposit")
        equity = self.equity(prices)
        if not self.halted and equity <= self.contributed * (1 - C.DRAWDOWN_HALT):
            self.halted = True
            notes.append("HALTED: pot is 25% below the money put in. Set halted to false in state/longterm.json to restart.")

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
        move = equity - self.contributed if C.SWEEP_PROFITS else 0
        if move >= C.MIN_SWEEP:
            self.pending.append({"side": "move", "dollars": round(move, 2), "reason": "Profit to dividend stocks"})
            notes.append(f"Moving ${move:,.2f} of profit into the dividend portfolio at the open")
            equity -= move
        else:
            move = 0
        slot = equity / C.MAX_HOLDINGS
        for sym in targets:
            h = self.holdings.get(sym)
            if sym in selling:
                continue
            if h is None:
                self.pending.append({"symbol": sym, "side": "buy", "dollars": round(slot, 2), "reason": "New pick"})
                continue
            value = h["shares"] * prices[sym]
            # When profit is being moved out, sell each winner back down to its 1/8 share to pay for it.
            if value > C.MAX_WEIGHT * equity or (move and value > slot * 1.02):
                extra = math.floor((h["shares"] - slot / prices[sym]) * 10000) / 10000
                if extra > 0:
                    self.pending.append({"symbol": sym, "side": "sell", "shares": extra,
                                         "reason": "Profit to dividend stocks" if move else "Trim to 1/8"})
        return notes

    def apply_split(self, sym, ratio):
        """ratio = new shares per old share (2.0 for a 2-for-1 split)."""
        if ratio <= 0:
            return
        h = self.holdings.get(sym)
        if h:
            h["shares"] = round(h["shares"] * ratio, 6)
            h["cost"] /= ratio
            h["high"] /= ratio
        g = self.income["holdings"].get(sym)
        if g:
            g["shares"] = round(g["shares"] * ratio, 6)
            g["cost"] /= ratio


def max_drawdown(values):
    peak, worst = values[0], 0.0
    for v in values:
        peak = max(peak, v)
        worst = min(worst, v / peak - 1)
    return worst
