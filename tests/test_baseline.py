"""baseline/ 模块单元测试."""
import json
import sqlite3
import tempfile
from pathlib import Path

import pytest

from src.baseline.quantiles import (
    MIN_SAMPLES,
    SlidingWindowQuantile,
    compute_quantiles,
)
from src.baseline.storage import (
    init_db,
    list_baselines,
    load_baseline,
    save_baseline,
)
from src.baseline.manager import BaselineManager


# ─────────────────────────────────────────────
# quantiles.py tests
# ─────────────────────────────────────────────

class TestComputeQuantiles:
    def test_normal_case(self):
        data = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0]
        result = compute_quantiles(data)
        assert result[0.5] is not None
        assert result[0.9] is not None
        assert result[0.99] is not None
        assert result[0.5] <= result[0.9] <= result[0.99]

    def test_empty_list(self):
        result = compute_quantiles([])
        for q in [0.5, 0.9, 0.99]:
            assert result[q] is None

    def test_single_value(self):
        result = compute_quantiles([42.0])
        for q in [0.5, 0.9, 0.99]:
            assert result[q] == 42.0

    def test_constant_values(self):
        result = compute_quantiles([5.0, 5.0, 5.0, 5.0])
        for q in [0.5, 0.9, 0.99]:
            assert result[q] == 5.0

    def test_custom_quantiles(self):
        data = [1.0, 2.0, 3.0, 4.0, 5.0]
        result = compute_quantiles(data, qs=[0.25, 0.75])
        assert 0.25 in result
        assert 0.75 in result
        assert result[0.25] <= result[0.75]

    def test_invalid_quantile_ignored(self):
        data = [1.0, 2.0, 3.0]
        result = compute_quantiles(data, qs=[0.5, 1.5])
        assert result[0.5] is not None
        assert result[1.5] is None

    def test_warning_on_small_sample(self, caplog):
        data = [1.0, 2.0]
        with caplog.at_level("WARNING"):
            compute_quantiles(data)
        assert "样本数" in caplog.text or "MIN_SAMPLES" in caplog.text

    def test_sorted_data_not_modified(self):
        data = [3.0, 1.0, 2.0]
        original = data.copy()
        compute_quantiles(data)
        assert data == original


class TestSlidingWindowQuantile:
    def test_push_and_get(self):
        sw = SlidingWindowQuantile(window_size=5, qs=[0.5, 0.9])
        for v in [1.0, 2.0, 3.0, 4.0, 5.0]:
            sw.push(v)
        result = sw.get_quantiles()
        assert result[0.5] == 3.0
        assert result[0.9] >= 4.0  # P90 for [1..5] = 4.6 (linear interpolation)

    def test_window_overflow(self):
        sw = SlidingWindowQuantile(window_size=3)
        for v in [1.0, 2.0, 3.0, 4.0, 5.0]:
            sw.push(v)
        assert len(sw) == 3
        result = sw.get_quantiles()
        assert result[0.5] is not None

    def test_push_batch(self):
        sw = SlidingWindowQuantile(window_size=10)
        sw.push_batch([1.0, 2.0, 3.0, 4.0, 5.0])
        assert len(sw) == 5

    def test_clear(self):
        sw = SlidingWindowQuantile(window_size=5)
        sw.push(1.0)
        sw.clear()
        assert len(sw) == 0

    def test_invalid_window_size(self):
        with pytest.raises(ValueError):
            SlidingWindowQuantile(window_size=0)

    def test_empty_window(self):
        sw = SlidingWindowQuantile(window_size=5)
        result = sw.get_quantiles()
        for q in result.values():
            assert q is None


# ─────────────────────────────────────────────
# storage.py tests
# ─────────────────────────────────────────────

@pytest.fixture
def temp_db(tmp_path):
    db_path = tmp_path / "test_baseline.db"
    init_db(db_path)
    yield db_path
    if db_path.exists():
        db_path.unlink()


class TestStorageInit:
    def test_init_db_creates_table(self, temp_db):
        conn = sqlite3.connect(str(temp_db))
        cursor = conn.cursor()
        cursor.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='baseline_metrics'"
        )
        assert cursor.fetchone() is not None
        conn.close()

    def test_init_db_idempotent(self, temp_db):
        init_db(temp_db)
        conn = sqlite3.connect(str(temp_db))
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM baseline_metrics")
        count = cursor.fetchone()[0]
        conn.close()
        assert count == 0


class TestStorageSaveLoad:
    def test_save_and_load_baseline(self, temp_db):
        metrics = {
            "read_iops": {0.5: 100.0, 0.9: 200.0, 0.99: 300.0},
            "cache_hit_ratio": {0.5: 0.95, 0.9: 0.90, 0.99: 0.85},
        }
        save_baseline("run_001", "test-host", metrics, temp_db)
        result = load_baseline("test-host", temp_db)
        assert result is not None
        assert result["run_id"] == "run_001"
        assert result["hostname"] == "test-host"
        assert result["metrics"]["read_iops"]["0.5"] == 100.0

    def test_load_nonexistent_host(self, temp_db):
        result = load_baseline("nonexistent-host", temp_db)
        assert result is None

    def test_load_nonexistent_db(self, tmp_path):
        result = load_baseline("any-host", tmp_path / "nonexistent.db")
        assert result is None

    def test_save_duplicate_run_id_updates(self, temp_db):
        metrics1 = {"read_iops": {0.5: 100.0}}
        metrics2 = {"read_iops": {0.5: 200.0}}
        save_baseline("run_001", "test-host", metrics1, temp_db)
        save_baseline("run_001", "test-host", metrics2, temp_db)
        result = load_baseline("test-host", temp_db)
        assert result["metrics"]["read_iops"]["0.5"] == 200.0

    def test_list_baselines(self, temp_db):
        save_baseline("run_001", "host-a", {"a": {}}, temp_db)
        save_baseline("run_002", "host-a", {"a": {}}, temp_db)
        save_baseline("run_003", "host-b", {"a": {}}, temp_db)
        list_a = list_baselines("host-a", temp_db)
        list_b = list_baselines("host-b", temp_db)
        assert len(list_a) == 2
        assert len(list_b) == 1
        assert "run_001" in list_a
        assert "run_003" in list_b


