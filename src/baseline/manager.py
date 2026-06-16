"""Baseline Manager — 基线初始化、存储与对比."""
import logging
import os
from typing import Optional

from .storage import load_baseline, list_baselines, save_baseline
from .quantiles import compute_quantiles

logger = logging.getLogger(__name__)

# 默认分位数列表
DEFAULT_QUANTILES = [0.5, 0.9, 0.99]


class BaselineManager:
    """基线管理器：负责基线初始化、存储与对比。

    使用方式：
        bm = BaselineManager(baseline_dir="data/")
        bm.init_baseline(hostname="pacs-server-01", metrics_history=[...])
        result = bm.compare(hostname="pacs-server-01", current_metrics={...})
    """

    def __init__(self, baseline_dir: str = "data/"):
        self.baseline_dir = baseline_dir
        os.makedirs(self.baseline_dir, exist_ok=True)

    def init_baseline(
        self,
        hostname: str,
        metrics_history: list[dict],
        quantiles: list[float] | None = None,
    ) -> dict:
        """采集过去N天分位数建立基线。

        Args:
            hostname: 主机名
            metrics_history: 历史指标列表，每项为 dict，含 disk_iops / latency_ms / cache_hit_ratio 等
            quantiles: 要计算的分位数列表，默认 [0.5, 0.9, 0.99]

        Returns:
            dict: 基线数据（含各指标分位数）
        """
        if quantiles is None:
            quantiles = DEFAULT_QUANTILES

        if not metrics_history:
            raise ValueError("metrics_history 不能为空，请先采集数据建立基线")

        # 收集各指标列
        fields = ["read_iops", "write_iops", "latency_ms", "queue_length",
                  "cache_hit_ratio", "concurrent_queue", "active_connections",
                  "cpu_usage", "memory_usage_percent", "load1"]

        baseline_data = {}
        for field in fields:
            values = []
            for record in metrics_history:
                val = record.get(field)
                if val is not None:
                    try:
                        values.append(float(val))
                    except (TypeError, ValueError):
                        pass

            if values:
                baseline_data[field] = compute_quantiles(values, quantiles)
            else:
                baseline_data[field] = {q: None for q in quantiles}

        # 保存基线
        import time
        run_id = f"init_{hostname}_{int(time.time())}"
        save_baseline(run_id, hostname, baseline_data)
        logger.info("基线初始化完成，hostname=%s，记录数=%d", hostname, len(metrics_history))
        return baseline_data

    def compare(self, hostname: str, current_metrics: dict) -> dict:
        """当前指标 vs 基线返回偏离比例。

        Args:
            hostname: 主机名
            current_metrics: 当前采集的指标 dict

        Returns:
            dict: 各指标的偏离比例（正=变差，负=变好），以及是否首次运行无基线
        """
        existing = load_baseline(hostname)
        if existing is None:
            logger.warning("未找到基线，hostname=%s，将创建初始基线", hostname)
            return {
                "has_baseline": False,
                "deviations": {},
                "summary": "首次运行，无历史基线可比",
            }

        deviations = {}
        for field, current_val in current_metrics.items():
            if current_val is None:
                continue
            baseline_quantiles = existing.get("metrics", {}).get(field)
            if not baseline_quantiles:
                continue

            # 与 P90 基线对比（JSON 反序列化后 key 可能为字符串，统一尝试 float/int）
            p90 = baseline_quantiles.get(0.9)
            if p90 is None:
                p90 = baseline_quantiles.get("0.9")
            if p90 is not None and p90 > 0:
                deviation = (current_val - p90) / p90
                deviations[field] = round(deviation, 4)

        return {
            "has_baseline": True,
            "deviations": deviations,
            "summary": f"对比完成，共 {len(deviations)} 项指标偏离",
        }

    def get_or_init_baseline(self, hostname: str) -> Optional[dict]:
        """尝试加载基线，若不存在则返回 None（供调用方自行决定是否初始化）。"""
        return load_baseline(hostname)