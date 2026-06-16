"""
test_attributions.py — diagnose/attributions.py 单元测试
"""

import pytest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from diagnose.attributions import (
    generate_top_steps,
    get_investigation_checklist,
    get_all_causes,
    CAUSE_CHECKLIST,
)


class TestGenerateTopSteps:
    def test_database_cache_returns_5_steps(self):
        steps = generate_top_steps("database_cache", rank=1)
        assert len(steps) == 5
        assert all(s.startswith(("①", "②", "③", "④", "⑤")) for s in steps)

    def test_storage_media_returns_5_steps(self):
        steps = generate_top_steps("storage_media", rank=2)
        assert len(steps) == 5
        # 步骤描述中应包含 storage_media 特有的关键词
        text = " ".join(steps)
        assert "SSD" in text or "RAID" in text or "NAS" in text or "存储" in text

    def test_concurrent_write_returns_5_steps(self):
        steps = generate_top_steps("concurrent_write", rank=3)
        assert len(steps) == 5
        text = " ".join(steps)
        assert "max_connections" in text or "pg_stat_activity" in text

    def test_unknown_falls_back_to_unknown_checklist(self):
        steps = generate_top_steps("unknown", rank=1)
        assert len(steps) == 4  # unknown 有 4 条
        text = " ".join(steps)
        assert "基线" in text or "重新采集" in text

    def test_invalid_cause_falls_back_to_unknown(self):
        steps = generate_top_steps("nonexistent_cause", rank=1)
        assert len(steps) == 4  # 降级到 unknown


class TestGetInvestigationChecklist:
    def test_database_cache_has_both_fields(self):
        cl = get_investigation_checklist("database_cache")
        assert "check_points" in cl
        assert "commands" in cl
        assert len(cl["check_points"]) == 5
        assert len(cl["commands"]) == 4

    def test_storage_media_has_both_fields(self):
        cl = get_investigation_checklist("storage_media")
        assert "check_points" in cl
        assert "commands" in cl
        assert len(cl["check_points"]) == 5
        assert len(cl["commands"]) == 4

    def test_concurrent_write_has_both_fields(self):
        cl = get_investigation_checklist("concurrent_write")
        assert "check_points" in cl
        assert "commands" in cl

    def test_invalid_cause_falls_back_to_unknown(self):
        cl = get_investigation_checklist("invalid_cause")
        assert cl["check_points"] == CAUSE_CHECKLIST["unknown"]["check_points"]

    def test_commands_are_actionable(self):
        for cause in CAUSE_CHECKLIST:
            cl = get_investigation_checklist(cause)
            for cmd in cl["commands"]:
                assert cmd.startswith(("psql", "iostat", "hdparm", "cat", "smartctl", "date", "python", "timedatectl"))


class TestGetAllCauses:
    def test_returns_3_known_causes(self):
        causes = get_all_causes()
        assert len(causes) == 3
        assert "database_cache" in causes
        assert "storage_media" in causes
        assert "concurrent_write" in causes

    def test_unknown_not_in_all_causes(self):
        causes = get_all_causes()
        assert "unknown" not in causes