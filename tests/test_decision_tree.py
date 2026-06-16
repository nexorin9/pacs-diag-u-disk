"""
diagnose/decision_tree.py 单元测试
覆盖：所有根因路径、边界用例（缺失指标、等价、全部正常）
"""

import pytest
import json
import sys, os
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from diagnose.decision_tree import DecisionTree


class TestDecisionTree:
    """Happy-path 测试：三指标各触发一个根因"""

    def test_database_cache_cause(self):
        dt = DecisionTree()
        result = dt.evaluate({
            "cache_hit_ratio": 0.50,   # < 0.70 → database_cache
            "avg_latency_ms":  20.0,
            "queue_length":    5,
        })
        assert result["cause"] == "database_cache"
        assert result["probabilities"]["database_cache"] > 0.5
        assert "CACHE_LOW" in result["flags"]
        assert result["missing_metrics"] == []

    def test_storage_media_cause(self):
        dt = DecisionTree()
        result = dt.evaluate({
            "cache_hit_ratio": 0.85,   # 正常
            "avg_latency_ms":  80.0,   # > 50ms → storage_media
            "queue_length":    5,
        })
        assert result["cause"] == "storage_media"
        assert result["probabilities"]["storage_media"] > 0.5
        assert "LATENCY_HIGH" in result["flags"]

    def test_concurrent_write_cause(self):
        dt = DecisionTree()
        result = dt.evaluate({
            "cache_hit_ratio": 0.85,
            "avg_latency_ms":  20.0,
            "queue_length":    32,     # > 16 → concurrent_write
        })
        assert result["cause"] == "concurrent_write"
        assert result["probabilities"]["concurrent_write"] > 0.5
        assert "QUEUE_HIGH" in result["flags"]

    def test_all_three_anomalous(self):
        """三个指标均异常，最高权重根因"""
        dt = DecisionTree()
        result = dt.evaluate({
            "cache_hit_ratio": 0.50,
            "avg_latency_ms":  80.0,
            "queue_length":    32,
        })
        # 三项均触发，得分各为1，归一化各1/3，confidence=1/3
        probs = result["probabilities"]
        assert abs(probs["database_cache"] - 1/3) < 1e-9
        assert abs(probs["storage_media"] - 1/3) < 1e-9
        assert abs(probs["concurrent_write"] - 1/3) < 1e-9
        assert result["confidence"] == pytest.approx(1/3)

    def test_all_normal(self):
        """所有指标正常 → unknown, 三因均分, confidence=0"""
        dt = DecisionTree()
        result = dt.evaluate({
            "cache_hit_ratio": 0.90,
            "avg_latency_ms":  10.0,
            "queue_length":    4,
        })
        assert result["cause"] == "unknown"
        assert result["confidence"] == 0.0
        probs = result["probabilities"]
        assert all(abs(v - 1/3) < 1e-9 for v in probs.values())


class TestEdgeCases:
    """边界与异常用例"""

    def test_missing_cache_hit_ratio(self):
        """缺失 cache_hit_ratio → 降级推断，提升其余两因权重"""
        dt = DecisionTree()
        result = dt.evaluate({
            "cache_hit_ratio": None,
            "avg_latency_ms":  80.0,
            "queue_length":    32,
        })
        assert "cache_hit_ratio" in result["missing_metrics"]
        # storage_media 和 concurrent_write 各得 1 分 + 0.5 降级补偿
        assert result["probabilities"]["storage_media"] > result["probabilities"]["database_cache"]

    def test_missing_latency(self):
        """缺失 avg_latency_ms → 降级推断"""
        dt = DecisionTree()
        result = dt.evaluate({
            "cache_hit_ratio": 0.50,
            "avg_latency_ms":  None,
            "queue_length":    32,
        })
        assert "avg_latency_ms" in result["missing_metrics"]
        # database_cache 和 concurrent_write 各得 1 分 + 0.5 降级补偿
        assert result["probabilities"]["concurrent_write"] > result["probabilities"]["storage_media"]

    def test_missing_queue(self):
        dt = DecisionTree()
        result = dt.evaluate({
            "cache_hit_ratio": 0.50,
            "avg_latency_ms":  80.0,
            "queue_length":    None,
        })
        assert "queue_length" in result["missing_metrics"]
        assert result["probabilities"]["database_cache"] > result["probabilities"]["concurrent_write"]

    def test_all_metrics_missing(self):
        """全缺 → 中性基线，三因均分"""
        dt = DecisionTree()
        result = dt.evaluate({
            "cache_hit_ratio": None,
            "avg_latency_ms":  None,
            "queue_length":    None,
        })
        probs = result["probabilities"]
        assert all(abs(v - 1/3) < 1e-9 for v in probs.values())
        assert result["cause"] == "unknown"
        assert result["confidence"] == 0.0

    def test_zero_values(self):
        """零值 → 视为设备离线 / 采集失败，走降级路径"""
        dt = DecisionTree()
        result = dt.evaluate({
            "cache_hit_ratio": 0.0,
            "avg_latency_ms":  0.0,
            "queue_length":    0,
        })
        # cache_hit=0 触发 CACHE_LOW；其余正常
        assert "CACHE_LOW" in result["flags"]
        assert result["cause"] == "database_cache"
        assert result["probabilities"]["database_cache"] > 0.5

    def test_equivalence_detected(self):
        """两两概率差<0.1 → 等价标记"""
        dt = DecisionTree()
        # 两指标同时触发，得分 1:1 → 归一化 0.5:0.5
        result = dt.evaluate({
            "cache_hit_ratio": 0.50,   # → database_cache
            "avg_latency_ms":  80.0,   # → storage_media
            "queue_length":    4,
        })
        # database_cache=1, storage_media=1, concurrent_write=0
        # → 0.5, 0.5, 0 → 差=0 < 0.1，等价对存在
        equiv = [e for e in result["audit"] if e.get("step") == "equivalence_check"]
        assert len(equiv) == 1

    def test_audit_trail_not_empty(self):
        """审计日志非空，可追溯推理路径"""
        dt = DecisionTree()
        result = dt.evaluate({
            "cache_hit_ratio": 0.50,
            "avg_latency_ms":  80.0,
            "queue_length":    5,
        })
        steps = [e["step"] for e in result["audit"]]
        assert "cache_hit_ratio" in steps
        assert "avg_latency_ms" in steps
        assert "queue_length" in steps
        assert "normalize" in steps


