# 资讯雷达的运行架构与数据契约

资讯雷达按需运行。Python 在每轮采集后生成一份 HTML 和一组 Markdown 简报，浏览器从 HTML 内嵌的数据读取内容。打开网页可以离线阅读，只有手动发起更新、研究、设置或问答等操作时才需要相应的本机能力。

如果刚克隆仓库，建议先在**没有个人数据的新目录**里体验离线流程。下文命令从仓库根目录执行，示例数据见 [demo-snapshot.json](../examples/demo-snapshot.json)。

```shell
python -X utf8 -B src/radar.py --snapshot examples/demo-snapshot.json --open
```

这条命令会生成工作台，也会写入 `data/state.json`。示例数据使用合成内容，页面日期来自示例中的采集时间。不要在一直使用的工作目录执行示例导入，快照中缺少的来源会退出当前归档。

## 1. 系统分层

```mermaid
flowchart TD
    CLI["命令行或网页手动更新"] --> R["radar.refresh"]
    UI["浏览器中的 ai-radar.html"] -->|手动点击| B["Windows 协议桥 src/workbench_link.py"]
    B -->|refresh| R
    B -->|research| Q["research.run"]
    B -->|sources / models| C["来源设置与模型设置"]
    B -->|ask / setup| A["DeepSeek 问答与密钥设置"]
    C --> CFG["data 下的配置文件"]
    CFG --> R
    S["来源清单与解析器"] --> F["feeds.collect"]
    R --> F
    F --> M["归档、去重、频道归属"]
    OLD["上一轮 state.json"] --> F
    OLD --> M
    M --> P["评分、摘要、榜单与简报"]
    P --> H["radar.publish"]
    H --> D["items.json、status.json、Markdown"]
    H --> HTML["ai-radar.html"]
    HTML -->|打开或重新载入| UI
    D -->|本地证据| Q
    Q -->|返回报告| UI
    UI <-->|阅读状态与个人资料| LS["浏览器本地存储"]
```

图中展示的是普通联网更新。离线重建会跳过采集阶段。下表给出各层的代码入口，评分公式、事件合并和榜单口径见[采集、评分与榜单](collection-and-ranking.md)。

| 责任 | 入口 | 主要产物 |
| --- | --- | --- |
| 编排与持久化 | [src/radar.py](../src/radar.py) 的 `main`、`refresh`、`publish` | 归档、页面、统计、Markdown、运行记录 |
| 来源装配与请求 | [src/feeds.py](../src/feeds.py)、[src/horizon_sources.py](../src/horizon_sources.py)、[src/subscriptions.py](../src/subscriptions.py) | 按来源名称索引的采集结果 |
| 来源与模型配置 | [src/sourcecenter.py](../src/sourcecenter.py)、[src/modelcenter.py](../src/modelcenter.py) | 可校验的配置和面板展示数据 |
| 评分及摘要 | [src/scoring.py](../src/scoring.py)、[src/semantic.py](../src/semantic.py)、[src/summarizer.py](../src/summarizer.py) | 每条内容的评分依据、可选摘要、SQLite 缓存 |
| 多视角聚合 | [src/weekly.py](../src/weekly.py)、[src/pulse.py](../src/pulse.py)、[src/digest.py](../src/digest.py)、[src/markets.py](../src/markets.py)、[src/community.py](../src/community.py) | GitHub 榜单、趋势、简报、行情和社区观点 |
| 本机交互 | [src/workbench_link.py](../src/workbench_link.py)、[desktop/manual-update.html](../desktop/manual-update.html) | 用户触发的一次性操作、进度和结果 |
| 研究与问答 | [src/research.py](../src/research.py)、[src/deepseek_qa.py](../src/deepseek_qa.py) | 研究报告、问答结果 |
| 页面渲染 | [desktop/desk.html](../desktop/desk.html)、[desktop/shell.html](../desktop/shell.html) 及 [desktop/js/](../desktop/js/)、[desktop/css/](../desktop/css/) | 带内嵌数据的离线工作台 |

## 2. 从触发到发布

### 2.1 三种数据入口

