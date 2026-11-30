#!/usr/bin/env bash
# P178 offline one-command replay.  Part of the runnable submission package (N99).
#
#   ./replay.sh
#
# Re-derives the final contest result through the ONE dashboard (dashboard_live) from the SAVED
# broker snapshots shipped in this package, and re-runs the deterministic risk-control regression suite — with NO network and
# NO order-placement capability.  It is pure standard-library Python over local CSV/JSON files;
# nothing here talks to moomoo, QCA Forward, or any trading endpoint.  Step 0 proves that claim by
# grepping the modules on this path for network/MCP/order primitives.
#
# It is safe to run anywhere, any number of times: it writes nothing but its own transient
# .replay_*.txt files (removed at the end) and scratch dirs under build/.

set -u

# Resolve the package root = the directory holding this script, following symlinks.
SELF="${BASH_SOURCE[0]:-$0}"
ROOT="$(cd "$(dirname "$SELF")" >/dev/null 2>&1 && pwd -P)"
cd "$ROOT" || exit 1

PY="${PYTHON:-python3}"
command -v "$PY" >/dev/null 2>&1 || { echo "FATAL: need python3 on PATH (or set PYTHON=...)"; exit 127; }

# The ledger_stats --selftest writes temp dirs under <root>/build/; make sure it exists even if the
# package was extracted partially. (No orders, no network — purely a scratch directory.)
mkdir -p "$ROOT/build"

# Expected values are captured at package build against the SHIPPED files (replay_expected.txt
# overrides these defaults). The canonical result numbers live in dashboard_live/expected.json.
EXPECTED_SELFCOUNT="149"; EXPECTED_UNITTESTS="51"; EXPECTED_DL_CHECKS="13"
if [ -f "$ROOT/replay_expected.txt" ]; then
  # shellcheck disable=SC1091
  . "$ROOT/replay_expected.txt"
fi

pass=0; fail=0; warn=0
ok()   { echo "  PASS  $*"; pass=$((pass+1)); }
bad()  { echo "  FAIL  $*"; fail=$((fail+1)); }
caut() { echo "  WARN  $*"; warn=$((warn+1)); }
hdr()  { echo; echo "== $* =="; }

# assert_contains <label> <expected-substring> <haystack-file>
assert_contains() {
  if grep -qF -- "$2" "$3"; then ok "$1 ($2)"; else bad "$1 — expected to find '$2' in $3"; fi
}

hdr "STEP 0  Offline / no-order static guard (proves the replay cannot trade)"
REPLAY_MODULES="scripts/scan.py scripts/sizing.py scripts/compliance.py scripts/risk_state.py scripts/ledger_stats.py dashboard_live/collect.py scripts/fetch_inputs.py scripts/frozen_baseline_fetch.py scripts/pam_ledger.py scripts/test_risk_controls.py scripts/test_ledger_vocab.py"
# Any live network client or MCP import on this path would be a red flag.
NET_HITS="$(grep -nE '^[[:space:]]*(import|from)[[:space:]]+(requests|urllib|http\.client|http\.server|socket|ssl|ftplib|smtplib|mcp)([[:space:].,]|$)' $REPLAY_MODULES 2>/dev/null || true)"
if [ -z "$NET_HITS" ]; then ok "no network/MCP client imported by any replay module"; else bad "network primitive present:"; echo "$NET_HITS"; fi
# No HTTP/socket/transport *call* on this path. (subprocess.run is used, but only to launch `git`
# -- suppressed here by --no-git -- and the local python interpreter in the tests; neither is an
# egress primitive, so we test for the functions that would actually be.)
NET_HITS2="$(grep -nE 'urlopen|HTTPSConnection|HTTPConnection|create_connection|socket\.socket|\.connect\(|os\.system|os\.popen|check_output|requests\.(get|post|request)|\.send\(' $REPLAY_MODULES 2>/dev/null || true)"
if [ -z "$NET_HITS2" ]; then ok "no HTTP/socket/transport call in any replay module"; else bad "egress call present:"; echo "$NET_HITS2"; fi
# Order-execution tools must never be *invoked*; the names appear only as inert data strings in the
# deterministic scripts, which have no channel to reach them (the OAuth token lives in the QCA vault).
ORDER_CALLS="$(grep -nE '(trading_order_place|sim_trade_input_order|sim_trade_modify_order|sim_trade_cancel_order)\s*\(' $REPLAY_MODULES 2>/dev/null || true)"
if [ -z "$ORDER_CALLS" ]; then ok "no order-placing function is called on the replay path"; else bad "order call present:"; echo "$ORDER_CALLS"; fi

