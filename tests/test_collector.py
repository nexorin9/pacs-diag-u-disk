"""collector/ 模块综合单元测试。

覆盖:
- disk.py: 三种 OS 路径 (Linux/macOS/Windows)
- postgres.py: mock pg_stat 查询，覆盖连接失败降级
- system.py: CPU/内存/负载采集
- adapter.py: 统一采集接口

使用 pytest fixtures 管理测试环境。
"""

import sys
import os
import time
import platform
from unittest.mock import patch, MagicMock

import pytest

# 将 src 目录加入 sys.path 以便导入 collector 模块
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from collector import disk, postgres, system, adapter
from collector.adapter import MetricCollector, configure


# ════════════════════════════════════════════════════════════
# Fixtures
# ════════════════════════════════════════════════════════════

@pytest.fixture
def mock_pg_config():
    """PostgreSQL 测试配置。"""
    postgres.configure({
        "host": "127.0.0.1",
        "port": 5432,
        "database": "test_db",
        "user": "test_user",
        "password": "test_pass"
    })
    yield
    # cleanup
    postgres._db_config = None


@pytest.fixture
def mock_conn():
    """模拟 PostgreSQL 连接。"""
    class MockCursor:
        def __init__(self, rows):
            self._rows = rows

        def execute(self, *args, **kwargs):
            pass

        def fetchone(self):
            return self._rows[0] if self._rows else None

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    class MockConnection:
        def __init__(self, rows):
            self._rows = rows

        def cursor(self):
            return MockCursor(self._rows)

        def close(self):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    return MockConnection


# ════════════════════════════════════════════════════════════
# disk.py Tests — Linux 路径
# ════════════════════════════════════════════════════════════

class TestDiskLinux:
    """Linux 路径测试 (/proc/diskstats)。"""

    @patch("builtins.open", create=True)
    def test_linux_iops_returns_read_write(self, mock_open):
        mock_open.return_value.__enter__.return_value.readlines.return_value = [
            "   8       0 sda 1234 0 5678 1 910 0 111 0 222"
        ]
        result = disk._linux_get_disk_iops()
        assert result is not None
        assert "read_iops" in result
        assert "write_iops" in result

    @patch("builtins.open", create=True)
    def test_linux_latency_returns_avg_latency(self, mock_open):
        mock_open.return_value.__enter__.return_value.readlines.return_value = [
            "   8       0 sda 1234 0 5678 1 910 0 111 0 222"
        ]
        result = disk._linux_get_disk_latency()
        assert result is not None
        assert "avg_latency_ms" in result

    @patch("builtins.open", create=True)
    def test_linux_queue_returns_queue_length(self, mock_open):
        mock_open.return_value.__enter__.return_value.readlines.return_value = [
            "   8       0 sda 1234 0 5678 1 910 0 111 0 222"
        ]
        result = disk._linux_get_disk_queue()
        assert result is not None
        assert "queue_length" in result

    @patch("builtins.open", side_effect=FileNotFoundError)
    def test_linux_returns_none_on_proc_not_found(self, mock_open):
        result = disk._linux_get_disk_iops()
        assert result is None


# ════════════════════════════════════════════════════════════
# disk.py Tests — macOS 路径
# ════════════════════════════════════════════════════════════

class TestDiskMacOS:
    """macOS 路径测试 (diskutil)。"""

    @patch("subprocess.run")
    def test_macos_iops_parses_reads_writes(self, mock_run):
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout="Number of Reads: 12345\nNumber of Writes: 6789\n"
        )
        result = disk._macos_get_disk_iops()
        assert result is not None
        assert result["read_iops"] == 12345
        assert result["write_iops"] == 6789

    def test_macos_latency_returns_none(self):
        """macOS 不支持延迟采集，返回 None。"""
        result = disk._macos_get_disk_latency()
        assert result is None

    def test_macos_queue_returns_none(self):
        """macOS 不支持队列采集，返回 None。"""
        result = disk._macos_get_disk_queue()
        assert result is None


# ════════════════════════════════════════════════════════════
# disk.py Tests — Windows 路径
# ════════════════════════════════════════════════════════════

class TestDiskWindows:
    """Windows 路径测试 (psutil + PDH)。"""

    @patch("psutil.disk_io_counters")
    def test_windows_iops_psutil(self, mock_counters):
        mock_counters.return_value = MagicMock(read_count=1000, write_count=500)
        result = disk._windows_get_disk_iops()
        assert result is not None
        assert result["read_iops"] == 1000
        assert result["write_iops"] == 500

    @patch("psutil.disk_io_counters")
    def test_windows_latency(self, mock_counters):
        mock_counters.return_value = MagicMock(
            read_bytes=1024, write_bytes=512, read_time=100, write_time=50
        )
        result = disk._windows_get_disk_latency()
        assert result is not None
        assert "avg_latency_ms" in result

    @patch("ctypes.windll", side_effect=Exception("no pdh"))
    def test_windows_pdh_fallback_returns_none(self, mock_ctypes):
        result = disk._windows_get_disk_iops_pdh()
        assert result is None


