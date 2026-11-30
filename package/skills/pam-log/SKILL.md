---
name: pam-log
description: Write one row to the decision log in the exact schema, including rejects. Use after any evaluation, order, fill or exit, and whenever a log row is being checked or repaired.
---

# The decision log

`cloud/state/logs/DECISION_LOG.csv` is the audit trail the contest is scored on. It is **not
backfillable** — a row that was not written at the moment of the decision is permanently gone — so it is
written by four different roles and must be one artifact, not four dialects.

**One writer for the committed file: `pam-report`.** Every other role writes its own
`cloud/state/runs/<et_session_date>/<hhmm>_*.csv` fragment and lets the report role fold them in. Never
edit another run's file, and never write outside `cloud/state/`.

## The schema — 23 columns, fixed order

```
ts,ticker,tf,setup_class,book,signal_bar,entry,stop,target,RR,size,notional,risk_intended,risk_realized,gate_results,order_id,fill_price,exit_price,exit_reason,R_realized,pf_contrib,reason_if_rejected,rule_ref
```

| Column | Rule |
|---|---|
| `ts` | UTC ISO-8601 of the evaluation, not of the bar |
| `ticker` | **normalized: bare, upper** — `AAPL` |
| `tf` | the timeframe the signal was computed on (`M15`) |
| `setup_class` | `UR1` \| `DR1` \| `FS-reversal` \| `FS-continuation` \| `FS-sideways` |
| `book` | `strict` or `loose` — see below |
| `signal_bar` | the bar time that produced the signal, as **epoch seconds** (`1795031100`). The fold accepts ISO-8601 (offset or `Z`), epoch seconds, epoch milliseconds and compact ET `YYYYMMDDHHMM`, then **stores seconds**; a bare date, a range or prose is refused rather than guessed at |
| `entry` `stop` `target` | the three prices **as sized**. If the stop moves, the size moves with it |
| `RR` | `(\|target-entry\|) / (\|entry-stop\|)` |
| `size` `notional` | post-`floor()`, post-cap |
| `risk_intended` | always 100 while R1 stands |
| `risk_realized` | `size × \|entry-stop\|`. **The R-stats read this column, never the intended one** |
| `gate_results` | per-limit pass/fail, e.g. `R1:pass\|R3:pass\|R7:n-a\|R8:pass`. **`|` is the canonical intra-field separator** — gate evidence, `rule_ref` chains. Already-pushed rows contain `;` and `:`; `scripts/pam_ledger.py` normalises them **on the fold**, and **never rewrites pushed history to match** |
| `order_id` `fill_price` | from the sim readback; blank until filled |
| `exit_price` `exit_reason` | `target` \| `stop` \| `flush` \| `eod` \| `flatten` — one of those five words only. `exit_reason` records the **mechanism that closed the trade**, never the leg that was filed: a close-side limit that filled at or on the favourable side of its own trigger is `flatten` (N84's META 3299828 — a SELL *limit* priced below the market was marketable, so it filled at 615.472 and the position was flattened; nothing ever stopped there). `stop` is reserved for a close a monitor actually fired, and a shard that writes `stop` without naming that monitor's session id in `reason_if_rejected` is **refused, not relabelled**. `stop_monitored` is not a value: the live executor text that says "Report `exit_reason stop_monitored`, never a native stop" is the defect N91 fixes — write `stop` **plus the session id**. The calendar deadline is `eod`, not `flatten` |
| `R_realized` | `(exit-entry)/(entry-stop)` for a winner, negated for a loser |
| `pf_contrib` | `R_realized × risk_realized` |
| `reason_if_rejected` | plain sentence naming the rule |
| `rule_ref` | the id: `R4`, `R6`, `entry_window`, `blackout`, `order_ceiling`, `no_capacity`, `broker_untradeable`, `displaced`, `degraded_bullet`, `approval_lapsed_at_executor`. **Cite a plan rule as `§2.1 R#`** (the section where the rule is actually written) — `ledger_stats.py` accepts a bare `R4` or a `§`-prefixed id, but bare ids do not pin the section, and the fold only *requires* the `§` form for the three ids the plan gives a home to: `entry_window` → `§0.2`, `blackout` → `§0.3`, `order_ceiling` → `§0.4`. A machine reason code (`strict_equity_allowlist_required`, `outside_shortlist_cut`, `valid_until_expired`) is written **bare and with no invented `§`**: measured on the live log, 60 of 65 `rule_ref`s are exactly that, so the `§` prefix is for plan rules and never fabricated for a code |

## Rejects get rows too

An evaluation that did not become an order is logged with `size`, `order_id`, `fill_price` empty and
`reason_if_rejected` + `rule_ref` filled. The deck has to show what failed and why; a log containing only
the trades is a marketing document, and one missing row is indistinguishable from a run that never fired.

**Put the kind in `rule_ref`, not in the sentence** (N110/N115). Neither class is a column: `ledger_stats.py`
and `pam_ledger.py` derive it from these two fields — one classifier, the dashboard's, which `pam_ledger`
delegates to so a kind cannot be infrastructure in one file and broker in the other — so `R1`–`R8` →
*strategy*; `no_capacity`, `blackout`, `entry_window`, `order_ceiling`, `degraded_bullet`, `displaced`,
`approval_lapsed_at_executor` → *infrastructure*; `broker_untradeable` →
*broker*. Only strategy rejects enter win-rate and expectancy. Prose is evidence, not a key — a
`reason_if_rejected` that merely contains the word "broker" or "capacity" already moved 8 of the first 65
real rows into the wrong bucket, so name the mechanism in the sentence and the kind in `rule_ref`.
A reason code that is in none of those lists is reported **`unclassified`**, never defaulted to `strategy`:
`§2.4`'s capacity claim and N110's budget claim are only falsifiable if the infrastructure count is real, so
naming the kind is not housekeeping, it is what makes the statistic mean something (N114).

## Who owns which columns (N89)

Two writers can legitimately disagree about one trade, and the fold must not choose silently. The split:

| Columns | Owner | Why |
|---|---|---|
| `fill_price`, `order_id`, `entry`, `stop`, `target`, `size`, `notional`, `risk_intended`, `risk_realized`, `exit_price`, `exit_reason` | the **executor's shard** | it is the party that saw the book and holds the venue's answer |
| `RR`, `R_realized`, `pf_contrib`, `gate_results` rollups, `book`, `tf`, `setup_class` | **`pam-report`** | derived from the plan and the parameters, and the report is the only writer of the committed file |
| `ts`, `ticker`, `signal_bar` | whoever evaluated, and they are the **row key** (`ts,ticker,setup_class,book`) |

**On collision: the shard wins the venue facts, the report wins the derived numbers — and both stay visible.**
`scripts/pam_ledger.py fold` normalises, detects, **flags**, then corrects by appending:

- a row whose key is new is **appended**;
- a row whose key exists but whose text is identical after normalisation is a **no-op** (re-publishing is not
  a conflict — this is the common case, since the report re-folds shards it already folded);
- a row whose key exists with a *different* derived value is a **`DERIVED RECOMPUTE REQUIRED` conflict**: the
  fold refuses and names the field, because changing `pf_contrib` retroactively would change the day's P&L
  without anyone deciding to;
- a shard row whose `exit_reason` re-mechanises an already-pushed row (`stop` → `flatten`, N91) is a
  **`mechanism (N91)` correction**: the fold appends a corrected row that cites the old `order_id` in
  `reason_if_rejected` — which is exactly what §"Number formatting" above already requires, so the correction
  is visible in the audit trail instead of a silent overwrite;
- a shard row that cites a plan rule without a section is **`rule_ref section (N89)`**, appended with the
  section filled in.

`META` is the worked example, not a template to imitate for other rows.

## Normalization is load-bearing, not cosmetic

Measured on the sim account: we **send** `US.AAPL` and `sim_trade_history_order_list` returns
`symbol: "AAPL"`; we send `"300.00"` and it returns `"300"`. So:

- store `ticker` bare and upper; the moomoo symbol is **derived** at order time as `"US." + ticker`, dot
  preserved
- compare prices numerically after `float()`, never as strings
- a fill joined by raw symbol produces **zero matches and no error** — the PF and expectancy tables come
  back empty and look like a bad day rather than a broken join

## `book`: strict vs loose

`strict` = the setup was confirmed against an independently-found LP level. `loose` = the structural
criteria fired with no LP confluence verified. Since Florence's D3 amendment of 2026-11-20 **both books
trade**, so the column is the only thing that separates them in the log — every row carries it, rejects
included, and `scripts/book_compare.py` counts, win rate and expectancy per book from it. Never write
`strict` because a level was guessed, and never leave the column blank.

## Number formatting

Two decimals on prices and risk, integers on `size`, no thousands separators, no `%` signs, no currency
symbols, ASCII minus. Quote a field only if it genuinely contains a comma. One row per evaluation — never
rewrite a row a previous fire already pushed; correct it by appending a new row that cites the old
`order_id` in `reason_if_rejected`.