| 命令参数 | 数据和基准时间 | 本轮会做什么 | 对历史的影响 |
| --- | --- | --- | --- |
| 不指定数据参数 | 启用的来源、本机时钟 | 并发请求、归档、评分、尝试补摘要、行情、社区观点和发布 | 更新状态并追加运行记录 |
| `--build` | 上次成功保存的 `state.sources`、`state.archive`、`state.asOf` | 重新合并、评分、生成页面和简报，默认复用已有摘要 | 不会写回 `state.json` 或追加 `runs.jsonl`，会重写发布文件 |
| `--snapshot 文件` | 文件顶层的来源映射，以最大的 `attempted` 为准 | 跳过常规联网采集、行情请求和社区请求，合并已有归档并发布 | 会写回状态并追加运行记录 |

`--summarize` 允许重建或导入快照时尝试生成缺失的本地摘要。正常采集本来就会尝试补齐，具体取决于模型设置。已有摘要的覆盖率看 `aiSummary.covered`，进度条走完只表示任务已处理。

`--open` 在命令运行后调用默认浏览器。若重复更新被锁拦截，已有页面仍可能被打开。判断是否完成新一轮更新，以 `data/status.json` 的 `asOf`、运行记录和错误提示为准。

### 2.2 来源如何加入采集队列

1. `feeds.builtin_sources(now)` 读取 [config/sources.json](../config/sources.json)，展开新闻检索、GitHub 发现和版本订阅。它还会读取存在的频道、股票与扩展来源清单，检查内置名称和地址是否重复。
2. `feeds.load_sources` 读取 `data/subscriptions.json`，把开关按来源名称合并。配置兼容旧式自订来源数组和包含 `version: 1`、`builtin`、`custom` 的对象。来源中心导出的文件带 `format` 标记，应通过导入界面合并，别直接覆盖工作文件。
3. `feeds.collect` 使用最多 10 个工作线程。不同域名可并行，同一主机按 `pace` 预留下一次请求时段。默认间距 0.4 秒，部分站点单独配置。完成顺序决定进度通知，返回映射按配置顺序重排。
4. `feeds.process` 对部分超时、连接错误和 HTTP 502、503、504 等临时故障等待 1.5 秒后再试一次。单个来源失败会写入它的 `error`，其他来源继续。
5. `feeds.parse` 按 `mode` 选择解析器。普通记录统一清理标题、网址和时间，按同源 URL 取较新的一条。GitHub 趋势榜和累计总榜直接交给 `weekly` 的专用解析器。

**增加公开订阅**优先用来源中心。自订订阅要求 HTTPS 公网域名、默认端口或 443，拒绝账号、地址片段、常见凭据参数和非公网地址。每次重定向都会重新检查目标。内置来源走另一条请求路径，修改内置配置时需要人工核对域名和解析方式。两条路径对响应和 gzip 解压后内容都设有 14 MiB 上限。

### 2.3 一轮增量更新的判定

条件请求使用上一次同地址的 ETag 和 Last-Modified。它节省下载量，页面中的全部条目仍会重新评分。可以在 `data/state.json` 的 `sources` 中找到下列状态。

| 状态 | 当前轮含义 | 历史处理 |
| --- | --- | --- |
| `ok` | 响应已解析。筛选后可能为零条 | 更新本轮来源数据，符合保留条件的旧记录继续存在 |
| `cached` | 上游返回 304，且已有可用的成功记录 | 复用上轮来源内容，更新成功时间。趋势榜同步更新观察时间 |
| `error` | 请求或解析出错 | 普通来源本轮不新增记录，保留窗口内的历史。总榜可以复用上次数据并显示过期状态 |
| `paused` | 之前采集过的来源已暂停 | 正常更新时不发起请求，保留仍符合规则的历史 |

普通记录使用滚动 30 天窗口，时间统一为带 `+08:00` 偏移的 ISO 8601 字符串。解析器会跳过无法确定日期或超出采集时刻一分钟以上的未来记录。页面的日、周、月统计分别按 1、7、30 天计算。

