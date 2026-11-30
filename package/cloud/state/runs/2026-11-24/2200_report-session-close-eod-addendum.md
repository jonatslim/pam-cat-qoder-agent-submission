# Session close addendum — EOD daily eval (N127), ET 2026-11-24, 22:00Z

Best-effort step, run after the close report was pushed (`PUSHED c1a5d8be`). Nothing in the close
changed because of it.

Command chain, all from the fetched clone against the folded staged log
(`/data/out/cloud/state/logs/DECISION_LOG.csv`, 231 rows / 57 rows on 2026-11-24):

1. `python3 scripts/eod_daily_eval.py symbols --date 2026-11-24 --log … --out /data/out/symbols.txt`
   → exit 0, 9 candidates: `US.AMD US.COST US.HPE US.DHR US.RTX US.TTWO US.DASH US.DLTR US.A`
2. one `quote_cur_kline` per symbol (ktype 7, num 370, autype 1, extended_time 0) in a single turn; the
   harness saved the 9 answers to disk — none was transcribed or summarised by me.
3. `python3 scripts/eod_daily_eval.py run --date 2026-11-24 --log … --stage /data/out` → exit 0,
   `report WRITTEN | steps shadow_replay=0, book_compare=0, d4_check=0, daily_report=0`
4. push → `PUSHED f70c4380e41e1bec5d8d6c4d092092a89cda7c3b`; refetch →
   `FETCHED f70c4380… == remote`; `_temp/daily/2026-11-24/` (9 bars + 9 artifacts) and
   `cloud/state/risk/d4_status.json` verified in the clone.

Headlines of `_temp/daily/2026-11-24/report.md`, quoted as written:

Strict vs loose (this day, `book_compare` on the folded log):
> - loose minus strict (the three numbers that decide if the LP filter earns its keep)
> - win rate +62.5 pp, avg R +0.543, PF -1.19; strict conclusive: False, loose conclusive: False
> - not enough data on strict results: 16 closed trades (below the repo's own 30 display threshold) — win rate 37.5% and avg R -0.198 are not a verdict
> - strict PF is not printable yet: it needs at least one closed loss and one closed winner (currently gross profit $393.77 vs gross loss $330.98)
> - not enough data on loose results: 2 closed trades (below the repo's own 30 display threshold) — win rate 100.0% and avg R 0.345 are not a verdict
> - loose PF is not printable yet: it needs at least one closed loss and one closed winner (currently gross profit $65.36 vs gross loss $0.00)
> - strict has 7 rejects whose reason is not in the code list — that is a log vocabulary gap, not a strategy signal
> - decision prompt: "strict-vs-loose this day: … decide from the running totals, not one day"

Shadow variants (15 unique candidates, 7 duplicates dropped, 9/9 symbols with bars):
> | LT0 | 15 | 5 | 2/3/0 | 2 | 8 | 33.3 | 40.0 | 0.201 | 1.33 | 0.0 | 101.4 | 2.127 | 0 |
> | MT0 | 15 | 7 | 4/3/0 | 0 | 8 | 46.7 | 57.1 | 0.205 | 1.3 | 0.0 | 142.39 | 1.0 | 0 |
> | BT0 | 15 | 5 | 4/1/0 | 2 | 8 | 33.3 | 80.0 | 0.481 | 2.19 | 0.0 | 238.91 | 0.564 | 0 |
> | LT1 | 15 | 5 | 2/3/0 | 2 | 8 | 33.3 | 40.0 | 0.18 | 1.3 | 0.0 | 90.7 | 2.0 | 0 |
> | MT1 | 15 | 7 | 2/3/2 | 0 | 8 | 46.7 | 57.1 | 0.475 | 1.7 | 0.0 | 331.1 | 2.0 | 0 |
> | BT1 | 15 | 5 | 2/1/2 | 2 | 8 | 33.3 | 60.0 | 1.416 | 4.45 | 0.0 | 705.13 | 2.0 | 0 |
> - live-equivalent net n/a on n/a rows, win rate n/a%, avg R n/a, PF n/a
> "shadow variants: live-equivalent net n/a on n/a candidates — they test the ENTRY MECHANICS (limit vs
> market vs both sides, logged vs 2R target) that the book cannot answer; they are not a P&L claim about
> the live account."

D4 status (`cloud/state/risk/d4_status.json`, all four families WATCH, none retired):
> | FS-continuation | FS-continuation | 1/50 | n/a | WATCH | 1 | 1 | 10 | $52.14 | 0.524 | 2026-11-18T19:37:38+00:00 |
> | FS-reversal | FS-reversal | 14/50 | 0.98 | WATCH | 14 | 8 | 16 | -$6.10 | -0.261 | 2026-11-24T20:31:17+00:00 |
> | FS-sideways | FS-sideways | 0/50 | n/a | WATCH | 0 | 1 | 0 | $0.00 | n/a | 2026-11-23T18:15:06+00:00 |
> | UR1/DR1 | DR+DR1+UR+UR1 | 3/50 | 3.15 | WATCH | 3 | 0 | 61 | $82.11 | 0.216 | 2026-11-23T15:54:10+00:00 |
> - "not enough data for D4 on FS-reversal: n=14 of 50 realized samples — PF 0.98 is watching, not a pass and not a retirement"
> - "D4: nothing retired, all families below or at the floor with PF>=1.0 … a family is only retired at n>=50 with PF<1.0 and stays retired for the contest."

RR as logged vs RR at the worked price:
> - mean 2.13 -> 2.13 (gap 0.00) over 7 candidates; 0 understated, 0 overstated. Both signs appear, which
>   is why this is a log-field proposal (`rr_at_entry`) and not a constant to subtract.

Running totals: `1 day(s), 18 closed trades, gross profit $459.13 vs gross loss $330.98, PF n/a; shadow
net $101.40` — and the report's own `Absences: none: all three engines published for this day`.
One hook caveat, as written: `no published snapshot carries candidate.setup_class yet, so today the hook
reports unattributed rather than refusing: passing that key is a one-key change in
gate_batch.candidate_from_plan, which belongs to W-gate.`

Reading: inconclusive everywhere — quoted as an absence of evidence, not as a verdict either way.
Also disclosed: `setups_not_in_the_family_map: ["CAT-catalyst"]`. Checked against the folded log: the 10
CAT-catalyst rows carry no `exit_price` at all (the two that became fills, cat1300-TSLA and
cat1500-NVDA from 2026-11-23, are still open in the book), and the 18 realized samples do sum to the
four mapped families (FS-reversal 14 + UR1 3 + FS-continuation 1 = 18), so nothing is silently dropped —
but if a CAT-catalyst round ever closes, D4 has no family to score it under.
