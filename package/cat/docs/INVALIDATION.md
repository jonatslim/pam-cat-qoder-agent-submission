# CAT invalidation (fixed before the first trade, 2026-11-23)

Per trade
- Exit at the stop (entry -/+ 1.5 x ATR14), on a thesis break (catalyst retracted, contradicted or guidance withdrawn), or at the close of the 3rd session.

Lane level (the test that matters)
- The agent logs a verdict on EVERY gap candidate, including rejects. After 20 closed approved trades: if approved PF < 1.0, or approved avg R <= rejected-shadow avg R, the agent adds no value over the mechanical screen and the lane is RETIRED (no new entries, open trades run to their exits).
- Calibration: conviction 1-5 must not be anti-monotone with outcome; reported, not a kill by itself.

Process (fail closed)
- No cited source (title + publish time), no written thesis, or no written invalidation -> auto-reject.
- Catalyst older than 24 h, ambiguous direction, or a tool error / empty news result -> no trade.

Book
- Pause new entries after 4 consecutive losses or a -1% NAV day for this lane.
- Shared kill switches (2% daily / 5% portfolio) and the human override apply unchanged.
- Hard cap: 50% of NAV open notional for this lane.


## Amendment 2026-11-24 (Florence)
Candidate screen widened from |gap| >= 5% and volume_ratio >= 2 to |gap| >= 3% and volume_ratio >= 1.5; review cap raised from 8 to 20 names per tick; the reviewer approves a clear in-window primary-source surprise when the gap is about as large as the news (previously only when the news was bigger than the gap). Reason: 0 of 29 candidate looks approved in the first three ticks. The invalidation rules above are unchanged (fail closed; retire after 20 closed approved trades if approved PF < 1.0 or approved avg R <= rejected-shadow avg R).

- Hard cap: 50% of NAV open notional; risk $250 per trade (raised from $100 by Florence 2026-11-24, 5 names x $250 = 1.25% of NAV worst case, under the 2% daily kill switch); no single stock above the contest's 40%-of-initial-assets rule (gate: min($35,000, 40% initial, 40% NAV)).

## Amendment 2 - 2026-11-24 (Florence): holding window and exit tagging
- The contest flattens every position at 13:45 ET on Wed 25 Nov and 12:45 ET on Fri 27 Nov (PAM's rule, kept). A CAT position therefore gets at most about 2 sessions, not the 3 the thesis assumes; a position opened Tue afternoon would get under 1.
- **No new CAT entries from the 13:00 ET tick on Tue 24 Nov.** `cat-tick` now fires 10:00, 11:00, 12:00 ET on 24 Nov only (new schedule <QCA_SCHEDULE_ID>; the hourly weekday schedule <QCA_SCHEDULE_ID> is paused, not deleted). Open positions are untouched: exits stay with PAM's watchers and the flatten.
- Every live exit is tagged stop | target | time_flatten | thesis | other (`scripts/cat_exits.py`). `time_flatten` exits are reported separately and are NOT counted as thesis wins or losses when judging the lane; the retire rule above still counts only completed trades, so judge it on stop/target exits plus the verdict-replay evidence (`cat_evidence.py`).
