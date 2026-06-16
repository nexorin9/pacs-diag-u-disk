"""
诊断引擎边界与异常用例处理。

覆盖场景：
- zero_value:  所有指标为零（设备离线/采集失败）
- equivalence: 三根因概率相近时的平局裁决
- missing_metric: 部分指标缺失时的推断降级
- all_normal:   所有指标正常但用户仍怀疑性能问题
"""

import logging
from typing import TypedDict

from .probability import compute_probabilities, normalize_probabilities

logger = logging.getLogger(__name__)


class EdgeCaseResult(TypedDict):
    case: str
    verdict: str
    cause: str
    probabilities: dict[str, float]
    confidence: float
    rank: list[dict]
    message: str


# 等价概率差阈值（与 probability.py 保持一致）
_TIE_THRESHOLD = 0.1


def handle_zero_value(metrics: dict, thresholds: dict | None = None) -> EdgeCaseResult:
    """
    所有指标为零 → 设备离线或采集失败。

    策略：返回三因均分（各 1/3），主因标为 unknown，confidence=0，
    并附加引导信息建议检查硬件和采集脚本。
    """
    default_thresholds = {
        "cache_hit_ratio": 0.70,
        "avg_latency_ms": 50.0,
        "queue_length": 16,
    }
    thresh = thresholds or default_thresholds

    # 判断哪些指标为零
    zero_metrics = []
    for key in ("cache_hit_ratio", "avg_latency_ms", "queue_length"):
        val = metrics.get(key)
        if val is None or val == 0:
            zero_metrics.append(key)

    prob_map = {"database_cache": 1.0 / 3, "storage_media": 1.0 / 3, "concurrent_write": 1.0 / 3}

    ranked = compute_probabilities({
        "cause": "unknown",
        "probabilities": prob_map,
        "_raw_metrics": metrics,
    })

    message = (
        "所有指标均为零值或 None，疑似设备离线或采集脚本执行失败。"
        "建议：(1) 检查磁盘/存储设备是否在线；(2) 确认采集脚本有执行权限；(3) 查看采集日志。"
    )

    return EdgeCaseResult(
        case="zero_value",
        verdict="DEAD_DEVICE",
        cause="unknown",
        probabilities=prob_map,
        confidence=0.0,
        rank=ranked,
        message=message,
    )


def handle_equivalence(
    probabilities: dict[str, float],
    metrics: dict,
    thresholds: dict | None = None,
) -> EdgeCaseResult:
    """
    顶部根因概率相近时（头部两两差 < 0.1）的平局裁决。

    策略：先找出概率最高的根因（可能有多个），仅当头部之间两两差 < 0.1 时
    才触发平局裁决；计算各根因的偏离量（deviation），偏离量最大者胜出；
    若偏离量也相近则主因标为 unknown。
    """
    default_thresholds = {
        "cache_hit_ratio": 0.70,
        "avg_latency_ms": 50.0,
        "queue_length": 16,
    }
    thresh = thresholds or default_thresholds

    causes = list(probabilities.keys())

    # 找出概率最高的根因（可能有多个）
    max_prob = max(probabilities.values())
    top_causes = [c for c in causes if abs(probabilities[c] - max_prob) < _TIE_THRESHOLD]

    # 仅当头部之间两两差 < 0.1 时才视为等价
    if len(top_causes) < 2:
        return EdgeCaseResult(
            case="equivalence",
            verdict="NOT_EQUIVALENT",
            cause="",
            probabilities=probabilities,
            confidence=0.0,
            rank=[],
            message="",
        )

    # 头部之间逐一比较差值
    equiv_pairs = []
    for i in range(len(top_causes)):
        for j in range(i + 1, len(top_causes)):
            if abs(probabilities[top_causes[i]] - probabilities[top_causes[j]]) < _TIE_THRESHOLD:
                equiv_pairs.append((top_causes[i], top_causes[j]))

    if not equiv_pairs:
        return EdgeCaseResult(
            case="equivalence",
            verdict="NOT_EQUIVALENT",
            cause="",
            probabilities=probabilities,
            confidence=0.0,
            rank=[],
            message="",
        )

    # 计算偏离量
    deviations: dict[str, float] = {}
    cache_hit = metrics.get("cache_hit_ratio")
    latency = metrics.get("avg_latency_ms")
    queue = metrics.get("queue_length")

    for cause in causes:
        if cause == "database_cache":
            val = cache_hit
            deviations[cause] = (thresh["cache_hit_ratio"] - val) if val is not None else 0.0
        elif cause == "storage_media":
            val = latency
            deviations[cause] = (val - thresh["avg_latency_ms"]) if val is not None else 0.0
        elif cause == "concurrent_write":
            val = queue
            deviations[cause] = (val - thresh["queue_length"]) if val is not None else 0.0

    # 仅在头部中找最大偏离量
    top_dev = max(deviations[c] for c in top_causes)
    tied = [c for c in top_causes if deviations[c] == top_dev]

    if len(tied) == 1:
        winner = tied[0]
        verdict = "TIE_RESOLVED"
        message = (
            f"顶部根因 {top_causes} 概率相近（差值 < {_TIE_THRESHOLD}），"
            f"以偏离量打破平局：{winner}（偏离量 {top_dev:.3f}）"
        )
    else:
        winner = "unknown"
        verdict = "TIE_UNRESOLVABLE"
        message = (
            f"顶部根因概率相近且偏离量相同，无法裁决。"
            f"建议补充更多指标后重新诊断。"
        )

    ranked = compute_probabilities({
        "cause": winner,
        "probabilities": probabilities,
        "_raw_metrics": metrics,
    })

    return EdgeCaseResult(
        case="equivalence",
        verdict=verdict,
        cause=winner,
        probabilities=probabilities,
        confidence=0.0,
        rank=ranked,
        message=message,
    )


