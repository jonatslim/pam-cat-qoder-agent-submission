
## 2026-11-23 tick 1245 (17:45 UTC) — reviewed 17:58
- Relay 17:45:01 SENT (A only). A: klines 17:46:40-17:48:13, 32 rate_limited, scan 60/60 missing 0 at 17:48:21 (3:21 after bar),
  lp 1 strict/10 loose 17:49:25, chain call to B SENT 17:49:30 (4:30 after bar). Chain works.
- B (prewarmed 17:31 session): first 60 bare `quote_cur_kline` calls at 17:51:01 and the prefixed retry at 17:52:05 all returned
  "does not exist in this session's tool set"; bare names worked again from 17:52:09. ~2.5 min lost. Scan 60/60 at 17:56:32
  (11:32 after bar), 29 rate_limited. B tail (gate) still running at 17:58, i.e. may overlap the 18:00 tick.
- Hypothesis (not proven): a warm session idle ~18 min can have its MCP tools unregistered for a few minutes after it is woken
  (same symptom as lead A at 16:45 on 11-23). Not a prompt problem: the bare names are right.
- Changed nothing this tick (no allowed fix fits). Proposal for Florence: send B's first kline turn only after one cheap MCP
  probe, or re-prime fresh A/B right before each tick instead of relying on prewarmed sessions.

## 2026-11-23 tick 1300 (18:00 UTC) — reviewed 18:13: MISSED
- Relay 18:00:01 SKIPPED_BUSY (A running its 12:45 GOOG executor tail, age 29 min); backup 18:02 said NOT_MISSED (a SKIPPED_BUSY answer counts as a RELAY line), so no tick reached A or B. Neither lead scanned.
- B woke 17:49:30 for 1245 and was still running at 18:13 (LOW executor dispatched 18:02:56, ~18 min after the 17:45 bar; entry approval valid to 18:07:55; LOW watcher running).
- Changed nothing: a backup that retries on SKIPPED_BUSY would still find A busy; waking a second A/B or shortening the lead tail changes how leads run near trades -> proposal to Florence (see 1245 block).

## 2026-11-23 ticks 1330 + 1345 (18:30/18:45 UTC) — reviewed 18:50
- 1330: A and B both ran (chain OK). A pushed 18:36, B 60/60 scanned, 2 signals, 0 strict after lp_verify, pushed 18:37 (~7 min after bar). No missed tick, no tool-set errors.
- 1345A: 60/60 scanned, missing 0, 2 signals (INTC, NVDA both loose), lp strict 0, pushed 18:49 (~4 min after bar). B 1345 not yet pushed at review time.
- Note: lp_verify notes "holds no kline rows" for two mcp result files on 1345A though verdicts were produced; watch whether it recurs.
- Changed nothing: no allowed fix applies; earlier 13:00 miss (lead tail) did not recur at 1315-1345.

## 2026-11-23 tick 1345 B (18:45 UTC) — reviewed 19:06: TRADE
- 1345B: 60/60 scanned, 3 signals (MRNA, HWM, COP); lp_verify 1 strict (MRNA), HWM/COP loose and NOT tested: history_quota_exceeded (-12) on their daily+H1 history calls. Gate PASS MRNA x61; executor filled MRNA short 211.083 (order 3309439), stop 212.31 target 209.37, watch started. Final push 19:00 (~15 min after bar, so the tail brushed the 14:00 bar).
- The "holds no kline rows" lp note seen on 1345A is the same quota error: lp_verify's history (daily/H1) calls are quota-limited, so on a busy day signals can be mislabelled loose without a real test. Not a relay/pacing issue; cause is the Moomoo history-kline quota (distinct codes per window).
- Proposal (not changed; touches lp logic): cache daily/H1 series per code across the session so each code uses the quota once; or have lp_verify retry later. Needs Florence's call.
- 1400 tick still in progress at review (A running 16 min); will review next tick.

## 2026-11-23 tick 1400 (19:00 UTC) — reviewed 19:21: ENTRY LOST TO DATA GAP
- A: scan 60/60, 1 signal (NVDA), lp strict 0 / loose 1, pushed 19:05 (~5 min). Chain to B OK. B: first scan 30/60 missing (30 quote_cur_kline calls rate_limited, retry-after 44 s), re-pulled, 60/60; pushed 19:13 (~13 min after bar).
- B signal COP short (scan-side pass, risk $43) could not be lp-verified: quote_history_kline -12 "no quota for a new historical target" on daily and H1, 3 tries (14:07, 14:09, 14:12 ET). Under strict-only it never reached the gate = a possibly valid entry lost. Retrying did not help and cost ~5 min of B's tick (this is why B ended at 13 min).
- Root cause: Moomoo history quota counts DISTINCT codes pulled via history; once exhausted any new code fails for the day (recurs 1345B, 1345A, 1400B). Retries are useless.
- Proposals for Florence (all touch lead template/lp, not changed): (1) fetch daily/H1 for lp_verify with quote_cur_kline (no history quota, only the shared rate limit; num up to 1000) instead of quote_history_kline; (2) lead prompt: on history_quota_exceeded do NOT retry, label data-gap at once (saves ~5 min); (3) pre-pull daily/H1 for frozen-slice names early in the day while quota remains.
- Changed nothing.

## 2026-11-23 tick 1415 (19:15 UTC) — reviewed 19:35
- A: 8 signals, lp 0 strict / 8 loose (WMT, DELL HTF -12 history quota again), pushed 19:20 (~5 min). A's shard was then corrected 19:22: only 45/60 names were fresh at 14:15; 15 names (CAT KO ABBV CVX BAC ANET NXPI MA TTWO AMGN MRK MPWR PG VRT UBER) were classified on the 14:00 bars after one re-pull round (rate limit), so the earlier "60/60" overstated coverage. B: 60/60, 3 signals all loose, 0 strict, pushed 19:26-19:28 (~12 min).
- Same two limits as 1400: shared kline rate limit (A stale names) and history quota (loose untested). No relay/chain error, no missed tick. 1430 tick in progress at review.
- Changed nothing; proposals from 1400 block stand (cur_kline for lp series, no retry on quota error, a second re-pull round for stale names).

