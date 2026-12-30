# DeepSeek MCP 编程协作

目标是节省 Codex 的实现工作及订阅额度：小任务由 GPT 直接完成，大型且范围明确的任务按需委派 DeepSeek。全局安装后，其他本地项目也可调用；每次调用显式传入实际项目根目录，不绑定本仓库。

## 安装内容与激活

先克隆仓库并在仓库根目录准备隔离的 Python 环境（原开发环境为 Windows、Python 3.13.5；其他版本未实测）：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
# 确认要在本机 Codex 注册后，再运行安装脚本：
.\.venv\Scripts\python.exe scripts\install_global.py
```

安装脚本会备份已有的 Codex 配置，只添加 `deepseek-coding` 的 MCP 条目和一个技能；遇到不同的同名条目会拒绝覆盖。也可以先不执行 `install_global.py`，在隔离环境中运行文末的本地测试与 stdio 冒烟测试；它们不会读取真实 key，也不会调用付费 API。

- 本目录保存服务源码、独立 `.venv`、测试及工具脚本。保持该目录位置不变。
- 用户级 `~/.codex/config.toml` 新增 `[mcp_servers.deepseek-coding]`，已有设置保持原样，并在修改前备份。
- `~/.codex/skills/deepseek-coding` 提供自动发现的任务判断规则；不修改其他项目 AGENTS.md，也不切换 GPT/OpenAI provider。
- 完全退出并重新启动 Codex，再开启聊天，以加载全局 MCP、技能及环境变量。其他项目可能有自己的覆盖配置或管理策略；以 MCP 列表是否出现 `deepseek-coding` 为准。

### 自行设置密钥

在你自己的 PowerShell 窗口运行，隐藏输入 DeepSeek key：

```powershell
& '.\scripts\set-key.ps1'
```

脚本将密钥保存为 Windows 当前用户环境变量 `DEEPSEEK_API_KEY`。它是用户环境中的明文凭据，并不是保险库；不会写入源码、Codex 配置或聊天。不要在聊天中粘贴 key。设置后完全退出并重启 Codex。若脚本策略阻止执行，可在 Windows 的“编辑账户的环境变量”中手动新增同名变量，不需要修改系统执行策略。

服务启动与工具发现不读取 key；只有真实 `implement_task` 请求才读取此环境变量。安装验证使用模拟响应，没有消耗真实 DeepSeek API。

### 在任何项目使用

正常说明任务即可，GPT 依据规模、清晰程度与预期收益判断是否委派。需要明确选择时：

> 这个改动很小，GPT 直接完成。

> 使用 $deepseek-coding 判断这个功能是否值得协作；合适的话让 DeepSeek 一次提供实现和测试补丁，你负责应用及验收。

技能是模型决策指导，不是代码层面保证每个大任务都会调用的硬路由。不要为节省而强行委派所有任务。

## 工具与边界

唯一工具 `implement_task`：

```json
{
  "project_root": "<your-project-root>",
  "task": "修复带有复现步骤的分页问题，同时补充边界测试",
  "files": [{"path": "src/paging.py", "start_line": 1, "end_line": 100}],
  "new_files": ["tests/test_paging.py"],
  "constraints": "遵循现有接口与项目规则，不改无关行为",
  "acceptance": "复现用例和分页边界测试通过",
  "effort": "none",
  "max_tokens": 6000,
  "experiment_id": "paging-collab"
}
```

示例行范围必须符合实际文件。`files` 和 `new_files` 都是项目相对路径；新文件必须尚不存在。默认模型为 `deepseek-flash`，简单的实现使用 `none`，较复杂推理可选择 `low`。无自动模型升级、自动 API 重试或多轮讨论，最多一个并发 API 请求。项目代码发送给 DeepSeek API；代码取自明确指定文件/范围，非全仓扫描。

一次任务上下文最多 60 KB、16 个文件选择；单个源文件最多 1 MB，UTF-8 文本；输出预算 512–6,000 tokens，最终结果最多 60 KB。不支持文件删除、重命名或盲目覆盖现有非空文件。路径逃逸、敏感配置/密钥路径、依赖和产物目录默认拒绝，常见明文 key 形状会阻止发送；模式检查不能识别所有秘密，GPT 仍需合理选取上下文。服务不会直接读取项目 AGENTS.md，GPT 应把相关规则精简放入 constraints。

模型返回精确替换 JSON，服务校验旧文本唯一匹配、允许路径、修改范围、重叠与源文件变更，再确定性生成完整 unified diff。结果只包含补丁、原始文件 SHA-256、短说明、建议验收和用量，不返回模型推理。结果为单个 MCP 文本块，避免重复展示补丁。缺少必需上下文时返回 `needs_context`；截断或无效补丁明确报错，不当作成功。

GPT 应检查并应用补丁，运行必要测试。Git 仓库可将原样 patch 写入 UTF-8 文件，再运行 `git apply --check patch.diff` 和 `git apply patch.diff`；Windows CRLF 项目需要匹配本项目换行规范，必要时用正常本地编辑工具应用。不要直接信任模型的测试建议；服务从未运行这些测试。不自动执行任何返回命令，不执行任何项目写入。元数据日志仅写在安装目录 `data/usage.jsonl`，不含代码、路径、需求正文或密钥。

HTTP 总时间上限 160 秒，MCP 超时 180 秒。不自动重试，因为超时可能已产生费用。真实错误不显示 API 原始响应体或认证头。补丁过大时合理划分任务；测试失败时一次聚焦反馈，反复失败应由 GPT 接手或调整范围。

## 用量 A/B 对比

无需 OpenAI key 或读取认证/聊天日志。先记录额度面板中的**五小时已用百分比**；若面板显示剩余，则填 `100 - 剩余`。以下数值仅为示例，应替换为实际值。`--reset` 是面板上的重置时间，开始/结束必须相同。

相同初始代码、需求、验收标准分别在两个独立新聊天完成。保持 GPT 模型、推理强度和速度模式相同，期间不运行其他消耗账号额度的聊天。A 仅用 GPT；B 允许按规模协作。可以交替 A/B 顺序，累计 3–5 对任务；接近额度重置时不要开始试验。

```powershell
$taskPython = Join-Path $PWD '.venv\Scripts\python.exe'
$taskCompare = Join-Path $PWD 'scripts\compare_usage.py'
& $taskPython $taskCompare begin --pair demo --mode alone --used 20 --reset '2026-10-13 18:00' --model '当前GPT模型及速度模式' --effort '当前推理强度'
# 在独立聊天中从同一初始代码完成任务，明确只用 GPT，再记录新百分比。
& $taskPython $taskCompare end --pair demo --mode alone --used 28 --reset '2026-10-13 18:00' --passed yes --rework 0
& $taskPython $taskCompare begin --pair demo --mode collab --used 28 --reset '2026-10-13 18:00' --model '当前GPT模型及速度模式' --effort '当前推理强度'
# 协作聊天从相同初始代码开始，要求 MCP 使用 experiment_id="demo-collab"。
& $taskPython $taskCompare end --pair demo --mode collab --used 31 --reset '2026-10-13 18:00' --passed yes --rework 0
& $taskPython $taskCompare report --pair demo
```

报告显示额度百分点变化、耗时、验收、返工、DeepSeek tokens 及估算费用。节省率 = `1 - B额度增量/A额度增量`。两组验收都通过、模型/推理设置匹配、A 非零时才计算。记录来自整个账号，百分比存在显示精度和更新延迟，不能认为它是精确的单任务计费。等面板稳定后记录结束值；没有五小时窗口的账号应使用自己可用的计量方式。

DeepSeek 估算使用 2026-10-13 官方 Flash 高峰 USD 费率：每百万缓存输入 $0.006、未缓存输入 $0.30、输出 $1.20。非高峰可能更低，最终以账单为准；价格变更时更新 `usage_metadata`。网络异常等未返回 usage 的请求可能已计费，会在报告中标记估算不完整。

## 维护与停用

```powershell
# 本地测试，无真实 key、无真实 API 调用。
& '.\.venv\Scripts\python.exe' -m unittest discover -s 'tests' -v
& '.\.venv\Scripts\python.exe' 'scripts\smoke_stdio.py'
```

在本目录执行 unittest，或确保本目录在 Python 模块路径中。完整依赖版本保存在 `requirements.lock.txt`；核心直接依赖见 `requirements.txt`。不要自动升级 SDK 主版本。

停用可在 MCP 设置中关闭 `deepseek-coding`，或只在其配置节增加 `enabled = false`。卸载时只移除这个 MCP 节和 `~/.codex/skills/deepseek-coding`；勿整份恢复旧配置，以免抹掉之后的其他设置。源码目录与虚拟环境可以保留。删除密钥环境变量可通过 Windows 环境变量编辑器完成。

参考：[Codex MCP 配置](https://learn.chatgpt.com/docs/extend/mcp?surface=cli)、[Codex 额度说明](https://learn.chatgpt.com/docs/pricing)、[DeepSeek Chat API](https://api-docs.deepseek.com/api/create-chat-completion/)、[DeepSeek 定价](https://api-docs.deepseek.com/quick_start/pricing/)。

## 许可证

原创代码采用 [MIT License](LICENSE)。第三方依赖及其许可证以各自发布包为准；本仓库不包含运行时依赖或模型权重。
