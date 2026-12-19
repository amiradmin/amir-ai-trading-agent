import unittest

try:
    import numpy as np
    import research as r
except ModuleNotFoundError as e:
    if e.name != "numpy":
        raise
    np = None


@unittest.skipIf(np is None, "Install the research environment")
class Experiment(unittest.TestCase):
    def setUp(self):
        n = 2000
        c = 3600 + np.random.default_rng(42).normal(0, 0.5, n).cumsum()
        self.data = np.column_stack(
            [1700000100 + np.arange(n) * 300, c, c + 1, c - 1, c]
        )

    def test_purge_and_gaps(self):
        self.data[1000:, 0] += 3600
        i, x, y = r.windows(self.data)
        self.assertFalse(any((i >= 995) & (i < 1024)))
        a, b, c = r.split(i)
        self.assertLess(i[a][-1] + 5, i[b][0])
        self.assertLess(i[b][-1] + 5, i[c][0])
        self.data[500, 0] = self.data[499, 0]
        with self.assertRaises(ValueError):
            r.windows(self.data)

    def test_causal(self):
        i, x, y = r.windows(self.data)
        self.data[i[0] + 1 :, 1:] += 20
        _, z, future = r.windows(self.data)
        np.testing.assert_array_equal(x[0], z[0])
        np.testing.assert_allclose(future[0] - y[0], 20)

    def test_cost_and_timing(self):
        self.data[:, 1:] = 3600
        self.data[1, 1] = 3602
        idx = np.arange(10)
        p = np.ones((10, 5))
        m = r.score(self.data, idx, p, p, 0.5)
        self.assertEqual(m["trades"], 2)
        self.assertEqual(m["net"], -3)
        self.assertEqual(m["drawdown"], 3)
        self.assertEqual(m["pf"], 0)
        self.assertEqual(r.score(self.data, idx, p, p, 1)["trades"], 0)

    def test_all(self):
        import importlib.util

        if not all(
            importlib.util.find_spec(m) for m in ("torch", "xgboost", "lightgbm")
        ):
            self.skipTest("Optional model packages")
        m = r.evaluate(self.data, r.MODELS, 0.52)
        self.assertEqual(set(m["validation"]), set(r.MODELS))
        self.assertEqual(len(m["last_replay"]["actual"]), 5)
        self.assertEqual(m["flat_test"]["trades"], 0)
        self.assertAlmostEqual(
            sum(v["net"] for v in m["test"]["regimes"].values()), m["test"]["net"]
        )
        self.assertEqual(m["test"]["trades"], m["double_cost"]["trades"])
        self.assertAlmostEqual(
            m["double_cost"]["net"], m["test"]["net"] - 0.52 * m["test"]["trades"]
        )
        from research_page import render

        self.assertIn("آزمون تاریخی", render(dict(m, range=["start", "end"])))
