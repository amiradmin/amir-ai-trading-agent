"""Lesson 1. A local exercise with no network calls, credentials or database."""

import sys
from engine import agent
from feeds import demo


def replay(bars, previous):
    result = {}
    for update in agent.stream(
        {"bars": bars, "fixed": [3669, 3679], "previous": previous},
        stream_mode="updates",
    ):
        for name, delta in update.items():
            result.update(delta)
            print("  ", name.ljust(10), "updated", ", ".join(delta))
    decision = result["decision"]
    print("  Result", decision["event"], " | Pending", decision["pending"] or "none")
    return decision


def ask(question, answer, why):
    print("\n" + question)
    if sys.stdin.isatty() and "--show" not in sys.argv:
        choice = input("Choose breakout, retest or wait > ").strip().lower()
        print("Correct." if choice == answer else "The graph chooses " + answer + ".")
    print("  " + answer + " — " + why)


if __name__ == "__main__":
    bars = demo()
    print("Lesson 1 • Routing with state • Synthetic replay • Tehran time")
    print("The lower boundary is 3669.00. Each run starts at observe.")
    ask(
        "11:15 | A new M15 candle closes at 3667.58. No setup is pending. Which node runs next?",
        "breakout",
        "The agent checks the new M15 close against the previous range.",
    )
    saved = replay(bars[:-1], {})
    ask(
        "11:20 | M5 closes at 3671.22. The lower setup is pending. Which node runs next?",
        "retest",
        "A pending setup takes priority. Closing back above 3669 cancels it.",
    )
    replay(bars, saved)
    ask(
        "11:20 | Same candles, but remove the previous decision. Which node runs next?",
        "wait",
        "Without a pending setup there is nothing to cancel, and no M15 candle just closed.",
    )
    replay(bars, {})
    print(
        "\nChallenge: at 11:30 both a setup and a new M15 close exist. Which branch wins? See route() in engine.py."
    )