暂停和删除的结果不同。正常更新时，`sourcecenter.retain_disabled` 将仍在配置内的暂停来源带回来源索引。删除来源后，它的独有记录会随下一次正常更新退出归档。同名自订来源地址发生变化时会清理对应旧记录，避免把两个网站混成一条历史。

GitHub 总榜用最新确认的目录替换旧目录，不受普通记录 30 天限制。周榜按 ISO 周存储，每周保留最后一次确认的榜单，最多 8 周。多次观察的滚动增星数不能简单相加。比较名次时优先看同一来源上次成功观察的 `previous`，并检查 `stale`。

## 3. 数据模型与可核对的约束

### 3.1 来源记录、归档和合并条目

这三个层级回答不同的问题。排查漏收时，按从上到下的顺序查找。

| 层级 | 关键字段 | 用途 |
| --- | --- | --- |
| `state.sources[来源名]` | `name`、`url`、`group`、`mode`、`kind`、`status`、`attempted`、`success`、`rows` | 查看本轮请求和解析结果。首次失败时可能没有 `success` |
| 来源内的 `rows[]` | `title`、`url`、`time`、`label`、`desc`、`kind`，可附带榜单或社区字段 | 查看标题、时间的含义及原始出处 |
| `state.archive[来源名\|URL]` | 上述记录加 `source`，部分记录含 `channel` | 归档以来源和网址共同标识一条记录，同一网址可有多个出处 |
| `items[]` | `uid`、`refs`、`tags`、`sections`、`score`、`rating`，可选 `intro` | 每个合并条目只评一次，保留所有出处和频道 |
| `ratings[]` | `source`、`url`、`uid`、`score`、`method` | 将合并条目的分数映射回每个原始出处 |

`radar.normalized` 统一常见的 arXiv、Hugging Face Papers 和 arXiv DOI 链接中的论文编号。普通链接使用去除 `www.` 的主机名、路径、查询和保留下来的片段。通常在更早的 `feeds.safe_url` 步骤已经清除了跟踪参数。

`radar.dedup` 先匹配归一化网址。对符合条件的非模型、非项目、非 arXiv 条目，还会用去掉标点后长度至少为 16 的相同标题合并。主题近似本身不会触发去重。首条代表记录的归一化链接经 SHA-256 计算后取前 16 个十六进制字符作为 `uid`。来源优先级或代表链接改变时，`uid` 也可能变化。

例如，同一篇论文同时出现在 arXiv 和 Hugging Face 的订阅中，会以一条 `items` 记录展示。它的 `refs` 保留两个 `[来源名, URL]`，`ratings.json` 中有两行映射，共用同一个 `uid` 和分数。多频道归属由 `assign_sections` 遍历全部出处生成，所以各频道数量相加可能大于唯一条目数。

### 3.2 如何判断是否有数据丢失

在一轮完整发布完成后，可以用以下关系排查计数差异。一次采集中的“新增”按归档键计算，不能直接当成新增的唯一文章数。

```text
len(state.archive) = sum(len(item.refs)) = len(ratings) = status.scoring.raw
len(items)         = status.scoring.total
status.summary.merged = len(state.archive) - len(items)
```

`build_payload` 会检查出处总数是否等于归档记录数，发现覆盖不全时中止发布。以下检查只读取数量并打印结果，不输出文章、订阅链接或问题正文。在相同目录下执行，不要与正在写文件的更新同时运行。

```python
import json
from pathlib import Path

def load(name):
    return json.loads((Path("data") / name).read_text(encoding="utf-8"))

state = load("state.json")
items = load("items.json")
ratings = load("ratings.json")
status = load("status.json")
raw = len(state["archive"])
assert state["asOf"] == status["asOf"]
assert raw == sum(len(x["refs"]) for x in items)
assert raw == len(ratings) == status["scoring"]["raw"]
assert len(items) == status["scoring"]["total"]
assert status["summary"]["merged"] == raw - len(items)
print({"raw": raw, "unique": len(items), "merged": raw - len(items)})
```

### 3.3 文件职责与恢复边界

