"""matplotlib chart generation for embedded HTML reports."""
import io
import base64
import logging
from typing import Optional

logger = logging.getLogger(__name__)

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.patches as mpatches
    _MATPLOTLIB_AVAILABLE = True
except Exception as e:
    logger.warning("matplotlib not available: %s", e)
    _MATPLOTLIB_AVAILABLE = False


def _make_base64_png(fig) -> bytes:
    """Render figure to PNG and return base64-decoded bytes."""
    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight", dpi=96)
    buf.seek(0)
    return buf.read()


def _embed_png(png_bytes: bytes) -> str:
    """Return base64 HTML img tag for inline embedding."""
    b64 = base64.b64encode(png_bytes).decode("ascii")
    return f'<img src="data:image/png;base64,{b64}" alt="chart" />'


def generate_iops_chart(
    current: Optional[dict] = None,
    baseline: Optional[dict] = None,
) -> str:
    """Generate IOPS comparison chart as inline HTML img tag.

    Args:
        current: dict with read_iops, write_iops
        baseline: dict with read_iops, write_iops (may be None)

    Returns:
        HTML string with embedded PNG or fallback text on error.
    """
    if not _MATPLOTLIB_AVAILABLE:
        return _fallback_text("IOPS对比图（matplotlib未安装）")

    try:
        labels = ["Read IOPS", "Write IOPS"]
        cur_vals = [
            float(current.get("read_iops", 0) or 0) if current else 0,
            float(current.get("write_iops", 0) or 0) if current else 0,
        ]
        base_vals = [
            float(baseline.get("read_iops", 0) or 0) if baseline else 0,
            float(baseline.get("write_iops", 0) or 0) if baseline else 0,
        ]

        fig, ax = plt.subplots(figsize=(5, 3))
        x = range(len(labels))
        width = 0.35
        ax.bar([i - width / 2 for i in x], cur_vals, width, label="当前", color="#4A90D9")
        if any(v > 0 for v in base_vals):
            ax.bar([i + width / 2 for i in x], base_vals, width, label="基线", color="#7B9999", alpha=0.7)
        ax.set_ylabel("IOPS")
        ax.set_title("磁盘IOPS对比")
        ax.set_xticks(list(x))
        ax.set_xticklabels(labels)
        ax.legend()
        ax.grid(axis="y", linestyle="--", alpha=0.5)

        png_bytes = _make_base64_png(fig)
        plt.close(fig)

        if len(png_bytes) > 100 * 1024:
            logger.warning("IOPS chart too large: %d bytes", len(png_bytes))
            return _fallback_text("IOPS对比图（文件过大）")

        return _embed_png(png_bytes)
    except Exception as e:
        logger.warning("generate_iops_chart failed: %s", e)
        return _fallback_text(f"IOPS对比图（生成失败：{e}）")


def generate_latency_chart(
    current: Optional[dict] = None,
    baseline: Optional[dict] = None,
) -> str:
    """Generate disk latency comparison chart as inline HTML img tag.

    Args:
        current: dict with avg_latency_ms
        baseline: dict with avg_latency_ms (may be None)

    Returns:
        HTML string with embedded PNG or fallback text on error.
    """
    if not _MATPLOTLIB_AVAILABLE:
        return _fallback_text("延迟对比图（matplotlib未安装）")

    try:
        labels = ["当前延迟", "基线延迟"]
        cur_val = float(current.get("avg_latency_ms", 0) or 0) if current else 0
        base_val = float(baseline.get("avg_latency_ms", 0) or 0) if baseline else 0

        fig, ax = plt.subplots(figsize=(4, 3))
        bars = ax.bar(labels, [cur_val, base_val] if base_val > 0 else [cur_val],
                     color=["#4A90D9", "#7B9999"] if base_val > 0 else ["#4A90D9"],
                     alpha=0.85)
        if base_val > 0:
            ax.bar([1], [base_val], color="#7B9999", alpha=0.7)
        ax.set_ylabel("延迟 (ms)")
        ax.set_title("磁盘延迟对比")
        ax.grid(axis="y", linestyle="--", alpha=0.5)

        # Annotate bars
        for bar in bars:
            h = bar.get_height()
            ax.text(bar.get_x() + bar.get_width() / 2, h + 0.1,
                    f"{h:.1f}ms", ha="center", va="bottom", fontsize=8)

        png_bytes = _make_base64_png(fig)
        plt.close(fig)

        if len(png_bytes) > 100 * 1024:
            logger.warning("latency chart too large: %d bytes", len(png_bytes))
            return _fallback_text("延迟对比图（文件过大）")

        return _embed_png(png_bytes)
    except Exception as e:
        logger.warning("generate_latency_chart failed: %s", e)
        return _fallback_text(f"延迟对比图（生成失败：{e}）")