class TestThresholdOverride:
    """自定义阈值"""

    def test_custom_thresholds(self):
        dt = DecisionTree(cache_low_thresh=0.90, latency_high_thresh=10.0, queue_high_thresh=5)
        result = dt.evaluate({
            "cache_hit_ratio": 0.85,   # < 0.90 → database_cache
            "avg_latency_ms":  15.0,   # > 10   → storage_media
            "queue_length":    10,     # > 5    → concurrent_write
        })
        # storage_media and concurrent_write both have deviation=5.0 (tied) → unknown
        # cache has tiny deviation 0.05, not a winner
        assert result["cause"] in ("storage_media", "concurrent_write", "unknown")
        assert len(result["flags"]) == 3


class TestPersistAuditLog:
    """审计日志持久化（U盘场景）"""

    def test_persist_audit_log_creates_file(self, tmp_path):
        dt = DecisionTree()
        dt.evaluate({
            "cache_hit_ratio": 0.50,
            "avg_latency_ms":  80.0,
            "queue_length":    5,
        })
        log_path = dt.persist_audit_log("run_20260616_101441", "pacs-server", logs_dir=str(tmp_path))
        assert log_path != ""
        assert Path(log_path).exists()
        # JSON Lines 格式：每行一条
        lines = Path(log_path).read_text(encoding="utf-8").splitlines()
        assert len(lines) == len(dt._audit)
        for line in lines:
            entry = json.loads(line)
            assert "step" in entry

    def test_persist_empty_audit_skips_write(self, tmp_path):
        dt = DecisionTree()
        # 未调用 evaluate，audit 为空
        result = dt.persist_audit_log("run_20260616_101441", "pacs-server", logs_dir=str(tmp_path))
        assert result == ""

    def test_persist_audit_log_appendable(self, tmp_path):
        """同一日志文件可追加（模拟多次诊断）"""
        dt = DecisionTree()
        dt.evaluate({"cache_hit_ratio": 0.50, "avg_latency_ms": 20.0, "queue_length": 5})
        dt.persist_audit_log("run_20260616_101441", "pacs-server", logs_dir=str(tmp_path))
        dt.evaluate({"cache_hit_ratio": 0.90, "avg_latency_ms": 80.0, "queue_length": 5})
        dt.persist_audit_log("run_20260616_101441", "pacs-server", logs_dir=str(tmp_path))
        log_path = tmp_path / "diagnose_run_20260616_101441_pacs-server.jsonl"
        lines = log_path.read_text(encoding="utf-8").splitlines()
        # 两次 evaluate，各产生若干 audit 条目
        assert len(lines) > 0

    def test_audit_traceable_three_metrics_to_decision(self, tmp_path):
        """验证日志可追溯：三指标 → 决策 → 概率 → 最终根因"""
        dt = DecisionTree()
        dt.evaluate({
            "cache_hit_ratio": 0.50,   # → CACHE_LOW → database_cache
            "avg_latency_ms":  20.0,   # NORMAL
            "queue_length":    5,      # NORMAL
        })
        log_path = dt.persist_audit_log("run_20260616_101441", "pacs-server", logs_dir=str(tmp_path))
        lines = [json.loads(l) for l in Path(log_path).read_text(encoding="utf-8").splitlines()]
        steps = {e["step"] for e in lines}
        assert "cache_hit_ratio" in steps
        assert "avg_latency_ms" in steps
        assert "queue_length" in steps
        assert "normalize" in steps
        # 最终根因应在 normalize 条目中
        norm_entry = next(e for e in lines if e["step"] == "normalize")
        assert "primary_cause" in norm_entry
        assert norm_entry["primary_cause"] == "database_cache"


class TestResetAudit:
    """审计重置"""

    def test_reset_between_calls(self):
        dt = DecisionTree()
        r1 = dt.evaluate({"cache_hit_ratio": 0.50, "avg_latency_ms": 20.0, "queue_length": 5})
        assert len(r1["audit"]) > 0
        r2 = dt.evaluate({"cache_hit_ratio": 0.90, "avg_latency_ms": 80.0, "queue_length": 5})
        # r2 不应包含 r1 的步骤
        cache_steps = [e for e in r2["audit"] if e.get("step") == "cache_hit_ratio"]
        assert len(cache_steps) == 1
        assert cache_steps[0]["verdict"] == "NORMAL"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])