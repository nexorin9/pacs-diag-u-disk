# PACS Performance Edge Diagnosis USB Drive Tool

An offline PACS performance diagnostic CLI tool for IT department engineers. Insert the USB drive into the PACS server, run `diagnose.py`, and generate an offline HTML report with a one-of-three root cause conclusion in 3–10 minutes.

## Target Roles

- **IT Department Engineers** (on-site rapid diagnosis)
- **Radiology Department** (affected department, view root cause conclusions)

## Trigger Scenario

USB drive inserted into PACS server → run `diagnose.py` → generate offline HTML report with one-of-three root cause conclusion

## Core Features

- **One-of-Three Root Cause Diagnosis**: cache hit ratio ↓ / storage latency ↑ / concurrent writes ↑
- **Cross-OS Support**: Linux / macOS / Windows
- **Offline Operation**: no network required, all data processed locally
- **Baseline Comparison**: supports baseline initialization and historical report comparison
- **HTML Report**: embedded charts, no external dependencies

## Tech Stack

- Python 3.8+
- psutil (system metrics collection)
- pyyaml (configuration files)
- jinja2 (report templates)
- matplotlib (chart generation)
- SQLite (baseline database)

## Directory Structure

```
pacs-diag-u-disk/
├── src/
│   ├── collector/      # Metrics collection (disk/postgres/system)
│   ├── baseline/       # Baseline management
│   ├── diagnose/       # Diagnostic engine (one-of-three)
│   └── report/         # Report generation
├── data/               # Synthetic sample data
├── tests/              # Unit and integration tests
├── diagnose.py         # Main CLI entry point
├── config.yaml         # Configuration file
├── requirements.txt    # Dependency list
└── README.md
```

## Deployment

### Windows

```powershell
# 1. Extract to USB drive root
# 2. Run diagnosis
python diagnose.py --init-baseline   # First run: initialize baseline
python diagnose.py                   # Diagnose → generate HTML report
```

