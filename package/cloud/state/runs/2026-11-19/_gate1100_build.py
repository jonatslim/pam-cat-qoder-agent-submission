#!/usr/bin/env python3
"""Assemble the gate raw snapshot from literal broker responses (no synthesis of any field value).

_hist.json holds the verbatim page-1 sim_trade_history_order_list response, re-verified byte-for-byte
in the fresh batch; _fresh.json holds this batch's literal cash/positions/quotes/order_book/capacity
responses plus captured_at, capacity_request and the candidate block.
"""
import json
import sys

base = "/data/out/cloud/state/runs/2026-11-19/"
hist = json.load(open(base + "_gate1100_hist.json"))
fresh = json.load(open(base + "_gate1100_fresh.json"))
out_path = sys.argv[1]

snap = {
    "account_id": "5830214",
    "market": 100,
    "captured_at": fresh["captured_at"],
    "history_start": fresh["history_start"],
    "cash": fresh["cash"],
    "positions": fresh["positions"],
    "order_pages": [hist],
    "quotes": fresh["quotes"],
    "order_book": fresh["order_book"],
    "capacity_request": fresh["capacity_request"],
    "capacity": fresh["capacity"],
    "candidate": fresh["candidate"],
    "_provenance": fresh.get("_provenance", {}),
}
with open(out_path, "w") as fh:
    json.dump(snap, fh, indent=1, sort_keys=True)
print("WROTE", out_path, "orders", len(hist["data"]["orders"]))
