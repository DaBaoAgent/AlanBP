# Resource Radar · 资源雷达

**好工具很多，难的是找到它。**

FMHY、Awesome Lists、油猴脚本社区、免费开发资源……有价值的东西散落在各种目录里，普通搜索不一定找得到。

**Resource Radar 把精选资源入口汇总进本地索引，再通过 MCP 交给你的 AI Agent 搜索。** 不用反复翻收藏夹，也不用挨个网站碰运气。

[English](README.en.md) · [在线站点](https://dabaoagent.github.io/AlanBP/) · [快速开始](#快速开始) · [接入 MCP](#接入-mcp) · [后续计划](#接下来做什么)

![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-stdio-333333)
![SQLite](https://img.shields.io/badge/Local_Index-SQLite-003B57?logo=sqlite&logoColor=white)

## 它能帮你找到什么？

| 你想做什么 | Resource Radar 会去哪找 |
| --- | --- |
| 找免费、冷门但实用的软件与网站 | **FMHY** |
| 找某个方向的精选项目清单 | **Awesome Lists** |
| 找能自己部署的知识库、影音服务或自动化工具 | **Awesome Selfhosted** |
| 找免费 API、云服务和开发工具 | **Free for Dev** |
| 找浏览器增强脚本、油猴脚本 | **Awesome Userscripts**、**ScriptCat**、**OpenUserJS**、4 个 GitHub 个人脚本仓库；尝试查询 **Greasy Fork** 实时 API（受阻时用本地缓存） |
| 找免费域名、学生优惠、全免费服务 | **free-for-life**、**stack-on-a-budget**、**free-domains**、**discount-for-student-dev** |
| 找隐私友好工具、开源替代品、Cloudflare 自托管 | **awesome-privacy**、**open-source-alternatives**、**awesome-cloudflare-selfhosted** |
| 找免费编程书籍与课程 | **free-programming-books**（9,000+ 链接） |

你可以这样问 Agent：

> - “有什么能本地部署的 AI 知识库？”
> - “帮我找几个增强 YouTube 使用体验的油猴脚本。”
> - “有没有免费可用的开发 API？”

它就可以先调用 Resource Radar 找候选工具，再顺着原始来源做下一步研究。

## 一次搜索，多份精选目录

`你的问题 → 多源资源索引 → 关键词检索与 URL 去重 → 来源追溯 → MCP / Agent`

当前版本使用 **SQLite + FTS5**，具备本地全文搜索、中文二元切分召回、来源 / 分类 / 状态过滤、按星标 / 来源数 / 最近出现排序、同链接多源聚合去重、断链探活（附超时 / 域名 / HTTP 原因）与同步记录。核心目录下载后保存在本机，可以重复检索。

**最新本地实测（2026-12-28 真实 sync）：28 个目录 / 源、59,018 条去重资源（60,819 条来源记录）；19 个分类中 `other` 仅 758 条（1.3%）。** 这是一次同步结果，不是实时更新的资源总量。

例如查询 **Ollama**，能看到它同时出现在 FMHY 和 Awesome Selfhosted；查询 **YouTube** 用户脚本，也能从 Awesome Userscripts 索引中发现相关项目。

## 快速开始

需要 Python 3.11+ 和 Git。以下是 Windows PowerShell 示例：

```powershell
git clone https://github.com/DaBaoAgent/AlanBP.git
cd AlanBP

py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .

$env:RESOURCE_RADAR_DB = (Join-Path (Get-Location) 'data\index.sqlite3')
.\.venv\Scripts\resource-radar.exe sync
.\.venv\Scripts\resource-radar.exe search "Ollama"
.\.venv\Scripts\resource-radar.exe search "YouTube" --source awesome_userscripts
```

运行状态查看：

```powershell
.\.venv\Scripts\resource-radar.exe status
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

数据质量维护命令（均可重复、增量执行）：

```powershell
# 按最新关键词规则重分类 other 条目（sync 后也会自动执行）
.\.venv\Scripts\resource-radar.exe reclassify
# 批量补全 GitHub Stars / 协议 / 最近提交；设置 GITHUB_TOKEN 可把限速从 60 次/小时提升到 5,000 次/小时
.\.venv\Scripts\resource-radar.exe enrich --limit 1500 --workers 4
# 滚动探活；unknown 会记录 check_reason（timeout / dns / connection / http_403 / http_5xx 等）
.\.venv\Scripts\resource-radar.exe check --limit 1500 --workers 12 --timeout 8
```

没有设置 `RESOURCE_RADAR_DB` 时，默认使用本机用户目录中的 `ResourceRadar/index.sqlite3`；首次搜索之前需要执行一次 `sync`。

## 对外交付：静态搜索站、只读 API 与远程 MCP

一份索引，三种对外形态：完全静态的搜索站、标准库实现的只读 JSON API，以及把同一批 MCP 工具通过 streamable HTTP 暴露出去。

### 1. 静态搜索站（纯 HTML/CSS/JS，可离线搜索）

```powershell
$env:RESOURCE_RADAR_DB = (Join-Path (Get-Location) 'data\index.sqlite3')
.\.venv\Scripts\resource-radar.exe build-site --out dist

# 本地预览（任何静态服务器都行）
.\.venv\Scripts\python.exe -m http.server 8899 --bind 127.0.0.1 --directory dist
# 浏览器打开 http://127.0.0.1:8899/
```

生成内容：

- `index.html`：中文搜索首页，支持关键词、分类 / 来源 / 状态筛选与相关度 / 质量评分 / GitHub Stars / 来源数 / 标题排序，原生 JS 加载分片索引，无后端、无 CDN；
- `rankings.html`：资源质量榜单（综合高分榜 Top 50、分类榜每类前 5、来源数最多 Top 20、新收录 Top 20），首页有入口；
- `cat/<分类>.html`、`src/<来源>.html`、`categories.html`、`sources.html`：分类页与来源页；
- `r/<资源ID>.html`：每条资源的静态详情页（标题、描述、URL、来源列表与原始章节、质量评分、Stars / 协议 / 状态 / 检查时间、「报告失效」「提交新资源」按钮等）；
- `data/shard-XX.json` + `data/meta.json`：前端用的精简分片索引（含 `score` 字段）；
- `api/stats.json`、`api/sources.json`、`api/categories.json`、`api/category/<分类>.json`、`api/rankings.json`：纯静态托管也能直接消费的 JSON 快照。

`dist/` 已加入 `.gitignore`，不会提交进仓库；站点只展示标题、链接、摘要与出处。

**GitHub Pages**：线上站点 <https://dabaoagent.github.io/AlanBP/>（仓库 `DaBaoAgent/AlanBP`）。仓库自带 `.github/workflows/pages.yml`，推送到 `main` 或手动触发后会自动跑测试 → 恢复上次索引缓存 → `sync --enrich 1500` → 滚动探活 `check --limit 300` → `build-site` → 保存索引缓存 → 部署到 Pages（需在仓库 Settings → Pages 把 Source 设为 GitHub Actions）。另一个 `.github/workflows/sync.yml` 每天定时执行「恢复索引缓存 → `sync --enrich 1000` → `check --limit 1500` → 保存索引缓存」，并上传 `sync-report / check-report / status-report` artifact。

两个工作流共用同一份 SQLite 索引缓存（`actions/cache`：key 为 `resource-radar-db-<run_id>-<run_attempt>`，`restore-keys: resource-radar-db-` 命中最近一次），因此探活结果（`status / checked_at / check_reason`）和 GitHub 元数据（`github_stars / license / last_commit`）会跨运行累积，不会在每次空库重建时丢失；缓存丢失时会在空库上重新 `sync` 自愈。当前索引约 51 MB（gzip 压缩后约 20 MB），远低于 GitHub 10 GB 缓存上限；同一 `resource-radar-db` 并发组保证两个工作流不会同时改写状态。探活按 `checked_at` 升序滚动覆盖全库（每天约 1,500–1,800 条），GitHub 元数据按 `enriched_at` 轮转，失败仓库不会一直堵在队首。手动触发一次累积：`gh workflow run "Daily resource sync" -f enrich=1000 -f check_limit=1500`。

列表与搜索默认对 `status=dead` 的疑似失效链接降权，并在卡片上标注「可访问 / 未检查 / 疑似失效」；首页会显示「已探活」数量与最近探活日期，卡片与详情页同时显示最近一次检查的时间与原因。

**自托管**：把 `dist/` 放到任意静态服务器（Nginx、Caddy、对象存储、内网文件服务器）即可，不需要 Python 常驻进程。

### 2. 只读 JSON API（`resource-radar serve`）

```powershell
.\.venv\Scripts\resource-radar.exe serve --host 127.0.0.1 --port 8765
```

标准库 `http.server` 实现，所有响应带 `Access-Control-Allow-Origin: *`，按 IP 做简单滑动窗口限流（默认 120 次 / 分钟，`--rate-limit` 可调，超限返回 429 + `Retry-After`）。

| 路由 | 参数 | 说明 |
| --- | --- | --- |
| `GET /api/search` | `q`、`source`、`category`、`status`（ok/dead/unknown/reported_broken）、`sort`（relevance/score/stars/sources/recent/title）、`limit`（默认 20，最大 100）、`offset` | 搜索并返回 `total`、`results`、`total_indexed`；结果含 `score` 质量分；`q` 与过滤条件至少给一个 |
| `GET /api/resource` | `url` 或 `id` | 单条资源详情与全部出处，未收录返回 404 |
| `GET /api/stats` | — | 资源总数、来源记录数、分类 / 状态分布、最近同步时间、评分覆盖（`scored / avg_score / max_score`）与失效报告数 |
| `GET /api/sources` | — | 28 个来源的条目数、上游地址、上次同步时间与错误 |
| `GET /api/health` | — | 健康检查（不计入限流） |

示例：

```bash
curl "http://127.0.0.1:8765/api/search?q=%E5%85%8D%E8%B4%B9api&limit=5&sort=stars"
curl "http://127.0.0.1:8765/api/resource?url=https://ollama.com/"
curl "http://127.0.0.1:8765/api/stats"
```

### 3. 远程 MCP（streamable HTTP）

同一套 MCP 工具（8 个），不改 stdio 用法，额外提供无状态 HTTP 传输，响应为 JSON，便于远程接入、反向代理与健康检查：

```powershell
# 只起 MCP HTTP（默认 http://127.0.0.1:8000/mcp）
.\.venv\Scripts\resource-radar.exe mcp-http --host 127.0.0.1 --port 8000

# 或者和 JSON API 一起起（API 8765，MCP 8766）
.\.venv\Scripts\resource-radar.exe serve --port 8765 --mcp --mcp-port 8766
```

- 健康检查：`GET http://127.0.0.1:8000/health` → `{"status":"ok",...}`（始终开放，便于探活）
- MCP 端点：`http://127.0.0.1:8000/mcp`（`POST`，`Content-Type: application/json`，`Accept: application/json, text/event-stream`）
- **Bearer 鉴权（可选）**：设置环境变量 `RESOURCE_RADAR_MCP_TOKEN`，或启动时加 `--token <token>`（`serve --mcp` 对应 `--mcp-token`），之后除 `GET /health` 外的请求都必须带 `Authorization: Bearer <token>`，缺失或错误返回 `401`（含 `WWW-Authenticate: Bearer`）。未设置 token 时保持本地开放行为，并在启动日志里提示。
- 远程客户端配置示例：`{"mcpServers": {"resource-radar": {"url": "https://your-host/mcp", "headers": {"Authorization": "Bearer <token>"}}}}`
- stdio 模式不变：`python -m resource_radar.server` 或 `resource-radar mcp`

```powershell
# 公网部署示例：启用 token 并只监听本机，由 HTTPS 反向代理转发
$env:RESOURCE_RADAR_MCP_TOKEN = "换成足够长的随机串"
.\.venv\Scripts\resource-radar.exe mcp-http --host 127.0.0.1 --port 8000 --path /mcp
```

公网暴露时请务必：设置 `RESOURCE_RADAR_MCP_TOKEN`，放在 HTTPS 反向代理（Nginx / Caddy / Cloudflare Tunnel）之后，并透传 `Authorization` 请求头；`/health` 可留给监控探活。服务本身只读索引，不执行、不安装任何脚本。

## 质量评分（0–100）与榜单

每条资源都会计算 `score`（实现见 `src/resource_radar/score.py`，规则也写在模块头部注释里）。各分项相加后应用惩罚，最后截断到 0–100：

| 分项 | 上限 | 规则 |
| --- | --- | --- |
| 基础分 | 5 | 所有被收录资源 |
| GitHub Stars | 25 | 0 / 未富化记 0；否则 `min(25, 5 × log10(stars + 1))`（对数刻度：10 星 ≈ 5 分、1,000 星 ≈ 15 分、10 万星 ≈ 25 分） |
| 多源收录 | 20 | `min(20, 4 × source_count)`，被多个独立目录同时收录加分更多 |
| 链接状态 | 15 | `ok` 15 / `unknown` 8（中性）/ `reported_broken` 4 / `dead` 0 |
| 元数据完整度 | 20 | 有 license +6、有免费额度说明 +5、描述 ≥ 20 字 +4、requires_card 有值 +2、有最近提交 +3 |
| 活跃度 | 15 | 最近提交 ≤90 天 +9 / ≤365 天 +5 / ≤730 天 +2；最近探活 ≤90 天 +6 / ≤365 天 +3 |
| 惩罚 | — | `status=dead` −15；`status=reported_broken` −6；每条失效报告再 −2（最多 −8） |

- `sync / check / enrich / feedback / score` 以及 `build-site` 会自动重算并写入 `resources.score`；也可手动执行 `resource-radar score` 查看前 N 名预览；
- 搜索默认按「关键词相关度 × 4 + 质量分」加权排序，且 `dead` 永远排在存活匹配之后；`sort=score`（CLI / API / MCP）与静态站「质量评分」排序按分数直接排序；
- 静态站 `rankings.html` 提供综合高分榜 Top 50、分类榜每类前 5、来源数最多 Top 20、新收录 Top 20，并输出 `api/rankings.json`；`/api/stats` 体现评分覆盖（`scored / avg_score / max_score`）；
- 不合规内容（影视追剧、gpt4free 类逆向 API）按关键词过滤，不进入榜单主推（仍保留在索引与搜索中）。

## 众包提交与失效反馈

仓库提供两个 GitHub Issue Forms（`.github/ISSUE_TEMPLATE/`）：

- `submit-resource.yml`：提交资源（资源名称、资源链接、分类、一句话描述、免费额度说明、可选来源）；
- `report-broken.yml`：失效反馈（资源链接、发生了什么）。

站点每个资源详情页都有「报告失效」「提交新资源」按钮，指向 `DaBaoAgent/AlanBP` 的预填 issue 模板（`issues/new?template=...&title=...&url=...&body=...`）。

### 自动入库（默认）

`.github/workflows/feedback.yml` 只监听 `issues: [opened]`（Issue Forms 创建时已带上 `submission` / `broken` 标签；只监听 `opened` 避免 `opened` + `labeled` 两次 run 互相抢并发），只处理带 `submission` / `broken` 标签（或标题以 `[提交资源]` / `[失效反馈]` 开头）的表单 issue：普通 issue 直接跳过，已打 `ingested` 标签的也不会处理。流程：

1. 检出仓库并 `pip install -e .`，用 `actions/cache/restore` 只读恢复 `resource-radar-db-` 前缀的索引缓存（本 workflow **不写缓存**，不再与 `pages.yml` / `sync.yml` 争抢可写状态）；
2. 先按版本控制的反馈账本 `data/feedback.json` 对齐 DB（补齐历史提交 / 失效标记），再解析本次 issue；
3. 从 `github.event_path` 读取 issue 事件 JSON（不把 issue 正文拼进 shell），运行 `resource-radar ingest --issue-json <文件> --ledger data/feedback.json`：解析 Issue Forms → 幂等写库 → 把本次反馈追加进账本 → 生成回复评论；
4. 账本有变化时把 `data/feedback.json` 提交并 push 到 `main`；再在 issue 上回帖结果（`created` / `updated` / `duplicate` / `marked_broken` / `not_indexed`，解析失败则回帖错误提示），成功处理的 issue 打 `ingested` 标签并关闭；
5. 账本有变化时执行 `gh workflow run pages.yml` 触发站点重部署（`GITHUB_TOKEN` 的 push 不会再触发 push workflow），pages 恢复缓存后会先按账本对齐 DB 再构建站点；即使缓存被覆盖，账本也会在每次 `sync` / `build-site` 时重新应用。

**为什么用账本**：索引数据库只存在于 Actions cache 里，多个 workflow 同时恢复/保存会互相覆盖（旧缓存跑完 save 成最新 key，把新写入的反馈冲掉）。把社区提交与失效报告落成仓库里受版本控制的 `data/feedback.json`（`key / kind / url / created_at / ref` + 表单字段，按 `sha256(kind|url)[:24]` 去重），让「反馈」成为可追溯的源代码状态：`resource-radar sync` 与 `build-site` 都会调用 `Catalog.apply_ledger()` 幂等补齐，并撤销账本里已经删除的反馈（清理测试数据只需从账本删掉对应条目，下一次 sync 会自动回滚 DB 里的 community 条目 / `broken_reports`）。

权限：`contents: write`（提交账本）、`issues: write`（评论/标签/关闭）、`actions: write`（触发 pages 重部署）。issue 内容视为不可信输入：链接只接受 http/https、最长 2048 字符、禁止空白与控制字符，字段截断后才写库。手动兜底可在 Actions 里对 `Ingest feedback issues` 执行 `workflow_dispatch` 并填写 `issue_number` 重跑（会带 `--force` 绕过 `ingested` 闸门）。

清理某条测试反馈：

```powershell
resource-radar ledger remove --url https://example.com/alanbp-smoke-test
resource-radar sync        # 或等下一次 CI sync / pages 运行，自动撤销 DB 里的旧反馈
```

### 手动兜底（本地）

也可以把 issue 导出为 JSON 在本地处理（带上 `--ledger` 让账本同步更新，然后提交 `data/feedback.json`）：

```powershell
gh issue view 123 --repo DaBaoAgent/AlanBP --json title,body,labels,url > issue.json
.\.venv\Scripts\resource-radar.exe feedback --issue-json issue.json --ledger data/feedback.json
```

- 提交资源：以 `community` 来源幂等写入索引（同一 issue 重复处理返回 `duplicate`，不会重复建条目）；
- 失效反馈：把对应资源标为 `reported_broken` 并累加 `broken_reports`（同一 issue 重放不会重复计数；未收录的链接只记入 `feedback` 表）；
- 所有反馈落在 `feedback` 表（`key / kind / url / resource_id / issue_ref / payload / created_at`），`--form submit|broken` 可强制指定类型，默认按标题 / 标签 / 字段自动识别。

## 接入 MCP

把它接进支持 MCP 的 Agent，资源检索就不再局限于通用网页搜索。

```json
{
  "mcpServers": {
    "resource-radar": {
      "command": "D:\\AgentData\\10_Workspaces\\resource-radar\\.venv\\Scripts\\python.exe",
      "args": ["-m", "resource_radar.server"],
      "env": {
        "RESOURCE_RADAR_DB": "D:\\AgentData\\10_Workspaces\\resource-radar\\data\\index.sqlite3"
      }
    }
  }
}
```

这是**通用 MCP 客户端配置示例**，请把绝对路径替换为实际安装目录，并把 `resource-radar` 条目合并到客户端现有的服务配置中。WAC 不同版本的配置入口可能有所不同；本项目的 WAC 自动注册尚在计划中。

### 现在提供的 8 个 MCP 工具

| MCP 工具 | 作用 |
| --- | --- |
| `search_resources` | 搜本地资源索引，支持来源 / 分类 / 状态过滤与 relevance / score / stars / sources / recent / title 排序 |
| `search_userscripts` | 搜 Greasy Fork（受阻时用本地缓存），失败时回退到本地脚本索引 |
| `inspect_resource` | 查看资源详情与原始出处 |
| `inspect_script` | 读取 Greasy Fork 脚本元数据并检查静态风险线索 |
| `compare_resources` | 并排对比已索引资源的已知信息 |
| `sync_sources` | 更新指定资源目录（自动重分类，可选 GitHub 元数据富化） |
| `source_status` | 查看资源数量、更新时间和同步错误 |
| `check_resources` | 对索引链接做限速探活，写回 ok / dead / unknown 与检查原因 |

Greasy Fork 的实时 API 在部分网络会返回 403；此时会返回上次成功查询的本地缓存（附带缓存时间与降级说明），没有缓存时再回退到本地脚本索引（ScriptCat / OpenUserJS / GitHub 脚本仓库 / Awesome Userscripts）。

## 接下来做什么？

- **把元数据铺全**：在 CI 中用 `GITHUB_TOKEN` 持续 `enrich`，提高 GitHub Stars / 协议 / 最近提交覆盖率。
- **把探活跑全**：每日滚动检查覆盖全部索引，并区分超时、DNS 与明确失败。
- **搜索更聪明**：继续优化中文检索、同义词与多源升权。
- **接进日常工作流**：完成 WAC 实机注册和端到端调用验收。

目标很简单：**你只管说想解决什么问题，Agent 负责帮你找到已经有人做好的工具。**

## 关于资源

Resource Radar 保留原始出处与同步记录，方便你核对工具；找到的脚本不会被自动安装或执行。不同资源目录有各自的许可与使用规则，索引数据保留在本地，**不会被打包上传到本仓库**。

---

**如果你也受够了到处翻资源目录，欢迎提 Issue 推荐值得接入的站点。**
