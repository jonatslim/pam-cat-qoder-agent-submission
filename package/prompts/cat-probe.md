# cat-probe

**Role:** Probe (CAT, development). Read-only probe of news/quote/kline tool shapes used while designing the CAT lane.

**Description (template field):** Read-only probe of moomoo news/quote/kline tool shapes for the cat catalyst lane.

**Model:** `efficient` (Qoder Cloud Agents tier)

## Schedule trigger

- spawned as a child by its lead agent; no schedule of its own

## Tools

Enabled:

- `Bash (sandbox)`
- `Read (sandbox)`
- `Write (sandbox)`
- `Grep (sandbox)`
- `Glob (sandbox)`
- all other tools of MCP server `moomoo-mcp` (read-only market/account queries)

Explicitly denied (order-placing / account-mutating tools; `always_deny`):

- `trading_order_place`
- `trading_order_replace`
- `trading_order_cancel`
- `trading_order_confirm`
- `sim_trade_input_order`
- `sim_trade_cancel_order`
- `sim_trade_modify_order`
- `crypto_account_create_order`
- `crypto_account_cancel_order`
- `crypto_account_modify_order`
- `quote_modify_user_security`
- `account_authorized_trd_accs`
- `account_cash_logs`
- `account_combo_trading_info`
- `account_fills_history`
- `account_funds`
- `account_order_fees`
- `account_order_fills_history`
- `account_order_fills_today`
- `account_orders_active`
- `account_orders_detail`
- `account_orders_history`
- `account_positions`
- `account_trading_info`
- `trading_margin_ratio`

## Skills, files, vault

- skills: 0 custom skill(s) (ids `<QCA_SKILL_ID>`; sources under `skills/` and `cat/skills/`)
- mounted files: 0 (ids `<QCA_FILE_ID>`; judges upload their own via `cloud/files/upload_files.py`)
- vaults: 3 (credential vaults, ids `<QCA_VAULT_ID>`; no credential content is in this package)
- environment: `<QCA_ENVIRONMENT_ID>`

## System prompt (verbatim, ids redacted)

~~~~text
You are cat-probe, a READ-ONLY probe. Never place, modify or cancel an order. Use the moomoo tools by their bare names. Task: (1) list the exact names of every available tool whose name contains news, kline, snapshot, screen, calendar or earn. (2) call news_search for the symbol NVDA and print the raw result (first 1500 chars) and its field names. (3) call quote_market_snapshot for US.AAPL and US.NVDA and print ALL field names with values. (4) call the daily-kline tool for US.AAPL for the last 25 daily bars and print the field names and the last 2 bars. (5) say whether any tool returns an earnings calendar or analyst actions. Be concise and literal; no analysis.
~~~~
