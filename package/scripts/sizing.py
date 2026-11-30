#!/usr/bin/env python3
"""Deterministic sizing and book-cap arithmetic for the M15 PAM/sRMX bullet engine.

No market data and no orders: a Forward Template reads prices through the moomoo MCP and calls
this script for the arithmetic, because two runs of the same input must give the same numbers.
Every constant comes from cloud/state/inputs/pam_params.csv; the only defaults here are the keys
that file has not settled on yet (§2.1 R4's 1-share minimum, D2's symbol prefix).
"""

import argparse
import csv
import json
import math
import os
import sys
from decimal import (ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Context, Decimal,
                     InvalidOperation, localcontext)

DEFAULT_PARAMS = os.path.normpath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)),
                 "..", "cloud", "state", "inputs", "pam_params.csv")
)

# pam_params.csv is authored on the Mac and re-written as decisions land; the left-hand names are
# the current schema, the right-hand ones are what earlier revisions called them.
ALIASES = {
    "risk_per_trade_usd": ("risk_per_bullet",),
    "max_per_name_usd": ("per_ticker_notional_cap",),
    "atr_floor_pct": ("atr_clamp_threshold",),
    "max_book_notional_pct": ("max_open_notional_pct_nav",),
    "initial_funding": ("static_nav_basis",),
}

OPTIONAL_DEFAULTS = {
    "min_quantity": "1",
    "moomoo_symbol_prefix": "US.",
    "max_concurrent_entries": "",
    "entry_order_type": "market",
}


def load_params(path=DEFAULT_PARAMS):
    with open(path, newline="") as fh:
        rows = {row["parameter" if "parameter" in row else "key"]: row["value"]
                for row in csv.DictReader(fh)}
    for new, olds in ALIASES.items():
        if new not in rows:
            for old in olds:
                if old in rows:
                    rows[new] = rows[old]
                    break
    for key, default in OPTIONAL_DEFAULTS.items():
        rows.setdefault(key, default)
    try:
        import tuning_overlay
        tuning_overlay.apply(rows, path, as_text=True)
    except ImportError:
        pass
    return rows


def number(params, key):
    raw = params.get(key, "")
    if raw == "" or raw is None:
        return None
    return float(raw)


def normalize_ticker(symbol):
    symbol = str(symbol).strip().upper()
    for prefix in ("US.", "HK.", "SG.", "CN.", "MY.", "JP.", "AU."):
        if symbol.startswith(prefix):
            return symbol[len(prefix):]
    return symbol


def _decimal_input(value, name, *, positive=False):
    """Reject invalid inputs before arithmetic or JSON output (including NaN/Infinity)."""
    try:
        result = Decimal(str(value))
        valid = result.is_finite() and math.isfinite(float(result))
        valid = valid and (result > 0 if positive else result >= 0)
    except (InvalidOperation, ValueError, TypeError, OverflowError):
        valid = False
    if not valid:
        raise ValueError("%s must be finite and %s" %
                         (name, "positive" if positive else "nonnegative"))
    return result


# Measured on paper book 5830214 (N92, `cloud/state/runs/2026-11-18/1445_executor.json` + its
# `1530_broker_snapshot.csv`): the META target sent at four decimals (616.0108) answered
# `ret_code -5 backend business error` and the identical order at 616.01 became order 3299829, while the
# broker's own history happily echoes three-decimal prices (entry 615.265, stop 613.835) for that same
# trade. So `-5` is a catch-all — fractional size and far-from-market probe prices raise it too — and the
# rule this code follows is stricter than the broker's: every leg lands on the cent, which is where every
# accepted order in that trade sat. US names tick at a cent; cloud/state/inputs/pam_params.csv may override
# with `price_tick_us` without a code change here.
US_TICK_USD = Decimal("0.01")
ROUNDING = {"floor": ROUND_FLOOR, "ceil": ROUND_CEILING, "nearest": ROUND_HALF_UP}

# N125 (Florence 2026-11-20): the ENTRY leg is a market order. W-shadow measured the live retrace limit at
# 29 fills averaging RR 0.985 (22 under 1R, realised -0.17R) against RR 2.81 on the 26 candidates that never
# filled, so the setups that went the trade's way never traded. `entry_order_type` is the whole switch and
# `limit` restores the pre-change leg exactly; an unusable value raises rather than being guessed.
DEFAULT_ENTRY_ORDER_TYPE = "market"
ENTRY_ORDER_TYPES = {"market": 3, "limit": 1}


def entry_order_type(params=None):
    """`market` (the decision) or `limit` (the rollback). A missing row or a blank one means the decision,
    the same house style as `books_allowed`; a value that is neither raises instead of being guessed."""
    raw = (params or {}).get("entry_order_type", DEFAULT_ENTRY_ORDER_TYPE)
    text = str(raw).strip().lower()
    if not text:
        return DEFAULT_ENTRY_ORDER_TYPE
    if text not in ENTRY_ORDER_TYPES:
        raise ValueError("entry_order_type must be market or limit, not %r" % raw)
    return text


def reference_mode(direction, mode=None, params=None):
    """Which way to round the fill an order does not price: against the trader, always.

    A market buy pays the offer and a market sell receives the bid, so the reference that sizes and
    guards the trade is ask/bid. Rounding UP for a buy and DOWN for a sell keeps the invariant N92
    won for the limit arm — `risk_at_placed <= risk_intended` — instead of quietly handing a market
    entry the better side of a price nobody has printed yet.
    """
    if mode is None:
        mode = entry_order_type(params)
    if mode == "limit":
        return "floor" if str(direction).strip().lower() == "long" else "ceil"
    return "ceil" if str(direction).strip().lower() == "long" else "floor"


