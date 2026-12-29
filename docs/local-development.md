# 本机启动与开发

本页适用于 Windows PowerShell 单机演示。团队共享实例使用[服务器部署](server-deployment.md)。本机模式支持演示账号快速切换，只在回环地址使用。

## 首次安装

准备 Python 3.13、Node 22、npm 和 Git。以仓库根目录为起点，安装[开发依赖](../backend/requirements.lock)、[分析依赖](../backend/requirements-analysis.txt)并构建正式前端。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.lock -r backend/requirements-analysis.txt
Push-Location frontend
npm.cmd ci
npm.cmd run build
Pop-Location
.\scripts\start-local.ps1
```

打开 <http://127.0.0.1:8765>，按 Ctrl+C 停止。端口被占用时可用 `.\scripts\start-local.ps1 -Port 8876`。脚本在启动前检查 `.venv/Scripts/python.exe`、`frontend/dist/index.html` 和端口，初始化账号后启动 Uvicorn，透传服务异常退出码并恢复终端原有环境。

[bootstrap.py](../backend/app/bootstrap.py) 在本机补建缺失的 `admin`、`developer`、`reviewer`。首次凭据写入 `data/local/demo-credentials.txt`，再次启动保留已有密码。不要把演示凭据或该目录交付给他人。

## 环境变量与优先级

已有根目录 `.env` 时直接复用。首次自定义配置可参考 [.env.example](../.env.example)。[Settings.from_env](../backend/app/config.py) 优先读取进程环境，再读文件。相对路径以启动后端时的 `backend/` 为工作目录。若复用其他部署留下的 `.env`，先确认数据库和仓库根目录指向本机资源。

| 变量 | 本机与服务器的含义 |
| --- | --- |
| `IMPACT_MODE` | [启动脚本](../scripts/start-local.ps1)固定为 `local`，Compose 固定为 `server`。 |
| `IMPACT_DATABASE_URL` | 直接运行默认使用 `data/<模式>/impacttrace.db`。本机相对 URL 示例为 `sqlite:///../data/local/impacttrace.db`。 |
| `IMPACT_REPOSITORY_ROOTS` | 后端实际读取的仓库根目录列表。Windows 用分号，Linux/macOS 用冒号。启动脚本保留 `data/local` 并追加、去重自定义目录。`IMPACT_ALLOWED_ROOTS` 在本版本不生效。 |
| `IMPACT_SECURE_COOKIES` | 可设 `0` 或 `1`。直接运行时默认仅在 server 且公开地址为 HTTPS 时开启。本机 HTTP 不要强制开启。 |
| `IMPACT_PUBLIC_URL` | server 必须指定浏览器使用的协议、主机和非默认端口，不含路径。跨机部署时沿用 localhost 会导致 Host 校验返回 400。 |
| `IMPACT_OPENAI_PROXY` | 仅用于 `api.openai.com`，无需代理时不设置。容器入口会移除空值。 |
| `IMPACT_LLM_PROVIDER`、`IMPACT_LLM_BASE_URL`、`IMPACT_LLM_API_KEY`、`IMPACT_LLM_MODEL` | 直接启动的模型预设，已保存的系统设置优先。未配置密钥时仍可进行静态分析。 |

## 接入 TinyDB

已有完整克隆时沿用。新环境在仓库根目录执行以下命令，保留完整 Git 历史。

```powershell
git clone https://github.com/msiemens/tinydb.git data/local/tinydb
(Resolve-Path -LiteralPath data/local/tinydb).Path
```

使用 `developer` 登录，点「接入仓库」，填名称和输出的绝对路径，指定 `reviewer` 并确认。进入「架构拓扑」浏览项目，或在「合并请求」新建固定双提交对比。完整 SHA 与静态复查命令见[样例验证](sample-validation.md)。Git 工作区的提交、分支和暂存操作会改变实际副本，演示历史分析无需执行这些操作。

## 模型和开发模式

本机 `admin`、`user`、`developer` 可点「AI 模型」配置全站模型，`reviewer` 无配置权限。支持 OpenAI 兼容协议（含 DeepSeek）、Anthropic、Gemini 和自定义 Base URL。只向获授权的服务发送相关内容。连接测试和实际生成可能消耗额度。系统设置可能将 API Key 存入 SQLite，勿分享本机数据目录。

开发前端时保持后端监听 8765，另开终端在 `frontend/` 执行 `npm.cmd run dev`，访问 Vite 打印的本机地址。`/api` 由 Vite 代理至 `127.0.0.1:8765`。使用 FastAPI 同源页面检查新界面前，重新运行 `npm.cmd run build`。

局部修改可在 `backend/` 运行 `..\.venv\Scripts\python.exe -m pytest tests/test_analysis_engine.py -k also_changed`，或在 `frontend/` 运行 `npm.cmd run test -- tests/FlowDiffCanvas.test.ts`。完整命令、分支覆盖率以及自包含浏览器测试与当前副本的区别见[测试方案](testing-plan.md)。

## 早期 Kotlin 离线实验

[离线查看器](../frontend/demo/index.html)配合 [LimingjieDesktop 配置](../analysis/profiles/limingjie.json)保留实验记录。手工整理的场景顺序仅适用于该样例。正式工作台入口在 [frontend/src/App.vue](../frontend/src/App.vue)，Kotlin 分析已接入工作台。

如需复看，用实际样例目录替换下方路径。生成的 `analysis.json` 含源码，仅在本机查看。

```powershell
.\.venv\Scripts\python.exe scripts/analyze_repository.py 'C:\repos\LimingjieDesktop' --base HEAD --head WORKTREE
.\.venv\Scripts\python.exe -m http.server 8878 --bind 127.0.0.1 --directory reports/generated/limingjie-demo
```

浏览器打开 <http://127.0.0.1:8878/>。刷新读取保存的结果，修改样例后需重新生成。实验输出和样例仓库不随源码打包。