def handle_missing_metric(
    metrics: dict,
    missing: list[str],
    thresholds: dict | None = None,
) -> EdgeCaseResult:
    """
    部分指标缺失时的推断降级。

    策略：与 DecisionTree._degrade_inference 保持一致的权重提升逻辑，
    返回降级推断后的概率分布，并说明哪些根因被相对放大。
    """
    default_thresholds = {
        "cache_hit_ratio": 0.70,
        "avg_latency_ms": 50.0,
        "queue_length": 16,
    }
    thresh = thresholds or default_thresholds

    raw_scores = {"database_cache": 0.0, "storage_media": 0.0, "concurrent_write": 0.0}

    boost_map = {
        "cache_hit_ratio": ["storage_media", "concurrent_write"],
        "avg_latency_ms": ["database_cache", "concurrent_write"],
        "queue_length": ["database_cache", "storage_media"],
    }

    boosted_causes: list[str] = []
    for metric in missing:
        targets = boost_map.get(metric, [])
        for t in targets:
            raw_scores[t] += 0.5
            if t not in boosted_causes:
                boosted_causes.append(t)

    # 若全为0，给中性基线
    if all(v == 0 for v in raw_scores.values()):
        raw_scores = {k: 1.0 for k in raw_scores}

    prob_map = normalize_probabilities(raw_scores)

    ranked = compute_probabilities({
        "cause": "unknown",
        "probabilities": prob_map,
        "_raw_metrics": metrics,
    })

    missing_str = ", ".join(missing) if missing else "无"
    boosted_str = ", ".join(boosted_causes) if boosted_causes else "无"

    message = (
        f"缺失指标：[{missing_str}]。"
        f"降级推断：相对提升 [{boosted_str}] 的权重。"
        f"结论仅供参考，建议补充缺失指标后重新诊断。"
    )

    return EdgeCaseResult(
        case="missing_metric",
        verdict="DEGRADED",
        cause="unknown",
        probabilities=prob_map,
        confidence=0.0,
        rank=ranked,
        message=message,
    )


