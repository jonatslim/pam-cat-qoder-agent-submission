# 2026-11-18 13:30 ET — cancel two probe-era orders (cleanup only)

Authored on the Mac from `<QCA_SESSION_ID>…` (template `pam-executor`, fired
`2026-11-18T18:17:43Z`). The session itself could not push: `pam_state.sh` failed in its
sandbox with `FAIL PAM_GH_PAT is not set`, because the `pam-executor` Template is not bound to
the git vault (see the note at the bottom). Nothing here is reconstructed from memory — every
row is verbatim tool output from that session.

## Targets

Two resting limit buys left by pre-launch tooling verification. They contradicted the
flat-book-pre-open invariant, so Florence chose to cancel them rather than let every health run
report them. No strategy order was involved, and none was created.

| order_id | symbol | side/price/qty | status before | cum_qty | tag |
|---|---|---|---|---|---|
| 3298464 | AAPL | BUY 300 x 1 | 2 (Submitted, resting) | 0 | `PAM GTC-TEST-B tts1 intraday-only` |
| 3298460 | AAPL | BUY 300 x 1 | 2 (Submitted, resting) | 0 | `PAM control recheck` |

Read from `sim_trade_history_order_list` (acc_id <ACCOUNT_ID>, market 100, time_begin 2026-11-16
00:00 +0800 = 1794758400000000 us).

## Actions

`sim_trade_cancel_order` — acc_id <ACCOUNT_ID>, market 100, order_id as string:

- 3298464: `{"ret_code":0,"ret_msg":"success","data":{"order_id":"3298464"}}`
- 3298460: `{"ret_code":0,"ret_msg":"success","data":{"order_id":"3298460"}}`

Neither id was terminal beforehand, so neither was retried.

## Verification, from the list and not from the cancel responses

Second `sim_trade_history_order_list` read: both ids now `status 5` (Cancelled), `cum_qty 0`,
`update_time` advanced to 1795025915 / 1795025916. The list held **14 records before and 14
after**, so no order was created or removed by this run. Positions remain flat.

## Transport

The git leg failed for this role only, and it is not a credential outage: the tick that fired
13 minutes earlier fetched the same head from its own sandbox without error.

- `18:15:13Z` `pam-tick-afternoon` (template `pam-lead`): `FETCHED 6ee257b… remote=6ee257b…`
- `18:17:52Z` this run (template `pam-executor`): `FAIL PAM_GH_PAT is not set (vault credential
  did not reach the shell)`, no `/data/clone`, so the clone sha read is `none`

Cause, in `cloud/templates/build_templates.py`: `GH_VAULT` is in the `vaults` list of `pam-report`,
`pam-health` and `pam-lead` only. `pam-scan`, `pam-gate` and `pam-executor` get `MOOMOO_VAULT`
alone, so a standalone session of those three can never satisfy ground rule 4. A scheduled tick
does not hit this, because children run inside the lead's sandbox and share its environment.
