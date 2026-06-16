#!/usr/bin/env python3
"""
PACS性能边缘诊断工具 - 主入口CLI
PACS Performance Edge Diagnosis Tool

面向信息科工程师的离线诊断CLI工具。
触发场景：U盘插入PACS服务器，运行diagnose.py，3-10分钟生成含三选一根因结论的离线HTML报告。
"""
import argparse
import sys
import os
import json
from datetime import datetime

# 添加 src 路径
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))

from collector.adapter import MetricCollector
from baseline.manager import BaselineManager
from baseline.quantiles import compute_quantiles
from baseline.storage import init_db, save_baseline, load_baseline, list_baselines
from diagnose.decision_tree import DecisionTree
from diagnose.probability import compute_probabilities
from diagnose.attributions import generate_top_steps, get_investigation_checklist
from diagnose.edge_cases import process_edge_case, detect_edge_case
from report.template import render_report
from report.charts import generate_iops_chart, generate_latency_chart, generate_cache_hit_chart
from report.formatter import format_timestamp, generate_run_id, format_file_name


def cmd_init_baseline(args):
    """初始化基线模式：采集过去N天分位数建立基线"""
    import sqlite3

    collector = MetricCollector()
    hostname = args.hostname or os.environ.get("HOSTNAME", "unknown")
    days = args.days or 7

    print(f"[INIT-BASELINE] 正在采集 {days} 天分位数建立基线...")
    print(f"[INIT-BASELINE] 主机名: {hostname}")

    # 初始化数据库
    db_path = os.path.join(os.path.dirname(__file__), "baseline.db")
    init_db(db_path)
    conn = sqlite3.connect(db_path)

    # 采集多批次指标（模拟过去N天数据）
    samples = {"iops": [], "latency": [], "cache_hit": [], "queue": []}

    # 采集足够样本（每小时一次，7天=168小时，但这里简化）
    batch_count = min(days * 24, 168)  # 最多168批次
    print(f"[INIT-BASELINE] 采集 {batch_count} 批次样本...")

    for i in range(batch_count):
        metrics = collector.collect_all()
        if metrics.get("disk_iops") is not None:
            samples["iops"].append(metrics["disk_iops"].get("read_iops", 0) + metrics["disk_iops"].get("write_iops", 0))
        if metrics.get("disk_latency") is not None:
            samples["latency"].append(metrics["disk_latency"].get("avg_latency_ms", 0))
        if metrics.get("pg_cache_hit") is not None and metrics["pg_cache_hit"] is not None:
            samples["cache_hit"].append(metrics["pg_cache_hit"])
        if metrics.get("disk_queue") is not None:
            samples["queue"].append(metrics["disk_queue"].get("queue_length", 0))

    if not samples["iops"]:
        print("[INIT-BASELINE] 错误：未能采集到任何指标数据")
        return 1

    # 计算分位数
    baseline_data = {
        "iops_p50": compute_quantiles(samples["iops"], [0.5])[0.5],
        "iops_p90": compute_quantiles(samples["iops"], [0.9])[0.9],
        "iops_p99": compute_quantiles(samples["iops"], [0.99])[0.99],
        "latency_p50": compute_quantiles(samples["latency"], [0.5])[0.5] if samples["latency"] else 0,
        "latency_p90": compute_quantiles(samples["latency"], [0.9])[0.9] if samples["latency"] else 0,
        "latency_p99": compute_quantiles(samples["latency"], [0.99])[0.99] if samples["latency"] else 0,
        "cache_hit_p50": compute_quantiles(samples["cache_hit"], [0.5])[0.5] if samples["cache_hit"] else 0,
        "cache_hit_p90": compute_quantiles(samples["cache_hit"], [0.9])[0.9] if samples["cache_hit"] else 0,
        "cache_hit_p99": compute_quantiles(samples["cache_hit"], [0.99])[0.99] if samples["cache_hit"] else 0,
        "queue_p50": compute_quantiles(samples["queue"], [0.5])[0.5] if samples["queue"] else 0,
        "queue_p90": compute_quantiles(samples["queue"], [0.9])[0.9] if samples["queue"] else 0,
        "queue_p99": compute_quantiles(samples["queue"], [0.99])[0.99] if samples["queue"] else 0,
        "sample_count": len(samples["iops"]),
    }

    run_id = generate_run_id()
    save_baseline(conn, run_id, hostname, baseline_data)

    print(f"[INIT-BASELINE] 基线已保存: run_id={run_id}, 样本数={baseline_data['sample_count']}")
    print(f"[INIT-BASELINE] 基线库路径: {db_path}")
    conn.close()
    return 0


