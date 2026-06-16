"""quantiles.py — 分位数计算（P50/P90/P99），支持滑动窗口流式数据。"""
import logging
from typing import Optional

logger = logging.getLogger(__name__)

MIN_SAMPLES = 3  # 最小样本数要求


def compute_quantiles(data: list[float], qs: list[float] | None = None) -> dict:
    """计算分位数（P50/P90/P99）。

    使用线性插值法。对数据量不足、空数组、单值、常量值均做边界处理。

    Args:
        data: 输入浮点数列表
        qs: 分位数列表，默认 [0.5, 0.9, 0.99]

    Returns:
        {分位数值: 对应分位数值}，指标不足时该分位数为 None
    """
    if qs is None:
        qs = [0.5, 0.9, 0.99]

    if not data:
        return {q: None for q in qs}

    if len(data) < MIN_SAMPLES:
        logger.warning("样本数 %d < 最小要求 %d，分位数可能不稳定", len(data), MIN_SAMPLES)

    sorted_data = sorted(data)
    n = len(sorted_data)
    result = {}

    # 边界：单值 → 所有分位数等于该值
    if n == 1:
        for q in qs:
            result[q] = sorted_data[0]
        return result

    # 边界：常量值（所有值相同）→ 所有分位数等于该值
    if all(v == sorted_data[0] for v in sorted_data):
        for q in qs:
            result[q] = sorted_data[0]
        return result

    for q in qs:
        if q < 0 or q > 1:
            result[q] = None
            continue
        # 线性插值分位数
        idx = q * (n - 1)
        lo = int(idx)
        hi = lo + 1
        if hi >= n:
            result[q] = sorted_data[-1]
        else:
            frac = idx - lo
            result[q] = sorted_data[lo] * (1 - frac) + sorted_data[hi] * frac
    return result


class SlidingWindowQuantile:
    """滑动窗口分位数计算器（适合流式数据场景）。

    维护一个固定大小的窗口，新数据流入时淘汰最旧数据，支持实时分位数查询。

    Args:
        window_size: 窗口大小（样本数）
        qs: 要计算的分位数列表
    """

    def __init__(self, window_size: int = 1000, qs: list[float] | None = None):
        if window_size < 1:
            raise ValueError("window_size must be >= 1")
        self.window_size = window_size
        self.qs = qs if qs is not None else [0.5, 0.9, 0.99]
        self._buffer: list[float] = []

    def push(self, value: float) -> None:
        """向窗口推入一个新值。"""
        self._buffer.append(value)
        if len(self._buffer) > self.window_size:
            self._buffer.pop(0)

    def push_batch(self, values: list[float]) -> None:
        """批量推入多个值。"""
        for v in values:
            self.push(v)

    def get_quantiles(self) -> dict:
        """返回当前窗口的分位数。"""
        return compute_quantiles(self._buffer, self.qs)

    def __len__(self) -> int:
        return len(self._buffer)

    def clear(self) -> None:
        """清空窗口。"""
        self._buffer.clear()
