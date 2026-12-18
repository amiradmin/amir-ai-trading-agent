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
    path: list[str]


def observe(s):
    bars = s["bars"]
    m15 = aggregate(bars, 3)
    quarter = bars[-1][0] % 900 == 0
    # Exclude the candidate candle from the prior range.
    window = (m15[:-1] if quarter else m15)[-12:]
    levels = s["fixed"] or [min(x[3] for x in window), max(x[2] for x in window)]
    return {
        "path": ["observe"],
        "context": dict(
            levels=levels,
            hour=trend(aggregate(bars, 12)),
            quarter=quarter,
            m15=trend(m15),
            m5=trend(bars),
            prev=m15[-2][4],
            last=m15[-1][4],
        ),
    }


def route(s: State) -> str:
    """A pending setup takes priority, even at a new quarter hour."""
    if s["previous"].get("pending"):
        return "retest"
    if s["context"]["quarter"]:
        return "breakout"
    return "wait"


def outcome(s, branch, levels, event, reason, pending="", age=0):
    return {
        "decision": dict(
            time=s["bars"][-1][0],
            close=s["bars"][-1][4],
            event=event,
            reason=reason,
            pending=pending,
            age=age,
            levels=levels,
        ),
        "path": s["path"] + [branch],
    }


def wait(s):
    return outcome(
        s,
        "wait",
        s["context"]["levels"],
        "WAIT",
        "Waiting for a fresh M15 close outside the range.",
    )


def breakout(s):
    x = s["context"]
    low, high = x["levels"]
    side = ""
    if low < high:
        if x["prev"] >= low and x["last"] < low:
            side = "lower"
        elif x["prev"] <= high and x["last"] > high:
            side = "upper"
    if not side:
        return outcome(
            s,
            "breakout",
            x["levels"],
            "WAIT",
            "Waiting for a fresh M15 close outside the range.",
        )
    return outcome(
        s,
        "breakout",
        x["levels"],
        "BREAK " + side.upper(),
        f"M15 closed outside the {side} boundary. Watch the next three M5 candles.",
        side,
    )


def retest(s):
    _, o, h, l, c = s["bars"][-1]
    prev = s["previous"]
    side = prev["pending"]
    age = prev["age"] + 1
    levels = prev["levels"]
    low, high = levels
    down = side == "lower"
    level = low if down else high
    tol = min(0.50, (high - low) / 4)
    reclaimed = c >= low if down else c <= high
    rejected = (h >= low - tol and c < o) if down else (l <= high + tol and c > o)
    if reclaimed:
        return outcome(
            s,
            "retest",
            levels,
            "CANCELLED",
            f"M5 closed back {'above or at' if down else 'below or at'} {level:.2f}. The breakout failed to hold.",
        )
    if rejected:
        return outcome(
            s,
            "retest",
            levels,
            "REVIEW SHORT" if down else "REVIEW LONG",
            f"M5 tested {level:.2f} and closed away from it. Review manually.",
        )
    if age >= 3:
        return outcome(
            s,
            "retest",
            levels,
            "EXPIRED",
            "No qualifying retest within three M5 candles.",
        )
    return outcome(
        s,
        "retest",
        levels,
        "WAIT",
        f"Waiting for the {side} retest. {3 - age} M5 candles left.",
        side,
        age,
    )


def project(s):
    return {"estimates": forecast(s["bars"]), "path": s["path"] + ["project"]}


graph = StateGraph(State)
graph.add_node("observe", observe)
graph.add_edge(START, "observe")
branches = {"breakout": breakout, "retest": retest, "wait": wait}
for name, fn in branches.items():
    graph.add_node(name, fn)
    graph.add_edge(name, "project")
graph.add_conditional_edges("observe", route, {name: name for name in branches})
graph.add_node("project", project)
graph.add_edge("project", END)
agent = graph.compile()


def analyze(bars, fixed, previous):
    r = agent.invoke(dict(bars=bars, fixed=fixed, previous=previous))
    return {
        **r["decision"],
        "context": r["context"],
        "forecast": r["estimates"],
        "path": r["path"],
    }
