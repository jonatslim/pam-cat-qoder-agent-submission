#!/usr/bin/env python3
"""Fold immutable broker observations into daily and portfolio trading halts."""

import hashlib
import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")


def instant(value):
    if not isinstance(value, str):
        raise ValueError("invalid risk timestamp")
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("risk timestamp requires an offset")
    return result.astimezone(timezone.utc)


def amount(value):
    if isinstance(value, bool):
        raise ValueError("invalid risk amount")
    result = Decimal(str(value))
    if not result.is_finite():
        raise ValueError("invalid risk amount")
    return result


def identity(record):
    return hashlib.sha256(json.dumps(record, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def load_records(directory):
    paths = sorted(Path(directory).glob("risk-*.json"))
    if not paths:
        raise ValueError("risk journal missing; initialise from verified broker evidence")
    records = []
    for path in paths:
        record = json.loads(path.read_text())
        if not isinstance(record, dict):
            raise ValueError("invalid risk observation")
        if path.stem != "risk-" + identity(record):
            raise ValueError("risk journal hash mismatch: " + path.name)
        records.append(record)
    return records


def save_record(directory, record):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / ("risk-" + identity(record) + ".json")
    try:
        with path.open("x") as output:
            json.dump(record, output, indent=2, sort_keys=True)
            output.write("\n")
    except FileExistsError:
        if json.loads(path.read_text()) != record:
            raise ValueError("conflicting risk observation")
    return str(path)


def assess(records, current, params, calendar, now):
    daily_limit = amount(params["daily_loss_fraction"])
    portfolio_limit = amount(params["portfolio_drawdown_fraction"])
    if not 0 < daily_limit < 1 or not 0 < portfolio_limit < 1:
        raise ValueError("invalid drawdown limits")
    if not records or any(not isinstance(r, dict) for r in records):
        raise ValueError("risk journal missing or invalid")
    if sum(r.get("kind") == "bootstrap" for r in records) != 1:
        raise ValueError("risk journal requires exactly one verified bootstrap")
    unique = {identity(record): record for record in records}
    persisted = identity(current) in unique
    unique[identity(current)] = current
    ordered = sorted(unique.values(), key=lambda record: (instant(record["captured_at"]), identity(record)))
    if ordered[0].get("kind") != "bootstrap":
        raise ValueError("risk observation predates bootstrap")
    peak = amount(params["contest_initial_capital"])
    openings, daily_trips = {}, {}
    portfolio_trip = None
    for record in ordered:
        day = instant(record["captured_at"]).astimezone(ET).date().isoformat()
        if record.get("opening_nav") is not None:
            opening = amount(record["opening_nav"])
            if opening <= 0:
                raise ValueError("conflicting persisted opening NAV")
            if day in openings and openings[day] != opening:
                # 2026-11-28: with positions carried overnight no flat 09:00 baseline exists, so the two parallel
                # leads each persisted one a few minutes apart (2026-11-25: 99303.696 then 99288.746, 0.015 percent
                # apart) and every book check failed closed for the whole session. The records are ordered by
                # capture time, so the FIRST persisted qualifying baseline stands (the pam-risk rule); a later one
                # within `opening_nav_race_tolerance` (default 0.1 percent) is a race, not a different account, and is
                # ignored. A wider gap is still a real conflict and still fails closed.
                tolerance = amount(params.get("opening_nav_race_tolerance") or "0.001")
                if tolerance <= 0 or abs(opening - openings[day]) > openings[day] * tolerance:
                    raise ValueError("conflicting persisted opening NAV")
            else:
                openings[day] = opening
        latched = record.get("daily_halt_latched", False)
        if not isinstance(latched, bool):
            raise ValueError("invalid persisted daily halt")
        if latched:
            daily_trips.setdefault(day, {"captured_at": record["captured_at"], "nav": record["nav"],
                                        "observation": identity(record)})
    for record in ordered:
        if record.get("schema") != 1 or str(record["account_id"]) != params["sim_account_id"]:
            raise ValueError("invalid risk schema or account")
        at = instant(record["captured_at"])
        if at > now:
            raise ValueError("future risk observation")
        if record.get("kind") not in ("bootstrap", "observation"):
            raise ValueError("unknown risk observation kind")
        if not isinstance(record["baseline_eligible"], bool):
            raise ValueError("invalid risk baseline flag")
        if len(record["snapshot_sha256"]) != 64:
            raise ValueError("missing risk evidence hash")
        nav = amount(record["nav"])
        local = at.astimezone(ET)
        day = local.date().isoformat()
        row = calendar.get(day, {})
        valid_day = (params["contest_first_session"] <= day <= params["contest_last_session"]
                     and row.get("kind") in ("normal", "early_flatten", "half_day"))
        if record["baseline_eligible"]:
            if not valid_day or local.hour < 9 or nav <= 0:
                raise ValueError("invalid opening-NAV observation")
            openings.setdefault(day, nav)
        peak = max(peak, nav)
        if nav <= peak * (1 - portfolio_limit) and portfolio_trip is None:
            portfolio_trip = {"captured_at": record["captured_at"], "nav": str(nav),
                              "peak_nav": str(peak), "observation": identity(record)}
        if day in openings and nav <= openings[day] * (1 - daily_limit):
            daily_trips.setdefault(day, {"captured_at": record["captured_at"], "nav": str(nav),
                                        "observation": identity(record)})
    day = now.astimezone(ET).date().isoformat()
    nav = amount(current["nav"])
    opening = openings.get(day)
    reasons = []
    if opening is None:
        reasons.append("daily_opening_nav_missing")
    if day in daily_trips:
        reasons.append("daily_loss_halt")
    if portfolio_trip:
        reasons.append("portfolio_drawdown_halt")
    if not persisted:
        reasons.append("risk_observation_not_persisted")
    return {
        "entry_allowed": not reasons, "reject_reasons": reasons,
        "observation_sha256": identity(current), "observation_persisted": persisted,
        "session_date_et": day, "opening_nav": None if opening is None else str(opening),
        "daily_net_pnl": None if opening is None else str(nav - opening),
        "daily_loss_fraction": None if opening is None else str(max(Decimal(0), (opening - nav) / opening)),
        "daily_loss_limit": str(daily_limit), "daily_halted": day in daily_trips,
        "daily_trip": daily_trips.get(day), "portfolio_peak_nav": str(peak),
        "portfolio_drawdown_fraction": str(max(Decimal(0), (peak - nav) / peak)),
        "portfolio_drawdown_limit": str(portfolio_limit), "portfolio_halted": portfolio_trip is not None,
        "portfolio_trip": portfolio_trip, "flatten_required": day in daily_trips or portfolio_trip is not None,
        "peak_basis": "maximum observed broker NAV; unobserved historical intraday peaks are unknown",
        "reset_policy": "daily: next valid session with verified opening NAV; portfolio: no automatic reset",
    }