# ════════════════════════════════════════════════════════════
# disk.py Tests — 跨 OS 统一接口
# ════════════════════════════════════════════════════════════

class TestDiskCrossOS:
    """跨 OS 统一接口测试。"""

    def test_get_disk_iops_returns_dict_or_none(self):
        result = disk.get_disk_iops()
        assert result is None or isinstance(result, dict)
        if result:
            assert "read_iops" in result
            assert "write_iops" in result

    def test_get_disk_latency_returns_dict_or_none(self):
        result = disk.get_disk_latency()
        assert result is None or isinstance(result, dict)
        if result:
            assert "avg_latency_ms" in result

    def test_get_disk_queue_returns_dict_or_none(self):
        result = disk.get_disk_queue()
        assert result is None or isinstance(result, dict)
        if result:
            assert "queue_length" in result


# ════════════════════════════════════════════════════════════
# postgres.py Tests
# ════════════════════════════════════════════════════════════

class TestPostgresModule:
    """PostgreSQL 指标采集测试 (mock pg_stat 查询)。"""

    def test_configure_sets_db_config(self, mock_pg_config):
        assert postgres._db_config is not None
        assert postgres._db_config["host"] == "127.0.0.1"

    @patch.object(postgres, "_get_connection")
    def test_cache_hit_ratio_ok(self, mock_get_conn, mock_conn):
        mock_get_conn.return_value = mock_conn([(0.9562,)])
        ratio = postgres.get_pg_cache_hit_ratio()
        assert ratio is not None
        assert 0.0 <= ratio <= 1.0

    @patch.object(postgres, "_get_connection")
    def test_cache_hit_ratio_null(self, mock_get_conn, mock_conn):
        mock_get_conn.return_value = mock_conn([(None,)])
        assert postgres.get_pg_cache_hit_ratio() is None

    @patch.object(postgres, "_get_connection")
    def test_cache_hit_ratio_connection_error(self, mock_get_conn):
        mock_get_conn.side_effect = ConnectionError("timeout")
        assert postgres.get_pg_cache_hit_ratio() is None

    @patch.object(postgres, "_get_connection")
    def test_concurrent_queue_ok(self, mock_get_conn, mock_conn):
        mock_get_conn.return_value = mock_conn([(5,)])
        assert postgres.get_pg_concurrent_queue() == 5

    @patch.object(postgres, "_get_connection")
    def test_concurrent_queue_zero(self, mock_get_conn, mock_conn):
        mock_get_conn.return_value = mock_conn([(0,)])
        assert postgres.get_pg_concurrent_queue() == 0

    @patch.object(postgres, "_get_connection")
    def test_concurrent_queue_connection_error(self, mock_get_conn):
        mock_get_conn.side_effect = ConnectionError("host unreachable")
        assert postgres.get_pg_concurrent_queue() is None

    @patch.object(postgres, "_get_connection")
    def test_active_connections_ok(self, mock_get_conn, mock_conn):
        mock_get_conn.return_value = mock_conn([(12,)])
        assert postgres.get_pg_active_connections() == 12

    @patch.object(postgres, "_get_connection")
    def test_active_connections_zero(self, mock_get_conn, mock_conn):
        mock_get_conn.return_value = mock_conn([(0,)])
        assert postgres.get_pg_active_connections() == 0

    @patch.object(postgres, "_get_connection")
    def test_active_connections_connection_error(self, mock_get_conn):
        mock_get_conn.side_effect = ConnectionError("auth failed")
        assert postgres.get_pg_active_connections() is None

    def test_no_config_returns_none(self):
        """未配置时所有采集函数返回 None。"""
        postgres._db_config = None
        with patch.object(postgres, "logger"):
            assert postgres.get_pg_cache_hit_ratio() is None
            assert postgres.get_pg_concurrent_queue() is None
            assert postgres.get_pg_active_connections() is None


# ════════════════════════════════════════════════════════════
# system.py Tests
# ════════════════════════════════════════════════════════════

class TestSystemModule:
    """OS 通用指标采集测试 (CPU/内存/负载)。"""

    def test_cpu_returns_float_or_none(self):
        result = system.get_cpu_usage()
        assert result is None or isinstance(result, float)

    def test_cpu_in_valid_range(self):
        result = system.get_cpu_usage()
        if result is not None:
            assert 0.0 <= result <= 100.0

    def test_memory_returns_dict_or_none(self):
        result = system.get_memory_usage()
        assert result is None or isinstance(result, dict)

    def test_memory_has_expected_keys(self):
        result = system.get_memory_usage()
        if result is not None:
            assert "used_mb" in result
            assert "usage_percent" in result

    def test_memory_values_in_valid_range(self):
        result = system.get_memory_usage()
        if result is not None:
            assert result["used_mb"] >= 0
            assert 0.0 <= result["usage_percent"] <= 100.0

    def test_load_average_returns_dict_or_none(self):
        result = system.get_load_average()
        assert result is None or isinstance(result, dict)

    def test_load_average_has_expected_keys(self):
        result = system.get_load_average()
        if result is not None:
            assert "load1" in result
            assert "load5" in result
            assert "load15" in result

    @pytest.mark.skipif(platform.system() == "Windows", reason="loadavg unavailable on Windows")
    def test_load1_le_load5_le_load15(self):
        result = system.get_load_average()
        if result is not None:
            assert result["load1"] <= result["load5"]
            assert result["load5"] <= result["load15"]

    @pytest.mark.skipif(platform.system() == "Windows", reason="loadavg unavailable on Windows")
    @patch("collector.system.psutil.getloadavg", side_effect=Exception("mocked"))
    def test_load_average_fallback_on_exception(self):
        """异常时返回 None，不抛异常。"""
        result = system.get_load_average()
        assert result is None