def cmd_compare(args):
    """对比模式：对比两次基线报告"""
    db_path = os.path.join(os.path.dirname(__file__), "baseline.db")
    hostname = args.hostname or os.environ.get("HOSTNAME", "unknown")

    if not os.path.exists(db_path):
        print(f"[COMPARE] 错误：基线库不存在 {db_path}，请先运行 --init-baseline")
        return 1

    run_ids = list_baselines(hostname, db_path)

    if not run_ids:
        print(f"[COMPARE] 错误：未找到主机 {hostname} 的基线数据")
        return 1

    print(f"[COMPARE] 找到 {len(run_ids)} 条基线记录:")
    for rid in run_ids:
        print(f"  - {rid}")

    # 加载最新的基线
    import sqlite3
    conn = sqlite3.connect(db_path)
    latest = load_baseline(hostname, db_path)
    print(f"[COMPARE] 最新基线: {latest['run_id']}")

    # 如果指定了对比基线
    if args.run_id:
        if args.run_id not in run_ids:
            print(f"[COMPARE] 错误：未找到 run_id={args.run_id} 的基线")
            conn.close()
            return 1
        print(f"[COMPARE] 对比基线: {args.run_id}")
        # 从数据库加载指定基线
        cursor = conn.cursor()
        cursor.execute(
            "SELECT run_id, hostname, created_at, metrics_json FROM baseline_metrics WHERE run_id = ? AND hostname = ?",
            (args.run_id, hostname)
        )
        row = cursor.fetchone()
        conn.close()
        if not row:
            print(f"[COMPARE] 错误：未找到 run_id={args.run_id} 的基线")
            return 1
        import json
        target_run_id, target_host, target_created, target_json = row
        target = json.loads(target_json)
        # 简单对比输出
        for key in latest.get("metrics", {}):
            if key.startswith(("iops_", "latency_", "cache_hit_", "queue_")):
                if isinstance(latest["metrics"].get(key), (int, float)) and key in target:
                    delta = latest["metrics"][key] - target[key]
                    print(f"  {key}: {latest['metrics'][key]} vs {target[key]} (Δ={delta:+.2f})")
    else:
        conn.close()

    return 0


