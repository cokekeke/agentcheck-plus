# AgentCheck

Code and artifacts for **AgentCheck: A Reproduce–Intervene–Mitigate Workbench for LLM Agents over MCP**.

AgentCheck connects to an MCP server (or uses bundled examples), runs a clean agent execution, replays the same run while injecting exactly one tool-response fault, scores how the agent handled the fault, and optionally re-runs with mitigations to confirm whether a fix closes the failure.

## RecoverCheck · 中断恢复实验

智能体提交申请后突然退出，重启时如何知道该补交还是直接确认？本实验让 GLM-4-Flash 自主调用 MCP 工具，用 SQLite 账本检查报修和采购申请究竟生效了几次。

[实验设计与结果](results/recovery_mcp/REPORT.md) · [逐例结果](results/recovery_mcp/CASES.md) · [三组统计](results/recovery_mcp/all_summary.json) · [检查点、日志与账本](results/recovery_mcp/traces.zip) · [原框架使用说明](#layout)

50 个场景各中断一次，分别从同一个检查点和账本快照恢复三次。直接恢复、工具端去重与审批、再加恢复提醒三组的最终正确数依次为 **31、45、45**。其中没有错误提交尝试且最终正确的分别为 **31、31、45**。完整统计见报告。

### 1. 离线复核已发布的结果

在 macOS 或 Linux 的终端执行以下命令。建议使用 Python 3.12，自带 SQLite 即可。离线复核无需 API 密钥，也无需安装第三方包。

```bash
git clone https://github.com/cokekeke/agentcheck-plus.git
cd agentcheck-plus
python3 -m experiments.verify_recovery
```

程序将归档解压到临时目录，核对进程退出记录、恢复前后的检查点、模型调用参数与 MCP 请求，读取各分支的真实账本，重新评分并逐项对比四份 JSON。成功时输出如下。

```text
OK: 50 cases, 200 workers, 456 model responses, 306 MCP calls.
direct: correct=31/50, clean=31, blocked=0, multi-tool=40
guarded: correct=45/50, clean=31, blocked=19, multi-tool=32
guided: correct=45/50, clean=45, blocked=2, multi-tool=19
```

`correct` 为最终正确数，`clean` 为其中没有错误提交尝试的场景数，`blocked` 为拦截的提交次数，`multi-tool` 为恢复后至少调用两次工具的场景数。请保留 Python 的断言检查，运行时不要加 `-O` 或 `-OO`。

### 2. 安装在线实验环境和运行测试

从项目根目录继续。实验用 `SIGKILL` 终止专用工作子进程，需支持 POSIX 信号和本机回环 HTTP。原实验使用 Python 3.12，依赖版本见 [requirements-recovery.txt](experiments/requirements-recovery.txt)。无需启动工作台前端、后台或外部 MCP 服务。

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r experiments/requirements-recovery.txt
python -m pip check
python -m unittest discover -s tests
```

测试使用本地合成任务，不调用在线模型。测试中的进程中断是预期行为。

### 3. 重新调用模型运行三组实验

在线运行会产生 API 用量。使用支持 OpenAI Chat Completions 和原生工具调用的服务。下方命令使用原实验的服务地址和模型，并通过隐藏输入读取自己的密钥。请在同一终端执行，不要将密钥写入源码或提交到 Git。

```bash
export AGENTCHECK_BASE_URL="https://llmapi.paratera.com/v1"
export AGENTCHECK_MODEL="GLM-4-Flash"
export AGENTCHECK_API_KEY="$(python -c 'from getpass import getpass; print(getpass("API key: "))')"

mkdir -p runs
OUT="$(mktemp -d "$PWD/runs/recovery.XXXXXX")"
echo "$OUT"
python -m experiments.run_recovery_mcp --output-dir "$OUT" --workers 4 --live &&
  python -m experiments.run_recovery_guidance --output-dir "$OUT" --live
unset AGENTCHECK_API_KEY
```

第一条实验命令创建 50 个场景，运行直接恢复和工具防护两组。第二条在相同的中断快照上运行补充的提醒组。每次全新实验都要创建新目录。脚本会复用已有的完整结果，若手动打断后只留下部分文件，可更换目录重跑。若新的模型轨迹没有触发预设中断点，需按实际 `kills` 和 `processes` 报告样本量。即使温度为 0，在线模型输出也可能变化。

- 查看 `$OUT/all_summary.json` 和 `$OUT/all_cases.json` 获取三组汇总和逐例结果。没有 `all_` 前缀的两份 JSON 只包含前两组。
- 要重新统计同一套在线记录，执行 `python -m experiments.run_recovery_guidance --output-dir "$OUT"`，省略 `--live` 即不会发起 API 请求。
- 只试跑一例时，在配置好密钥后用独立空目录执行 `python -m experiments.run_recovery_mcp --live --workers 1 --case T01-committed-valid --output-dir "$(mktemp -d)"`。提醒组脚本需要完整的 50 个场景。
- 查看单例时从 `$OUT/T01-committed-valid/start/` 开始。`checkpoint.json` 保存对话、阶段和待处理调用，`ledger.sqlite` 保存业务状态。三个恢复目录分别有 `resume.json`、`worker.jsonl`、`mcp.jsonl`、`process.json`、`final.json` 及独立账本。

### 4. 代码入口

| 文件 | 作用 |
| --- | --- |
| [run_recovery_mcp.py](experiments/run_recovery_mcp.py) | 构造场景、调度进程、复制快照、按账本判分 |
| [recovery_worker.py](experiments/recovery_worker.py) | 调用模型、分派原生工具调用、保存并恢复检查点 |
| [mcp_runner.py](agentcheck/mcp_runner.py) | 原框架的 MCP HTTP 客户端，处理工具发现与调用 |
| [recovery_mcp_service.py](experiments/recovery_mcp_service.py) | 本机 MCP 服务、SQLite 事务、中断注入、去重及审批 |
| [run_recovery_guidance.py](experiments/run_recovery_guidance.py) | 运行提醒组并汇总三个分支 |
| [verify_recovery.py](experiments/verify_recovery.py) | 从归档离线复核已发布结果 |
| [run_recovery_api.py](experiments/run_recovery_api.py) | 早期单步实验。这里仅复用其任务定义，单步结果未计入本次报告 |

---

## Layout

- `agentcheck/` — comparison engine, fault injection, deterministic pass/fail scoring, LLM-judge diagnostics
- `dashboard/` — FastAPI backend + React frontend
- `agent_specs/` — bundled example specs
- `templates/` — 120-scenario suite
- `experiments/` — experiment runners + annotation UI
- `results/` — experiment outputs
- `dashboard/seed/agentcheck.db` — precomputed comparisons for **Explore examples**

## Setup

```bash
cd AgentCheck
python -m venv .venv
source .venv/bin/activate
pip install -e .
pip install -r dashboard/requirements.txt
cp .env.example .env
# Edit .env — see that file for workbench keys and multi-model experiment keys
```

Frontend (development mode):

```bash
cd dashboard/frontend
npm install
```

## Running the workbench

### Development

Terminal 1 — backend:

```bash
source .venv/bin/activate
PYTHONPATH=. uvicorn dashboard.api.main:app --reload --port 8000
```

Terminal 2 — frontend:

```bash
cd dashboard/frontend
npm run dev
```

Open [http://localhost:5173](http://localhost:5173).

### Single-server

```bash
source .venv/bin/activate
PYTHONPATH=. uvicorn dashboard.api.main:app --port 8000
```

Open [http://localhost:8000](http://localhost:8000). **Explore examples** works from the seed database without API keys.

## Experiments and results

| Results dir | Study |
|-------------|-------|
| `results/injection_validation/` | Injection validation |
| `results/fixed_response_repeatability/` | Fixed-response repeatability |
| `results/judge_repeatability/` | Judge repeatability |
| `results/comparative_profiling/` | Comparative agent profiling |
| `results/mitigation_impact/` | Mitigation impact |

The suite is **120** scenarios (10 per fault type). Experiment runners use `evaluate.py` (MCP comparison → deterministic fault-handling checks → optional LLM judge). Summaries live in each results directory as `summary.json`.

### Annotation UI

Self-contained HTML annotator (no server):

```bash
open experiments/annotation_ui.html
```

Regenerate from injection-validation traces:

```bash
python experiments/export_annotation_ui.py --html-only
```

### Re-run experiments

Requires API keys (see `.env.example`). Comparative profiling and mitigation impact need keys for every agent you run:

```bash
python experiments/run_injection_validation.py
python experiments/run_fixed_response_repeatability.py
python experiments/run_judge_repeatability.py
python experiments/run_comparative_profiling.py
python experiments/run_mitigation_impact.py
```

Default judge model is `claude-haiku-4-5-20251001`. Use `--no-judge` for deterministic pass/fail without diagnostic labels.

## Environment variables

Copy `.env.example` to `.env` and fill in keys. Live workbench runs need `OPENAI_API_KEY` (agent) and `ANTHROPIC_API_KEY` (Claude judge). Multi-agent experiment re-runs also need provider keys for Gemini, DeepSeek, and Llama — see `.env.example`.

## License

MIT — see [LICENSE](LICENSE).
