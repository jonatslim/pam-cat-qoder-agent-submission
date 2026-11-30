#!/usr/bin/env python3
"""M15 setup classifier: EXE signs, Force Strike, UR/DR, entry zone and stop candidates.

Bars are handed in as JSON by a Forward Template, which is the only side that can call the moomoo
MCP (§5.9). This file is pure arithmetic: identical bars always produce identical signals, which is
what makes a 15-minute cadence reviewable after the fact.

Signal classes match the `setup_class` column of the §4 decision log:
  FS-reversal / FS-continuation / FS-sideways (STRATEGY.md §4, §12) and UR1 / DR1 (§5).

Read the STRATEGY.md section number off every rule below; where the deck leaves a choice open the
script reports the candidates instead of silently picking one. §7 lists three stop placements "without
a stated precedence", so `stop_candidates` carries all three and `stop` is whichever `--stop-mode` asks
for. Target is `--target-rr` multiples of the chosen stop distance until §13.3's exit rules are coded.
"""

import argparse
import json
import sys

TICK_DEFAULT = 0.01
ATR_LEN = 20
SMA_LEN = 50
FS_K_RANGE = (2, 3, 4, 5)
URDR_PIVOT_WINDOW = 3  # N59, Florence 2026-11-20: N=3, UR2/DR2 omitted (§15 "within N bars" entry window)
URDR_PIVOT_OFFSETS = range(0, URDR_PIVOT_WINDOW)
URDR_PIVOT_WING = 3
URDR_EXPANSION_ATR = 4.0
CLOSE_TOP = 2.0 / 3.0
CLOSE_BOTTOM = 1.0 / 3.0


def _pos(bar):
    """Where the close sits in the bar range: 1.0 at the high, 0.0 at the low."""
    rng = bar["high"] - bar["low"]
    if rng <= 0:
        return 0.5
    return (bar["close"] - bar["low"]) / rng


def _body(bar):
    return abs(bar["close"] - bar["open"])


def _range(bars):
    return max(b["high"] for b in bars) - min(b["low"] for b in bars)


def exe_sign(bar):
    """§3: every bullish EXE sign implies (C-L)/(H-L) >= 2/3, every bearish one <= 1/3.

    The scan cannot tell a PIN from an Ice Cream (§3's own caveat), so it reports the direction and
    the raw position rather than a candle name.
    """
    p = _pos(bar)
    if p >= CLOSE_TOP:
        return "bullish", p
    if p <= CLOSE_BOTTOM:
        return "bearish", p
    return "neutral", p


def atr_exp(bars, length=ATR_LEN):
    """ATR(`length`, exponential) as used by the §5 expansion filter."""
    if len(bars) < 2:
        return None
    trs = []
    for i, b in enumerate(bars):
        prev = bars[i - 1]["close"] if i else b["close"]
        trs.append(max(b["high"] - b["low"], abs(b["high"] - prev), abs(b["low"] - prev)))
    alpha = 2.0 / (length + 1.0)
    ema = trs[0]
    for tr in trs[1:]:
        ema = alpha * tr + (1.0 - alpha) * ema
    return ema


def sma(bars, length=SMA_LEN, field="close"):
    if len(bars) < length:
        return None
    return sum(b[field] for b in bars[-length:]) / float(length)


def flow(bars, sma50=None):
    """§8: price above the 50 SMA is up flow, below is down flow."""
    ref = sma50 if sma50 is not None else sma(bars)
    if ref is None:
        return "unknown", None
    last = bars[-1]["close"]
    return ("up" if last >= ref else "down"), ref


def force_strike(bars, direction):
    """§4 Force Strike, scanned over group sizes 3..6 (offset k of the extreme bar).

    Bullish: the peak bar holds the group's highest high and set the reference low, price then broke
    below that low, and the current bar closed back at/above it in the top 1/3. Bearish is the mirror.
    """
    want, pos_now = exe_sign(bars[-1])
    if want != ("bullish" if direction == "bull" else "bearish"):
        return None
    for k in FS_K_RANGE:
        if len(bars) < k + 1:
            break
        group = bars[-(k + 1):]
        peak = group[0]
        nxt = group[1]
        cur = group[-1]
        if direction == "bull":
            level = peak["low"]
            holds_extreme = abs(peak["high"] - max(b["high"] for b in group)) < 1e-9
            set_reference = level <= nxt["low"]
            broke = any(b["low"] < level - 1e-9 for b in group[1:])
            reclaimed = cur["close"] >= level
            third_ok = pos_now >= CLOSE_TOP
        else:
            level = peak["high"]
            holds_extreme = abs(peak["low"] - min(b["low"] for b in group)) < 1e-9
            set_reference = level >= nxt["high"]
            broke = any(b["high"] > level + 1e-9 for b in group[1:])
            reclaimed = cur["close"] <= level
            third_ok = pos_now <= CLOSE_BOTTOM
        if holds_extreme and set_reference and broke and reclaimed and third_ok:
            return {
                "class": "FS",
                "direction": direction,
                "group_bars": k + 1,
                "k": k,
                "level": level,
                "signal_bar": cur.get("time"),
            }
    return None


