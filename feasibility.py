"""One-shot minimum-position study. No account identifiers or raw replies are logged."""

import asyncio, json, logging, os, re, time
from decimal import Decimal as D, ROUND_CEILING
from pathlib import Path

SYMBOL = "XAUUSD_l"
READ = {
    "get_trading_account_info",
    "get_marketwatch_symbols",
    "trade_order_calc_profit",
    "trade_order_calc_margin",
}
DISTANCES = (1, 2, 3, 5, 7, 10)


class Unknown(Exception):
    """Only safe diagnostics are allowed here."""


def number(value):
    try:
        n = D(str(value))
        if n.is_finite() and abs(n) < D("1e14"):
            return n
    except ArithmeticError:
        pass
    raise Unknown("Missing or invalid numeric value")


def key(k):
    return re.sub("[^a-z0-9]", "", k.lower())


def field(d, *names, default=None):
    if not isinstance(d, dict):
        raise Unknown("Expected named fields")
    values = {key(k): v for k, v in d.items()}
    for name in names:
        if key(name) in values:
            return values[key(name)]
    if default is not None:
        return default
    raise Unknown("Missing " + names[0] + ". Use the native MT5 snapshot.")


def payload(reply):
    if reply.isError:
        raise Unknown("Terminal rejected calculation")
    value = reply.structuredContent
    if not value:
        parts = [p.text for p in reply.content if p.type == "text"]
        if len(parts) != 1:
            raise Unknown("Expected one structured reply")
        try:
            value = json.loads(parts[0])
        except ValueError:
            raise Unknown("Non-JSON terminal reply. Use native MT5 snapshot.") from None
    for _ in range(5):
        if not isinstance(value, dict):
            break
        if value.get("error") or value.get("success") is False:
            raise Unknown("Terminal reports an error")
        child = next(
            (
                value[k]
                for k in (
                    "result",
                    "data",
                    "account_info",
                    "account",
                    "symbols",
                    "symbol_info",
                )
                if isinstance(value.get(k), (dict, list))
            ),
            None,
        )
        if child is None:
            break
        value = child
    return value


def match_symbol(value):
    candidates = value if isinstance(value, list) else [value]
    matches = [
        d
        for d in candidates
        if isinstance(d, dict) and field(d, "symbol", "name", default="") == SYMBOL
    ]
    if len(matches) != 1:
        raise Unknown("Need exactly one XAUUSD_l symbol")
    return matches[0]


def currency_scale(currency, confirmed=False):
    code = str(currency).upper().strip()
    if code in (
        "USD-¢",
        "USD¢",
        "USC",
        "USCENT",
        "USD CENT",
        "USDCENT",
        "USD-CENT",
        "USD-CENTS",
    ):
        scale = D(100)
    elif code == "USD":
        scale = D(100) if confirmed else D(1)
    else:
        raise Unknown("Unsupported account currency. Verify USD or USD cents.")
    return scale


async def inspect_units(api):
    account = await api.read("get_trading_account_info", {})
    code = str(field(account, "currency", "account_currency")).upper().strip()
    scale = currency_scale(code)
    balance = number(field(account, "balance", "account_balance"))
    lines = [f"ACCOUNT ONLY | currency={code} | raw balance={balance}"]
    if scale == 1:
        lines.extend(
            [
                f"If USD represents dollars | ${balance:.4f}",
                f"If USD represents US cents | ${balance / 100:.4f}",
                "UNVERIFIED | Compare with the broker's account type and real USD balance. No conversion selected.",
            ]
        )
    else:
        lines.append(
            f"Explicit cent label | ${balance / 100:.4f} based on the reported unit."
        )
    return "\n".join(lines)


def unit_scale(currency, balance, confirmed=False):
    scale = currency_scale(currency, confirmed)
    if not D("4.75") <= balance / scale <= D("14.25"):
        raise Unknown(
            "Balance outside the expected $4.75–$14.25 range. Run bash check-account.sh --once --units to inspect the account label."
        )
    return scale


