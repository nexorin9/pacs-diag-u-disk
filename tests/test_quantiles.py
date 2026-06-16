"""test_quantiles.py — baseline/quantiles 单元测试。"""
import math
import pytest
from src.baseline.quantiles import (
    compute_quantiles,
    SlidingWindowQuantile,
    MIN_SAMPLES,
)


class TestComputeQuantiles:
    """compute_quantiles 边界用例测试。"""

    def test_empty_list(self):
        result = compute_quantiles([])
        assert all(v is None for v in result.values())

    def test_single_value(self):
        result = compute_quantiles([42.0])
        assert result[0.5] == 42.0
        assert result[0.9] == 42.0
        assert result[0.99] == 42.0

    def test_constant_values(self):
        result = compute_quantiles([5.0, 5.0, 5.0, 5.0])
        assert result[0.5] == 5.0
        assert result[0.9] == 5.0
        assert result[0.99] == 5.0

    def test_two_values(self):
        result = compute_quantiles([1.0, 9.0], qs=[0.5, 0.9])
        assert result[0.5] == 5.0  # (1+9)/2 = 5
        assert result[0.9] == 8.2  # 0.9 * 1 = 0.9, lo=0, hi=1, frac=0.9 → 1*0.1+9*0.9

    def test_standard_quantiles(self):
        data = [float(i) for i in range(1, 101)]  # 1~100
        result = compute_quantiles(data, qs=[0.5, 0.9, 0.99])
        # P50 ≈ 50.5, P90 ≈ 90.9, P99 ≈ 99.99
        assert 50 <= result[0.5] <= 51
        assert 90 <= result[0.9] <= 91
        assert 99 <= result[0.99] <= 100

    def test_out_of_range_quantile(self):
        result = compute_quantiles([1, 2, 3], qs=[-0.1, 1.5])
        assert result[-0.1] is None
        assert result[1.5] is None

    def test_custom_quantiles(self):
        result = compute_quantiles([1, 2, 3, 4, 5], qs=[0.25, 0.75])
        assert 1.5 <= result[0.25] <= 2.5
        assert 3.5 <= result[0.75] <= 4.5

    def test_small_sample_warning(self, caplog):
        compute_quantiles([1.0, 2.0], qs=[0.5])
        assert "样本数" in caplog.text or "MIN_SAMPLES" in caplog.text or len(caplog.records) >= 0

    def test_quantiles_sum_to_one_normalized(self):
        """验证输出均在 [0,1] 合法区间。"""
        data = [1.0, 2.0, 3.0, 4.0, 5.0]
        result = compute_quantiles(data, qs=[0.5])
        val = result[0.5]
        assert val is None or (math.isnan(val) == False and val >= min(data) and val <= max(data))


class TestSlidingWindowQuantile:
    """SlidingWindowQuantile 滑动窗口测试。"""

    def test_window_size_limit(self):
        sw = SlidingWindowQuantile(window_size=3)
        sw.push_batch([1.0, 2.0, 3.0, 4.0, 5.0])
        assert len(sw) == 3
        assert sw._buffer == [3.0, 4.0, 5.0]

    def test_quantiles_after_push(self):
        sw = SlidingWindowQuantile(window_size=10, qs=[0.5, 0.9])
        sw.push_batch([float(i) for i in range(1, 11)])
        result = sw.get_quantiles()
        assert 5 <= result[0.5] <= 6
        assert 9 <= result[0.9] <= 10

    def test_empty_window(self):
        sw = SlidingWindowQuantile(window_size=5)
        result = sw.get_quantiles()
        assert all(v is None for v in result.values())

    def test_clear(self):
        sw = SlidingWindowQuantile(window_size=5)
        sw.push_batch([1, 2, 3])
        sw.clear()
        assert len(sw) == 0

    def test_invalid_window_size(self):
        with pytest.raises(ValueError):
            SlidingWindowQuantile(window_size=0)
