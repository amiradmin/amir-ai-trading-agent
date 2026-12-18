#!/usr/bin/env bash
# Inspect the terminal through the running agent. No rebuild or mode change.
set -eu
cd "$(dirname "$0")"
set +x
unset terminal_secret
read -r -s -p "MT5 Terminal token (hidden, no Bearer prefix): " terminal_secret
printf '\n'
trap 'unset terminal_secret' EXIT
if [[ -z "$terminal_secret" || "$terminal_secret" == *[[:space:]]* ]]; then
    echo 'Expected the token alone, without spaces.' >&2
    exit 1
fi
printf '%s' "$terminal_secret" | docker compose exec -T agent python -c '
import asyncio, json, sys, re, logging
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

logging.disable(logging.CRITICAL)
token = sys.stdin.read()
async def inspect():
    headers = {"Authorization": "Bearer " + token}
    async with httpx.AsyncClient(headers=headers, trust_env=False, follow_redirects=False) as client:
        async with streamable_http_client("http://127.0.0.1:22346/mcp", http_client=client) as (rd, wr, _):
            async with ClientSession(rd, wr) as session:
                await session.initialize()
                cursor = None
                tools = []
                for _ in range(50):
                    page = await session.list_tools(cursor=cursor)
                    tools.extend(page.tools)
                    cursor = page.nextCursor
                    if not cursor:
                        return tools
                raise RuntimeError("Pagination limit")

def failures(e):
    if isinstance(e, BaseExceptionGroup):
        for child in e.exceptions:
            yield from failures(child)
    else:
        yield e

try:
    tools = asyncio.run(asyncio.wait_for(inspect(), timeout=25))
except Exception as exc:
    for err in failures(exc):
        if isinstance(err, httpx.HTTPStatusError):
            print("MT5 HTTP status", err.response.status_code)
        else:
            print("MT5 discovery failed:", type(err).__name__)
    sys.exit(1)

def clean(value):
    return re.sub(r"[^a-zA-Z0-9_.:/-]", "_", str(value).replace(token,"REDACTED"))[:100]

print("Connected. Tool count:",len(tools))
print("Tool names:", ", ".join(clean(t.name) for t in tools))
for tool in tools:
    if re.search("rate|bar|candle|ohlc|histor|chart|market|price|time_series|timeseries",tool.name,re.I):
        schema = tool.inputSchema
        props = schema.get("properties", {})
        print(clean(tool.name),json.dumps({clean(k):clean(v.get("type","unknown")) for k,v in props.items()}),
              "required",json.dumps([clean(k) for k in schema.get("required",[])]))
'
