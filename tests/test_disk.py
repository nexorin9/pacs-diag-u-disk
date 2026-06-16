"""
collector/disk.py 单元测试
覆盖三种 OS 路径: Linux / macOS / Windows
"""

import sys
import os
import unittest
from unittest.mock import patch, MagicMock

# 将 src 目录加入 sys.path 以便导入 collector 模块
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from collector import disk


class TestDiskLinux(unittest.TestCase):
    """Linux 路径测试"""

    @patch("builtins.open", create=True)
    def test_linux_get_iops(self, mock_open):
        mock_open.return_value.__enter__.return_value.readlines.return_value = [
            "   8       0 sda 1234 0 5678 1 910 0 111 0 222"
        ]

        result = disk._linux_get_disk_iops()
        self.assertIsNotNone(result)
        self.assertIn("read_iops", result)
        self.assertIn("write_iops", result)

    @patch("builtins.open", create=True)
    def test_linux_get_latency(self, mock_open):
        mock_open.return_value.__enter__.return_value.readlines.return_value = [
            "   8       0 sda 1234 0 5678 1 910 0 111 0 222"
        ]
        result = disk._linux_get_disk_latency()
        self.assertIsNotNone(result)
        self.assertIn("avg_latency_ms", result)

    @patch("builtins.open", create=True)
    def test_linux_get_queue(self, mock_open):
        mock_open.return_value.__enter__.return_value.readlines.return_value = [
            "   8       0 sda 1234 0 5678 1 910 0 111 0 222"
        ]
        result = disk._linux_get_disk_queue()
        self.assertIsNotNone(result)
        self.assertIn("queue_length", result)


class TestDiskMacOS(unittest.TestCase):
    """macOS 路径测试"""

    @patch("subprocess.run")
    def test_macos_get_iops(self, mock_run):
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout="Number of Reads: 12345\nNumber of Writes: 6789\n"
        )

        result = disk._macos_get_disk_iops()
        self.assertIsNotNone(result)
        self.assertEqual(result["read_iops"], 12345)
        self.assertEqual(result["write_iops"], 6789)

    def test_macos_latency_returns_none(self):
        """macOS 不支持延迟采集，返回 None"""
        result = disk._macos_get_disk_latency()
        self.assertIsNone(result)

    def test_macos_queue_returns_none(self):
        """macOS 不支持队列采集，返回 None"""
        result = disk._macos_get_disk_queue()
        self.assertIsNone(result)


class TestDiskWindows(unittest.TestCase):
    """Windows 路径测试"""

    @patch("psutil.disk_io_counters")
    def test_windows_get_iops_psutil(self, mock_counters):
        mock_counters.return_value = MagicMock(read_count=1000, write_count=500)
        result = disk._windows_get_disk_iops()
        self.assertIsNotNone(result)
        self.assertEqual(result["read_iops"], 1000)
        self.assertEqual(result["write_iops"], 500)

    @patch("psutil.disk_io_counters")
    def test_windows_get_latency(self, mock_counters):
        mock_counters.return_value = MagicMock(
            read_bytes=1024, write_bytes=512, read_time=100, write_time=50
        )
        result = disk._windows_get_disk_latency()
        self.assertIsNotNone(result)
        self.assertIn("avg_latency_ms", result)

    def test_windows_get_iops_pdh_returns_none_on_failure(self):
        """PDH 失败时返回 None，不抛异常"""
        with patch("ctypes.windll", side_effect=Exception("no pdh")):
            result = disk._windows_get_disk_iops_pdh()
            self.assertIsNone(result)


class TestDiskCrossOS(unittest.TestCase):
    """跨 OS 接口测试 (当前 Windows 环境)"""

    def test_get_disk_iops_returns_dict_or_none(self):
        result = disk.get_disk_iops()
        self.assertTrue(result is None or isinstance(result, dict))
        if result:
            self.assertIn("read_iops", result)
            self.assertIn("write_iops", result)

    def test_get_disk_latency_returns_dict_or_none(self):
        result = disk.get_disk_latency()
        self.assertTrue(result is None or isinstance(result, dict))
        if result:
            self.assertIn("avg_latency_ms", result)

    def test_get_disk_queue_returns_dict_or_none(self):
        result = disk.get_disk_queue()
        self.assertTrue(result is None or isinstance(result, dict))
        if result:
            self.assertIn("queue_length", result)


if __name__ == "__main__":
    unittest.main()