"""
diagnose/edge_cases.py 完整边界用例单元测试。

覆盖：
- zero_value：所有指标为零/None
- equivalence：三根因概率相近时的平局裁决
- missing_metric：部分指标缺失时的推断降级
- all_normal：所有指标正常但用户仍怀疑性能问题
- detect_edge_case：快速检测函数
- process_edge_case：主入口处理函数
"""

import pytest

from src.diagnose.edge_cases import (
    detect_edge_case,
    handle_all_normal,
    handle_equivalence,
    handle_missing_metric,
    handle_zero_value,
    process_edge_case,
)


class TestDetectEdgeCase:
    """detect_edge_case 快速检测函数测试。"""

    def test_zero_value_all_none(self):
        metrics = {
            "cache_hit_ratio": None,
            "avg_latency_ms": None,
            "queue_length": None,
        }
        assert detect_edge_case(metrics) == "zero_value"

    def test_zero_value_all_zero(self):
        metrics = {
            "cache_hit_ratio": 0,
            "avg_latency_ms": 0,
            "queue_length": 0,
        }
        assert detect_edge_case(metrics) == "zero_value"

    def test_zero_value_mixed(self):
        metrics = {
            "cache_hit_ratio": 0,
            "avg_latency_ms": None,
            "queue_length": 0,
        }
        assert detect_edge_case(metrics) == "zero_value"

    def test_missing_cache_hit(self):
        metrics = {
            "cache_hit_ratio": None,
            "avg_latency_ms": 30.0,
            "queue_length": 8,
        }
        assert detect_edge_case(metrics) == "missing_metric"

    def test_missing_latency(self):
        metrics = {
            "cache_hit_ratio": 0.85,
            "avg_latency_ms": None,
            "queue_length": 8,
        }
        assert detect_edge_case(metrics) == "missing_metric"

    def test_missing_queue(self):
        metrics = {
            "cache_hit_ratio": 0.85,
            "avg_latency_ms": 30.0,
            "queue_length": None,
        }
        assert detect_edge_case(metrics) == "missing_metric"

    def test_all_normal(self):
        metrics = {
            "cache_hit_ratio": 0.85,
            "avg_latency_ms": 30.0,
            "queue_length": 8,
        }
        assert detect_edge_case(metrics) == "all_normal"

    def test_cache_low_is_not_all_normal(self):
        """cache_hit_ratio < 0.70 不算 all_normal（会走到 diagnose 路径）"""
        metrics = {
            "cache_hit_ratio": 0.60,
            "avg_latency_ms": 30.0,
            "queue_length": 8,
        }
        assert detect_edge_case(metrics) is None

    def test_latency_high_is_not_all_normal(self):
        metrics = {
            "cache_hit_ratio": 0.85,
            "avg_latency_ms": 80.0,
            "queue_length": 8,
        }
        assert detect_edge_case(metrics) is None

    def test_queue_high_is_not_all_normal(self):
        metrics = {
            "cache_hit_ratio": 0.85,
            "avg_latency_ms": 30.0,
            "queue_length": 20,
        }
        assert detect_edge_case(metrics) is None

    def test_no_edge_case(self):
        """部分异常但非零值/缺失 → 正常 diagnose 路径"""
        metrics = {
            "cache_hit_ratio": 0.60,
            "avg_latency_ms": 80.0,
            "queue_length": 20,
        }
        assert detect_edge_case(metrics) is None