## 2026-11-23 tick 1430/1445 (19:30/19:45 UTC) — reviewed 19:52
- 1430A: 1 signal (NXPI short), 0 strict, pushed 19:35 (~5 min). 1445A: 0 signals, 60/60, pushed 19:49 (~4 min).
- 1430B: no tick shard pushed; only "gate batch: 2 observations + snapshots" at 19:47 (PSX, MRNA snapshots), i.e. B is on a PSX gate path 17+ min after the bar and may overlap the 14:45/15:00 bars. Not interrupted (may hold a gate/executor). Check next run whether PSX filled or the 1445B tick was skipped.
- Changed nothing.

## 2026-11-23 tick 1430B tail + 1445B (19:30/19:45 UTC) — reviewed 20:06: TRADE + MISSED 1445B
- 1430B: B started its tick late (clock 14:34:52 ET, NOWAIT, 4:52 after bar), scan 60/60, 7 signals, lp 2 strict, gate PSX PASS / MRNA drift reject, executor filled PSX long 60 @237.762 (order 3309522) at ~19:54 UTC = ~24 min after the 14:30 bar; B finished 19:56 (26 min). Entry went through the drift/approval checks but is far from the signal bar.
- 1445B: NO shard — B was still inside the 1430 tail, so the half-B 14:45 scan never ran (half of the 120-name slice unscanned for that bar). A's 1445 ran normally (4 min).
- Root cause: B's tail (scan late + gate + executor 20+ min) exceeds the 15 min tick; the chain/relay cannot wake B while busy. Same pattern as the 13:00 miss on 11-23, now on B.
- Allowed-fix check: nothing in section 2 fits (interrupting would kill a live gate/executor). Proposals: (1) start B's 1430-style ticks no later than ~2 min after the bar (chain call earlier, before A's lp_verify); (2) let A pick up B's half when B is busy at the next bar; (3) see 1400 proposals (cur_kline for lp series, no retry on quota) which also shorten the tail.
- Changed nothing.

## 2026-11-23 tick 1500 (20:00 UTC) — reviewed 20:21: clean, CAT trade
- A: 18 signals, 0 strict after lp_verify, pushed 20:07 (~7 min). B: 9 signals, 0 strict (4 untested, history quota -12 again), pushed 20:14 (~14 min). Both halves ran, no missed tick, chain OK (B no longer blocked by a 1445-style tail).
- CAT lane (cat1500): gate passed NVDA, executor filled NVDA x11 @164.715 (order 3309536), protection + watcher started.
- Open: history quota still blocks lp_verify on new codes (proposal 1400 stands). 1515 tick in progress at review.
- Changed nothing.

## 2026-11-23 tick 1515 + 1530 (20:15/20:30 UTC) — reviewed 20:50: TRADE, 1530B MISSED
- 1515A: 20 signals, 0 strict, pushed 20:22 (~7 min), chain to B SENT. 1515B: 15 signals, 1 strict, gate PASS LOW short x109, executor dispatched 20:30 (15 min after bar); book now holds LOW.
- 1530A: 8 signals, 0 strict (GS, UBER history quota -12), pushed 20:37 (~7 min). 1530B: no shard at 20:50 (20 min after bar) -> B still in the 1515 LOW executor tail, same overlap as 14:45B. Half B of the slice unscanned for 15:30.
- Pattern now 3 times today (13:00 A, 14:45 B, 15:30 B): a lead that dispatches an executor late stays busy through the next bar. Proposals from the 1430 block stand; nothing in section 2 lets me fix it. Changed nothing.

## 2026-11-23 tick 1545 (20:45 UTC) — reviewed 21:05: clean
- A: 4 signals, 0 strict (UBER history quota -12), pushed 20:51 (~6 min). B: 2 signals, 0 strict, pushed 20:58 (~13 min). Both halves ran (the 15:30B miss did not carry over). A's shard notes a relay SKIPPED_BUSY line yet the tick ran. Changed nothing.