def arguments(properties, side, volume, entry, exit_price=None):
    mapping = {
        "symbol": SYMBOL,
        "volume": float(volume),
        "lots": float(volume),
        "lot": float(volume),
        "price": float(entry),
        "openprice": float(entry),
        "priceopen": float(entry),
        "entryprice": float(entry),
    }
    if exit_price is not None:
        for k in ("closeprice", "priceclose", "exitprice"):
            mapping[k] = float(exit_price)
    args = {}
    for name, spec in properties.items():
        k = key(name)
        if k in (
            "type",
            "action",
            "ordertype",
            "direction",
            "side",
            "tradetype",
            "operation",
        ):
            variants = [side, "ORDER_TYPE_" + side, side.lower(), side.title()]
            if spec.get("type") == "integer":
                v = int(side == "SELL")
            else:
                v = next((x for x in variants if x in spec.get("enum", variants)), None)
            if v is None:
                raise Unknown("Unsupported calculator direction")
            args[name] = v
        elif k in mapping:
            args[name] = mapping[k]
    required = [
        {"symbol"},
        {"volume", "lot", "lots"},
        {"type", "action", "ordertype", "direction", "side", "tradetype", "operation"},
        {"price", "openprice", "priceopen", "entryprice"},
    ]
    if exit_price is not None:
        required.append({"closeprice", "priceclose", "exitprice"})
    if not all(group.intersection(map(key, args)) for group in required):
        raise Unknown("Unknown calculator parameters. Use native MT5 snapshot.")
    return args


class Terminal:
    def __init__(self, session, schemas):
        self.session, self.schemas = session, schemas

    async def read(self, name, args):
        if name not in READ or name not in self.schemas:
            raise Unknown("Read tool missing or blocked")
        if not set(self.schemas[name].get("required", [])).issubset(args):
            raise Unknown("Unsupported required fields for " + name)
        reply = await self.session.call_tool(name, args)
        return payload(reply)

    async def calc(self, side, vol, entry, exit_price=None):
        kind = "margin" if exit_price is None else "profit"
        name = "trade_order_calc_" + kind
        props = self.schemas[name]["properties"]
        args = arguments(props, side, vol, entry, exit_price)
        value = await self.read(name, args)
        if isinstance(value, dict):
            value = field(
                value,
                kind,
                "calculated_" + kind,
                "required_" + kind,
                "estimated_" + kind,
                "amount",
                "result",
            )
        return number(value)


class BadSnapshot(Unknown):
    pass


def specifications(symbol, *, allow_missing_tick=False):
    aliases = {
        "volume_min": (
            "volume_min",
            "min_volume",
            "min_lot",
            "lots_min",
            "minimum_volume",
            "symbol_volume_min",
        ),
        "tick_size": ("trade_tick_size", "symbol_trade_tick_size", "tick_size"),
        "bid": ("bid", "symbol_bid"),
        "ask": ("ask", "symbol_ask"),
    }
    values = {}
    issues = []
    for label, names in aliases.items():
        found = []
        invalid = False
        for k, v in symbol.items():
            if key(k) in {key(n) for n in names}:
                try:
                    found.append(number(v))
                except Unknown:
                    invalid = True
        # Several terminal builds include both a zero placeholder and the
        # populated trade field. Never infer lot size or tick size from point.
        positive = {x for x in found if x > 0}
        if invalid or any(x < 0 for x in found) or len(positive) > 1:
            issues.append(label + " invalid or conflicting")
        elif not positive and label == "tick_size" and allow_missing_tick:
            values[label] = None
        elif not positive:
            issues.append(label + ("=0" if found else " missing"))
        else:
            values[label] = positive.pop()
    if "bid" in values and "ask" in values:
        if values["bid"] > values["ask"]:
            issues.append("bid exceeds ask")
        if values["bid"] <= 10:
            issues.append("bid outside expected gold range")
    if issues:
        detail = ", ".join(f"{k}={v}" for k, v in values.items())
        raise BadSnapshot(
            SYMBOL
            + " | "
            + ", ".join(issues)
            + (" | " + detail if detail else "")
            + " | Check Market Watch and use bash check-account.sh --prepare-snapshot if persistent."
        )
    return tuple(values[k] for k in ("volume_min", "bid", "ask", "tick_size"))


