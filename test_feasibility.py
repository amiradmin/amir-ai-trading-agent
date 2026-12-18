import unittest
from types import SimpleNamespace
from feasibility import collect, Terminal, Unknown, report, READ, arguments


class CalcTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.calls = []

        async def call(name, args):
            self.calls.append(name)
            if name == "get_trading_account_info":
                data = {
                    "balance": 950,
                    "equity": 950,
                    "margin_free": 950,
                    "currency": "USC",
                    "login": "SECRET",
                }
            elif name == "get_marketwatch_symbols":
                data = {
                    "symbols": [
                        dict(
                            symbol="XAUUSD_l",
                            bid=3650,
                            ask=3650.40,
                            volume_min=0.01,
                            trade_tick_size=0.01,
                            point=0.01,
                            trade_stops_level=30,
                        )
                    ]
                }
            elif name == "trade_order_calc_margin":
                data = {"margin": 8}
            elif name == "trade_order_calc_profit":
                self.assertEqual(args["volume"], 0.01)
                data = {
                    "profit": round(
                        (args["price_close"] - args["price_open"])
                        * (1 if args["type"] == "BUY" else -1),
                        4,
                    )
                }
            else:
                self.fail("unexpected tool")
            return SimpleNamespace(isError=False, structuredContent=data)

        schemas = {n: {} for n in READ}
        for kind in ["margin", "profit"]:
            names = ["type", "symbol", "volume"] + (
                ["price"] if kind == "margin" else ["price_open", "price_close"]
            )
            schemas["trade_order_calc_" + kind] = {"properties": {n: {} for n in names}}
        self.api = Terminal(SimpleNamespace(call_tool=call), schemas)
        self.s = await collect(self.api)

    async def test_read_only(self):
        self.assertEqual(
            set(self.calls),
            {
                "get_trading_account_info",
                "get_marketwatch_symbols",
                "trade_order_calc_margin",
                "trade_order_calc_profit",
            },
        )
        with self.assertRaises(Unknown):
            await self.api.read("trade_send_market_order", {})
        self.assertNotIn("SECRET", report(self.s))

    async def test_costs(self):
        self.assertEqual(report(self.s).count("INCOMPLETE"), 6)
        self.assertIn("Within estimated budget: 6/12", report(self.s, extra="0.1"))
        self.assertIn("Within estimated budget: 4/12", report(self.s, extra="1.5"))
        self.assertIn("7.4000", report(self.s))

    async def test_currency(self):
        self.s["currency"] = "USD"
        with self.assertRaises(Unknown):
            report(self.s)
        self.assertIn("4.7500 cents", report(self.s, True))
        self.s.update(balance=9.5, equity=8, free=8)
        self.assertIn("4.0000 cents", report(self.s))
        with self.assertRaises(Unknown):
            report(self.s, True)

    async def test_margin_stop(self):
        self.s.update(free=8)
        self.assertEqual(report(self.s).count("MARGIN"), 12)
        self.s.update(free=950, minimum=2)
        self.assertEqual(report(self.s).count("STOP TOO CLOSE"), 2)

    async def test_invalid(self):
        for key, val in [
            ("equity", 0),
            ("currency", "EUR"),
            ("vol", 0),
            ("bid", "NaN"),
            ("rows", []),
        ]:
            with self.assertRaises(Unknown):
                report({**self.s, key: val})
        with self.assertRaises(Unknown):
            arguments({}, "BUY", 0.01, 123)


class MarketTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.quote = dict(
            symbol="XAUUSD_l",
            volume_min="0.01",
            bid=3650,
            ask=3650.42,
            tick_size="0.01",
            login="PRIVATE",
        )

    def test_fields(self):
        from feasibility import specifications

        for k in ("volume_min", "bid", "ask", "tick_size"):
            with self.assertRaises(Unknown) as e:
                specifications({**self.quote, k: 0})
            self.assertIn(k + "=0", str(e.exception))
            self.assertNotIn("PRIVATE", str(e.exception))
        with self.assertRaisesRegex(Unknown, "bid exceeds ask"):
            specifications(dict(self.quote, ask=3649))

    def test_aliases(self):
        from feasibility import specifications

        s = dict(
            self.quote,
            tick_size=0,
            trade_tick_size="0.05",
            volume_min=0,
            min_volume=".03",
        )
        self.assertEqual(
            [float(x) for x in specifications(s)], [0.03, 3650, 3650.42, 0.05]
        )
        with self.assertRaisesRegex(Unknown, "conflicting"):
            specifications(dict(s, tick_size=0.01))
        with self.assertRaisesRegex(Unknown, "tick_size=0"):
            specifications(dict(s, trade_tick_size=0, point=0.01))

    async def test_retry(self):
        from unittest.mock import AsyncMock, patch
        from feasibility import market

        with patch("feasibility.asyncio.sleep", new_callable=AsyncMock):
            bad = dict(self.quote, ask=0)
            api = SimpleNamespace(read=AsyncMock(side_effect=[bad, self.quote]))
            self.assertEqual((await market(api))[0], self.quote)
            api = SimpleNamespace(read=AsyncMock(return_value=bad), calc=AsyncMock())
            with self.assertRaisesRegex(Unknown, "ask=0"):
                await collect(api)
            self.assertEqual(api.read.await_count, 3)
            api.calc.assert_not_awaited()