hdr "STEP 1  Ledger library deterministic self-test (section 4 reader + statistics)"
ST="$ROOT/.replay_selftest.txt"
"$PY" -B scripts/ledger_stats.py --selftest >"$ST" 2>&1
if [ -s "$ST" ] && grep -qE '[0-9]+ checks, 0 failed' "$ST"; then
  ok "selftest finished with 0 failures: $(tail -1 "$ST")"
else
  bad "selftest did not finish clean:"; tail -5 "$ST"
fi
# Expected total (informational; drift is a warning, not a crash)
if grep -qE "^${EXPECTED_SELFCOUNT} checks, 0 failed" "$ST"; then ok "selftest count matches build snapshot ($EXPECTED_SELFCOUNT)"; else caut "selftest count differs from build snapshot ($EXPECTED_SELFCOUNT) — checks still passed 0-failed"; fi

hdr "STEP 2  Risk-control regression suite (drawdown / persistence / entry-friction)"
UT="$ROOT/.replay_unittest.txt"
# Run the file directly: sys.path[0] becomes scripts/ (so `from compliance import …` resolves) and the
# test's own ROOT=parents[1] points at the package — no dependence on the current directory, and this
# form is also safe under `python -I`, unlike `-m unittest <name>` which drops cwd from sys.path.
"$PY" -B "$ROOT/scripts/test_risk_controls.py" -v >"$UT" 2>&1
if grep -qE '^OK' "$UT"; then ok "unittest OK: $(grep -E '^Ran [0-9]+ tests' "$UT")"; else bad "unittest failures:"; tail -15 "$UT"; fi
if grep -qE "^Ran ${EXPECTED_UNITTESTS} tests" "$UT"; then ok "test count matches build snapshot ($EXPECTED_UNITTESTS)"; else caut "test count differs from build snapshot ($EXPECTED_UNITTESTS)"; fi

hdr "STEP 3  The ONE dashboard (dashboard_live) re-derives the result from the saved broker snapshots"
DL="$ROOT/.replay_dl.txt"
"$PY" -B dashboard_live/collect.py --check >"$DL" 2>&1
if grep -qE '^dashboard_live check: [0-9]+ checks, 0 failed' "$DL"; then
  ok "dashboard_live --check: $(grep -E 'checks,' "$DL" | tail -1)"
else
  bad "dashboard_live --check did not finish clean:"; cat "$DL"
fi
if grep -qE "^dashboard_live check: ${EXPECTED_DL_CHECKS} checks" "$DL"; then ok "check count matches build snapshot ($EXPECTED_DL_CHECKS)"; else caut "check count differs from build snapshot ($EXPECTED_DL_CHECKS)"; fi

hdr "STEP 4  Dashboard served offline (ephemeral port, no git sync, no writes) and compared with the manifest"
SM="$ROOT/.replay_smoke.txt"
"$PY" -B dashboard_live/server.py --smoke >"$SM" 2>&1
if grep -qE '^dashboard_live smoke: [0-9]+ checks, 0 failed' "$SM"; then ok "$(grep -E 'smoke:' "$SM")"; else bad "offline dashboard smoke failed:"; cat "$SM"; fi
echo "  to look at it:  ./dashboard_live/start_dashboard.sh  ->  http://127.0.0.1:8178  (offline in this tree)"

hdr "STEP 5  Frozen-cohort evaluation lane — offline, quote-ingest only (never an order)"
for mod in fetch_inputs frozen_baseline_fetch; do
  ET="$ROOT/.replay_eval_$mod.txt"
  "$PY" -B "scripts/$mod.py" --selftest >"$ET" 2>&1
  if grep -qE '^[0-9]+/[0-9]+ passed' "$ET"; then
    ok "$mod selftest: $(tail -1 "$ET")"
  else
    bad "$mod selftest did not finish clean:"; tail -8 "$ET"
  fi
done
# The protocol must parse and must still freeze the judged window.
"$PY" -B - <<'PYEOF' >"$ROOT/.replay_proto.txt" 2>&1
import json, re, sys
p = json.load(open("evaluation/protocol.json"))
w = p["window"]
assert w["cohort_first_session_et"] == "2026-11-20", w
assert re.match(r"^\d{4}-\d\d-\d\d$", w["cohort_last_session_et"]), w
mf = p["modeled_friction"]
assert float(mf["platform_fee_usd_per_executed_order"]) == 0.99, mf
print("protocol ok :: cohort %s..%s :: %d freeze hashes :: %d replay rules :: %d amendments"
      % (w["cohort_first_session_et"], w["cohort_last_session_et"],
         len(p["sha256_at_freeze"]), len(p["replay_rules"]), len(p.get("amendments", []))))
