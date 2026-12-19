# Amir AI Trading Agent

**Account feasibility** · Run `bash check-account.sh` with the live agent running. See the [read-only minimum-volume study](ACCOUNT.md) for units, cost assumptions and the native fallback.

### Remember the MT5 Terminal token on Linux

Run `bash mt5-token.sh save` once. Enter only the Terminal token at the hidden prompt. Rotate any previously shared tokens first. This stores unencrypted text in `~/.amir-ai-trading-agent/terminal.token` (file mode 600, directory 700). Programs running as your user or root can read it. Keep it out of backups and source control.

`bash live-mt5.sh`, `bash check-account.sh --once` and `bash inspect-mt5.sh` reuse this file across reboots. Without it they prompt as before. Plain Compose startup still defaults to demo. Run save again to replace the token, then restart the live dashboard with `bash live-mt5.sh`.

Run `bash mt5-token.sh forget` to delete the saved file. To clear a live dashboard's separate runtime copy, run `bash live-mt5.sh demo`. Neither command revokes the token in MT5.

**Learn LangGraph** · Run `bash learn.sh` for the [interactive routing lesson](LESSON-01.md). On the updated dashboard, expand **How did the agent decide?** to see the path recorded for the latest candle. Older records have no trace.
A local, read-only XAUUSD_l monitor. LangGraph runs observation, retest decisions and a five-close forecast. FastAPI serves a single browser dashboard with Tehran times. SQLite stores decisions on disk. No order interface, trading permissions, cloud model or GPU required.

## Run the demo on Ubuntu

Use Python 3.11 or 3.12 with venv and pip. From the project directory run

```bash
bash start.sh
```

