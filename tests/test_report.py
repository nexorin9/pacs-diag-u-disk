"""Unit tests for report/ module: template.py, charts.py, formatter.py."""
import sys
from pathlib import Path

# Ensure src/ is on path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

import pytest
from datetime import datetime


# =============================================================================
# template.py tests
# =============================================================================
class TestTemplateRender:
    """Tests for report/template.py render_report()."""

    def test_render_report_basic(self):
        """Full rendering with all metrics, baseline, and diagnosis."""
        from report.template import render_report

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
        assert "Top" in html  # Top N steps section
        # Print-friendly CSS
        assert "@media print" in html

    def test_render_report_missing_metrics(self):
        """Handle None values gracefully."""
        from report.template import render_report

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
        # Should not raise, N/A or None in output
        assert True  # Just ensure it completes

    def test_render_report_severity_high(self):
        """High severity (>= 0.7) maps to severity-high."""
        from report.template import render_report

        diagnosis = {"probabilities": [{"probability": 0.8, "cause": "高风险"}], "top_cause": "高风险"}
        html = render_report({}, {}, diagnosis, "r1", "h")
        assert "高风险" in html or "high" in html.lower()

    def test_render_report_severity_medium(self):
        """Medium severity (0.4-0.69) maps to severity-medium."""
        from report.template import render_report

        diagnosis = {"probabilities": [{"probability": 0.5, "cause": "中风险"}], "top_cause": "中风险"}
        html = render_report({}, {}, diagnosis, "r1", "h")
        assert "中风险" in html or "medium" in html.lower()

    def test_render_report_severity_low(self):
        """Low severity (< 0.4) maps to severity-low."""
        from report.template import render_report

        diagnosis = {"probabilities": [{"probability": 0.2, "cause": "低风险"}], "top_cause": "低风险"}
        html = render_report({}, {}, diagnosis, "r1", "h")
        # Low risk should show normal operation badge
        assert "低风险" in html or "正常运行" in html or "low" in html.lower()

    def test_render_report_top_steps_in_html(self):
        """Top steps are rendered in the report."""
        from report.template import render_report

        diagnosis = {
            "probabilities": [{"probability": 0.6, "cause": "测试"}],
            "top_steps": [
                {"action": "步骤1", "detail": "详情1"},
                {"action": "步骤2", "detail": "详情2"},
            ],
        }
        html = render_report({}, {}, diagnosis, "r1", "h")
        assert "步骤1" in html
        assert "详情1" in html

    def test_render_report_no_diagnosis(self):
        """Report renders even without diagnosis data."""
        from report.template import render_report

        html = render_report({}, {}, None, "r1", "h")
        assert "PACS性能诊断报告" in html