| 路径 | 写入时机 | 恢复时的用途 |
| --- | --- | --- |
| `data/state.json` | 常规更新或快照导入在发布后写入 | 重建工作台的主输入，包含来源记录和归档 |
| `data/items.json`、`data/ratings.json` | 每次发布 | 查合并条目及每个出处的评分映射。研究也会读取条目 |
| `data/status.json` | 每次发布 | 除 `items` 外的展示数据，包括来源统计、榜单、模型配置、趋势和简报 |
| `data/github-weeks.json` | 周榜非空且未过期时 | 恢复往期周榜 |
| `data/markets.json`、`data/community.json` | 发布时 | 行情和社区观点缓存，通常可在后续更新中重新取得 |
| `data/vectors.sqlite3`、`data/summaries.sqlite3` | 相应模型或缓存逻辑运行时 | 复用向量和摘要。丢失后重算会增加耗时 |
| `data/runs.jsonl` | 常规更新或快照导入成功写入状态后追加 | 每行一轮，查看 `addedBeforeMerge`、模型和摘要覆盖变化 |
| `data/last-error.json` | 本轮未取得任何有效来源记录时 | 记录失败时间和来源错误。文件可能来自先前失败，需对照时间 |
| `data/subscriptions.json`、`data/model-settings.json` | 保存对应设置时 | 本机订阅和模型选择，独立于文章更新 |

`radar.output` 为每个文件在同目录写临时文件，再使用 `os.replace` 替换。单个文件的替换与整批输出的一致性是两件事。发布时先渲染 HTML，再依次写入 JSON、榜单、简报等产物，最后替换工作台 HTML。正常更新随后才更新 `state.json` 并追加日志。中途磁盘写满或文件被占用时，可能同时出现不同轮次的文件。

若只改了模板、HTML 损坏或输出时间不一致，先保留原目录副本，确认 `state.json` 可读，再执行以下命令。重建会沿用该状态的时间基准。

```shell
python -X utf8 -B src/radar.py --build
```

如果状态本身损坏，先恢复备份。仅凭 `items.json` 无法还原完整的来源状态和条件请求信息。首次使用且没有状态时，需要先正常采集或在新目录导入示例快照。

## 4. 静态页面如何持久化个人资料

### 4.1 渲染与加载

`radar.render` 读取 `desktop/desk.html`，把 JS、CSS 模块写入对应注释占位符，再将紧凑 JSON 写入唯一的 `/*RADAR_PAYLOAD*/` 位置。嵌入时会转义尖括号、`&`、行分隔符等字符，避免标题中的标记提前结束脚本。完整页面还会把工作台和手动更新模板装入 `desktop/shell.html`。

修改前端时编辑源模板和模块，随后在仓库根目录执行 `python -X utf8 -B src/radar.py --build`。直接编辑生成的 `ai-radar.html` 会在下次发布时被覆盖。工作台的主数据已经内嵌在页面中，只替换 `data/items.json` 不会更新浏览器里的列表。

`--fragment` 额外生成精简预览。它对展示条目抽样，省略研究、设置和知识库等完整模块，限制渲染片段不超过 990,000 字节。写入后会校验文件内容并返回物理路径。预览可能仍包含来源信息，不能当作脱敏导出。

### 4.2 数据分别存在哪里

页面文件与浏览器中的个人资料独立保存。更换浏览器、浏览器配置目录或本机文件路径后，原来的浏览器存储可能不可见。移动安装目录前，应在原页面完成各模块的导出。

| 浏览器键 | 维护模块 | 内容与迁移行为 |
| --- | --- | --- |
| `ai-radar.research.2` | [desktop/desk.html](../desktop/desk.html) | 当前页面、专题、筛选、任务状态和榜单偏好 |
| `radar.personal.v1` | [desktop/js/inbox.js](../desktop/js/inbox.js) | 收藏、稍后读、链接、笔记、关键词及已读状态。导入个人 JSON 时按标识合并，已有资料优先 |
| `radar.reports.1` | [desktop/js/research.js](../desktop/js/research.js) | 最近 10 份研究报告，可逐份导出 Markdown |
| `radar.tracking.v1` | [desktop/js/tracking.js](../desktop/js/tracking.js) | 课题、命中资料和个人结论。导入前需要确认，确认后替换现有追踪记录 |
| `radar.knowledge.v1` | [desktop/js/knowledge.js](../desktop/js/knowledge.js) | 知识卡片与关联。导入时合并快照，不能替代持续追踪规则的备份 |
| `radar.models.v1`、`ai-radar.source-center.v1.` 加路径 | [desktop/js/settings.js](../desktop/js/settings.js)、[desktop/js/sourcecenter.js](../desktop/js/sourcecenter.js) | 页面缓存。来源和模型的持久配置仍由 Python 读写工作目录 |

