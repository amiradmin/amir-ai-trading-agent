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


FORMATS = {
    "mt5": "%Y.%m.%d %H:%M:%S",
    "sql": "%Y-%m-%d %H:%M:%S",
    "iso": "%Y-%m-%dT%H:%M:%S",
    "utc": "%Y-%m-%dT%H:%M:%SZ",
    "offset": "%Y-%m-%dT%H:%M:%S%z",
    "minutes": "%Y.%m.%d %H:%M",
}
_cached = None


def date_string(dt, style):
    if style == "utc":
        dt = dt.astimezone(timezone.utc)
    if style == "offset":
        return dt.isoformat(timespec="seconds")
    return dt.strftime(FORMATS[style])


def hint(text):
    # Only return recognized format names, never arbitrary server text.
    s = text.lower()
    if "rfc3339" in s or "hh:mm:ssz" in s:
        return "utc"
    if "yyyy-mm-dd hh:mm" in s or "2024-01-01 " in s:
        return "sql"
    if "iso 8601" in s or "iso8601" in s or "yyyy-mm-ddt" in s:
        return "iso"
    if "yyyy.mm.dd hh:mm" in s:
        return "mt5" if "hh:mm:ss" in s else "minutes"
    return None


async def schema(session):
    if not hasattr(session, "list_tools"):
        return {}, ""
    cursor = None
    for _ in range(10):
        page = await session.list_tools(cursor=cursor)
        for item in page.tools:
            if item.name == "get_chart_history":
                props = item.inputSchema.get("properties", {})
                return props, (item.description or "") + " " + json.dumps(
                    props.get("datetime_from", {})
                )
        cursor = page.nextCursor
        if not cursor:
            break
    raise FeedError("get_chart_history unavailable on this terminal")


def rejection(result):
    text = " ".join(v.text for v in result.content if v.type == "text")
    if result.structuredContent:
        text += " " + json.dumps(result.structuredContent)
    s = text.lower()
    categories = [
        (
            "permission",
            r"permission|access denied|not allowed|unauthori[sz]ed|forbidden|approval",
        ),
        (
            "symbol",
            r"unknown symbol|invalid symbol|symbol (?:is )?not found|market watch|430[12]\b",
        ),
        ("period", r"\bperiod\b|timeframe"),
        ("date", r"datetime|date.time|time format|date format|yyyy|iso.?8601"),
        ("limit", r"\blimit\b|maximum number"),
        ("history", r"no (?:data|history|bars)|history not found|4401\b"),
    ]
    kind = next((k for k, p in categories if re.search(p, s)), "unclassified")
    code = re.search(r'(?:code|error)["\s:=#]*(-?\d{1,5})\b', s)
    return kind, hint(text), (" code " + code[1] if code else "")


async def fetch(session, now):
    global _cached
    end = datetime.fromtimestamp(now, broker_zone())
    style = os.getenv("MT5_FORMAT", "auto")
    period = os.getenv("MT5_PERIOD", "auto")
    if style not in (*FORMATS, "auto") or period not in (
        "auto",
        "M5",
        "PERIOD_M5",
        "5",
    ):
        raise FeedError("Unsupported MT5_FORMAT or MT5_PERIOD")
    key = (style, period)
    if _cached and _cached[0] == key:
        props, description = _cached[1:3]
    else:
        props, description = await schema(session)
    enum = props.get("period", {}).get("enum", [])
    periods = [
        p for p in (enum or ["M5", "PERIOD_M5"]) if p in ("M5", "PERIOD_M5", "5", "m5")
    ]
    if period != "auto":
        periods = [period]
    if not periods:
        raise FeedError("Terminal schema does not offer M5")
    limit = min(144, int(props.get("limit", {}).get("maximum", 144)))
    if limit < 50:
        raise FeedError("Terminal limit below 50 bars")
    start = end - timedelta(minutes=5 * (limit - 1))
    preferred = hint(description) or "sql"
    styles = list(dict.fromkeys([preferred, *FORMATS])) if style == "auto" else [style]
    options = [(f, p) for f in styles for p in periods]
    if _cached and _cached[0] == key and _cached[3] in options:
        options.remove(_cached[3])
        options.insert(0, _cached[3])
    reasons = []
    while options and len(reasons) < 8:
        fmt, p = options.pop(0)
        args = dict(
            symbol="XAUUSD_l",
            period=p,
            datetime_from=date_string(start, fmt),
            datetime_to=date_string(end, fmt),
        )
        if props.get("limit", {}).get("maximum") is not None:
            args["limit"] = limit
        result = await session.call_tool("get_chart_history", args)
        if not result.isError:
            break
        kind, suggested, code = rejection(result)
        reasons.append(f"{fmt}/{p}={kind}{code}")
        if kind in ("permission", "symbol", "history", "limit"):
            options.clear()
        elif suggested:
            options.sort(key=lambda pair: pair[0] != suggested)
        elif kind == "date":
            options.sort(key=lambda pair: pair[1] != p)
        elif kind == "period":
            options.sort(key=lambda pair: pair[1] == p)
    else:
        raise FeedError("MT5 rejected history: " + ", ".join(reasons))
    value = result.structuredContent
    if not value:
        parts = [v.text for v in result.content if v.type == "text"]
        if not parts:
            raise FeedError("Empty history response")
        value = parts[0] if len(parts) == 1 else "\n".join(parts)
    bars = closed(value, now)
    _cached = (key, props, description, (fmt, p))
    return bars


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
        "History format",
        *_cached[3],
        "• Validated",
        len(bars),
        "closed XAUUSD_l M5 bars. Last close",
        bars[-1][-1],
        "at",
        datetime.fromtimestamp(bars[-1][0], timezone.utc).isoformat(),
    )