def _is_pivot(bars, offset, kind):
    """§5 component 1: the extreme bar is lower (DR) / higher (UR) than the 3 bars before it and the
    bars after it. Only up to 3 trailing bars can exist for a recent pivot, so the rule is "3 before,
    every available bar after, at least one" — a pivot at offset 0 is the current bar and cannot be
    confirmed by definition."""
    i = len(bars) - 1 - offset
    wing = URDR_PIVOT_WING
    if i - wing < 0 or i + 1 >= len(bars):
        return False
    before = bars[i - wing:i]
    after = bars[i + 1:i + 1 + wing]
    pivot = bars[i]
    if kind == "low":
        return (all(pivot["low"] < b["low"] for b in before)
                and all(pivot["low"] < b["low"] for b in after))
    return (all(pivot["high"] > b["high"] for b in before)
            and all(pivot["high"] > b["high"] for b in after))


def urdr(bars, atr20, direction):
    """§5 UR/DR: confirmed pivot + >= 4 x ATR(20,exp) expansion over the anchored 6 bars + rejection close."""
    if not atr20 or len(bars) < 12:
        return None
    want, pos_now = exe_sign(bars[-1])
    if direction == "DR" and (want != "bullish" or pos_now < CLOSE_TOP):
        return None
    if direction == "UR" and (want != "bearish" or pos_now > CLOSE_BOTTOM):
        return None
    kind = "low" if direction == "DR" else "high"
    for offset in URDR_PIVOT_OFFSETS:
        if not _is_pivot(bars, offset, kind):
            continue
        anchor = len(bars) - 1 - offset
        start = max(0, anchor - 2)
        block = bars[start:start + 6]
        if len(block) < 6:
            block = bars[-6:]
        expansion = _range(block)
        if expansion < URDR_EXPANSION_ATR * atr20:
            continue
        level = bars[anchor][kind]
        return {
            "class": direction,
            "direction": "bull" if direction == "DR" else "bear",
            "pivot_offset": offset,
            "level": level,
            "expansion": round(expansion, 4),
            "expansion_in_atr": round(expansion / atr20, 2),
            "atr20": round(atr20, 4),
            "signal_bar": bars[-1].get("time"),
        }
    return None


def fs_flavour(signal, flow_state, direction):
    """§12.2 vs §12.3: an FS that rejects at an LP is a reversal, one that resumes with flow at the
    20/50 SMA is a continuation, and neither is `FS-sideways` (the §4 log value that keeps the enum honest)."""
    aligned = (flow_state == "up" and direction == "bull") or (flow_state == "down" and direction == "bear")
    if flow_state == "unknown":
        return "FS-sideways"
    return "FS-continuation" if aligned else "FS-reversal"


def price_levels(bar, atr20, swing, direction, tick, target_rr):
    """§6 entry zone, §7 stop candidates, target at `target_rr` x the chosen stop distance."""
    mid = (bar["high"] + bar["low"]) / 2.0
    if direction == "bull":
        zone = [round(mid, 4), round(bar["high"] + tick, 4)]
        stops = {
            "bar": round(bar["low"] - tick, 4),
            "swing": round(swing - tick, 4) if swing else None,
            "atr": round(bar["close"] - atr20, 4) if atr20 else None,
        }
    else:
        zone = [round(bar["low"] - tick, 4), round(mid, 4)]
        stops = {
            "bar": round(bar["high"] + tick, 4),
            "swing": round(swing + tick, 4) if swing else None,
            "atr": round(bar["close"] + atr20, 4) if atr20 else None,
        }
    return zone, stops


