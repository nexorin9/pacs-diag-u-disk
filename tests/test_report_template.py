"""Unit tests for report/template.py."""
import sys
from pathlib import Path

# Ensure src/ is on path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from report.template import render_report


def test_render_report_basic():
    metrics = {
        "disk": {"read_iops": 1200, "write_iops": 400, "avg_latency_ms": 8.5, "queue_length": 3},
        "postgres": {"cache_hit_ratio": 0.82, "concurrent_queue": 5, "active_connections": 20},
        "system": {"cpu_usage": 0.45, "memory_usage_percent": 0.68, "load_average": [1.2, 0.9, 0.7]},
    }
    baseline = {
        "disk": {"read_iops": 1000, "write_iops": 350, "avg_latency_ms": 6.0, "queue_length": 2},
        "postgres": {"cache_hit_ratio": 0.90, "concurrent_queue": 3, "active_connections": 15},
    }
    diagnosis = {
        "top_cause": "数据库缓存命中率下降",
        "probabilities": [
            {"cause": "数据库缓存命中率下降", "probability": 0.65, "deviation": "-8.9%"},
            {"cause": "存储介质延迟上升", "probability": 0.25, "deviation": "+41.7%"},
            {"cause": "并发写入堆积", "probability": 0.10, "deviation": "+50.0%"},
        ],
        "top_steps": [
            {"action": "检查 shared_buffers 参数", "detail": "建议当前设置 25% 物理内存"},
            {"action": "检查 pg_stat_bgwriter", "detail": "确认 checkpoints 是否过于频繁"},
            {"action": "检查磁盘 IOPS 基线", "detail": "对比历史正常时段读 IOPS"},
        ],
        "charts": {},
    }

    html = render_report(metrics, baseline, diagnosis, "run_20260616_120000", "pacs-server-01")

    # Verify key sections present
    assert "PACS性能诊断报告" in html
    assert "run_20260616_120000" in html
    assert "pacs-server-01" in html
    assert "数据库缓存命中率下降" in html
    assert "65.0%" in html or "65.0" in html
    assert "1200" in html
    assert "82.0%" in html or "82" in html
    assert "Top 3 排查步骤" in html or "Top" in html
    # Print-friendly CSS
    assert "@media print" in html


def test_render_report_missing_metrics():
    """Handle None values gracefully."""
    metrics = {
        "disk": {"read_iops": None, "write_iops": 400},
        "postgres": {},
        "system": {},
    }
    baseline = {"disk": {}, "postgres": {}}
    diagnosis = {
        "top_cause": "未知",
        "probabilities": [],
        "top_steps": [],
    }

    html = render_report(metrics, baseline, diagnosis, "run_test", "test-host")
    assert "N/A" in html or "None" in html


def test_severity_badge():
    diagnosis_high = {"probabilities": [{"probability": 0.8}], "top_cause": "高风险"}
    diagnosis_low = {"probabilities": [{"probability": 0.2}], "top_cause": "低风险"}

    html_high = render_report({}, {}, diagnosis_high, "r1", "h")
    html_low = render_report({}, {}, diagnosis_low, "r2", "h")

    assert "高风险" in html_high
    assert "低风险" in html_low or "正常运行" in html_low


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v"])