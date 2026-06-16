"""collector/postgres.py 单元测试（mock pg_stat查询）。"""

import pytest
from unittest.mock import MagicMock, patch
import psycopg2

import sys
import os

# 将 src 目录加入 import 路径
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from collector import postgres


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


class MockConn:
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


# ─────────────────────────────────────────────
# configure / _get_connection 异常路径
# ─────────────────────────────────────────────

def test_configure_and_connection():
    """configure() 后 _get_connection() 应使用配置参数。"""
    postgres.configure({"host": "127.0.0.1", "port": 5432, "database": "test", "user": "u", "password": "p"})
    # 不真实连接（会跳过 connect_timeout），只要配置注入无异常即可
    assert postgres._db_config is not None


# ─────────────────────────────────────────────
# get_pg_cache_hit_ratio
# ─────────────────────────────────────────────

@patch.object(postgres, "_get_connection")
def test_cache_hit_ratio_ok(mock_get_conn):
    mock_get_conn.return_value = MockConn([(0.9562,)])
    ratio = postgres.get_pg_cache_hit_ratio()
    assert ratio is not None and 0.0 <= ratio <= 1.0


@patch.object(postgres, "_get_connection")
def test_cache_hit_ratio_null(mock_get_conn):
    mock_get_conn.return_value = MockConn([(None,)])
    assert postgres.get_pg_cache_hit_ratio() is None


@patch.object(postgres, "_get_connection")
def test_cache_hit_ratio_connection_error(mock_get_conn):
    mock_get_conn.side_effect = ConnectionError("timeout")
    assert postgres.get_pg_cache_hit_ratio() is None


@patch.object(postgres, "_get_connection")
def test_cache_hit_ratio_query_error(mock_get_conn):
    mock_get_conn.return_value = MockConn([(None,)])
    with patch.object(postgres, "logger"):
        # 模拟查询异常
        def raise_exc(*args, **kwargs):
            raise psycopg2.OperationalError("table not found")
        conn = MockConn([(None,)])
        conn.cursor = raise_exc
        mock_get_conn.return_value = conn
        assert postgres.get_pg_cache_hit_ratio() is None


# ─────────────────────────────────────────────
# get_pg_concurrent_queue
# ─────────────────────────────────────────────

@patch.object(postgres, "_get_connection")
def test_concurrent_queue_ok(mock_get_conn):
    mock_get_conn.return_value = MockConn([(5,)])
    assert postgres.get_pg_concurrent_queue() == 5


@patch.object(postgres, "_get_connection")
def test_concurrent_queue_zero(mock_get_conn):
    mock_get_conn.return_value = MockConn([(0,)])
    assert postgres.get_pg_concurrent_queue() == 0


@patch.object(postgres, "_get_connection")
def test_concurrent_queue_connection_error(mock_get_conn):
    mock_get_conn.side_effect = ConnectionError("host unreachable")
    assert postgres.get_pg_concurrent_queue() is None


# ─────────────────────────────────────────────
# get_pg_active_connections
# ─────────────────────────────────────────────

@patch.object(postgres, "_get_connection")
def test_active_connections_ok(mock_get_conn):
    mock_get_conn.return_value = MockConn([(12,)])
    assert postgres.get_pg_active_connections() == 12


@patch.object(postgres, "_get_connection")
def test_active_connections_zero(mock_get_conn):
    mock_get_conn.return_value = MockConn([(0,)])
    assert postgres.get_pg_active_connections() == 0


@patch.object(postgres, "_get_connection")
def test_active_connections_connection_error(mock_get_conn):
    mock_get_conn.side_effect = ConnectionError("auth failed")
    assert postgres.get_pg_active_connections() is None


@patch.object(postgres, "_get_connection")
def test_active_connections_query_error(mock_get_conn):
    conn = MockConn([(None,)])
    conn.cursor = MagicMock(side_effect=psycopg2.OperationalError("syntax error"))
    mock_get_conn.return_value = conn
    with patch.object(postgres, "logger"):
        assert postgres.get_pg_active_connections() is None


# ─────────────────────────────────────────────
# 降级路径：未配置
# ─────────────────────────────────────────────

def test_no_config_connection_error():
    """未调用 configure() 时应返回 None 并记录 warning。"""
    # 清除全局配置
    postgres._db_config = None
    with patch.object(postgres, "logger"):
        assert postgres.get_pg_cache_hit_ratio() is None
        assert postgres.get_pg_concurrent_queue() is None
        assert postgres.get_pg_active_connections() is None