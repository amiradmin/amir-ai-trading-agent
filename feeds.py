import asyncio
import csv
import json
import os
import random
from datetime import datetime
from pathlib import Path


def demo():
    rng = random.Random(42)
    price = 3692.0
    t = int(datetime.fromisoformat("2026-12-18T11:20:00+03:30").timestamp())
    bars = []
    for i in range(120):
        c = round(price + rng.uniform(-1.55, 1.35), 2)
        if i >= 60:
            c = round(min(3678, max(3670, c)), 2)
        if i >= 108:
            c = [
                3675,
                3674,
                3672,
                3673,
                3671,
                3670,
                3671,
                3672,
                3671,
                3671,
                3667.58,
                3671.22,
            ][i - 108]
        bars.append(
            [
                t - (119 - i) * 300,
                price,
                round(max(c, price) + rng.random(), 2),
                round(min(c, price) - rng.random(), 2),
                c,
            ]
        )
        price = c
    return bars


def parse(rows):
    return [
        [int(r["end"]), *(float(r[k]) for k in ("open", "high", "low", "close"))]
        for r in rows
    ]


def read_file(path):
    with Path(path).open() as f:
        return parse(csv.DictReader(f))


async def terminal(inspect=False):
    import httpx
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    token = os.environ["MT5_TERMINAL_TOKEN"]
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
                tools = (await session.list_tools()).tools
                if inspect:
                    return [(t.name, t.inputSchema) for t in tools]
                name = os.environ["BARS_TOOL"]
                if name not in (
                    "get_rates",
                    "get_candles",
                    "copy_rates_from_pos",
                    "get_ohlcv",
                ) or name not in [t.name for t in tools]:
                    raise ValueError("Unsupported read tool")
                args = json.loads(os.environ["BARS_ARGS"])
                if args.get("symbol") != "XAUUSD_l" or args.get("timeframe") not in (
                    "M5",
                    5,
                ):
                    raise ValueError("Wrong symbol or timeframe")
                reply = await session.call_tool(name, args)
                if reply.isError:
                    raise ValueError("MCP read failed")
                data = reply.structuredContent or json.loads(reply.content[0].text)
                if isinstance(data, dict):
                    data = data.get("rates", data.get("result"))
                return parse([dict(r, end=int(r["time"]) + 300) for r in data])


if __name__ == "__main__":
    print(json.dumps(asyncio.run(terminal(True)), indent=2))
