"""技术指标单元测试。"""
import unittest
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from stock_advisor import indicators as ind  # noqa: E402


class TestIndicators(unittest.TestCase):
    def test_sma(self):
        v = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
        out = ind.sma(v, 3)
        self.assertTrue(np.isnan(out[:2]).all())
        self.assertAlmostEqual(out[2], 2.0)
        self.assertAlmostEqual(out[4], 4.0)

    def test_ema_seed_is_sma(self):
        v = np.arange(1, 21, dtype=float)
        out = ind.ema(v, 5)
        self.assertAlmostEqual(out[4], v[:5].mean())
        self.assertTrue(np.all(np.diff(out[4:]) > 0))

    def test_macd_monotonic_uptrend_positive(self):
        v = np.linspace(10, 50, 100)
        dif, dea, hist = ind.macd(v)
        self.assertFalse(np.isnan(dif[-1]))
        self.assertGreater(dif[-1], 0)          # 强趋势 DIF 在零轴上
        self.assertEqual(len(dif), len(v))

    def test_rsi_all_up_is_100(self):
        v = np.arange(1, 30, dtype=float)
        out = ind.rsi(v, 14)
        self.assertAlmostEqual(out[-1], 100.0)

    def test_cross_detection(self):
        fast = np.array([1, 1, 2, 2, 1, 1], dtype=float)
        slow = np.array([2, 2, 1, 1, 2, 2], dtype=float)
        sig = ind.cross(fast, slow)
        self.assertEqual(sig[2], 1)    # 金叉
        self.assertEqual(sig[4], -1)   # 死叉


if __name__ == "__main__":
    unittest.main()