async def market(api):
    for attempt in range(3):
        symbol = match_symbol(
            await api.read("get_marketwatch_symbols", {"symbol": SYMBOL})
        )
        try:
            return symbol, specifications(symbol, allow_missing_tick=attempt == 2)
        except BadSnapshot:
            if attempt == 2:
                raise
            await asyncio.sleep(1)


async def collect(api):
    symbol, (vol, bid, ask, tick) = await market(api)
    account = await api.read("get_trading_account_info", {})
    point = number(field(symbol, "point", "symbol_point", default=0))
    stops = number(
        field(
            symbol,
            "trade_stops_level",
            "stops_level",
            "symbol_trade_stops_level",
            default=-1,
        )
    )
    rows = []
    for side in ("BUY", "SELL"):
        entry, other, sign = (ask, bid, -1) if side == "BUY" else (bid, ask, 1)
        margin = await api.calc(side, vol, entry)
        spread = -await api.calc(side, vol, entry, other)
        for distance in DISTANCES:
            move = D(distance)
            if tick is not None:
                move = (move / tick).to_integral_value(rounding=ROUND_CEILING) * tick
            loss = -await api.calc(side, vol, entry, other + sign * move)
            rows.append((side, move, loss, margin, spread))
    return dict(
        currency=field(account, "currency", "account_currency"),
        balance=field(account, "balance", "account_balance"),
        equity=field(account, "equity", "account_equity"),
        free=field(account, "margin_free", "free_margin", "account_margin_free"),
        probe_only=tick is None,
        vol=vol,
        bid=bid,
        ask=ask,
        minimum=point * stops if point > 0 and stops >= 0 else -1,
        rows=rows,
    )


def report(s, confirmed=False, extra=None):
    balance, equity, free = [number(s[k]) for k in ("balance", "equity", "free")]
    scale = unit_scale(s["currency"], balance, confirmed)
    if equity <= 0:
        raise Unknown("Nonpositive equity")
    cents = D(100) / scale
    cap = min(D(950), balance * cents, equity * cents) * D(".005")
    fee = number(extra) if extra is not None else D(0)
    if fee < 0:
        raise Unknown("Negative cost buffer")
    minimum = number(s["minimum"])
    bid, ask, volume = [number(s[k]) for k in ("bid", "ask", "vol")]
    if bid <= 10 or ask < bid or volume <= 0:
        raise Unknown("Invalid symbol data")
    lines = [
        f"{SYMBOL} | minimum {volume} lot | bid {bid} / ask {ask} | spread {ask - bid}",
        f"Units per USD {scale} | balance ${balance / scale:.4f} | equity ${equity / scale:.4f} | free margin ${free / scale:.4f}",
        f"Budget {cap:.4f} cents | extra round-trip cost buffer {str(fee) if extra is not None else 'unknown'} cents",
        "Side   Move USD   Spread ¢    Loss+buffer ¢    Margin ¢    Screen",
    ]
    # Native snapshots already require a positive tick before export.
    probe_only = s.get("probe_only", False)
    if probe_only:
        lines.insert(
            0,
            "ESTIMATE ONLY | tick_size unavailable. Hypothetical moves only. Stop prices unverified.",
        )
    counts = {}
    if len(s["rows"]) != 12:
        raise Unknown("Incomplete calculator results")
    for i, (side, move, loss, margin, spread) in enumerate(s["rows"]):
        move, loss, margin, spread = map(number, (move, loss, margin, spread))
        if (
            side != ("BUY" if i < 6 else "SELL")
            or move < DISTANCES[i % 6]
            or loss <= 0
            or margin <= 0
            or spread < 0
            or loss < spread
        ):
            raise Unknown("Inconsistent calculator result")
        total = loss * cents + fee
        if margin + total / cents >= free:
            status = "MARGIN"
        elif total > cap:
            status = "OVER BUDGET"
        elif move < minimum:
            status = "STOP TOO CLOSE"
        elif probe_only or minimum < 0 or extra is None:
            status = "INCOMPLETE"
        else:
            status = "WITHIN ESTIMATE"
        counts[status] = counts.get(status, 0) + 1
        lines.append(
            f"{side:<5} {move:9.3f} {spread * cents:10.4f} {total:16.4f} {margin * cents:11.3f}    {status}"
        )
    lines.append(
        f"Within estimated budget: {counts.get('WITHIN ESTIMATE', 0)}/12 | Incomplete: {counts.get('INCOMPLETE', 0)}/12"
    )
    if probe_only:
        lines.append(
            "For tick-aligned estimates run bash check-account.sh --prepare-snapshot and follow ACCOUNT.md."
        )
    if minimum < 0:
        lines.append("Broker minimum stop distance unavailable.")
    if extra is None:
        lines.append(
            "Loss includes spread once. Commission, slippage and swap are unverified."
        )
    lines.append(
        "Snapshot only. Check quote freshness in MT5. No orders or profitability assessment."
    )
    return "\n".join(lines)


