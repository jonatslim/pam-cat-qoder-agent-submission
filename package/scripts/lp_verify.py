#!/usr/bin/env python3
"""N113 (A): decide from bars alone whether an unbreached higher-timeframe swing level backs a candidate.

This is the thing that was supposed to produce `book: strict`. Until it existed the pipeline could only
ever answer `loose`, and compliance.py's `book == strict` gate turned that into zero trades for two
sessions — see CONTEST_PLAN D3 as amended 2026-11-20 and PENDING N113.

The rule is the one the gate had been writing in prose (2026-11-19 shards: "daily 250 bars, H1 370 bars,
3-bar pivots, breach test including the forming bar") and the wording skills/pam-lp-levels already commits
to for "near": the bar's range intersects the level, or the close sits within 1 × ATR20 of it. Nothing here
is discretionary — the same bars in give the same verdict out on any machine.

Why it is a script and not a turn: CONTEST_PLAN §5.2 forbids indicator math inside an agent turn, and the
prose version got this wrong under time pressure — it first reported false confluence on AMD and SNDK by
dropping the forming H1 bar, then flipped to "no live level" for all five names.

Data calls stay outside this file. `pam-1-scan` pulls daily and H1 klines for the few candidates and lets
the harness write the answers to disk; this reads them through the same pointer/harvest path
scripts/scan_slice.py already uses (imported, not reimplemented), so no payload is ever transcribed.

    python3 scripts/lp_verify.py --selftest
    python3 scripts/lp_verify.py --candidates <HHMM-candidates.json> \
        --out <HHMM-candidates-lp.json> [--daily GLOB] [--h1 GLOB] [--m15 GLOB] [--no-harvest]
"""

import argparse
import copy
import json
import os
import statistics
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

# Reused, not rewritten: the answer-file reading and bar normalisation W-speed built for the M15 slice.
import glob  # noqa: E402
from scan_slice import (HARVEST_DIRS, _expand, _find_klines, _load_json, normalise_bars,  # noqa: E402
                        payload_code, resolve_pointers)

WING = 3                  # "3-bar pivots": three bars on each side must sit strictly inside
TOLERANCE_ATR = 1.0       # skills/pam-lp-levels, "Near an LP": within 1 ATR(20)
DAILY = "daily"
H1 = "H1"
M15 = "M15"
STALE_SERIES_MS = 10 * 86400 * 1000
MIN_BARS = {DAILY: 60, H1: 60, M15: 20}   # 250 and 370 are what the roles pull; this is the refuse floor
NOTE_DETAIL_LIMIT = 5     # past this many skipped files one counted note replaces the list


def to_ms(value):
    """Normalise a bar timestamp: moomoo answers some endpoints in seconds and others in milliseconds, and
    a 2026-era number says which it is by its own magnitude. Everything downstream works in milliseconds."""
    value = float(value)
    return int(value * 1000 if value < 1e11 else value)


def as_ms(bars):
    """scan_slice hands back moomoo's own unit, and moomoo is not consistent: `quote_history_kline` stamps
    milliseconds while other endpoints stamp seconds. Everything in this file works in milliseconds."""
    for bar in bars:
        bar["time"] = to_ms(bar["time"])
    return bars


