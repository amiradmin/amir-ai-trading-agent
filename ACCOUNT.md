# Can the minimum gold position fit this account?

Keep MT5 open with Terminal MCP listening on 127.0.0.1 port 22346. For a standalone check, run the following in the project folder.

```bash
git pull --ff-only
bash check-account.sh --once
```

If no token is saved, enter the Terminal token alone at the hidden prompt. Rotate previously shared tokens before use. The launcher pipes it to a temporary Compose container through standard input. It does not save the token or change the dashboard. This works with the dashboard stopped or in demo mode and does not require chart history. Check quote freshness separately.

Plain `docker compose up -d` defaults to demo mode. For continuous live monitoring run `bash live-mt5.sh` after reboot. With the live MCP dashboard running you can reuse its mounted token.

```bash
git pull --ff-only
bash check-account.sh
```

This runs a separate process inside the existing agent container. It needs no rebuild, uses the already mounted token and does not change the dashboard, alerts, positions or database. It reads the account and XAUUSD_l Market Watch snapshot, then asks MT5 to estimate margin and profit. The only tools allowed are get_trading_account_info, get_marketwatch_symbols, trade_order_calc_margin and trade_order_calc_profit. No order requests are implemented.

## Check the account unit without a market quote

Run `bash check-account.sh --once --units` with MT5 connected. This reads only account information and displays the currency label and raw balance. For USD it shows both possible interpretations without choosing one. Compare with the real dollar balance and account type in the broker portal. The amount alone cannot confirm the unit. This check neither validates calculator units nor changes future settings. Keep the output private.

## Read the report

- Check that bid, ask and account units match the current terminal. Run only during an active session. MCP quotes may be stale. No live suitability decision is made.
- The proposed per-trade budget is 0.5% of the smallest of balance, equity and $9.50. At $9.50 that is 4.75 US cents. This sets a screening threshold, never a guaranteed maximum loss. A balance outside $4.75–$14.25 after conversion stops the check as a wrong-account precaution.
- USD normally means dollars. If your broker has independently confirmed that the account **and calculator outputs** are in US cents despite the USD label, use `bash check-account.sh --cent-usd`. Never use that flag to force an unknown account to pass. Explicit cent labels use 100 units per dollar automatically.
- Move USD is an adverse move in the gold quote beyond the current exit side, rounded up to a tick when available. A hypothetical long enters at ask and exits at bid minus the move. A short enters at bid and exits at ask plus the move. Spread is already included in loss. The spread column is for comparison. The report uses MT5 calculations in account units and converts them to cents.
- OVER BUDGET means modeled loss already exceeds the threshold. MARGIN means estimated margin plus loss consumes at least the available free margin. STOP TOO CLOSE violates the reported minimum stop distance. INCOMPLETE means the tick size, minimum stop distance or additional cost assumption is missing. The standalone margin calculation ignores existing trades and pending orders. No stop-out or portfolio stress model is included.
- To include a researched round-trip cost assumption in US cents for the minimum volume, use `bash check-account.sh --extra-cents 1.5` with your own value. The number 1.5 is an example only. Include commissions, slippage, spread widening beyond the snapshot and any expected swap. WITHIN ESTIMATE means only that these arithmetic checks pass. A stop may fill worse than expected. Do not shrink a strategy stop to fit this budget.

## Fallback if MCP omits specifications

If only the tick size is zero or missing after three reads, the checker requests hypothetical losses for moves of $1, $2, $3, $5, $7 and $10 without rounding. **ESTIMATE ONLY** means the price increments remain unknown. No row can receive WITHIN ESTIMATE even with a cost buffer. Use the native snapshot below to check the terminal tick size. Negative, malformed and conflicting tick sizes still halt the check.

If the check still reports a missing, zero or conflicting field after three reads, open XAUUSD_l in Market Watch and confirm both prices are updating. The analyzer never substitutes point size for tick size or assumes a lot size. To copy just the source file on Ubuntu, run `bash check-account.sh --prepare-snapshot`. This detects one Wine Scripts directory and refuses to overwrite different code. After a successful copy, start at the compilation step below.

1. In MT5 open File → Open Data Folder. Copy GoldRiskSnapshot.mq5 into MQL5/Scripts. Compile with F7 in MetaEditor and run once on the connected XAUUSD_l chart. Check the Experts tab for a successful save.
2. Within five minutes run `bash check-account.sh --snapshot`. The helper searches the Wine prefix for GoldRiskSnapshot.json. If necessary set GOLD_SNAPSHOT to its absolute Linux path. The same unit and cost flags may follow --snapshot.
3. This file contains financial figures. Keep it private and delete it from MQL5/Files after use. It contains no account identifier or credentials. The fallback also requires a running agent container, including demo mode.

The analysis measures one snapshot. Testing profitability requires separate historical evaluation and forward testing after costs. Official documentation covers [profit](https://www.mql5.com/en/docs/trading/ordercalcprofit) and [margin](https://www.mql5.com/en/docs/trading/ordercalcmargin).
