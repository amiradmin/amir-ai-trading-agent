import asyncio
import json
import logging
import math
import os
import sqlite3
import time
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from mt5_history import history as mt5_bars, diagnostic
from fastapi import FastAPI
from fastapi.responses import FileResponse

from engine import analyze, validate
from feeds import demo, read_file, terminal

mode = os.getenv("FEED", "demo")
if mode not in ("demo", "file", "mcp"):
    raise ValueError("Unknown FEED")
fixed = [3669, 3679] if mode == "demo" else []
if mode != "demo" and os.getenv("LEVELS"):
    fixed = list(map(float, os.environ["LEVELS"].split(",")))
    if len(fixed) != 2 or not 0 < fixed[0] < fixed[1] or not math.isfinite(fixed[1]):
        raise ValueError("Check LEVELS")
stream = mode + str(fixed) + os.getenv("GOLD_FILE", "") + os.getenv("BARS_TOOL", "")
db = sqlite3.connect(os.getenv("AGENT_DB", "memory.sqlite"), check_same_thread=False)
db.execute(
    "CREATE TABLE IF NOT EXISTS history(stream TEXT,t INTEGER,payload TEXT,PRIMARY KEY(stream,t))"
)
snapshot = {"mode": mode, "error": "Starting feed"}


def history(limit=120):
    return [
        json.loads(x[0])
        for x in db.execute(
            "SELECT payload FROM history WHERE stream=? ORDER BY t DESC LIMIT ?",
            (stream, limit),
        )
    ]


def measure(rows):
    lookup = {r["time"]: r for r in rows}
    scores = []
    for r in rows:
        end = r["time"] + 1500
        if all(end - 300 * i in lookup for i in range(5)):
            actual = lookup[end]["close"]
            scores.append((abs(actual - r["forecast"][4]), abs(actual - r["close"])))
    return dict(
        n=len(scores), errors=[round(sum(col) / len(col), 3) for col in zip(*scores)]
    )


def process(bars):
    rows = history(1)
    prev = rows[0] if rows else {}
    if prev and prev["time"] > bars[-1][0]:
        raise ValueError("Feed went backwards")
    if prev and prev["time"] == bars[-1][0] and prev["close"] != bars[-1][-1]:
        raise ValueError("Revised close. Check feed.")
    with db:
        for i in range(48, len(bars) + 1):
            t = bars[i - 1][0]
            if t <= prev.get("time", 0):
                continue
            if prev.get("time") != t - 300:
                prev = {}
            prev = analyze(bars[:i], fixed, prev)
            db.execute(
                "INSERT INTO history VALUES(?,?,?)", (stream, t, json.dumps(prev))
            )
    rows = history()
    return dict(
        mode=mode, bars=bars[-90:], rows=rows, score=measure(rows), fixed=bool(fixed)
    )


async def explain(r):
    # The model receives a small numeric summary only. It cannot invoke tools.
    lang = "Persian" if os.getenv("LANGUAGE") == "fa" else "English"
    facts = {k: r[k] for k in ["event", "reason", "levels", "close", "pending"]}
    prompt = (
        f"Explain these observations in {lang} in two short sentences. No advice, forecasts or extra numbers. "
        + json.dumps(facts)
    )
    async with httpx.AsyncClient(trust_env=False, timeout=45) as client:
        response = await client.post(
            "http://127.0.0.1:11434/api/generate",
            json=dict(
                model=os.environ["OLLAMA_MODEL"],
                prompt=prompt,
                stream=False,
                think=False,
                options={"num_predict": 160},
            ),
        )
        response.raise_for_status()
        return response.json()["response"][:700]


async def loop():
    global snapshot
    last = None
    while True:
        try:
            if mode == "demo":
                bars = demo()
            elif mode == "file":
                bars = read_file(os.environ["GOLD_FILE"])
            else:
                bars = await asyncio.wait_for(
                    terminal() if os.getenv("BARS_TOOL") else mt5_bars(), 25
                )
            bars = validate(bars, None if mode == "demo" else time.time())
            if last != bars[-1][0] or snapshot.get("error"):
                snapshot = process(bars)
                last = bars[-1][0]
                if os.getenv("OLLAMA_MODEL"):
                    try:
                        snapshot["note"] = await explain(snapshot["rows"][0])
                    except Exception:
                        snapshot["note"] = "Local explanation unavailable."
        except Exception as e:
            problem = (
                str(e)
                if isinstance(e, ValueError) and mode != "mcp"
                else diagnostic(e)
                if mode == "mcp"
                else type(e).__name__ + " • Check the feed settings and timestamps."
            )
            if snapshot.get("error") != problem:
                logging.warning("Feed paused: %s", problem)
            snapshot = {"mode": mode, "error": problem}
        await asyncio.sleep(5 if mode == "file" else 20 if mode == "mcp" else 300)


@asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(loop())
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None)


@app.get("/")
async def home():
    return FileResponse(Path(__file__).with_name("index.html"))


@app.get("/state")
async def state():
    if (
        mode != "demo"
        and "rows" in snapshot
        and time.time() - snapshot["rows"][0]["time"] >= 330
    ):
        return {"mode": mode, "error": "Stale feed. Waiting for closed M5 data."}
    return snapshot
