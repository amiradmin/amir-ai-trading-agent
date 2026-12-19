import unittest
from types import SimpleNamespace
from feasibility import collect, Terminal, Unknown, report, READ, arguments


class CalcTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.calls = []
        self.tick = 0.01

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
                            trade_tick_size=self.tick,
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

    async def test_units_only(self):
        from feasibility import inspect_units
        from unittest.mock import AsyncMock

        self.calls.clear()
        text = await inspect_units(self.api)
        self.assertEqual(self.calls, ["get_trading_account_info"])
        self.assertIn("$9.5000", text)
        self.assertNotIn("SECRET", text)
        self.api.read = AsyncMock(
            return_value=dict(
                account_currency="USD", account_balance="936.69", login="PRIVATE"
            )
        )
        text = await inspect_units(self.api)
        for expected in ["UNVERIFIED", "$936.6900", "$9.3669"]:
            self.assertIn(expected, text)
        self.assertNotIn("PRIVATE", text)
        self.api.read = AsyncMock(return_value=dict(currency="SECRET", balance=950))
        with self.assertRaisesRegex(Unknown, "Unsupported account currency"):
            await inspect_units(self.api)

    async def test_probe_only(self):
        from unittest.mock import patch

        self.tick = 0
        self.calls.clear()
        with patch("feasibility.asyncio.sleep"):
            result = await collect(self.api)
        self.assertEqual(self.calls.count("get_marketwatch_symbols"), 3)
        self.assertEqual(self.calls.count("trade_order_calc_profit"), 14)
        self.assertEqual([r[1] for r in result["rows"]], [1, 2, 3, 5, 7, 10] * 2)
        self.assertEqual(result["rows"], self.s["rows"])
        output = report(result, extra="0.1")
        self.assertIn("ESTIMATE ONLY", output)
        self.assertNotIn("WITHIN ESTIMATE", output)
        self.assertIn("Incomplete: 6/12", output)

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

    def test_missing_tick_exception_is_narrow(self):
        from feasibility import specifications

        quote = self.quote.copy()
        del quote["tick_size"]
        self.assertIsNone(specifications(quote, allow_missing_tick=True)[3])
        for changes in [
            dict(bid=0),
            dict(volume_min=0),
            dict(tick_size=-1),
            dict(tick_size="NaN"),
            dict(tick_size=0.1, trade_tick_size=0.2),
        ]:
            with self.assertRaises(Unknown):
                specifications({**quote, **changes}, allow_missing_tick=True)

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


class LauncherTest(unittest.TestCase):
    def test_once_uses_stdin_only(self):
        import os
        import subprocess
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            docker = Path(tmp) / "docker"
            docker.write_text("""#!/usr/bin/env bash
set -eu
[[ "$*" == "compose -f compose.yaml run --rm --no-deps -T agent python -B -c "* ]]
[[ "$*" == *" --token-stdin --extra-cents 1" ]]
[[ "$*" != *"fake-terminal-key"* ]]
[[ "$(cat)" == fake-terminal-key ]]
! env | grep -q fake-terminal-key
""")
            docker.chmod(0o700)
            for token, success in [
                ("fake-terminal-key", True),
                ("Bearer fake-terminal-key", False),
                ("", False),
            ]:
                result = subprocess.run(
                    [
                        "bash",
                        str(Path(__file__).with_name("check-account.sh")),
                        "--once",
                        "--extra-cents",
                        "1",
                    ],
                    env={
                        **os.environ,
                        "HOME": tmp,
                        "PATH": tmp + os.pathsep + os.environ["PATH"],
                    },
                    input=token + "\n",
                    text=True,
                    capture_output=True,
                )
                self.assertEqual(result.returncode == 0, success)
                self.assertNotIn("fake-terminal-key", result.stdout + result.stderr)

    def test_saved_token_lifecycle(self):
        import os
        import subprocess
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            token = root / ".amir-ai-trading-agent/terminal.token"
            docker = root / "docker"
            docker.write_text("""#!/usr/bin/env bash
set -eu
[[ "$*" != *"fake-terminal-key"* ]]
if [[ -n ${MT5_SECRET_PATH:-} ]]; then
    [[ "$(cat "$MT5_SECRET_PATH")" == fake-terminal-key ]]
else
    [[ "$(cat)" == fake-terminal-key ]]
fi
touch "$HOME/called"
""")
            docker.chmod(0o700)

            def run(script, *args, data="", ok=True):
                result = subprocess.run(
                    ["bash", "-x", str(Path(__file__).with_name(script)), *args],
                    env={
                        **os.environ,
                        "HOME": tmp,
                        "XDG_RUNTIME_DIR": tmp,
                        "PATH": tmp + os.pathsep + os.environ["PATH"],
                    },
                    input=data,
                    text=True,
                    capture_output=True,
                    timeout=5,
                )
                self.assertNotIn("fake-terminal-key", result.stdout + result.stderr)
                self.assertEqual(result.returncode == 0, ok, result.stderr)

            run("mt5-token.sh", "save", data="old-key\n")
            run("mt5-token.sh", "save", data="fake-terminal-key\n")
            run("mt5-token.sh", "save", data="Bearer invalid\n", ok=False)
            self.assertEqual(token.read_text(), "fake-terminal-key")
            self.assertEqual(token.stat().st_mode & 0o777, 0o600)
            self.assertEqual(token.parent.stat().st_mode & 0o777, 0o700)
            for args in [
                ("check-account.sh", "--once"),
                ("inspect-mt5.sh",),
                ("live-mt5.sh",),
            ]:
                run(*args)
                (root / "called").unlink()
            token.chmod(0o644)
            run("check-account.sh", "--once", ok=False)
            self.assertFalse((root / "called").exists())
            run("mt5-token.sh", "forget")
            self.assertFalse(token.exists())
            token.symlink_to(docker)
            run("check-account.sh", "--once", ok=False)
            run("mt5-token.sh", "forget")
            self.assertTrue(docker.exists())
