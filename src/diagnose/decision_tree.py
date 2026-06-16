"""
三指标决策树：缓存命中率↓ → 数据库缓存问题
                延迟↑       → 存储介质问题
                队列↑       → 并发写入问题
"""

import logging
import json
import os
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


class DecisionTree:
    """
    基于三个核心指标的根因诊断决策树。

    指标：
      - cache_hit_ratio: PostgreSQL 缓存命中率 (0~1，越低越可能=数据库缓存问题)
      - avg_latency_ms:  磁盘平均延迟 (ms，越高越可能=存储介质问题)
      - queue_length:    磁盘队列长度 (越高越可能=并发写入问题)
    """

    # 阈值（可由外部 config 覆盖）
    CACHE_HIT_RATIO_LOW = 0.70       # <70% 视为缓存命中率偏低
    LATENCY_HIGH_MS = 50             # >50ms 视为延迟偏高
    QUEUE_HIGH = 16                  # >16 视为队列拥塞

    def __init__(self,
                 cache_low_thresh: float = CACHE_HIT_RATIO_LOW,
                 latency_high_thresh: float = LATENCY_HIGH_MS,
                 queue_high_thresh: int = QUEUE_HIGH):
        self.cache_low_thresh = cache_low_thresh
        self.latency_high_thresh = latency_high_thresh
        self.queue_high_thresh = queue_high_thresh
        # 记录每步推理日志
        self._audit: list[dict] = []

    def reset_audit(self):
        self._audit.clear()

    def evaluate(self, metrics: dict) -> dict:
        """
        根据输入指标返回根因概率字典。

        Returns:
            {
                "cause": str,          # primary cause name
                "probabilities": {
                    "database_cache": float,
                    "storage_media":  float,
                    "concurrent_write": float,
                },
                "confidence": float,    # 0~1，主因置信度
                "audit": list[dict],   # 推理路径审计
                "flags": list[str],    # 触发的告警标记
                "missing_metrics": list[str],
            }
        """
        self.reset_audit()

        cache_hit = metrics.get("cache_hit_ratio")
        latency   = metrics.get("avg_latency_ms")
        queue     = metrics.get("queue_length")

        missing: list[str] = []
        if cache_hit is None:
            missing.append("cache_hit_ratio")
        if latency is None:
            missing.append("avg_latency_ms")
        if queue is None:
            missing.append("queue_length")

        flags: list[str] = []
        raw_scores: dict[str, float] = {
            "database_cache":  0.0,
            "storage_media":   0.0,
            "concurrent_write": 0.0,
        }

        # --- Step 1: cache_hit_ratio ---
        step_cache = {}
        if cache_hit is not None:
            if cache_hit < self.cache_low_thresh:
                raw_scores["database_cache"] += 1.0
                flags.append("CACHE_LOW")
                step_cache["verdict"] = "LOW"
            else:
                step_cache["verdict"] = "NORMAL"
            step_cache["value"] = cache_hit
            step_cache["threshold"] = self.cache_low_thresh
        else:
            step_cache["verdict"] = "MISSING"
        self._audit.append({"step": "cache_hit_ratio", **step_cache})

        # --- Step 2: avg_latency_ms ---
        step_lat = {}
        if latency is not None:
            if latency > self.latency_high_thresh:
                raw_scores["storage_media"] += 1.0
                flags.append("LATENCY_HIGH")
                step_lat["verdict"] = "HIGH"
            else:
                step_lat["verdict"] = "NORMAL"
            step_lat["value"] = latency
            step_lat["threshold"] = self.latency_high_thresh
        else:
            step_lat["verdict"] = "MISSING"
        self._audit.append({"step": "avg_latency_ms", **step_lat})

        # --- Step 3: queue_length ---
        step_queue = {}
        if queue is not None:
            if queue > self.queue_high_thresh:
                raw_scores["concurrent_write"] += 1.0
                flags.append("QUEUE_HIGH")
                step_queue["verdict"] = "HIGH"
            else:
                step_queue["verdict"] = "NORMAL"
            step_queue["value"] = queue
            step_queue["threshold"] = self.queue_high_thresh
        else:
            step_queue["verdict"] = "MISSING"
        self._audit.append({"step": "queue_length", **step_queue})

        # --- 处理缺失指标的降级推断 ---
        all_metrics_missing = len(missing) == 3
        if missing:
            degraded = self._degrade_inference(raw_scores, missing)
            self._audit.append({
                "step": "degrade_inference",
                "missing": missing,
                "adjusted_scores": degraded,
            })
            raw_scores = degraded

        # --- 归一化为概率 ---
        total = sum(raw_scores.values())
        if total == 0 or all_metrics_missing:
            # 全缺或无法判断 → 三因均分，主因未知
            probabilities = {k: 1.0 / 3 for k in raw_scores}
            primary_cause = "unknown"
            confidence = 0.0
            self._audit.append({
                "step": "normalize",
                "verdict": "all_normal_or_equivalence",
                "probabilities": probabilities,
            })
        else:
            probabilities = {k: v / total for k, v in raw_scores.items()}
            max_score = max(raw_scores.values())
            top_causes = [k for k, v in raw_scores.items() if v == max_score]
            if len(top_causes) > 1:
                # 分 deviation 量级打破平局：选偏离阈值最远的那个
                deviations = {}
                if cache_hit is not None:
                    deviations["database_cache"] = self.cache_low_thresh - cache_hit
                if latency is not None:
                    deviations["storage_media"] = latency - self.latency_high_thresh
                if queue is not None:
                    deviations["concurrent_write"] = queue - self.queue_high_thresh
                max_dev = max(v for k, v in deviations.items() if k in top_causes and v > 0)
                tied_dev = [k for k, v in deviations.items() if k in top_causes and v == max_dev]
                primary_cause = tied_dev[0] if len(tied_dev) == 1 else "unknown"
                confidence = 0.0 if primary_cause == "unknown" else raw_scores[primary_cause] / total
            else:
                primary_cause = top_causes[0]
                confidence = raw_scores[primary_cause] / total
            self._audit.append({
                "step": "normalize",
                "probabilities": probabilities,
                "primary_cause": primary_cause,
                "confidence": confidence,
            })

        # --- 等价根因检测（两两概率差<0.1视为等价） ---
        equiv_pairs = []
        causes = list(probabilities.keys())
        for i in range(len(causes)):
            for j in range(i + 1, len(causes)):
                if abs(probabilities[causes[i]] - probabilities[causes[j]]) < 0.1:
                    equiv_pairs.append((causes[i], causes[j]))
        if equiv_pairs:
            self._audit.append({
                "step": "equivalence_check",
                "equivalent_pairs": equiv_pairs,
            })

        return {
            "cause": primary_cause,
            "probabilities": probabilities,
            "confidence": confidence,
            "audit": list(self._audit),
            "flags": flags,
            "missing_metrics": missing,
        }

    def persist_audit_log(self, run_id: str, hostname: str, logs_dir: str = "logs") -> str:
        """
        将当前内存中的推理审计日志写入磁盘。

        Args:
            run_id:     运行批次号，如 run_20260616_101441
            hostname:   目标主机名
            logs_dir:   日志目录（相对于项目根）

        Returns:
            写入的日志文件路径
        """
        if not self._audit:
            logger.warning("审计日志为空，跳过写入")
            return ""

        # 确保 logs 目录存在（U盘场景下须持久化）
        logs_path = Path(logs_dir)
        logs_path.mkdir(parents=True, exist_ok=True)

        filename = f"diagnose_{run_id}_{hostname}.jsonl"
        filepath = logs_path / filename

        # JSON Lines 格式：每行一条审计记录
        with open(filepath, "a", encoding="utf-8") as f:
            for entry in self._audit:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")

        logger.info(f"审计日志已写入: {filepath}")
        return str(filepath)

    def _degrade_inference(self, scores: dict, missing: list[str]) -> dict:
        """
        部分指标缺失时的降级推断：
        - 缺失 cache_hit_ratio → 提高 storage_media 和 concurrent_write 的相对权重
        - 缺失 latency         → 提高 database_cache 和 concurrent_write 的相对权重
        - 缺失 queue           → 提高 database_cache 和 storage_media 的相对权重
        """
        adjusted = dict(scores)
        boost_map = {
            "cache_hit_ratio": ["storage_media", "concurrent_write"],
            "avg_latency_ms":  ["database_cache", "concurrent_write"],
            "queue_length":    ["database_cache", "storage_media"],
        }
        for metric in missing:
            targets = boost_map.get(metric, [])
            for t in targets:
                adjusted[t] += 0.5

        # 如果所有得分仍为0（初次运行无基线），给一个中性基线
        if all(v == 0 for v in adjusted.values()):
            adjusted = {k: 1.0 for k in scores}

        return adjusted

    def evaluate_with_thresholds(self, metrics: dict) -> dict:
        """
        兼容旧接口，内部委托给 evaluate()。
        """
        return self.evaluate(metrics)