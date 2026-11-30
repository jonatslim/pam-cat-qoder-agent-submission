#!/usr/bin/env python3
"""Tests for scripts/close_guard.py. Includes a replay of the 2026-11-20 DELL double close."""
import datetime
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import close_guard as cg  # noqa: E402

UTC = datetime.timezone.utc
NOW = datetime.datetime(2026, 11, 20, 16, 26, 44, tzinfo=UTC)


def us(dt):
    return str(int(dt.timestamp() * 1e6))


def snap(position=None, orders=(), age=10):
    positions = [] if position is None else [{"symbol": position[0], "qty": str(position[1]), "qty_avbl": str(position[1])}]
    return {"captured_at": (NOW - datetime.timedelta(seconds=age)).isoformat(), "positions": {"data": {"positions": positions}},
            "order_pages": [{"data": {"orders": list(orders)}}]}


def order(symbol, side, qty, status, otype=3, filled_ago=None, oid="1"):
    done = NOW - datetime.timedelta(seconds=filled_ago if filled_ago is not None else 5)
    return {"symbol": symbol, "side": side, "qty": str(qty), "cum_qty": str(qty if status == 4 else 0), "status": status,
            "order_type": otype, "order_id": oid, "update_time": us(done)}


def run(snapshot, side="sell", qty=18, actor="watch", reason="stop", watch="NONE", sym="US.DELL", **kw):
    return cg.evaluate(snapshot, sym, side, qty, actor, reason, watch, NOW, **kw)


class Cases(unittest.TestCase):
    def test_clean_close_passes(self):
        r = run(snap(("DELL", 18)))
        self.assertTrue(r["pass"], r)

    def test_dell_double_close_second_sell_is_refused(self):
        # reconcile sold 18 at 16:26:09; the watcher's sell at 16:26:45 sees a flat book and the fill
        after_first = snap(None, [order("DELL", 2, 18, 4, filled_ago=35, oid="3306126")])
        r = run(after_first, actor="watch")
        self.assertFalse(r["pass"])
        self.assertIn("position_flat", r["reject_reasons"])

    def test_dell_race_with_a_lagging_position_read_is_caught_by_the_fill(self):
        lag = snap(("DELL", 18), [order("DELL", 2, 18, 4, filled_ago=30, oid="3306126")])
        r = run(lag, actor="watch")
        self.assertIn("recent_close_fill", r["reject_reasons"])

    def test_reconcile_may_not_close_a_position_a_live_watcher_owns(self):
        r = run(snap(("DELL", 18)), actor="reconcile", reason="stop", watch="ALREADY")
        self.assertEqual(r["reject_reasons"], ["watcher_owns_position"])

    def test_overrides_let_reconcile_act_on_an_owned_position(self):
        for reason in ("halt", "flatten_required", "n50_close_all", "flatten_deadline", "dead_watcher"):
            self.assertTrue(run(snap(("DELL", 18)), actor="reconcile", reason=reason, watch="ALREADY")["pass"], reason)

    def test_the_watcher_itself_is_never_refused_for_ownership(self):
        self.assertTrue(run(snap(("DELL", 18)), actor="watch", watch="ALREADY")["pass"])

    def test_wrong_side_and_oversize(self):
        self.assertIn("wrong_side", run(snap(("DELL", 18)), side="buy")["reject_reasons"])
        self.assertIn("wrong_side", run(snap(("DELL", -18)), side="sell")["reject_reasons"])
        self.assertIn("qty_exceeds_position", run(snap(("DELL", 18)), qty=36)["reject_reasons"])
        self.assertTrue(run(snap(("DELL", -18)), side="buy")["pass"])

    def test_a_working_market_close_refuses_but_a_resting_target_does_not(self):
        working = snap(("DELL", 18), [order("DELL", 2, 18, 2, otype=3, oid="9")])
        self.assertIn("closing_order_working", run(working)["reject_reasons"])
        target = snap(("DELL", 18), [order("DELL", 2, 18, 2, otype=1, oid="8")])
        r = run(target)
        self.assertTrue(r["pass"], r)
        self.assertEqual(r["resting_closing_orders"], ["8"])

    def test_stale_or_missing_snapshot_refuses(self):
        self.assertIn("stale_snapshot", run(snap(("DELL", 18), age=200))["reject_reasons"])
        bare = snap(("DELL", 18)); del bare["captured_at"]
        self.assertIn("stale_snapshot", run(bare)["reject_reasons"])

    def test_old_fill_does_not_refuse(self):
        old = snap(("DELL", 18), [order("DELL", 2, 18, 4, filled_ago=900)])
        self.assertTrue(run(old)["pass"])

    def test_other_symbols_are_ignored(self):
        other = snap(("DELL", 18), [order("WMT", 2, 269, 4, filled_ago=5)])
        self.assertTrue(run(other)["pass"])

    def test_a_closed_protection_record_beside_a_position_is_information_not_a_refusal(self):
        r = run(snap(("DELL", 18)), protection={"status": "closed", "closed_by_session": "sess_x"})
        self.assertTrue(r["pass"], r)
        self.assertEqual(r["protection_closed_by_session"], "sess_x")


if __name__ == "__main__":
    unittest.main(verbosity=1)
