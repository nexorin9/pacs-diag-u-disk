"""
跨OS磁盘IOPS采集模块
Linux: 读取 /proc/diskstats
macOS: 使用 diskutil
Windows: 使用 psutil.disk_io_counters() + PDH API 回退
"""

import os
import sys
import logging
import time
from typing import Optional

logger = logging.getLogger(__name__)

# ===================== Linux 实现 =====================
def _linux_get_disk_iops() -> Optional[dict]:
    """Linux: 读取 /proc/diskstats 获取 IOPS"""
    try:
        with open("/proc/diskstats", "r") as f:
            lines = f.readlines()

        # 聚合所有非分区磁盘 (major_nr=8, major_nr=202 for some RAID)
        total_reads = 0
        total_writes = 0
        for line in lines:
            fields = line.split()
            if len(fields) < 14:
                continue
            # 字段11=reads_completed, 字段12=reads_merged, 字段13=read_sectors
            # 字段15=writes_completed, 字段16=writes_merged, 字段17=write_sectors
            major = int(fields[0])
            minor = int(fields[1])
            dev_name = fields[2]

            # 跳过分区 (minor > 0 for major 8 typically means partitions)
            # 只统计整盘设备 (major 8 = sd, major 202 = sr/mmc/rbd)
            if major not in (8, 202) or minor != 0:
                continue

            reads_completed = int(fields[3]) if len(fields) > 3 else 0
            writes_completed = int(fields[7]) if len(fields) > 7 else 0

            total_reads += reads_completed
            total_writes += writes_completed

        return {"read_iops": total_reads, "write_iops": total_writes}
    except Exception as e:
        logger.warning(f"Linux disk iops采集失败: {e}")
        return None


def _linux_get_disk_latency() -> Optional[dict]:
    """Linux: 尝试从 /proc/diskstats 估算延迟 (reads/writes时间累加)"""
    try:
        with open("/proc/diskstats", "r") as f:
            lines = f.readlines()

        total_read_time_ms = 0
        total_write_time_ms = 0
        for line in lines:
            fields = line.split()
            if len(fields) < 14:
                continue
            major = int(fields[0])
            minor = int(fields[1])
            if major not in (8, 202) or minor != 0:
                continue

            # 字段5=ms_reading, 字段9=ms_writing (有些内核版本在不同位置)
            if len(fields) > 4:
                total_read_time_ms += int(fields[4])
            if len(fields) > 8:
                total_write_time_ms += int(fields[8])

        # 简单估算：总延迟/总IO数 (ms per operation)
        # 这个估算偏粗糙，仅作降级参考
        return {"avg_latency_ms": round((total_read_time_ms + total_write_time_ms) / 1000.0, 2)}
    except Exception as e:
        logger.warning(f"Linux disk latency采集失败: {e}")
        return None


def _linux_get_disk_queue() -> Optional[dict]:
    """Linux: 从 /proc/diskstats 估算队列长度 (reads/writes in progress)"""
    try:
        with open("/proc/diskstats", "r") as f:
            lines = f.readlines()

        total_in_flight = 0
        for line in lines:
            fields = line.split()
            if len(fields) < 17:
                continue
            major = int(fields[0])
            minor = int(fields[1])
            if major not in (8, 202) or minor != 0:
                continue

            # 字段10 = io_in_progress (仅在IO运行时有效)
            if len(fields) > 10:
                total_in_flight += int(fields[10])

        return {"queue_length": total_in_flight}
    except Exception as e:
        logger.warning(f"Linux disk queue采集失败: {e}")
        return None


# ===================== macOS 实现 =====================
def _macos_get_disk_iops() -> Optional[dict]:
    """macOS: 使用 diskutil info 获取 IOPS"""
    try:
        import subprocess
        result = subprocess.run(
            ["diskutil", "info", "-all"],
            capture_output=True, text=True, timeout=10
        )
        if result.returncode != 0:
            return None

        output = result.stdout
        read_count = 0
        write_count = 0
        for line in output.splitlines():
            if "Number of Reads:" in line:
                read_count = int(line.split(":")[1].strip().replace(",", ""))
            elif "Number of Writes:" in line:
                write_count = int(line.split(":")[1].strip().replace(",", ""))

        return {"read_iops": read_count, "write_iops": write_count}
    except Exception as e:
        logger.warning(f"macOS disk iops采集失败: {e}")
        return None


def _macos_get_disk_latency() -> Optional[dict]:
    """macOS: diskutil 不提供延迟，直接返回 None"""
    return None


def _macos_get_disk_queue() -> Optional[dict]:
    """macOS: diskutil 不提供队列长度，返回 None"""
    return None


# ===================== Windows 实现 =====================
def _windows_get_disk_iops() -> Optional[dict]:
    """Windows: 使用 psutil.disk_io_counters() 获取 IOPS"""
    try:
        import psutil
        counters = psutil.disk_io_counters()
        if counters is None:
            return None
        return {
            "read_iops": counters.read_count,
            "write_iops": counters.write_count
        }
    except Exception as e:
        logger.warning(f"Windows disk iops采集失败(psutil): {e}")
        return _windows_get_disk_iops_pdh()


