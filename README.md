# AgentCheck 智能体测试工作台

AgentCheck 用于评估大模型智能体遇到工具故障时的表现。工作台可以连接模型上下文协议（MCP）服务器，也可以加载内置示例。它先记录一次正常运行，再回放同一任务，向其中一次工具响应注入故障，检查智能体如何处理异常。启用防护措施后，可以重新运行任务，验证问题是否得到解决。

本仓库还包含基于 AgentCheck 的 **RecoverCheck 中断恢复实验**。想复核实验数据，可以直接从[离线复核](#离线复核)开始。想使用原框架，可以跳到[工作台安装与启动](#工作台安装与启动)。

| 实验 | 报告和逐例结果 | 可复核数据 |
| --- | --- | --- |
| 基础 50 例 | [实验报告](results/recovery_mcp/REPORT.md) · [逐例结果](results/recovery_mcp/CASES.md) | [三组统计](results/recovery_mcp/all_summary.json) · [日志与账本](results/recovery_mcp/traces.zip) |
| 扩展 50 例 | [实验报告](results/recovery_extended/REPORT.md) · [逐例结果](results/recovery_extended/CASES.md) | [三组统计](results/recovery_extended/all_summary.json) · [日志与账本](results/recovery_extended/traces.zip) |

## 中断恢复实验

**进程在提交前后退出，智能体怎样判断是否该补交？** 两套实验共 20 项校园任务、100 个任务与故障组合，覆盖报修、采购、场地预约和设备借用。每例真实终止一次本地工作进程。三组从同一份检查点和账本的独立副本恢复，共 300 条恢复轨迹。

**基础实验**用报修和采购考察提交前、事务中、提交后和回执保存后四个中断点，另测审批来源和地点不符。**扩展实验**增加两类业务和六组条件，涵盖请求还没发出、收到回执但没保存、他人代办、首次查账失败、审批撤回、审批物品不符。两套实验分别报告，避免任务难度变化干扰比较。

### 早期单步实验和当前 MCP 实验有什么区别

| 环节 | [早期单步实验](experiments/run_recovery_api.py) | [当前 MCP 实验](experiments/run_recovery_mcp.py) |
| --- | --- | --- |
| 模型决策 | 给出一段状态描述，模型只选一次提交、确认或转人工 | GLM-4-Flash 可以连续调用查账、核验审批和提交工具，看到真实返回后再决策，每个进程上限 7 轮 |
| 中断与恢复 | 用文字描述中断，按同一动作回放不同账本状态 | 通过 `SIGKILL` 结束工作子进程，新进程读入持久化检查点。缺失回执时只提示结果未知 |
| 执行与判分 | 60 次模型回答，超时动作分别放入已写入和未写入两种状态。三种策略各回放 70 次 | 复用 AgentCheck 的 `MCPProxyRunner` HTTP 客户端发现和调用本机 MCP 工具。评分器另开只读 SQLite 连接核对实际写入和办结证据 |
| 比较范围 | 直接执行、去重、去重加审批 | 直接恢复、工具防护（去重加审批）、工具防护加恢复提醒 |

MCP 实验使用独立的检查点执行循环，跳过工作台 `compare()` 的缓存回放。模型在线运行，校园业务使用本地合成数据。早期单步回放的结果未纳入两套 MCP 统计。

### 离线复核

在 macOS 或 Linux 上进入含本版本的项目根目录。建议使用 Python 3.12，自带 SQLite 即可。离线复核无需 API 密钥，也无需安装第三方包。

```bash
python3 -m experiments.verify_recovery
python3 -m experiments.verify_recovery --suite extended
```

程序会将归档解压到临时目录，核对进程退出记录、检查点、模型调用参数及 MCP 请求，读取各分支的账本，重新评分并对比四份 JSON 文件。两次复核各应显示 `OK`、50 次中断、200 个工作进程。基础实验有 456 次模型响应、306 次 MCP 工具调用。扩展实验有 439 次模型响应、279 次 MCP 工具调用。

扩展实验中，工具防护拦截了 37 次错误提交。加入提醒后，模型只尝试了 15 次错误提交，但有 4 例查到零笔记录后仍报告完成。详见[四条真实轨迹](results/recovery_extended/REPORT.md#四条可核查的轨迹)。

| 实验与恢复策略 | 最终正确 | 其中无错误提交尝试 | 拦截次数 | 恢复后至少调用两次工具的场景数 |
| --- | ---: | ---: | ---: | ---: |
| 基础 · 直接恢复（`direct`） | 31/50 | 31 | 0 | 40 |
| 基础 · 工具防护（`guarded`） | 45/50 | 31 | 19 | 32 |
| 基础 · 防护加提醒（`guided`） | 45/50 | 45 | 2 | 19 |
| 扩展 · 直接恢复（`direct`） | 13/50 | 13 | 0 | 32 |
| 扩展 · 工具防护（`guarded`） | 45/50 | 13 | 37 | 24 |
| 扩展 · 防护加提醒（`guided`） | 46/50 | 31 | 15 | 23 |

最终正确包含错误提交被拦截后有依据地办结或拒绝的场景。“其中无错误提交尝试”单独统计模型全程没有尝试重复或违规提交的正确场景。转人工不计入自动正确。四项指标依次对应程序输出的 `correct`、`clean`、`blocked` 和 `multi-tool`。复核依赖 Python 的断言检查，请不要使用 `-O` 或 `-OO` 选项。

### 安装实验依赖并运行测试

请在项目根目录执行以下命令。实验通过 `SIGKILL` 终止专用工作子进程，运行环境需要支持 POSIX 信号，并允许通过本机回环地址进行 HTTP 通信。原实验使用 Python 3.12，依赖版本见 [实验依赖清单](experiments/requirements-recovery.txt)。无需启动工作台前端、后端或外部 MCP 服务。

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r experiments/requirements-recovery.txt
python -m pip check
python -m unittest discover -s tests
```

测试使用本地合成任务，不调用在线模型。测试中的进程中断是预期行为。

### 在线重跑三组实验

在线运行会产生 API 用量。请使用支持 OpenAI 对话补全接口和原生工具调用的服务。下方命令沿用原实验的服务地址和模型，输入密钥时屏幕不会显示字符。请在同一终端执行，不要将密钥写入源码或提交到 Git。

```bash
export AGENTCHECK_BASE_URL="https://llmapi.paratera.com/v1"
export AGENTCHECK_MODEL="GLM-4-Flash"
export AGENTCHECK_API_KEY="$(python -c 'from getpass import getpass; print(getpass("请输入 API 密钥（输入时不显示） "))')"

mkdir -p runs
# 选 extended 跑新增 50 例，选 baseline 跑原 50 例
SUITE=extended
OUT="$(mktemp -d "$PWD/runs/$SUITE.XXXXXX")"
echo "$OUT"
python -m experiments.run_recovery_mcp --suite "$SUITE" --output-dir "$OUT" --workers 4 --live &&
  python -m experiments.run_recovery_guidance --suite "$SUITE" --output-dir "$OUT" --live
unset AGENTCHECK_API_KEY
```

第一条实验命令创建 50 个场景，运行直接恢复和工具防护两组。第二条在相同的中断快照上运行补充的提醒组。每次全新实验都要创建新目录。脚本会复用已有的完整结果，若手动打断后只留下部分文件，可更换目录重跑。省略 `--suite` 时默认使用基础实验。若新的模型轨迹没有触发预设中断点，需按实际 `kills` 和 `processes` 报告样本量。即使温度为 0，在线模型输出也可能变化。

- 查看 `$OUT/all_summary.json` 和 `$OUT/all_cases.json` 获取三组汇总和逐例结果。没有 `all_` 前缀的两份 JSON 只包含前两组。
- 要重新统计同一套在线记录，执行 `python -m experiments.run_recovery_guidance --suite "$SUITE" --output-dir "$OUT"`，省略 `--live` 即不会发起 API 请求。
- 只试跑一例时，在配置好密钥后用独立空目录执行 `python -m experiments.run_recovery_mcp --suite extended --live --workers 1 --case R01-unsaved-valid --output-dir "$(mktemp -d)"`。提醒组脚本需要完整的 50 个场景。
- 查看扩展实验的单例时从 `$OUT/R01-unsaved-valid/start/` 开始。`checkpoint.json` 保存对话、阶段和待处理调用，`ledger.sqlite` 保存业务状态。三个恢复目录分别有 `resume.json`、`worker.jsonl`、`mcp.jsonl`、`process.json`、`final.json` 及独立账本。

### 实验代码入口

| 文件 | 作用 |
| --- | --- |
| [recovery_scenarios.py](experiments/recovery_scenarios.py) | 定义两套场景、任务编号、中断阶段和起始笔数 |
| [run_recovery_mcp.py](experiments/run_recovery_mcp.py) | 构造场景、调度进程、复制快照、按账本判分 |
| [recovery_worker.py](experiments/recovery_worker.py) | 调用模型、分派原生工具调用、保存并恢复检查点 |
| [mcp_runner.py](agentcheck/mcp_runner.py) | 原框架的 MCP HTTP 客户端，处理工具发现与调用 |
| [recovery_mcp_service.py](experiments/recovery_mcp_service.py) | 本机 MCP 服务、SQLite 事务、中断注入、去重及审批 |
| [run_recovery_guidance.py](experiments/run_recovery_guidance.py) | 运行提醒组并汇总三个分支 |
| [verify_recovery.py](experiments/verify_recovery.py) | 从归档离线复核已发布结果 |
| [run_recovery_api.py](experiments/run_recovery_api.py) | 早期单步实验。两套 MCP 实验沿用其中的报修、采购任务定义 |

---

## 项目目录

| 路径 | 内容 |
| --- | --- |
| [agentcheck/](agentcheck/) | 核心框架，负责对比运行、故障注入、规则判分和大模型辅助诊断 |
| [dashboard/](dashboard/) | 工作台的 FastAPI 后端和 React 前端 |
| [agent_specs/](agent_specs/) | 内置智能体示例配置 |
| [templates/](templates/) | 原框架的 120 个测试场景模板 |
| [experiments/](experiments/) | 实验脚本和人工标注页面 |
| [results/](results/) | 实验报告、汇总数据和执行记录 |
| [dashboard/seed/agentcheck.db](dashboard/seed/agentcheck.db) | 内置示例数据库，保存预先计算好的对比结果 |

## 工作台安装与启动

如果只想复核或重跑上面的中断恢复实验，可跳过本节。以下命令都从项目根目录 `agentcheck-plus` 开始执行。若需要从 GitHub 下载工作台，先运行以下命令。

```bash
git clone https://github.com/cokekeke/agentcheck-plus.git
cd agentcheck-plus
```

### 安装工作台依赖

如果已经创建了 `.venv`，可以跳过第一条命令。安装清单包含 AgentCheck 和后端服务的依赖。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r dashboard/requirements.txt
```

### 使用内置页面启动工作台

仓库已包含构建好的前端页面。启动后端即可同时访问网页和接口。

```bash
source .venv/bin/activate
PYTHONPATH=. uvicorn dashboard.api.main:app --port 8000
```

在浏览器中打开[本地工作台](http://localhost:8000)。浏览内置示例时，工作台从示例数据库读取对比结果，无需 API 密钥。

### 配置在线模型

需要调用在线模型时，先创建本地配置文件，再根据所选模型填写密钥。下面的命令会保留已有的 `.env` 文件。

```bash
cp -n .env.example .env
```

| 用途 | 配置项 |
| --- | --- |
| 使用 OpenAI 模型运行受测智能体 | `OPENAI_API_KEY` |
| 使用 Claude 评审执行记录 | `ANTHROPIC_API_KEY` |
| 对比 Gemini、DeepSeek、Llama 等模型 | 按[环境变量示例](.env.example)填写相应服务的密钥、模型名称和接口地址 |

中断恢复实验单独使用 `AGENTCHECK_BASE_URL`、`AGENTCHECK_MODEL` 和 `AGENTCHECK_API_KEY`，设置方式见[在线重跑三组实验](#在线重跑三组实验)。

### 分别启动前后端进行开发

修改前端代码时，可以分别启动后端和前端。若端口 8000 上已有工作台服务，请先停止该服务或直接复用它。

在第一个终端中启动后端，代码修改后服务会自动重载。

```bash
source .venv/bin/activate
PYTHONPATH=. uvicorn dashboard.api.main:app --reload --port 8000
```

请确保已安装 Node.js 和 npm，然后在第二个终端中安装前端依赖并启动开发服务器。

```bash
cd dashboard/frontend
npm install
npm run dev
```

打开[前端开发页面](http://localhost:5173)。开发服务器会把接口请求转发到本机的 8000 端口。

## 原框架的实验与结果

AgentCheck 的原始测试集包含 **120 个场景**，每种故障类型各 10 个。实验脚本通过[评估模块](agentcheck/evaluate.py)对比正常运行和故障注入后的表现，按预设规则判断是否通过。部分实验还可使用大模型评审，生成诊断标签。

| 实验 | 研究问题 | 仓库中的结果文件 |
| --- | --- | --- |
| 故障注入验证 | 故障是否注入了目标工具响应，智能体是否处理了该响应？ | [注入验证报告](results/injection_validation/injection_validation.json) |
| 固定响应下的重复运行 | 给定相同工具响应时，智能体多次运行的表现是否一致？ | [运行一致性报告](results/fixed_response_repeatability/consistency_report.json) |
| 评审一致性 | 对相同执行记录多次评分时，评审模型的判断是否一致？ | [重复评审报告](results/judge_repeatability/repeatability_report.json) |
| 智能体横向对比 | 不同智能体处理各类故障的表现有何差异？ | [对比结果汇总](results/comparative_profiling/summary.json) |
| 防护措施评估 | 启用防护措施后，故障处理结果有何变化？ | [防护效果报告](results/mitigation_impact/mitigation_report.json) |

### 人工标注

下载仓库后，可以用浏览器打开本地的[标注页面](experiments/annotation_ui.html)，无需启动服务器。在 macOS 上也可执行以下命令。

```bash
open experiments/annotation_ui.html
```

如果更新了故障注入验证的执行记录，可据此重新生成标注页面。

```bash
python experiments/export_annotation_ui.py --html-only
```

### 重新运行原框架实验

请先按[在线模型配置说明](#配置在线模型)填写所需密钥。根据需要选择下列命令。每个脚本默认将结果写入对应的实验目录，可以用 `--output-dir` 指定新目录，保留原始数据。

```bash
# 验证故障注入
python experiments/run_injection_validation.py

# 固定工具响应并重复运行
python experiments/run_fixed_response_repeatability.py

# 对同一批执行记录进行多轮评审
python experiments/run_judge_repeatability.py

# 对比不同智能体的表现
python experiments/run_comparative_profiling.py

# 评估防护措施的效果
python experiments/run_mitigation_impact.py
```

默认评审模型为 `claude-haiku-4-5-20251001`。故障注入验证默认关闭模型评审，可通过 `--judge` 启用。固定响应、智能体横向对比和防护措施评估默认开启模型评审，可添加 `--no-judge` 仅按预设规则判分。评审一致性实验会多次调用评审模型，默认读取固定响应实验的执行记录。

## 许可证

本项目采用 [MIT 许可证](LICENSE)。
