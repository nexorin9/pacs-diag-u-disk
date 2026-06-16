"""
三根因概率计算与排序。

输入：DecisionTree.evaluate() 的输出
输出：排序后的根因列表 [{cause, prob, rank}]
"""

from typing import TypedDict


class RankedCause(TypedDict):
    cause: str
    prob: float
    rank: int


def compute_probabilities(decision_result: dict) -> list[RankedCause]:
    """
    根据决策树输出计算并排序根因概率。

    Args:
        decision_result: DecisionTree.evaluate() 的返回字典，包含：
            - cause: str，主因名称
            - probabilities: dict[str, float]，三根因概率（和不一定=1）
            - confidence: float，置信度

    Returns:
        按概率降序排列的根因列表，每项含 cause/prob/rank
    """
    prob_map: dict[str, float] = decision_result.get("probabilities", {})

    if not prob_map:
        return []

    # 归一化：确保三概率之和=1
    total = sum(prob_map.values())
    if total == 0:
        # 全零 → 均分
        normalized = {k: 1.0 / len(prob_map) for k in prob_map}
    else:
        normalized = {k: v / total for k, v in prob_map.items()}

    # 按概率降序排列
    sorted_causes = sorted(normalized.items(), key=lambda x: x[1], reverse=True)

    # 检测等价根因（两两概率差<0.1视为等价）
    # 平局处理：等价时按"偏离量"重新排序
    normalized_list = list(normalized.items())
    tie_groups = _find_tie_groups(normalized_list)

    if tie_groups:
        # 存在等价组，用偏离量打散
        ranked = _resolve_ties_with_deviation(
            normalized_list, tie_groups, decision_result
        )
    else:
        ranked = [
            {"cause": cause, "prob": prob, "rank": idx + 1}
            for idx, (cause, prob) in enumerate(sorted_causes)
        ]

    return ranked


def _find_tie_groups(
    probs: list[tuple[str, float]]
) -> list[list[str]]:
    """
    找出所有等价根因组（两两概率差<0.1）。
    返回等价组的列表，每组是一个根因名称列表。
    """
    n = len(probs)
    adj_matrix = []
    for i in range(n):
        row = []
        for j in range(n):
            if i == j:
                row.append(False)
            else:
                row.append(abs(probs[i][1] - probs[j][1]) < 0.1)
        adj_matrix.append(row)

    # 用并查集找连通分量
    parent = list(range(n))

    def find(x: int) -> int:
        if parent[x] != x:
            parent[x] = find(parent[x])
        return parent[x]

    def union(x: int, y: int):
        px, py = find(x), find(y)
        if px != py:
            parent[px] = py

    for i in range(n):
        for j in range(i + 1, n):
            if adj_matrix[i][j]:
                union(i, j)

    groups: dict[int, list[str]] = {}
    for i in range(n):
        g = find(i)
        if g not in groups:
            groups[g] = []
        groups[g].append(probs[i][0])

    # 只返回包含2个及以上成员的组
    return [g for g in groups.values() if len(g) >= 2]


def _resolve_ties_with_deviation(
    probs: list[tuple[str, float]],
    tie_groups: list[list[str]],
    decision_result: dict
) -> list[RankedCause]:
    """
    当存在等价根因时，用偏离量（deviation）打散排序。

    deviation 计算：
    - database_cache: cache_low_thresh - cache_hit_ratio（越低越偏离）
    - storage_media:  avg_latency_ms - latency_high_thresh（越高越偏离）
    - concurrent_write: queue_length - queue_high_thresh（越高越偏离）
    """
    THRESHOLDS = {
        "database_cache": 0.70,
        "storage_media": 50.0,
        "concurrent_write": 16,
    }

    # 计算每个根因的偏离量
    deviations: dict[str, float] = {}
    metrics = decision_result.get("_raw_metrics", {})

    for cause in dict(probs):
        if cause == "database_cache":
            val = metrics.get("cache_hit_ratio")
            if val is not None:
                deviations[cause] = THRESHOLDS["database_cache"] - val
        elif cause == "storage_media":
            val = metrics.get("avg_latency_ms")
            if val is not None:
                deviations[cause] = val - THRESHOLDS["storage_media"]
        elif cause == "concurrent_write":
            val = metrics.get("queue_length")
            if val is not None:
                deviations[cause] = val - THRESHOLDS["concurrent_write"]

    # 对于没有偏离量的，deviation=0
    for cause, _ in probs:
        if cause not in deviations:
            deviations[cause] = 0.0

    # 按 (prob, deviation) 降序排列
    sorted_causes = sorted(
        probs,
        key=lambda x: (x[1], deviations.get(x[0], 0.0)),
        reverse=True
    )

    return [
        {"cause": cause, "prob": prob, "rank": idx + 1}
        for idx, (cause, prob) in enumerate(sorted_causes)
    ]


def normalize_probabilities(prob_map: dict[str, float]) -> dict[str, float]:
    """
    将概率字典归一化，确保和=1。

    边界用例：
    - 空字典 → 返回空字典
    - 全零值 → 均分
    - 单项   → 返回 {k: 1.0}
    """
    if not prob_map:
        return {}

    total = sum(prob_map.values())
    if total == 0:
        return {k: 1.0 / len(prob_map) for k in prob_map}
    return {k: v / total for k, v in prob_map.items()}