def round_reference(price, direction, mode=None, params=None, tick=None):
    """`price` on the tick grid, against the trader. None in, None out: a name with no quote."""
    if price in (None, ""):
        return None
    tick = price_tick(params) if tick is None else tick
    return quantise_price(price, tick, reference_mode(direction, mode, params))


def fill_price(legs, fallback=None):
    """What to size on: a resting limit's placed price, otherwise the market arm's estimated fill."""
    leg = (legs or {}).get("entry") or {}
    return leg.get("price") or leg.get("reference_price") or fallback


def price_tick(params=None):
    """Tick grid for the market this book trades; policy scope is US names only (ground rule 13)."""
    raw = (params or {}).get("price_tick_us")
    if raw in (None, ""):
        return US_TICK_USD
    tick = _decimal_input(raw, "price_tick_us", positive=True).normalize()
    if tick.as_tuple().digits != (1,) or tick.as_tuple().exponent > 0:
        raise ValueError("price_tick_us must be one unit of a decimal place, e.g. 0.01")
    return tick


def quantise_price(price, tick, mode):
    """Snap a price onto the tick grid in Decimal, never float: 616.0108 and 0.005 both misjudge cents."""
    if mode not in ROUNDING:
        raise ValueError("mode must be one of " + ", ".join(sorted(ROUNDING)))
    step = Decimal(1).scaleb(tick.as_tuple().exponent)
    return _decimal_input(price, "price").quantize(step, rounding=ROUNDING[mode])


def placement_plan(params, direction, entry, stop, target=None, tick=None, est=None):
    """The legs the broker can actually hold, priced on the tick — the order-building half of N84/N92.

    N125: the mode decides what the entry leg is. A `limit` entry rests at its own price and rounds toward
    the stop, so the placed limit never pays worse than plan; a `market` entry has nothing to rest, and the
    price handed in here IS the live reference (the ask for a buy, the bid for a sell), so it rounds the
    other way — never assume a fill better than the touch. Stops round as before in both arms, so the
    placed stop distance is never WIDER than planned and `qty x placed_distance` can never breach R1's
    realized-risk ceiling. The target rounds toward the planned target in both arms and stays a resting
    limit anchored on the PLANNED level: this code does not re-anchor it on a fill, and the entry never
    moves it. A stop is never an order here: `sim_trade_input_order` exposes only order_type 1=Limit and
    3=Market (STRATEGY.md §11.1), and a limit on the close side of the market fills immediately — measured
    order 3299828, filed as a 613.835 SELL stop on a long and filled 615.472 seven seconds after the
    entry. Protection is the trigger below plus the monitor's market close.
    """
    if direction not in ("long", "short"):
        raise ValueError("direction must be long or short")
    tick = price_tick(params) if tick is None else tick
    long_side = direction == "long"
    mode = entry_order_type(params)
    entry_p = round_reference(entry, direction, mode, tick=tick)
    stop_p = quantise_price(stop, tick, "ceil" if long_side else "floor")
    target_p = None if target is None else quantise_price(target, tick, "floor" if long_side else "ceil")
    distance = entry_p - stop_p if long_side else stop_p - entry_p
    reward = None if target_p is None else (target_p - entry_p if long_side else entry_p - target_p)
    flags = []
    if distance <= 0:
        flags.append("stop_inside_tick")
    if reward is not None and reward <= 0:
        flags.append("target_inside_tick")
    close_side = {"side": "sell" if long_side else "buy", "order_side": 2 if long_side else 1}
    est = {} if est is None else est
    est.setdefault("planned_entry", format(quantise_price(entry, tick, "nearest"), "f"))
    est["fill_basis"] = "placed_limit" if mode == "limit" else "market_reference"
    if mode == "market":
        # `price: None` is the wire shape, not a placeholder: the venue takes a market order with the price
        # argument omitted, and a probe price is what raised ret_code -5 in the 1445 META trip (N92).
        entry_leg = {"side": "buy" if long_side else "sell",
                     "order_side": 1 if long_side else 2,
                     "order_type": ENTRY_ORDER_TYPES["market"], "price": None,
                     "reference_price": format(entry_p, "f"), "resting": False,
                     "estimated_fill": format(entry_p, "f")}
    else:
        est["fill_basis"] = "placed_limit"
        entry_leg = {"side": "buy" if long_side else "sell", "order_side": 1 if long_side else 2,
                     "order_type": ENTRY_ORDER_TYPES["limit"], "price": format(entry_p, "f"),
                     "resting": True, "estimated_fill": format(entry_p, "f")}
    legs = {
        "tick": format(tick, "f"),
        "flags": flags,
        "entry": entry_leg,
        "est": est,
        "target": dict(close_side, order_type=1, resting=True,
                       price=None if target_p is None else format(target_p, "f")),
        "stop": dict(close_side, place="never", order_type=None, price=None, resting=False,
                     trigger=format(stop_p, "f"),
                     on_breach=dict(close_side, order_type=3, price=None,
                                    quantity="fresh_residual_open_qty_from_position_list"),
                     why="no stop order exists on order_type {1,3}; a close-side limit at the market "
                         "fills immediately and is a flatten, not a stop"),
    }
    return legs


