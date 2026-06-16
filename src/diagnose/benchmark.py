"""
diagnose/ 核心差异化模块基准测试：
读取 data/sample_disk_stats.json + sample_pg_stats.json（共2000条），
执行决策树对全部数据逐条推理，测量性能并验证输出正确性。
"""

import json
import time
import statistics
from pathlib import Path
from typing import Any

from diagnose.decision_tree import DecisionTree
from diagnose.probability import compute_probabilities


def load_sample_data(data_dir: Path) -> tuple[list[dict], list[dict]]:
    """加载合成样例数据。"""
    disk_stats = json.loads((data_dir / "sample_disk_stats.json").read_text(encoding="utf-8"))
    pg_stats = json.loads((data_dir / "sample_pg_stats.json").read_text(encoding="utf-8"))
    return disk_stats, pg_stats


def merge_metrics(disk_record: dict, pg_record: dict) -> dict:
    """
    将 disk_stats 与 pg_stats 按时间戳对齐后合并为决策树所需的指标字典。

    DecisionTree 需要的字段：
      - cache_hit_ratio   (来自 pg_stats)
      - avg_latency_ms   (来自 disk_stats.latency_ms)
      - queue_length     (来自 disk_stats.queue)
    """
    return {
        "cache_hit_ratio": pg_record.get("cache_hit_ratio"),
        "avg_latency_ms": disk_record.get("latency_ms"),
        "queue_length": disk_record.get("queue"),
    }


def validate_single_result(result: dict) -> list[str]:
    """
    验证单条决策树输出的合法性。
    返回错误列表（空==合法）。
    """
    errors = []
    probs = result.get("probabilities", {})

    # 1. 三概率之和 = 1（允许浮点误差 ±0.001）
    total = sum(probs.values())
    if abs(total - 1.0) > 0.001:
        errors.append(f"probabilities sum={total}, expected 1.0")

    # 2. 所有根因概率在 [0, 1] 区间
    for cause, prob in probs.items():
        if not (0.0 <= prob <= 1.0):
            errors.append(f"cause {cause} prob={prob} out of [0,1]")

    # 3. 必须包含三个根因
    expected_causes = {"database_cache", "storage_media", "concurrent_write"}
    if set(probs.keys()) != expected_causes:
        errors.append(f"missing causes: {expected_causes - set(probs.keys())}")

    # 4. compute_probabilities 输出 rank 1~3 且连续
    ranked = compute_probabilities(result)
    ranks = [r["rank"] for r in ranked]
    if sorted(ranks) != [1, 2, 3]:
        errors.append(f"ranks not 1/2/3: {ranks}")

    return errors


def run_benchmark(data_dir: Path) -> dict[str, Any]:
    """
    执行基准测试主流程。
    读取2000条合成数据，逐条推理，测量时间，验证正确性。
    返回 benchmark 结果字典。
    """
    disk_stats, pg_stats = load_sample_data(data_dir)

    n_disk = len(disk_stats)
    n_pg = len(pg_stats)
    # 按较短的长度截断（两条数据应等长）
    n = min(n_disk, n_pg)

    tree = DecisionTree()

    errors: list[dict] = []
    timings: list[float] = []
    cause_counts: dict[str, int] = {
        "database_cache": 0,
        "storage_media": 0,
        "concurrent_write": 0,
        "unknown": 0,
    }

    for i in range(n):
        disk_record = disk_stats[i]
        pg_record = pg_stats[i]
        metrics = merge_metrics(disk_record, pg_record)

        # 计时单次推理
        t0 = time.perf_counter()
        result = tree.evaluate(metrics)
        t1 = time.perf_counter()
        timings.append((t1 - t0) * 1000)  # ms

        # 验证输出
        validation_errors = validate_single_result(result)
        if validation_errors:
            errors.append({
                "index": i,
                "timestamp": disk_record.get("timestamp"),
                "errors": validation_errors,
            })

        # 统计根因分布
        primary = result.get("cause", "unknown")
        if primary in cause_counts:
            cause_counts[primary] += 1
        else:
            cause_counts["unknown"] += 1

    # 性能统计
    total_time_ms = sum(timings)
    avg_time_ms = statistics.mean(timings) if timings else 0.0
    p50_ms = statistics.median(timings) if timings else 0.0
    p99_ms = statistics.quantiles(timings, n=100)[98] if len(timings) > 2 else 0.0
    max_time_ms = max(timings) if timings else 0.0

    # 2000条 < 10秒 验证
    total_time_s = total_time_ms / 1000.0
    time_check_passed = total_time_s < 10.0

    benchmark_result = {
        "total_records": n,
        "total_time_s": round(total_time_s, 3),
        "avg_time_ms": round(avg_time_ms, 3),
        "p50_time_ms": round(p50_ms, 3),
        "p99_time_ms": round(p99_ms, 3),
        "max_time_ms": round(max_time_ms, 3),
        "time_check_passed": time_check_passed,
        "time_check_threshold_s": 10.0,
        "cause_distribution": cause_counts,
        "validation_errors": errors[:20],  # 最多保留20条错误样例
        "validation_error_count": len(errors),
        "validation_passed": len(errors) == 0,
    }

    return benchmark_result


def save_benchmark_result(result: dict, output_path: Path) -> None:
    """将 benchmark 结果写入 JSON 文件。"""
    output_path.write_text(
        json.dumps(result, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )


if __name__ == "__main__":
    import sys

    # 默认路径：从 src/diagnose/ 向上两级到项目根
    project_root = Path(__file__).resolve().parents[2]
    data_dir = project_root / "data"

    if len(sys.argv) > 1:
        data_dir = Path(sys.argv[1])

    print(f"Loading sample data from: {data_dir}")
    result = run_benchmark(data_dir)

    output_path = data_dir / "benchmark.json"
    save_benchmark_result(result, output_path)

    print(f"\n=== Benchmark Result ===")
    print(f"Total records:   {result['total_records']}")
    print(f"Total time:      {result['total_time_s']}s")
    print(f"Avg time/record: {result['avg_time_ms']}ms")
    print(f"P50:             {result['p50_time_ms']}ms")
    print(f"P99:             {result['p99_time_ms']}ms")
    print(f"Max:             {result['max_time_ms']}ms")
    print(f"Time <10s:       {result['time_check_passed']}")
    print(f"Validation:      {'PASS' if result['validation_passed'] else 'FAIL'} ({result['validation_error_count']} errors)")
    print(f"Cause dist:      {result['cause_distribution']}")
    print(f"\nResult saved to: {output_path}")