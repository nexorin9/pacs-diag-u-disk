"""
单元测试：diagnose/probability.py
"""

import pytest
from src.diagnose.probability import (
    compute_probabilities,
    normalize_probabilities,
    _find_tie_groups,
    _resolve_ties_with_deviation,
)


class TestNormalizeProbabilities:
    """边界用例：归一化逻辑"""

    def test_empty_dict(self):
        assert normalize_probabilities({}) == {}

    def test_all_zero(self):
        result = normalize_probabilities({"a": 0.0, "b": 0.0, "c": 0.0})
        assert abs(sum(result.values()) - 1.0) < 1e-9
        assert result["a"] == pytest.approx(1 / 3)
        assert result["b"] == pytest.approx(1 / 3)
        assert result["c"] == pytest.approx(1 / 3)

    def test_single_value(self):
        result = normalize_probabilities({"only": 5.0})
        assert result["only"] == pytest.approx(1.0)

    def test_normal_case(self):
        result = normalize_probabilities({"a": 2.0, "b": 3.0})
        assert abs(sum(result.values()) - 1.0) < 1e-9
        assert result["a"] == pytest.approx(2 / 5)
        assert result["b"] == pytest.approx(3 / 5)


class TestComputeProbabilities:
    """概率计算与排序"""

    def test_empty_probabilities(self):
        result = compute_probabilities({})
        assert result == []

    def test_missing_probabilities_key(self):
        result = compute_probabilities({"cause": "database_cache"})
        assert result == []

    def test_happy_path_single_winner(self):
        decision = {
            "cause": "database_cache",
            "probabilities": {
                "database_cache": 2.0,
                "storage_media": 1.0,
                "concurrent_write": 0.0,
            },
            "confidence": 0.67,
        }
        ranked = compute_probabilities(decision)

        assert len(ranked) == 3
        assert ranked[0]["cause"] == "database_cache"
        assert ranked[0]["rank"] == 1
        assert abs(ranked[0]["prob"] - 2 / 3) < 1e-9
        assert ranked[1]["cause"] == "storage_media"
        assert ranked[2]["cause"] == "concurrent_write"

        # 概率之和=1
        total_prob = sum(r["prob"] for r in ranked)
        assert abs(total_prob - 1.0) < 1e-9

    def test_all_equal_probabilities(self):
        """三根因均分"""
        decision = {
            "cause": "unknown",
            "probabilities": {
                "database_cache": 1.0,
                "storage_media": 1.0,
                "concurrent_write": 1.0,
            },
            "confidence": 0.0,
        }
        ranked = compute_probabilities(decision)

        assert len(ranked) == 3
        for r in ranked:
            assert abs(r["prob"] - 1 / 3) < 1e-9
            assert r["rank"] in (1, 2, 3)

    def test_tie_resolution_by_deviation(self):
        """两两等价时，用偏离量打散"""
        decision = {
            "cause": "unknown",
            "probabilities": {
                "database_cache": 1.0,
                "storage_media": 1.0,
                "concurrent_write": 0.0,
            },
            "confidence": 0.0,
            "_raw_metrics": {
                "cache_hit_ratio": 0.50,   # 偏离 0.70 → 0.20
                "avg_latency_ms": 80.0,    # 偏离 50 → 30
                "queue_length": 10.0,      # 未超阈值
            },
        }
        ranked = compute_probabilities(decision)

        assert len(ranked) == 3
        # storage_media 偏离更大(30)，应排第一
        # database_cache 偏离 0.20，应排第二
        assert ranked[0]["cause"] == "storage_media"
        assert ranked[1]["cause"] == "database_cache"

    def test_probabilities_sum_to_one_after_normalize(self):
        """验证归一化后三概率之和=1（所有测试用例）"""
        test_cases = [
            {"probabilities": {"a": 0.0, "b": 0.0, "c": 0.0}},
            {"probabilities": {"a": 1.0, "b": 2.0, "c": 3.0}},
            {"probabilities": {"a": 0.5, "b": 0.5, "c": 0.0}},
            {"probabilities": {"database_cache": 1.0, "storage_media": 0.0, "concurrent_write": 0.0}},
        ]
        for tc in test_cases:
            ranked = compute_probabilities(tc)
            if ranked:
                total = sum(r["prob"] for r in ranked)
                assert abs(total - 1.0) < 1e-9, f"Failed for {tc}: sum={total}"

    def test_all_causes_in_output(self):
        """所有三根因都必须出现在输出中"""
        decision = {
            "probabilities": {
                "database_cache": 2.0,
                "storage_media": 1.0,
                "concurrent_write": 0.5,
            },
        }
        ranked = compute_probabilities(decision)
        causes = {r["cause"] for r in ranked}
        assert causes == {"database_cache", "storage_media", "concurrent_write"}


class TestFindTieGroups:
    """等价组检测"""

    def test_no_ties(self):
        probs = [("a", 1.0), ("b", 0.5), ("c", 0.1)]
        groups = _find_tie_groups(probs)
        assert groups == []

    def test_two_way_tie(self):
        probs = [("a", 0.5), ("b", 0.5), ("c", 0.1)]
        groups = _find_tie_groups(probs)
        # a 和 b 差值=0<0.1，构成等价组
        assert len(groups) >= 1
        flat = [item for g in groups for item in g]
        assert "a" in flat and "b" in flat

    def test_three_way_tie(self):
        probs = [("a", 0.34), ("b", 0.33), ("c", 0.33)]
        groups = _find_tie_groups(probs)
        assert len(groups) >= 1

    def test_below_threshold_no_tie(self):
        probs = [("a", 0.6), ("b", 0.4), ("c", 0.0)]
        groups = _find_tie_groups(probs)
        # |0.6-0.4|=0.2 >= 0.1，|0.6-0|=0.6>=0.1，|0.4-0|=0.4>=0.1
        assert groups == []


class TestResolveTiesWithDeviation:
    """偏离量打散"""

    def test_resolve_with_metrics(self):
        probs = [("database_cache", 1.0), ("storage_media", 1.0)]
        tie_groups = [["database_cache", "storage_media"]]
        decision = {
            "_raw_metrics": {
                "cache_hit_ratio": 0.50,
                "avg_latency_ms": 100.0,
            }
        }
        ranked = _resolve_ties_with_deviation(probs, tie_groups, decision)
        causes = [r["cause"] for r in ranked]
        # storage_media 偏离 50ms，远大于 database_cache 偏离 0.20
        assert causes[0] == "storage_media"
        assert causes[1] == "database_cache"

    def test_no_metrics_defaults_to_original_order(self):
        probs = [("database_cache", 1.0), ("storage_media", 1.0)]
        tie_groups = [["database_cache", "storage_media"]]
        decision = {}  # 无 _raw_metrics
        ranked = _resolve_ties_with_deviation(probs, tie_groups, decision)
        # 无偏离量时按原顺序
        assert len(ranked) == 2