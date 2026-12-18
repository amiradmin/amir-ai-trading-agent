import csv
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from feeds import demo


class FileIntegration(unittest.TestCase):
    def test_real_clock(self):
        import app
        import sqlite3

        with (
            tempfile.TemporaryDirectory() as tmp,
            sqlite3.connect(":memory:", check_same_thread=False) as memory,
        ):
            path = Path(tmp) / "input.csv"
            memory.execute(
                "CREATE TABLE history(stream TEXT,t INTEGER,payload TEXT,PRIMARY KEY(stream,t))"
            )
            rows = demo()
            offset = int(time.time() // 300) * 300 - rows[-1][0]
            with path.open("w") as f:
                w = csv.writer(f)
                w.writerow(["end", "open", "high", "low", "close"])
                for t, *prices in rows:
                    w.writerow([t + offset, *prices])
            with (
                patch.dict(os.environ, {"GOLD_FILE": str(path), "OLLAMA_MODEL": ""}),
                patch.multiple(app, mode="file", fixed=[], snapshot={}, db=memory),
                TestClient(app.app) as client,
            ):
                state = client.get("/state").json()
                self.assertEqual(state["mode"], "file")
                self.assertFalse(state["fixed"])
                self.assertEqual(state["rows"][0]["time"], rows[-1][0] + offset)
