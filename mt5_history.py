"""Read the desktop MT5 get_chart_history tool. No dynamic tool dispatch."""

import asyncio, csv, io, json, os, re, time
from datetime import datetime, timezone, timedelta
from pathlib import Path
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from engine import validate


class FeedError(ValueError):
    """Safe diagnostic. Never include raw replies or request headers."""


def broker_zone():
    minutes = int(os.getenv("BROKER_OFFSET_MINUTES", "120"))
    if not -720 <= minutes <= 840 or minutes % 15:
        raise FeedError("Check BROKER_OFFSET_MINUTES")
    return timezone(timedelta(minutes=minutes))


def timestamp(value, zone):
    text = str(value).strip()
    if re.fullmatch(r"\d{10}|\d{13}", text):
        n = int(text) // (1000 if len(text) == 13 else 1)
        if os.getenv("MT5_EPOCH", "utc") == "broker":
            n -= int(zone.utcoffset(None).total_seconds())
        return n
    text = re.sub(r"^(\d{4})[./](\d\d)[./](\d\d)", r"\1-\2-\3", text)
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=zone)
    return int(dt.timestamp())


def unpack(value, depth=0):
    if depth > 6:
        raise FeedError("History nesting too deep")
    if isinstance(value, str):
        try:
            return unpack(json.loads(value), depth + 1)
        except json.JSONDecodeError:
            lines = [x.strip().strip("|") for x in value.splitlines() if x.strip()]
            for i, line in enumerate(lines):
                if "open" in line.lower() and "close" in line.lower():
                    sep = max([",", ";", "\t", "|"], key=line.count)
                    if line.count(sep) >= 4:
                        return list(
                            csv.DictReader(
                                io.StringIO(
                                    "\n".join(
                                        s
                                        for s in lines[i:]
                                        if not re.fullmatch("[-| :]+", s)
                                    )
                                ),
                                delimiter=sep,
                            )
                        )
            raise FeedError("Unsupported text history format")
    if isinstance(value, dict):
        d = {k.lower(): v for k, v in value.items()}
        if "symbol" in d and d["symbol"] != "XAUUSD_l":
            raise FeedError("Wrong symbol")
        if "period" in d and str(d["period"]).upper() not in ("M5", "PERIOD_M5", "5"):
            raise FeedError("Wrong period")
        for k in (
            "bars",
            "rates",
            "candles",
            "history",
            "data",
            "result",
            "rows",
            "items",
            "records",
            "ohlc",
            "chart_history",
        ):
            if k in d:
                rows = d[k]
                if (
                    isinstance(rows, list)
                    and rows
                    and isinstance(rows[0], list)
                    and "columns" in d
                ):
                    return [dict(zip(d["columns"], row, strict=True)) for row in rows]
                return unpack(rows, depth + 1)
        if "open" in d:
            return [d]
        raise FeedError(
            "Unknown history fields: "
            + ", ".join(k for k in d if re.fullmatch("[a-z_]{1,24}", k))[:140]
        )
    if not isinstance(value, list) or not value:
        raise FeedError("No M5 bars returned")
    return value


def closed(value, now):
    zone = broker_zone()
    bars = []
    for row in unpack(value):
        if not isinstance(row, dict):
            raise FeedError("Expected named OHLC columns")
        d = {str(k).strip().lower(): v for k, v in row.items()}
        if d.get("symbol", "XAUUSD_l") != "XAUUSD_l":
            raise FeedError("Unexpected bar symbol")
        ts = next(
            (
                d[k]
                for k in (
                    "datetime",
                    "timestamp",
                    "time",
                    "open_time",
                    "time_open",
                    "date",
                )
                if k in d
            ),
            None,
        )
        if "date" in d and "time" in d and len(str(d["time"])) <= 8:
            ts = str(d["date"]) + " " + str(d["time"])
        if ts is None:
            raise FeedError("Missing candle open time")
        t = timestamp(ts, zone)
        if t > now:
            raise FeedError("Future bar. Check broker UTC offset and MT5_EPOCH")
        if t + 300 <= now:
            bars.append(
                [t + 300, *(float(d[k]) for k in ("open", "high", "low", "close"))]
            )
    bars.sort(key=lambda b: b[0])
    try:
        return validate(bars, now)
    except ValueError as exc:
        raise FeedError(str(exc)) from None


async def fetch(session, now):
    zone = broker_zone()
    end = datetime.fromtimestamp(now, zone)
    period = os.getenv("MT5_PERIOD", "M5")
    if period not in ("M5", "PERIOD_M5"):
        raise FeedError("Unsupported MT5_PERIOD")
    formats = {
        "mt5": "%Y.%m.%d %H:%M:%S",
        "iso": "%Y-%m-%dT%H:%M:%S",
        "sql": "%Y-%m-%d %H:%M:%S",
    }
    fmt = formats[os.getenv("MT5_FORMAT", "mt5")]
    args = dict(
        symbol="XAUUSD_l",
        period=period,
        limit=180,
        datetime_from=(end - timedelta(hours=12)).strftime(fmt),
        datetime_to=end.strftime(fmt),
    )
    result = await session.call_tool("get_chart_history", args)
    if result.isError:
        raise FeedError(
            "History request rejected. Check symbol, MT5_FORMAT and MT5_PERIOD."
        )
    value = result.structuredContent
    if not value:
        parts = [v.text for v in result.content if v.type == "text"]
        if not parts:
            raise FeedError("Empty history response")
        value = parts[0] if len(parts) == 1 else "\n".join(parts)
    return closed(value, now)


async def history():
    path = os.getenv("MT5_TOKEN_FILE")
    token = Path(path).read_text().strip() if path else os.environ["MT5_TERMINAL_TOKEN"]
    async with httpx.AsyncClient(
        headers={"Authorization": "Bearer " + token},
        trust_env=False,
        follow_redirects=False,
    ) as client:
        async with streamable_http_client(
            "http://127.0.0.1:22346/mcp", http_client=client
        ) as (rd, wr, _):
            async with ClientSession(rd, wr) as session:
                await session.initialize()
                return await fetch(session, int(time.time()))


def diagnostic(err):
    if isinstance(err, BaseExceptionGroup):
        return diagnostic(err.exceptions[0])
    if isinstance(err, FeedError):
        return str(err)
    if isinstance(err, httpx.HTTPStatusError):
        return "MT5 HTTP " + str(err.response.status_code)
    return type(err).__name__ + " reading MT5. Check terminal, token and candle format."


if __name__ == "__main__":
    import logging

    logging.disable(logging.CRITICAL)
    try:
        bars = asyncio.run(asyncio.wait_for(history(), 25))
    except Exception as e:
        raise SystemExit(diagnostic(e)) from None
    print(
        "Validated",
        len(bars),
        "closed XAUUSD_l M5 bars. Last close",
        bars[-1][-1],
        "at",
        datetime.fromtimestamp(bars[-1][0], timezone.utc).isoformat(),
    )
