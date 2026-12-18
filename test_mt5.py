import unittest, os, json
from unittest.mock import patch
from datetime import datetime, timezone, timedelta
from types import SimpleNamespace
from mt5_history import closed, fetch, FeedError
from feeds import demo


class Tests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        env = patch.dict(
            os.environ,
            BROKER_OFFSET_MINUTES="120",
            MT5_FORMAT="mt5",
            MT5_PERIOD="M5",
            MT5_EPOCH="utc",
        )
        env.start()
        self.addCleanup(env.stop)
        self.rows = demo()
        self.now = self.rows[-1][0] - 250
        self.data = [
            dict(time=t - 300, open=o, high=h, low=l, close=c)
            for t, o, h, l, c in self.rows
        ]

    def test_filter(self):
        self.assertEqual(closed({"bars": self.data[::-1]}, self.now), self.rows[:-1])

    def test_broker(self):
        for d in self.data:
            d["time"] = datetime.fromtimestamp(
                d["time"], timezone(timedelta(hours=2))
            ).strftime("%Y.%m.%d %H:%M:%S")
        self.assertEqual(closed(self.data, self.now), self.rows[:-1])

    def test_invalid(self):
        for data in [
            self.data[:-4],
            self.data + [self.data[2]],
            {"symbol": "EURUSD", "rates": self.data},
            self.data + [dict(time=self.now + 300)],
        ]:
            with self.assertRaises(FeedError):
                closed(data, self.now)

    async def test_read(self):
        calls = []

        async def read(name, args):
            calls.append((name, args))
            return SimpleNamespace(
                isError=False,
                structuredContent=None,
                content=[
                    SimpleNamespace(type="text", text=json.dumps({"data": self.data}))
                ],
            )

        result = await fetch(SimpleNamespace(call_tool=read), self.now)
        self.assertEqual(result, self.rows[:-1])
        self.assertEqual(len(calls), 1)
        name, args = calls[0]
        self.assertEqual(name, "get_chart_history")
        self.assertEqual(args["symbol"], "XAUUSD_l")
        self.assertEqual(args["period"], "M5")
        self.assertEqual(args["datetime_to"], "2026.12.18 09:45:50")

    async def test_auto_retry_cache(self):
        calls = []

        async def read(name, args):
            calls.append(args)
            self.assertEqual(name, "get_chart_history")
            if args["period"] != "PERIOD_M5" or "T" not in args["datetime_from"]:
                return SimpleNamespace(
                    isError=True,
                    structuredContent=None,
                    content=[
                        SimpleNamespace(
                            type="text", text="invalid datetime_from, expected ISO 8601"
                        )
                    ],
                )
            return SimpleNamespace(isError=False, structuredContent={"bars": self.data})

        with (
            patch.dict(os.environ, MT5_FORMAT="auto", MT5_PERIOD="auto"),
            patch("mt5_history._cached", None),
        ):
            s = SimpleNamespace(call_tool=read)
            self.assertEqual(await fetch(s, self.now), self.rows[:-1])
            self.assertEqual(len(calls), 3)
            await fetch(s, self.now)
            self.assertEqual(len(calls), 4)
            self.assertNotIn("limit", calls[-1])

    async def test_schema(self):
        async def listing(cursor):
            props = dict(
                period=dict(enum=["PERIOD_M5", "H1"]),
                datetime_from=dict(description="RFC3339"),
                limit=dict(maximum=100),
            )
            return SimpleNamespace(
                tools=[
                    SimpleNamespace(
                        name="get_chart_history",
                        inputSchema={"properties": props},
                        description="",
                    )
                ],
                nextCursor=None,
            )

        async def read(name, args):
            self.assertEqual(args["period"], "PERIOD_M5")
            self.assertEqual(args["limit"], 100)
            self.assertTrue(args["datetime_from"].endswith("Z"))
            return SimpleNamespace(isError=False, structuredContent={"bars": self.data})

        with (
            patch.dict(os.environ, MT5_FORMAT="auto", MT5_PERIOD="auto"),
            patch("mt5_history._cached", None),
        ):
            await fetch(SimpleNamespace(call_tool=read, list_tools=listing), self.now)

    async def test_safe_failure(self):
        for reason, n in [
            ("permission denied", 1),
            ("unknown symbol", 1),
            ("unclassified", 8),
        ]:
            calls = []

            async def read(name, args):
                calls.append(args)
                return SimpleNamespace(
                    isError=True,
                    structuredContent=None,
                    content=[
                        SimpleNamespace(
                            type="text", text=reason + " Bearer PRIVATE_TEST"
                        )
                    ],
                )

            with (
                patch.dict(os.environ, MT5_FORMAT="auto", MT5_PERIOD="auto"),
                patch("mt5_history._cached", None),
            ):
                with self.assertRaises(FeedError) as err:
                    await fetch(SimpleNamespace(call_tool=read), self.now)
                self.assertNotIn("PRIVATE", str(err.exception))
                self.assertEqual(len(calls), n)
