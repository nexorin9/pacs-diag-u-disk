"""collector/system.py 单元测试。"""
import platform
from unittest.mock import patch

import pytest

from src.collector import system as system_mod


class TestGetCpuUsage:
    def test_returns_float_or_none(self):
        result = system_mod.get_cpu_usage()
        # 结果应为 float 或 None，不应抛异常
        assert result is None or isinstance(result, float)

    def test_in_valid_range_when_float(self):
        result = system_mod.get_cpu_usage()
        if result is not None:
            assert 0.0 <= result <= 100.0


class TestGetMemoryUsage:
    def test_returns_dict_or_none(self):
        result = system_mod.get_memory_usage()
        assert result is None or isinstance(result, dict)

    def test_has_expected_keys_when_dict(self):
        result = system_mod.get_memory_usage()
        if result is not None:
            assert "used_mb" in result
            assert "usage_percent" in result

    def test_values_in_valid_range(self):
        result = system_mod.get_memory_usage()
        if result is not None:
            assert result["used_mb"] >= 0
            assert 0.0 <= result["usage_percent"] <= 100.0


class TestGetLoadAverage:
    def test_returns_dict_or_none(self):
        result = system_mod.get_load_average()
        assert result is None or isinstance(result, dict)

    def test_has_expected_keys_when_dict(self):
        result = system_mod.get_load_average()
        if result is not None:
            assert "load1" in result
            assert "load5" in result
            assert "load15" in result

    def test_load1_le_load5_le_load15(self):
        result = system_mod.get_load_average()
        if result is not None:
            assert result["load1"] <= result["load5"]
            assert result["load5"] <= result["load15"]

    @pytest.mark.skipif(platform.system() == "Windows", reason="loadavg unavailable on Windows")
    @patch("src.collector.system.psutil.getloadavg", side_effect=Exception("mocked"))
    def test_fallback_on_exception(self, mock_loadavg):
        """异常时返回 None，不抛异常。"""
        result = system_mod.get_load_average()
        assert result is None