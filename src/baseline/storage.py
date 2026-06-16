"""SQLite基线库读写模块"""
import json
import logging
import sqlite3
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

DB_PATH = "baseline.db"


def get_db_path() -> Path:
    return Path(DB_PATH)


def init_db(db_path: Optional[Path] = None) -> None:
    """创建baseline_metrics表"""
    path = Path(db_path) if db_path else get_db_path()
    conn = sqlite3.connect(str(path), timeout=10)
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS baseline_metrics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id TEXT NOT NULL,
            hostname TEXT NOT NULL,
            created_at TEXT NOT NULL,
            metrics_json TEXT NOT NULL,
            UNIQUE(run_id, hostname)
        )
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_hostname ON baseline_metrics(hostname)
    """)
    conn.commit()
    conn.close()
    logger.info("baseline.db initialized at %s", path)


def save_baseline(
    run_id: str,
    hostname: str,
    metrics_dict: dict,
    db_path: Optional[Path] = None
) -> None:
    """存储分位数基线到SQLite"""
    path = Path(db_path) if db_path else get_db_path()
    if not path.exists():
        init_db(path)

    conn = sqlite3.connect(str(path), timeout=10)
    cursor = conn.cursor()
    metrics_json = json.dumps(metrics_dict, ensure_ascii=False)

    try:
        cursor.execute(
            """
            INSERT INTO baseline_metrics (run_id, hostname, created_at, metrics_json)
            VALUES (?, ?, datetime('now'), ?)
            """,
            (run_id, hostname, metrics_json)
        )
        conn.commit()
        logger.info("Baseline saved: run_id=%s, hostname=%s", run_id, hostname)
    except sqlite3.IntegrityError:
        cursor.execute(
            """
            UPDATE baseline_metrics
            SET created_at = datetime('now'), metrics_json = ?
            WHERE run_id = ? AND hostname = ?
            """,
            (metrics_json, run_id, hostname)
        )
        conn.commit()
        logger.info("Baseline updated: run_id=%s, hostname=%s", run_id, hostname)
    except sqlite3.OperationalError as e:
        conn.close()
        if "database is locked" in str(e):
            logger.error("Database locked: %s", e)
            raise
        raise
    finally:
        conn.close()


def load_baseline(hostname: str, db_path: Optional[Path] = None) -> Optional[dict]:
    """加载指定主机的最新基线"""
    path = Path(db_path) if db_path else get_db_path()
    if not path.exists():
        logger.warning("baseline.db not found at %s", path)
        return None

    conn = sqlite3.connect(str(path), timeout=10)
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT run_id, hostname, created_at, metrics_json
        FROM baseline_metrics
        WHERE hostname = ?
        ORDER BY created_at DESC
        LIMIT 1
        """,
        (hostname,)
    )
    row = cursor.fetchone()
    conn.close()

    if row is None:
        logger.warning("No baseline found for hostname=%s", hostname)
        return None

    run_id, host, created_at, metrics_json = row
    metrics = json.loads(metrics_json)
    return {
        "run_id": run_id,
        "hostname": host,
        "created_at": created_at,
        "metrics": metrics
    }


def list_baselines(hostname: str, db_path: Optional[Path] = None) -> list[str]:
    """列出指定主机的所有run_id"""
    path = Path(db_path) if db_path else get_db_path()
    if not path.exists():
        return []

    conn = sqlite3.connect(str(path), timeout=10)
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT run_id FROM baseline_metrics
        WHERE hostname = ?
        ORDER BY created_at DESC
        """,
        (hostname,)
    )
    rows = cursor.fetchall()
    conn.close()

    return [row[0] for row in rows]