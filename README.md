# PACS 性能边缘诊断 U 盘工具

面向信息科工程师的离线 PACS 性能诊断 CLI 工具。U盘插入 PACS 服务器，运行 `diagnose.py`，3–10 分钟生成含三选一根因结论的离线 HTML 报告。

## 目标岗位

- **信息科工程师**（现场快速诊断）
- **放射科**（受影响科室，查看根因结论）

## 触发场景

U盘插入 PACS 服务器 → 运行 `diagnose.py` → 生成含三选一根因结论的离线 HTML 报告

## 核心功能

- **三选一根因诊断**：缓存命中率↓ / 存储延迟↑ / 并发写入↑
- **跨 OS 支持**：Linux / macOS / Windows
- **离线运行**：无需网络，所有数据本地处理
- **基线对比**：支持初始化基线与历史报告对比
- **HTML 报告**：内嵌图表，无需外部依赖

## 技术栈

- Python 3.8+
- psutil（系统指标采集）
- pyyaml（配置文件）
- jinja2（报告模板）
- matplotlib（图表生成）
- SQLite（基线库）

## 目录结构

```
pacs-diag-u-disk/
├── src/
│   ├── collector/      # 指标采集（disk/postgres/system）
│   ├── baseline/       # 基线管理
│   ├── diagnose/       # 诊断引擎（三选一）
│   └── report/         # 报告生成
├── data/               # 合成样例数据
├── tests/              # 单元测试与集成测试
├── diagnose.py         # 主入口 CLI
├── config.yaml         # 配置文件
├── requirements.txt    # 依赖清单
└── README.md
```

## 部署

### Windows

```powershell
# 1. 解压到 U 盘根目录
# 2. 运行诊断
python diagnose.py --init-baseline   # 首次：初始化基线
python diagnose.py                   # 诊断 → 生成 HTML 报告
```