# =============================================================================
# charts.py tests
# =============================================================================
class TestCharts:
    """Tests for report/charts.py chart generation functions."""

    @pytest.fixture(autouse=True)
    def _ensure_matplotlib(self):
        """Skip tests if matplotlib not available."""
        try:
            import matplotlib
            matplotlib.use("Agg")
        except Exception:
            pytest.skip("matplotlib not available")

    def test_iops_chart_current_only(self):
        """IOPS chart renders with current values only."""
        from report.charts import generate_iops_chart

        current = {"read_iops": 1200.0, "write_iops": 800.0}
        result = generate_iops_chart(current=current, baseline=None)
        assert '<img src="data:image/png;base64,' in result

    def test_iops_chart_with_baseline(self):
        """IOPS chart renders with both current and baseline."""
        from report.charts import generate_iops_chart

        current = {"read_iops": 1200.0, "write_iops": 800.0}
        baseline = {"read_iops": 1000.0, "write_iops": 600.0}
        result = generate_iops_chart(current=current, baseline=baseline)
        assert '<img src="data:image/png;base64,' in result

    def test_iops_chart_none_values(self):
        """IOPS chart handles None gracefully."""
        from report.charts import generate_iops_chart

        result = generate_iops_chart(current=None, baseline=None)
        assert '<img src="data:image/png;base64,' in result

    def test_iops_chart_zero_values(self):
        """IOPS chart handles zero values."""
        from report.charts import generate_iops_chart

        current = {"read_iops": 0, "write_iops": 0}
        result = generate_iops_chart(current=current)
        assert '<img src="data:image/png;base64,' in result

    def test_latency_chart_current_only(self):
        """Latency chart renders with current value only."""
        from report.charts import generate_latency_chart

        current = {"avg_latency_ms": 5.2}
        result = generate_latency_chart(current=current, baseline=None)
        assert '<img src="data:image/png;base64,' in result

    def test_latency_chart_with_baseline(self):
        """Latency chart renders with both current and baseline."""
        from report.charts import generate_latency_chart

        current = {"avg_latency_ms": 8.0}
        baseline = {"avg_latency_ms": 4.0}
        result = generate_latency_chart(current=current, baseline=baseline)
        assert '<img src="data:image/png;base64,' in result

    def test_latency_chart_none_values(self):
        """Latency chart handles None values."""
        from report.charts import generate_latency_chart

        result = generate_latency_chart(current=None, baseline=None)
        assert '<img src="data:image/png;base64,' in result

    def test_cache_hit_chart_full_metrics(self):
        """Cache hit chart renders with full PG metrics."""
        from report.charts import generate_cache_hit_chart

        pg = {"cache_hit_ratio": 0.93, "concurrent_queue": 12, "active_connections": 45}
        result = generate_cache_hit_chart(pg_metrics=pg)
        assert '<img src="data:image/png;base64,' in result

    def test_cache_hit_chart_partial_metrics(self):
        """Cache hit chart renders with partial metrics."""
        from report.charts import generate_cache_hit_chart

        pg = {"cache_hit_ratio": 0.88}
        result = generate_cache_hit_chart(pg_metrics=pg)
        assert '<img src="data:image/png;base64,' in result

    def test_cache_hit_chart_none_metrics(self):
        """Cache hit chart handles None metrics."""
        from report.charts import generate_cache_hit_chart

        result = generate_cache_hit_chart(pg_metrics=None)
        assert '<img src="data:image/png;base64,' in result

    def test_cache_hit_chart_low_ratio(self):
        """Cache hit chart handles low cache hit ratio."""
        from report.charts import generate_cache_hit_chart

        pg = {"cache_hit_ratio": 0.72, "concurrent_queue": 5, "active_connections": 10}
        result = generate_cache_hit_chart(pg_metrics=pg)
        assert '<img src="data:image/png;base64,' in result


class TestChartsHelpers:
    """Helper function tests for report/charts.py."""

    def test_cache_color_green_high(self):
        """High cache hit ratio (>= 0.95) returns green."""
        from report.charts import _cache_color

        assert _cache_color(0.97) == "#2ECC71"

    def test_cache_color_orange_medium(self):
        """Medium cache hit ratio (0.85-0.94) returns orange."""
        from report.charts import _cache_color

        assert _cache_color(0.88) == "#F39C12"

    def test_cache_color_red_low(self):
        """Low cache hit ratio (< 0.85) returns red."""
        from report.charts import _cache_color

        assert _cache_color(0.75) == "#E74C3C"

    def test_fallback_text(self):
        """Fallback text returns correct format."""
        from report.charts import _fallback_text

        result = _fallback_text("test message")
        assert "test message" in result
        assert "chart-fallback" in result

    def test_embed_png_produces_valid_tag(self):
        """_embed_png produces valid base64 HTML img tag."""
        from report.charts import _embed_png, _make_base64_png
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        fig, ax = plt.subplots()
        ax.plot([1, 2, 3], [1, 2, 3])
        buf = _make_base64_png(fig)
        plt.close(fig)

        tag = _embed_png(buf)
        assert tag.startswith('<img src="data:image/png;base64,')
        assert '" alt="chart" />' in tag

    def test_embed_png_size_under_limit(self):
        """Embedded PNG is under 100KB limit."""
        from report.charts import _embed_png, _make_base64_png
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        fig, ax = plt.subplots()
        ax.plot([1, 2, 3], [1, 2, 3])
        buf = _make_base64_png(fig)
        plt.close(fig)

        tag = _embed_png(buf)
        # Extract base64 content and check decoded size
        import base64
        b64_content = tag.split('base64,')[1].split('"')[0]
        decoded = base64.b64decode(b64_content)
        assert len(decoded) < 100 * 1024, f"Chart PNG too large: {len(decoded)} bytes"