def nearest_swing(bars, direction, lookback=12):
    """§7's 'immediate swing low/high' = the nearest confirmed pivot on the trade side of the close."""
    tail = bars[-(lookback + 1):-1]
    cur = bars[-1]["close"]
    best = None
    for i in range(URDR_PIVOT_WING, len(tail) - URDR_PIVOT_WING):
        window = tail[i - URDR_PIVOT_WING:i + URDR_PIVOT_WING + 1]
        mid = window[URDR_PIVOT_WING]
        if direction == "bull" and mid["low"] <= cur:
            if all(mid["low"] <= b["low"] for j, b in enumerate(window) if j != URDR_PIVOT_WING):
                if best is None or mid["low"] > best:
                    best = mid["low"]
        if direction == "bear" and mid["high"] >= cur:
            if all(mid["high"] >= b["high"] for j, b in enumerate(window) if j != URDR_PIVOT_WING):
                if best is None or mid["high"] < best:
                    best = mid["high"]
    return best


def classify(bars, tick=TICK_DEFAULT, stop_mode="bar", target_rr=2.0):
    """Return every setup the current bar qualifies for, plus the shared context block."""
    if len(bars) < 12:
        return {"signals": [], "rejects": ["need_at_least_12_bars_have_%d" % len(bars)]}
    atr20 = atr_exp(bars)
    sma50 = sma(bars)
    flow_state, flow_ref = flow(bars, sma50)
    want, pos_now = exe_sign(bars[-1])
    out = {
        "bars_seen": len(bars),
        "signal_bar": bars[-1].get("time"),
        "close": bars[-1]["close"],
        "exe_sign": want,
        "close_position_in_range": round(pos_now, 4),
        "atr20_exp": round(atr20, 4) if atr20 else None,
        "sma50": round(sma50, 4) if sma50 else None,
        "flow": flow_state,
        "signals": [],
        "rejects": [],
    }
    if want == "neutral":
        out["rejects"].append("current_bar_is_not_an_EXE_sign")
        return out

    checks = [
        (force_strike(bars, "bull"), "bull"),
        (force_strike(bars, "bear"), "bear"),
        (urdr(bars, atr20, "DR"), "bull"),
        (urdr(bars, atr20, "UR"), "bear"),
    ]
    for sig, direction in checks:
        if not sig:
            continue
        if sig["direction"] != direction:
            continue
        if want == "bullish" and direction == "bear":
            out["rejects"].append("%s_against_EXE_direction" % sig["class"])
            continue
        if want == "bearish" and direction == "bull":
            out["rejects"].append("%s_against_EXE_direction" % sig["class"])
            continue
        swing = nearest_swing(bars, direction)
        zone, stops = price_levels(bars[-1], atr20, swing, direction, tick, target_rr)
        stop = stops.get(stop_mode) or stops["bar"]
        dist = abs(bars[-1]["close"] - stop)
        sig = dict(sig)
        if sig["class"] == "FS":
            sig["class"] = fs_flavour(sig, flow_state, direction)
        sig.update({
            "trade_direction": "long" if direction == "bull" else "short",
            "entry_zone": zone,
            "stop_mode": stop_mode,
            "stop": stop,
            "stop_candidates": stops,
            "target": round(stop + target_rr * dist, 4) if direction == "bull"
            else round(stop - target_rr * dist, 4),
            "target_rr": target_rr,
            "book": {"atr_pct_of_close": round(atr20 / bars[-1]["close"] * 100.0, 4) if atr20 else None},
        })
        out["signals"].append(sig)
    if not out["signals"]:
        out["rejects"].append("no_setup_pattern_completed")
    return out


def load_bars(path=None, raw=None):
    if raw:
        data = json.loads(raw)
    else:
        with open(path) as fh:
            data = json.load(fh)
    if isinstance(data, dict):
        for key in ("bars", "candlesticks", "data", "list"):
            if key in data and isinstance(data[key], list):
                data = data[key]
                break
    bars = []
    for row in data:
        if not isinstance(row, dict):
            continue
        bars.append({
            "time": row.get("time") or row.get("timestamp") or row.get("date"),
            "open": float(row.get("open", row.get("price", 0))),
            "high": float(row.get("high", row.get("price", 0))),
            "low": float(row.get("low", row.get("price", 0))),
            "close": float(row.get("close", row.get("price", 0))),
            "volume": float(row.get("volume", 0) or 0),
        })
    bars.sort(key=lambda b: str(b["time"]))
    return bars


