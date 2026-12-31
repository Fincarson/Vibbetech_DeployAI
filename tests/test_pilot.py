import random
import unittest

from run_pilot import minimum_lift, monthly_credit, power, simulation


class PilotTests(unittest.TestCase):
    def test_no_effect_generates_zero_incremental_credit(self):
        self.assertEqual(list(monthly_credit(5000, 0.055, 0, 620)), [0] * 6)

    def test_finance_credit_uses_active_line_months(self):
        credit = list(monthly_credit(5000, 0.055, 0.02, 620))
        self.assertLess(credit[-1], 5000 * 0.02 * 620 * 6)
        self.assertLess(credit[5] - credit[4], credit[4] - credit[3])
        self.assertLess(list(monthly_credit(5000, 0.055, -0.005, 620))[-1], 0)

    def test_balanced_holdout_lowers_detectable_lift(self):
        original = minimum_lift(0.055, lambda lift: power(5000, 1250, 0.055, lift) >= 0.8)
        balanced = minimum_lift(0.055, lambda lift: power(5000, 5000, 0.055, lift) >= 0.8)
        self.assertAlmostEqual(balanced, 121, delta=1)
        self.assertLess(balanced, original)

    @unittest.skipUnless(hasattr(random.Random, "binomialvariate"), "Requires Python 3.12")
    def test_simulation_repeats_with_same_seed(self):
        costs = {"creativeTwd": 23024, "smsTwd": 0.25, "billTwd": 620, "offerTwd": 300}
        params = (5000, 5000, 0.055, 0.1, 0.01, costs, 200, 42)
        first = simulation(*params)
        self.assertEqual(first, simulation(*params))
        self.assertLess(first["netP10"], first["netP90"])