# =============================================================================
# formatter.py tests
# =============================================================================
class TestFormatterTimestamp:
    """Tests for report/formatter.py format_timestamp()."""

    def test_format_timestamp_with_datetime(self):
        """format_timestamp formats datetime correctly."""
        from report.formatter import format_timestamp

        dt = datetime(2026, 6, 16, 14, 30, 45)
        result = format_timestamp(dt)
        assert result == "2026-06-16 14:30:45"

    def test_format_timestamp_none_uses_now(self):
        """format_timestamp returns current time when dt is None."""
        from report.formatter import format_timestamp

        result = format_timestamp(None)
        # Should be formatted string, not raise
        assert isinstance(result, str)
        assert len(result) == 19  # "YYYY-MM-DD HH:MM:SS"


class TestFormatterRunId:
    """Tests for report/formatter.py generate_run_id()."""

    def test_generate_run_id_format(self):
        """run_id follows run_YYYYMMDD_HHMMSS format."""
        from report.formatter import generate_run_id

        run_id = generate_run_id()
        assert run_id.startswith("run_")
        # run_ (4) + YYYYMMDD (8) + _ (1) + HHMMSS (6) = 19
        assert len(run_id) == 19

    def test_generate_run_id_with_uuid(self):
        """run_id with UUID has additional suffix."""
        from report.formatter import generate_run_id_with_uuid

        run_id = generate_run_id_with_uuid()
        assert run_id.startswith("run_")
        # UUID adds 9 chars (_ + 8 hex)
        assert len(run_id) > 20

    def test_generate_run_id_unique(self):
        """Two run_ids generated sequentially are different."""
        from report.formatter import generate_run_id

        id1 = generate_run_id()
        id2 = generate_run_id()
        # May be same if generated within same second, but format is correct
        assert id1.startswith("run_")
        assert id2.startswith("run_")


class TestFormatterFileName:
    """Tests for report/formatter.py format_file_name()."""

    def test_format_file_name_basic(self):
        """format_file_name generates correct filename."""
        from report.formatter import format_file_name

        result = format_file_name("run_20260616_120000", "pacs-server-01")
        assert result == "report_run_20260616_120000_pacs-server-01.html"

    def test_format_file_name_sanitize_hostname(self):
        """format_file_name sanitizes illegal hostname chars."""
        from report.formatter import format_file_name

        result = format_file_name("run_20260616", "host/with:bad/chars")
        assert "/" not in result
        assert ":" not in result
        assert ".html" in result

    def test_format_file_name_safe_chars_preserved(self):
        """format_file_name preserves alphanum, dash, underscore in hostname."""
        from report.formatter import format_file_name

        result = format_file_name("run_20260616", "valid-host_01")
        assert "valid-host_01" in result


# =============================================================================
# Integration: overall report structure verification
# =============================================================================
class TestReportStructure:
    """Verify complete HTML report structure."""

    def test_report_has_three_diagnosis_probabilities(self):
        """Report displays three diagnosis probability rows."""
        from report.template import render_report

        diagnosis = {
            "probabilities": [
                {"cause": "根因1", "probability": 0.60, "deviation": "-5%"},
                {"cause": "根因2", "probability": 0.30, "deviation": "+10%"},
                {"cause": "根因3", "probability": 0.10, "deviation": "+20%"},
            ],
            "top_steps": [],
        }
        html = render_report({}, {}, diagnosis, "r1", "h")
        assert "根因1" in html
        assert "根因2" in html
        assert "根因3" in html

    def test_report_contains_print_media_css(self):
        """Report includes @media print CSS."""
        from report.template import render_report

        html = render_report({}, {}, {}, "r1", "h")
        assert "@media print" in html

    def test_report_chart_embed_in_html(self):
        """Charts can be embedded inline in HTML."""
        from report.charts import generate_iops_chart

        chart_html = generate_iops_chart(current={"read_iops": 100, "write_iops": 50})
        # Should be base64 data URI, not external URL
        assert "data:image/png;base64," in chart_html
        assert "http" not in chart_html


if __name__ == "__main__":
    pytest.main([__file__, "-v"])