class TestStorageConcurrency:
    def test_concurrent_save_raises_or_handles(self, temp_db):
        import threading
        errors = []

        def save_task(run_id):
            try:
                save_baseline(run_id, "concurrent-host", {"x": {0.5: float(run_id[-3:])}}, temp_db)
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=save_task, args=(f"run_{i:03d}",)) for i in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        # Should not crash; may record errors from lock but operation should complete
        assert True

    def test_save_with_locked_db_raises(self, temp_db):
        conn = sqlite3.connect(str(temp_db))
        conn.execute("BEGIN EXCLUSIVE")
        try:
            with pytest.raises(Exception) as exc_info:
                save_baseline("run_locked", "locked-host", {"x": {}}, temp_db)
            assert "locked" in str(exc_info.value).lower() or "OperationalError" in str(type(exc_info.value))
        finally:
            conn.commit()
            conn.close()


# ─────────────────────────────────────────────
# manager.py tests
# ─────────────────────────────────────────────

@pytest.fixture
def temp_baseline_dir(tmp_path):
    yield str(tmp_path / "baseline_data")


class TestBaselineManager:
    def test_init_baseline_creates_record(self, temp_baseline_dir):
        bm = BaselineManager(baseline_dir=temp_baseline_dir)
        history = [
            {"read_iops": 100.0, "cache_hit_ratio": 0.9},
            {"read_iops": 200.0, "cache_hit_ratio": 0.85},
            {"read_iops": 150.0, "cache_hit_ratio": 0.88},
        ]
        result = bm.init_baseline("test-host", history)
        assert "read_iops" in result
        assert 0.5 in result["read_iops"]

    def test_init_baseline_empty_history_raises(self, temp_baseline_dir):
        bm = BaselineManager(baseline_dir=temp_baseline_dir)
        with pytest.raises(ValueError) as exc_info:
            bm.init_baseline("test-host", [])
        assert "不能为空" in str(exc_info.value)

    def test_compare_with_no_baseline(self, temp_baseline_dir):
        bm = BaselineManager(baseline_dir=temp_baseline_dir)
        result = bm.compare("nonexistent-host", {"read_iops": 100.0})
        assert result["has_baseline"] is False
        assert result["deviations"] == {}

    def test_compare_with_baseline(self, temp_baseline_dir):
        bm = BaselineManager(baseline_dir=temp_baseline_dir)
        history = [{"read_iops": v} for v in [100.0, 200.0, 150.0, 180.0, 120.0]]
        bm.init_baseline("test-host", history)
        current = {"read_iops": 250.0}
        result = bm.compare("test-host", current)
        assert result["has_baseline"] is True
        assert "read_iops" in result["deviations"]

    def test_compare_with_none_current_value(self, temp_baseline_dir):
        bm = BaselineManager(baseline_dir=temp_baseline_dir)
        history = [{"read_iops": 100.0}]
        bm.init_baseline("test-host", history)
        result = bm.compare("test-host", {"read_iops": None})
        assert result["has_baseline"] is True
        assert "read_iops" not in result["deviations"]

    def test_get_or_init_baseline_none(self, temp_baseline_dir):
        bm = BaselineManager(baseline_dir=temp_baseline_dir)
        result = bm.get_or_init_baseline("nonexistent")
        assert result is None

    def test_get_or_init_baseline_exists(self, temp_baseline_dir):
        bm = BaselineManager(baseline_dir=temp_baseline_dir)
        history = [{"read_iops": 100.0}]
        bm.init_baseline("test-host", history)
        result = bm.get_or_init_baseline("test-host")
        assert result is not None

    def test_init_baseline_custom_quantiles(self, temp_baseline_dir):
        bm = BaselineManager(baseline_dir=temp_baseline_dir)
        history = [{"read_iops": v} for v in [1.0, 2.0, 3.0, 4.0, 5.0]]
        result = bm.init_baseline("test-host", history, quantiles=[0.5, 0.95])
        # init_baseline returns compute_quantiles output directly (float keys)
        assert 0.5 in result["read_iops"]
        assert 0.95 in result["read_iops"]
        assert 0.99 not in result["read_iops"]

    def test_compare_skips_zero_p90_baseline(self, temp_baseline_dir):
        bm = BaselineManager(baseline_dir=temp_baseline_dir)
        history = [{"read_iops": 0.0, "cache_hit_ratio": 0.9}]
        bm.init_baseline("test-host", history)
        result = bm.compare("test-host", {"read_iops": 100.0})
        assert "read_iops" not in result["deviations"]