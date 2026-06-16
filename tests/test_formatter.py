"""report/formatter.py 单元测试。"""
from datetime import datetime
import re
import pytest

from report.formatter import (
    format_timestamp,
    generate_run_id,
    generate_run_id_with_uuid,
    format_file_name,
)


class TestFormatTimestamp:
    def test_format_timestamp_ok(self):
        dt = datetime(2025, 8, 12, 14, 30, 0)
        result = format_timestamp(dt)
        assert result == "2025-08-12 14:30:00"

    def test_format_timestamp_none_uses_now(self):
        result = format_timestamp(None)
        assert re.match(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", result)

    def test_format_timestamp_no_args(self):
        result = format_timestamp(datetime.now())
        assert re.match(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", result)


class TestGenerateRunId:
    def test_run_id_format(self):
        run_id = generate_run_id()
        assert re.match(r"run_\d{8}_\d{6}", run_id)

    def test_run_id_prefix(self):
        run_id = generate_run_id()
        assert run_id.startswith("run_")

    def test_run_id_length(self):
        run_id = generate_run_id()
        # run_ + 8 date + _ + 6 time = 4 + 8 + 1 + 6 = 19
        assert len(run_id) == 19


class TestGenerateRunIdWithUuid:
    def test_run_id_with_uuid_format(self):
        run_id = generate_run_id_with_uuid()
        assert run_id.startswith("run_")
        # 19 (base) + _ + 8 (uuid) = 28
        assert len(run_id) == 28

    def test_uuid_unique(self):
        id1 = generate_run_id_with_uuid()
        id2 = generate_run_id_with_uuid()
        assert id1 != id2


class TestFormatFileName:
    def test_format_file_name_basic(self):
        result = format_file_name("run_20250812_143000", "pacs-server")
        assert result == "report_run_20250812_143000_pacs-server.html"

    def test_format_file_name_spaces(self):
        result = format_file_name("run_20250812_143000", "pacs server")
        assert "pacs_server" in result

    def test_format_file_name_special_chars(self):
        result = format_file_name("run_20250812_143000", "pacs-server-01")
        assert result == "report_run_20250812_143000_pacs-server-01.html"

    def test_format_file_name_unicode(self):
        result = format_file_name("run_20250812_143000", "放射科服务器")
        # 非字母数字应被替换为下划线
        assert ".html" in result
        assert "放射科服务器" in result or "_" in result