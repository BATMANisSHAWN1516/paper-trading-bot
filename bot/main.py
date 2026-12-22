"""One pass of the practice trading bot. GitHub Actions runs this every 5 minutes in market hours.

PAPER TRADING ONLY: the trading client is created with paper=True and there is no switch to change it.
"""
import csv
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from alpaca.data.enums import DataFeed
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.historical.news import NewsClient
from alpaca.data.historical.screener import ScreenerClient
from alpaca.data.requests import (MarketMoversRequest, MostActivesRequest, NewsRequest,
                                  StockBarsRequest, StockSnapshotRequest)
from alpaca.data.timeframe import TimeFrame
from alpaca.trading.client import TradingClient
from alpaca.trading.enums import OrderClass, OrderSide, QueryOrderStatus, TimeInForce
from alpaca.trading.requests import (GetOrderByIdRequest, GetOrdersRequest, LimitOrderRequest,
                                     ReplaceOrderRequest, StopLossRequest, TakeProfitRequest)

from bot import config as C
from bot import rules

ET = ZoneInfo("America/New_York")
ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state" / "state.json"
TRADES = ROOT / "logs" / "trades.csv"
RUNLOG = ROOT / "logs" / "runs.log"
SUMMARY = ROOT / "logs" / "summary.md"
FEED = DataFeed.IEX  # free data plan


def log(msg):
    line = f"{datetime.now(ET):%Y-%m-%d %H:%M} ET  {msg}"
    print(line)
    RUNLOG.parent.mkdir(exist_ok=True)
    with RUNLOG.open("a") as f:
        f.write(line + "\n")


def load_state(today, week):
    s = json.loads(STATE.read_text()) if STATE.exists() else {}
    s.setdefault("open", {})
    s.setdefault("halted", False)
    if s.get("date") != today:
        s.update({"date": today, "trades_today": 0, "traded": [], "consecutive_losses": 0,
                  "candidates": {}, "start_of_day_equity": None})
    if s.get("week") != week:
        s.update({"week": week, "week_start_equity": None})
    return s


def save_state(s):
    STATE.parent.mkdir(exist_ok=True)
    STATE.write_text(json.dumps(s, indent=2, sort_keys=True))