def evaluate(p, ticker, entry, stop, atr20, close, nav, open_by_ticker=None, direction="long",
             *, spread=None, target=None):
    """Fee-aware sizing; risk_realized remains gross, and missing spread/target is preliminary."""
    ticker = normalize_ticker(ticker)
    preliminary = spread is None or target is None
    friction = {
        "estimate_only": True,
        "basis": "Conservative pre-trade estimate; not verified realized charges",
        "spread_known": spread is not None,
        "estimated_fees": 0.0,
        "slippage_allowance": 0.0,
        "estimated_total_loss": 0.0,
        "gross_stop_risk": 0.0,
    }
    if target is not None:
        friction.update(net_target_reward=None, net_reward_risk=None)
    # N125: what this size was priced against. The daily evaluation reads it to tell the market era from
    # the limit era, so it is recorded in both arms and on every refusal path, not only on a pass.
    est = {"entry_order_type": entry_order_type(p)}
    out = {
        "ticker": ticker,
        "moomoo_symbol": p.get("moomoo_symbol_prefix", "US.") + ticker,
        "direction": direction if isinstance(direction, str) else None,
        "entry": None,
        "stop": None,
        "risk_intended": None,
        "reject_reasons": [],
        "flags": ["preliminary_sizing"] if preliminary else [],
        "preliminary": preliminary,
        "assessment": ("Preliminary sizing only; not entry approval (spread or target missing)"
                       if preliminary else "Fee-aware sizing and book checks only; not order authorization"),
        "size": 0,
        "notional": 0.0,
        "risk_realized": 0.0,
        "friction": friction,
        "est": est,
        "rule_ref": "§2.1 R1-R8",
        "pass": False,
    }
    try:
        if direction not in ("long", "short"):
            raise ValueError("direction must be long or short")
        entry = _decimal_input(entry, "entry", positive=True)
        stop = _decimal_input(stop, "stop", positive=True)
        nav = _decimal_input(nav, "nav", positive=True)
        close = _decimal_input(close, "close", positive=True)
        atr20 = None if atr20 is None else _decimal_input(atr20, "atr20")
        spread = None if spread is None else _decimal_input(spread, "spread")
        target = None if target is None else _decimal_input(target, "target", positive=True)
        values = {}
        for key in ("risk_per_trade_usd", "max_per_name_usd", "contest_name_fraction",
                    "contest_initial_capital"):
            values[key] = _decimal_input(p.get(key), key, positive=True)
        for key in ("stock_platform_fee", "stock_sell_fee_per_share", "stock_sell_fee_cap",
                    "friction_order_reserve", "stop_slippage_spreads"):
            values[key] = _decimal_input(p.get(key), key)
        for key, default in (("cash_floor", "0"), ("max_book_notional_pct", "100"),
                             ("min_quantity", "1"), ("atr_floor_pct", "0")):
            raw = p.get(key)
            values[key] = _decimal_input(default if raw in (None, "") else raw, key,
                                         positive=(key == "min_quantity"))
        tick = price_tick(p)
        max_names = p.get("max_concurrent_entries")
        max_names = None if max_names in (None, "") else _decimal_input(max_names, "max_concurrent_entries")
        for key, value in (("min_quantity", values["min_quantity"]),
                           ("friction_order_reserve", values["friction_order_reserve"]),
                           ("max_concurrent_entries", max_names)):
            if value is not None and value != value.to_integral_value():
                raise ValueError("%s must be an integer" % key)
        held = {}
        for symbol, value in (open_by_ticker or {}).items():
            symbol = normalize_ticker(symbol)
            value = _decimal_input(value, "open notional for " + symbol)
            # Do not silently discard duplicate normalized symbols.
            held.setdefault(symbol, []).append(value)
    except ValueError as exc:
        out["reject_reasons"].append("R1 invalid input: " + str(exc))
        return out

    # Cover input decimal spans and products without depending on the caller's context.
    decimals = list(values.values()) + [entry, stop, nav, close]
    decimals += [x for x in (atr20, spread, target, max_names) if x is not None]
    decimals += [x for amounts in held.values() for x in amounts]
    precision = max(50, 4 * max(len(x.as_tuple().digits) + abs(x.as_tuple().exponent)
                               for x in decimals) + len(str(len(decimals))))
    with localcontext(Context(prec=precision)):
        held = {symbol: sum(amounts, Decimal(0)) for symbol, amounts in held.items()}
        open_notional = sum(held.values(), Decimal(0))
        open_names = [t for t, v in held.items() if v > 0]
        risk_budget = values["risk_per_trade_usd"]
        per_name_cap = min(values["max_per_name_usd"],
                           values["contest_name_fraction"] * values["contest_initial_capital"],
                           values["contest_name_fraction"] * nav)
        slot_pct = p.get("slot_pct_nav")
        if slot_pct not in (None, ""):
            # Florence 2026-11-21: one slot = this percent of NAV, so N slots can never exceed N x that.
            per_name_cap = min(per_name_cap, _decimal_input(slot_pct, "slot_pct_nav", positive=True) * nav / 100)
        cash_floor = values["cash_floor"]
        book_pct = values["max_book_notional_pct"]
        min_qty = values["min_quantity"]
        fixed_fees = values["stock_platform_fee"] * values["friction_order_reserve"]
        sell_rate = values["stock_sell_fee_per_share"]
        sell_orders = 2 if direction == "long" else 1
        sell_cap = values["stock_sell_fee_cap"] * sell_orders
        slippage_per_share = (spread or Decimal(0)) * values["stop_slippage_spreads"]
        friction.update({
            "stock_platform_fee": float(values["stock_platform_fee"]),
            "friction_order_reserve": int(values["friction_order_reserve"]),
            "order_reserve_basis": "Entry + target partial + residual close (default three executed orders)",
            "stock_sell_fee_per_share": float(sell_rate),
            "stock_sell_fee_cap": float(values["stock_sell_fee_cap"]),
            "sell_order_cap_count": sell_orders,
            "spread": None if spread is None else float(spread),
            "stop_slippage_spreads": float(values["stop_slippage_spreads"]),
            "slippage_basis": "Conservative scenario assumption; not a broker charge",
        })
        # N125: a market entry's price is unknown at approval, so the caller hands in the live reference
        # (ask for a buy, bid for a sell) and every rule below — R1's distance, R4's whole-share floor,
        # R6's cap, R3/R8's book and cash — is evaluated on the conservatively quantised fill the legs
        # carry. Rounding first is what keeps `risk_at_placed <= risk_intended` true for this arm too.
        if spread is not None:
            est["spread"] = float(quantise_price(spread, tick, "nearest"))
        if entry_order_type(p) == "market":
            entry = round_reference(entry, direction, "market", tick=tick)
        out.update(entry=float(entry), stop=float(stop), risk_intended=float(risk_budget))
        dist = abs(entry - stop)  # Never round the decision distance to six decimals.
        if dist == 0:
            out["reject_reasons"].append("R1 stop equals entry, no risk distance")
            return out
        out["stop_distance"] = float(dist)
        out["legs"] = placement_plan(p, direction, entry, stop, target, tick=tick, est=est)
        if (direction == "long" and stop >= entry) or (direction == "short" and stop <= entry):
            out["reject_reasons"].append("R1 stop is on the wrong side for direction")
        if target is not None:
            reward_distance = target - entry if direction == "long" else entry - target
            out.update(target=float(target), RR=float(round(reward_distance / dist, 3)))
            if reward_distance <= 0:
                out["reject_reasons"].append("R1 target must be on the profitable side for direction")

        if atr20 is not None:
            atr_pct = atr20 / close * 100
            out["atr20_pct_of_close"] = float(round(atr_pct, 4))
            if values["atr_floor_pct"] and atr_pct < values["atr_floor_pct"]:
                out["flags"].append("below_atr_floor")
        if max_names is not None and ticker not in open_names and len(open_names) >= max_names:
            out["reject_reasons"].append(
                "R3 concurrency: %d names already open (max_concurrent_entries)" % int(max_names))
        cap_left = per_name_cap - held.get(ticker, Decimal(0))
        out["per_name_cap_remaining"] = float(round(cap_left, 2))
        if cap_left <= 0:
            out["reject_reasons"].append("R6 %s already holds the full per-name cap" % ticker)

        def costs(qty):
            fees = fixed_fees + min(qty * sell_rate, sell_cap) if qty else Decimal(0)
            slippage = qty * slippage_per_share
            gross = qty * dist
            return fees, slippage, gross, gross + fees + slippage

        # Monotone integer search is authoritative. The gross bound only brackets it.
        qty_for_cap = max(Decimal(0), cap_left) / entry
        low, high = 0, int(min(risk_budget / dist, qty_for_cap))
        while low < high:
            mid = (low + high + 1) // 2
            if mid * entry <= cap_left and costs(mid)[3] <= risk_budget:
                low = mid
            else:
                high = mid - 1
        qty = low
        # Continuous fee-aware bound is diagnostic only (legacy flooring/degraded fields).
        available = max(Decimal(0), risk_budget - fixed_fees)
        unit_loss = dist + slippage_per_share
        qty_for_risk = available / (unit_loss + sell_rate)
        if qty_for_risk * sell_rate > sell_cap:
            qty_for_risk = max(Decimal(0), available - sell_cap) / unit_loss
        qty_raw = min(qty_for_risk, qty_for_cap)
        out["qty_raw"] = float(round(qty_raw, 4))
        if qty_raw >= min_qty:
            out["qty_floor_shortfall_pct"] = float(round((qty_raw - qty) / qty_raw * 100, 4))
        if qty_for_cap < qty_for_risk and cap_left > 0:
            out["flags"].append("degraded_bullet")
        if qty < min_qty:
            out["reject_reasons"].append(
                "R4 sized quantity %d is under the %d-share minimum (fractional is rejected by moomoo)"
                % (qty, int(min_qty)))
            return out

        notional = qty * entry
        fees, slippage, gross, total_loss = costs(qty)
        out.update({
            "size": qty,
            "notional": float(round(notional, 2)),
            "risk_realized": float(round(gross, 2)),
            "risk_realized_pct_of_intended": float(round(gross / risk_budget * 100, 2)),
        })
        # Keep sub-cent estimates: rounding to cents here would obscure budget boundaries.
        friction.update(estimated_fees=float(fees), slippage_allowance=float(slippage),
                        estimated_total_loss=float(total_loss), gross_stop_risk=float(gross))
        if target is not None:
            net_reward = qty * reward_distance - fees - slippage
            friction.update({
                "net_target_reward": float(net_reward),
                "net_reward_risk": float(net_reward / total_loss),
                "net_target_reward_basis": "Full quantity at target less fees and scenario slippage; not a partial-fill forecast",
            })
            if net_reward <= 0:
                out["reject_reasons"].append("R1 net target reward is not positive after estimated friction")

        book_cap = nav * book_pct / 100 if book_pct else nav
        spendable_by_pct = book_cap - open_notional
        spendable_by_cash = nav - cash_floor - open_notional
        spendable = min(spendable_by_pct, spendable_by_cash)
        out["book"] = {
            "nav": float(nav),
            "book_cap": float(round(book_cap, 2)),
            "cash_floor": float(cash_floor),
            "open_notional": float(round(open_notional, 2)),
            "open_names": sorted(open_names),
            "spendable_before_this": float(round(spendable, 2)),
            "projected_open_notional": float(round(open_notional + notional, 2)),
            "projected_names": len(open_names) + (0 if ticker in open_names else 1),
            "estimated_fee_reserve": float(fees),
            "cash_spend_with_fee_reserve": float(notional + fees),
            "projected_cash_after_fee_reserve": float(nav - open_notional - notional - fees),
        }
        if notional > spendable_by_pct or notional + fees > spendable_by_cash:
            binding = ("max_book_notional_pct" if spendable_by_pct <= spendable_by_cash - fees
                       else "cash_floor")
            out["reject_reasons"].append(
                "R3/R8 notional %s plus estimated fee reserve %s exceeds spendable %s (binding limit: %s)"
                % (_money(notional), _money(fees), _money(spendable), binding))
        # The plan the order-building roles place from: on-tick prices, and a stop that is a trigger,
        # never an order. The arithmetic above stays on the prices the legs carry — the planned entry in
        # limit mode, the estimated fill in market mode (N125) — so R5's realized-risk contract and the
        # fee scenario are unaffected by broker precision.
        out["legs"]["entry"]["quantity"] = str(qty)
        placed_entry = Decimal(fill_price(out["legs"], fallback=entry))
        placed_distance = abs(placed_entry - Decimal(out["legs"]["stop"]["trigger"]))
        out["legs"]["risk_at_placed"] = float(qty * placed_distance) if placed_distance > 0 else None
        out["pass"] = not out["reject_reasons"]
        return out


