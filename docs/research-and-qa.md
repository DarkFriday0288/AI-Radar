# 深度研究、全文阅读与 AI 问答

一次研究要回答三个问题。找到了哪些材料？实际读到了哪些部分？结论由哪些证据支持？本页从一次手动研究开始，说明如何核对这些信息，以及在什么情况下资料会离开本机。

- [从一次研究开始](#从一次研究开始)
- [执行流程与数据结构](#执行流程与数据结构)
- [检索、排序与多轮核验](#检索排序与多轮核验)
- [全文阅读与证据覆盖率](#全文阅读与证据覆盖率)
- [GitHub 项目评测](#github-项目评测)
- [本机生成与模型配置](#本机生成与模型配置)
- [DeepSeek 问答](#deepseek-问答)
- [知识库与资料关联](#知识库与资料关联)
- [数据留存和分享边界](#数据留存和分享边界)
- [离线复现与故障定位](#离线复现与故障定位)

## 从一次研究开始

以「端侧大模型推理最近有哪些进展？手机实测时有没有报告功耗？」为例。

1. 在 Windows 上，从仓库根目录运行一次 `python -I -X utf8 -B src/workbench_link.py --install`，用同一目录生成的 `ai-radar.html` 打开工作台。允许浏览器按提示调用本机应用。注册情况可以用 `python -I -X utf8 -B src/workbench_link.py --verify` 检查。
2. 在「领域深度研究」输入问题，选「近 30 天」和「多轮核验」。想先检查现有资料就用「仅查本地」，需要补充公开资料和尝试获取原文时选「联网查新」。
3. 点击「开始研究」。完成后先展开「检索范围与来源」，检查本地库截止日期、成功响应的入口、联网入选数与正文覆盖情况。即使检索入口正常返回，也可能没有一条新资料入选。
4. 在「交叉核对与反方证据」里查找有没有同类设备、同一负载和测量时长的对照。点结论旁的 `[n]` 回到「证据时间线」，展开原文笔记。假如只看到内存下降，缺少设备功耗或续航数据，应保留「耗电是否下降尚待核实」。
5. 用「导出 Markdown」保存问题、研究过程、引用和局限。需要进一步解释时，点「问 DeepSeek」，检查勾选资料，再手动发送。已存在同一问题的较早报告时，可以用「对比上次研究」检查变化。

| 入口 | 使用的材料 | 什么时候对外发请求 |
| --- | --- | --- |
| 仅查本地 | `data/items.json` 的已采集条目，可选用本机向量模型和生成模型 | 不请求公开检索、原文或云端问答接口。运行本机生成时使用回环网络 |
| 联网查新 | 本地候选、公开索引、符合条件的公开原文和项目记录 | 发送检索词给相应索引，请求候选文档、站点抓取规则以及必要的项目元数据 |
| AI 问答 | 本次勾选的资料片段、问题和界面显示的前文。通用问答不带资料 | 点击「发送给 DeepSeek」后由本机 Python 请求云端模型，可能产生费用 |
| 个人知识库 | 浏览器中现有的记录、快照和关联 | 搜索和建立关联在本机完成。转到问答后仍要手动发送 |

**研究与问答各自独立。** 配置 DeepSeek 密钥不会启用本地精读。没有本机生成模型时，研究仍可以筛选资料、抽取短引和列出可供核对的来源。

## 执行流程与数据结构

`desktop/js/research.js` 负责表单、进度、历史和导出。[`src/workbench_link.py`](../src/workbench_link.py) 校验来自页面的请求并取得与更新共用的单写入锁。[`research.run()`](../src/research.py) 读取资料并返回一个字典。研究不会把一次性的检索结果并入主动态库。

```mermaid
flowchart TD
    Form["研究问题、时间范围、模式和轮次"] --> Plan["提取主题词"]
    Cache["本地条目"] --> Rank["筛选、去重和重排"]
    Plan --> Rank
    Plan -->|联网且有可用检索词| Search["公开检索与项目快照"]
    Search --> Rank
    Rank --> First["首轮证据与编号"]
    First -->|联网入口成功| Read["抓取公开正文、分块、定位短引"]
    First -->|仅查本地或没有可读正文| Verify["按需补查限制和反例"]
    Read --> Verify
    Verify --> Analyze["分项分析、交叉核对和证据局限"]
    Analyze --> Report["浏览器报告和 Markdown 导出"]
    Report -->|选择问答| Preview["预览并勾选本次材料"]
    Preview -->|手动发送| API["DeepSeek"]
```

### Python 调用

```python
import sys

sys.path.insert(0, "src")
import research

def progress(stage, done, total):
    print(stage, done, total)

report = research.run(
    "端侧大模型推理最近有哪些进展？",
    days=30,
    mode="local",
    rounds=2,
    progress=progress,
)
print(report["stats"], report["coverage"])
for evidence in report["evidence"]:
    print(evidence["id"], evidence["basis"], evidence["title"])
```

在项目根目录运行。`mode` 省略时默认为 `"web"`，若只想读本地库请显式写 `"local"`。问题去掉首尾空白后应为 1 至 180 个字符。`days` 支持 7、30、90、365，`rounds` 为整数 1 或 2，默认单轮。进度回调接收阶段名、已完成数和总数，总数暂不明确时可为 0。

直接调用返回内存对象。若需要工作台的任务互斥、状态文件和历史记录，应从页面发起。Python 调用不会自动把返回值写进浏览器。

| 返回字段 | 如何解读 |
| --- | --- |
| `question`、`mode`、`days`、`asOf`、`since`、`cached` | 查询条件、研究时点、窗口起点和本地库快照时间。日期以北京时间展示 |
| `terms`、`angle`、`checks` | 主题词、研究重点、各检索入口的结果。`checks[].count` 在跨来源去重之前统计 |
| `stats`、`counts` | 候选统计、入选的本地和联网条数、排序方式及各资料类型的入选数量。`matched` 不代表全网结果总数 |
| `evidence[]` | 本次报告的证据目录。`id` 从 1 开始，`origin` 区分本地和联网，`round` 记录入选轮次，`label` 解释日期口径，`basis` 说明证据层级 |
| `coverage`、`evidence[].reading`、`fetchIssue` | 取得和使用正文的数量、每条记录的分段阅读情况及可能的失败原因。未尝试抓取时 `coverage` 可以是空对象 |
| `rounds[]`、`crossChecks[]` | 每轮的原因、搜索词、触发核验的 `refs`、本轮入选的 `ids`、新增数量和可比条件 |
| `sections[].findings[]`、`answer[]`、`plain` | 分项陈述、综合结论和通俗解释。`generated` 标记分项是否使用模型生成，`plain` 可以为空 |
| `review`、`gap`、`followups`、`warnings` | GitHub 项目评测、证据缺口、后续问题和降级提示。普通领域研究的 `review` 为 `None` |

证据时间线按日期显示，编号仍按入选顺序。比较两份报告时，应按标题和原始链接核对，编号只在各自的报告内有效。

## 检索、排序与多轮核验

### 从问题得到候选资料

[`research.planning()`](../src/research.py) 先识别规范的 GitHub 仓库名，再检查普通问题中的邮箱、密钥样式、长数字、部分本机路径和链接。命中敏感模式时停止构造公开检索词，仍可在本地筛选。这个检查只能识别部分明显模式，**不要把内部课题、凭证或个人身份信息填入公开检索问题**。

普通问题优先保留已知的双语主题词，合并本机模型产生的中英文短语、别称和规则回退词，清理后最多保留 4 个。公开入口从中选择中文和英文查询，各入口的参数和日期字段由 [`src/research_sources.py`](../src/research_sources.py) 生成。

| 首轮入口 | 时间和内容口径 |
| --- | --- |
| Google 新闻中文、英文 | 报道发布日期。新闻索引可能只提供标题和媒体名称 |
| arXiv | 预印本首次提交日。与同行评审后的正式发表日可能不同 |
| OpenAlex、Crossref、Europe PMC | 分别使用收录的发表日、在线发表日或发表日、首次发表日。开放位置可用于进一步读取正文 |
| GitHub 仓库搜索 | 最近代码推送日，排除归档和派生仓库，按星标数请求候选 |
| Hacker News | 社区提交日。原始文章可能早于该日期 |

首轮最多并发 8 个检索任务，每个入口解析后最多保留 24 条，部分入口的请求数量更少。索引请求默认超时 10 秒，响应与 gzip 解压后的大小各限制在 3 MiB。多个入口命中相同 URL 时，合并较长简介和可用的开放全文位置。

### 研究排序与去重

[`src/research_rank.py`](../src/research_rank.py) 先核对时间、主题和限定词，再做语义重排。研究排序服务于当前问题，与首页资讯分数分开计算。

1. 归一化中英文别名，保留强主题及必要的限定词。例如明确问「端侧大模型推理」时，仅提到端侧视觉模型的条目可能被排除。标题或简介开头必须包含关键主题。
2. 常规主题得分为 `round(35 × 命中概念比例 + 25 × 标题命中概念比例)`。再加入新鲜度 `18 × 0.5^(资料年龄天数 / max(3, days × 0.3))` 与简介长度加分 `min(14, 简介长度 / 24)`。榜单快照、弱匹配和偏题的数据集会被扣分。完整匹配指定仓库名的 GitHub 项目有额外优先级。
3. 用规范链接、对应的 arXiv 标识和归一化标题去重。对长度至少 16 的标题还会比较连续三字符片段，数字序列相同且交集达到较大片段集合的 83% 时，视为近似重复。
4. 通常取排序前 96 条尝试 MiniLM 重排。用问题和前两个主题词求最大向量相似度，加入 `26 × 相似度`。已有向量缓存只读，缺失项在内存编码。依赖不可用时回退到主题匹配。
5. 逐条选入。每已有一条同来源、同类型证据，后续同来源分别减 7 分、同类型减 2 分。Google 新闻按媒体名区分来源，其他资料通常按域名区分。

### 第二轮如何核验

[`src/research_rounds.py`](../src/research_rounds.py) 使用固定的补查方向。单轮最多 18 条。多轮模式第一轮最多 12 条，第二轮最多新增 6 条，首轮编号不变。没有首轮材料时不会扩大检索。

以「端侧大模型」为例，首轮若提及功耗或电池寿命，核验方向可以是「能耗 实测」或 `energy benchmark`。项目评测侧重「使用 反馈」。首轮材料决定检查哪个方向，补查词来自经过约束的原主题和固定词表，避免直接拼接文中的任意指令。没有合适的公开词时只在本地补查。

- 普通主题补查中英文 Google 新闻和 OpenAlex，项目评测把 OpenAlex 换成 Hacker News。每个入口最多采用 8 条。
- 将补查结果和本地库用原问题重新筛选，候选上限为 48，再排除首轮重复项。优先选择包含限制、反例或指定核验主题的材料，并考虑新来源。
- 交叉核对寻找两个不同来源共同提到的指标，例如能耗、显存、响应速度、准确率、成本或兼容性。出现共同指标只能说明值得对照，还需核实测量条件、样本与两文是否使用了同一组数据。
- `rounds[1].searched` 反映是否有补查入口记录，`added` 表示实际新增量。新增为 0 可能由重复、主题不相关、查询失败或本地资料有限造成。找不到反例时不能据此宣称结论成立。

## 全文阅读与证据覆盖率

联网研究在公开入口有成功响应时，对入选的合适资料尝试获取正文。入选资料可能来自本地库。仓库的发布记录和用户反馈快照不进入精读队列。仅查本地时不补抓原文。

### 从 URL 到可读文字

[`src/fulltext_fetch.py`](../src/fulltext_fetch.py) 负责访问和下载，[`src/fulltext_parse.py`](../src/fulltext_parse.py) 负责从字节提取正文。

| 材料 | 读取方式与可能缺失的内容 |
| --- | --- |
| arXiv 论文 | 识别论文编号，依次尝试 PDF 和 HTML。单独的摘要页不作为正文 |
| DOI 和开放论文 | 优先采用公开索引提供的开放链接。没有现成位置时可查 OpenAlex 的 `best_oa_location`。支持 Europe PMC 的 JATS XML |
| 文章 | 优先提取正文容器、`article` 或 `main`，去除导航、脚本、广告、脚注等。动态脚本生成的内容可能缺失 |
| GitHub 仓库 | 通过 README 接口读取默认分支的文件。核对类型、编码、长度和浏览器链接，去掉大段围栏代码、图片标记等 |
| 新闻聚合页 | Google 新闻索引链接缺少可直接读取的原文时保留标题和来源，在 `fetchIssue` 说明限制 |

下载器仅接受符合检查的公开 HTTPS 地址，校验解析得到的网络地址，连接时保留原主机名用于 TLS 验证。候选链接和重定向都要重新通过地址检查。读取前按站点检查 `robots.txt`，规则缓存约 15 分钟。明确禁止抓取、需要登录或付费、无法确认抓取许可时，相关正文可能被跳过。

| 限制 | 实现值 |
| --- | --- |
| 单条资料候选 URL | 最多尝试 5 个，站点规则请求另计。单条下载流程时间预算 18 秒 |
| 体积 | 常规文件 16 MiB，HTML 4 MiB，README 解码后 1 MiB，`robots.txt` 512 KiB |
| PDF | 独立 Python 子进程，解析超时 12 秒，最多 180 页，每页提取文字最多 50,000 字符，累计最多 600,000 字符 |
| PDF 引擎 | 子进程以隔离模式启动，优先从 `.engine/fulltext/` 加载 `pypdf`。引擎缺失或版本不支持所需参数时可能没有可读页面 |

加密 PDF、扫描图像、公式、复杂表格和多栏排版可能无法完整提取。解析器会尝试清理重复页眉页脚、链接和参考文献，并排除过短文本、摘要重复页及访问限制提示。读取区间使用 PDF 文件物理页码或抽取后的正文段号，网页段号可能与原页布局不同。

### 从文字到可核对的笔记

[`research_read.enrich()`](../src/research_read.py) 分开统计获取、阅读和用于报告三个环节。

1. 最多 4 个抓取工作线程，按段落和句子切块，目标块大小为 10,800 个 UTF-8 字节。超长段落继续切分，保留页码和段号。
2. 每轮从可读资料中优先选择最多 9 份。根据问题词、实验结果、限制、方法和指标排序，参考文献密集的段落降权。先给每份分配一个重点块，再按文档优先级补读，单轮最多安排 27 个块，最多并行 3 个阅读任务。单块内部可能重试，27 是块预算。
3. 有本机生成模型时，每个块请求一个转述要点 `point` 和一个用于定位的 `anchor`。程序在原块中查找唯一匹配的位置，成功时才保留 `quote` 和更精确的页段信息。匹配失败时可能仅保留块范围与转述。英文短引和中文短引都受长度限制。
4. 没有本机生成模型时，根据关键词和结果、条件、限制等线索，给每份候选正文最多选一条短摘录，并标记 `extract=true`。这个路径不会生成综合结论或通俗解读。
5. 返回报告前删除内部字段 `_body` 和候选开放链接 `open_urls`。报告保存出处、原文地址、笔记或短摘录等信息。下载文件本身只在本次处理期间使用。

| 读数 | 含义 |
| --- | --- |
| `coverage.attempted` | 进入正文读取队列的资料数量 |
| `coverage.fetched` | 实际提取出可读文字的资料数量 |
| `coverage.used` | 至少生成一条可用笔记或关键词短摘录的资料数量 |
| `coverage.excerpts` | 使用关键词短摘录的资料数量，包含在 `used` 中 |
| `coverage.complete` | 有正文要点且 `reading.read == reading.blocks` 的资料数量 |
| `reading.passages[]` | 片段序号、位置、物理页、转述或摘录、可选的原文短引 |

例如，某篇论文分成 12 个块，成功处理 4 个，其中 2 个产生有效笔记。该文对 `fetched` 和 `used` 各贡献 1，对 `complete` 贡献 0。模型读完一个块后也可能判断其无关，所以 `read` 与笔记数不必相等。即使 `complete` 为 1，也只能说明程序处理过这份文档全部**可提取的文字块**。表格中的数字和图片结论仍应回到原文核实。

## GitHub 项目评测

在研究输入框使用规范的 `owner/repo`、`https://github.com/owner/repo` 或 `owner/repo 项目评测`。使用公开仓库名，避免加入子路径、查询参数、授权信息和私人仓库名。

[`src/research_project.py`](../src/research_project.py) 对仓库名做严格匹配。联网时并发请求三个公开接口，超时 6 秒，单响应最多 1 MiB。即使无法确认公开状态，仓库名也已经发送到 GitHub。确认失败会跳过向其他索引发送该项目名的检索步骤。

| 路径，相对 `https://api.github.com/repos/{owner}/{repo}` | 用途 |
| --- | --- |
| 仓库根路径 | 校验 `private == false` 和 `full_name`，读取语言、描述、归档状态、创建日期、最近推送日期和标准许可证标识 |
| `/releases?per_page=5` | 在最多 5 条样本中排除草稿和预发布，保留最近的一个正式版，若早于所选时段则注明 |
| `/issues?state=open&sort=updated&direction=desc&per_page=15` | 按最近更新取最多 15 条，过滤拉取请求，保留最多 2 个开放问题的标题、编号和日期 |

这些条目以**采集时点**形成快照，发布日、推送日和问题更新时间在内容里单列。README 通过前述正文读取流程补充。成熟度判断优先看归档、近期推送和可见发布记录。试用建议按项目描述选择，例如信息聚合工具可比较漏收率和重复率。

评测过程中不克隆仓库、不执行安装脚本、不运行测试或性能基准。近期推送反映活跃程度，开放问题属于待复核的个案。样本中没有正式发布不能推断从未发布，未识别许可证也不能推断可自由分发。

## 本机生成与模型配置

「模型配置」的检测功能读取文件和配置状态。可用选项由 [`src/modelcenter.py`](../src/modelcenter.py) 枚举，保存到 `data/model-settings.json`。以下为默认配置示意。

```json
{
  "qa": "deepseek-flash",
  "summary": "auto",
  "research": "auto",
  "scoring": "minilm"
}
```

| 任务 | 选择与执行位置 |
| --- | --- |
| `summary` | 采集时生成新摘要，可选自动、指定本机 GGUF 或关闭生成 |
| `research` | 研究中的主题提取、分块笔记、逐项分析、综合、通俗改写。可单独选择本机 GGUF 或关闭 |
| `scoring` | 主资讯评分可选 `minilm` 或 `rules`。研究重排独立尝试 MiniLM，运行失败回退关键词 |
| `qa` | 代码允许 `deepseek-flash` 和 `deepseek-v4-pro` 两个请求标识。实际可用性取决于服务端和账户权限 |

### 使用自己的本地模型

1. 准备可信来源、适合对话且兼容当前推理程序的 GGUF 和 `llama-server`。文件检测只能确认存在以及模型头部格式，运行时依赖和内存是否充足要通过实际推理检查。
2. 将模型放入项目 `.engine/gguf/` 后在页面手动选中，或在启动工作台前配置继承给本机程序的环境变量。`RADAR_LLAMA_SERVER` 指向推理程序，`RADAR_GGUF` 指向自动使用的 GGUF 文件。两者均使用绝对路径。
3. 支持从 `OLLAMA_MODELS` 或用户默认 Ollama 模型目录发现模型。自动模式优先读取 `RADAR_GGUF`，未指定时尝试 `qwen3.5:2b`。仅把文件复制到 `.engine/gguf/` 后，请在「检测本机配置」中选择对应文件并保存。
4. 选择具体文件时，标识由解析后的文件路径、大小和修改时间生成。更换或移动文件后需要重新检测并保存。若通过 Windows 协议启动的进程找不到环境变量，检查变量对启动浏览器的用户会话是否可见。

[`summarizer.local_engine()`](../src/summarizer.py) 在研究期间启动一个仅监听 `127.0.0.1` 随机端口的进程，使用临时认证值并从子进程环境中移除 `DEEPSEEK_API_KEY`。研究请求 3 个并发槽、每槽 8,192 上下文，总参数 `-c 24576`。等待健康检查最多约 65 秒，结束时回收进程。研究调用 `/v1/chat/completions`，使用 JSON Schema、温度 0 和分任务输出预算。请求超时、截断、格式不符或缺少足够证据时，报告会保留能核对的部分。

逐项分析最多选取 9 条重点证据，分别绑定来源 ID。综合阶段按同类材料分组，每段最多比较 3 条，引用编号由程序附上。`grounded()` 检查数字和部分强断言，`explain()` 尝试生成「一句话讲清楚」「有什么用」「还差什么」。这些校验可拦截部分新增数字、来源错置和过度外推，但仍需人工核对主张是否由引用材料支持。

## DeepSeek 问答

### 用户操作和发送范围

1. 在仓库根目录运行 `python -X utf8 -B src/deepseek_qa.py`，或在页面点「设置密钥」。Windows 客户端使用当前用户的 DPAPI 将凭证保存至 `data/.deepseek.dpapi`。程序优先尝试该文件，失败或不存在时再读取 `DEEPSEEK_API_KEY`。移除本机密钥文件不会删除环境变量。
2. 进入「AI 问答」选择动态库、我的收藏、私人笔记、研究报告、知识库或通用问答。点「检索资料」只做浏览器内排序。标题、来源或标签、正文命中分别使用 4、2、1 的权重，再考虑词的稀有程度、条目分数和时间。最多展示 12 个候选。
3. 动态库检索默认勾选前 5 条。直接从报告或知识库跳转时会预选传入的前 8 条。从单份报告进入，通常有 1 条报告摘要和最多 7 条原文笔记、摘录或简介。从「对比上次研究」进入时，使用两份报告摘录。**展开预览并取消不希望发送的条目。**
4. 点「发送给 DeepSeek」发起一次请求。「继续追问」会附上上一轮问答摘录并重新勾选上轮资料，可用「去掉前文」和勾选框调整。选择通用问答时不传资料，仍可能包含界面显示的前文。

### 浏览器和 Python 的交接

[`desktop/js/qa.js`](../desktop/js/qa.js) 利用本机协议传递任务 ID 和一次性随机值。Python 通过 `data/qa-progress.js` 通知页面本次回环端口。页面对 `http://127.0.0.1:<临时端口>/ask` 发送一次 JSON POST，带 `X-Radar-Once` 请求头，不带浏览器凭证。`deepseek_qa.serve()` 检查路径、Host、`Origin: null`、请求类型、一次性值和请求体长度。等待交接的默认窗口约 45 秒。通过外层校验的 POST 即使正文不合法，也会结束本次交接。

以下是浏览器到 Python 的业务数据示例，只用于说明格式，示例材料为虚构数据。

```json
{
  "model": "deepseek-flash",
  "question": "这项实测能说明电池更耐用吗？",
  "materials": [
    {
      "title": "端侧推理样例",
      "source": "课堂示例",
      "date": "2026-01-05",
      "text": "在相同设备上，方案降低了峰值内存。没有记录耗电量。"
    }
  ],
  "previous": ""
}
```

[`deepseek_qa.check_payload()`](../src/deepseek_qa.py) 要求字段集合严格匹配，问题最多 1,600 字符，前文最多 3,500 字符。材料最多 8 条，每条标题、来源、日期和文本分别限制为 350、110、24 和 2,600 字符。回环请求体总上限为 112 KiB。

Python 为所选材料重新分配从 1 开始的 ID，将问题、材料和前文序列化为消息内容，请求 `https://api.deepseek.com/chat/completions`。密钥放在授权请求头中。该调用不提供浏览或执行工具，使用非流式响应，`temperature=0.2`、`max_tokens=2400`，请求超时参数 110 秒，响应体上限 1 MiB。

**问答中的 `[1]` 对应本次发送的第 1 条材料。** 它可能指向整份报告的摘录，而研究报告中的 `[1]` 指向一条原始证据。Python 将检测到的越界编号标记为「引文未匹配」，浏览器在有材料却缺少有效编号时提示核对。编号在范围内仍可能引用错误，请在「本次依据」逐条检查。对于上例，应明确指出现有材料只能支持峰值内存的变化，无法证明续航改善。

## 知识库与资料关联

[`desktop/js/knowledge.js`](../desktop/js/knowledge.js) 的 `collect()` 将当前浏览器中的笔记、收藏、稍后读、研究报告、追踪课题和已保存卡片构造成统一视图。原始数据仍由各功能管理。使用「保留快照」后，即使来源从历史列表退出，仍可查阅保存时的快照。

- 检索使用标题、正文、来源、标签及引用标题。知识库中的空格分隔词要求全部命中。研究报告和追踪条目在构建知识库视图时各最多保留 12,000 字符，转交问答时仍按每条 2,600 字符截取。
- 「可能相关」按共同出处加 80 分、两条收件箱记录的首个语义近邻关系加 30 分、每个共同标签加 12 分、共同词按长度加 1 或 4 分。分数超过 1 才参与排序，最多展示 5 个，已关联的条目不再重复建议。
- 点击「关联」将两个卡片 ID 排序并保存为一条双向关系。点击「对比关联资料」将当前卡片和已关联卡片带入问答预览，最多 8 条。自动建议本身不会修改关联图。
- 「存入知识库」保存问题标题、回答、模型、时间和来源目录。相同问题和回答生成同一 ID。引用有直达 URL 且与已有条目的 URL 相同时，可自动建立连接。
- 「导出知识库」会导出当前资料及其关联。导入按 ID 合并已有卡片，恢复为归档快照。格式上限 2,500 张卡片、4,000 条关联，导入文件上限 8 MiB。跟踪规则需在追踪页面另行备份。

## 数据留存和分享边界

| 位置 | 内容和注意事项 |
| --- | --- |
| `data/items.json`、`data/status.json` | 研究使用的本地资料和截止时间。研究不会通过这些文件访问浏览器私人笔记 |
| `data/research-progress.js` | 最近一次研究的交接状态，成功时包含问题及整份报告。新研究会覆盖它。移除浏览器历史不会清除此文件 |
| `sessionStorage` 中的 `radar.research.pending`、`radar.research.draft` | 当前标签页的待处理任务和草稿。研究问题也会经本机协议传递，Base64 编码可以还原 |
| `localStorage` 中的 `radar.reports.1`、`radar.knowledge.v1` | 当前浏览器最近 10 份研究报告，以及知识库卡片和关联。更换浏览器、配置目录或本地文件位置时可能看不到原记录 |
| `data/qa-progress.js` | 问答交接的任务 ID、阶段和端口。未主动保存的问答仅在当前页面状态中保留 |
| `data/workbench-link.js`、`data/.deepseek.dpapi`、`data/model-settings.json` | 本机协议配置、加密凭证和模型选择，均应留在本机 |
| Markdown、知识库 JSON、问答文本 | 导出文件可包含私人信息、笔记、来源和模型回复。分享前逐项检查 |

工作台不会主动把整座知识库发给 DeepSeek。所选资料片段本身仍可能包含个人笔记、用户名、链接和其他敏感内容。发布项目时只提交源码和合成样例，保留 `data/`、`work/`、`.engine/` 以及生成的 HTML、导出报告和备份在本机。

## 离线复现与故障定位

### 无网络、无凭证的最小复现

在仓库根目录使用 Python 3.10 或更高版本运行以下示例。它替换研究模块的本地输入和模型入口，不访问实际收藏、模型缓存或外部服务。

```python
from datetime import datetime, timedelta
from unittest.mock import patch

import sys

sys.path.insert(0, "src")
import feeds
import research

stamp = feeds.fmt(datetime.now(feeds.TZ) - timedelta(hours=1))
row = {
    "title": "端侧大模型推理在手机上的测试",
    "time": stamp,
    "source": "示例来源",
    "url": "https://docs.example.org/mock",
    "kind": "论文",
    "label": "发表日",
    "desc": "本例报告内存下降，未记录功耗。",
}

def fixture(path, default):
    return [row] if path.name == "items.json" else {"asOf": stamp}

with (
    patch("research._read", side_effect=fixture),
    patch("research.summarizer.local_engine", side_effect=FileNotFoundError),
    patch("research_rank._semantic", side_effect=ImportError),
):
    result = research.run("端侧大模型推理最近有哪些进展？", mode="local", rounds=2)

assert [r["id"] for r in result["evidence"]] == [1]
assert result["rounds"][1]["added"] == 0
assert not result["checks"] and not result["coverage"]
assert not result["answer"] and not result["plain"]
print(result["evidence"][0]["basis"])
```

预期输出 `论文摘要`。该用例验证没有本地模型、没有新增来源时仍保留已有证据，且不会把样例摘要标成已精读正文。

### 运行针对性测试

```shell
python -X utf8 -B -m unittest -v tests.test_research tests.test_research_rank tests.test_research_sources tests.test_research_rounds
python -X utf8 -B -m unittest -v tests.test_fulltext_fetch tests.test_fulltext_parse tests.test_research_read
python -X utf8 -B -m unittest -v tests.test_research_bridge tests.test_deepseek_qa tests.test_models
```

测试通过模拟数据验证检索、回退和 API 请求格式。一次性问答交接测试会在本机开临时回环端口。未安装 PDF 引擎时，依赖 `.engine/fulltext/pypdf` 的测试会跳过。需要覆盖 PDF 解析时，可在有网络且允许安装依赖的环境中先执行下列命令，再运行解析测试。

```shell
python -m pip install --target .engine/fulltext -r requirements-pdf.txt
python -X utf8 -B -m unittest -v tests.test_fulltext_parse
```

| 现象 | 建议先检查 |
| --- | --- |
| 点研究后未收到本机确认 | 重新运行 `python -I -X utf8 -B src/workbench_link.py --install`，确认打开的是同一目录中的本地页面，允许浏览器启动应用。约 90 秒未收到首次确认或约 10 分钟进度不变时，页面会停止等待。停止等待不保证 Python 任务已退出 |
| 提示已有研究或更新 | 两者共享写入锁，请等当前任务结束。另开标签页不会绕开该锁 |
| 检索成功，报告仍主要引用旧资料 | 对比 `cached`、`checks`、`stats.online` 和 `rounds[].added`，缩短问题中的限定词或扩大时间范围。看日期标签区分首次发表、报道和近期推送 |
| 拿到论文摘要却没有正文 | 看对应条目的 `fetchIssue` 和 `reading`，检查是否只有索引页、访问受限、文件过大、扫描件或缺少 PDF 引擎 |
| 有正文，没有通俗解读 | 比较 `fetched`、`used`、`excerpts` 与 `complete`。检查研究模型是否已关闭、是否成功加载，以及有效要点是否通过内容检查 |
| 问答无法连接或计费失败 | 允许浏览器访问回环网络，避免多个页面同时提问。`missing` 表示没有可用密钥，`auth`、`balance`、`rate` 分别表示凭证、余额、频率问题。`input` 也可能是字段或模型请求不被接受 |
| 历史或知识库无法保存 | 在关闭页面前导出必要内容，检查浏览器存储配额和使用的浏览器配置。恢复知识库快照与恢复持续追踪规则分开操作 |

更多实现细节见[运行架构与数据契约](architecture.md)和[采集、评分与榜单](collection-and-ranking.md)。