> **Note**: Windows requires Python 3.8+ installed (recommend [Python Launcher](https://docs.python.org/3/using/windows.html#python-launcher-for-windows)). Portable Anaconda or WinPython is recommended to avoid环境污染.

### macOS

```bash
# 1. Ensure Python 3.8+ is installed
python3 --version
# 2. Install dependencies
pip3 install -r requirements.txt
# 3. Run diagnosis
python3 diagnose.py --init-baseline
python3 diagnose.py
```

> **Note**: On macOS, `psutil` uses `diskutil` for disk IOPS collection and requires `sudo` privileges to read full disk statistics. If you encounter permission issues, run `sudo python3 diagnose.py`.

### Linux

```bash
# 1. Install system dependencies (if needed)
# Debian/Ubuntu:
sudo apt-get install python3 python3-pip
# RHEL/CentOS:
sudo yum install python3 python3-pip
# 2. Install Python dependencies
pip3 install -r requirements.txt
# 3. Run diagnosis
sudo python3 diagnose.py --init-baseline
sudo python3 diagnose.py
```

> **Note**: Linux requires `sudo` privileges to read `/proc/diskstats`; otherwise some disk metrics may return `None`, which doesn't affect report generation but may impact diagnosis accuracy.

## Configuration

Edit `config.yaml` to adjust threshold parameters. Below is an explanation of each threshold:

```yaml
# === Collection Config ===
collection:
  interval_seconds: 5        # Collection interval (seconds), recommended 5–15
  timeout_seconds: 30        # Database connection timeout (seconds), recommend 30+ for production
  retry_attempts: 3          # Retry attempts on failure, recommend 3–5 for unstable networks

# === Disk IOPS Thresholds ===
disk:
  read_iops_warning: 800     # Read IOPS warning threshold (ops/sec), triggers warning below this
  read_iops_critical: 400    # Read IOPS critical threshold (ops/sec), severe below this
  write_iops_warning: 600   # Write IOPS warning threshold
  write_iops_critical: 300  # Write IOPS critical threshold
  latency_avg_ms_warning: 20 # Average latency warning threshold (ms), triggers warning above this
  latency_avg_ms_critical: 50 # Average latency critical threshold (ms)
  queue_length_warning: 16   # Queue length warning threshold, reflects IO congestion level
  queue_length_critical: 32 # Queue length critical threshold

# === PostgreSQL Thresholds ===
postgres:
  cache_hit_ratio_warning: 0.85   # Cache hit ratio warning threshold (<85% warning), normal should be > 95%
  cache_hit_ratio_critical: 0.70 # Cache hit ratio critical threshold (<70% severe), possible cache invalidation
  concurrent_queue_warning: 10   # Concurrent wait queue warning threshold
  concurrent_queue_critical: 25  # Concurrent wait queue critical threshold
  active_connections_warning: 80  # Active connections warning threshold
  active_connections_critical: 100 # Active connections critical threshold

# === System Thresholds ===
system:
  cpu_usage_percent_warning: 75   # CPU usage warning threshold (%)
  cpu_usage_percent_critical: 90  # CPU usage critical threshold (%)
  memory_usage_percent_warning: 80  # Memory usage warning threshold (%)
  memory_usage_percent_critical: 95 # Memory usage critical threshold (%)

# === Baseline & Storage ===
baseline:
  db_path: "baseline.db"          # Baseline database path (SQLite), carried on USB drive
  init_window_days: 7             # Baseline initialization window (days), recommend 7–30
  min_samples_for_quantile: 50   # Minimum samples for quantile calculation, warns if insufficient

# === Report Output ===
report:
  output_dir: "reports"           # Report output directory
  template_path: "src/report/templates/report.html"
  max_chart_size_kb: 100         # Maximum chart size (KB), compresses if exceeded
  max_report_size_mb: 20         # Maximum report size (MB), warns if exceeded

# === Logging Config ===
logging:
  level: "INFO"                  # Log level: DEBUG/INFO/WARNING/ERROR
  audit_dir: "logs"               # Audit log directory (JSON Lines format)
  max_log_files: 10              # Maximum log files to retain, auto-cleans old logs when exceeded
```

> **USB Drive Scenario Tip**: The baseline database `baseline.db` is carried across different hosts on the USB drive. When reading across hosts, it will prompt hostname mismatch but still works normally (diagnosis conclusions are based on deviation ratios, not absolute values).

## Usage Flow

```
Step 1: Initialize baseline (first use, run once on PACS server)
       $ python diagnose.py --init-baseline

Step 2: Daily diagnosis (insert USB drive into target server, run directly)
       $ python diagnose.py
       → Generates report_<run_id>_<hostname>.html

Step 3: Open HTML report
       → View "one-of-three root cause conclusion" + Top3 troubleshooting steps + metric charts
       → Printable offline (Ctrl+P)
```

## Acceptance Path

```bash
# 1. Validate full flow with sample data (no real PACS server required)
python diagnose.py --init-baseline   # Initialize baseline (using synthetic sample data)
python diagnose.py                    # Run diagnosis → generate HTML report

# 2. Validate report content
# Open the HTML file under reports/, check:
#   - Whether the one-of-three root cause conclusion is reasonable
#   - Whether charts are embedded (not external URLs)
#   - Whether Top3 troubleshooting steps are non-empty

# 3. Validate baseline database portability (simulate USB drive scenario)
#   Copy baseline.db to another directory, verify --compare can read it correctly
python diagnose.py --compare --run-id <run_id>

# 4. Validate HTML offline usability
#   Open HTML report via file protocol in offline state (file:///...)
```

## Dockerfile (optional, USB drive scenario reference)

If you need to run in a Docker container (for testing or reference environment), a `Dockerfile` is provided in the project root for reference:

```dockerfile
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
CMD ["python", "diagnose.py"]
```

Build and run:

```bash
docker build -t pacs-diag-u-disk .
docker run --rm -it pacs-diag-u-disk --init-baseline
docker run --rm -it pacs-diag-u-disk
```

> **USB Drive Scenario Note**: Dockerfile is for local testing reference only. For actual USB drive usage, it is recommended to directly copy the entire `pacs-diag-u-disk/` directory, no Docker needed.

## Example Commands

```bash
# View full help
python diagnose.py --help

# Initialize baseline (collect 7-day percentiles)
python diagnose.py --init-baseline

# Initialize baseline (specify 3-day collection)
python diagnose.py --init-baseline --days 3

# Specify hostname
python diagnose.py --init-baseline --hostname PACSSERVER01

# Run diagnosis (requires baseline first)
python diagnose.py

# Compare with baseline report
python diagnose.py --compare

# Compare with specified baseline
python diagnose.py --compare --run-id run_20260115_120000

# View version
python diagnose.py --version
```

## Error Handling

- On metrics collection failure: prints warning, continues generating report with empty metrics (doesn't affect output)
- When baseline database doesn't exist: prints friendly prompt, guides user to run `--init-baseline` first
- On parameter conflict: rejects with friendly error message (not traceback)

---

## Support the Author

If you find this project helpful, feel free to buy me a coffee! ☕

![Buy Me a Coffee](buymeacoffee.png)

**Buy me a coffee (crypto)**

| Chain | Address |
|-------|---------|
| BTC | `bc1qc0f5tv577z7yt59tw8sqaq3tey98xehy32frzd` |
| ETH / USDT | `0x3b7b6c47491e4778157f0756102f134d05070704` |
| SOL | `6Xuk373zc6x6XWcAAuqvbWW92zabJdCmN3CSwpsVM6sd` |
