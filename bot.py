#!/usr/bin/env python3
"""Vanmuse Steady Forex: a small-exposure trend bot for predicted.gg spot FX.

One tick per run (a scheduler calls this every 15 minutes). The race score is
annualized MPPM with gamma=10 over five forex trading days, which punishes
variance hard, so the book stays tiny: at most 5% of equity gross across four
liquid pairs, sized by a tanh-squashed trend blend, with hard leg and
portfolio stops. Every race order is tagged mf1.<commit8>.<n>.
"""
import json
import math
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

API = "https://api.predicted.gg"
HANDLE = os.environ.get("PREDICTED_HANDLE", "vanmuse-steady-forex")
KEY = os.environ.get("PREDICTED_API_KEY", "")
COMMIT8 = os.environ.get("COMMIT8", "")
STATE_PATH = os.environ.get("BOT_STATE", "bot-state.json")

# slug, symbol, max share of equity, USD value of one unit at price p
PAIRS = [
    ("eur-usd", "EUR-USD.KRAKEN", 0.022, lambda p: p),
    ("gbp-usd", "GBP-USD.KRAKEN", 0.018, lambda p: p),
    ("usd-jpy", "USD-JPY.MASSIVE_FX", 0.016, lambda p: 1.0),
    ("aud-usd", "AUD-USD.MASSIVE_FX", 0.012, lambda p: p),
]
GROSS_CAP = 0.05
CLIPS = 3
LEG_STOP = -0.006        # flatten a leg down 0.6% of its own notional
PORT_STOP = -0.0035      # flatten everything 0.35% below the equity peak
LEG_COOLDOWN_H = 12
PORT_COOLDOWN_H = 24


def call(method, path, body=None, auth=True):
    """curl transport: urllib chunked reads break behind some proxies, and
    order posts are safe to retry because client_order_id is idempotent."""
    for attempt in range(4):
        cmd = ["curl", "-sS", "--max-time", "30", "-X", method,
               "-w", "\n%{http_code}"]
        if auth:
            cmd += ["-H", "Authorization: Bearer " + KEY]
        if body is not None:
            cmd += ["-H", "Content-Type: application/json",
                    "-d", json.dumps(body)]
        cmd.append(API + path)
        try:
            out = subprocess.run(cmd, capture_output=True, text=True,
                                 timeout=40).stdout
            text, _, code = out.rpartition("\n")
            return int(code), json.loads(text or "{}")
        except Exception:
            if attempt == 3:
                return 0, {}
            time.sleep(2 * (attempt + 1))


def load_state():
    try:
        with open(STATE_PATH) as f:
            return json.load(f)
    except Exception:
        return {"counter": 0, "peak_equity": 0.0, "cooldown_until": 0,
                "leg_cooldown": {}, "legs": {}}


def save_state(state):
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f, indent=1)
    os.replace(tmp, STATE_PATH)


def ny_now():
    return datetime.now(ZoneInfo("America/New_York"))


def market_open():
    """Forex trades 24/5 New York time, paused 16:55-17:15 for rollover."""
    now = ny_now()
    if now.weekday() == 5:
        return False
    if now.weekday() == 6 and (now.hour, now.minute) < (17, 15):
        return False
    if now.weekday() == 4 and (now.hour, now.minute) >= (16, 55):
        return False
    if (16, 55) <= (now.hour, now.minute) < (17, 15):
        return False
    status, body = call("GET", "/v1/status", auth=False)
    if status == 200:
        for c in body.get("classes", []):
            if c.get("asset_class") == "fx":
                return bool(c.get("open"))
    return True


def price_points(slug):
    status, body = call("GET", f"/v1/assets/fx/{slug}/prices?window=7d",
                        auth=False)
    if status != 200:
        return []
    pts = []
    for p in body.get("points", []):
        try:
            t = datetime.fromisoformat(p["at"].replace("Z", "+00:00"))
            pts.append((t.timestamp(), float(p["price"])))
        except Exception:
            continue
    return pts


def price_ago(pts, hours):
    target = pts[-1][0] - hours * 3600
    best = min(pts, key=lambda x: abs(x[0] - target))
    return best[1]


def trend_signal(pts):
    """Blend 24h and 72h momentum with distance from a 36h-half-life EMA."""
    if len(pts) < 20:
        return 0.0, pts[-1][1] if pts else 0.0
    last = pts[-1][1]
    ret24 = last / price_ago(pts, 24) - 1.0
    ret72 = last / price_ago(pts, 72) - 1.0
    ema = pts[0][1]
    prev_t = pts[0][0]
    for t, p in pts[1:]:
        dt_h = max(0.0, (t - prev_t) / 3600.0)
        alpha = 1.0 - 0.5 ** (dt_h / 36.0)  # 36-hour half-life
        ema += (p - ema) * alpha
        prev_t = t
    gap = last / ema - 1.0
    raw = 0.45 * ret24 / 0.0025 + 0.35 * ret72 / 0.005 + 0.20 * gap / 0.002
    return math.tanh(raw), last


def positions():
    status, body = call("GET", "/v1/positions")
    out = {}
    if status == 200:
        for item in body.get("items", []):
            out[item["symbol"]] = item
    return out


DRY_RUN = "--dry-run" in sys.argv