## 2026-11-24 tick 1000 (15:00 UTC) — reviewed 15:42: NO ENTRY, both halves lost to drift collar; 1030A in progress
- 1000A: 23 signals, lp pool 20 tested 20/20 with quote_cur_kline (40 calls ret_code 0, no -12), lp_verify done 711 s after bar (11-23 same-size pool: ~418 s), 3 strict -> gate 0 dispatchable (AMD, COST entry_drift_beyond_collar; HPE event_blackout). Chain to B SENT right after lp_verify.
- 1000B: scan 60/60, 16 signals, lp 2 strict/14 loose, gate PASS x2 (DHR long, RTX short x95), both executors fast REFUSE entry_drift_beyond_collar at 15:28 = ~28 min after the bar; nothing placed, recon started (stale XOM protection record closed).
- Cause: serial chain (B starts after A's lp_verify at ~12 min) plus a long B scan/gate, so every B entry is ~25-30 min old when the executor runs and the 0.5 ATR collar refuses it. Collar is a trading rule: PROPOSAL only (Florence).
- Previous change (lp_pool_size 20 -> 12, 7683a5c) first applies to 1030: baseline = lp_verify done <= ~480 s after the bar, all pool names tested. 1030A pushed only a book check at 15:40:46 (0 strict, no candidates-lp file yet at 15:42), so not judged yet; check at 1045 review.
- Changed nothing this review (3 min to the bar; one change at a time).

## 2026-11-24 ticks 1030 + 1045 (15:30/15:45 UTC) — reviewed 16:09: clean, no entries; pool change verified
- lp_pool_size 20 -> 12 (7683a5c) check: lp_verify done after the bar = 1030A 442 s (7 names), 1030B 814 s (12), 1045A 286 s (8), 1045B 636 s (12); all pool names tested, 0 quota errors, all pulls via quote_cur_kline ret_code 0. Baseline met (A <= 480 s; was 711 s at 20 names). Pushes: 1030A 13.4 min, 1030B 14.4, 1045A 10.8, 1045B 12.8 after the bar; no missed bar, chain OK.
- 0 strict on all four halves (loose only): nothing gated, no trade. CAT book unchanged (TSLA, CRWD, NVDA held, no exits). 1100 tick (16:00Z) in progress at review: 1100A only a risk observation so far.
- Remaining latency is the scan: 30 of 60 klines per half hit -11 rate limit and are repaired in two retry rounds (40 s / 30 s backoff), shared login with the other half and the 3 watchers. No tested fix fits in the 5 min before the bar; not changed.
- Changed nothing. Next baseline: 1100A lp_done <= 480 s, push <= 12 min.

## 2026-11-24 tick 1100 (16:00 UTC) — reviewed 16:22: clean, no entries; CAT blocked by earnings blackout
- 1100A: pool 2, lp_verify done 327 s after the bar, 0 strict; 1100B: 60/60 scanned after 3 backoff rounds on -11 (37/33/33 s), 3 long signals, pool 3, lp done 584 s, 0 strict; pushed 16:11:24 (11.4 min). Pool 12 baseline held (A <= 480 s). No quota errors, no missed bar.
- CAT cat1100: reviewers approved HPE short, DLTR long, A long (same three as 10:00); PAM's gate refused all three again: compliance F(event_blackout). event_blackout.csv: DLTR earnings pre-open 11-24 07:00, HPE and A earnings post-close 11-23 16:30. CAT's catalyst names are earnings reactions, which PAM's blackout rule blocks for the event day and the day after, so the lane can only trade names with an unscheduled catalyst (as TSLA/CRWD/NVDA did). Compliance rule: PROPOSAL only (Florence). Possible tooling fix (credits only, no new trades): have `cat_lane.py screen` skip names in event_blackout before readers; not built (one CAT tick left today, 12:00 ET).
- Changed nothing.

## 2026-11-24 tick 1115 (16:15 UTC) — reviewed 16:27: MISSED (both halves)
- Relay 16:15:00 SKIPPED_BUSY (warm A <QCA_SESSION_ID> status=running age 14 min); backup 16:17:00 answered NOT_MISSED because a SKIPPED_BUSY line counts as a relay answer. No 1115A/1115B shard at 16:27: the whole 120-name slice was unscanned for the 11:15 bar.
- Why A was still running: 1100A scan took five turns (-11 rate limit, 36 s backoffs), lp_verify done 16:05:27, tick shards pushed 16:10:13, then A pushed ANOTHER "risk observation" at 16:17:45 (7.5 min after its own shards) before going idle at ~16:18. That extra tail is what blocked the next bar; same pattern as the 11-23 13:00/14:45/15:30 misses. Cause of the second observation not established (A's late events not readable via the events API in this review).
- Allowed-fix check: a delayed backup that re-fires A at ~bar+6 min when the primary said SKIPPED_BUSY is a relay-only change but cannot be designed/tested in the 3 min left; not built. Proposals: (1) backup relay treats SKIPPED_BUSY as missed and retries once at ~bar+6 min; (2) find why A pushes a second risk observation after its tick shards and drop it from the tick path (lead prompt, needs Florence).
- Changed nothing.

## 2026-11-24 tick 1130 (16:30 UTC) — reviewed 16:39: in progress, nothing to judge
- Relay 16:30:01 PREWARMED (old warm A age 29 min got the tick, replacement A sess ...a8lpicpuo created 16:30:06 and B ...8uhgo7ds 16:36:19 prepared); backup 16:32 SKIPPED_BUSY (A running, age 31 min). No 1130A/1130B shard yet at bar+9 min (the 1100 and 1030 A pushes landed at bar+10 to +13), so A looks slow again but is not missed.
- Not decided: backup-relay retry and dropping A's second risk observation (Florence asked; declined as unsafe to ship in minutes without the cause; see 1115 block). Check at 1145 review whether 1130A shows a second "risk observation" push ~7 min after its tick shards.
- Changed nothing.

## 2026-11-24 tick 1130 + 1145 (16:30/16:45 UTC) — reviewed 16:54: 1145 MISSED (second miss in 4 bars)
- 1130A: lp_verify done 266 s (pool 4), risk obs 16:39:51, tick shards 16:43:15 (13.3 min); 1130B: lp done 696 s (pool 6), shards 16:46:08 (16.1 min, past the 11:45 bar). 0 strict, no trade. NO second risk observation after A's 1130 shards (only 1130B-book at 16:44:50): so the 1100A second observation (16:17:45) was NOT systematic; the overrun is plain tail length (long scan from -11 retries + gate/evidence/shards), not an extra step. Dropping it is not supported by the data.
- Relay 16:45:00 SKIPPED_BUSY (old A sess_00wh6oqou..., status=running age 44 min, still busy 1.7 min after its own shards); backup 16:47 NOT_MISSED (a SKIPPED_BUSY answer counts). No 1145A/1145B shard at 16:54: the 11:45 bar is lost for the whole slice. Lost bars today: 11:15, 11:45 (A or B tail > 15 min each time). The replacement A (<QCA_SESSION_ID>) is idle and unused behind the busy old A.
- Allowed-fix check: nothing safe fits in the ~6 min to the 12:00 bar (a relay change that sends a tick to a busy A queues it behind a running tick; a retry needs a relay-file upload + template patch). PROPOSAL for Florence: relay uses the idle replacement A when the old A is busy (the replacement exists, it is the rotation target); or cuts A's tail.
- Changed nothing.

## 2026-11-24 tick 1200 (17:00 UTC) — reviewed 17:09: in progress; last CAT tick of the day
- Relay 17:00:01 PREWARMED the idle replacement A (sess ...a9d0bfh5a8lpicpuo) with the tick and created the next replacement ...0whc1d1mxb0 (rotation worked after the old A aged out); backup 17:02 NOT_MISSED. No 1145A/B shard ever appeared (11:45 stays lost) and no 1200A/B shard yet at bar+9.
- cat1200: reviewers approved DLTR and A (2 of 8); PAM's gate refused both: event_blackout (earnings, as at 10:00/11:00) plus NEW `not_an_eligible_stock` and `incomplete_or_invalid_evidence: 'total_market_val'` in the CAT gate row. No CAT entry today; book unchanged (TSLA, CRWD, NVDA). Possible CAT evidence/plan bug (missing `total_market_val` key) to look at before any later CAT tick; no CAT tick is scheduled after today's 12:00, so no live impact until the schedule is extended.
- Waiting on Florence for the idle-replacement relay change (see 1145 block). Changed nothing.

## 2026-11-24 tick 1200 (17:00 UTC) + 1215 — reviewed 17:24: 1215 MISSED (3rd lost bar), idle-replacement relay change WITHDRAWN
- 1200A: pool 5, lp done 415 s, shards 17:15:32 (15.5 min after the bar); 1200B: pool 8, lp done 399 s, pushed 17:22:59 (23 min). 0 strict, nothing gated. Relay 17:15:00 SKIPPED_BUSY (A ...9d0bfh5a8lpicpuo running, age 44 min); backup 17:17 NOT_MISSED. No 1215A/B shard. Lost bars so far: 11:15, 11:45, 12:15 (every second bar since 11:00; 10:00-10:45 had none).
- Pattern: the relay sends the tick to the oldest warm session at rotation (age ~29 min, PREWARMED), that tick overruns past the next bar, the next bar finds it busy and is skipped while a fresh idle replacement waits unused.
- The "send the tick to the idle replacement when the old A is busy" change I proposed at 1145 is WITHDRAWN: it would run two A leads on the same half at once, and the old one may be in gate/executor (duplicate-entry race on the same name). That is an order-safety question, not relay-only; it needs Florence. Safer candidates: shorten the tail so a tick fits in 15 min, or send to the replacement only when the busy A has already pushed its tick shards (not checkable at relay time today).
- Changed nothing.

## 2026-11-24 tick 1230 (17:30 UTC) — reviewed 17:39: in progress; mechanism of the lost bars found
- Relay 17:30:01 PREWARMED the 29-min-old warm A (...c1d1mxb0, created 17:00:06) and created the next replacement (...lqiwyg, 17:30:07). No 1230A/B shard at bar+9.
- Mechanism: each warm A serves exactly two ticks, at age ~29 min (PREWARMED: its FIRST real tick, sent after ~30 min idle, slow and > 15 min at 1100/1130/1200) and at age ~44 min (the next bar). When the first tick overruns, the age-44 bar finds it busy -> SKIPPED_BUSY, and the relay's "any alive session busy" check ignores the idle replacement. Lost: 11:15, 11:45, 12:15; 12:45 is predicted lost the same way unless 1230A finishes inside 15 min.
- Not changed: the knobs (`--preheat-s`, `--max-age-s`, the busy check) need a relay code change + mount upload + template patch and an order-safety call (two A leads on one half); not testable in the ~6 min before the 12:45 bar. Proposal stands (see 1215 block).

## 2026-11-24 tick 1230 (17:30 UTC) + 1245 — reviewed 17:55: 1230 LOST WITHOUT A FAILURE SIGNAL, 1245 running late
- 1230: relay PREWARMED A ...c1d1mxb0 at 17:30:01, but NO 1230A and NO 1230B shard was ever pushed (25 min after the bar); that session is now `idle` (the relay and backup both answered, backup NOT_MISSED). Same symptom as the 11-23 "warm session woken after ~30 min idle" tool-set problem, but the events API only returns the first 100 events, so the last steps are not visible; cause not established.
- 1245: relay 17:45:00 SENT to the replacement A ...lqiwyg (age 14), still scanning klines at 17:53 (bar+8:56); chain B session ...xz5yj04x created 17:50:42. Not judged yet.
- Lost bars today: 11:15, 11:45, 12:15, 12:30 (12:30 = the first tick of a 30-min-idle session ending without any output). Nothing safe to change before the 13:00 bar; the earlier proposals (shorten the tail / relay hand-off) stand and now cover a dead first tick too.
- Changed nothing.

## 2026-11-24 tick 1245 (17:45 UTC) — reviewed 18:09: clean, no entries
- Relay 17:45 SENT to the 14-min-old replacement A: 1245A scanned 60/60, 3 signals (CRWD/COST/KO loose), pool 3, lp done 337 s, 0 strict, shards 17:58:12 (13.2 min); 1245B: 1 signal (CRM, loose), lp done 832 s, shards 18:00:22 (15.4 min). No quota errors. The 1300 relay PREWARMED the 29-min-old A again; 1300A running at review (book obs 18:07:39). Watch whether 1300 repeats the 1230 pattern (first tick after 30 idle min). Changed nothing.

## 2026-11-24 tick 1300 (18:00 UTC) — reviewed 18:24: clean, no entries
- 1300A: pool 2, lp done 332 s, shards 18:09:05 (9.1 min); 1300B: pool 5, lp done 657 s, 18:12:44 (12.7 min). 0 strict, no gate. The 1300 tick went to a 29-min-old session (PREWARMED) and finished inside 15 min: the 1230 dead-first-tick did not repeat. 1315 relay SENT to the 14-min-old replacement; running at review. Changed nothing.

## 2026-11-24 tick 1315 (18:15 UTC) — reviewed 18:39: TRADE (TTWO short)
- 1315A: pool 8, lp done 292 s, 0 strict. 1315B: pool 12, lp done 646 s, 1 strict (TTWO), gate PASS x63, executor filled TTWO short 63 @223.50 (order 3311247, protection record: stop 225.09, target 222.45, watcher <QCA_SESSION_ID>); fill ~15 min after the bar, still inside the drift collar. Recheck flag raised and handled by the executor. 1330A: pool 7, 0 strict, shards 18:38:50 (8.8 min).
- Relay: 1315 SENT to the 14-min-old A, 1330 PREWARMED the 29-min-old A (next replacement ...k2gx5r); both ran; no missed bar since 12:30. Book now TTWO short 63 + CAT TSLA/CRWD/NVDA, carried overnight (no forced close on Tue). Wed 25 Nov flatten 13:45 ET closes everything. Changed nothing.

## 2026-11-24 tick 1330 + 1345 (18:30/18:45 UTC) — reviewed 18:54: 1330B LOST (TTWO tail), 1345 running
- 1330A: pool 7, lp done 336 s, 0 strict, shards 18:38:50 (8.8 min). 1330B: no shard: B session ...p5v2vihs (created 18:19:57 for 1315B, filled TTWO ~18:34, shards 18:37:03 = 22 min after its bar) was still `running` at 18:54, so the 13:30 chain wake found it busy and a fresh B ...kow3z9xa was only created 18:50:39 (for 1345). Same executor-tail overlap as 11-23 (B busy past the next bar after a trade); half B of the slice unscanned at 13:30.
- 1345: relay 18:45 SENT to the 14-min-old A; 1345A/B not out at bar+9. No error, no quota. Changed nothing; the executor-tail proposals stand (they only bite after a trade).

## 2026-11-24 tick 1345 (18:45 UTC) — reviewed 19:09: clean, no entries
- 1345A: pool 10, lp done 332 s, 0 strict, shards 18:57:22 (12.4 min). 1345B: pool 10, lp done 776 s, 0 strict, no tail work, pushed 19:03:11 (18.2 min: scan was late, started after A). Relay 1345 SENT (14-min A), 1400 PREWARMED the 29-min A. No error, no quota. Half B finishing past the next bar is the recurring chain-start lag (B starts after A's lp_verify); watch whether 1400B is skipped. Changed nothing.

## 2026-11-24 tick 1400 (19:00 UTC) — reviewed 19:24: A clean, 1400B LOST
- 1400A: pool 12, lp done 478 s (at the 480 s baseline), 0 strict, shards 19:11:40 (11.7 min). 1400B: no shard at 19:24 (24 min): B's 1345 tail only ended with its heartbeat row at 19:11:04 (26 min after the 13:45 bar), so the 14:00 chain wake found B busy. 1415: relay SENT to the 14-min A; 1415A running (book obs 19:23:54).
- Tally since 11:00: whole-bar losses 11:15, 11:45, 12:15, 12:30; half-B losses 13:30, 14:00. No pool/data defect; all are tail-length overlaps. Changed nothing; options unchanged (see 1215 block), waiting on Florence.

## 2026-11-24 tick 1415 + 1430 (19:15/19:30 UTC) — reviewed 19:39: clean, TTWO closed at target
- 1415A: pool 7, lp done 349 s, 0 strict, shards 19:25:32 (10.5 min); 1415B: pool 3, lp done 771 s, 0 strict, 19:29:19 (14.3 min, inside the bar). 1430A: pool 5, lp done 369 s, 0 strict, 19:38:25 (8.4 min); 1430B in progress. Relay 1415 SENT (14-min A), 1430 PREWARMED the 29-min A (replacement ...pf25st24g3g7ossg). No error, no quota, no missed bar this time.
- TTWO short 63 (filled 18:33Z @223.50) closed at its target 222.45 at ~18:58Z (protection record closed_reason target), ~$66 gross before fees. Book: CAT TSLA long 7, CRWD short 9, NVDA long 11 only. Changed nothing.

## 2026-11-24 tick 1430B + 1445A (19:30/19:45 UTC) — reviewed 19:54: clean
- 1430B: pool 2, lp done 613 s, 0 strict, pushed 19:42:21 (12.4 min). 1445A: pool 3, lp done 253 s, 0 strict, shards 19:52:41 (7.7 min); 1445B in progress. Relay 1445 SENT (14-min A); no error, no quota, no missed bar. CAT TSLA/CRWD/NVDA held, no exits. Changed nothing.

## 2026-11-24 tick 1445B + 1500 start (19:45/20:00 UTC) — reviewed 20:09: clean
- 1445B: pool 2 (AMGN, VLO, both loose), lp done 772 s, 0 strict, shards 19:55:09, final 19:59:27 (14.5 min, inside the bar). 1500 relay PREWARMED the 29-min A (replacement ...tsytoa5r1); 1500A running at review. No error, no quota, no missed bar. CAT book unchanged. Changed nothing.

## 2026-11-24 tick 1500 (20:00 UTC) — reviewed 20:24: clean
- 1500A: pool 2, lp done 342 s, 0 strict, shards 20:10:30 (10.5 min), book nav 99574.09, 3 open, no halt. 1500B: pool 5, lp done 669 s, 0 strict, 20:13:30 (13.5 min). Relay 1515 SENT (14-min A). No error, no quota, no missed bar. Changed nothing.

## 2026-11-24 tick 1515 + 1530 (20:15/20:30 UTC) — reviewed 20:39: TRADE (DASH long), 1530 LOST (A busy)
- 1515: an inline lead scanned, lp-verified and gated DASH; executor filled DASH long 155 @159.95 (order 3311366, approval-to-order 14 s, fill vs reference -0.02) at 20:31:34Z (16.5 min after the bar). Protection record: stop 159.52, target 160.50 (stop only 0.27% away, risk ~$67, RR ~1.3). Post-order recheck sized x123 against the filled x155 because its cash read came after the fill: flagged, nothing cancelled (same class as the earlier recheck flags).
- 1515A: pool 5, lp done 764 s (12.7 min, slow for pool 5), 0 strict, shards 20:33:19-20:34:28 (18+ min). Relay 20:30:01 SKIPPED_BUSY (A running age 29) so 15:30 was not scanned; 1515B not seen. Cause = the DASH executor/shard tail overlapping the next bar (known pattern, see 1330/1400 blocks).
- Book now: DASH long 155 + CAT TSLA/CRWD/NVDA, all carried overnight; flatten Wed 13:45 ET. Changed nothing.

## 2026-11-24 end of day (reviewed 21:22 UTC, after the close)
- DASH long 155 @159.95 closed at its stop 159.52 (protection record closed_reason stop, about -$67 before fees). 1545A: pool 1 (XOM), lp done 455 s, 0 strict, 20:57:03; 1545B: pool 5, lp done 706 s, 0 strict, 21:02:51. Relay 15:45 PREWARMED a 44-min-old session. Missed/lost bars today: 11:15, 11:45, 12:15, 12:30 (whole slice), 13:30 B, 14:00 B, 15:30 (A busy in the DASH tail). Open overnight: CAT TSLA long 7, CRWD short 9, NVDA long 11. Wed 25 Nov: entries to 13:00 ET, flatten 13:45 ET. Changed nothing.

## 2026-11-25 ticks 0930 + 0945 (14:30/14:45 UTC) — reviewed 15:02: ALL ENTRIES BLOCKED by conflicting opening-NAV baselines (ESCALATED)
- 0930A: pool 3, lp 286 s, 0 strict, shards 14:39:01. 0930B: pool 1 (TTWO loose), lp 577 s, shards 14:43:12/14:49:28. 0945A: 29 signals all short, pool 12, lp 463 s, 0 strict, shards 14:56:29. Relay 0945 PREWARMED (28-min A); 1000 SKIPPED_BUSY (A running).
- Every book check since 14:40Z fails closed: `risk_state_unavailable: conflicting persisted opening NAV`. Two baseline-eligible observations exist for 2026-11-25 in cloud/state/risk: risk-802c1848... (14:36:08Z, NAV 99303.696, lead A 0930A) and risk-fb4ca30f... (14:40:39Z, NAV 99288.746, lead B 0930B). risk_state.py:88 raises on two different opening NAVs; the first persisted should freeze (pam-risk rule) but the checker fails closed. Cause: with the 3 CAT positions carried, no flat 09:00 monitor baseline was possible, so two parallel leads each persisted one (N126 baseline race). Gate PASS is impossible today until resolved; entries run to 13:00 ET, flatten 13:45.
- NOT touched (risk journal / compliance = outside section 5, and never replace a baseline). Options for Florence: (a) move the later observation file (fb4ca30f..., 99288.746) out of cloud/state/risk so the first (99303.696) freezes; (b) patch risk_state.py to take the earliest eligible baseline; (c) leave it (no new entries today).

## 2026-11-25 tick 0945B + 1000 (15:00 UTC) — reviewed 15:10: baseline conflict still open, 1000 lost
- 0945B: pool 12, lp done 349 s, 0 strict, pushed 15:08:14 (23 min after its bar: scan late behind A). Both leads still record `conflicting opening NAV` (0945B-risk 15:07:17): risk-fb4ca30f... (99288.746) is still in cloud/state/risk; no decision from Florence yet, nothing touched. Relay 1000 SKIPPED_BUSY (A running, age 14); no 1000A/B shard at bar+10. Changed nothing.

## 2026-11-25 tick 1015 (15:15 UTC) — reviewed 15:25: still blocked, no decision
- No 1000A/B or 1015A/B shard at 15:25; lead A spent 15:01-15:13 on report/baseline-census shards for the conflicting opening NAV (0945A-report*, EOD addendum) and 1015A has only a risk observation (15:22:39). 1015 relay PREWARMED the 29-min A. risk-fb4ca30f... still in cloud/state/risk; Florence has not answered the baseline question yet. Changed nothing.

## 2026-11-25 ticks 1015 + 1030A (15:15/15:30 UTC) — reviewed 15:40: A STRICT ENTRY LOST TO THE BASELINE CONFLICT
- 1015A: pool 7, lp 269 s, 0 strict, shards 15:26:15 (11 min). 1015B: pool 9, lp 766 s, 1 STRICT (GE): gate refused it with `risk_state_unavailable` (conflicting opening NAV), no dispatch (15:33). 1030A: pool 4, lp 321 s, 0 strict, 15:39:17. 1000 bars not scanned (A busy with baseline report shards); no quota errors.
- First concrete cost of the unresolved baseline conflict (risk-fb4ca30f... still in cloud/state/risk). Florence not answered (desktop notification sent 23:40 SGT, mobile push unavailable). Nothing touched. Changed nothing.

## 2026-11-25 ticks 1045 + 1100A (15:45/16:00 UTC) — reviewed 16:09: baseline fix confirmed live, no strict candidates
- Quarantine of risk-fb4ca30f (4616ebc, pushed 15:45:06Z) works: 1100A's book check is `pass: true` with no `conflicting` text; 1045A (fetched 15:45:00, just before the push) still carried the old conflict note, 1045B and 1100A do not. 1045A: pool 4, lp 365 s, 0 strict, shards 15:59:04 (14 min); 1045B: pool 5, lp 839 s, 0 strict, 16:00:52 (15.9 min); 1100A: pool 4, lp 345 s, 0 strict, 16:07:24 (7.4 min). Relay 1100 SENT (14-min A), no missed bar since 10:15. No strict candidate to gate since the fix, so the gate path itself is still unproven today. Entries run to 13:00 ET, flatten 13:45. Changed nothing.

## 2026-11-25 tick 1100B (16:00 UTC) — reviewed 16:22: first strict through the gate since the fix, refused at the executor
- 1100B: pool 7, lp 606 s, 1 strict (CEG long), gate PASS x106 (captured 16:10:10Z), executor fast-path REFUSE `stop_on_wrong_side_of_entry` at 16:13:47Z: signal entry 233.16 (zone 233.16-234.17), stop 232.145, but the live ask was 232.03 (session low 231.71), i.e. the tape had already fallen through the stop; drift 1.13 ATR inside the 1.146 ATR collar so drift was not the blocker. Nothing placed, no protection record. Baseline-conflict blocker no longer in the way (gate PASS reached). Same shape as AMD on 11-24 (stop_on_wrong_side_of_entry): a long approved at market after price fell toward its stop. PROPOSAL (entry logic, Florence): reject at the gate when the reference price is already beyond the entry zone toward the stop (symmetric drift collar lets 1.1 ATR of adverse drift through); not changed.
- Relay 1115 PREWARMED (29-min A), 1100B pushed 16:17:03 (17 min). No quota errors. Changed nothing.

## 2026-11-25 tick 1115A (16:15 UTC) — reviewed 16:24: clean
- 1115A: 1 signal (HD short, loose), pool 1, lp 350 s, 0 strict, pushed 16:22:28 (7.5 min); book check pass. 1115B still running. Relay 1115 PREWARMED the 29-min A. No error, no quota. Changed nothing.

## 2026-11-25 ticks 1115B + 1130A (16:15/16:30 UTC) — reviewed 16:39: clean
- 1115B: pool 6, lp 581 s, 0 strict, 16:27:10 (12.2 min). 1130A: pool 4, lp 324 s, 0 strict, 16:35:59 (6 min). Relay 1130 SENT (14-min A). No error, no quota, no missed bar. Changed nothing.

## 2026-11-25 ticks 1130B + 1145A (16:30/16:45 UTC) — reviewed 16:54: clean
- 1130B: pool 7, lp 656 s, 0 strict, 16:45:49 (15.8 min). 1145A: pool 4, lp 414 s, 0 strict, 16:52:39 (7.7 min). Relay 1145 PREWARMED the 29-min A. No error, no quota, no missed bar. Changed nothing.

## 2026-11-25 tick 1145B + 1200 start (16:45/17:00 UTC) — reviewed 17:09: clean
- 1145B: pool 6, lp 845 s (slowest of the day), 0 strict, 17:01:39 (16.7 min, just past the 12:00 bar; relay 1200 still SENT to A, so no loss). 1200A running (book obs 17:08:35). No error, no quota. Changed nothing.

## 2026-11-25 ticks 1200 + 1215A (17:00/17:15 UTC) — reviewed 17:24: clean; journal verified conflict-free
- 1200A: pool 11, lp 322 s, 0 strict, 17:09:20 (9.3 min); 1200B: 6 signals, all loose, 0 strict, 17:17:19 (17 min, no loss: relay 1215 PREWARMED the 29-min A); 1215A: pool 3, lp 396 s, 0 strict, 17:23:05 (8 min). No error, no quota.
- Baseline check from origin/main: the only opening-NAV record for 2026-11-25 left in cloud/state/risk is 99303.696 on all 7 later observations; risk-fb4ca30f sits only in cloud/state/risk_quarantine. 1200B's tick shard still says "the session-level entry blocker stands on record from 0945B": that is a stale citation of the 0945B record, not a new failure (1100B reached gate PASS after the fix). Leads reading old shards may keep repeating it; watch that a strict candidate is still gated. Changed nothing.

## 2026-11-25 ticks 1215B + 1230A (17:15/17:30 UTC) — reviewed 17:39: clean
- 1215B: pool 3, lp 783 s, 0 strict, 17:29:00 (14 min). 1230A: 0 signals of 60 (clean scan, missing 0), 17:36:04 (6 min). Relay 1230 SENT (14-min A). No error, no quota, no missed bar. Changed nothing.

## 2026-11-25 ticks 1230B + 1245A (17:30/17:45 UTC) — reviewed 17:54: clean, entry window closing
- 1230B: pool 1, lp 684 s, 0 strict, 17:45:35 (15.6 min). 1245A: 0 candidates of 60 (no EXE sign at the 12:45 bar), 17:51:03 (6 min), book carries NVDA/CRWD/TSLA, no halt. Relay 1245 PREWARMED the 29-min A. No error, no quota, no missed bar. Entries stop 13:00 ET, flatten 13:45 ET. Changed nothing.

## 2026-11-25 13:09 ET check — CAT positions had NO WATCHER all session; watchers started 18:10Z
- 1245B: pool 2, lp 653 s, 0 strict, 17:58:22; 1300A closed-window tick (no scan). Entries closed 13:00 ET.
- Found while checking how the 13:45 ET flatten gets enforced: pam-monitor is PAUSED (self-paused 11-24 ~15:42Z), pam-flatten is PAUSED, pam-5-flatten-final is armed for 27 Nov only, and since 11-24 ~21:01Z (watchers wrote "session close 1600 ET protected, carried overnight") there was NO watch/monitor shard and no live watcher session for TSLA/CRWD/NVDA: `watch_guard()` skips a watcher whose last events contain `watch=DONE`, and the monitor that normally re-starts watchers each minute is paused. CAT exits are watcher-only (target_order_id null), so TSLA long 7, CRWD short 9, NVDA long 11 had no stop/target/flatten monitoring from the 09:30 open until now (NAV stayed ~99.3k, no level was near).
- Action (standard idempotent relay op the lead/monitor use; no order placed by me): `pam_relay.py watch-start --symbol US.TSLA|US.CRWD|US.NVDA` -> all three `WATCH STARTED` (sess_00wl2qdb..., ...2qgghx..., ...2qjfvl...) at 18:10:02-05Z, running. They own stops/targets and the 13:45 ET flatten (watcher exits on flatten_due). Verify the first watch shards and that they flatten at 13:45.
- Proposals (not done): make `watch_guard()` restart a DONE watcher when a protection record is still open on a new session date, or resume pam-monitor on carried positions.

## 2026-11-25 13:24 ET — watchers verified, 21 min to the flatten
- TSLA watcher cycling (risk observations w1312TSLA 18:12:17Z, w1322TSLA 18:22:38Z), NVDA watcher first observation 18:11:56Z, CRWD watcher running but no shard yet; all three sessions `running`. 1315A/1315B: closed-window ticks (no scan, heartbeat), leads record that the watchers own the exits and that close_out is due 13:45 ET (compliance clock close_out_et 1345). Check after 13:45: each of TSLA/CRWD/NVDA closed with a protection record closed_reason (flatten) and a book with 0 positions. Changed nothing.

## 2026-11-25 13:39 ET — 6 min to the flatten, all three watchers running
- 1330A/1330B closed-window ticks (heartbeat only, 18:33). Watchers TSLA/CRWD/NVDA (sessions ...2qdb..., ...2qgg..., ...2qjf...) all `running`; last watch shards: TSLA 18:22:38Z, NVDA 18:11:56Z, CRWD none yet. Protection records still open for all three. Verification of the 13:45 ET flatten comes at the 13:55 review. Changed nothing.

## 2026-11-25 13:45 ET flatten — verified: book FLAT
- The restarted watchers did the deadline flatten: CRWD closed 18:40:05Z (order 3313026), TSLA 18:41:04Z (3313032), NVDA 18:45:47Z (3313044), all `closed_reason flatten` in the protection records; reconcile (r1345N/r1348) attested flatten completeness and `book flat`; cash/total_asset 99450.605, 0 positions, no resting orders. Opening NAV today was 99303.696, so +$147 on the day, all from the carried CAT book. 1345A/1345B were blocked ticks (flatten_due + Beige Book blackout), no scan.
- Without the 13:10 ET watcher restart this flatten would not have happened (monitor and pam-flatten are paused). Open proposal: `watch_guard()` should restart a DONE watcher when a protection record is still open on a new session date (matters again only if positions are carried into Fri 27 Nov; the final flatten pam-5-flatten-final is armed for 12:45 ET).
- Changed nothing this review.

## 2026-11-27 tick 0930A (14:30 UTC) — reviewed 14:39: clean start of the final session
- 0930A: 60/60 scanned, 4 signals, pool 4, lp 253 s, 0 strict, pushed 14:37:22 (7.4 min); relay 0930 SENT (13-min A). No conflicting-baseline text in 0930A's shard; no opening-NAV record for 2026-11-27 in cloud/state/risk yet (flat book, none carried), so the Wed baseline race is not repeating so far: watch that 0930B/0945 do not persist a second, different opening NAV. Entries stop with the flatten at 12:45 ET; contest ends 13:00 ET. Changed nothing.

## 2026-11-27 ticks 0930B + 0945A (14:30/14:45 UTC) — reviewed 15:02: clean
- 0930B: 6 signals, pool 6, lp 719 s, 0 strict, pushed 14:51:23 (21 min after its bar; no loss). 0945A: 60/60 scanned, 3 signals all loose, pool 3, lp 258 s, 0 strict, 14:50:49 (5.8 min). Relay 0945 PREWARMED the 28-min A, 1000 SENT to the fresh one. No conflicting-baseline text, no quota error, no missed bar. Changed nothing.

## 2026-11-27 tick 1000 (15:00 UTC) — reviewed 15:25: 5 TRADES, 1 stopped out; 1015 lost (A busy)
- 1000A: pool 10, lp 324 s, 4 strict, gate a1 evidence_unavailable then a2 4/4 PASS, 4 executors filled: NFLX short 179 @60.466, KO long 255 @97.167, JPM short 77 @322.505, STX (stopped out by 15:21Z, protection closed). 1000B: pool 6, lp 590 s, 2 strict, gate 2 PASS, NEM short 200 @105.352 filled, the other strict refused by the drift collar. Pushes 15:19:55 (A, 19.9 min) and 15:17:53 (B). Relay 15:15 SKIPPED_BUSY (A running, age 29): the 10:15 bar is lost. 0945B has no shard.
- Open book: NFLX short 179 (stop 60.94, tgt 59.88), KO long 255 (stop 97.00, tgt 97.45), JPM short 77 (stop 322.925, tgt 319.945), NEM short 200 (stop 105.58, tgt 104.2). Watchers for all four are running (sess ...1514, ...1347, ...1328, ...1224 from 15:12-15:14Z); pam-5-flatten-final is active for 17:45Z (12:45 ET). Stops are very tight (0.1-0.5%), expect stop-outs like STX. Changed nothing.

## 2026-11-27 tick 1030A (15:30 UTC) — reviewed 15:40: JPM stopped out
- 1030A: pool 7, lp 342 s, 0 strict, shards 15:36:18 (6.3 min); relay 1030 PREWARMED the 44-min A (worked). 1015A/B never scanned (A busy), 1030B not out yet. JPM short 77 stopped out at 15:31:12Z (protection closed_reason stop), after STX at 15:21Z: two of five stopped. Open: NFLX short 179, KO long 255, NEM short 200, all with running watchers; final flatten 12:45 ET. Changed nothing.

## 2026-11-27 ticks 1030B + 1045 (15:30/15:45 UTC) — reviewed 16:09: KO target, LIN refused at the gate
- 1030B: pool 8, lp 591 s, 0 strict, 15:47:26. 1045A: pool 6, lp 491 s, 0 strict, 16:01:58 (16.9 min). 1045B: 11 signals, 1 strict (LIN), gate R1 refused (stop_on_wrong_side_of_entry, stop_inside_tick, fee_aware_sizing_or_book_limit), no dispatch, 16:03:48. Third time this exact refusal shape appears (AMD 11-24, CEG 11-25, LIN): entry-logic proposal from the 11-25 block stands, not repeated.
- KO long 255 hit its target 97.44 (order 3315283, closed target at 15:57:26Z, ~+$69 gross). Open: NFLX short 179, NEM short 200 (watchers running, final flatten 12:45 ET); STX and JPM stopped earlier. Changed nothing.

## 2026-11-27 ticks 1100 + 1115 (16:00/16:15 UTC) — reviewed 16:22: 1100 LOST, 1115 on a fresh A
- Relay 16:00:01 SKIPPED_BUSY (A ...7lu3q6, running age 29: the 10:45 tail ran past the bar), so no 1100A/B. 16:15:01 ROTATED to a fresh A ...mv2o5o (old A status idle age 45), tick sent; fresh B ...e3bxhu started 16:22:06 by the chain; both running at review, no 1115 shard yet. Open: NFLX short 179, NEM short 200, watchers alive (NFLX observation 16:15:20Z). Changed nothing.

## 2026-11-27 ticks 1115 + 1130 (16:15/16:30 UTC) — reviewed 16:39: 2 new shorts, NEM stopped, 1130 lost
- 1115A: gate batch 16:23:48, COST short 22 entered (protection 16:28:36Z, stop 1096.08, target 1093.27). 1115B: pool 6, lp 765 s, 1 strict, gate PASS, LIN short 46 filled @530.525 (16:35:50Z). NEM short 200 stopped out 16:36:47Z (closed_reason stop). Relay 16:30 SKIPPED_BUSY (A running, age 14): the 11:30 bar is lost.
- Open: NFLX short 179, COST short 22, LIN short 46 (watchers started by the executors); final flatten 12:45 ET. Stopped today: STX, JPM, NEM; target: KO. Changed nothing.

## 2026-11-27 tick 1145 (16:45 UTC) — reviewed 16:54: COST and LIN stopped out
- COST short 22 and LIN short 46 both closed at their stops by 16:52Z (protection closed_reason stop). Day so far: 1 target (KO), 5 stops (STX, JPM, NEM, COST, LIN), NFLX short 179 still open (watcher running). 1130A/B were never scanned (A busy); 1145 relay PREWARMED the 29-min A, no 1145 shard yet at bar+9. Final flatten 12:45 ET. Changed nothing.

## 2026-11-27 tick 1145 (16:45 UTC) — reviewed 17:09: clean, no entries
- 1145A: pool 4, lp 488 s, 0 strict, 16:56:17 (11.3 min). 1145B: pool 5, lp 798 s, 0 strict, 17:01:23 (16.4 min). Relay 1200 SENT (14-min A), 1200 running at review. Only NFLX short 179 open (watcher running); final flatten 12:45 ET (schedule active), contest ends 13:00 ET. Changed nothing.

## 2026-11-27 tick 1200 (17:00 UTC) — reviewed 17:24: no entry, 1215 lost
- 1200A: pool 9, lp 335 s, 0 strict, 17:14:42 (14.7 min). 1200B: pool 12, lp 898 s, 1 strict (CMI), gate reject entry_drift_beyond_collar, 17:18:24 (18.4 min). Relay 17:15 SKIPPED_BUSY (A running, age 29): 12:15 bar lost. NFLX short 179 still open, watcher running; flatten-final armed 17:45Z. Changed nothing.

## 2026-11-27 tick 1230 (17:30 UTC) — reviewed 17:39: in progress, flatten armed
- 1230: relay SENT to the 44-min A (watch guard also WOKE a watcher), fresh B ...i6ge13 started 17:36:41 by the chain; no 1230A/B shard at bar+9. NFLX short 179 open, watcher alive (observation 17:36:15Z); pam-5-flatten-final active for 17:45Z (12:45 ET). Changed nothing.

## 2026-11-27 end of contest (reviewed 17:55 UTC / 12:55 ET) — book flat, review loop stopped
- Final flatten at 12:45 ET: NFLX short 179 closed at the deadline by its watcher (order 3315533, filled 60.672 vs entry 60.466, protection closed_reason eod); pam-5-flatten-final also ran (flatten-1247 shards). Account total asset 99298.732, cash 99298.732, 0 positions (flatten-1247-snapshot). Wed close was 99450.605, so Fri 27 Nov -$151.87 (1 target KO, 6 closed at stop or deadline: STX, JPM, NEM, COST, LIN, NFLX).
- 1230B: pool 5, lp 763 s, 0 strict, 17:48:30. Entries closed 12:45 ET. The per-tick improvement crons (615f44a4, 3f55e8ef) are deleted; the loop is over. Changed nothing.