def record_trade(row):
    new = not TRADES.exists()
    TRADES.parent.mkdir(exist_ok=True)
    with TRADES.open("a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["date", "symbol", "shares", "entry", "exit", "stop", "target", "pl", "r_multiple", "exit_reason"])
        if new:
            w.writeheader()
        w.writerow(row)


def practice_pot(today):
    """The bot trades a pretend $1,000 pot no matter what the Alpaca paper balance is.
    Pot = $1,000 + every closed trade's profit. Also returns today's closed profit."""
    rows = list(csv.DictReader(TRADES.open())) if TRADES.exists() else []
    total = sum(float(r["pl"]) for r in rows)
    today_pl = sum(float(r["pl"]) for r in rows if r["date"] == today)
    return C.STARTING_EQUITY + total, today_pl


def write_summary(equity):
    rows = list(csv.DictReader(TRADES.open())) if TRADES.exists() else []
    pls = [float(r["pl"]) for r in rows]
    wins = [p for p in pls if p > 0]
    losses = [p for p in pls if p <= 0]
    lines = [
        "# Practice account summary", "",
        f"Updated {datetime.now(ET):%a %b %d, %Y %I:%M %p} ET. Paper money only.", "",
        f"- Started with: ${C.STARTING_EQUITY:,.2f}",
        f"- Account value now: ${equity:,.2f} ({(equity / C.STARTING_EQUITY - 1) * 100:+.2f}%)",
        f"- Closed trades: {len(rows)}, winners: {len(wins)} ({(len(wins) / len(rows) * 100 if rows else 0):.0f}%)",
        f"- Average win: ${(sum(wins) / len(wins) if wins else 0):,.2f}, average loss: ${(sum(losses) / len(losses) if losses else 0):,.2f}",
        f"- Total profit: ${sum(pls):,.2f}",
    ]
    SUMMARY.write_text("\n".join(lines) + "\n")


def news_symbols(news_client, symbols, since):
    if not symbols:
        return set()
    res = news_client.get_news(NewsRequest(symbols=",".join(symbols), start=since, limit=50))
    data = res.data if hasattr(res, "data") else res
    items = data.get("news", []) if isinstance(data, dict) else data
    out = set()
    for n in items:
        syms = n.symbols if hasattr(n, "symbols") else n.get("symbols", [])
        out.update(syms or [])
    return out


def pick_candidates(data, screener, news_client, now):
    """Day's movers and most-active stocks plus the watchlist, kept only with a catalyst."""
    pool = list(C.WATCHLIST)
    try:
        movers = screener.get_market_movers(MarketMoversRequest(top=20))
        pool += [m.symbol for m in movers.gainers]
        actives = screener.get_most_actives(MostActivesRequest(top=20))
        pool += [a.symbol for a in actives.most_actives]
    except Exception as e:  # screener is optional
        log(f"screener unavailable: {e}")
    pool = list(dict.fromkeys(p for p in pool if p.isalpha() and p not in C.EXCLUDE))[:60]
    snaps = data.get_stock_snapshot(StockSnapshotRequest(symbol_or_symbols=pool, feed=FEED))
    try:
        newsy = news_symbols(news_client, pool, now - timedelta(hours=24))
    except Exception as e:
        log(f"news unavailable: {e}")
        newsy = set()
    picked = []
    for sym, sn in snaps.items():
        try:
            price = float(sn.latest_trade.price)
            prev = float(sn.previous_daily_bar.close)
            opn = float(sn.daily_bar.open)
            avg_vol = float(sn.previous_daily_bar.volume)
        except Exception:
            continue
        if not (C.MIN_PRICE <= price <= C.MAX_PRICE):
            continue
        # IEX volume is a slice of the market; scale the rule down to match (IEX is roughly 2-3% of volume).
        if avg_vol * 40 < C.MIN_AVG_VOLUME:
            continue
        gap = opn / prev - 1 if prev else None
        if gap is not None and gap < 0:  # long-only: skip gap-downs
            continue
        if rules.is_catalyst(gap, sym in newsy):
            picked.append((abs(gap or 0) + (0.02 if sym in newsy else 0), sym))
    picked.sort(reverse=True)
    return [s for _, s in picked[: C.MAX_CANDIDATES]]


def opening_range(data, symbols, day):
    start = datetime(day.year, day.month, day.day, 9, 30, tzinfo=ET)
    end = start + timedelta(minutes=15)
    bars = data.get_stock_bars(StockBarsRequest(symbol_or_symbols=symbols, timeframe=TimeFrame.Minute, start=start, end=end, feed=FEED))
    out = {}
    for sym in symbols:
        bs = bars.data.get(sym, [])
        if len(bs) >= 5:
            out[sym] = {"or_high": max(b.high for b in bs), "or_low": min(b.low for b in bs)}
    return out


def settle_closed(trading, s, held):
    """Log trades whose position is gone (stop, target or close-out filled)."""
    for sym in list(s["open"]):
        t = s["open"][sym]
        parent = trading.get_order_by_id(t["order_id"], filter=GetOrderByIdRequest(nested=True))
        if parent.filled_at is None:
            age = datetime.now(ET) - datetime.fromisoformat(t["opened"])
            if parent.status.value in ("canceled", "expired", "rejected") or age > timedelta(minutes=C.ENTRY_ORDER_TTL_MIN):
                if parent.status.value not in ("canceled", "expired", "rejected"):
                    trading.cancel_order_by_id(parent.id)
                log(f"{sym}: entry not filled, cancelled")
                s["open"].pop(sym)
                s["trades_today"] = max(0, s["trades_today"] - 1)
            continue
        if sym in held:
            t["entry"] = float(parent.filled_avg_price)
            t["shares"] = int(float(parent.filled_qty))
            continue
        exit_price = None
        for leg in parent.legs or []:
            if leg.filled_avg_price:
                exit_price = float(leg.filled_avg_price)
        if exit_price is None:  # closed by close-out
            sells = trading.get_orders(GetOrdersRequest(status=QueryOrderStatus.CLOSED, symbols=[sym], side=OrderSide.SELL,
                                                        after=datetime.now(ET) - timedelta(days=1)))
            filled = [o for o in sells if o.filled_avg_price]
            exit_price = float(filled[0].filled_avg_price) if filled else None
        if exit_price is None:
            log(f"{sym}: position gone but no exit fill found yet")
            continue
        entry = float(parent.filled_avg_price)
        shares = int(float(parent.filled_qty))
        pl = round((exit_price - entry) * shares, 2)
        risk = entry - t["orig_stop"]
        reason = "Stop" if exit_price <= t["stop"] * 1.002 else "Target" if exit_price >= t["target"] * 0.998 else "End of day"
        if t.get("breakeven") and reason == "Stop":
            reason = "Break-even stop"
        record_trade({"date": s["date"], "symbol": sym, "shares": shares, "entry": entry, "exit": exit_price,
                      "stop": t["orig_stop"], "target": t["target"], "pl": pl,
                      "r_multiple": round((exit_price - entry) / risk, 2) if risk > 0 else "", "exit_reason": reason})
        s["consecutive_losses"] = s["consecutive_losses"] + 1 if pl < 0 else 0
        log(f"{sym}: closed {shares} at ${exit_price:.2f} ({reason}), profit ${pl:+.2f}")
        s["open"].pop(sym)


def manage_stops(trading, data, s, held):
    for sym, t in s["open"].items():
        if sym not in held or t.get("breakeven"):
            continue
        price = float(held[sym].current_price)
        new_stop = rules.breakeven_stop(t["entry"], t["stop"], price)
        if new_stop is None:
            continue
        parent = trading.get_order_by_id(t["order_id"], filter=GetOrderByIdRequest(nested=True))
        for leg in parent.legs or []:
            if leg.stop_price is not None and leg.status.value in ("new", "accepted", "held", "pending_new"):
                trading.replace_order_by_id(leg.id, ReplaceOrderRequest(stop_price=new_stop))
                t["stop"], t["breakeven"] = new_stop, True
                log(f"{sym}: up 1x risk, stop raised to entry ${new_stop:.2f}")


def run():
    key, secret = os.environ["ALPACA_API_KEY"], os.environ["ALPACA_SECRET_KEY"]
    trading = TradingClient(key, secret, paper=True)  # never change to live
    data = StockHistoricalDataClient(key, secret)
    screener = ScreenerClient(key, secret)
    news_client = NewsClient(key, secret)

    clock = trading.get_clock()
    if not clock.is_open:
        print("Market closed, nothing to do.")
        return
    now = datetime.now(ET)
    hm = (now.hour, now.minute)
    iso = now.isocalendar()
    s = load_state(now.date().isoformat(), f"{iso[0]}-W{iso[1]}")
    s["last_run"] = now.strftime("%Y-%m-%d %H:%M ET")  # shows in the repo how often GitHub really ran the bot

    held = {p.symbol: p for p in trading.get_all_positions()}
    if not C.DAY_TRADING_ENABLED:
        if held:
            trading.close_all_positions(cancel_orders=True)
            log(f"Day trading stopped: sold what was left ({', '.join(held)}); the bot is now idle")
        s["open"] = {}
        save_state(s)
        print("Day trading is turned off (DAY_TRADING_ENABLED = False).")
        return
    # Safety net: a day trade must never be held overnight. If GitHub skipped the 3:50 PM run,
    # sell anything left over from an earlier day as soon as the bot runs again.
    for sym, t in s["open"].items():
        if sym in held and t["opened"][:10] < now.date().isoformat():
            trading.cancel_orders()
            trading.close_position(sym)
            log(f"{sym}: left over from {t['opened'][:10]} (missed close-out), sold now")
    held = {p.symbol: p for p in trading.get_all_positions()}
    settle_closed(trading, s, held)

    # Size and limit everything off the pretend $1,000 pot, not the paper account's balance.
    pot, closed_today = practice_pot(s["date"])
    open_pl = sum(float(held[x].unrealized_pl) for x in s["open"] if x in held)
    equity = pot + open_pl
    s["start_of_day_equity"] = s["start_of_day_equity"] or round(pot - closed_today, 2)
    s["week_start_equity"] = s["week_start_equity"] or s["start_of_day_equity"]

    if not rules.before(hm, C.CLOSE_OUT):
        if held or s["open"]:
            trading.close_all_positions(cancel_orders=True)
            log("3:50 PM close-out: sold everything still open")
        save_state(s)
        write_summary(equity)
        return

    manage_stops(trading, data, s, held)

    reason = rules.should_halt(equity, s["week_start_equity"])
    if reason and not s["halted"]:
        s["halted"], s["halt_reason"] = True, reason
        log(f"HALTED: {reason}. A person has to set halted to false in state/state.json to restart.")

    if rules.before(hm, C.OPENING_RANGE_END) or not rules.before(hm, C.LAST_ENTRY):
        save_state(s)
        write_summary(equity)
        return

    spy = data.get_stock_snapshot(StockSnapshotRequest(symbol_or_symbols="SPY", feed=FEED))["SPY"]
    spy_change = float(spy.latest_trade.price) / float(spy.previous_daily_bar.close) - 1
    blocked = rules.can_open_new(equity - s["start_of_day_equity"], s["start_of_day_equity"], s["trades_today"],
                                 len(s["open"]), s["consecutive_losses"], spy_change, s["halted"])
    if blocked:
        print(f"No new trades: {blocked}")
    else:
        if not s["candidates"]:
            syms = pick_candidates(data, screener, news_client, now)
            s["candidates"] = opening_range(data, syms, now.date()) if syms else {}
            log(f"candidates: {', '.join(s['candidates']) or 'none'}")
        todo = [c for c in s["candidates"] if c not in s["traded"] and c not in s["open"]]
        if todo:
            snaps = data.get_stock_snapshot(StockSnapshotRequest(symbol_or_symbols=todo, feed=FEED))
            for sym in todo:
                if rules.can_open_new(equity - s["start_of_day_equity"], s["start_of_day_equity"], s["trades_today"],
                                      len(s["open"]), s["consecutive_losses"], spy_change, s["halted"]):
                    break
                sn = snaps.get(sym)
                if not sn:
                    continue
                q = sn.latest_quote
                plan = rules.breakout_plan(sym, equity, s["candidates"][sym]["or_high"], s["candidates"][sym]["or_low"],
                                           float(sn.latest_trade.price), float(q.bid_price or 0), float(q.ask_price or 0))
                if isinstance(plan, str):
                    continue
                order = trading.submit_order(LimitOrderRequest(
                    symbol=sym, qty=plan.shares, side=OrderSide.BUY, time_in_force=TimeInForce.DAY,
                    limit_price=plan.limit, order_class=OrderClass.BRACKET,
                    take_profit=TakeProfitRequest(limit_price=plan.target),
                    stop_loss=StopLossRequest(stop_price=plan.stop),
                    client_order_id=f"bot-{s['date']}-{sym}"))
                s["open"][sym] = {"order_id": str(order.id), "entry": plan.limit, "stop": plan.stop, "orig_stop": plan.stop,
                                  "target": plan.target, "shares": plan.shares, "opened": now.isoformat(), "breakeven": False}
                s["traded"].append(sym)
                s["trades_today"] += 1
                log(f"{sym}: buy {plan.shares} up to ${plan.limit:.2f}, stop ${plan.stop:.2f}, target ${plan.target:.2f}")

    save_state(s)
    write_summary(equity)


if __name__ == "__main__":
    try:
        run()
    except Exception as e:
        log(f"ERROR: {type(e).__name__}: {e}")
        raise
