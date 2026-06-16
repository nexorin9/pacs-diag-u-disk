"""Unit tests for report/charts.py."""
import pytest

# Run tests only if matplotlib is available
charts = pytest.importorskip("src.report.charts", reason="matplotlib not available")


class TestIopsChart:
    def test_current_only(self):
        current = {"read_iops": 1200.0, "write_iops": 800.0}
        result = charts.generate_iops_chart(current=current, baseline=None)
        assert '<img src="data:image/png;base64,' in result

    def test_current_and_baseline(self):
        current = {"read_iops": 1200.0, "write_iops": 800.0}
        baseline = {"read_iops": 1000.0, "write_iops": 600.0}
        result = charts.generate_iops_chart(current=current, baseline=baseline)
        assert '<img src="data:image/png;base64,' in result

    def test_none_current(self):
        result = charts.generate_iops_chart(current=None, baseline=None)
        assert '<img src="data:image/png;base64,' in result

    def test_zero_values(self):
        current = {"read_iops": 0, "write_iops": 0}
        result = charts.generate_iops_chart(current=current)
        assert '<img src="data:image/png;base64,' in result


class TestLatencyChart:
    def test_current_only(self):
        current = {"avg_latency_ms": 5.2}
        result = charts.generate_latency_chart(current=current, baseline=None)
        assert '<img src="data:image/png;base64,' in result

    def test_current_and_baseline(self):
        current = {"avg_latency_ms": 8.0}
        baseline = {"avg_latency_ms": 4.0}
        result = charts.generate_latency_chart(current=current, baseline=baseline)
        assert '<img src="data:image/png;base64,' in result

    def test_none_values(self):
        result = charts.generate_latency_chart(current=None, baseline=None)
        assert '<img src="data:image/png;base64,' in result


class TestCacheHitChart:
    def test_full_metrics(self):
        pg = {"cache_hit_ratio": 0.93, "concurrent_queue": 12, "active_connections": 45}
        result = charts.generate_cache_hit_chart(pg_metrics=pg)
        assert '<img src="data:image/png;base64,' in result

    def test_partial_metrics(self):
        pg = {"cache_hit_ratio": 0.88}
        result = charts.generate_cache_hit_chart(pg_metrics=pg)
        assert '<img src="data:image/png;base64,' in result

    def test_none_metrics(self):
        result = charts.generate_cache_hit_chart(pg_metrics=None)
        assert '<img src="data:image/png;base64,' in result

    def test_low_cache_hit_ratio(self):
        pg = {"cache_hit_ratio": 0.72, "concurrent_queue": 5, "active_connections": 10}
        result = charts.generate_cache_hit_chart(pg_metrics=pg)
        assert '<img src="data:image/png;base64,' in result


class TestFallback:
    def test_cache_color_green(self):
        assert charts._cache_color(0.97) == "#2ECC71"

    def test_cache_color_orange(self):
        assert charts._cache_color(0.88) == "#F39C12"

    def test_cache_color_red(self):
        assert charts._cache_color(0.75) == "#E74C3C"

    def test_fallback_text(self):
        result = charts._fallback_text("test message")
        assert "test message" in result
        assert "chart-fallback" in result


class TestEmbedPng:
    def test_embed_png_produces_valid_tag(self, tmp_path):
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        fig, ax = plt.subplots()
        ax.plot([1, 2, 3], [1, 2, 3])
        buf = charts._make_base64_png(fig)
        plt.close(fig)

        tag = charts._embed_png(buf)
        assert tag.startswith('<img src="data:image/png;base64,')
        assert '" alt="chart" />' in tag