def handle_all_normal(
    metrics: dict,
    thresholds: dict | None = None,
) -> EdgeCaseResult:
    """
    所有指标均在正常范围内，但用户仍怀疑性能问题。

    策略：返回三因均分，提示可能存在"安静型瓶颈"
    （如周期性批任务、内存泄漏、间歇性网络抖动等传统指标难捕捉的问题）。
    """
    default_thresholds = {
        "cache_hit_ratio": 0.70,
        "avg_latency_ms": 50.0,
        "queue_length": 16,
    }
    thresh = thresholds or default_thresholds

    prob_map = {"database_cache": 1.0 / 3, "storage_media": 1.0 / 3, "concurrent_write": 1.0 / 3}

    ranked = compute_probabilities({
        "cause": "unknown",
        "probabilities": prob_map,
        "_raw_metrics": metrics,
    })

    message = (
        "所有指标均在正常阈值内，但仍存在性能问题。"
        "可能原因：安静型瓶颈（周期性批任务、内存轻微泄漏、"
        "间歇性网络抖动、配置不当的连接池等）。"
        "建议：(1) 拉长观察周期（建议 24h+）获取趋势数据；"
        "(2) 检查历史基线是否有退化；(3) 查看应用层日志中的超时记录。"
    )

    return EdgeCaseResult(
        case="all_normal",
        verdict="SUSPECT_SILENT_BOTTLENECK",
        cause="unknown",
        probabilities=prob_map,
        confidence=0.0,
        rank=ranked,
        message=message,
    )


def detect_edge_case(
    metrics: dict,
    probabilities: dict[str, float] | None = None,
) -> str | None:
    """
    根据指标（和可选的概率）快速检测属于哪种边界用例。

    Args:
        metrics: 原始指标字典
        probabilities: 可选；传入时可额外检测概率等价边界用例

    Returns:
        "zero_value" | "all_normal" | "missing_metric" | "equivalence" | None
    """
    cache_hit = metrics.get("cache_hit_ratio")
    latency = metrics.get("avg_latency_ms")
    queue = metrics.get("queue_length")

    # zero_value: 三个指标全为 0 或 None
    all_zero = (
        (cache_hit is None or cache_hit == 0)
        and (latency is None or latency == 0)
        and (queue is None or queue == 0)
    )
    if all_zero:
        return "zero_value"

    # missing_metric
    missing = []
    if cache_hit is None:
        missing.append("cache_hit_ratio")
    if latency is None:
        missing.append("avg_latency_ms")
    if queue is None:
        missing.append("queue_length")
    if missing:
        return "missing_metric"

    # all_normal: 三个指标全在正常范围内
    thresh = {
        "cache_hit_ratio": 0.70,
        "avg_latency_ms": 50.0,
        "queue_length": 16,
    }
    cache_ok = cache_hit is not None and cache_hit >= thresh["cache_hit_ratio"]
    latency_ok = latency is not None and latency <= thresh["avg_latency_ms"]
    queue_ok = queue is not None and queue <= thresh["queue_length"]

    if cache_ok and latency_ok and queue_ok:
        return "all_normal"

    # equivalence: 顶部根因两两概率差 < 0.1（仅当 probabilities 传入时）
    if probabilities is not None and len(probabilities) >= 2:
        probs = list(probabilities.values())
        max_prob = max(probs)
        top_probs = [p for p in probs if abs(p - max_prob) < _TIE_THRESHOLD]
        if len(top_probs) >= 2:
            # 检查顶部之间两两差
            sorted_top = sorted(top_probs, reverse=True)
            all_close = all(
                abs(sorted_top[i] - sorted_top[i + 1]) < _TIE_THRESHOLD
                for i in range(len(sorted_top) - 1)
            )
            if all_close and len(sorted_top) == len(top_probs):
                return "equivalence"

    return None


def process_edge_case(metrics: dict, probabilities: dict[str, float]) -> EdgeCaseResult | None:
    """
    主入口：检测并处理边界用例。

    Args:
        metrics: 原始指标字典
        probabilities: DecisionTree.evaluate() 返回的概率字典

    Returns:
        EdgeCaseResult 或 None（无需边界处理）
    """
    case = detect_edge_case(metrics, probabilities)

    if case == "zero_value":
        return handle_zero_value(metrics)
    elif case == "all_normal":
        return handle_all_normal(metrics)
    elif case == "missing_metric":
        missing = [
            k for k in ("cache_hit_ratio", "avg_latency_ms", "queue_length")
            if metrics.get(k) is None
        ]
        return handle_missing_metric(metrics, missing)
    elif case == "equivalence":
        return handle_equivalence(probabilities, metrics)
    else:
        return None