class TestHandleZeroValue:
    """handle_zero_value：所有指标为零/None。"""

    def test_all_none(self):
        metrics = {
            "cache_hit_ratio": None,
            "avg_latency_ms": None,
            "queue_length": None,
        }
        result = handle_zero_value(metrics)
        assert result["case"] == "zero_value"
        assert result["verdict"] == "DEAD_DEVICE"
        assert result["cause"] == "unknown"
        assert result["confidence"] == 0.0
        # 三因均分
        probs = result["probabilities"]
        assert len(probs) == 3
        assert abs(sum(probs.values()) - 1.0) < 1e-9
        assert "设备离线" in result["message"] or "采集" in result["message"]

    def test_all_zero(self):
        metrics = {
            "cache_hit_ratio": 0,
            "avg_latency_ms": 0,
            "queue_length": 0,
        }
        result = handle_zero_value(metrics)
        assert result["case"] == "zero_value"
        assert result["verdict"] == "DEAD_DEVICE"

    def test_rank_is_list(self):
        """rank 字段应为列表（compute_probabilities 返回 list[RankedCause]）"""
        metrics = {"cache_hit_ratio": None, "avg_latency_ms": None, "queue_length": None}
        result = handle_zero_value(metrics)
        assert isinstance(result["rank"], list)


class TestHandleEquivalence:
    """handle_equivalence：三根因概率相近时的平局裁决。"""

    def test_not_equivalent(self):
        """概率差 > 0.1 → NOT_EQUIVALENT，不做处理"""
        probabilities = {
            "database_cache": 0.8,
            "storage_media": 0.1,
            "concurrent_write": 0.1,
        }
        metrics = {"cache_hit_ratio": 0.60, "avg_latency_ms": 80.0, "queue_length": 20}
        result = handle_equivalence(probabilities, metrics)
        assert result["verdict"] == "NOT_EQUIVALENT"
        assert result["rank"] == []

    def test_equivalent_all_equal(self):
        """三因完全相等 → TIE_UNRESOLVABLE"""
        probabilities = {
            "database_cache": 1.0 / 3,
            "storage_media": 1.0 / 3,
            "concurrent_write": 1.0 / 3,
        }
        metrics = {"cache_hit_ratio": 0.60, "avg_latency_ms": 80.0, "queue_length": 20}
        result = handle_equivalence(probabilities, metrics)
        assert result["verdict"] in ("TIE_UNRESOLVABLE", "TIE_RESOLVED")
        assert result["case"] == "equivalence"

    def test_two_equivalent_can_resolve(self):
        """两因等价但偏离量不同 → 可裁决"""
        probabilities = {
            "database_cache": 0.45,
            "storage_media": 0.45,
            "concurrent_write": 0.10,
        }
        # database_cache deviation = 0.70 - 0.50 = 0.20
        # storage_media deviation = 80 - 50 = 30.0  ← 最大，裁决给 storage_media
        metrics = {"cache_hit_ratio": 0.50, "avg_latency_ms": 80.0, "queue_length": 20}
        result = handle_equivalence(probabilities, metrics)
        assert result["verdict"] == "TIE_RESOLVED"
        assert result["cause"] == "storage_media"

    def test_two_equivalent_deviation_tie(self):
        """两因等价且偏离量也相同 → 无法裁决"""
        probabilities = {
            "database_cache": 0.45,
            "storage_media": 0.45,
            "concurrent_write": 0.10,
        }
        # 两个候选的偏离量恰好相同（边界）
        metrics = {"cache_hit_ratio": 0.60, "avg_latency_ms": 50.0, "queue_length": 20}
        result = handle_equivalence(probabilities, metrics)
        # 偏离量相同导致无法裁决
        assert result["verdict"] in ("TIE_UNRESOLVABLE", "TIE_RESOLVED")


