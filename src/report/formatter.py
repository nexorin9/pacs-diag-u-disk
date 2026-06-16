"""报告格式化工具：时间戳、run_id、文件命名。"""
from datetime import datetime
import uuid


def format_timestamp(dt: datetime) -> str:
    """格式化时间戳为人类可读字符串。

    Args:
        dt: datetime 对象

    Returns:
        格式化字符串，格式：YYYY-MM-DD HH:MM:SS
    """
    if dt is None:
        dt = datetime.now()
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def generate_run_id() -> str:
    """生成唯一 run_id。

    Returns:
        run_id 格式：run_YYYYMMDD_HHMMSS
    """
    now = datetime.now()
    return f"run_{now.strftime('%Y%m%d_%H%M%S')}"


def generate_run_id_with_uuid() -> str:
    """生成带 UUID 后缀的唯一 run_id（避免并发冲突）。

    Returns:
        run_id 格式：run_YYYYMMDD_HHMMSS_<uuid_short>
    """
    run_id = generate_run_id()
    short_uuid = uuid.uuid4().hex[:8]
    return f"{run_id}_{short_uuid}"


def format_file_name(run_id: str, hostname: str) -> str:
    """生成报告文件名。

    Args:
        run_id: run_id 字符串
        hostname: 主机名

    Returns:
        报告文件名：report_<run_id>_<hostname>.html
        主机名中的非法字符会被替换为下划线
    """
    safe_hostname = "".join(c if c.isalnum() or c in "-_" else "_" for c in hostname)
    return f"report_{run_id}_{safe_hostname}.html"