上表为 `localStorage`。另有 `sessionStorage` 保存当前标签页的 `radar.update.v1`、`radar.research.pending` 和 `radar.research.draft`，用于页面重载后恢复等待状态或输入内容。浏览器配额不足、用户清理站点数据、无痕模式结束都可能影响持久化。

备份时至少分别核对个人资料、追踪课题、知识库和订阅配置。问答结果可主动存入知识库或导出。浏览器删除研究记录后，本机最近一次研究结果仍可能保留在 `data/research-progress.js`，后续研究会覆盖该交接文件。

## 5. Windows 页面操作与权限边界

### 5.1 连接与解除

`src/workbench_link.py --install` 根据项目根目录生成协议名称，并将其注册到当前用户的 `HKCU\Software\Classes` 下。命令使用本机的 `pythonw.exe` 和 `src/workbench_link.py --from-page`。协议桥记录所属脚本路径，避免修改其他应用拥有的同名入口。

```powershell
python -I -X utf8 -B src/workbench_link.py --install
python -I -X utf8 -B src/workbench_link.py --verify
```

验证时使用安装连接时的同一个解释器。迁移目录或 Python 环境前，先从原目录执行 `python -I -X utf8 -B src/workbench_link.py --remove`，迁移后在新目录重新连接。解除操作会停用本地连接文件中的凭据并移除属于当前安装的注册项，已有页面和资料仍可用。

### 5.2 更新和研究通过本地文件返回结果

```mermaid
sequenceDiagram
    actor U as 用户
    participant W as 本地工作台
    participant B as Windows 协议桥
    participant R as Python 任务
    participant F as 本地文件
    U->>W: 更新一次
    W->>B: refresh + 安装票据 + 随机任务 ID
    B->>B: 校验协议、格式和票据
    B->>R: 申请 refresh.lock
    alt 已有写入任务
        R->>F: manual-busy.js
    else 获得锁
        R->>F: manual-progress.js 持续写进度
        R->>F: 发布页面和数据
        R->>F: 返回 done 或 error
    end
    W->>F: 仅读取与当前任务 ID 匹配的结果
    W->>U: 提示结果，必要时等待用户保存草稿
```

浏览器从 `data/workbench-link.js` 取得安装票据。页面只在 `file:` 下启用连接。更新 URI 只接受两个 32 位十六进制字段，分别是票据和任务 ID，不能由页面传入脚本路径或任意命令行参数。

`radar.single_writer` 用操作系统文件锁保护 `data/refresh.lock`。命令行刷新、页面更新、页面研究及桥接的设置操作共用这把锁。锁文件在程序退出后可以继续存在，判断是否忙碌要看能否取得系统锁。重复请求会收到忙碌提示，更新与研究各有单独的忙碌文件，避免覆盖正在进行的进度。

更新进度依次包括 `sources`、`market`、`score`、`summary` 和 `publish`。页面仅在等待任务时轮询本地文件。等待启动超过约 60 秒，或已接收进度后约 10 分钟没有新进度，页面会结束等待。结束等待不会终止正在执行的 Python 进程。

研究使用 `research` 操作，通过 `research-progress.js` 和 `research-busy.js` 返回。研究参数是经过 URL 安全 Base64 编码的 UTF-8 JSON，支持 `q`、`days`、`mode` 和可选的 `rounds`。桥接层限制问题为 1 到 180 字符，时段限 7、30、90、365 天，模式限 `local` 或 `web`，轮数限 1 或 2。**Base64 不提供保密性**，研究问题会出现在协议 URI 中。联网研究还可能把提取的词发送到公开检索服务，请勿填写敏感问题。

