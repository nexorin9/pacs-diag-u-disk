"""单元测试 — baseline/manager.py."""
import os
import tempfile
from unittest.mock import patch

import pytest

# 动态导入，避免 quantiles/storage 未完成时单元测试无法运行
from src.baseline.manager import BaselineManager


class TestBaselineManager:
    """BaselineManager 单元测试套件."""

    @pytest.fixture
    def tmp_baseline_dir(self, tmp_path):
        """创建临时基线目录."""
        d = tmp_path / "baseline_data"
        d.mkdir()
        return str(d)

    @pytest.fixture
    def sample_metrics_history(self):
        """合成历史指标（用于 init_baseline）."""
        history = []
        for i in range(100):
            history.append({
                "read_iops": 1000.0 + i * 10,
                "write_iops": 500.0 + i * 5,
                "latency_ms": 5.0 + i * 0.1,
                "queue_length": 2.0 + i * 0.02,
                "cache_hit_ratio": 0.95 - i * 0.001,
                "concurrent_queue": 5 + i % 3,
                "active_connections": 10 + i % 5,
                "cpu_usage": 50.0 + i % 20,
                "memory_usage_percent": 60.0 + i % 15,
                "load1": 1.5 + i % 10 * 0.1,
            })
        return history

    # ---- init_baseline ----

    def test_init_baseline_creates_data(self, tmp_baseline_dir, sample_metrics_history):
        """验证 init_baseline 可正常计算分位数并保存."""
        bm = BaselineManager(baseline_dir=tmp_baseline_dir)
        result = bm.init_baseline(hostname="test-host", metrics_history=sample_metrics_history)

        assert isinstance(result, dict)
        assert "read_iops" in result
        # 验证分位数结构
        for field, qdata in result.items():
            assert 0.5 in qdata
            assert 0.9 in qdata
            assert 0.99 in qdata

    def test_init_baseline_empty_history_raises(self, tmp_baseline_dir):
        """空历史数据应抛出 ValueError."""
        bm = BaselineManager(baseline_dir=tmp_baseline_dir)
        with pytest.raises(ValueError):
            bm.init_baseline(hostname="test-host", metrics_history=[])

    # ---- compare ----

    def test_compare_no_baseline_returns_has_baseline_false(self, tmp_baseline_dir):
        """无基线时 compare 返回 has_baseline=False."""
        bm = BaselineManager(baseline_dir=tmp_baseline_dir)
        result = bm.compare(hostname="nonexistent-host", current_metrics={"read_iops": 1000})

        assert result["has_baseline"] is False
        assert result["summary"] == "首次运行，无历史基线可比"

    def test_compare_with_baseline_returns_deviations(self, tmp_baseline_dir, sample_metrics_history):
        """有基线时 compare 返回偏离比例."""
        bm = BaselineManager(baseline_dir=tmp_baseline_dir)
        bm.init_baseline(hostname="test-host", metrics_history=sample_metrics_history)

        # 当前指标：P90 附近
        current = {
            "read_iops": 1900.0,
            "write_iops": 600.0,
            "latency_ms": 14.0,
            "cache_hit_ratio": 0.88,
        }
        result = bm.compare(hostname="test-host", current_metrics=current)

        assert result["has_baseline"] is True
        assert "deviations" in result
        # read_iops 1900 相对基线 P90 应为正偏离（性能下降）
        assert "read_iops" in result["deviations"]
        assert result["deviations"]["read_iops"] > 0

    def test_compare_none_value_skipped(self, tmp_baseline_dir, sample_metrics_history):
        """当前指标中为 None 的字段不参与对比."""
        bm = BaselineManager(baseline_dir=tmp_baseline_dir)
        bm.init_baseline(hostname="test-host", metrics_history=sample_metrics_history)

        result = bm.compare(hostname="test-host", current_metrics={"read_iops": None})
        assert "read_iops" not in result["deviations"]

    # ---- get_or_init_baseline ----

    def test_get_or_init_baseline_returns_none_when_missing(self, tmp_baseline_dir):
        """未找到基线时返回 None."""
        bm = BaselineManager(baseline_dir=tmp_baseline_dir)
        result = bm.get_or_init_baseline(hostname="no-such-host")
        assert result is None

    def test_get_or_init_baseline_returns_data_when_exists(self, tmp_baseline_dir, sample_metrics_history):
        """基线存在时返回数据."""
        bm = BaselineManager(baseline_dir=tmp_baseline_dir)
        bm.init_baseline(hostname="test-host", metrics_history=sample_metrics_history)
        result = bm.get_or_init_baseline(hostname="test-host")
        assert result is not None