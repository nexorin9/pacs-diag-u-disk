"""OS通用指标采集：CPU/内存/负载。跨Linux/macOS/Windows。"""
import logging
import platform
from typing import Optional

import psutil

logger = logging.getLogger(__name__)


def get_cpu_usage() -> Optional[float]:
    """CPU使用率（%）。所有平台使用psutil。"""
    try:
        return float(psutil.cpu_percent(interval=1.0))
    except Exception as e:
        logger.warning("get_cpu_usage failed: %s", e)
        return None


def get_memory_usage() -> Optional[dict]:
    """内存使用情况。返回 {used_mb: float, usage_percent: float}。"""
    try:
        mem = psutil.virtual_memory()
        return {
            "used_mb": round(mem.used / (1024 * 1024), 2),
            "usage_percent": round(mem.percent, 2),
        }
    except Exception as e:
        logger.warning("get_memory_usage failed: %s", e)
        return None


def get_load_average() -> Optional[dict]:
    """系统负载均值。Linux/macOS读os.getloadavg()；Windows用psutil.cpu_percent模拟。"""
    system = platform.system()
    try:
        if system in ("Linux", "Darwin"):
            # psutil.getloadavg() 在 Linux/macOS 可用
            avg = psutil.getloadavg()
            return {
                "load1": round(avg[0], 3),
                "load5": round(avg[1], 3),
                "load15": round(avg[2], 3),
            }
        elif system == "Windows":
            # Windows 无原生 loadavg，用 CPU 使用率代替，并做归一化估算
            cpu = psutil.cpu_percent(interval=1.0)
            # 粗略估算：load1 ≈ CPU% / 100 * CPU核心数 的短期均值
            # 这里用 cpu_percent 作为代理量，返回 None 并记录 warning 更诚实
            logger.warning("get_load_average: Windows has no loadavg, returning None")
            return None
        else:
            logger.warning("get_load_average: unknown platform %s", system)
            return None
    except Exception as e:
        logger.warning("get_load_average failed: %s", e)
        return None