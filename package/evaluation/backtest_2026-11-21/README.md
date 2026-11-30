# Backtest of the P178 entry logic and the D10 filter (2026-11-21) — D10 was DROPPED (briefly on origin by accident, reverted); read this before trusting any number

**What this is.** An offline replay of the live P178 entry logic (`scripts/scan.py` signals, `scripts/lp_verify.py` strict/loose
LP gate) over S&P 500 bars, to ask whether the strategy has an edge and whether a filter helps. It never touches the live
bot, places no orders, and uses read-only market-data calls only.

**Result in one line.** No edge was found in either book, in either direction. The D10 filter (101 high-ATR% names + entries
only through the 11:00 ET tick) is the least-bad subset found in a walk-forward test; it reduces the loss and is **not a
proven edge** (loose book, Jul-Nov test window, PF 0.95 vs 0.83 unfiltered; still below 1).

## Runs, in the order they were done
| Run | Files | Data | Window | What it showed |
|---|---|---|---|---|
| 1. 30-day, **leaky** | the fetch script (not shipped), `bt_30d_leaky.py`, `sim_30d_leaky.py`, `sim2.py`, `flip_loose.txt`, `sim2_out.txt` | third-party M15/H1/daily | 2026-10-21..11-20 | strict PF 1.23 (336 trades), loose PF 0.84, flip no help. **Invalid:** H1/daily bars contained the whole current hour/day (look-ahead into the LP gate) |
| 2. 10.5-month, leak-free | the fetch script (not shipped), `bt2.py`, `sim3.py`, `sim3_out.txt`, `win30.txt` | third-party SIP M15 + daily (H1 built from M15 up to the signal bar) | 2026-01-02..11-20 (11-20 partial) | strict PF 0.81 (4,425 trades), negative every month; loose PF 0.83; flip no help. Same 30 days leak-free: strict PF 0.85 |
| 3. Walk-forward filters | `wf.py`, `wf_out.txt`, `subset.py`, `subset_out.txt` | same as 2 | train Jan-Jun, test Jul-Nov | per-ticker PF does not persist (corr 0.18) and does not beat random picks; high-ATR% names + morning entries lose least (loose PF 0.95) |

## Rules replayed (and what is NOT modelled)
- Signals: every class (UR/DR/FS-reversal/FS-continuation), signal bar closed by 15:45, close > 5, entry at the NEXT bar's open (market), original `scan.py` bar stop and logged target, $100 risk (floored), $35k notional cap, fee $0.99 x2 + $0.000166/sh, 1 tick slippage each side (also reported at zero).
- Exit by SL or TP only (no flatten, no time cap); SL assumed first when both are touched in one M15 bar. One open position per ticker.
- **Not modelled:** capacity displacement, cash buffer, event blackouts, the 200-order cap, the entry-drift guard, intrabar order of SL/TP, point-in-time index membership (today's constituents were used), Moomoo's own price feed (third-party feeds were used).
- Flip = reverse direction, new SL = original TP, new TP = original SL.

## How the D10 filter was chosen (so it can be audited)
1. Rank tickers by mean ATR%(M15) over the **train** window (Jan-Jun) only; keep the top 20% = 101 names (`cloud/universe/p178_subset_top_atr.csv`).
2. Entries only when the signal bar opened before 11:00 ET (the 11:00 tick trades the 10:45 bar).
3. Scored on the **test** window (Jul-Nov), which neither choice saw. About 25 filter combinations were examined in total, so a lucky one could look better than it is.

Results table (loose book, test window, 1 tick slip): all names PF 0.83 / -$620k · top-ATR 101 names PF 0.87 / -$101k · top-ATR 101 names, morning only PF 0.95 / -$17k.

## Reproduce
the fetch script (not shipped; needs a private API key, SIP data must end >= 15 min ago) -> `python3 bt2.py` -> `python3 sim3.py` / `python3 wf.py` / `python3 subset.py`. Large intermediates (`*.pkl`) are not committed.

## Revisit when
The contest produces real fills. D4's per-family kill switch (PF < 1.0 at n >= 50) still applies to the filtered book. To switch the filter off: `universe_subset,0` and blank `morning_entry_cutoff_et` in `cloud/state/inputs/pam_params.csv`.

## Addendum 2026-11-21: the same filter on the STRICT book (what is live; `books_allowed=strict`)
D10 was chosen on the loose book. Strict book, same train/test split (`strict_filter_out.txt`), 1 tick slip, SL/TP-only:

| | Train n / PF | Test n / PF | Test net |
|---|---|---|---|
| All strict | 2,415 / 0.78 | 2,010 / 0.85 | -$12.5k |
| 101-name subset only | 479 / 0.71 | 403 / 0.84 | -$3.1k |
| Morning only (signal bar < 11:00) | 501 / 0.88 | 431 / 0.92 | -$1.7k |
| Subset + morning (= D10) | 90 / 0.61 | 80 / 0.79 | -$0.9k |

Reading: on the strict book the **ticker subset does nothing** (0.84 vs 0.85) and the **morning cutoff alone helps a little** (0.92 vs 0.85, same direction in train and test). Combined they leave only 80 test trades at PF 0.79, so D10 as implemented is **not supported for the strict-only book**, and it removes about 80% of the trades the D4 50-sample floor needs. Treat the loose-book result as not transferable.

## Outcome
Florence dropped D10 on 2026-11-21 (option 3). The filter's code, params and tests were removed again; the live bot is unchanged. This directory is the evidence only. The 'Revisit when' switches above no longer exist.

## Addendum 2026-11-21 (later): six timeframe pairs, expected metrics, live tracker
- `bt3_full.py` / `sim4_full.py` / `sim4_full_out.txt`: signal TF / level TF pairs M15/M30, M15/H1, M15/H4, M30/H1, M30/H4, H1/H4, strict and loose, 2026-01-20..11-20. **No pair has a positive expectancy**; strict PF 0.69-0.82, loose 0.83-0.86; H1/H4 looked break-even over one month (PF 0.99, 115 trades) and is the worst over ten (PF 0.69, 1,146 trades).
- `expected_metrics.py` / `expected.json` / `expected_out.txt`: expected PF, win rate, reward/risk, expectancy and Sharpe for the live setup (M15 signal, H1 + daily levels), with 5th-95th percentile bands for 25-400 trades. Tables in CONTEST_PLAN §2.7.
- `scripts/backtest_vs_live.py` compares the live decision log with those expectations as trades close.
- Choice rationale: M15/H1 was chosen for the course specification and for sample count in a ~8.5-day window, not for profit factor.