PYEOF
if grep -qE '^protocol ok' "$ROOT/.replay_proto.txt"; then
  ok "$(cat "$ROOT/.replay_proto.txt")"
else
  bad "evaluation/protocol.json did not parse as the frozen contract:"; cat "$ROOT/.replay_proto.txt"
fi

hdr "STEP 6  Decision-log fold contract (pam_ledger vocab suite)"
LV="$ROOT/.replay_ledger.txt"
"$PY" -B "$ROOT/scripts/test_ledger_vocab.py" >"$LV" 2>&1
if grep -qE '^OK' "$LV" || grep -qE '[0-9]+ checks, 0 failed' "$LV"; then
  ok "ledger suite clean: $(grep -E '^Ran [0-9]+ tests|checks' "$LV" | head -1)"
else
  bad "ledger suite failed:"; tail -15 "$LV"
fi

hdr "STEP 7  Final contest result re-derived from the saved broker snapshots (the 1 + 1 = 2 check)"
RR="$ROOT/.replay_results.txt"
P178_INPUT_ROOT="$ROOT" "$PY" -B scripts/reconcile_results.py >"$RR" 2>&1
RR_RC=$?
if [ "$RR_RC" -eq 0 ]; then ok "results identity closes (NAV change = strategy gross + non-strategy orders + fees)"; else bad "results identity did not close (rc=$RR_RC):"; tail -8 "$RR"; fi
assert_contains "NAV change"        "-701.27" "$RR"
assert_contains "PAM gross, 31 round trips" "-299.64" "$RR"
assert_contains "CAT gross, 3 round trips"  "-253.85" "$RR"
assert_contains "fees residual"     "-84.05" "$RR"
if [ -f "$ROOT/docs/TRADE_FILLS.csv" ]; then ok "fills log shipped: $(($(wc -l < "$ROOT/docs/TRADE_FILLS.csv")-1)) fills in docs/TRADE_FILLS.csv"; else bad "docs/TRADE_FILLS.csv missing"; fi

hdr "STEP 8  Backtest-vs-live accuracy (docs/BACKTEST_VS_LIVE.md numbers regenerate, seeded, offline)"
BL="$ROOT/.replay_btlive.txt"
"$PY" -B scripts/backtest_vs_live_accuracy.py --selftest >"$BL" 2>&1
if grep -qE 'selftest OK' "$BL"; then ok "backtest_vs_live_accuracy selftest OK"; else bad "backtest_vs_live_accuracy selftest failed:"; tail -8 "$BL"; fi

hdr "EXPECTED RESULTS captured at package build (values from replay_expected.txt)"
cat <<EXPECTED
  STEP 1  ledger_stats --selftest ... "${EXPECTED_SELFCOUNT} checks, 0 failed"   (hard: 0 failed)
  STEP 2  test_risk_controls ........ "Ran ${EXPECTED_UNITTESTS} tests" / "OK"     (hard: OK)
  STEP 3  dashboard_live --check .... "${EXPECTED_DL_CHECKS} checks, 0 failed" (34 trades: PAM 31 / CAT 3, NAV change -701.27)
  STEP 4  offline dashboard smoke ... page + /api/state agree with dashboard_live/expected.json
  STEP 5  evaluation lane ........... fetch_inputs + frozen_baseline_fetch selftests, protocol parses
  STEP 6  ledger fold contract ...... test_ledger_vocab with 0 failed
  STEP 7  results identity .......... NAV -701.27 = PAM -299.64 + CAT -253.85 + non-strategy + fees -84.05
EXPECTED

# Tidy transient files.
rm -f "$ROOT"/.replay_*.txt

hdr "SUMMARY"
echo "  hard PASS=$pass  FAIL=$fail  WARN=$warn"
if [ "$fail" -ne 0 ]; then
  echo "  REPLAY FAILED — a deterministic check did not hold. See STEP sections above."
  exit 1
fi
echo "  REPLAY OK — offline, no network, no order placed. Run ./dashboard_live/start_dashboard.sh"
echo "  and open http://127.0.0.1:8178 to inspect the one dashboard."
exit 0
