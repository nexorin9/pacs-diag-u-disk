"""PostgreSQL指标采集模块。

采集PostgreSQL指标：缓存命中率、并发队列、活动连接数。
院内部署时通过 config.yaml 配置数据库连接信息。
"""

import logging
import math
from typing import Optional

import psycopg2

logger = logging.getLogger(__name__)

# 全局连接配置（由 diagnose.py 在运行时注入）
_db_config: Optional[dict] = None


def configure(db_config: dict) -> None:
    """配置数据库连接参数。

    Args:
        db_config: 包含 host, port, database, user, password 的字典
    """
    global _db_config
    _db_config = db_config


def _get_connection(timeout: float = 5.0):
    """建立数据库连接（带超时保护）。

    Args:
        timeout: 连接超时秒数

    Returns:
        psycopg2.connection

    Raises:
        ConnectionError: 连接不可用时
    """
    if _db_config is None:
        raise ConnectionError("PostgreSQL未配置，请先调用 configure()")
    try:
        conn = psycopg2.connect(
            host=_db_config.get("host", "localhost"),
            port=_db_config.get("port", 5432),
            dbname=_db_config.get("database", "postgres"),
            user=_db_config.get("user", "postgres"),
            password=_db_config.get("password", ""),
            connect_timeout=timeout,
        )
        return conn
    except psycopg2.OperationalError as e:
        raise ConnectionError(f"PostgreSQL连接失败: {e}") from e


def get_pg_cache_hit_ratio() -> Optional[float]:
    """查询缓存命中率（pg_stat_bgwriter）。

    Returns:
        缓存命中率（0.0~1.0），不可用时返回 None
    """
    try:
        conn = _get_connection()
    except ConnectionError as e:
        logger.warning("PostgreSQL连接不可用: %s", e)
        return None

    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT
                    CASE
                        WHEN (blks_hit + blks_read) = 0 THEN NULL
                        ELSE ROUND(blks_hit::numeric / (blks_hit + blks_read), 4)
                    END AS cache_hit_ratio
                FROM pg_stat_bgwriter
                LIMIT 1;
            """)
            row = cur.fetchone()
            conn.close()
            if row is None or row[0] is None:
                return None
            val = float(row[0])
            return val if not math.isnan(val) else None
    except Exception as e:
        logger.warning("查询缓存命中率失败: %s", e)
        return None


def get_pg_concurrent_queue() -> Optional[int]:
    """查询并发等待队列长度（pg_stat_activity）。

    等待中的事务数量（state != 'idle' 且 wait_event_type IS NOT NULL）。

    Returns:
        并发等待队列长度，不可采集时返回 None
    """
    try:
        conn = _get_connection()
    except ConnectionError as e:
        logger.warning("PostgreSQL连接不可用: %s", e)
        return None

    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT COUNT(*)::int
                FROM pg_stat_activity
                WHERE state != 'idle'
                  AND wait_event_type IS NOT NULL;
            """)
            row = cur.fetchone()
            conn.close()
            if row is None:
                return None
            return int(row[0])
    except Exception as e:
        logger.warning("查询并发队列失败: %s", e)
        return None


def get_pg_active_connections() -> Optional[int]:
    """查询活动连接数（pg_stat_activity）。

    非 idle 状态的连接总数。

    Returns:
        活动连接数，不可采集时返回 None
    """
    try:
        conn = _get_connection()
    except ConnectionError as e:
        logger.warning("PostgreSQL连接不可用: %s", e)
        return None

    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT COUNT(*)::int
                FROM pg_stat_activity
                WHERE state != 'idle';
            """)
            row = cur.fetchone()
            conn.close()
            if row is None:
                return None
            return int(row[0])
    except Exception as e:
        logger.warning("查询活动连接数失败: %s", e)
        return None