def _money(x):
    return "$%s" % format(round(x, 2), ",.2f")


def selftest(p):
    p = dict(p, slot_pct_nav="")   # the slot cap (10 percent of NAV) is exercised in test_two_leads; these fixtures size against the 35k per-name cap
    checks = []

    def case(name, got, want):
        checks.append((name, got == want, got, want))

    nav = float(p.get("initial_funding") or 100000)
    per_name = number(p, "max_per_name_usd")
    risk = number(p, "risk_per_trade_usd")

    dist = risk / 76.0
    aapl = evaluate(p, "us.aapl", 300.0, 300.0 - dist, 3.9, 300.0, nav)
    case("fee reserve reduces the gross 76-share bullet to 73", (aapl["ticker"], aapl["size"]), ("AAPL", 73))
    case("a normal bullet passes", aapl["pass"], True)
    case("a normal bullet is not degraded", "degraded_bullet" in aapl["flags"], False)

    tight = evaluate(p, "MSFT", 100.0, 99.90, 0.10, 100.0, nav)
    want_qty = int(math.floor(per_name / 100.0))
    case("tight stop clamps at the per-name cap",
         (tight["size"], tight["notional"], tight["risk_realized"]),
         (want_qty, want_qty * 100.0, round(want_qty * 0.10, 2)))
    case("tight stop is NOT rejected, only degraded (R2)", tight["pass"], True)
    case("tight stop flagged degraded_bullet", "degraded_bullet" in tight["flags"], True)

    dup = evaluate(p, "NVDA", 100.0, 99.0, 1.0, 100.0, nav, {"NVDA": per_name})
    case("R6 blocks a second bullet in a full name", dup["pass"], False)

    third = dict(p, max_concurrent_entries="2")
    over = evaluate(third, "COIN", 100.0, 99.0, 1.0, 100.0, nav,
                    {"AMD": per_name, "INTC": per_name})
    case("an optional concurrency cap refuses a third name", any(
        r.startswith("R3 concurrency") for r in over["reject_reasons"]), True)
    case("the cap is the only thing refusing it, and it refuses a new name",
         [r.split(" ")[0] for r in over["reject_reasons"]], ["R3"])

    uncapped = dict(p, max_concurrent_entries="")
    full = evaluate(uncapped, "THIRD", 100.0, 99.90, 0.10, 100.0, nav,
                    {"AMD": per_name, "INTC": per_name, "MU": per_name})
    case("R3/R8 bind when the book, not the concurrency cap, is the limit", any(
        r.startswith("R3/R8") for r in full["reject_reasons"]), True)

    high = evaluate(p, "BIG", per_name + 5000.0, per_name + 4900.0, 100.0, per_name + 5000.0, nav)
    case("R4 rejects a sub-share size rather than sending it", high["pass"], False)
    case("R4 names the share minimum as the reason",
         any(r.startswith("R4") for r in high["reject_reasons"]), True)

    # Explicit fee fixtures make boundary tests independent of future CSV amendments.
    fee_p = dict(p, risk_per_trade_usd="100", max_per_name_usd="35000",
                 contest_name_fraction="0.40", contest_initial_capital="100000",
                 cash_floor="5000", max_book_notional_pct="100", min_quantity="1",
                 max_concurrent_entries="", stock_platform_fee="0.99",
                 stock_sell_fee_per_share="0.000166", stock_sell_fee_cap="8.30",
                 friction_order_reserve="3", stop_slippage_spreads="1.0")

    def sized(params=None, **overrides):
        args = dict(ticker="TEST", entry=100, stop=99, atr20=1, close=100,
                    nav=100000, spread=0, target=102)
        args.update(overrides)
        return evaluate(fee_p if params is None else params, **args)

    long = sized()
    short = evaluate(fee_p, "TEST", 100, 101, 1, 100, 100000, {}, "short",
                     spread=0, target=98)
    case("long and positional short both size with fees",
         (long["size"], short["size"], long["pass"], short["pass"]), (97, 97, True, True))
    case("three platform orders plus per-share sell reserve",
         long["friction"]["estimated_fees"], 2.986102)
    case("fee assumptions identify split-long versus single-short sell caps",
         (long["friction"]["sell_order_cap_count"], short["friction"]["sell_order_cap_count"]), (2, 1))
    case("extra executed-order fee reserve reduces quantity",
         sized(dict(fee_p, friction_order_reserve="4"))["size"], 96)
    cap_p = dict(fee_p, stock_sell_fee_per_share="1", stock_sell_fee_cap="2")
    capped_long = sized(cap_p, entry=1, stop="0.99", target="1.10")
    capped_short = sized(cap_p, entry=1, stop="1.01", direction="short", target="0.90")
    case("long sell fee saturates at two order caps",
         (capped_long["size"], capped_long["friction"]["estimated_fees"],
          capped_long["friction"]["estimated_total_loss"]), (9303, 6.97, 100.0))
    case("short sell fee saturates at one order cap",
         (capped_short["size"], capped_short["friction"]["estimated_fees"],
          capped_short["friction"]["estimated_total_loss"]), (9503, 4.97, 100.0))
    one = sized(entry=1000, stop=901, target=1200)
    case("one gross-affordable share fails when fees exceed remaining risk",
         (one["size"], one["pass"]), (0, False))
    expensive = sized(dict(fee_p, stock_platform_fee="34"))
    case("fixed fee reserve above the entire budget fails even one share",
         (expensive["size"], expensive["pass"]), (0, False))
    wide = sized(spread=1)
    case("wide spread reduces size and reserves stop slippage",
         (wide["size"], wide["friction"]["slippage_allowance"], wide["pass"]), (48, 48.0, True))
    case("larger slippage scenario further reduces size",
         sized(dict(fee_p, stop_slippage_spreads="2"), spread=1)["size"], 32)
    case("zero spread is known and adds no slippage",
         (long["friction"]["spread_known"], long["friction"]["slippage_allowance"],
          long["preliminary"]), (True, 0.0, False))
    missing_spread = sized(spread=None)
    case("missing spread is a preliminary zero-slippage scenario, not approval",
         (missing_spread["size"], missing_spread["preliminary"],
          missing_spread["friction"]["spread_known"],
          "not entry approval" in missing_spread["assessment"]), (97, True, False, True))
    missing_target = sized(target=None)
    case("no target remains preliminary without inventing net reward",
         (missing_target["pass"], missing_target["preliminary"],
          "net_target_reward" in missing_target["friction"]), (True, True, False))
    cost_dominated = sized(target="100.01")
    short_dominated = sized(stop=101, direction="short", target="99.99")
    case("cost-dominated long and short targets fail",
         (cost_dominated["pass"], short_dominated["pass"],
          cost_dominated["friction"]["net_target_reward"] < 0), (False, False, True))
    zero_reward = sized(dict(fee_p, stock_platform_fee="1", stock_sell_fee_per_share="0"),
                        stop=4, target=103)
    case("exactly zero net target reward fails",
         (zero_reward["size"], zero_reward["friction"]["net_target_reward"],
          zero_reward["pass"]), (1, 0.0, False))
    small_reward = sized(target="100.10")
    case("positive net reward below 2R is not rejected by an invented threshold",
         (small_reward["pass"], 0 < small_reward["friction"]["net_reward_risk"] < 2), (True, True))
    case("wrong-side and equal-price targets fail in both directions",
         [sized(direction=d, stop=s, target=t)["pass"]
          for d, s, t in (("long", 99, 99), ("long", 99, 100),
                          ("short", 101, 101), ("short", 101, 100))], [False] * 4)
    exact = sized(stop="90.297166")
    case("Decimal boundary accepts exactly 100 USD including fractional-cent fees",
         (exact["size"], exact["friction"]["estimated_total_loss"], exact["pass"]), (10, 100.0, True))
    case("a sub-microcent budget overrun reduces quantity rather than rounding it away",
         sized(stop="90.29716599999999999999999999")["size"], 9)
    with localcontext() as caller_context:
        caller_context.prec = 6
        caller_context.rounding = "ROUND_UP"
        altered_context_result = sized(stop="90.297166")
    case("sizing is independent of caller Decimal precision and rounding",
         altered_context_result, exact)
    zero_cost_p = dict(fee_p, stock_platform_fee="0", stock_sell_fee_per_share="0",
                       stock_sell_fee_cap="0", friction_order_reserve="0", stop_slippage_spreads="0")
    case("all zero cost inputs are valid and recover gross sizing",
         (sized(zero_cost_p)["size"], sized(zero_cost_p)["pass"]), (100, True))
    decimal_cap = sized(dict(zero_cost_p, max_per_name_usd="0.30"),
                        entry="0.10", stop="0.09", target="0.12")
    case("Decimal notional boundary allows exactly three ten-cent shares",
         (decimal_cap["size"], decimal_cap["notional"], decimal_cap["pass"]), (3, 0.3, True))
    case("sub-microdollar stop distance is not rounded to zero",
         sized(stop="99.9999999")["pass"], True)
    case("gross risk log contract does not include fees or slippage twice",
         (wide["risk_realized"], wide["risk_realized_pct_of_intended"],
          wide["friction"]["gross_stop_risk"], wide["friction"]["estimated_total_loss"]),
         (48.0, 48.0, 48.0, 98.977968))
    case("net target reward subtracts each scenario cost once",
         wide["friction"]["net_target_reward"], 45.022032)
    case("net reward-risk denominator is total estimated loss, not gross or double-counted risk",
         math.isclose(wide["friction"]["net_reward_risk"], 45.022032 / 98.977968), True)
    cash_bound = sized(dict(fee_p, cash_floor="90300"))
    case("fee reserve makes an otherwise exact cash-floor spend fail",
         (cash_bound["pass"], any("binding limit: cash_floor" in r for r in cash_bound["reject_reasons"])),
         (False, True))
    cash_ok = sized(dict(fee_p, cash_floor="90297"))
    case("cash includes fees while projected notional stays gross",
         (cash_ok["pass"], cash_ok["book"]["cash_spend_with_fee_reserve"],
          cash_ok["book"]["projected_open_notional"]), (True, 9702.986102, 9700.0))
    # N92 (measured on 5830214: 616.0108 -> ret_code -5, 616.01 accepted) and N84 (the "stop" that was
    # really a marketable SELL limit) both belong to the leg plan, not to prose. Those two trades were
    # filed in the LIMIT era, so their measured numbers are pinned with entry_order_type=limit — which is
    # also N125's rollback arm — and the market arm is pinned against them below.
    def d(x):
        return Decimal(str(x))

    def raises(callable_):
        try:
            callable_()
        except ValueError:
            return True
        return False

    limit_p = dict(fee_p, entry_order_type="limit")
    market_p = dict(fee_p, entry_order_type="market")
    meta = sized(limit_p, entry="615.265", stop="613.835", target="616.0108")
    case("measured META legs quantise onto the 0.01 tick",
         (meta["legs"]["tick"], meta["legs"]["entry"]["price"], meta["legs"]["stop"]["trigger"],
          meta["legs"]["target"]["price"]), ("0.01", "615.26", "613.84", "616.01"))
    case("a long entry is never asked above plan and a resting target never beyond plan",
         [d(meta["legs"]["entry"]["price"]) <= d("615.265"),
          d(meta["legs"]["target"]["price"]) <= d("616.0108"),
          d(meta["legs"]["stop"]["trigger"]) >= d("613.835")], [True, True, True])
    case("legs carry sim_trade_input_order enums",
         (meta["legs"]["entry"]["order_type"], meta["legs"]["entry"]["order_side"],
          meta["legs"]["target"]["order_type"], meta["legs"]["target"]["order_side"]), (1, 1, 1, 2))
    # N125 (Florence 2026-11-20): the entry went from a resting limit to a market order, so the leg that
    # used to carry the plan's price now carries the reference it was sized from and no price at all.
    meta_m = sized(market_p, entry="615.265", stop="613.835", target="616.0108")
    case("a market entry leg is order_type 3 with no price and the reference it sized from",
         (meta_m["legs"]["entry"]["order_type"], meta_m["legs"]["entry"]["price"],
          meta_m["legs"]["entry"]["resting"], meta_m["legs"]["entry"]["reference_price"],
          meta_m["legs"]["entry"]["side"]), (3, None, False, "615.27", "buy"))
    case("a market entry never assumes a fill better than the touch, in either direction",
         [d(meta_m["legs"]["entry"]["reference_price"]) >= d("615.265"),
          d(sized(market_p, direction="short", entry="127.154", stop="127.786",
                  target="126.821")["legs"]["entry"]["reference_price"]) <= d("127.154")], [True, True])
    case("the market arm leaves the resting target and the stop trigger where the limit arm puts them",
         (meta_m["legs"]["target"]["price"], meta_m["legs"]["stop"]["trigger"],
          meta_m["legs"]["stop"]["place"], meta_m["legs"]["stop"]["on_breach"]["order_type"]),
         (meta["legs"]["target"]["price"], meta["legs"]["stop"]["trigger"], "never", 3))
    case("sizing a market entry runs on the estimated fill, not the planned zone price",
         (meta_m["entry"], meta_m["stop"], meta_m["stop_distance"]), (615.27, 613.835, 1.435))
    case("an unusable entry_order_type refuses the plan rather than guessing",
         raises(lambda: placement_plan(dict(fee_p, entry_order_type="both"), "long", "100", "99")), True)
    case("the stop is a trigger the monitor holds, never an order (N84)",
         (meta["legs"]["stop"]["place"], meta["legs"]["stop"]["order_type"],
          meta["legs"]["stop"]["resting"], meta["legs"]["stop"]["on_breach"]["order_type"],
          meta["legs"]["stop"]["on_breach"]["order_side"]), ("never", None, False, 3, 2))
    case("quantised legs cannot widen realized risk past the R1 budget",
         meta["legs"]["risk_at_placed"] <= meta["risk_intended"], True)
    case("a market entry's quantised fill cannot widen the risk past the R1 budget either",
         meta_m["legs"]["risk_at_placed"] <= meta_m["risk_intended"], True)
    wmt = sized(limit_p, direction="short", entry="127.154", stop="127.786", target="126.821")
    case("short legs round the mirrored way",
         (wmt["legs"]["entry"]["price"], wmt["legs"]["stop"]["trigger"], wmt["legs"]["target"]["price"],
          wmt["legs"]["entry"]["order_side"], wmt["legs"]["target"]["order_side"]),
         ("127.16", "127.78", "126.83", 2, 1))
    case("short quantised legs cannot widen realized risk either",
         wmt["legs"]["risk_at_placed"] <= wmt["risk_intended"], True)
    tight = sized(stop="99.995", target=None)
    case("a sub-tick stop cannot be represented and is flagged, not silently rounded away",
         ("stop_inside_tick" in tight["legs"]["flags"], tight["legs"]["stop"]["trigger"],
          tight["pass"]), (True, "100.00", True))
    case("leg prices land on the cent grid every accepted leg in the measured trade used",
         all(d(value) == d(value).quantize(Decimal("0.01"))
             for value in (meta["legs"]["entry"]["price"], meta["legs"]["stop"]["trigger"],
                           meta["legs"]["target"]["price"], wmt["legs"]["entry"]["price"])), True)
    case("tick override changes the grid without touching the plan's shape",
         sized(dict(limit_p, price_tick_us="0.1"), entry="615.265", stop="613.835",
                target="616.0108")["legs"]["entry"]["price"], "615.2")
    case("the same grid override lands the market reference on the tick above, not below",
         sized(dict(market_p, price_tick_us="0.1"), entry="615.265", stop="613.835",
                target="616.0108")["legs"]["entry"]["reference_price"], "615.3")
    case("an invalid tick refuses the plan rather than guessing cents",
         raises(lambda: placement_plan(dict(price_tick_us="0.013"), "long", "100", "99")), True)
    case("quantise is Decimal, never float (616.0108 and 0.005 both prove it)",
         (str(quantise_price("616.0108", Decimal("0.01"), "floor")),
          str(quantise_price("616.0108", Decimal("0.01"), "ceil")),
          str(quantise_price("0.005", Decimal("0.01"), "nearest"))),
         ("616.01", "616.02", "0.01"))

    case("notional-percent cap does not double-count fees as notional",
         sized(dict(fee_p, max_book_notional_pct="9.7"))["pass"], True)
    case("notional-percent book cap still rejects excess notional",
         sized(dict(fee_p, max_book_notional_pct="9.699"))["pass"], False)
    case("current-NAV concentration cap still binds", sized(nav=20000)["size"], 80)
    case("initial-capital concentration cap still binds",
         sized(dict(fee_p, contest_initial_capital="10000"))["size"], 40)
    case("existing normalized name exposure reduces remaining cap",
         sized(open_by_ticker={"us.test": 34900})["size"], 1)
    case("duplicate normalized exposures cannot hide a full name",
         sized(open_by_ticker={"us.test": 17500, "TEST": 17500})["pass"], False)

    # Each invalid boundary must reject cleanly and produce standards-compliant JSON.
    invalid = [float("nan"), float("inf"), float("-inf"), "bad", -1]
    for field in ("entry", "stop", "nav", "close", "target", "atr20", "spread"):
        inputs = invalid + ([0] if field in ("entry", "stop", "nav", "close", "target") else [])
        results = [sized(**{field: value}) for value in inputs]
        case("reject invalid %s without NaN JSON or arithmetic crashes" % field,
             all(not r["pass"] and json.dumps(r, allow_nan=False) for r in results), True)
    for key in ("risk_per_trade_usd", "stock_platform_fee", "stock_sell_fee_per_share",
                "stock_sell_fee_cap", "friction_order_reserve", "stop_slippage_spreads",
                "max_per_name_usd", "contest_name_fraction", "contest_initial_capital",
                "cash_floor", "max_book_notional_pct", "min_quantity", "max_concurrent_entries",
                "price_tick_us"):
        inputs = invalid + ([0] if key in ("risk_per_trade_usd", "min_quantity") else [])
        results = [sized(dict(fee_p, **{key: value})) for value in inputs]
        case("reject invalid parameter %s safely" % key,
             all(not r["pass"] and json.dumps(r, allow_nan=False) for r in results), True)
    case("reject invalid direction", sized(direction="flat")["pass"], False)
    case("reject fractional executed-order reserve",
         sized(dict(fee_p, friction_order_reserve="2.5"))["pass"], False)
    case("reject invalid open-book exposure safely",
         all(not sized(open_by_ticker={"OTHER": value})["pass"] for value in invalid), True)
    case("reject stop on wrong side for either direction",
         (sized(stop=101)["pass"], sized(direction="short", stop=99, target=98)["pass"]), (False, False))

    # Independently verify maximal integer quantity across linear and capped fee branches.
    maximal = True
    for direction, stop in (("long", "99"), ("short", "101")):
        for spread in ("0", "0.01", "1", "10"):
            for rate, cap in (("0", "0"), ("0.000166", "8.30"), ("1", "2")):
                params = dict(fee_p, stock_sell_fee_per_share=rate, stock_sell_fee_cap=cap)
                result = sized(params, direction=direction, stop=stop, spread=spread, target=None)
                qty = result["size"]

                def fits(q):
                    fees = Decimal("2.97") + min(q * Decimal(rate), Decimal(cap) * (2 if direction == "long" else 1))
                    return q * 100 <= 35000 and q + fees + q * Decimal(spread) <= 100

                maximal = maximal and fits(qty) and not fits(qty + 1)
    case("integer binary search is maximal across 24 directional fee/spread scenarios", maximal, True)
    return checks