async def live(token=None, units=False):
    import httpx
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    if token is None:
        path = os.getenv("MT5_TOKEN_FILE")
        if not path:
            raise Unknown(
                "No mounted Terminal token. Run bash check-account.sh --once or start the dashboard with bash live-mt5.sh."
            )
        token = Path(path).read_text().strip()
    if not token or any(c.isspace() for c in token):
        raise Unknown("Expected a Terminal token without whitespace.")
    async with httpx.AsyncClient(
        headers={"Authorization": "Bearer " + token},
        trust_env=False,
        follow_redirects=False,
    ) as c:
        async with streamable_http_client(
            "http://127.0.0.1:22346/mcp", http_client=c
        ) as (rd, wr, _):
            async with ClientSession(rd, wr) as session:
                await session.initialize()
                required = {"get_trading_account_info"} if units else READ
                schemas = {}
                cursor = None
                for _ in range(10):
                    page = await session.list_tools(cursor=cursor)
                    schemas.update(
                        {
                            t.name: t.inputSchema
                            for t in page.tools
                            if t.name in required
                        }
                    )
                    cursor = page.nextCursor
                    if not cursor or required <= schemas.keys():
                        break
                if not required <= schemas.keys():
                    raise Unknown("Missing MCP read tools")
                api = Terminal(session, schemas)
                return await inspect_units(api) if units else await collect(api)


def safe(e):
    if isinstance(e, BaseExceptionGroup):
        return safe(e.exceptions[0])
    return (
        str(e)
        if isinstance(e, Unknown)
        else type(e).__name__ + " during read-only check. Try native snapshot mode."
    )


if __name__ == "__main__":
    import argparse, sys

    logging.disable(logging.CRITICAL)
    parser = argparse.ArgumentParser()
    parser.add_argument("--cent-usd", action="store_true")
    parser.add_argument("--extra-cents")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--snapshot", action="store_true")
    source.add_argument("--token-stdin", action="store_true")
    parser.add_argument("--units", action="store_true")
    args = parser.parse_args()
    if args.units and (args.snapshot or args.cent_usd or args.extra_cents is not None):
        parser.error(
            "--units is a standalone diagnostic. Use it without snapshot or cost and currency overrides."
        )
    try:
        if args.snapshot:
            s = json.load(sys.stdin)
            if (
                s["symbol"] != SYMBOL
                or not 0 <= time.time() - int(number(s["utc"])) <= 300
            ):
                raise Unknown("Wrong symbol or snapshot over five minutes old")
        else:
            token = sys.stdin.read() if args.token_stdin else None
            s = asyncio.run(asyncio.wait_for(live(token, args.units), 45))
        print(s if args.units else report(s, args.cent_usd, args.extra_cents))
    except Exception as e:
        raise SystemExit("UNVERIFIED | " + safe(e)) from None
