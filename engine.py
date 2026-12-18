"""All timestamps are UTC candle END seconds. All data passed to the graph is closed."""

import math
from typing import TypedDict

from langgraph.graph import END, START, StateGraph


def validate(bars, now=None):
    if len(bars) < 48:
        raise ValueError("Need at least 48 closed M5 bars")
    for b in bars:
        t, o, h, l, c = b
        if (
            t % 300
            or not all(math.isfinite(x) and 0 < x < 1e8 for x in b[1:])
            or not l <= min(o, c) <= max(o, c) <= h
        ):
            raise ValueError("Invalid OHLC or unaligned time")
    if any(y[0] <= x[0] for x, y in zip(bars, bars[1:])):
        raise ValueError("Duplicate or unordered data")
    if now is not None and not 0 <= now - bars[-1][0] < 330:
        raise ValueError("Market closed, feed stale or clock mismatch")
    start = 0
    for i in range(1, len(bars)):
        if bars[i][0] - bars[i - 1][0] != 300:
            start = i
    if len(bars) - start < 48:
        raise ValueError("Gap detected. Need 48 consecutive bars")
    return bars[start:]


def aggregate(bars, n):
    return [
        (
            b[0],
            bars[i - n + 1][1],
            max(v[2] for v in bars[i - n + 1 : i + 1]),
            min(v[3] for v in bars[i - n + 1 : i + 1]),
            b[4],
        )
        for i, b in enumerate(bars)
        if i >= n - 1 and b[0] % (300 * n) == 0
    ]


def trend(bars):
    delta = bars[-1][4] - bars[-3][4]
    width = sum(b[2] - b[3] for b in bars[-3:]) / 3
    return "Up" if delta > width * 0.25 else "Down" if delta < -width * 0.25 else "Flat"


def forecast(bars):
    # EWMA of close-to-close changes with damping. Five M5 close estimates.
    drift = 0.0
    for x, y in zip(bars[-25:-1], bars[-24:]):
        drift = 0.8 * drift + 0.2 * (y[4] - x[4])
    return [
        round(bars[-1][4] + drift * sum(0.75**j for j in range(i)), 2)
        for i in range(1, 6)
    ]


class State(TypedDict, total=False):
    bars: list
    fixed: list
    previous: dict
    context: dict
    decision: dict
    estimates: list


def observe(s):
    bars = s["bars"]
    m15 = aggregate(bars, 3)
    quarter = bars[-1][0] % 900 == 0
    # Exclude the candidate candle from the prior range.
    window = (m15[:-1] if quarter else m15)[-12:]
    levels = s["fixed"] or [min(x[3] for x in window), max(x[2] for x in window)]
    return {
        "context": dict(
            levels=levels,
            hour=trend(aggregate(bars, 12)),
            quarter=quarter,
            m15=trend(m15),
            m5=trend(bars),
            prev=m15[-2][4],
            last=m15[-1][4],
        )
    }


def decide(s):
    t, o, h, l, c = s["bars"][-1]
    x = s["context"]
    prev = s["previous"]
    side = prev.get("pending", "")
    age = prev.get("age", 0)
    levels = prev["levels"] if side else x["levels"]
    low, high = levels
    event = "WAIT"
    reason = "Waiting for a fresh M15 close outside the range."
    if side:
        age += 1
        down = side == "lower"
        level = low if down else high
        tol = min(0.50, (high - low) / 4)
        if c >= low if down else c <= high:
            event = "CANCELLED"
            reason = f"M5 closed back {'above or at' if down else 'below or at'} {level:.2f}. The breakout failed to hold."
        elif h >= low - tol and c < o if down else l <= high + tol and c > o:
            event = "REVIEW SHORT" if down else "REVIEW LONG"
            reason = f"M5 tested {level:.2f} and closed away from it. Review manually."
        elif age >= 3:
            event = "EXPIRED"
            reason = "No qualifying retest within three M5 candles."
        else:
            reason = f"Waiting for the {side} retest. {3 - age} M5 candles left."
        if event != "WAIT":
            side = ""
            age = 0
    elif x["quarter"] and low < high:
        if x["prev"] >= low and c < low:
            side = "lower"
        elif x["prev"] <= high and c > high:
            side = "upper"
        if side:
            event = "BREAK " + side.upper()
            reason = f"M15 closed outside the {side} boundary. Watch the next three M5 candles."
    return {
        "decision": dict(
            time=t,
            close=c,
            event=event,
            reason=reason,
            pending=side,
            age=age,
            levels=levels,
        )
    }


def project(s):
    return {"estimates": forecast(s["bars"])}


graph = StateGraph(State)
for name, fn in [("observe", observe), ("decide", decide), ("project", project)]:
    graph.add_node(name, fn)
graph.add_edge(START, "observe")
graph.add_edge("observe", "decide")
graph.add_edge("decide", "project")
graph.add_edge("project", END)
agent = graph.compile()


def analyze(bars, fixed, previous):
    r = agent.invoke(dict(bars=bars, fixed=fixed, previous=previous))
    return {**r["decision"], "context": r["context"], "forecast": r["estimates"]}