Open [the dashboard](http://127.0.0.1:5186). The first launch installs dependencies. Alternatively run `docker compose up --build` on Linux. Use one instance only. Stop with Ctrl+C.

**Synthetic replay** is a fixed example, not a live price. It reconstructs the 11:15 breakdown and 11:20 cancellation with generated candles. Select M5, M15 or H1 and hover for prices. The M5 estimates are five possible close values. The table defaults to changes. Select All candles to see each evaluation.

## Connect MT5 under Wine

1. Open File → Open Data Folder in your MT5 terminal. Copy [GoldFeed.mq5](GoldFeed.mq5) into MQL5/Experts. Compile it in MetaEditor with F7.
2. Attach GoldFeed to a separate XAUUSD_l chart. Leave Algo Trading disabled. Keep the terminal connected and the Ubuntu clock synchronized. The first tick writes a rolling snapshot of closed bars into MQL5/Files/GoldFeed_XAUUSD_l.csv. The exporter uses the current broker offset rounded to 15 minutes. Check UTC times around broker offset changes.
3. Stop demo mode and start the live reader.

```bash
FEED=file bash start.sh
```

The launcher searches the Wine prefix in WINEPREFIX or ~/.mt5. If needed specify the full Linux path in GOLD_FILE.

```bash
GOLD_FILE='/absolute/path/to/MQL5/Files/GoldFeed_XAUUSD_l.csv' FEED=file bash start.sh
```

For Docker mount only the export directory with `FEED_DIR='/absolute/path/to/MQL5/Files' FEED=file docker compose up --build`. The container uses host networking on Linux and binds the dashboard on loopback.

4. Confirm **FILE · Connected** and compare the last closed M5 candle and timestamp with MT5. Enable browser alerts and keep the tab open. Browser permissions and background throttling affect delivery. Only new events observed within 90 seconds of a close notify. A dashboard reload does not issue historical alerts. The Python process continues recording even if the tab closes.

## How decisions work

- File mode checks for a new snapshot every five seconds. Only a new closed M5 timestamp advances the agent. It builds M15 and H1 from complete intervals. Trend labels compare the latest close with two bars earlier, using a quarter of the mean three-bar range as the flat band.
- Live levels use the low and high of the preceding 12 completed M15 candles, excluding a candidate breakout. Optional fixed levels use `LEVELS='lower,upper'` with two actual numeric prices. Review fixed levels before each session. Demo levels 3669 and 3679 belong only to the example.
- At a quarter hour a fresh close through a boundary starts a watch. The boundary is frozen for three subsequent M5 bars. A close back at or across the level cancels. A wick or body reaching within 0.50 price units (capped at one quarter of range) followed by a directional close on the breakout side triggers REVIEW. Otherwise the watch expires. While watching, the existing setup takes priority. Review events never open positions.
- History is replayed chronologically on startup, including bars from before launch. A missing interval resets the watch. A valid segment needs 48 consecutive closed M5 bars, so a session break can pause monitoring for four hours. Invalid OHLC, out-of-order bars, future times, or a last close aged 330 seconds or more pause the feed. There is no substitution of synthetic data on failure.
- The forecast uses exponentially smoothed, damped close changes. The score compares absolute price errors after five bars with the last-close baseline on up to 115 overlapping windows. Recent estimates can underperform the baseline. This is neither a profitability test nor an accuracy guarantee. No spread, fees, slippage or news model is included.

## Optional local AI explanations

With Ollama running locally and the indicated model installed, run

```bash
OLLAMA_MODEL=qwen3:4b LANGUAGE=fa FEED=file bash start.sh
```

Use LANGUAGE=en for English. The local model receives a compact summary only. It explains the latest observation and has no tools. The rules remain authoritative. If the model is unavailable the agent continues. Memory is stored in memory.sqlite, separated by feed and level configuration. Keep the database private.

## Desktop MT5 MCP with Docker on Linux

Use the terminal that exposes get_chart_history at 127.0.0.1 port 22346. Rotate exposed credentials first. Start MT5, keep it connected and run this in the project directory.

```bash
bash live-mt5.sh
```

Enter the new terminal token alone at the hidden prompt. The launcher builds the agent and validates a 12-hour history sample before replacing the dashboard. Look for **MCP · Connected** at [localhost](http://localhost:5186) and check the last completed M5 time and price against the broker. A failed preflight leaves the existing container unchanged. Live history calls use only get_chart_history. This token can have wider permissions in the terminal. The launcher stores it in a private runtime file mounted into the container as a Compose secret. Run the launcher again after reboot. To return to demo and clear the launcher's runtime token files, run

```bash
bash live-mt5.sh demo
```

Re-run the launcher for any rebuild. The plain compose file defaults to demo. Automatic mode checks the history schema and tries up to eight read-only date and M5 period combinations. It caches the successful pair in memory. Failure reports show sanitized categories and error codes. The default broker offset of +120 minutes is inferred from the example charts. Verify it against the server clock, especially after daylight saving changes. Change the offset in minutes when needed. Explicitly zoned responses use their own offset. Numeric timestamps are UTC Unix candle opens unless MT5_EPOCH=broker. Only change formats to match the server. Examples of optional overrides follow.

```bash
BROKER_OFFSET_MINUTES=120 MT5_FORMAT=sql MT5_PERIOD=PERIOD_M5 bash live-mt5.sh
```

MT5_FORMAT supports auto, mt5, sql, iso, utc, offset and minutes. Unfinished candles are ignored. History is checked every 20 seconds and decisions advance on closed bars only. The adapter supports named OHLC rows in JSON or delimited text. Unsupported schemas pause the feed. Share only the diagnostic, never the raw token.

## Optional legacy direct MCP adapter

Use the native launcher for MCP. Rotate any previously shared terminal tokens. Run the demo once to create .venv. Inspect the local terminal's tools before choosing one.

```bash
read -rsp "New terminal token " MT5_TERMINAL_TOKEN
export MT5_TERMINAL_TOKEN
.venv/bin/python feeds.py
```

Only use this example if your trusted server exposes the matching read-only tool and schema.

```bash
export BARS_TOOL=get_rates
export BARS_ARGS='{"symbol":"XAUUSD_l","timeframe":"M5","start_pos":1,"count":360}'
FEED=mcp bash start.sh
unset MT5_TERMINAL_TOKEN
```

The reader checks 127.0.0.1 port 22346 at /mcp every 20 seconds. Accepted names are get_rates, get_candles, get_ohlcv and copy_rates_from_pos. Supply oldest-first closed M5 bars only with time (UTC Unix open seconds), open, high, low and close. The response must be a JSON list or an object with rates or result containing that list. If tools or timestamps differ use the file exporter. Never commit tokens. MetaEditor access is unnecessary.

## Verify

```bash
.venv/bin/python -m unittest -v
```

Tests cover both directions, cancellation, timeout, replay, missing or stale bars, automatic levels, file ingestion and HTTP behavior. The native broker integration requires a local smoke test. The dashboard is designed for loopback access only.

## Offline five-close experiment

Keep the existing dashboard running if desired. This independent CPU study uses no MCP token and sends no orders. Use Ubuntu x86-64 with Python 3.11–3.13, venv and libgomp1. First use needs internet for Python packages.

1. Run `bash research.sh --prepare`. If multiple terminals exist, copy GoldResearch.mq5 into the intended MQL5/Scripts manually.
2. In MT5 set Tools → Options → Charts → Max bars in chart to 500000 or higher. Restart MT5 and open XAUUSD_l M5. Compile GoldResearch.mq5 in MetaEditor (F7) and run it once on that chart. Check Experts for **Saved** and a bar count. History may take several attempts to load. Only a successful export replaces MQL5/Files/GoldResearch.csv. Verify the dates and count before interpreting results.
3. Run `bash research.sh --cost 0.52`, then `xdg-open report.html`. Use GOLD_CSV for a custom absolute path. For a smaller install use `bash research.sh --cost 0.52 --models xgb lgb`. Each successful run replaces report.json and report.html. The sample cost is illustrative, based on a single 0.42 spread plus a hypothetical 0.10 buffer per ounce. Supply a researched all-in round-trip cost in gold quote units including spread, commission and slippage.

The exporter requests 731 days of broker-clock M5 bars, checking the endpoints. Total gaps include closures. Each example uses 24 completed moves and five future closes. Windows spanning gaps are excluded, so results condition on continuous quotes and can omit disruptions. Chronological training, validation and final test use roughly 60/20/20 percent, purging labels that cross boundaries. One fixed split is preliminary. Repeated tuning on the test period invalidates its independence.

Flat predicts no change. Drift extrapolates the last 24 mean changes. XGBoost and LightGBM fit five regressors each. The small LSTM and Transformer predict all five changes jointly. The non-flat candidate with greatest validation net proceeds to the test even if all candidates fail. Compare against staying flat. Growth frequencies use smoothed validation quintiles for each horizon. They estimate direction, not trade success. The last five-price example is a historical replay.

Simulated positions enter at the following open when the absolute fifth predicted move exceeds cost and exit at the fifth close. Positions do not overlap. Double-cost stress keeps the same trades. Regimes use signed change divided by absolute path length over the previous 24 moves with cutoffs ±0.3. Profit factor is undefined without losses. Drawdown uses realized exits only. Monthly totals use broker exit month. No stops, intrabar fills, variable spreads, margin, swap or account sizing are modeled. Results are USD per ounce and cannot establish cent-account profitability. Keep the report separate from live decisions pending walk-forward and paper testing.