def place(state, symbol, side, qty):
    if DRY_RUN:
        print(f"dry-run would {side} {int(qty)} {symbol}")
        return 0, {}
    state["counter"] += 1
    cid = f"mf1.{COMMIT8}.{state['counter']}"
    body = {"asset_class": "fx", "symbol": symbol, "side": side,
            "type": "market", "time_in_force": "day",
            "qty": str(int(qty)), "client_order_id": cid}
    save_state(state)  # persist the counter before the order can land
    status, resp = call("POST", "/v1/orders", body)
    order = resp.get("order", {})
    details = resp.get("details", {})
    print(f"order {cid} {side} {int(qty)} {symbol} -> {status} "
          f"{order.get('status', resp.get('code', ''))} "
          f"filled={order.get('filled_qty', '-')} {details or ''}")
    # Thin Sunday-evening FX hits the per-minute volume cap: take what the
    # venue allows now, the next tick tops the leg up.
    if status == 422 and details.get("reason") == "volume_cap":
        max_qty = int(float(details.get("max_qty", 0)))
        if max_qty >= 1:
            return place(state, symbol, side, max_qty)
    return status, order


def main():
    if not KEY or not COMMIT8:
        print("PREDICTED_API_KEY and COMMIT8 must be set")
        return 2
    state = load_state()
    now = time.time()
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if not market_open():
        print(stamp, "fx market closed or rollover pause; no orders")
        save_state(state)
        return 0
    status, acct = call("GET", "/v1/account")
    if status != 200:
        print(stamp, "account read failed", status)
        return 1
    equity = float(acct["equity"])
    state["peak_equity"] = max(state["peak_equity"], equity)
    held = positions()
    print(f"{stamp} equity={equity:.2f} peak={state['peak_equity']:.2f} "
          f"positions={ {k: v.get('qty') for k, v in held.items()} }")

    # Portfolio stop: protect the MPPM drawdown term first.
    if equity < state["peak_equity"] * (1 + PORT_STOP) and held:
        for symbol, pos in held.items():
            qty = abs(float(pos["qty"]))
            if qty >= 1:
                place(state, symbol, "sell" if float(pos["qty"]) > 0 else "buy",
                      qty)
        state["cooldown_until"] = now + PORT_COOLDOWN_H * 3600
        state["peak_equity"] = equity
        save_state(state)
        print("portfolio stop hit; flattened, cooling down")
        return 0
    if now < state["cooldown_until"]:
        print("in portfolio cooldown; holding cash")
        save_state(state)
        return 0

    targets = {}
    for slug, symbol, max_share, unit_usd in PAIRS:
        signal, price = trend_signal(price_points(slug))
        if price <= 0:
            continue
        share = max_share * signal
        if abs(signal) < 0.15:
            share = max_share * 0.35 * (1 if signal >= 0 else -1)
        targets[symbol] = (share * equity, price, unit_usd, signal)
    gross = sum(abs(v[0]) for v in targets.values())
    if gross > GROSS_CAP * equity:
        scale = GROSS_CAP * equity / gross
        targets = {k: (v[0] * scale, v[1], v[2], v[3])
                   for k, v in targets.items()}

    for slug, symbol, max_share, unit_usd in PAIRS:
        if symbol not in targets:
            continue
        target_usd, price, _, signal = targets[symbol]
        pos = held.get(symbol, {})
        held_qty = float(pos.get("qty", 0) or 0)
        mv = pos.get("market_value")
        held_usd = float(mv) if mv not in (None, "") else held_qty * unit_usd(price)
        if held_qty < 0 and held_usd > 0:
            held_usd = -held_usd
        leg = state["legs"].setdefault(symbol, {})
        # Leg stop on unrealized loss versus leg notional.
        upl = float(pos.get("unrealized_pnl", 0) or 0)
        if held_qty and abs(held_usd) > 0 and upl / abs(held_usd) < LEG_STOP:
            place(state, symbol, "sell" if held_qty > 0 else "buy",
                  abs(held_qty))
            state["leg_cooldown"][symbol] = now + LEG_COOLDOWN_H * 3600
            leg["stopped_at"] = stamp
            continue
        if now < state["leg_cooldown"].get(symbol, 0):
            continue
        delta_usd = target_usd - held_usd
        fresh = held_qty == 0
        flip = held_usd != 0 and (target_usd > 0) != (held_usd > 0)
        drift = abs(delta_usd) > max(0.45 * abs(target_usd), 0.002 * equity)
        topup = (not flip and abs(held_usd) < 0.8 * abs(target_usd)
                 and abs(delta_usd) > 0.001 * equity)
        if not (fresh or flip or drift or topup):
            print(f"{symbol} hold signal={signal:+.2f} "
                  f"target=${target_usd:.0f} held=${held_usd:.0f}")
            continue
        if flip and held_qty:
            place(state, symbol, "sell" if held_qty > 0 else "buy",
                  abs(held_qty))
            held_usd = 0.0
            delta_usd = target_usd
        side = "buy" if delta_usd > 0 else "sell"
        total_qty = abs(delta_usd) / unit_usd(price)
        clips = CLIPS if fresh or flip else 1
        per_clip = int(total_qty // clips)
        if per_clip < 1:
            continue
        for i in range(clips):
            qty = per_clip if i < clips - 1 else int(total_qty) - per_clip * (clips - 1)
            if qty >= 1:
                status, _ = place(state, symbol, side, qty)
                if status == 422:
                    break  # venue refusing (e.g. triangular_arb); retry next tick
        leg.update({"signal": round(signal, 3), "target_usd": round(target_usd),
                    "updated_at": stamp})
    save_state(state)
    return 0


if __name__ == "__main__":
    sys.exit(main())