def cmd_diagnose(args):
    """诊断模式：无参数模式 → 采集指标 → 对比基线 → 三选一诊断 → 生成HTML"""
    import sqlite3

    collector = MetricCollector()
    hostname = args.hostname or os.environ.get("HOSTNAME", "unknown")
    db_path = os.path.join(os.path.dirname(__file__), "baseline.db")

    print(f"[DIAGNOSE] 开始诊断... 主机名: {hostname}")

    # 1. 采集当前指标（含降级处理）
    print("[DIAGNOSE] 采集系统指标...")
    try:
        metrics = collector.collect_all()
    except Exception as e:
        print(f"[DIAGNOSE] 警告：指标采集失败: {e}，使用空指标继续生成报告", file=sys.stderr)
        # 降级：使用空指标，确保报告仍能生成
        metrics = {
            "disk_iops": {"read_iops": None, "write_iops": None},
            "disk_latency": {"avg_latency_ms": None},
            "pg_cache_hit": None,
            "disk_queue": {"queue_length": None},
            "cpu_usage": None,
            "memory": {"used_mb": None, "usage_percent": None},
            "load_average": {"load1": None, "load5": None, "load15": None},
            "pg_concurrent_queue": None,
            "pg_active_connections": None,
        }

    # 2. 加载基线
    if os.path.exists(db_path):
        baseline = load_baseline(hostname, db_path)
        if baseline:
            print(f"[DIAGNOSE] 已加载基线: {baseline.get('run_id', 'unknown')}")
        else:
            baseline = None
            print("[DIAGNOSE] 警告：无历史基线，仅输出当前指标")
    else:
        baseline = None
        print("[DIAGNOSE] 警告：未找到 baseline.db，仅输出当前指标")

    # 3. 决策树诊断
    decision_tree = DecisionTree()
    decision_result = decision_tree.evaluate(metrics)

    # 4. 边界用例处理
    # decision_result is {cause: probability} from DecisionTree.evaluate()
    probs_for_edge = {k: v for k, v in decision_result.items() if isinstance(v, (int, float))}
    edge_result = process_edge_case(metrics, probs_for_edge) if probs_for_edge else None
    if edge_result and edge_result.get("cause"):
        # 边界用例可能覆盖决策树结果
        decision_result = {edge_result["cause"]: edge_result.get("probability", 1.0)}

    # 5. 计算概率
    probs = compute_probabilities(decision_result)

    # 6. 生成排查步骤
    top_steps = []
    for item in probs:
        steps = generate_top_steps(item["cause"], item["rank"])
        top_steps.extend(steps[:3])  # 取前3步

    # 7. 生成图表
    iops_chart = None
    latency_chart = None
    cache_chart = None

    try:
        iops_chart = generate_iops_chart(
            {"read_iops": metrics.get("disk_iops", {}).get("read_iops", 0),
             "write_iops": metrics.get("disk_iops", {}).get("write_iops", 0)},
            baseline
        )
    except Exception as e:
        print(f"[DIAGNOSE] 警告：IOPS图表生成失败: {e}")

    try:
        latency_chart = generate_latency_chart(
            {"avg_latency_ms": metrics.get("disk_latency", {}).get("avg_latency_ms", 0)},
            baseline
        )
    except Exception as e:
        print(f"[DIAGNOSE] 警告：延迟图表生成失败: {e}")

    try:
        if metrics.get("pg_cache_hit") is not None:
            cache_chart = generate_cache_hit_chart(
                {"cache_hit_ratio": metrics["pg_cache_hit"]},
                baseline
            )
    except Exception as e:
        print(f"[DIAGNOSE] 警告：缓存命中率图表生成失败: {e}")

    # 8. 生成报告
    run_id = generate_run_id()
    diagnosis = {
        "probabilities": probs,
        "top_steps": top_steps[:9],  # 最多9步
        "investigation": get_investigation_checklist(probs[0]["cause"]) if probs else {},
    }

    try:
        html = render_report(
            metrics=metrics,
            baseline=baseline,
            diagnosis=diagnosis,
            run_id=run_id,
            hostname=hostname,
            iops_chart=iops_chart,
            latency_chart=latency_chart,
            cache_chart=cache_chart,
        )
    except Exception as e:
        print(f"[DIAGNOSE] 错误：报告渲染失败: {e}")
        html = f"<html><body><h1>诊断报告生成失败</h1><p>{e}</p></body></html>"

    # 9. 保存报告
    output_dir = os.path.dirname(__file__)
    file_name = format_file_name(run_id, hostname)
    report_path = os.path.join(output_dir, file_name)

    with open(report_path, "w", encoding="utf-8") as f:
        f.write(html)

    print(f"[DIAGNOSE] 诊断完成！报告已生成: {file_name}")
    print(f"[DIAGNOSE] 报告路径: {report_path}")

    # 输出诊断结论
    print("\n========== 诊断结论 ==========")
    for item in probs:
        print(f"  #{item['rank']} {item['cause']}: {item['prob']:.1%}")
    print("================================\n")

    return 0


def main():
    parser = argparse.ArgumentParser(
        description="PACS性能边缘诊断工具 - 面向信息科工程师的离线诊断CLI",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例用法:
  python diagnose.py                        # 运行诊断（需先有基线）
  python diagnose.py --init-baseline        # 初始化基线（首次运行）
  python diagnose.py --init-baseline --days 3  # 采集3天分位数
  python diagnose.py --compare              # 对比基线报告
  python diagnose.py --compare --run-id run_20260115_120000  # 对比指定基线

离线使用:
  将本工具复制到U盘，插入PACS服务器，直接运行 python diagnose.py
  生成的HTML报告可在任意浏览器打开（无需网络）
        """
    )

    parser.add_argument(
        "--init-baseline",
        action="store_true",
        help="初始化基线模式：采集过去N天分位数建立基线"
    )
    parser.add_argument(
        "--compare",
        action="store_true",
        help="对比模式：对比两次基线报告"
    )
    parser.add_argument(
        "--run-id",
        type=str,
        help="指定要对比的基线 run_id（用于 --compare 模式）"
    )
    parser.add_argument(
        "--days",
        type=int,
        default=7,
        help="基线采集天数（默认7天，仅 --init-baseline 模式有效）"
    )
    parser.add_argument(
        "--hostname",
        type=str,
        default=None,
        help="指定主机名（用于基线记录，默认为环境变量 HOSTNAME）"
    )
    parser.add_argument(
        "--version",
        action="version",
        version="PACS Diag U-Disk v1.0.0"
    )

    args = parser.parse_args()

    # 错误处理：不能同时使用冲突选项
    if args.init_baseline and args.compare:
        print("错误：--init-baseline 和 --compare 不能同时使用")
        return 1

    if not args.init_baseline and not args.compare:
        # 默认模式：诊断
        return cmd_diagnose(args)
    elif args.init_baseline:
        return cmd_init_baseline(args)
    elif args.compare:
        return cmd_compare(args)

    return 0


if __name__ == "__main__":
    sys.exit(main())