def timeframe(bars):
    """Name a series by its own median bar spacing, so a daily and an H1 answer for the same code cannot
    be confused — the payload carries no timeframe field worth trusting."""
    if len(bars) < 3:
        return None
    steps = sorted(bars[i + 1]["time"] - bars[i]["time"] for i in range(len(bars) - 1))
    median = steps[len(steps) // 2] / 1000.0
    if median >= 20 * 3600:
        return DAILY
    if 35 * 60 <= median < 3 * 3600:
        return H1
    if 5 * 60 <= median < 35 * 60:
        return M15
    return None


def pivot_index(bars, wing=WING):
    """(index, 'high'|'low') for confirmed 3-bar pivots: strictly beyond `wing` bars on both sides.

    The forming bar can never be a pivot — it has no three bars after it — which is what makes a verified
    level older than the signal, the thing pam-lp-levels asks for and scan.py's 6-bar lookback cannot give."""
    highs = [b["high"] for b in bars]
    lows = [b["low"] for b in bars]
    out = []
    for i in range(wing, len(bars) - wing):
        window = list(range(i - wing, i)) + list(range(i + 1, i + 1 + wing))
        if all(highs[i] > highs[j] for j in window):
            out.append((i, "high"))
        if all(lows[i] < lows[j] for j in window):
            out.append((i, "low"))
    return out


def live_levels(bars, side, wing=WING):
    """Unbreached pivots of one kind. A level dies the moment ANY later bar prints beyond it, and "later"
    includes the still-forming bar: that one clause is what the gate's prose kept missing."""
    out = []
    for i, kind in pivot_index(bars, wing):
        if kind != side:
            continue
        later = bars[i + 1:]
        breached = (max(b["high"] for b in later) > bars[i]["high"]) if side == "high" \
            else (min(b["low"] for b in later) < bars[i]["low"])
        if not breached:
            out.append({"index": i, "side": side,
                        "price": bars[i]["high"] if side == "high" else bars[i]["low"],
                        "time": bars[i]["time"], "age_bars": len(bars) - 1 - i})
    return out


def reference_bar(bars, at_ms):
    """The HTF bar the signal sits in — for H1 that is usually the bar still forming, and it is counted."""
    chosen = None
    for bar in bars:
        if bar["time"] <= at_ms:
            chosen = bar
        else:
            break
    if chosen is None and bars:
        chosen = bars[0]
    return chosen


def proximity(level, high, low, close, atr):
    """-> (qualifies, distance_in_atr, method), exactly as pam-lp-levels states it: range intersection
    first, else the close within 1 ATR(20). Distance is 0.0 on an intersect so ties break on timeframe."""
    if low <= level <= high:
        return True, 0.0, "range_intersects_level"
    if not atr or atr <= 0:
        return False, None, "atr20_unavailable"
    distance = abs(level - close) / atr
    return distance <= TOLERANCE_ATR, round(distance, 4), "close_within_atr"


def signal_reference(candidate, m15_bars):
    """The bar the rule is measured on. Prefer the M15 signal bar itself; fall back to the candidate's own
    priced entry and say so — a missing answer file must never silently change the geometry."""
    at = to_ms(candidate.get("signal_bar_time_key_ms") or 0)
    if m15_bars:
        bar = reference_bar(m15_bars, at) if at else m15_bars[-1]
        if bar:
            return {"high": bar["high"], "low": bar["low"], "close": bar["close"],
                    "time": bar["time"], "source": M15 + "_signal_bar"}
    entry = candidate.get("entry")
    if entry is None:
        return None
    return {"high": float(entry), "low": float(entry), "close": float(entry),
            "time": at or None, "source": "candidate_entry_no_m15_bars"}


def read_atr20(candidate, m15_bars):
    """ATR20(M15) as the scan measured it, else mean(high-low) of the last 20 M15 bars — the same proxy
    N6 used for a size cap. Fewer than 20 bars is no ATR20 at all: a shorter window would quietly widen
    the tolerance, so the answer says `unavailable` and only an intersection can qualify."""
    value = candidate.get("atr20")
    if value not in (None, "", 0):
        return float(value), "candidate_atr20"
    tail = list(m15_bars or [])[-20:]
    if len(tail) == 20:
        return round(statistics.mean(b["high"] - b["low"] for b in tail), 6), "mean_high_low_of_m15_bars"
    return None, "unavailable"


def verify_candidate(candidate, series):
    """One candidate -> the verdict block. `series` is {timeframe: bars}; a short or missing frame is
    noted and left untested, never guessed at, and a candidate with nothing to test stays loose."""
    direction = str(candidate.get("direction") or "").lower()
    side = {"long": "low", "short": "high"}.get(direction)
    out = {"symbol": candidate.get("symbol"), "ticker": candidate.get("ticker"),
           "direction": direction or None, "setup_class": candidate.get("setup_class"),
           "signal_bar_time_key_ms": candidate.get("signal_bar_time_key_ms"),
           "levels_tested": {}, "nearest_live": {}, "notes": []}
    if side is None:
        return dict(out, verdict="loose", lp_verified=False, book="loose", reason="direction_unusable")
    ref = signal_reference(candidate, series.get(M15))
    if ref is None:
        return dict(out, verdict="loose", lp_verified=False, book="loose", reason="signal_bar_unavailable")
    atr, atr_source = read_atr20(candidate, series.get(M15))
    out.update(atr20=atr, atr20_source=atr_source, signal_bar=ref)
    if atr is None:
        out["notes"].append("no ATR20 from the candidate or M15 bars: only a range intersection can qualify")

    best = None
    for name in (DAILY, H1):        # daily first, so a tie is won by the higher timeframe by construction
        bars = sorted(series.get(name) or [], key=lambda b: b["time"])
        if len(bars) < MIN_BARS[name]:
            out["notes"].append("%s bars=%d below the %d-bar floor: not tested%s"
                                % (name, len(bars), MIN_BARS[name],
                                   " (0 bars usually means the answer came back INLINE, not as a file: a daily pull "
                                   "with a `start` is small enough to stay inline; repull daily with num 250 and NO "
                                   "start)" if not bars else ""))
            out["levels_tested"][name] = {"bars": len(bars)}
            continue
        # 2026-11-20 flow test: the identical `end=<today> num=370` H1 pull once returned 2026-03-16..05-29
        # (a six-month-old window, has_more true) and once the latest bars. A stale series would put "live"
        # levels months out of date, so a series that stops long before the signal bar is untested, not used.
        if ref["time"] and bars[-1]["time"] < ref["time"] - STALE_SERIES_MS:
            out["notes"].append("%s series is stale: last bar %s is more than 10 days before the signal bar: not tested"
                                % (name, bars[-1]["time"]))
            out["levels_tested"][name] = {"bars": len(bars), "stale": True}
            continue
        live = live_levels(bars, side)
        out["levels_tested"][name] = {"bars": len(bars), "live_levels_of_side": len(live),
                                      "pivot_window": WING}
        if live:
            nearest = min(live, key=lambda l: abs(l["price"] - ref["close"]))
            out["nearest_live"][name] = {"price": nearest["price"], "age_bars": nearest["age_bars"],
                                         "distance_atr": (round(abs(nearest["price"] - ref["close"]) / atr, 4)
                                                          if atr else None)}
        htf_bar = reference_bar(bars, ref["time"] or bars[-1]["time"])
        for level in live:
            qualifies, distance, method = proximity(level["price"], ref["high"], ref["low"],
                                                    ref["close"], atr)
            if not qualifies:
                continue
            scored = dict(level, distance_atr=distance, method=method, source=name,
                          htf_bar_time=htf_bar["time"] if htf_bar else None,
                          htf_bar_high=htf_bar["high"] if htf_bar else None,
                          htf_bar_low=htf_bar["low"] if htf_bar else None,
                          htf_bar_is_forming=bool(htf_bar and htf_bar is bars[-1]))
            if best is None or scored["distance_atr"] < best["distance_atr"]:
                best = scored

    strict = best is not None
    out.update(verdict="strict" if strict else "loose", lp_verified=strict,
               lp_level=best["price"] if strict else None,
               lp_source=best["source"] if strict else None,
               lp_distance_atr=best["distance_atr"] if strict else None,
               lp_method=best["method"] if strict else None,
               lp_pivot_age_bars=best["age_bars"] if strict else None,
               lp_pivot_time=best["time"] if strict else None,
               lp_htf_bar_is_forming=best["htf_bar_is_forming"] if strict else None,
               book="strict" if strict else "loose")
    if not strict and not out["notes"]:
        out["notes"].append("no live unbreached %s swing of daily/H1 intersects the signal bar or sits "
                            "within %g x ATR20 of it" % (side, TOLERANCE_ATR))
    out["rule"] = ("3-bar pivots, breach test including the forming bar, level intersects the signal bar "
                   "range or the close within 1 x ATR20(M15) — skills/pam-lp-levels plus the gate prose of "
                   "2026-11-19")
    return out


def label_candidates(candidates, series_by_code, notes=None):
    """Rewrite the scan's candidate list with the LP verdict folded in. Every original field is preserved;
    only `book` and the `lp_*` keys change, so a reader of the old file shape still sees the same candidate."""
    notes = notes if notes is not None else []
    out = []
    for candidate in candidates:
        code = str(candidate.get("symbol") or candidate.get("ticker") or "").upper()
        series = series_by_code.get(code) or {}
        verdict = verify_candidate(candidate, series)
        row = copy.deepcopy(candidate)
        row["book"] = verdict["book"]
        row["lp_verified"] = verdict["lp_verified"]
        for key in ("lp_level", "lp_source", "lp_distance_atr", "lp_method", "lp_pivot_age_bars",
                    "lp_pivot_time", "atr20", "atr20_source"):
            row[key] = verdict.get(key)
        row["lp_verdict"] = {k: v for k, v in verdict.items()
                             if k not in ("symbol", "ticker", "direction", "book", "setup_class",
                                          "signal_bar_time_key_ms")}
        if not series:
            notes.append("%s: no higher-timeframe bars harvested, stays loose" % code)
        out.append(row)
    return out


HARVEST_NAMES = ("moomoo-mcp_quote_cur_kline", "moomoo-mcp_quote_history_kline", "mcp_")


def harvest_files(dirs=None):
    """EVERY externalised kline answer file in the harness temp dirs, newest last.

    N131: this used to call scan_slice.harvest, which (a) looked only for tool-named files, but the lead's
    answers are anonymous /tmp/tool-outputs/mcp_<hash>.txt, and (b) keeps ONE file per code, so a name's
    daily and H1 answers would have displaced each other and its M15 file. The 2026-11-20 dry run therefore
    read 0 bars for both candidates ("0 strict / 2 loose", `codes_with_series: []`) although all four history
    pulls had succeeded. Every file is returned; the timeframe bucket in load_series does the de-duplication.
    """
    found = {}
    for pattern in dirs or HARVEST_DIRS:
        for root in _expand(pattern):
            if not os.path.isdir(root):
                continue
            for name in HARVEST_NAMES:
                for path in glob.glob(os.path.join(root, name + "*")):
                    try:
                        found[path] = os.path.getmtime(path)
                    except OSError:
                        continue
    return [path for path, _ in sorted(found.items(), key=lambda kv: kv[1])]


def load_series(patterns, codes=None, notes=None, use_harvest=True, harvest_dirs=None):
    """{code: {timeframe: bars}} from answer files, shard pointers and/or the harness temp dir.

    `resolve_pointers` is scan_slice's, so a shard that only names its data files is followed to the answer
    itself; the label it hands back is that answer's path, which is where the requested symbol lives (the
    payload carries no symbol field at all), and an answer that is not on disk reports itself instead of
    quietly disappearing."""
    notes = notes if notes is not None else []
    paths = []
    for pattern in patterns:
        # `resolve_pointers` follows a path only when it is absolute, so a relative answer file would
        # silently load zero bars and the verdict would blame the 60-bar floor. Say which is true.
        hit = [os.path.abspath(path) for path in _expand(pattern)]
        if not hit:
            notes.append("%s matched no file: no bars read from it" % pattern)
        paths.extend(hit)
    if use_harvest:
        paths.extend(path for path in harvest_files(harvest_dirs) if path not in paths)
    by_code = {}
    # The harness temp dir is shared with every other session on the machine, so a production scan's 100+
    # anonymous `quote_cur_kline` dumps land in here. They must be skipped, but one note each buries the
    # notes array the gate reads, so per-file detail is kept only while the list stays short.
    anon, empty = [], []
    resolved = [(label, doc) for path in paths for label, doc in resolve_pointers(path)]
    # `quote_history_kline` rows carry the company `name` but NO `code` (the symbol exists only in the request),
    # while the scan's `quote_cur_kline` rows carry both. So a name -> code map from every answer that has both
    # identifies the history answers by content, with no help needed from the agent (N131).
    name_to_code = {}
    for label, doc in resolved:
        for row in (_find_klines(doc) or [])[:1]:
            if isinstance(row, dict) and row.get("code") and row.get("name"):
                name_to_code.setdefault(str(row["name"]), str(row["code"]).upper())
    for label, doc in resolved:
        raw = _find_klines(doc) or []
        bars = as_ms(normalise_bars(raw))
        if not bars:
            empty.append(os.path.basename(label))
            continue
        # The symbol comes from the rows' own `code`, else the file name; failing both, from the company
        # `name` via the map above. A file that matches none of them must never be guessed at.
        code = str(payload_code(raw, label) or "").upper()
        if not code and raw and isinstance(raw[0], dict):
            code = name_to_code.get(str(raw[0].get("name")), "")
        if not code:
            anon.append(os.path.basename(label))
            continue
        if codes and code not in codes:
            continue
        name = timeframe(bars)
        if name is None:
            notes.append("%s: bar spacing matches no known timeframe, skipped" % code)
            continue
        bucket = by_code.setdefault(code, {})
        # A re-pull of the same frame wins, but never one that is shorter than what we already hold.
        if name not in bucket or len(bars) >= len(bucket[name]):
            bucket[name] = bars
    for kind, plural, names in (("carries no symbol, skipped", "carry no symbol, skipped", anon),
                                ("holds no kline rows", "hold no kline rows", empty)):
        if not names:
            continue
        if len(names) <= NOTE_DETAIL_LIMIT:
            notes.extend("%s %s" % (name, kind) for name in names)
        else:
            notes.append("%d harvested files %s, first %s" % (len(names), plural, names[0]))
    return by_code


def read_candidates(path):
    with open(path) as fh:
        doc = json.load(fh)
    if isinstance(doc, dict):
        for key in ("candidates", "signals", "rows"):
            if isinstance(doc.get(key), list):
                return doc[key]
        raise SystemExit("%s holds no candidate list under candidates/signals/rows" % path)
    if isinstance(doc, list):
        return doc
    raise SystemExit("%s is neither a candidate list nor a shard holding one" % path)


def support(values, step_s, end, span=3.0):
    """One bar per value with the value as the bar's LOW, newest bar last. A dip in `values` is therefore
    a swing low and can never read as a swing high; the times run backwards from `end` so the final bar is
    the still-forming one, which is the case the prose gate kept getting wrong."""
    step = step_s * 1000
    return [{"time": end - (len(values) - 1 - i) * step, "open": v + span, "high": v + 2 * span,
             "low": v, "close": v + span, "volume": 1} for i, v in enumerate(values)]


def resistance(values, step_s, end, span=3.0):
    """Same, value as the bar's HIGH: a bump is a swing high."""
    step = step_s * 1000
    return [{"time": end - (len(values) - 1 - i) * step, "open": v - span, "high": v,
             "low": v - 2 * span, "close": v - span, "volume": 1} for i, v in enumerate(values)]


def _dip(values, index, level, guard):
    values[index] = level
    for offset in range(-WING, WING + 1):
        if offset and 0 <= index + offset < len(values):
            values[index + offset] = guard
    return values


def m15_window(close, atr, end, n=60, widen_last_to=None):
    """The M15 signal bars: 0.1 x ATR tall, so a level a full ATR away cannot accidentally intersect it.
    `widen_last_to` reaches the last bar down to that price to test intersection on purpose."""
    step = 900 * 1000
    bars = [{"time": end - (n - 1 - i) * step, "open": close, "high": close + 0.05 * atr,
             "low": close - 0.05 * atr, "close": close, "volume": 1} for i in range(n)]
    if widen_last_to is not None:
        bars[-1]["low"] = widen_last_to
    return bars


def selftest():
    """Synthetic bars only — no network, no broker, no clock. Each case tests one clause of the rule."""
    checks = []

    def case(name, got, want):
        checks.append((name, got == want, got, want))

    END = 1_795_100_100_000           # a Thursday afternoon H1 bar; the absolute date is irrelevant
    CLOSE, ATR, LEVEL = 95.6, 1.0, 95.0
    lows = _dip([99.0] * 80, 20, LEVEL, 97.0)
    swing_low_h1 = support(lows, 3600, END)
    highs = _dip([101.0] * 80, 30, 105.0, 103.0)
    swing_high_h1 = resistance(highs, 3600, END)
    daily_low = support(_dip([99.0] * 250, 100, LEVEL, 97.0), 86400, END)
    m15 = m15_window(CLOSE, ATR, END)
    long_c = {"symbol": "US.X", "ticker": "X", "direction": "long", "entry": CLOSE, "atr20": ATR,
              "signal_bar_time_key_ms": END}
    short_c = {"symbol": "US.X", "ticker": "X", "direction": "short", "entry": 105.6, "atr20": ATR,
               "signal_bar_time_key_ms": END}

    case("pivot finder sees exactly the one level the test planted",
         pivot_index(swing_low_h1), [(20, "low")])
    case("a swing low nothing has traded through is live",
         [(l["price"], l["age_bars"]) for l in live_levels(swing_low_h1, "low")], [(LEVEL, 59)])

    got = verify_candidate(long_c, {H1: swing_low_h1, M15: m15})
    case("close within 1 ATR of a live HTF swing low -> strict",
         (got["book"], got["lp_verified"], got["lp_level"], got["lp_source"], got["lp_distance_atr"],
          got["lp_method"]), ("strict", True, LEVEL, H1, 0.6, "close_within_atr"))
    case("and the HTF bar it was measured on is the one still forming",
         got["lp_htf_bar_is_forming"], True)

    intersect = verify_candidate(long_c, {H1: swing_low_h1, M15: m15_window(CLOSE, ATR, END,
                                                                           widen_last_to=LEVEL)})
    case("a signal bar whose range intersects the level reads as distance 0.0",
         (intersect["lp_method"], intersect["lp_distance_atr"], intersect["lp_verified"]),
         ("range_intersects_level", 0.0, True))

    far = verify_candidate(dict(long_c, atr20=0.1), {H1: swing_low_h1, M15: m15_window(CLOSE, 0.1, END)})
    case("the same level 6 ATR away is not confluence",
         (far["book"], far["lp_verified"], far["lp_level"], far["nearest_live"][H1]["distance_atr"]),
         ("loose", False, None, 6.0))

    forming = [dict(b) for b in swing_low_h1]
    forming[-1]["low"] = 94.0
    case("a breach by the forming bar takes the level out", live_levels(forming, "low"), [])
    case("so the candidate that would have touched it stays loose",
         verify_candidate(long_c, {H1: forming, M15: m15})["book"], "loose")

    earlier = support(_dip(_dip([99.0] * 80, 20, LEVEL, 97.0), 50, 94.0, 93.0), 3600, END)
    case("a breach by a closed bar long before the signal takes it out too",
         live_levels(earlier, "low"), [])
    case("and it died because of the breach, not because the pivot was never confirmed",
         (20, "low") in pivot_index(earlier), True)

    case("a swing high is not support for a long",
         verify_candidate(long_c, {H1: swing_high_h1, M15: m15})["book"], "loose")
    case("the same swing high is resistance for a short",
         verify_candidate(short_c, {H1: swing_high_h1,
                                    M15: m15_window(105.6, ATR, END)})["lp_level"], 105.0)

    two = support(_dip(_dip([99.0] * 80, 20, LEVEL, 97.0), 45, 96.0, 97.5), 3600, END)
    case("with two live levels the nearer one is the answer, and it is deterministic",
         [verify_candidate(long_c, {H1: two, M15: m15})["lp_level"] for _ in range(3)] +
         [verify_candidate(long_c, {H1: two, M15: m15})["lp_distance_atr"]],
         [96.0] * 3 + [0.4])
    case("a tie in distance between the two frames is won by the higher one",
         verify_candidate(dict(long_c, atr20=6.0),
                          {H1: swing_low_h1, DAILY: daily_low, M15: m15})["lp_source"], DAILY)

    case("a frame below the bar floor is reported untested, never guessed at",
         verify_candidate(long_c, {H1: swing_low_h1[:10], DAILY: daily_low,
                                   M15: m15})["notes"], ["H1 bars=10 below the 60-bar floor: not tested"])
    nodraw = verify_candidate({"symbol": "US.X", "direction": "long", "entry": LEVEL,
                               "signal_bar_time_key_ms": END}, {H1: swing_low_h1})
    case("so the no-ATR candidate that sits on the level is still strict",
         (nodraw["book"], nodraw["lp_method"], nodraw["atr20_source"]),
         ("strict", "range_intersects_level", "unavailable"))
    case("no signal bar and no priced entry says so",
         verify_candidate({"symbol": "US.X", "direction": "long"}, {})["reason"],
         "signal_bar_unavailable")
    case("a candidate with no direction says so",
         verify_candidate({"symbol": "US.X", "direction": None}, {})["reason"], "direction_unusable")
    case("no M15 bars falls back to the priced entry and records that it did",
         verify_candidate(long_c, {H1: swing_low_h1})["signal_bar"]["source"],
         "candidate_entry_no_m15_bars")

    case("a series is named by its own bar spacing",
         (timeframe(swing_low_h1), timeframe(daily_low), timeframe(m15), timeframe(m15[:2])),
         (H1, DAILY, M15, None))
    case("seconds and milliseconds both read",
         (to_ms(1_795_100_100), to_ms(END)), (END, END))

    row = {"symbol": "US.X", "ticker": "X", "direction": "long", "book": "loose", "entry": CLOSE,
           "atr20": ATR, "target": 97.0, "stop": 94.6, "setup_class": "pullback",
           "signal_bar_time_key_ms": END}
    labelled = label_candidates([row], {"US.X": {H1: swing_low_h1, M15: m15}})
    case("the labelled row keeps every scan field and gains the label",
         (labelled[0]["book"], labelled[0]["lp_verified"], labelled[0]["stop"], labelled[0]["target"],
          labelled[0]["setup_class"], labelled[0]["lp_distance_atr"]),
         ("strict", True, 94.6, 97.0, "pullback", 0.6))
    silent = []
    kept = label_candidates([row], {}, silent)
    case("a candidate with nothing to test stays loose, is not dropped, and says why",
         (kept[0]["book"], len(kept), silent),
         ("loose", 1, ["US.X: no higher-timeframe bars harvested, stays loose"]))
    case("the scan's own list is never mutated", row["book"], "loose")

    import tempfile
    with tempfile.TemporaryDirectory() as td:
        def write_answer(name, bars):
            path = os.path.join(td, name)
            with open(path, "w") as fh:
                json.dump({"ret_code": 0, "ret_msg": "success", "data": {"kline_list": [
                    {"symbol": "US.X", "time_key": int(b["time"] // 1000), "open": b["open"],
                     "high": b["high"], "low": b["low"], "close": b["close"],
                     "volume": b["volume"]} for b in bars]}}, fh)
            return path

        h1_path = write_answer("moomoo-mcp_quote_history_kline_US.X_hhhh.json", swing_low_h1)
        m15_path = write_answer("moomoo-mcp_quote_cur_kline_US.X_mmmm.json", m15)
        pointer = os.path.join(td, "shard.json")
        with open(pointer, "w") as fh:
            json.dump({"file_path": h1_path}, fh)
        loaded = load_series([h1_path, pointer, m15_path], codes={"US.X"}, use_harvest=False)
        case("answer files resolve through the pointer path and both frames land on the code",
             (sorted(loaded["US.X"]), len(loaded["US.X"][H1]), len(loaded["US.X"][M15])),
             ([H1, M15], 80, 60))
        case("and the verdict from harvested files matches the one from memory",
             verify_candidate(long_c, loaded["US.X"])["lp_level"], LEVEL)
        via_pointer = load_series([pointer], codes={"US.X"}, use_harvest=False)
        case("a shard pointer binds the answer it names, not the shard's own filename",
             (list(via_pointer), sorted(via_pointer["US.X"]), len(via_pointer["US.X"][H1])),
             (["US.X"], [H1], 80))
        stray = write_answer("unlabelled_payload.json", swing_low_h1)
        stray_notes = []
        case("an answer whose name carries no symbol is skipped, never guessed at",
             (load_series([stray], notes=stray_notes, use_harvest=False), stray_notes),
             ({}, ["unlabelled_payload.json carries no symbol, skipped"]))

    # The 19 Nov rejections, rebuilt from the numbers already in the decision log's own text.
    mu_atr = 10.7422
    mu_v = verify_candidate({"symbol": "US.MU", "ticker": "MU", "direction": "long", "atr20": mu_atr,
                             "signal_bar_time_key_ms": END},
                            {DAILY: support(_dip([750.576] * 250, 40, 695.01, 700.0), 86400, END),
                             M15: m15_window(750.576, mu_atr, END)})
    case("MU 15:45: the only live daily level is 5.17 ATR under the signal bar, so loose",
         (mu_v["book"], mu_v["nearest_live"][DAILY]["price"],
          round(mu_v["nearest_live"][DAILY]["distance_atr"], 2)), ("loose", 695.01, 5.17))

    jnj_high = _dip(_dip([267.0] * 200, 120, 273.96, 272.0), 150, 274.305, 275.0)
    jnj_v = verify_candidate({"symbol": "US.JNJ", "ticker": "JNJ", "direction": "short", "atr20": 1.6,
                              "signal_bar_time_key_ms": END},
                             {H1: resistance(jnj_high, 3600, END), M15: m15_window(267.26, 1.6, END)})
    case("JNJ 15:45: the 273.96 pivot was taken out by the 274.305 higher high, so no live level",
         (jnj_v["book"], jnj_v["levels_tested"][H1]["live_levels_of_side"]), ("loose", 0))

    meta_v = verify_candidate({"symbol": "US.META", "ticker": "META", "direction": "long", "atr20": 4.4,
                               "signal_bar_time_key_ms": END},
                              {DAILY: support([629.0] * 250, 86400, END), M15: m15_window(629.06, 4.4, END)})
    case("META 18 Nov: a flat daily series has no pivot at all, so the loose label was honest",
         (meta_v["book"], meta_v["levels_tested"][DAILY]["live_levels_of_side"]), ("loose", 0))

    wmt_v = verify_candidate({"symbol": "US.WMT", "ticker": "WMT", "direction": "long", "atr20": 0.72,
                              "signal_bar_time_key_ms": END},
                             {H1: support(_dip([125.6] * 200, 30, 121.0, 123.0), 3600, END),
                              M15: m15_window(125.61, 0.72, END)})
    case("WMT 18 Nov: 6.4 ATR from the one live level, loose then and tradeable now",
         (wmt_v["book"], wmt_v["lp_verified"], wmt_v["nearest_live"][H1]["price"]), ("loose", False, 121.0))
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        def cap_for(books, cap="4"):
            path = os.path.join(tmp, "p.csv")
            with open(path, "w") as fh:
                fh.write("key,value\nbooks_allowed,%s\ngate_max_candidates,%s\n" % (books, cap))
            return strict_only_cap(path)
        case("strict-only params give the gate cap", cap_for("strict"), 4)
        case("loose still allowed means no filtering", cap_for("strict|loose"), None)
        case("no params file means no filtering", strict_only_cap(None), None)
    return checks


def strict_only_cap(params_path):
    """None while a loose book may trade (or no params given); else the gate cap for the strict survivors."""
    if not params_path or not os.path.exists(params_path):
        return None
    import csv
    vals = {}
    with open(params_path) as fh:
        for row in csv.DictReader(fh):
            vals[(row.get("key") or row.get("parameter") or "").strip()] = (row.get("value") or "").strip()
    books = {b.strip() for b in (vals.get("books_allowed") or "strict|loose").replace(",", "|").split("|")}
    if "loose" in books:
        return None
    try:
        return int(float(vals.get("gate_max_candidates") or 0))
    except ValueError:
        return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="LP confluence verdict for scan candidates (N113/A)")
    ap.add_argument("--candidates", help="the scan stage's candidate JSON")
    ap.add_argument("--out", help="where to write the labelled candidate list (default: stdout only)")
    ap.add_argument("--daily", action="append", default=[],
                    help="answer file / glob / pointer text for the daily series; the harness temp dir is "
                         "read as well unless --no-harvest")
    ap.add_argument("--h1", action="append", default=[], help="same, for the H1 series")
    ap.add_argument("--m15", action="append", default=[], help="same, for the signal bar itself")
    ap.add_argument("--no-harvest", action="store_true", help="read only the files named here")
    ap.add_argument("--params", default=None,
                    help="pam_params.csv: when books_allowed has no loose book, only strict rows are kept and "
                         "they are capped at gate_max_candidates (the gate never sees a loose row)")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)

    if args.selftest:
        checks = selftest()
        bad = sum(1 for _, ok, _, _ in checks if not ok)
        for name, ok, got, want in checks:
            print("%s %s" % ("PASS" if ok else "FAIL", name))
            if not ok:
                print("     got=%r\n    want=%r" % (got, want))
        print("%d checks, %d failed" % (len(checks), bad))
        return 1 if bad else 0

    if not args.candidates:
        ap.error("--candidates is required outside --selftest")
    candidates = read_candidates(args.candidates)
    notes = []
    wanted = {str(c.get("symbol") or c.get("ticker") or "").upper() for c in candidates}
    wanted.discard("")
    series = load_series(args.daily + args.h1 + args.m15, codes=wanted, notes=notes,
                         use_harvest=not args.no_harvest)
    labelled = label_candidates(candidates, series, notes)
    strict = [row for row in labelled if row["book"] == "strict"]
    all_labelled = labelled
    filtering = strict_only_cap(args.params)
    deferred = []
    if filtering is not None:
        cap = filtering
        kept = strict[:cap] if cap > 0 else strict
        deferred = [{"symbol": r.get("symbol"), "book": r["book"],
                     "why": "loose" if r["book"] != "strict" else "gate_max_candidates"}
                    for r in all_labelled if r not in kept]
        labelled = kept
    result = {"schema": 1, "kind": "lp_verify", "generated_at": datetime.now(timezone.utc).isoformat(),
              "rule": "3-bar pivots, unbreached including the forming bar, signal range intersects or "
                      "close within 1 x ATR20(M15); daily and H1 both tested, ties go to the higher frame",
              "wing": WING, "tolerance_atr": TOLERANCE_ATR, "min_bars": MIN_BARS,
              "candidates_in": len(candidates), "strict": len(strict),
              "loose": len(labelled) - len(strict), "codes_with_series": sorted(series),
              "notes": notes, "candidates": labelled,
              "strict_only": filtering is not None, "deferred_not_gated": deferred,
              "verdicts": {str(row.get("ticker") or row.get("symbol") or ""): row["book"]
                           for row in all_labelled}}
    text = json.dumps(result, indent=2, sort_keys=True)
    if args.out:
        parent = os.path.dirname(os.path.abspath(args.out))
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(args.out, "w") as fh:
            fh.write(text + "\n")
        print("wrote %s: %d strict / %d loose of %d%s"
              % (args.out, len(strict), len(all_labelled) - len(strict), len(candidates),
                 "; strict-only: %d go to the gate, %d dropped or deferred" % (len(labelled), len(deferred))
                 if filtering is not None else ""))
    else:
        print(text)
    for row in all_labelled:
        verdict = row["lp_verdict"]
        print("  %-7s %-5s %-6s %-10s %-6s %s"
              % (str(row.get("ticker") or row.get("symbol") or ""), row["direction"], row["book"],
                 verdict.get("lp_level"), verdict.get("lp_distance_atr"),
                 "; ".join(str(n) for n in verdict.get("notes") or [])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