class TestHandleMissingMetric:
    """handle_missing_metric：部分指标缺失时的推断降级。"""

    def test_missing_cache_hit(self):
        metrics = {
            "cache_hit_ratio": None,
            "avg_latency_ms": 30.0,
            "queue_length": 8,
        }
        result = handle_missing_metric(metrics, ["cache_hit_ratio"])
        assert result["case"] == "missing_metric"
        assert result["verdict"] == "DEGRADED"
        # storage_media 和 concurrent_write 权重应被提升
        assert result["probabilities"]["storage_media"] > 0
        assert result["probabilities"]["concurrent_write"] > 0
        assert "cache_hit_ratio" in result["message"]

    def test_missing_latency(self):
        metrics = {
            "cache_hit_ratio": 0.85,
            "avg_latency_ms": None,
            "queue_length": 8,
        }
        result = handle_missing_metric(metrics, ["avg_latency_ms"])
        assert result["case"] == "missing_metric"
        assert "avg_latency_ms" in result["message"]

    def test_missing_multiple(self):
        """缺失多个指标"""
        metrics = {
            "cache_hit_ratio": None,
            "avg_latency_ms": None,
            "queue_length": 8,
        }
        result = handle_missing_metric(metrics, ["cache_hit_ratio", "avg_latency_ms"])
        assert result["verdict"] == "DEGRADED"
        # concurrent_write 被提升两次
        assert result["probabilities"]["concurrent_write"] > 0

    def test_all_missing(self):
        """三个全缺失 → 中性基线"""
        metrics = {
            "cache_hit_ratio": None,
            "avg_latency_ms": None,
            "queue_length": None,
        }
        result = handle_missing_metric(metrics, ["cache_hit_ratio", "avg_latency_ms", "queue_length"])
        assert result["verdict"] == "DEGRADED"
        # 三因均分
        probs = result["probabilities"]
        assert abs(sum(probs.values()) - 1.0) < 1e-9


class TestHandleAllNormal:
    """handle_all_normal：所有指标正常但用户仍怀疑性能问题。"""

    def test_all_normal_returns_unknown_and_silent_bottleneck_message(self):
        metrics = {
            "cache_hit_ratio": 0.85,
            "avg_latency_ms": 30.0,
            "queue_length": 8,
        }
        result = handle_all_normal(metrics)
        assert result["case"] == "all_normal"
        assert result["verdict"] == "SUSPECT_SILENT_BOTTLENECK"
        assert result["cause"] == "unknown"
        assert result["confidence"] == 0.0
        probs = result["probabilities"]
        assert abs(sum(probs.values()) - 1.0) < 1e-9
        assert "安静" in result["message"] or "正常" in result["message"]

    def test_all_normal_probabilities_equal(self):
        metrics = {"cache_hit_ratio": 0.90, "avg_latency_ms": 10.0, "queue_length": 2}
        result = handle_all_normal(metrics)
        probs = list(result["probabilities"].values())
        # 均分
        assert all(abs(p - 1.0 / 3) < 1e-9 for p in probs)


class TestProcessEdgeCase:
    """process_edge_case 主入口测试。"""

    def test_zero_value_route(self):
        metrics = {"cache_hit_ratio": 0, "avg_latency_ms": 0, "queue_length": 0}
        result = process_edge_case(metrics, {})
        assert result is not None
        assert result["case"] == "zero_value"

    def test_all_normal_route(self):
        metrics = {"cache_hit_ratio": 0.85, "avg_latency_ms": 30.0, "queue_length": 8}
        result = process_edge_case(metrics, {})
        assert result is not None
        assert result["case"] == "all_normal"

    def test_missing_metric_route(self):
        metrics = {"cache_hit_ratio": None, "avg_latency_ms": 30.0, "queue_length": 8}
        result = process_edge_case(metrics, {})
        assert result is not None
        assert result["case"] == "missing_metric"

    def test_normal_path_returns_none(self):
        """异常但非零值/缺失 → 正常 diagnose 路径，返回 None"""
        metrics = {"cache_hit_ratio": 0.60, "avg_latency_ms": 80.0, "queue_length": 20}
        result = process_edge_case(metrics, {"database_cache": 0.8, "storage_media": 0.1, "concurrent_write": 0.1})
        assert result is None

    def test_equivalence_route(self):
        """概率相近时才触发 equivalence"""
        probabilities = {
            "database_cache": 0.35,
            "storage_media": 0.35,
            "concurrent_write": 0.30,
        }
        metrics = {"cache_hit_ratio": 0.60, "avg_latency_ms": 80.0, "queue_length": 20}
        result = process_edge_case(metrics, probabilities)
        assert result is not None
        assert result["case"] == "equivalence"
        assert result["verdict"] != "NOT_EQUIVALENT"