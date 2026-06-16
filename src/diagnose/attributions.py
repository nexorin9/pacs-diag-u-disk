"""
根因归因与 TopN 排查步骤生成。

根据三选一根因生成对应的排查步骤清单，供报告使用。
"""

from typing import TypedDict


class Checklist(TypedDict):
    check_points: list[str]
    commands: list[str]


# 各根因的排查步骤（按优先级排序，每条含检查点 + 命令）


CAUSE_CHECKLIST: dict[str, Checklist] = {
    "database_cache": {
        "check_points": [
            "1. 确认 PostgreSQL shared_buffers 配置是否低于物理内存的 25%",
            "2. 检查 pg_stat_bgwriter 的 checkpoints_req 值是否异常高（正常 < 100）",
            "3. 核对 pg_stat_database 的 blks_hit 命中率是否持续低于 95%",
            "4. 确认是否存在大表全表扫描占满共享缓冲区",
            "5. 检查 effective_cache_size 设置是否过小（建议 > 物理内存的 50%）",
        ],
        "commands": [
            "psql -c \"SELECT * FROM pg_stat_bgwriter WHERE slot_name IS NULL;\"",
            "psql -c \"SELECT datname, blks_hit, blks_read, 100*blks_hit::numeric/(blks_hit+blks_read) AS hit_ratio FROM pg_stat_database WHERE blks_read > 0 ORDER BY hit_ratio ASC;\"",
            "psql -c \"SHOW shared_buffers;\"",
            "psql -c \"SHOW effective_cache_size;\"",
        ],
    },
    "storage_media": {
        "check_points": [
            "1. 确认存储系统类型（SSD/HDD）及是否开启写缓存（write cache）",
            "2. 检查磁盘 IOPS 与延迟基准是否与采购合同一致（可用 hdparm -Tt 测试）",
            "3. 核对 PACS 影像单文件大小分布，确认随机读场景是否超出 HDD 处理能力",
            "4. 检查 RAID 控制器 BBWC（写缓存）是否启用及电容/电池状态",
            "5. 确认存储路径（NAS/SAN/DAS）的网络或接口带宽是否饱和",
        ],
        "commands": [
            "iostat -x 1 10  # 观察 %util 和 avgrq-sz",
            "hdparm -Tt /dev/sda  # 测读写速度",
            "cat /proc/diskstats | grep -v ' 0 0'  # Linux磁盘统计",
            "smartctl -a /dev/sda  # 检查磁盘健康（需root）",
        ],
    },
    "concurrent_write": {
        "check_points": [
            "1. 确认当前在线会诊/检查会话数是否超出历史基线峰值",
            "2. 检查 PostgreSQL max_connections 配置（默认 100 是否够用）",
            "3. 核对 pg_stat_activity 的 waiting 列是否出现大量等待事件",
            "4. 确认写入目标表是否触发频繁索引重建（ALTER TABLE）",
            "5. 检查是否存在批量导入任务在业务高峰期占用写入队列",
        ],
        "commands": [
            "psql -c \"SELECT state, count(*) FROM pg_stat_activity GROUP BY state;\"",
            "psql -c \"SELECT wait_event, wait_event_type, count(*) FROM pg_stat_activity WHERE state != 'idle' GROUP BY wait_event, wait_event_type;\"",
            "psql -c \"SHOW max_connections;\"",
            "psql -c \"SELECT schemaname, tablename, n_live_tup, n_dead_tup FROM pg_stat_user_tables ORDER BY n_dead_tup DESC LIMIT 10;\"",
        ],
    },
    "unknown": {
        "check_points": [
            "1. 采集数据缺失或全在正常范围，建议重新采集一次确认",
            "2. 确认采集时间是否落在业务低峰期（低峰期数据不能反映真实瓶颈）",
            "3. 检查系统时钟与 NTP 同步状态，时间偏差会导致指标错位",
            "4. 建议用 --init-baseline 重新建立基线后再诊断",
        ],
        "commands": [
            "date && timedatectl status",
            "python diagnose.py --init-baseline",
        ],
    },
}


def generate_top_steps(cause: str, rank: int) -> list[str]:
    """
    生成 TopN 排查步骤描述（供报告使用）。

    Args:
        cause: 根因名称（database_cache / storage_media / concurrent_write / unknown）
        rank:  排名（1=最可能，2=次之，3=第三）

    Returns:
        步骤描述列表，每条格式如 "① 检查 shared_buffers 配置..."
    """
    if cause not in CAUSE_CHECKLIST:
        cause = "unknown"

    checklist = CAUSE_CHECKLIST[cause]
    steps = []
    numeral = ("①", "②", "③", "④", "⑤")
    for i, point in enumerate(checklist["check_points"][:5]):
        steps.append(f"{numeral[i]} {point}")

    return steps


def get_investigation_checklist(cause: str) -> Checklist:
    """
    获取指定根因的完整排查清单。

    Args:
        cause: 根因名称

    Returns:
        含 check_points 和 commands 的字典
    """
    if cause not in CAUSE_CHECKLIST:
        cause = "unknown"

    return CAUSE_CHECKLIST[cause]


def get_all_causes() -> list[str]:
    """返回所有已知根因名称列表。"""
    return [k for k in CAUSE_CHECKLIST.keys() if k != "unknown"]