def main(argv=None):
    ap = argparse.ArgumentParser(description="PAM sizing engine (§2.1 R1-R8)")
    ap.add_argument("--params", default=DEFAULT_PARAMS)
    ap.add_argument("--ticker")
    # Preserve decimal text through the CLI; float parsing can erase a budget overrun.
    ap.add_argument("--entry")
    ap.add_argument("--stop")
    ap.add_argument("--target", help="directional target for net-reward checks")
    ap.add_argument("--spread", help="nonnegative quoted spread in USD; omitted means preliminary only")
    ap.add_argument("--atr20")
    ap.add_argument("--close")
    ap.add_argument("--nav")
    ap.add_argument("--open-name", action="append", default=[],
                    help="repeatable TICKER:NOTIONAL pair of what is already open")
    ap.add_argument("--direction", default="long", choices=["long", "short"])
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)

    p = load_params(args.params)

    if args.selftest:
        checks = selftest(p)
        failures = 0
        for name, ok, got, want in checks:
            print("%s %s" % ("PASS" if ok else "FAIL", name))
            if not ok:
                print("     got=%r want=%r" % (got, want))
                failures += 1
        print("%d checks, %d failed" % (len(checks), failures))
        return 1 if failures else 0

    missing = [f for f in ("ticker", "entry", "stop", "atr20", "close", "nav")
               if getattr(args, f) is None]
    if missing:
        ap.error("missing required arguments: " + ", ".join("--" + m.replace("_", "-") for m in missing))

    held = {}
    for pair in args.open_name:
        sym, _, val = pair.partition(":")
        key = normalize_ticker(sym)
        if key in held:
            ap.error("duplicate --open-name symbol: " + key)
        held[key] = val

    result = evaluate(p, args.ticker, args.entry, args.stop, args.atr20, args.close,
                      args.nav, held, args.direction, spread=args.spread, target=args.target)
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))
    return 0 if result["pass"] else 2


if __name__ == "__main__":
    sys.exit(main())
