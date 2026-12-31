# AI-Radar · 资讯雷达

**一台电脑上的个人信息工作台。** 点一次更新，Python 会采集订阅、合并重复资料、逐条评分，生成可离线阅读的网页和 Markdown 简报。遇到值得跟进的问题，可以追踪课题、找原文、核对论文页码，再把结论和出处一起留在知识库。

## 运行新版资讯雷达

Windows 上准备 Python 3.10 或更高版本、Node.js 24.22.1 或更高版本和 npm。推荐使用 Node.js 26。已安装 Git 时，在终端按顺序运行下面的命令。如果下载了 ZIP，解压后在 `website` 目录打开终端，从 `npm ci` 那一行开始执行。

```powershell
git clone https://github.com/DarkFriday0288/AI-Radar.git
cd AI-Radar/website
npm ci --ignore-scripts --no-audit --no-fund
npm run build
npm start
```

打开 [中文精选](http://127.0.0.1:18750/) 后，点「手动更新」采集第一批资讯。下次进入 `website` 目录运行 `npm start` 即可。没有安装像素启动台也可以独立使用。程序只在本机提供服务，个人订阅、模型和密钥需自行配置。

未采集新闻时也能查看[主题目录](http://127.0.0.1:18750/topics)。仓库内置 76 个主题和 350 条中文历史记录，分为公司、产品、模型、技术与协议，记录附公开来源。手动更新后，「相关动态」列出全部匹配报道，「精选归档」保留筛选结果。

![资讯雷达的中文主题页，支持按公司、产品、模型、技术与协议筛选](docs/topics.png)

### 已有启动台和本地数据

旧版把 `radar.py` 放在根目录，新版将它移到了 `src/`。已有旧版时，建议在独立目录安装新版，保留原有启动路径和数据。若要在原目录升级，先备份 `data/` 和自行修改的配置，已连接离线页按钮的用户需在升级前执行 `python -I -X utf8 -B workbench_link.py --remove`。升级后按下方说明重新连接，原有启动脚本里的 Python 文件路径也需加上 `src/`。

安装了像素启动台 1.5.1 的电脑，选择「资讯雷达」后点击「启动」或「打开」，进入[中文精选](http://127.0.0.1:18750/)。在[全部 AI 动态](http://127.0.0.1:18750/all)中点标题可切换个人频道，点「中文」可切换到全部语言并补译现有资料。在「GitHub 榜单」里选周榜、总榜、日榜或月榜。只有按下「手动更新」才会发起一轮采集。

网页版直接使用 [AIHOT 的开源前端](https://github.com/KKKKhazix/AIHOT)，沿用本项目的本地采集、去重、评分及数据文件。首次从源码安装需先按[网页构建与接口说明](website/README.md)完成构建。离线工作台仍提供深度研究、知识库及问答，下面的截图和操作说明对应这个独立窗口。

[快速体验](#快速体验) · [目录结构](#目录结构) · [用户手册](docs/使用说明.md) · [系统架构](docs/architecture.md) · [采集与评分](docs/collection-and-ranking.md) · [深度研究与问答](docs/research-and-qa.md)

![用合成数据生成的资讯雷达首页，左侧为八个频道，中间为今日速览、行业趋势和带评分的资料卡片](docs/workbench.png)

*截图由仓库里的合成示例生成。示例标题、日期、链接和榜单数字仅用于验证功能。*

## 快速体验

准备 **Python 3.10 或更高版本**。基础采集、规则评分和页面生成只需要 Python 标准库。推荐使用 64 位 Windows，离线页按钮调用本机程序需要 Windows 和带 `pythonw.exe` 的 Python 安装。

下文的 Python 命令均在项目根目录执行。如果刚在 `website` 中启动了网页服务，请另开一个终端。如果 Windows 识别不了 `python`，但 `py -3 --version` 显示 3.10 或更高版本，可将命令开头的 `python` 换成 `py -3`。

### 在新目录离线试用

```powershell
git clone https://github.com/DarkFriday0288/AI-Radar.git
cd AI-Radar
python -X utf8 -B src/radar.py --snapshot examples/demo-snapshot.json --open
```

已下载 ZIP 的用户可解压后直接在项目根目录执行最后一行。命令成功后会打开 `ai-radar.html`。浏览器没有自动弹出时，直接双击这个文件。

> **仅在新目录导入示例。** `--snapshot` 会写入当前目录的 `data/state.json`，并按本轮来源重新整理归档。已有个人数据时请用 `--build` 离线重建。

可以用三个动作核对构建结果。

1. 打开「今日速览」，查看八个频道。展开第一条的「评分依据」，核对分项和阅读建议。
2. 切换 GitHub 周榜和总榜。示例里的同一个仓库分别保留周增量与累计 Star，共享一份阅读评分。
3. 查看 `data/status.json`。示例共有 9 个来源、11 条原始记录，合并了 2 条重复记录。最终 `summary.scored` 应为 9。未安装本地模型时使用规则评分，本地生成摘要为 0 属于预期结果。

### 采集真实资料

直接运行以下命令即可完整更新一次。首次使用也可以跳过示例，从这里开始。

```powershell
python -X utf8 -B src/radar.py --open
```

在 Windows 上，首次使用 `ai-radar.html` 的更新、研究或问答按钮前，先在项目根目录运行 `python -I -X utf8 -B src/workbench_link.py --install`，再重新打开页面。连接只对当前 Windows 用户生效。移动目录或更换 Python 后需要重新连接。网页服务的「手动更新」和「补译中文」可以直接使用。

**所有订阅采集均由用户手动触发。** 打开网页、按 F5、启动浏览器都不会在后台更新订阅。一次任务开始后，即使关闭网页，它也会继续运行到结束。无需常驻 Web 服务或定时任务。

## 可以做什么

| 使用场景 | 入口 | 结果和限制 |
| --- | --- | --- |
| 每天快速浏览 | 今日速览、精选简报 | 八频道各选一条，另有 8 条速览和 20 条精读。关联报道保留各自出处 |
| 找到值得阅读的资料 | 动态库、趋势监控 | 可搜索、筛选、查看条目分项和热词趋势。分数衡量阅读优先级，不能证明内容真实 |
| 发现开源项目 | GitHub 热榜 | 日、周、月榜沿用 Trending 顺序。总榜按累计 Star 排序，另有 AI 项目推荐和仓库评测 |
| 追踪一个问题 | 课题追踪 | 对比已打开的采集快照，保留时间线、未读变化、证据和阶段结论 |
| 弄懂一篇论文 | 深度研究 | 区分摘要、网页正文、PDF 页码和原文摘录。可以补检第二轮，遇到访问限制时标明可读范围 |
| 组织个人资料 | 收件箱、知识库 | 收藏、稍后读、笔记、手动关联、保存资料快照，按需导出 |
| 跨资料提问 | AI 问答 | 选择材料并核对预览后再发送给 DeepSeek。未配置密钥时仍能使用本地阅读流程 |

随仓库提供 **228 个采集入口，默认启用 226 个**，覆盖科技、商业、产品设计、科学、学习、股票、AI 和 GitHub。入口包括同一机构的多个栏目和主题检索，成功数量取决于当次访问情况。参考 [Horizon 来源对照](docs/来源对照.md) 和 [内置配置统计方法](docs/collection-and-ranking.md#来源清单如何展开)。

## 处理流程

```mermaid
flowchart LR
    A["手动更新"] --> B["订阅源与公开接口"]
    B --> C["解析、归档、合并出处"]
    C --> D["评分与事件归组"]
    D --> E["HTML 工作台"]
    D --> F["Markdown 简报和榜单"]
    E --> G["追踪课题与个人知识库"]
    E --> H["按需检索和全文阅读"]
    H --> G
    G --> I["用户选材并确认"]
    I --> J["DeepSeek 问答"]
```

- **采集与归档**。常规资料保留最近 30 天，GitHub 累计榜单单独处理。单源失败时尽量保留有效历史。全轮没有得到可用数据时保留上次成果，查看 `data/last-error.json`。
- **评分与去重**。按统一链接、明确的论文编号和满足条件的相同长标题合并，保留每个原始出处。总分 100，包括相关性 30、实用线索 20、资料依据 20、信息增量 15、时效 15。事件归组在资料去重之后执行。
- **研究与问答**。日常更新主要处理标题、简介和来源元数据。深度研究按问题获取可访问的原文，记录读到的内容。本地模型负责可选的摘要与精读，DeepSeek 负责用户主动提交的问答。

## 按需启用模型与 PDF

| 功能 | 配置 | 缺少依赖时 |
| --- | --- | --- |
| 多语言语义评分 | 运行 `python -X utf8 -B src/install_model.py` | 自动采用规则评分，可在分项里查看实际方式 |
| 网页与论文阅读 | HTML 解析内置。PDF 引擎按下面命令安装 | 仍可检索标题、摘要和可读网页。扫描件没有内置 OCR |
| 本地摘要、研究解读 | 兼容的 `llama-server` 和 GGUF 模型，在「模型配置」里选择 | 保留已有摘要，研究可使用关键词和原文摘录 |
| DeepSeek 问答 | Windows 上运行 `python -X utf8 -B src/deepseek_qa.py`，或使用 `DEEPSEEK_API_KEY` 环境变量 | 不会发起付费问答请求 |

```powershell
python -m pip install --target .engine/fulltext -r requirements-pdf.txt
```

评分安装器将模型文件和 Python 依赖放在 `.engine/`，校验下载文件的大小和 SHA-256。量化模型使用 AVX2，安装前请检查处理器和 Python 环境。安装完成后可用 `python -X utf8 -B src/radar.py --build` 重算已采集资料。

| 可选环境变量 | 用途 |
| --- | --- |
| `RADAR_PY` | 可选。指定网页服务执行「手动更新」和「补译中文」时使用的 Python 可执行文件完整路径 |
| `RADAR_LLAMA_SERVER` | 指定推理程序的路径。默认查找 Ollama 安装目录、PATH 和项目内 `.engine/llama-server.exe` |
| `RADAR_GGUF` | 指定自动模式优先使用的 GGUF 文件。其他候选模型可放在 `.engine/gguf/` |
| `OLLAMA_MODELS` | 指定 Ollama 模型目录。未指定时从用户目录下的 `.ollama/models` 查找 |
| `DEEPSEEK_API_KEY` | 用于问答。Windows 设置窗口保存的本机密钥优先，勿把密钥写入仓库 |

## 常用命令和输出

| 命令 | 作用 |
| --- | --- |
| `python -X utf8 -B src/radar.py` | 联网更新一次，生成文件后退出 |
| `python -X utf8 -B src/radar.py --build` | 以已有采集时间重建工作台、简报、榜单，不重新采集 |
| `python -X utf8 -B src/radar.py --build --summarize` | 重建时调用本地生成模型补齐缺失摘要 |
| `python -X utf8 -B src/subscriptions.py` | 管理自定义订阅。验证新订阅会访问对应地址 |
| `python -X utf8 -B src/radar.py --progress --chinese` | 采集一轮，优先生成中文标题和摘要，并记录进度 |
| `python -X utf8 -B src/chinese_reader.py --progress` | 补译已有资料，每轮最多 320 条 |
| `python -I -X utf8 -B src/workbench_link.py --install` | 为当前 Windows 用户连接离线页按钮 |
| `python -I -X utf8 -B src/workbench_link.py --remove` | 解除当前目录的离线页按钮连接，保留已有资料 |

打开 `ai-radar.html` 阅读工作台。Markdown 输出包括 `今日速览.md`、`本周简报.md`、`GitHub周榜.md` 和 `GitHub总榜.md`。排查结果时先看 `data/status.json`，再用 `data/ratings.json` 中的 `uid` 关联 `data/items.json` 和所有原始出处。

## 目录结构

包含 `src/`、`config/` 和 `website/` 的目录就是仓库根目录。Python 命令都在这里运行，网页的 npm 命令在 `website/` 中运行。

| 目录 | 内容 |
| --- | --- |
| [src/](src/) | Python 采集、评分、翻译、研究和问答，主入口为 [radar.py](src/radar.py) |
| [config/](config/) | 内置信息源、频道、兴趣偏好和评分配置 |
| [website/](website/) | 新版中文网页和本地服务，安装与测试见[网页说明](website/README.md) |
| [desktop/](desktop/) | 离线页的 HTML 模板，脚本在 `desktop/js/`，样式在 `desktop/css/` |
| [docs/](docs/) | 使用说明、来源对照、技术文档和截图 |
| [examples/](examples/) | 离线演示快照 |
| [tests/](tests/) | Python 测试和离线页的 JavaScript 测试 |

运行后，`data/` 保存本机数据，`.engine/` 存放可选模型和依赖。生成的 `ai-radar.html`、Markdown 简报和榜单都在仓库根目录。

## 代码导读与技术文档

| 想了解的问题 | 从这里读起 |
| --- | --- |
| 如何使用各页面、订阅、备份和迁移？ | [用户手册](docs/使用说明.md) |
| 一轮更新怎样执行？数据写到哪里？Windows 浏览器怎样调用 Python？ | [系统架构、数据契约与交互时序](docs/architecture.md) · [src/radar.py](src/radar.py) · [src/workbench_link.py](src/workbench_link.py) |
| 怎么添加信息源、手算一条评分、解释榜单名次？ | [采集、评分与榜单](docs/collection-and-ranking.md) · [src/feeds.py](src/feeds.py) · [src/scoring.py](src/scoring.py) · [src/weekly.py](src/weekly.py) |
| 怎样判断研究实际读了多少全文？哪些内容会发给模型？ | [深度研究、全文阅读与问答](docs/research-and-qa.md) · [src/research.py](src/research.py) · [src/deepseek_qa.py](src/deepseek_qa.py) |
| 在哪里改前端？ | [页面模板](desktop/desk.html) · [收件箱](desktop/js/inbox.js) · [追踪](desktop/js/tracking.js) · [知识库](desktop/js/knowledge.js)。修改模板或脚本后用 `python -X utf8 -B src/radar.py --build` 重新生成页面 |

## 开发与验证

新版网页在 `website` 目录安装依赖后运行 `npm test` 和 `npm run typecheck`。完整的浏览器检查见[网页测试说明](website/README.md#验证与排查)。

请在全新副本的仓库根目录执行以下验证，避免演示快照覆盖已有资料。离线页的 JavaScript 测试使用 Node.js 内置测试运行器，无需安装 npm 依赖。

```powershell
python -X utf8 -B src/radar.py --snapshot examples/demo-snapshot.json
python -X utf8 -B src/radar.py --build
python -X utf8 -B -m unittest discover -v
node --test tests/*.js
```

测试覆盖采集异常、重复资料、排名、评分、正文解析、问答桥接和浏览器状态恢复。缺少快照、模型、PDF 引擎或 Windows 专用能力时，部分测试会标记为跳过。测试使用模拟响应，不能据此推断所有外部来源当前都能访问。

## 个人数据与备份

- 浏览器中的收藏、笔记、课题、研究报告和知识关联需要分别备份。更换浏览器、移动项目或清理网站数据前，先从对应页面导出。个人导出文件通常为明文。
- `ai-radar.html` 内嵌本轮资料，`data/` 还可能包含订阅、最近一次研究结果、密钥密文和本机连接凭据。请勿直接分享工作目录。Git 默认排除这些内容、模型、运行日志和生成简报。
- 联网更新会访问已启用的来源。联网研究会把检索词发送到相应检索服务。向 DeepSeek 发送前请检查问题、材料和私人笔记。公开网页可能过期或只提供摘要，重要结论请回到原文核对。
