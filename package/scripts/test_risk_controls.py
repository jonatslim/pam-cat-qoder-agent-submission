#!/usr/bin/env python3
"""Offline drawdown, persistence, entry-friction and event-blackout regression tests."""

import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from compliance import (BLACKOUT, BLACKOUT_MIN_STARS, CALENDAR, audit_blackout, check, clock,
                        load_blackout, read_blackout, read_calendar, blackout_status)
from risk_state import assess, identity, load_records, save_record
from sizing import load_params

ROOT = Path(__file__).resolve().parents[1]


class RiskControlsTest(unittest.TestCase):
    def setUp(self):
        self.params = dict(load_params(), slot_pct_nav="")   # slot cap covered in test_two_leads
        self.calendar = read_calendar(CALENDAR)
        self.events = read_blackout(BLACKOUT)
        self.seed = self.record("100000", "2026-11-18T20:30:00+00:00", kind="bootstrap")
        self.opening = self.record("100000", "2026-11-19T14:00:00+00:00", baseline=True)
        self.opening["opening_nav"] = "100000"

    def journal(self, morning):
        """Bootstrap plus the opening NAV of the ET date under test, so a refusal is the window's
        doing and never an artefact of a missing journal row for that session."""
        return [self.record("100000", "2026-11-17T14:30:00+00:00", kind="bootstrap"),
                self.record("100000", morning, baseline=True)]

    def gate(self, snapshot, mode="entry", journal=None, events=None, path=None, universe=("US.AAPL",)):
        now = datetime.fromisoformat(snapshot["captured_at"])
        records = [self.seed, self.opening] if journal is None else journal
        options = {}
        if events is not None:
            options["blackout_events"] = events
        if path is not None:
            options["blackout_path"] = path
        first = check(snapshot, self.params, self.calendar, set(universe), now, mode,
                      list(records), **options)
        return check(snapshot, self.params, self.calendar, set(universe), now, mode,
                     list(records) + [first["risk_observation"]], **options)

    def table(self, rows):
        """Synthetic rows through the real parser, so the tests exercise the committed CSV format."""
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "event_blackout.csv"
            file.write_text("ts_et,ticker_or_macro,star,kind,source\n" + rows)
            return read_blackout(file)

    def record(self, nav, at="2026-11-19T15:00:00+00:00", baseline=False, kind="observation"):
        return {"schema": 1, "kind": kind, "account_id": "5830214", "captured_at": at,
                "nav": nav, "baseline_eligible": baseline, "snapshot_sha256": "0" * 64}

    def assess(self, current, records=None):
        records = [self.seed, self.opening] if records is None else records
        return assess(records + [current], current, self.params, self.calendar,
                      datetime.fromisoformat(current["captured_at"]))

    def test_two_close_opening_baselines_are_a_race_and_the_first_stands(self):
        """2026-11-25: two parallel leads each persisted an opening NAV (99303.696, then 99288.746) and the
        session failed closed. A later baseline within the race tolerance is ignored; the first stands."""
        first = self.record("100000", "2026-11-19T14:36:00+00:00", baseline=True)
        first["opening_nav"] = "100000"
        second = self.record("99985", "2026-11-19T14:40:00+00:00", baseline=True)
        second["opening_nav"] = "99985"
        current = self.record("100010", "2026-11-19T15:30:00+00:00")
        result = assess([self.seed, first, second, current], current, self.params, self.calendar,
                        datetime.fromisoformat(current["captured_at"]))
        self.assertEqual(str(result["opening_nav"]), "100000")

    def test_two_far_apart_opening_baselines_still_fail_closed(self):
        first = self.record("100000", "2026-11-19T14:36:00+00:00", baseline=True)
        first["opening_nav"] = "100000"
        second = self.record("98000", "2026-11-19T14:40:00+00:00", baseline=True)
        second["opening_nav"] = "98000"
        current = self.record("100010", "2026-11-19T15:30:00+00:00")
        with self.assertRaises(ValueError):
            assess([self.seed, first, second, current], current, self.params, self.calendar,
                   datetime.fromisoformat(current["captured_at"]))

    def test_race_tolerance_can_be_switched_off(self):
        first = self.record("100000", "2026-11-19T14:36:00+00:00", baseline=True)
        first["opening_nav"] = "100000"
        second = self.record("99985", "2026-11-19T14:40:00+00:00", baseline=True)
        second["opening_nav"] = "99985"
        current = self.record("100010", "2026-11-19T15:30:00+00:00")
        strict = dict(self.params, opening_nav_race_tolerance="0")
        with self.assertRaises(ValueError):
            assess([self.seed, first, second, current], current, strict, self.calendar,
                   datetime.fromisoformat(current["captured_at"]))

    def test_daily_exact_boundary(self):
        self.assertFalse(self.assess(self.record("98000.01"))["daily_halted"])
        self.assertTrue(self.assess(self.record("98000"))["daily_halted"])

    def test_daily_recovery_does_not_clear_halt(self):
        dip = self.record("98000")
        recovered = self.record("101000", "2026-11-19T16:00:00+00:00")
        result = self.assess(recovered, [self.seed, self.opening, dip])
        self.assertTrue(result["daily_halted"])
        self.assertFalse(result["entry_allowed"])

    def test_daily_is_opening_loss_not_intraday_peak(self):
        peak = self.record("104000")
        current = self.record("100000", "2026-11-19T16:00:00+00:00")
        result = self.assess(current, [self.seed, self.opening, peak])
        self.assertFalse(result["daily_halted"])
        self.assertEqual(result["daily_net_pnl"], "0")

    def test_opening_never_rebases_after_loss(self):
        current = self.record("97999", "2026-11-19T16:00:00+00:00", baseline=True)
        result = self.assess(current)
        self.assertEqual(result["opening_nav"], "100000")
        self.assertTrue(result["daily_halted"])

    def test_daily_resets_next_valid_session(self):
        dip = self.record("98000")
        next_open = self.record("98000", "2026-11-20T14:00:00+00:00", baseline=True)
        result = self.assess(next_open, [self.seed, self.opening, dip])
        self.assertFalse(result["daily_halted"])
        self.assertTrue(result["entry_allowed"])
        self.assertEqual(result["opening_nav"], "98000")

    def test_new_session_requires_its_own_baseline(self):
        current = self.record("98000", "2026-11-20T15:00:00+00:00")
        self.assertIn("daily_opening_nav_missing", self.assess(current)["reject_reasons"])

    def test_closed_day_cannot_open_baseline(self):
        current = self.record("100000", "2026-11-26T15:00:00+00:00", baseline=True)
        with self.assertRaises(ValueError):
            self.assess(current)

    def test_portfolio_exact_boundary(self):
        self.assertFalse(self.assess(self.record("95000.01"))["portfolio_halted"])
        self.assertTrue(self.assess(self.record("95000"))["portfolio_halted"])

    def test_portfolio_peak_tracks_observed_gain(self):
        high = self.record("110000")
        current = self.record("104500", "2026-11-19T16:00:00+00:00")
        result = self.assess(current, [self.seed, self.opening, high])
        self.assertTrue(result["portfolio_halted"])
        self.assertEqual(result["portfolio_peak_nav"], "110000")

    def test_portfolio_latched_across_day_and_recovery(self):
        dip = self.record("95000")
        recovered = self.record("110000", "2026-11-20T14:00:00+00:00", baseline=True)
        result = self.assess(recovered, [self.seed, self.opening, dip])
        self.assertTrue(result["portfolio_halted"])
        self.assertFalse(result["daily_halted"])
        self.assertTrue(result["flatten_required"])

    def test_unsorted_events_keep_historical_trip(self):
        dip = self.record("95000")
        recovered = self.record("100000", "2026-11-19T16:00:00+00:00")
        result = self.assess(recovered, [dip, self.opening, self.seed])
        self.assertTrue(result["portfolio_halted"])

    def test_no_bootstrap_or_double_bootstrap_refused(self):
        current = self.record("100000")
        for records in ([], [self.opening], [self.seed, dict(self.seed, nav="99999")]):
            with self.assertRaises(ValueError):
                self.assess(current, records)

    def test_wrong_account_and_future_observation_refused(self):
        current = self.record("100000")
        for bad in (dict(self.seed, account_id="5809095"),
                    dict(self.opening, captured_at="2026-11-20T15:00:00+00:00")):
            with self.assertRaises(ValueError):
                self.assess(current, [self.seed, bad])

    def test_unpublished_current_observation_blocks(self):
        current = self.record("100000")
        result = assess([self.seed, self.opening], current, self.params, self.calendar,
                        datetime.fromisoformat(current["captured_at"]))
        self.assertIn("risk_observation_not_persisted", result["reject_reasons"])

    def test_disk_restart_and_hash_verification(self):
        with tempfile.TemporaryDirectory() as directory:
            for record in (self.seed, self.opening, self.record("95000")):
                save_record(directory, record)
            current = self.record("100000", "2026-11-19T16:00:00+00:00")
            self.assertTrue(self.assess(current, load_records(directory))["portfolio_halted"])
            path = Path(save_record(directory, self.seed))
            path.write_text(json.dumps(dict(self.seed, nav="90000")))
            with self.assertRaises(ValueError):
                load_records(directory)

    def test_duplicate_observation_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            path = save_record(directory, self.seed)
            self.assertEqual(path, save_record(directory, self.seed))
            self.assertEqual(len(load_records(directory)), 1)

    def snapshot(self, at="2026-11-19T15:00:00+00:00"):
        return {
            "account_id": "5830214", "market": 100, "captured_at": at,
            "history_start": (datetime.fromisoformat(at) - timedelta(hours=48)).isoformat(),
            "cash": {"ret_code": 0, "data": {"total_asset": "100000", "balance": "100000", "hold": "0", "long_mv": "0", "short_mv": "0"}},
            "positions": {"ret_code": 0, "data": {"positions": []}},
            "order_pages": [{"ret_code": 0, "data": {"orders": []}, "pagination": {"has_more": False}}],
            "quotes": {"ret_code": 0, "data": {"snapshot_list": [{"code": "US.AAPL", "update_time": at, "last_price": "100", "total_market_val": "500000000", "equity_valid": True, "option_valid": False, "trust_valid": False, "suspension": False, "sec_status": "NORMAL"}]}},
            "order_book": {"ret_code": 0, "data": [{"code": "US.AAPL", "books": [{"bid_flag": 1, "ask_flag": 1, "exchange_data_time_ms": at, "bid_list": [{"price": "99.99", "volume": "1000"}], "ask_list": [{"price": "100", "volume": "1000"}]}]}]},
            # N125 (Florence 2026-11-20): the shipped entry leg is a market order, which places no price;
            # `limit` in pam_params.csv restores the priced resting limit this fixture used to carry.
            "capacity_request": {"acc_id": "5830214", "market": 100, "symbol": "US.AAPL", "price": None, "order_type": 3},
            "capacity": {"ret_code": 0, "data": {"max_cash_buy_qty_round_lot": "1000", "max_sell_short_qty": "1000"}},
            "candidate": {"symbol": "US.AAPL", "quantity": "96", "entry": "100", "stop": "99", "target": "102", "atr20": "1", "direction": "long", "book": "strict", "order_type": 3},
        }

    def test_cli_stage_publish_and_recheck(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            journal, stage = root / "journal", root / "stage"
            for record in (self.seed, self.opening):
                save_record(journal, record)
            snapshot = root / "snapshot.json"
            snapshot.write_text(json.dumps(self.snapshot()))
            # the slot cap (10 percent of NAV per slot) is covered in test_two_leads; this fixture sizes past it
            params_file = root / "params.csv"
            params_file.write_text("".join(line for line in open(ROOT / "cloud/state/inputs/pam_params.csv")
                                           if not line.startswith("slot_pct_nav,")))
            command = [sys.executable, "-B", str(ROOT / "scripts/compliance.py"), "--snapshot", str(snapshot),
                       "--risk-dir", str(journal), "--now", "2026-11-19T15:00:00+00:00",
                       "--params", str(params_file)]
            staged = subprocess.run(command + ["--record-risk", str(stage)], capture_output=True, text=True)
            self.assertEqual(staged.returncode, 2, staged.stdout + staged.stderr)
            output = json.loads(staged.stdout)
            self.assertFalse(output["pass"])
            self.assertTrue(output["risk_record_path"])
            save_record(journal, load_records(stage)[0])
            checked = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
            output = json.loads(checked.stdout)
            self.assertEqual(output["approved_order"]["quantity"], "96")
            self.assertLessEqual(output["friction"]["estimated_total_loss"], 100)
            self.assertFalse(output["sizing"]["preliminary"])
            self.assertGreater(output["friction"]["net_target_reward"], 0)

    def test_filled_today_cannot_bootstrap_daily_open(self):
        snapshot = self.snapshot()
        snapshot["order_pages"][0]["data"]["orders"] = [{"order_id": "1", "symbol": "AAPL", "qty": "1", "cum_qty": "1", "status": 4, "update_time": snapshot["captured_at"]}]
        output = check(snapshot, self.params, self.calendar, {"US.AAPL"}, datetime.fromisoformat(snapshot["captured_at"]), "book", [self.seed])
        self.assertFalse(output["risk_observation"]["baseline_eligible"])
        self.assertIn("daily_opening_nav_missing", output["reject_reasons"])
        self.assertEqual(output["close_order_slots"], 199)

    def test_late_baseline_cannot_clear_daily_halt(self):
        opening = dict(self.opening, captured_at="2026-11-19T14:05:00+00:00")
        dip = dict(self.record("98000"), opening_nav="100000", daily_halt_latched=True)
        recovered = self.record("100000", "2026-11-19T16:00:00+00:00")
        late = self.record("98000", "2026-11-19T14:00:00+00:00", baseline=True)
        result = self.assess(recovered, [self.seed, opening, dip, late])
        self.assertEqual(result["opening_nav"], "100000")
        self.assertTrue(result["daily_halted"])

    def test_conflicting_persisted_baselines_refuse_entries(self):
        conflict = dict(self.opening, opening_nav="98000", captured_at="2026-11-19T14:01:00+00:00")
        with self.assertRaises(ValueError):
            self.assess(self.record("100000"), [self.seed, self.opening, conflict])

    def test_pending_opening_reserves_its_close(self):
        snapshot = self.snapshot()
        orders = [{"order_id": str(i), "symbol": "AAPL", "qty": "1", "cum_qty": "1", "status": 4,
                   "price": "100", "update_time": snapshot["captured_at"]} for i in range(196)]
        orders.append({"order_id": "pending", "symbol": "MSFT", "qty": "1", "cum_qty": "0", "status": 2,
                       "price": "100", "update_time": snapshot["captured_at"]})
        snapshot["order_pages"][0]["data"]["orders"] = orders
        snapshot["quotes"]["data"]["snapshot_list"].append(dict(snapshot["quotes"]["data"]["snapshot_list"][0], code="US.MSFT"))
        now = datetime.fromisoformat(snapshot["captured_at"])
        first = check(snapshot, self.params, self.calendar, {"US.AAPL", "US.MSFT"}, now, "entry", [self.seed, self.opening])
        output = check(snapshot, self.params, self.calendar, {"US.AAPL", "US.MSFT"}, now, "entry", [self.seed, self.opening, first["risk_observation"]])
        self.assertIn("order_quota_requires_exit_headroom", output["reject_reasons"])

    def test_cli_duplicate_name_exposure_refused(self):
        command = [sys.executable, "-B", str(ROOT / "scripts/sizing.py"), "--ticker", "AAPL", "--entry", "100",
                   "--stop", "99", "--atr20", "1", "--close", "100", "--nav", "100000",
                   "--open-name", "US.AAPL:17500", "--open-name", "aapl:17500"]
        output = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(output.returncode, 2)
        self.assertIn("duplicate --open-name symbol", output.stderr)

    def test_negative_nav_trips_both_halts(self):
        result = self.assess(self.record("-1"))
        self.assertTrue(result["daily_halted"] and result["portfolio_halted"])

    def test_invalid_limits_fail_closed(self):
        for value in ("0", "1", "NaN", "-0.01"):
            with self.subTest(value=value):
                params = dict(self.params, daily_loss_fraction=value)
                current = self.record("100000")
                with self.assertRaises(ValueError):
                    assess([self.seed, self.opening, current], current, params, self.calendar,
                           datetime.fromisoformat(current["captured_at"]))

    def test_invalid_journal_values_fail_closed(self):
        for bad in (dict(self.opening, captured_at=None), dict(self.opening, baseline_eligible="true"),
                    dict(self.opening, nav="NaN"), dict(self.opening, schema=2), ["not a record"]):
            with self.subTest(record=bad):
                with self.assertRaises(ValueError):
                    self.assess(self.record("100000"), [self.seed, bad])

    def test_preopen_does_not_set_baseline_before_nine(self):
        snapshot = self.snapshot()
        snapshot["captured_at"] = "2026-11-19T13:59:00+00:00"
        output = check(snapshot, self.params, self.calendar, {"US.AAPL"}, datetime.fromisoformat(snapshot["captured_at"]), "book", [self.seed])
        self.assertFalse(output["risk_observation"]["baseline_eligible"])

    def test_missing_state_does_not_hide_close_capacity(self):
        snapshot = self.snapshot()
        output = check(snapshot, self.params, self.calendar, {"US.AAPL"}, datetime.fromisoformat(snapshot["captured_at"]), "book", [])
        self.assertFalse(output["pass"])
        self.assertEqual(output["close_order_slots"], 200)

    def test_blackout_window_matches_the_committed_row(self):
        fomc = [event for event in self.events if event["ts_et"] == "2026-11-18T14:00"]
        self.assertEqual(len(fomc), 1)
        self.assertEqual(fomc[0]["star"], 5)
        self.assertEqual((fomc[0]["window_start"].strftime("%H:%M"), fomc[0]["window_end"].strftime("%H:%M")),
                         ("13:45", "14:15"))
        self.assertEqual(fomc[0]["symbol"], None)

    def test_entry_inside_a_blackout_window_refused(self):
        snapshot = self.snapshot("2026-11-18T19:05:00+00:00")
        output = self.gate(snapshot, journal=self.journal("2026-11-18T15:00:00+00:00"))
        self.assertFalse(output["pass"])
        self.assertEqual(output["reject_reasons"], ["event_blackout"])
        self.assertEqual([row["kind"] for row in output["blackout"]["events"]],
                         ["fomc_october_minutes_blackout_1345_1415"])
        self.assertEqual(output["blackout"]["min_stars"], BLACKOUT_MIN_STARS)
        self.assertEqual(output["blackout"]["window_minutes"], 15)
        self.assertNotIn("approved_order", output)

    def test_entry_just_before_and_just_after_the_window_allowed(self):
        journal = self.journal("2026-11-18T15:00:00+00:00")
        for iso in ("2026-11-18T18:44:00+00:00", "2026-11-18T19:15:00+00:00"):
            with self.subTest(at=iso):
                output = self.gate(self.snapshot(iso), journal=journal)
                self.assertTrue(output["pass"], output["reject_reasons"])
                self.assertEqual(output["blackout"]["events"], [])
                self.assertEqual(output["approved_order"]["symbol"], "US.AAPL")

    def test_window_is_start_inclusive_and_end_exclusive(self):
        fomc = [event for event in self.events if event["ts_et"] == "2026-11-18T14:00"]
        for iso, blocked in (("2026-11-18T18:44:59+00:00", False), ("2026-11-18T18:45:00+00:00", True),
                             ("2026-11-18T19:14:59+00:00", True), ("2026-11-18T19:15:00+00:00", False)):
            with self.subTest(at=iso):
                at = datetime.fromisoformat(iso)
                self.assertEqual(blackout_status(fomc, "US.AAPL", at)["entries_blocked"], blocked)

    def test_star_below_the_threshold_never_gates_entries(self):
        events = self.table("2026-11-19T14:00,macro,2,leading_index,selftest\n")
        self.assertTrue(self.gate(self.snapshot("2026-11-19T19:00:00+00:00"), events=events)["pass"])

    def test_missing_blackout_table_refuses_entry(self):
        with tempfile.TemporaryDirectory() as directory:
            output = self.gate(self.snapshot(), path=str(Path(directory) / "absent.csv"))
        self.assertFalse(output["pass"])
        self.assertEqual(output["blackout"]["status"], "unavailable")
        self.assertTrue(any(reason.startswith("event_blackout_unavailable")
                            for reason in output["reject_reasons"]))

    def test_unparseable_blackout_table_refuses_entry(self):
        for rows in (",,,\n",
                     "ts_et,ticker_or_macro,star,kind\nnot-a-date,macro,5,junk\n",
                     "ts_et,ticker_or_macro,star,kind\n2026-11-19T14:00,macro,,blank_star\n",
                     "ts_et,ticker_or_macro,star,kind\n2026-11-19T14:00,HK.00700,5,non_us_row\n",
                     "ts_et,ticker_or_macro,star,kind\n2026-11-19T14:00+00:00,macro,5,offset_given\n"):
            with self.subTest(rows=rows), tempfile.TemporaryDirectory() as directory:
                file = Path(directory) / "event_blackout.csv"
                file.write_text(rows)
                events, error = load_blackout(file)
                self.assertEqual(events, [])
                self.assertIsNotNone(error)
                output = self.gate(self.snapshot(), path=str(file))
            self.assertEqual(output["blackout"]["status"], "unavailable")
            self.assertFalse(output["pass"])

    def test_blackout_never_blocks_the_flatten_or_the_report(self):
        snapshot = self.snapshot("2026-11-18T19:05:00+00:00")
        snapshot["positions"]["data"]["positions"] = [{"pstn_id": "1", "symbol": "AAPL", "qty": "10", "mv": "1000"}]
        snapshot["cash"]["data"].update(long_mv="1000", balance="99000")
        journal = self.journal("2026-11-18T15:00:00+00:00")
        for mode in ("book", "report"):
            with self.subTest(mode=mode):
                output = self.gate(snapshot, mode=mode, journal=journal)
                self.assertTrue(output["pass"], output["reject_reasons"])
                self.assertTrue(output["blackout"]["entries_blocked"])
                self.assertNotIn("event_blackout", output["reject_reasons"])

    def test_missing_blackout_table_still_allows_the_flatten(self):
        snapshot = self.snapshot("2026-11-18T19:05:00+00:00")
        snapshot["positions"]["data"]["positions"] = [{"pstn_id": "1", "symbol": "AAPL", "qty": "10", "mv": "1000"}]
        snapshot["cash"]["data"].update(long_mv="1000", balance="99000")
        with tempfile.TemporaryDirectory() as directory:
            output = self.gate(snapshot, mode="book", journal=self.journal("2026-11-18T15:00:00+00:00"),
                               path=str(Path(directory) / "absent.csv"))
        self.assertTrue(output["blackout"]["entries_blocked"] is False)
        self.assertEqual(output["blackout"]["status"], "unavailable")
        self.assertTrue(output["pass"], output["reject_reasons"])
        self.assertEqual(output["close_order_slots"], 200)

    def test_early_flatten_is_due_inside_the_beige_book_window(self):
        for iso in ("2026-11-25T18:45:00+00:00", "2026-11-25T18:50:00+00:00"):
            with self.subTest(at=iso):
                at = datetime.fromisoformat(iso)
                result = clock(at, self.params, self.calendar, blackout_status(self.events, None, at))
                self.assertTrue(result["flatten_due"])
                self.assertFalse(result["entries_allowed"])
                self.assertTrue(result["blackout"]["entries_blocked"])

    def test_half_day_flatten_survives_its_event_row(self):
        at = datetime.fromisoformat("2026-11-27T17:45:00+00:00")
        result = clock(at, self.params, self.calendar, blackout_status(self.events, None, at))
        self.assertTrue(result["flatten_due"])
        self.assertFalse(result["blackout"]["entries_blocked"])

    def test_unavailable_table_stops_entries_but_never_the_flatten(self):
        gap = blackout_status([], None, datetime.fromisoformat("2026-11-25T16:00:00+00:00"),
                              "event_blackout_unavailable: gone")
        midday = clock(datetime.fromisoformat("2026-11-25T16:00:00+00:00"), self.params, self.calendar)
        self.assertTrue(midday["entries_allowed"])
        blind = clock(datetime.fromisoformat("2026-11-25T16:00:00+00:00"), self.params, self.calendar, gap)
        self.assertFalse(blind["entries_allowed"])
        self.assertEqual(blind["reason"], "event_blackout_unavailable")
        self.assertFalse(blind["flatten_due"])
        due = clock(datetime.fromisoformat("2026-11-25T18:50:00+00:00"), self.params, self.calendar,
                    blackout_status([], None, datetime.fromisoformat("2026-11-25T18:50:00+00:00"),
                                    "event_blackout_unavailable: gone"))
        self.assertTrue(due["flatten_due"])

    def test_per_ticker_earnings_row_blocks_only_its_own_name(self):
        at = datetime.fromisoformat("2026-11-19T19:05:00+00:00")
        events = self.table("2026-11-19T14:00,GOOG,3,earnings,selftest\n")
        self.assertTrue(blackout_status(events, "US.GOOG", at)["entries_blocked"])
        self.assertFalse(blackout_status(events, "US.AAPL", at)["entries_blocked"])
        self.assertTrue(self.gate(self.snapshot("2026-11-19T19:05:00+00:00"), events=events)["pass"])
        macro = self.table("2026-11-19T14:00,macro,3,earnings,selftest\n")
        self.assertIn("event_blackout",
                      self.gate(self.snapshot("2026-11-19T19:05:00+00:00"), events=macro)["reject_reasons"])

    def test_earnings_row_bars_the_whole_gap_session_not_fifteen_minutes(self):
        """W10 / §0.3 rule 4: a pre-open or post-close print holds no entry minute, so the old +/-15 min
        window made the row inert. The whole gap session is barred, for that name only."""
        def blocked(events, code, utc):
            return blackout_status(events, code, datetime.fromisoformat(utc))["entries_blocked"]
        pre = self.table("2026-11-24T07:00,AVGO,4,earnings_pre_open,selftest\n")
        self.assertTrue(blocked(pre, "US.AVGO", "2026-11-24T14:35:00+00:00"))       # 09:35 ET, print day
        self.assertTrue(blocked(pre, "US.AVGO", "2026-11-24T20:30:00+00:00"))       # 15:30 ET
        self.assertFalse(blocked(pre, "US.AVGO", "2026-11-24T21:05:00+00:00"))      # after 16:00 ET
        self.assertFalse(blocked(pre, "US.AVGO", "2026-11-23T15:00:00+00:00"))      # the day before
        self.assertFalse(blocked(pre, "US.NVDA", "2026-11-24T14:35:00+00:00"))      # another name
        post = self.table("2026-11-24T16:30,PANW,4,earnings_post_close,selftest\n")
        self.assertTrue(blocked(post, "US.PANW", "2026-11-24T15:00:00+00:00"))      # print day too: hold_overnight would carry it through
        self.assertFalse(blocked(post, "US.PANW", "2026-11-23T15:00:00+00:00"))     # the day before stays open
        self.assertTrue(blocked(post, "US.PANW", "2026-11-25T14:35:00+00:00"))      # the gap session
        self.assertFalse(blocked(post, "US.PANW", "2026-11-25T22:00:00+00:00"))     # 17:00 ET, past it
        friday = self.table("2026-11-20T16:30,SNDK,4,earnings_post_close,selftest\n")
        self.assertTrue(blocked(friday, "US.SNDK", "2026-11-23T15:00:00+00:00"))    # Monday, not Saturday

    def test_earnings_rows_leave_macro_windows_and_the_audit_alone(self):
        macro = self.table("2026-11-19T14:00,macro,5,fomc,selftest\n")
        self.assertFalse(blackout_status(macro, "US.AAPL",
                                         datetime.fromisoformat("2026-11-19T19:20:00+00:00"))["entries_blocked"])
        mixed = self.table("2026-11-24T07:00,AVGO,4,earnings_pre_open,selftest\n"
                           "2026-11-25T16:30,PANW,4,earnings_post_close,selftest\n")
        for row in audit_blackout(mixed, self.params, self.calendar):
            self.assertFalse(row["flatten_minute_inside_window"], row)

    def test_audit_finds_no_stranded_exits_in_the_committed_table(self):
        rows = audit_blackout(self.events, self.params, self.calendar)
        self.assertEqual(len(rows), len(self.events))
        self.assertTrue(all(row["ok"] for row in rows),
                        [row["kind"] for row in rows if not row["ok"]])
        beige = [row for row in rows if row["ts_et"] == "2026-11-25T14:00"][0]
        self.assertTrue(beige["print_after_flatten"])
        self.assertTrue(beige["flatten_minute_inside_window"])
        self.assertTrue(beige["exits_exempt_from_blackout"])
        fomc = [row for row in rows if row["ts_et"] == "2026-11-18T14:00"][0]
        self.assertEqual(fomc["next_session_kind"], "normal")
        self.assertFalse(fomc["stranded_exits_into_closed_day"])

    def test_audit_fails_a_print_stranded_into_a_closed_day(self):
        rows = audit_blackout(self.table("2026-11-25T11:30,macro,3,strand,selftest\n"),
                              self.params, self.calendar)
        self.assertTrue(rows[0]["stranded_exits_into_closed_day"])
        self.assertFalse(rows[0]["ok"])

    def test_audit_accepts_a_pre_market_and_a_below_threshold_print(self):
        rows = audit_blackout(self.table("2026-11-25T08:30,macro,4,pce,selftest\n"
                                         "2026-11-25T11:30,macro,1,minor,selftest\n"),
                              self.params, self.calendar)
        self.assertTrue(rows[0]["print_before_open"] and rows[0]["ok"])
        self.assertTrue(rows[1]["below_star_threshold"] and rows[1]["ok"])

    def test_cli_blackout_audit_exits_zero(self):
        result = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/compliance.py"),
                                 "--blackout-audit"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(json.loads(result.stdout)["ok"])

    def test_cli_refuses_entry_when_the_table_is_missing(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            journal = root / "journal"
            for record in (self.seed, self.opening):
                save_record(journal, record)
            file = root / "snapshot.json"
            file.write_text(json.dumps(self.snapshot()))
            base = [sys.executable, "-B", str(ROOT / "scripts/compliance.py"), "--snapshot", str(file),
                    "--risk-dir", str(journal), "--now", "2026-11-19T15:00:00+00:00",
                    "--blackout", str(root / "absent.csv")]
            entry = subprocess.run(base, capture_output=True, text=True)
            book = subprocess.run(base + ["--mode", "book"], capture_output=True, text=True)
        self.assertEqual(entry.returncode, 2, entry.stdout + entry.stderr)
        self.assertIn("event_blackout_unavailable", entry.stdout)
        self.assertFalse(any("blackout" in reason
                             for reason in json.loads(book.stdout)["reject_reasons"]))

    def test_cli_clock_carries_the_blackout_verdict(self):
        result = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/compliance.py"),
                                 "--mode", "clock", "--now", "2026-11-25T18:50:00+00:00"],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        output = json.loads(result.stdout)
        self.assertTrue(output["flatten_due"])
        self.assertTrue(output["blackout"]["entries_blocked"])
        self.assertFalse(output["entries_allowed"])


if __name__ == "__main__":
    unittest.main()