### 5.3 问答、设置和凭据

| 操作 | 处理方式 | 本地边界 |
| --- | --- | --- |
| `ask` | Python 临时监听 `127.0.0.1` 的随机端口，接收一次 `POST /ask` | 请求体上限 112 KiB，最多 8 份材料 |
| `models`、`sources` | 同一种短时通道，分别处理对应路由 | 请求体上限 1 MiB。来源导入另有限制，最多 250 个自订来源及 512 KiB 配置 |
| `setup` | 调出本机 Tk 设置窗口 | 本机保存的密钥位于 `data/.deepseek.dpapi`，由当前 Windows 用户的 DPAPI 保护 |

问答和设置 URI 包含任务标识及一次性随机值，正文通过本机 POST 传输。页面取得 `qa-progress.js` 或 `settings-progress.js` 中与任务匹配的就绪端口后，发送 `X-Radar-Once`。服务端核对路由、Host、`Origin: null`、一次性随机值和 JSON 类型。默认等待请求的时间为 45 秒，模型处理耗时另计。允许的预检请求不消耗这次提交机会。

DeepSeek 的调用由本机 Python 发出，发送的是经校验的问题、所选材料和前文。密钥优先从本机保护文件读取，取不到可用值时才读取环境变量 `DEEPSEEK_API_KEY`。从设置窗口移除本机密钥不会删除环境变量。联网问答可能产生费用。普通采集、评分和摘要使用各自的处理路径，不需要把资料发给 DeepSeek。

**信任范围**包括本机源码、模板和工作目录。进度文件由浏览器作为脚本加载，安装票据也保存在本机文件中。不要导入别人提供的整个 `data/`，不要公开分享带票据的 URI、生成的页面、研究交接文件、个人备份或密钥文件。需要报告故障时，优先提供错误类别、计数和时间。

## 6. 定位故障和验证改动

| 现象 | 首先检查 | 下一步 |
| --- | --- | --- |
| 全部来源暂停 | 来源管理中是否还有启用项 | 恢复至少一个来源后再次手动采集 |
| 本轮没有可用条目 | `data/last-error.json` 的时间和错误类型 | 检查网络、证书和来源地址，失败轮次会保留先前页面 |
| 某个来源有响应却没有展示 | `seen`、`dated`、`filtered`、`latest` 与 `rows` | 检查时区、保留窗口和相关性规则，再沿 `archive`、`refs`、`sections` 查找 |
| 订阅刚保存，旧内容还在 | 页面顶部的数据时间 | 正常采集一次。离线重建沿用旧状态中的来源记录 |
| 只有规则评分或摘要缺失 | `status.scoring.error`、`status.aiSummary.error` 和模型设置 | 检查本机运行环境。修复后用 `--build --summarize` 补齐可生成的摘要 |
| 工作台已连接却没有启动确认 | 是否通过本地文件打开、浏览器是否允许启动应用 | 核对安装目录和解释器，用 `--verify` 检查，再用命令行运行以查看具体错误 |
| 页面显示进度中断 | 最新进度时间、输出修改时间、是否仍有任务运行 | 等待任务结束再重载。不要直接删除锁文件或反复启动 |
| 换电脑后收藏为空 | 旧浏览器的本地存储和各模块备份 | 分模块恢复。只复制项目目录无法迁移浏览器资料 |

修改采集、存储、协议桥或页面后，可按模块运行回归测试。下列用例使用测试输入和模拟对象，不需要自己的 API 密钥。

```shell
python -X utf8 -B -m unittest -v tests.test_radar tests.test_progress tests.test_workbench_link tests.test_research_bridge
python -X utf8 -B -m unittest -v tests.test_subscriptions tests.test_sourcecenter tests.test_deepseek_qa
node --test tests/*.js
```

新增解析器时，先用最小公开样例测试 `feeds.parse`，覆盖正常数据、空列表、重复链接、未来时间和非预期 HTML。再验证首轮成功、次轮 304、单源失败、全源失败这四条路径。最后在干净目录重建页面，运行第 3 节的计数检查，确认原始出处和合并条目仍能双向追溯。