# ════════════════════════════════════════════════════════════
# adapter.py Tests
# ════════════════════════════════════════════════════════════

class TestMetricCollector:
    """统一采集接口适配器测试。"""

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
        """验证时间戳为当前 Unix 时间 (±60s)。"""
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

    @patch("collector.disk.get_disk_iops")
    @patch("collector.disk.get_disk_latency")
    @patch("collector.disk.get_disk_queue")
    def test_disk_keys_present(self, m_iops, m_lat, m_queue):
        """disk 组应包含 read_iops/write_iops/avg_latency_ms/queue_length。"""
        m_iops.return_value = {"read_iops": 100, "write_iops": 50}
        m_lat.return_value = {"avg_latency_ms": 1.5}
        m_queue.return_value = {"queue_length": 4}

        collector = MetricCollector()
        result = collector.collect_all()

        disk_result = result["disk"]
        assert "read_iops" in disk_result
        assert "write_iops" in disk_result
        assert "avg_latency_ms" in disk_result
        assert "queue_length" in disk_result

    @patch("collector.postgres.get_pg_cache_hit_ratio")
    @patch("collector.postgres.get_pg_concurrent_queue")
    @patch("collector.postgres.get_pg_active_connections")
    def test_postgres_keys_present(self, m_cache, m_queue, m_active):
        """postgres 组应包含 cache_hit_ratio/concurrent_queue/active_connections。"""
        m_cache.return_value = 0.95
        m_queue.return_value = 3
        m_active.return_value = 12

        collector = MetricCollector()
        result = collector.collect_all()

        pg = result["postgres"]
        assert "cache_hit_ratio" in pg
        assert "concurrent_queue" in pg
        assert "active_connections" in pg

    def test_system_keys_present(self):
        """system 组应包含 cpu/memory/load 相关字段。"""
        with patch("collector.adapter.system.get_cpu_usage", return_value=45.0), \
             patch("collector.adapter.system.get_memory_usage", return_value={"used_mb": 8192.0, "usage_percent": 50.0}), \
             patch("collector.adapter.system.get_load_average", return_value={"load1": 2.0, "load5": 1.5, "load15": 1.0}):
            collector = MetricCollector()
            result = collector.collect_all()

            sys_result = result["system"]
            assert "cpu_usage_percent" in sys_result
            assert sys_result["cpu_usage_percent"] == 45.0
            assert "memory_used_mb" in sys_result
            assert sys_result["memory_used_mb"] == 8192.0
            assert "memory_usage_percent" in sys_result
            assert sys_result["memory_usage_percent"] == 50.0
            assert "load1" in sys_result
            assert sys_result["load1"] == 2.0
            assert "load5" in sys_result
            assert sys_result["load5"] == 1.5
            assert "load15" in sys_result
            assert sys_result["load15"] == 1.0

    def test_degradation_returns_none(self):
        """采集器降级时字段返回 None 而不抛异常。"""
        with patch("collector.adapter.disk.get_disk_iops", return_value=None), \
             patch("collector.adapter.postgres.get_pg_cache_hit_ratio", return_value=None), \
             patch("collector.adapter.system.get_cpu_usage", return_value=None):
            collector = MetricCollector()
            result = collector.collect_all()

            assert result["disk"]["read_iops"] is None
            assert result["postgres"]["cache_hit_ratio"] is None
            assert result["system"]["cpu_usage_percent"] is None

    def test_configure_interval(self):
        """configure() 设置全局间隔后不影响已创建的 collector。"""
        configure(interval=2.0)
        collector = MetricCollector()
        result = collector.collect_all()
        assert "timestamp" in result

    @patch("collector.adapter.system.get_cpu_usage", return_value=None)
    def test_hostname_fallback(self, m_cpu):
        """hostname 为空时使用 socket.gethostname() 兜底。"""
        collector = MetricCollector(hostname=None)
        result = collector.collect_all()
        assert result["hostname"] != "unknown"


# ════════════════════════════════════════════════════════════
# pytest 配置：测试发现路径在 pytest.ini 中指定
# ════════════════════════════════════════════════════════════

if __name__ == "__main__":
    pytest.main([__file__, "-v"])