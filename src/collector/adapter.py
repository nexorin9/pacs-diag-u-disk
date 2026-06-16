"""统一采集接口适配器。

将 disk / postgres / system 三个采集器封装为统一 API，
所有指标统一标注时间戳，缺失指标返回 None 并降级。
"""
import logging
import time
from typing import Optional

from . import disk, postgres, system

logger = logging.getLogger(__name__)

# 采集间隔（秒），由 config.yaml 注入
_interval: float = 1.0


def configure(interval: float = 1.0) -> None:
    """配置采集器全局参数。

    Args:
        interval: 每次采集前等待的间隔秒数（用于 psutil.cpu_percent 等）
    """
    global _interval
    _interval = interval


class MetricCollector:
    """统一指标采集器。"""

    def __init__(self, hostname: Optional[str] = None):
        self.hostname = hostname or _get_hostname()
        self._ts: Optional[float] = None  # 采集时间戳

    # ── 磁盘指标 ───────────────────────────────────────

    def _collect_disk(self) -> dict:
        iops = disk.get_disk_iops()
        latency = disk.get_disk_latency()
        queue = disk.get_disk_queue()

        result = {
            "read_iops": (iops or {}).get("read_iops"),
            "write_iops": (iops or {}).get("write_iops"),
            "avg_latency_ms": (latency or {}).get("avg_latency_ms"),
            "queue_length": (queue or {}).get("queue_length"),
        }
        # 记录降级
        for key, val in result.items():
            if val is None:
                logger.warning("disk.%s unavailable, returning None", key)
        return result

    # ── PostgreSQL 指标 ────────────────────────────────

    def _collect_postgres(self) -> dict:
        cache = postgres.get_pg_cache_hit_ratio()
        queue = postgres.get_pg_concurrent_queue()
        active = postgres.get_pg_active_connections()

        result = {
            "cache_hit_ratio": cache,
            "concurrent_queue": queue,
            "active_connections": active,
        }
        for key, val in result.items():
            if val is None:
                logger.warning("postgres.%s unavailable, returning None", key)
        return result

    # ── OS 通用指标 ────────────────────────────────────

    def _collect_system(self) -> dict:
        cpu = system.get_cpu_usage()
        mem = system.get_memory_usage()
        load = system.get_load_average()

        result = {
            "cpu_usage_percent": cpu,
            "memory_used_mb": (mem or {}).get("used_mb"),
            "memory_usage_percent": (mem or {}).get("usage_percent"),
            "load1": (load or {}).get("load1"),
            "load5": (load or {}).get("load5"),
            "load15": (load or {}).get("load15"),
        }
        for key, val in result.items():
            if val is None:
                logger.warning("system.%s unavailable, returning None", key)
        return result

    # ── 统一入口 ──────────────────────────────────────

    def collect_all(self) -> dict:
        """采集全部指标并标注时间戳。

        Returns:
            包含 disk / postgres / system / meta 四组的字典：
            {
                "timestamp": float,   # Unix 时间戳
                "hostname": str,
                "disk": dict,
                "postgres": dict,
                "system": dict,
            }
        """
        self._ts = time.time()

        return {
            "timestamp": self._ts,
            "hostname": self.hostname,
            "disk": self._collect_disk(),
            "postgres": self._collect_postgres(),
            "system": self._collect_system(),
        }

    @property
    def last_timestamp(self) -> Optional[float]:
        """最近一次采集的 Unix 时间戳。"""
        return self._ts


def _get_hostname() -> str:
    try:
        import socket
        return socket.gethostname()
    except Exception:
        return "unknown"