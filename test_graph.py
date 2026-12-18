import unittest
from engine import analyze, route, agent
from feeds import demo


class GraphTest(unittest.TestCase):
    def test_memory_changes_route(self):
        b = demo()
        first = analyze(b[:-1], [3669, 3679], {})
        self.assertEqual(first["path"], ["observe", "breakout", "project"])
        for previous, branch, event in [
            (first, "retest", "CANCELLED"),
            ({}, "wait", "WAIT"),
        ]:
            state = dict(bars=b, fixed=[3669, 3679], previous=previous)
            nodes = [
                name
                for update in agent.stream(state, stream_mode="updates")
                for name in update
            ]
            r = analyze(**state)
            self.assertEqual(r["path"], nodes)
            self.assertEqual(nodes, ["observe", branch, "project"])
            self.assertEqual(r["event"], event)

    def test_priority(self):
        self.assertEqual(
            route(dict(previous=dict(pending="lower"), context=dict(quarter=True))),
            "retest",
        )

    def test_frozen_level(self):
        b = demo()
        r = analyze(b, [3660, 3680], dict(pending="lower", levels=[3669, 3679], age=0))
        self.assertEqual(r["levels"], [3669, 3679])
        self.assertEqual(r["event"], "CANCELLED")
