"""collector/adapter.py 单元测试。"""
import time
from unittest.mock import patch, MagicMock

import pytest

from src.collector.adapter import MetricCollector, configure


class TestMetricCollector:
    """测试 MetricCollector.collect_all() 行为。"""

    def test_collect_all_returns_all_keys(self):
        """验证返回结构包含所有必需字段。"""
        collector = MetricCollector(hostname="test-host")
        result = collector.collect_all()

        assert "timestamp" in result
        assert result["hostname"] == "test-host"
        assert "disk" in result
        assert "postgres" in result
        assert "system" in result

    def test_timestamp_is_reasonable(self):
        """验证时间戳为当前 Unix 时间（±60s）。"""
        collector = MetricCollector()
        result = collector.collect_all()

        now = time.time()
        assert abs(result["timestamp"] - now) < 60

    def test_last_timestamp_property(self):
        """验证 last_timestamp 在采集后可用。"""
        collector = MetricCollector()
        assert collector.last_timestamp is None

        collector.collect_all()
        assert collector.last_timestamp is not None
        assert abs(collector.last_timestamp - time.time()) < 5

    @patch("src.collector.disk.get_disk_iops")
    @patch("src.collector.disk.get_disk_latency")
    @patch("src.collector.disk.get_disk_queue")
    def test_disk_keys_present(self, m_iops, m_lat, m_queue):
        """disk 组应包含 read_iops / write_iops / avg_latency_ms / queue_length。"""
        m_iops.return_value = {"read_iops": 100, "write_iops": 50}
        m_lat.return_value = {"avg_latency_ms": 1.5}
        m_queue.return_value = {"queue_length": 4}

        collector = MetricCollector()
        result = collector.collect_all()

        disk = result["disk"]
        assert "read_iops" in disk
        assert "write_iops" in disk
        assert "avg_latency_ms" in disk
        assert "queue_length" in disk

    @patch("src.collector.postgres.get_pg_cache_hit_ratio")
    @patch("src.collector.postgres.get_pg_concurrent_queue")
    @patch("src.collector.postgres.get_pg_active_connections")
    def test_postgres_keys_present(self, m_cache, m_queue, m_active):
        """postgres 组应包含 cache_hit_ratio / concurrent_queue / active_connections。"""
        m_cache.return_value = 0.95
        m_queue.return_value = 3
        m_active.return_value = 12

        collector = MetricCollector()
        result = collector.collect_all()

        pg = result["postgres"]
        assert "cache_hit_ratio" in pg
        assert "concurrent_queue" in pg
        assert "active_connections" in pg

    @patch("src.collector.system.get_load_average")
    @patch("src.collector.system.get_memory_usage")
    @patch("src.collector.system.get_cpu_usage")
    def test_system_keys_present(self, m_cpu, m_mem, m_load):
        """system 组应包含 cpu / memory / load 相关字段。"""
        m_cpu.return_value = 45.0
        m_mem.return_value = {"used_mb": 8192.0, "usage_percent": 50.0}
        m_load.return_value = {"load1": 2.0, "load5": 1.5, "load15": 1.0}

        collector = MetricCollector()
        result = collector.collect_all()

        sys = result["system"]
        assert "cpu_usage_percent" in sys
        assert "memory_used_mb" in sys
        assert "memory_usage_percent" in sys
        assert "load1" in sys
        assert "load5" in sys
        assert "load15" in sys

    def test_degradation_returns_none(self):
        """采集器降级时字段返回 None 而不抛异常。"""
        with patch("src.collector.disk.get_disk_iops", return_value=None), \
             patch("src.collector.postgres.get_pg_cache_hit_ratio", return_value=None), \
             patch("src.collector.system.get_cpu_usage", return_value=None):
            collector = MetricCollector()
            result = collector.collect_all()

            # 不应抛异常；降级字段为 None
            assert result["disk"]["read_iops"] is None
            assert result["postgres"]["cache_hit_ratio"] is None
            assert result["system"]["cpu_usage_percent"] is None

    def test_configure_interval(self):
        """configure() 设置全局间隔后不影响已创建的 collector。"""
        configure(interval=2.0)
        collector = MetricCollector()
        # 内部 interval 参数可后续注入；这里只验证无异常
        result = collector.collect_all()
        assert "timestamp" in result

    @patch("src.collector.system.get_cpu_usage", return_value=None)
    def test_hostname_fallback(self, m_cpu):
        """hostname 为空时使用 socket.gethostname() 兜底。"""
        collector = MetricCollector(hostname=None)
        result = collector.collect_all()
        assert result["hostname"] != "unknown"  # 若 mock 影响则降级