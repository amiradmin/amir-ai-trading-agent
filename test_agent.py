import csv
import os
import tempfile
import time
import unittest
from pathlib import Path

os.environ.update(AGENT_DB=":memory:", FEED="demo")
os.environ.pop("OLLAMA_MODEL", None)
from fastapi.testclient import TestClient

from app import app, db, process
from engine import analyze, retest, validate
from feeds import demo, read_file


class TestAgent(unittest.TestCase):
    def setUp(self):
        assert not db.execute("pragma database_list").fetchone()[2]
        db.execute("DELETE FROM history")
        self.b = demo()

    def test_recovery(self):
        s = process(self.b)
        self.assertEqual(
            [r["event"] for r in s["rows"][:2]], ["CANCELLED", "BREAK LOWER"]
        )
        self.assertEqual(len(s["rows"][0]["forecast"]), 5)
        self.assertEqual(s["score"]["n"], 68)

    def test_restart(self):
        first = process(self.b[:-1])
        self.assertEqual(first, process(self.b[:-1]))
        self.assertEqual(process(self.b)["rows"][0]["event"], "CANCELLED")

    def test_gap(self):
        self.b.pop(-3)
        with self.assertRaises(ValueError):
            validate(self.b)

    def test_stale_future(self):
        for delta in [360, -1]:
            with self.assertRaises(ValueError):
                validate(self.b, self.b[-1][0] + delta)

    def test_bad(self):
        for v in [float("nan"), float("inf"), 0, 1]:
            self.b[-1][4] = v
            with self.assertRaises(ValueError):
                validate(self.b)

    def test_feed(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "bars.csv"
            with path.open("w") as f:
                writer = csv.writer(f)
                writer.writerow("end open high low close".split())
                writer.writerows(self.b)
            self.assertEqual(validate(read_file(path)), self.b)

    def test_auto(self):
        b = self.b[:-1]
        r = analyze(b, [], {})
        self.assertEqual(r["event"], "BREAK LOWER")
        self.assertGreater(r["levels"][0], b[-1][4])

    def step(self, pending, o, h, l, c, age=0):
        return retest(
            dict(
                path=["observe"],
                previous=dict(pending=pending, levels=[3669, 3679], age=age),
                bars=[[0, o, h, l, c]],
                context=dict(quarter=False),
            )
        )["decision"]["event"]

    def test_both(self):
        self.assertEqual(self.step("lower", 3668, 3669, 3665, 3666), "REVIEW SHORT")
        self.assertEqual(self.step("upper", 3681, 3683, 3679, 3682), "REVIEW LONG")
        self.assertEqual(self.step("upper", 3681, 3683, 3679, 3679), "CANCELLED")

    def test_no_chase(self):
        self.assertEqual(self.step("lower", 3667, 3667, 3665, 3666, 2), "EXPIRED")

    def test_server(self):
        with TestClient(app) as c:
            self.assertEqual(c.get("/").status_code, 200)
            for _ in range(20):
                s = c.get("/state").json()
                if "rows" in s:
                    break
                time.sleep(0.05)
            self.assertEqual(s["rows"][0]["event"], "CANCELLED")
            self.assertEqual(c.post("/state").status_code, 405)
