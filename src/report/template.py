"""Jinja2 HTML report renderer."""
import os
from jinja2 import Environment, FileSystemLoader, select_autoescape


def _v(value, default=None):
    """Return value or default if None/undefined."""
    return default if value is None else value


def render_report(
    metrics: dict,
    baseline: dict,
    diagnosis: dict,
    run_id: str,
    hostname: str,
    iops_chart: str = None,
    latency_chart: str = None,
    cache_chart: str = None,
) -> str:
    """Render HTML report from metrics, baseline, and diagnosis data."""
    # Use FileSystemLoader pointing to the templates directory in src/report/
    templates_dir = os.path.join(os.path.dirname(__file__), "templates")
    env = Environment(
        loader=FileSystemLoader(templates_dir),
        autoescape=select_autoescape(["html", "xml"]),
    )
    env.globals["_v"] = _v
    env.filters["join"] = lambda val, sep: sep.join(val) if val else ""
    template = env.get_template("report.html")

    # Normalize all metrics to plain dicts with safe defaults
    disk = dict(metrics.get("disk", {}) or {})
    pg = dict(metrics.get("postgres", {}) or {})
    sys_m = dict(metrics.get("system", {}) or {})
    disk_base = dict(baseline.get("disk", {}) or {})
    pg_base = dict(baseline.get("postgres", {}) or {})

    def fmt_val(val):
        """Format a numeric value for display."""
        if val is None:
            return "N/A"
        try:
            return f"{float(val):.2f}"
        except Exception:
            return "N/A"

    def pct_diff(current, base):
        """Return percentage difference string."""
        if current is None or base is None or base == 0:
            return "N/A"
        try:
            diff = (current - base) / base * 100
        except Exception:
            return "N/A"
        sign = "+" if diff > 0 else ""
        return f"{sign}{diff:.1f}%"

    def fmt_pct(val):
        """Format as percentage string."""
        if val is None:
            return "N/A"
        try:
            return f"{float(val) * 100:.1f}%"
        except Exception:
            return "N/A"

    # Derive severity
    probs = diagnosis.get("probabilities", []) if diagnosis else []
    top_prob = probs[0].get("prob", 0.0) if probs else 0.0
    if top_prob >= 0.7:
        severity = "high"
    elif top_prob >= 0.4:
        severity = "medium"
    else:
        severity = "low"

    html = template.render(
        run_id=run_id,
        hostname=hostname,
        disk=disk,
        pg=pg,
        sys_m=sys_m,
        disk_base=disk_base,
        pg_base=pg_base,
        pct_diff=pct_diff,
        fmt_val=fmt_val,
        fmt_pct=fmt_pct,
        diagnosis=diagnosis,
        severity=severity,
        iops_chart=iops_chart,
        latency_chart=latency_chart,
        cache_chart=cache_chart,
    )
    return html