def _windows_get_disk_iops_pdh() -> Optional[dict]:
    """Windows PDH API 回退"""
    try:
        import ctypes
        from ctypes import wintypes

        PDH_FMT_COUNTERVALUE = wintypes.DWORD(0x200)
        PDH_FMT_NOSCALE = wintypes.DWORD(0x100)

        class PDH_HCOUNTER(ctypes.Structure):
            pass

        PDH_HCOUNTER._fields_ = [("unused", ctypes.c_int)]

        class PDH_FMT_COUNTERVALUE(ctypes.Structure):
            _fields_ = [
                ("CStatus", wintypes.DWORD),
                ("u", None)
            ]

        pdh = ctypes.windll.pdh

        hQuery = ctypes.c_void_p()
        pdh.PdhOpenQuery(None, 0, ctypes.byref(hQuery))

        read_path = r"\PhysicalDisk(_Total)\Disk Reads/sec"
        write_path = r"\PhysicalDisk(_Total)\Disk Writes/sec"

        hCounterRead = PDH_HCOUNTER()
        hCounterWrite = PDH_HCOUNTER()

        pdh.PdhAddCounter(hQuery, read_path, 0, ctypes.byref(hCounterRead))
        pdh.PdhAddCounter(hQuery, write_path, 0, ctypes.byref(hCounterWrite))

        pdh.PdhCollectQueryData(hQuery)
        time.sleep(1.0)
        pdh.PdhCollectQueryData(hQuery)

        class CounterValue(ctypes.Structure):
            _fields_ = [("value", ctypes.c_double)]

        cvRead = CounterValue()
        cvWrite = CounterValue()

        pdh.PdhGetFormattedCounterValue(
            hCounterRead, PDH_FMT_COUNTERVALUE | PDH_FMT_NOSCALE, None, ctypes.byref(cvRead)
        )
        pdh.PdhGetFormattedCounterValue(
            hCounterWrite, PDH_FMT_COUNTERVALUE | PDH_FMT_NOSCALE, None, ctypes.byref(cvWrite)
        )

        pdh.PdhCloseQuery(hQuery)

        return {
            "read_iops": int(cvRead.value),
            "write_iops": int(cvWrite.value)
        }
    except Exception as e:
        logger.warning(f"Windows PDH采集失败: {e}")
        return None


def _windows_get_disk_latency() -> Optional[dict]:
    """Windows: 使用 psutil 估算延迟"""
    try:
        import psutil
        counters = psutil.disk_io_counters()
        if counters is None:
            return None
        # psutil 不直接提供延迟，使用估算
        read_bytes = counters.read_bytes
        write_bytes = counters.write_bytes
        read_time = getattr(counters, "read_time", 0)
        write_time = getattr(counters, "write_time", 0)

        if read_time > 0:
            avg_latency_ms = round(read_time / 1000.0, 2)
        else:
            avg_latency_ms = 0.0

        return {"avg_latency_ms": avg_latency_ms}
    except Exception as e:
        logger.warning(f"Windows disk latency采集失败: {e}")
        return None


def _windows_get_disk_queue() -> Optional[dict]:
    """Windows: 使用 PDH 获取当前磁盘队列长度"""
    try:
        import ctypes
        from ctypes import wintypes

        pdh = ctypes.windll.pdh
        hQuery = ctypes.c_void_p()
        pdh.PdhOpenQuery(None, 0, ctypes.byref(hQuery))

        queue_path = r"\PhysicalDisk(_Total)\Current Disk Queue Length"
        hCounter = ctypes.c_void_p()
        pdh.PdhAddCounter(hQuery, queue_path, 0, ctypes.byref(hCounter))
        pdh.PdhCollectQueryData(hQuery)

        class CounterValue(ctypes.Structure):
            _fields_ = [("value", ctypes.c_double)]

        cv = CounterValue()
        PDH_FMT_COUNTERVALUE = wintypes.DWORD(0x200)
        pdh.PdhGetFormattedCounterValue(hCounter, PDH_FMT_COUNTERVALUE, None, ctypes.byref(cv))

        pdh.PdhCloseQuery(hQuery)
        return {"queue_length": int(cv.value)}
    except Exception as e:
        logger.warning(f"Windows disk queue采集失败: {e}")
        return None


# ===================== 统一接口 =====================
def get_disk_iops() -> Optional[dict]:
    """
    获取磁盘 IOPS
    返回: {"read_iops": int, "write_iops": int} 或 None (采集失败)
    """
    if sys.platform.startswith("linux"):
        return _linux_get_disk_iops()
    elif sys.platform == "darwin":
        return _macos_get_disk_iops()
    elif sys.platform == "win32":
        return _windows_get_disk_iops()
    else:
        logger.warning(f"不支持的平台: {sys.platform}")
        return None


def get_disk_latency() -> Optional[dict]:
    """
    获取磁盘平均延迟 (ms)
    返回: {"avg_latency_ms": float} 或 None (采集失败)
    """
    if sys.platform.startswith("linux"):
        return _linux_get_disk_latency()
    elif sys.platform == "darwin":
        return _macos_get_disk_latency()
    elif sys.platform == "win32":
        return _windows_get_disk_latency()
    else:
        logger.warning(f"不支持的平台: {sys.platform}")
        return None


def get_disk_queue() -> Optional[dict]:
    """
    获取磁盘当前队列长度
    返回: {"queue_length": int} 或 None (采集失败)
    """
    if sys.platform.startswith("linux"):
        return _linux_get_disk_queue()
    elif sys.platform == "darwin":
        return _macos_get_disk_queue()
    elif sys.platform == "win32":
        return _windows_get_disk_queue()
    else:
        logger.warning(f"不支持的平台: {sys.platform}")
        return None