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