> **注意**：Windows 下需安装 Python 3.8+（建议使用 [Python Launcher](https://docs.python.org/3/using/windows.html#python-launcher-for-windows)），推荐随身携带 Anaconda Portable 或 WinPython 以避免环境污染。

### macOS

```bash
# 1. 确保已安装 Python 3.8+
python3 --version
# 2. 安装依赖
pip3 install -r requirements.txt
# 3. 运行诊断
python3 diagnose.py --init-baseline
python3 diagnose.py
```

> **注意**：macOS 上 `psutil` 采集磁盘 IOPS 使用 `diskutil` 命令，需要 `sudo` 权限读取完整磁盘统计。如遇权限问题，运行 `sudo python3 diagnose.py`。

### Linux

```bash
# 1. 安装系统依赖（如未安装）
# Debian/Ubuntu:
sudo apt-get install python3 python3-pip
# RHEL/CentOS:
sudo yum install python3 python3-pip
# 2. 安装 Python 依赖
pip3 install -r requirements.txt
# 3. 运行诊断
sudo python3 diagnose.py --init-baseline
sudo python3 diagnose.py
```

> **注意**：Linux 下读取 `/proc/diskstats` 需要 `sudo` 权限，否则部分磁盘指标可能返回 `None`，不影响报告生成但会影响诊断精度。

## 配置

编辑 `config.yaml` 调整阈值参数。以下为各阈值含义说明：

```yaml
# === 采集配置 ===
collection:
  interval_seconds: 5        # 采集间隔（秒），建议 5–15 秒
  timeout_seconds: 30        # 数据库连接超时（秒），生产环境建议 30 秒以上
  retry_attempts: 3          # 失败重试次数，网络不稳定环境建议 3–5 次

# === 磁盘IOPS阈值 ===
disk:
  read_iops_warning: 800     # 读IOPS告警阈值（次/秒），低于此值触发告警
  read_iops_critical: 400    # 读IOPS严重阈值（次/秒），低于此值判定为严重
  write_iops_warning: 600   # 写IOPS告警阈值
  write_iops_critical: 300  # 写IOPS严重阈值
  latency_avg_ms_warning: 20 # 平均延迟告警阈值（ms），超过此值触发告警
  latency_avg_ms_critical: 50 # 平均延迟严重阈值（ms）
  queue_length_warning: 16   # 队列长度告警阈值，反映 IO 拥塞程度
  queue_length_critical: 32 # 队列长度严重阈值

# === PostgreSQL阈值 ===
postgres:
  cache_hit_ratio_warning: 0.85   # 缓存命中率告警阈值（<85%告警），正常应 > 95%
  cache_hit_ratio_critical: 0.70 # 缓存命中率严重阈值（<70%严重），可能存在缓存失效
  concurrent_queue_warning: 10   # 并发等待队列告警阈值
  concurrent_queue_critical: 25  # 并发等待队列严重阈值
  active_connections_warning: 80  # 活动连接数告警阈值
  active_connections_critical: 100 # 活动连接数严重阈值

# === 系统阈值 ===
system:
  cpu_usage_percent_warning: 75   # CPU使用率告警阈值（%）
  cpu_usage_percent_critical: 90  # CPU使用率严重阈值（%）
  memory_usage_percent_warning: 80  # 内存使用率告警阈值（%）
  memory_usage_percent_critical: 95 # 内存使用率严重阈值（%）

# === 基线与存储 ===
baseline:
  db_path: "baseline.db"          # 基线库路径（SQLite），随 U 盘携带
  init_window_days: 7             # 初始化基线窗口天数，建议 7–30 天
  min_samples_for_quantile: 50   # 计算分位数所需最小样本数，不足则警告

# === 报告输出 ===
report:
  output_dir: "reports"           # 报告输出目录
  template_path: "src/report/templates/report.html"
  max_chart_size_kb: 100         # 图表最大大小（KB），超出会压缩
  max_report_size_mb: 20         # 报告最大大小（MB），超出则警告

# === 日志配置 ===
logging:
  level: "INFO"                  # 日志级别：DEBUG/INFO/WARNING/ERROR
  audit_dir: "logs"               # 审计日志目录（JSON Lines 格式）
  max_log_files: 10              # 保留最大日志文件数，超出后自动清理旧日志
```

> **U盘场景提示**：基线库 `baseline.db` 会随 U 盘携带到不同主机，跨主机读取时会提示主机名不匹配但仍可正常使用（诊断结论基于偏离比例，非绝对值）。

## 使用流程

```
第1步：初始化基线（首次使用，在 PACS 服务器上运行一次）
       $ python diagnose.py --init-baseline

第2步：日常诊断（U盘插入目标服务器，直接运行）
       $ python diagnose.py
       → 生成 report_<run_id>_<hostname>.html

第3步：打开 HTML 报告
       → 查看「三选一根因结论」+ Top3 排查步骤 + 指标图表
       → 可断网打印（Ctrl+P）
```

## 验收路径

```bash
# 1. 使用样例数据验证全流程（无需真实 PACS 服务器）
python diagnose.py --init-baseline   # 初始化基线（使用合成样例数据）
python diagnose.py                    # 运行诊断 → 生成 HTML 报告

# 2. 验证报告内容
# 打开 reports/ 下的 HTML 文件，检查：
#   - 三选一根因结论是否合理
#   - 图表是否内嵌（非外部 URL）
#   - Top3 排查步骤是否非空

# 3. 验证基线库可移植性（模拟 U 盘场景）
#   将 baseline.db 复制到另一目录，验证 --compare 可正确读取
python diagnose.py --compare --run-id <run_id>

# 4. 验证 HTML 离线可用
#   断网状态下直接用文件协议打开 HTML 报告（file:///...)
```

## Dockerfile（可选，U盘场景参考）

如需在 Docker 容器中运行（用于测试或参考环境），项目根目录提供以下 `Dockerfile` 供参考：

```dockerfile
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
CMD ["python", "diagnose.py"]
```

构建与运行：

```bash
docker build -t pacs-diag-u-disk .
docker run --rm -it pacs-diag-u-disk --init-baseline
docker run --rm -it pacs-diag-u-disk
```

> **U盘场景说明**：Dockerfile 仅供本地测试参考。U盘实际使用建议直接拷贝整个 `pacs-diag-u-disk/` 目录，无需 Docker。

## 示例命令

```bash
# 查看完整帮助
python diagnose.py --help

# 初始化基线（采集7天分位数）
python diagnose.py --init-baseline

# 初始化基线（指定采集3天）
python diagnose.py --init-baseline --days 3

# 指定主机名
python diagnose.py --init-baseline --hostname PACSSERVER01

# 运行诊断（需先有基线）
python diagnose.py

# 对比基线报告
python diagnose.py --compare

# 对比指定基线
python diagnose.py --compare --run-id run_20260115_120000

# 查看版本
python diagnose.py --version
```

## 错误处理

- 指标采集失败时：打印警告信息，使用空指标继续生成报告（不影响报告输出）
- 基线库不存在时：打印友好提示，引导用户先运行 `--init-baseline`
- 参数冲突时：拒绝并给出友好错误提示（非 traceback）

---

## 支持作者

如果您觉得这个项目对您有帮助，欢迎打赏支持！
Wechat:gdgdmp
![Buy Me a Coffee](buymeacoffee.png)

**Buy me a coffee (crypto)**

| 币种 | 地址 |
|------|------|
| BTC | `bc1qc0f5tv577z7yt59tw8sqaq3tey98xehy32frzd` |
| ETH / USDT | `0x3b7b6c47491e4778157f0756102f134d05070704` |
| SOL | `6Xuk373zc6x6XWcAAuqvbWW92zabJdCmN3CSwpsVM6sd` |