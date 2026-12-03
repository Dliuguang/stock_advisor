"""缠论模块单元测试（合成 K 线，不依赖网络）。"""
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from stock_advisor.chanlun import (  # noqa: E402
    Bi, Fractal, Zhongshu, build_bis, build_zhongshus, find_fractals,
    merge_inclusion, _is_divergence,
)
from stock_advisor.datasource import Bar  # noqa: E402


def bar(date: str, o: float, c: float, h: float, l: float) -> Bar:
    return Bar(date=date, open=o, close=c, high=h, low=l, volume=1000, amount=10000)


class TestInclusion(unittest.TestCase):
    def test_uptrend_inclusion_takes_high_high(self):
        bars = [
            bar("d1", 8, 9, 10, 8),
            bar("d2", 9, 11, 12, 9),      # 新高，方向向上
            bar("d3", 11, 10, 11.5, 9.5), # 被 d2 包含
        ]
        merged = merge_inclusion(bars)
        self.assertEqual(len(merged), 2)
        self.assertAlmostEqual(merged[-1].high, 12.0)   # 向上取高高
        self.assertAlmostEqual(merged[-1].low, 9.5)     # 向上取高低(取大)
        self.assertEqual(merged[-1].raw_end, 2)

    def test_downtrend_inclusion_takes_low_low(self):
        bars = [
            bar("d1", 20, 18, 20, 18),
            bar("d2", 18, 16, 17, 15),    # 新低，方向向下
            bar("d3", 16, 17, 16.5, 15.5),# 被 d2 包含
        ]
        merged = merge_inclusion(bars)
        self.assertEqual(len(merged), 2)
        self.assertAlmostEqual(merged[-1].high, 16.5)   # 向下取低高(取小)
        self.assertAlmostEqual(merged[-1].low, 15.0)    # 向下取低低


class TestFractalAndBi(unittest.TestCase):
    def _wave_bars(self) -> list[Bar]:
        # 构造平滑的上涨-下跌-上涨序列，每段 8 根，确保分型间距满足画笔要求
        closes = []
        for base, amp, phase in [(10, 4, 1), (14, -4, 1), (10, 5, 1)]:
            for i in range(8):
                closes.append(base + amp * (i / 7.0) if amp > 0
                              else base + amp * (i / 7.0))
        bars = []
        for i, c in enumerate(closes):
            bars.append(Bar(f"d{i}", c, c, c + 0.3, c - 0.3, 1000, 10000))
        return bars

    def test_fractals_alternate(self):
        merged = merge_inclusion(self._wave_bars())
        fractals = find_fractals(merged)
        kinds = [f.kind for f in fractals]
        self.assertIn(1, kinds)
        self.assertIn(-1, kinds)
        # 相邻分型类型交替
        for a, b in zip(kinds, kinds[1:]):
            self.assertNotEqual(a, b)

    def test_bis_alternate_and_spaced(self):
        merged = merge_inclusion(self._wave_bars())
        fractals = find_fractals(merged)
        bis, pending = build_bis(fractals)
        self.assertGreaterEqual(len(bis), 1)
        for prev, nxt in zip(bis, bis[1:]):
            self.assertEqual(prev.direction, -nxt.direction)
            self.assertGreaterEqual(nxt.start.idx, prev.end.idx)
            self.assertGreaterEqual(nxt.end.idx - nxt.start.idx, 4)

    def test_same_kind_fractal_replaced_by_extreme(self):
        f1 = Fractal(idx=0, kind=1, value=10, date="d1", raw_idx=0)
        f2 = Fractal(idx=3, kind=1, value=12, date="d3", raw_idx=3)  # 同类更高顶
        f3 = Fractal(idx=9, kind=-1, value=5, date="d9", raw_idx=9)
        bis, pending = build_bis([f1, f2, f3])
        self.assertEqual(len(bis), 1)                  # 只形成一笔（更高顶替换后向下）
        self.assertAlmostEqual(bis[0].high, 12.0)
        self.assertEqual(pending.kind, -1)

    def test_weaker_same_kind_fractal_ignored(self):
        f1 = Fractal(idx=0, kind=1, value=10, date="d1", raw_idx=0)
        f2 = Fractal(idx=3, kind=1, value=9, date="d3", raw_idx=3)   # 更弱顶，忽略
        f3 = Fractal(idx=9, kind=-1, value=5, date="d9", raw_idx=9)
        bis, pending = build_bis([f1, f2, f3])
        self.assertEqual(len(bis), 1)
        self.assertAlmostEqual(bis[0].high, 10.0)


class TestZhongshu(unittest.TestCase):
    def _bi(self, i: int, direction: int, lo: float, hi: float) -> Bi:
        s = Fractal(i * 6, 1 if direction == -1 else -1,
                    lo if direction == 1 else hi, "d", i * 6)
        e = Fractal(i * 6 + 5, 1 if direction == 1 else -1,
                    hi if direction == 1 else lo, "d", i * 6 + 5)
        return Bi(i, direction, s, e, hi, lo, i * 6, i * 6 + 5)

    def test_three_overlapping_bis_form_pivot(self):
        bis = [
            self._bi(0, 1, 10, 20),
            self._bi(1, -1, 12, 20),
            self._bi(2, 1, 12, 19),
        ]
        zss = build_zhongshus(bis)
        self.assertEqual(len(zss), 1)
        self.assertAlmostEqual(zss[0].zg, min(20, 20, 19))   # 19
        self.assertAlmostEqual(zss[0].zd, max(10, 12, 12))   # 12

    def test_no_overlap_no_pivot(self):
        bis = [
            self._bi(0, 1, 10, 20),
            self._bi(1, -1, 1, 10),
            self._bi(2, 1, 1, 9),
        ]
        self.assertEqual(build_zhongshus(bis), [])


class TestDivergence(unittest.TestCase):
    def test_price_new_low_but_macd_shrinks(self):
        s = Fractal(0, 1, 20, "d", 0)
        e1 = Fractal(5, -1, 10, "d", 5)
        e2_end = Fractal(11, -1, 8, "d", 11)
        prev = Bi(0, -1, s, e1, 20, 10, 0, 5, macd_area=-50)
        cur = Bi(1, -1, Fractal(5, 1, 15, "d", 5), e2_end, 15, 8, 5, 11,
                 macd_area=-30)
        self.assertTrue(_is_divergence(cur, prev))

    def test_no_divergence_when_macd_expands(self):
        s = Fractal(0, 1, 20, "d", 0)
        prev = Bi(0, -1, s, Fractal(5, -1, 10, "d", 5), 20, 10, 0, 5, -30)
        cur = Bi(1, -1, Fractal(5, 1, 15, "d", 5),
                 Fractal(11, -1, 8, "d", 11), 15, 8, 5, 11, -50)
        self.assertFalse(_is_divergence(cur, prev))


if __name__ == "__main__":
    unittest.main()