def generate_cache_hit_chart(
    pg_metrics: Optional[dict] = None,
) -> str:
    """Generate PostgreSQL cache hit ratio gauge-style chart as inline HTML img tag.

    Args:
        pg_metrics: dict with cache_hit_ratio, concurrent_queue, active_connections

    Returns:
        HTML string with embedded PNG or fallback text on error.
    """
    if not _MATPLOTLIB_AVAILABLE:
        return _fallback_text("缓存命中率图（matplotlib未安装）")

    try:
        cache_ratio = float(pg_metrics.get("cache_hit_ratio", 0) or 0) if pg_metrics else 0
        queue = int(pg_metrics.get("concurrent_queue", 0) or 0) if pg_metrics else 0
        conns = int(pg_metrics.get("active_connections", 0) or 0) if pg_metrics else 0

        fig, axes = plt.subplots(1, 3, figsize=(6, 2.5))

        # Cache hit ratio as horizontal bar
        ax1 = axes[0]
        ax1.barh(["缓存命中率"], [cache_ratio * 100], color=_cache_color(cache_ratio))
        ax1.set_xlim(0, 100)
        ax1.set_title("缓存命中率")
        ax1.text(cache_ratio * 100 + 1, 0, f"{cache_ratio * 100:.1f}%",
                 va="center", fontsize=8)
        ax1.grid(axis="x", linestyle="--", alpha=0.5)

        # Concurrent queue as text display
        ax2 = axes[1]
        ax2.text(0.5, 0.5, str(queue), ha="center", va="center",
                 fontsize=24, fontweight="bold", color="#4A90D9")
        ax2.text(0.5, 0.15, "并发等待队列", ha="center", va="center", fontsize=9)
        ax2.axis("off")
        ax2.set_title("并发队列")

        # Active connections as text display
        ax3 = axes[2]
        ax3.text(0.5, 0.5, str(conns), ha="center", va="center",
                 fontsize=24, fontweight="bold", color="#4A90D9")
        ax3.text(0.5, 0.15, "活动连接数", ha="center", va="center", fontsize=9)
        ax3.axis("off")
        ax3.set_title("活动连接")

        fig.tight_layout(pad=1.5)

        png_bytes = _make_base64_png(fig)
        plt.close(fig)

        if len(png_bytes) > 100 * 1024:
            logger.warning("cache hit chart too large: %d bytes", len(png_bytes))
            return _fallback_text("缓存命中率图（文件过大）")

        return _embed_png(png_bytes)
    except Exception as e:
        logger.warning("generate_cache_hit_chart failed: %s", e)
        return _fallback_text(f"缓存命中率图（生成失败：{e}）")


def _cache_color(ratio: float) -> str:
    """Return bar color based on cache hit ratio."""
    if ratio >= 0.95:
        return "#2ECC71"
    elif ratio >= 0.85:
        return "#F39C12"
    else:
        return "#E74C3C"


def _fallback_text(msg: str) -> str:
    """Return plain text fallback when chart generation fails."""
    return f'<div class="chart-fallback">{msg}</div>'