def selftest():
    checks = []

    def case(name, got, want):
        checks.append((name, got == want, got, want))

    def bar(t, o, h, l, c):
        return {"time": t, "open": o, "high": h, "low": l, "close": c, "volume": 1000}

    def drift(n, start, step=0.02):
        """Quiet sideways drift used as filler: never an EXE sign."""
        out = []
        p = start
        for i in range(n):
            out.append(bar("F%02d" % i, p, p + 0.10, p - 0.10, p + 0.02))
            p += step
        return out

    drift_bars = drift(60, 100.0)
    flat = classify(drift_bars)
    case("a quiet tape produces no trade", flat["signals"], [])

    case("a mid-range close is not an EXE sign", exe_sign(bar("X", 100, 103, 99, 101.2))[0], "neutral")
    case("a top-third close is bullish", exe_sign(bar("X", 100, 103, 99, 102.9))[0], "bullish")
    case("a bottom-third close is bearish", exe_sign(bar("X", 100, 103, 99, 99.4))[0], "bearish")

    # §4, k=2: the peak bar holds the group's highest high AND the reference low; the bar after it
    # stays above that low; the current bar is the one that spikes below it and reclaims.
    bull_fs = drift_bars + [bar("P", 101, 105.0, 100.5, 104.9),
                            bar("N", 104.9, 104.8, 100.6, 101.0),
                            bar("C", 101.0, 104.9, 100.0, 104.6)]
    sigs = classify(bull_fs)["signals"]
    case("a reclaimed false break below the peak low classifies as FS",
         sorted(s["class"] for s in sigs)[:1], ["FS-continuation"])
    case("the FS report names its level", any(abs(s.get("level", 0) - 100.5) < 1e-6 for s in sigs), True)

    bear_fs = drift_bars + [bar("P", 103.0, 103.0, 100.0, 100.2),
                            bar("N", 100.2, 102.8, 100.1, 102.5),
                            bar("C", 102.5, 104.0, 100.05, 100.3)]
    sigs = classify(bear_fs)["signals"]
    case("the mirror image fires bearish", any(s["trade_direction"] == "short" for s in sigs), True)

    # §5: a confirmed swing low (pivot at offset 2), then an expansion of >= 4 x ATR(20,exp),
    # with the current bar closing in its top third.
    dr = drift_bars + [bar("S", 100.0, 100.2, 96.0, 96.3),
                       bar("M2", 98.8, 104.0, 98.9, 103.9), bar("C", 103.9, 108.0, 103.8, 107.9)]
    res = classify(dr)
    case("a pivot plus a 4xATR expansion plus a top-third close is a DR",
         any(s["class"] == "DR" for s in res["signals"]), True)
    case("the DR expansion is measured in ATR multiples",
         res["signals"][0]["expansion_in_atr"] >= 4.0 if res["signals"] else False, True)

    tight = drift_bars + [bar("S", 110, 110.4, 109.0, 109.2), bar("C", 109.2, 110.9, 108.9, 110.8)]
    case("a small wiggle is not an expansion, so no DR",
         any(s["class"] == "DR" for s in classify(tight)["signals"]), False)

    levels = price_levels(bar("C", 113.6, 118.0, 113.0, 117.8), 1.0, 104.0, "bull", 0.01, 2.0)
    case("§6 entry zone runs from the 50% retracement to the high plus one tick",
         levels[0], [115.5, 118.01])
    case("§7 offers all three stop placements rather than inventing a precedence",
         sorted(levels[1].keys()), ["atr", "bar", "swing"])

    case("ATR(20, exponential) needs bars and returns a number",
         isinstance(atr_exp(drift_bars), float), True)
    case("flow follows the 50 SMA (§8)", flow(drift(60, 100.0, 0.05))[0], "up")

    return checks


def main(argv=None):
    ap = argparse.ArgumentParser(description="PAM/sRMX M15 setup classifier (STRATEGY.md §3-§8)")
    src = ap.add_mutually_exclusive_group()
    src.add_argument("--bars", help="JSON file of bars, newest order not required")
    src.add_argument("--bars-json", help="JSON bars inline")
    src.add_argument("--selftest", action="store_true")
    ap.add_argument("--tick", type=float, default=TICK_DEFAULT)
    ap.add_argument("--stop-mode", default="bar", choices=["bar", "swing", "atr"])
    ap.add_argument("--target-rr", type=float, default=2.0)
    ap.add_argument("--ticker", default=None)
    args = ap.parse_args(argv)

    if args.selftest:
        checks = selftest()
        failures = sum(1 for _, ok, _, _ in checks if not ok)
        for name, ok, got, want in checks:
            print("%s %s" % ("PASS" if ok else "FAIL", name))
            if not ok:
                print("     got=%r want=%r" % (got, want))
        print("%d checks, %d failed" % (len(checks), failures))
        return 1 if failures else 0

    bars = load_bars(args.bars, args.bars_json)
    if not bars:
        ap.error("no bars supplied: use --bars FILE or --bars-json JSON (stdin is also read)")
    result = classify(bars, args.tick, args.stop_mode, args.target_rr)
    if args.ticker:
        result["ticker"] = args.ticker.upper().replace("US.", "")
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
