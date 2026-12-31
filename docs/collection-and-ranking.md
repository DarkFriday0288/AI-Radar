# 资讯雷达的采集、评分与榜单

阅读一条推荐时，先区分三个数字。**阅读评分**回答“这篇材料是否值得优先看”，**事件优先级**决定一组报道在简报中的先后，**GitHub 排名**沿用榜单来源的顺序。三者可以同时变化，分别有不同的计算依据。

- [配置和采集](#配置和采集)
- [从多条来源到一条资料](#从多条来源到一条资料)
- [五维评分](#五维评分)
- [离线复算一条记录](#离线复算一条记录)
- [事件简报和热词](#事件简报和热词)
- [GitHub 日榜、周榜、月榜和总榜](#github-日榜周榜月榜和总榜)
- [增加来源和排查问题](#增加来源和排查问题)

## 配置和采集

用户发起一次更新，[`radar.refresh`](../src/radar.py) 读取配置，调用 [`feeds.collect`](../src/feeds.py)，所有入口完成后统一归档、评分并生成快照。工作台不定时轮询。常规更新读取订阅中的元数据、简介和部分公开页面，逐篇获取原文属于另行发起的深度研究。

### 来源清单如何展开

| 文件 | 作用 | 需要留意 |
| --- | --- | --- |
| [config/sources.json](../config/sources.json) | 主目录、区域新闻查询、GitHub 主题检索和仓库版本监控 | `groups` 的每行按 `[名称, 类型, URL, 解析模式]` 排列，省略模式时读取 RSS 或 Atom |
| [config/channels.json](../config/channels.json)、[config/stocks.json](../config/stocks.json) | 科技、商业、产品设计、科学、学习、股票 | 按频道组织 `[名称, URL]`，统一生成 `文章` 类型 |
| [config/horizon_sources.json](../config/horizon_sources.json) | 补充公共信息源，包括社区、社交平台、论文索引和开发者动态 | 每行为 `[名称, 类型, 解析模式, URL, 可选设置]`，注意和主目录中 URL 的位置不同 |
| `data/subscriptions.json` | 本机对内置来源的启停覆盖和自定义订阅 | 支持旧版数组，以及包含 `version: 1`、`builtin`、`custom` 的配置。建议通过信息源管理界面维护 |

此版随仓库提供 **228 个内置入口**，默认启用 **226 个**。同一个站点可以有多个入口，例如不同 arXiv 分类、不同 GitHub 主题。默认启用的入口来自 126 个不同的主机名。入口数量不能预测当日成功请求数或文章数量。下列代码只展开仓库配置，跳过个人订阅，无需联网。在仓库根目录用 Python 运行即可自行核对。

```python
from datetime import datetime
from urllib.parse import urlsplit
import sys

sys.path.insert(0, "src")
import feeds

all_sources = feeds.builtin_sources(datetime.now(feeds.TZ))
enabled = [s for s in all_sources if not s.get("disabled")]
print(len(all_sources), len(enabled), len({urlsplit(s["url"]).hostname for s in enabled}))
```

[`feeds.builtin_sources`](../src/feeds.py) 会校验展开后的名称和 URL 是否唯一。`news_queries` 带入区域、语言和 `when:7d` 条件。`github_discovery` 对每个主题查询从当天向前 29 个日历日以来创建、至少 10 Star、未归档、非 Fork 的仓库，按累计 Star 最多取 35 个。`github_releases` 读取指定仓库的 Atom 版本发布记录。两类 GitHub 入口都与全站热门榜单分开计算。

[`horizon_sources.public_rows`](../src/horizon_sources.py) 为扩展来源转换字段。例如 `ghactivity` 核对公开标记与配置的账号，`mastodon` 排除回复、转发、敏感标记与非公开帖子，`crossref` 只接受日期完整且 DOI 以 `10.1038/` 开头的条目。读取到空列表时应先看适配器的筛选条件。

### 一次请求的成本与结果

- 最多 10 个工作线程。按主机分配请求起始时间，默认间隔 0.4 秒，`rss.arxiv.org` 3.5 秒，`github.com` 0.6 秒，`api.github.com` 1.2 秒，`huggingface.co` 0.8 秒。请求本身可以重叠。
- 普通内置源通过 HTTPS 请求，常规超时 12 秒，拒绝重定向降级到 HTTP。响应和 gzip 解压后的数据分别限制在 14 MiB。部分 Windows 证书链问题可尝试系统 curl，仍执行 HTTPS 校验。
- URL 未变时带上已有的 `ETag` 和 `Last-Modified` 对应的条件请求头。上次成功且远端返回 304 时，复用已解析记录并更新成功时间。Trending 同时刷新观测时间。
- 若遇到超时、部分连接错误或内置源 HTTP 502、503、504，等待 1.5 秒后再试一次。解析异常、403、429 等均不触发这条重试规则。
- 自定义订阅走 [`subscriptions.fetch_public`](../src/subscriptions.py)。仅接受公开 HTTPS 域名、默认端口或 443，逐跳检查地址和 DNS 结果，不转发登录凭据。连接超时 10 秒，重定向循环最多发起 5 次请求。不要在订阅地址里添加令牌。

| `status` | 当前含义 | 旧记录会怎样 |
| --- | --- | --- |
| `ok` | 本轮成功解析，过滤后可能是零条 | 合并进滚动归档 |
| `cached` | 服务端确认未变化 | 复用上次记录，仍按时间窗口筛选 |
| `error` | 请求或解析失败 | 不把旧的普通入口行当成本轮新增，符合窗口条件的历史记录仍可保留 |
| `paused` | 已暂停且存在可保留的历史入口 | 本轮不请求，常规历史记录自然到期 |

全部入口暂停时直接退出。若没有一个成功或可复用的入口提供记录，更新写入 `data/last-error.json` 并终止，保留上一版结果。单个来源出错不会使其他来源失去本轮更新机会。

## 从多条来源到一条资料

```mermaid
flowchart LR
    A["来源响应"] --> B["解析和过滤"]
    B --> C["来源内按 URL 保留最新行"]
    C --> D["归档键为来源名和 URL"]
    D --> E["跨来源合并"]
    E --> F["资料 uid 与 refs"]
    F --> G["逐条评分"]
    G --> H["最近 24 小时的事件简报"]
    G --> I["按 refs 回连榜单和来源评分"]
```

### 时间和归档

一般订阅解析为 `title`、`url`、`time`、`desc`、`label`、`kind`。`time` 统一转为 UTC+8 的 ISO 8601 时间，`label` 说明它表示发布、版本更新、论文公告还是其他时间。未注明时区的时间按 UTC+8 解释。单独的日期通常对应当天零点。

[`feeds.parse`](../src/feeds.py) 丢弃无法解析的时间、比起始时刻晚超过 1 分钟的记录、超过 30 天的记录、缺少有效 URL 或清洗后标题不足 3 字符的记录。一般来源的标题截到 320 字符，长简介保留前 237 字符并加省略号。榜单有各自的解析函数。`filter` 会检查标题和简介开头的 AI 线索，`newsrss` 重点检查标题，`release` 会跳过部分每日构建和测试标签。

[`archive_rows`](../src/radar.py) 使用 `来源名|清洗后的 URL` 作为键。同一条近似发布时间的记录重复出现时保留较早的观测时间，避免反复变成“刚刚发布”。`addedBeforeMerge` 统计归档中的新键，两个来源转发同一链接可能会增加两个键。普通归档按 30 天滚动，移除的来源不再进入新归档。自定义订阅更换 URL 后，会排除同名旧入口的记录。累计 Star 榜单有独立的保留逻辑。

### 去重与归属

1. `safe_url` 解析相对链接，清理 `utm_*`、`gclid` 等跟踪参数，通常移除片段。DeepSeek 更新日志依赖锚点区分版本，保留该站片段。
2. `normalized` 对普通链接忽略协议、主机名前的 `www.` 和路径末尾斜线。保留剩余查询串及其顺序。arXiv 摘要、PDF、HTML、Hugging Face Papers 和匹配的 `10.48550/arXiv.*` DOI 可共用同一论文标识。
3. 链接未匹配时，去除非单词字符并忽略大小写后的标题至少 16 字符才参与完全匹配。项目、模型和已识别 arXiv 编号的记录跳过标题合并。不同链接仅仅语义接近时仍可分别入库。
4. 主记录按来源优先级选取，优先处理无个人频道的入口，再参考模式。arXiv 和仓库版本靠前，社区提交和新闻索引靠后。首条记录的标准化链接经 SHA-256 取前 16 位十六进制字符作为 `uid`，`refs` 保存全部不同的 `[来源名, URL]`。主链接变化时 `uid` 也可能变化。
5. `assign_sections` 从所有 `refs` 恢复频道归属，`tags` 则承担主题标记。跨频道资料可以显示在多个频道，频道计数之和可能大于总数。

每个合并后的条目得到一份 `rating`。`data/items.json` 包含完整分项，`data/ratings.json` 为每个原始引用写入同一 `uid`、总分和评分方法。生成时会核对 `sum(len(item["refs"]) for item in items) == len(archive)`，发现缺项即报错。

## 五维评分

[`scoring.evaluate`](../src/scoring.py) 将五个分项各自取整并限制到允许范围，然后求和。`rating.points` 和 `rating.reasons` 的排列顺序固定。下文使用 `B(x, m) = max(0, min(m, round(x)))`，Python 的 `round` 在恰好半分时取最近的偶数。

| 下标 | 分项 | 上限 | 主要输入 |
| --- | --- | ---: | --- |
| 0 | 主题相关性 | 30 | 关注语句相似度或关键词 |
| 1 | 实用线索 | 20 | 资料类型、工具、评测、实践、领域信号 |
| 2 | 资料依据 | 20 | 来源类别、有效描述、量化指标、域名、可追溯线索 |
| 3 | 信息增量 | 15 | 与更早入库材料的最大相似度 |
| 4 | 时效 | 15 | 资料年龄和频道半衰期 |

分数用于阅读排序，无法证明报道真实、论文可复现或项目安全。`summary.priority` 统计近 7 天达到 70 分的条目，`scoring.high` 统计整个当前评分集合中达到 80 分的条目。比较两个数字前先统一时间窗口和门槛。

### 主题相关性和信息增量

默认优先使用本地 MiniLM。用户选择规则模式、本地向量模型不可用或向量结果覆盖不完整时，[`scoring.rate`](../src/scoring.py) 让本轮全部资料走规则模式。这一步不调用 DeepSeek。两种方法会产生不同的分数分布。

**MiniLM 路径。** [`semantic.analyze`](../src/semantic.py) 使用多语言 `paraphrase-multilingual-MiniLM-L12-v2`。标题和清理后的描述拼接，移除部分 Star 计数、点赞数和链接，最多保留 128 个 token。每批最多 24 条，按注意力掩码做平均池化，归一化到 384 维。`data/vectors.sqlite3` 存储带模型版本的文本哈希、半精度向量和最近使用日，清理超过 35 天未使用的向量。复用缓存仍要重新计算相似度和时效。

- `s` 为资料与适用关注语句的最大余弦相似度。六个个人频道各自在 [config/channel_interests.json](../config/channel_interests.json) 中匹配，其余资料使用 [config/interests.json](../config/interests.json)。相关性为 `B(30 × (s − 0.13) / 0.52, 30)`。
- `c` 为资料与过去 604800 秒内更早记录的最大余弦相似度，比较范围覆盖全库。按 `(time, uid)` 排序，时间相同时由 `uid` 确定先后。没有候选时取 0。信息增量为 `B(15 × (0.95 − c) / 0.43, 15)`。
- 两种相似度在计算分值前保留 4 位小数。`c ≥ 0.80` 时记录 `semanticNear = [相近条目 uid, c]`，供后续事件匹配参考。

**规则路径。** 各类命中条件按真假分别取 1 或 0。

- 个人频道按 `CHANNEL_RULES` 匹配标题和描述。不同命中词个数为 `n`，相关性为 `B(6 + 6 × (n > 0) + 4 × min(n, 3), 30)`。
- 其他资料从 6 分起，有具体标签加 9 分，命中 `feeds.AI` 加 6 分，论文、技术、模型、项目再加 3 分。
- 取个人频道、首个非“综合动态”标签或资料类型作为分组键，在同组内比较相隔不足 7 天的较早标题。将小写、去除非单词字符的标题切成连续三字符集合。最大 Jaccard 相似度为 `j`，即交集大小除以并集大小，分母至少为 1。信息增量为 `B(12 × (1 − max(0, j − 0.18) / 0.72), 12)`。

两条路径在有效描述去空白后不足 12 字符时，都将信息增量上限降为 10 分。规则模式即使描述充足，增量也最多为 12 分。

### 实用线索和资料依据

实用线索从类型基础分起算。项目和模型各 12 分，论文 10 分，技术和文章各 9 分，产业 6 分，新闻 5 分。

- 普通资料分别按代码或工具、评测比较、实施或决策线索加 4、4、3 分。GitHub 新仓库、模型平台、版本发布及榜单来源可直接命中工具项。
- 六个个人频道使用同样的 4、4、3 分结构，替换为领域条件。例如产品设计依次看可复用素材、用户验证、设计方法。每类条件最多计一次。
- 版本标题命中预览或开发标记扣 4 分，标题含指定夸张措辞扣 3 分。再按命中的领域正则组数加分，最多加 3 分，最终用 `B(实用线索, 20)` 截断。

资料依据的基础分由 `primary_evidence` 按主来源选择。版本发布 13 分，学术索引或指定机构发布 12 分，模型平台 10 分，累计榜 9 分，Trending 或普通文章 8 分，指定社区 6 分，新仓库自述或聚合新闻 5 分。

在基础分上按下表叠加，最高 20 分。`semantic.description` 先排除“原媒体”标签、纯社区计数及部分重复标题。

| 条件 | 加分 |
| --- | ---: |
| 描述去空白后为 0–11、12–31、32–69、70 及以上字符 | 依次为 0、1、2、3 |
| 标题或描述命中带单位的量化数据等模式 | 2 |
| `refs` 的 URL 包含至少两个不同主机名 | 2 |
| 个人频道命中可追溯线索，如科技频道的“基准测试” | 2 |

两个入口指向同一个站点，可能满足简报的“多来源”条件，但不会获得多主机名加分。不同主机名也可能都在转载同一篇稿件。

### 时效和频道模板

设 `h` 为资料年龄的小时数，负数按 0 计，`H` 为半衰期。时效得分为 `B(15 × 2^(−h / H), 15)`。模板优先选 `sections` 中首个已配置的频道。`halfLifeHours` 运行时限制在 12 到 720 小时之间。

| [config/digest_profiles.json](../config/digest_profiles.json) | AI | GitHub | 科技 | 商业 | 产品设计 | 科学 | 学习 | 股票 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 半衰期（小时） | 120 | 168 | 96 | 72 | 240 | 336 | 504 | 36 |
| 每份事件简报的频道配额 | 6 | 4 | 3 | 3 | 3 | 3 | 3 | 3 |

同一条记录按科技频道计算，刚发布为 15 分，96 小时后为 8 分，192 小时后为 4 分。普通更新以本轮采集完成附近的时间为基准。`python -X utf8 -B src/radar.py --build` 沿用已保存的 `asOf`，适合调整权重后在相同时间基准下比较结果。

## 离线复算一条记录

下面使用虚构的科技频道 RSS，直接调用项目函数。示例只处理内存中的字符串，不连接外部网站，不需要安装模型，也不修改工作台数据。

```python
from datetime import datetime
import sys

sys.path.insert(0, "src")
import feeds, radar, scoring

now = datetime.fromisoformat("2026-01-05T12:00:00+08:00")
source = dict(name="示例站", mode="feed", channel="科技", group="科技",
              kind="文章", status="ok", url="https://example.org/feed.xml")
xml = """<rss version="2.0"><channel><item>
<title>开源芯片评测与部署指南</title>
<link>https://example.org/test?utm_source=demo</link>
<pubDate>Thu, 01 Jan 2026 04:00:00 GMT</pubDate>
<description>在相同测试配置下对两款芯片做基准测试，记录每次运行的功耗和延迟，最低延迟为 12 ms。</description>
</item></channel></rss>"""
source["rows"], _ = feeds.parse(xml.encode(), source, now)
sources = {source["name"]: source}
archive, _ = radar.archive_rows({}, sources, now)
items = radar.dedup(archive, sources)
radar.assign_sections(items, sources)
row, = items
analysis = dict(scoring.lexical(items))[row["uid"]]
score, rating = scoring.evaluate(row, source, now, analysis)
print(row["url"], rating["points"], score)
assert rating["points"] == [20, 20, 14, 12, 8] and score == 74
```

| 分项 | 计算过程 | 结果 |
| --- | --- | ---: |
| 主题相关性 | 命中“开源”和“芯片”，`6 + 6 + 4 × 2` | 20 |
| 实用线索 | 文章 9 分，加开源 4、评测 4、部署 3。领域信号“评测”和“功耗”已无加分空间 | 20 |
| 资料依据 | 一般订阅 8 分，描述长度加 2，`12 ms` 加 2，基准测试加 2 | 14 |
| 信息增量 | 没有更早的同组标题，`j = 0` | 12 |
| 时效 | 恰好经过 96 小时，`round(7.5)` | 8 |
| 合计 | `20 + 20 + 14 + 12 + 8` | **74** |

运行后链接为 `https://example.org/test`，跟踪参数已被移除。将 `now` 改到发布后第 8 天，并同步调整断言，分数应降为 70。测试归档边界时，先确认记录没有超出 30 天窗口。

## 事件简报和热词

### 同一事件的多篇报道怎样归组

[`digest.build`](../src/digest.py) 处理 `(now − 24 小时, now]` 中有频道模板的资料，排除带 `starboard` 标记的条目和部分征稿、编委招募等通知。候选按分数从高到低、时间从新到旧、`uid` 升序排列。项目、模型、论文各自独立成组。

新闻等内容先按标题生成签名，包含规范化文本、连续四字符集合、实体名、动作、对象、数字和发布版本。`_groups` 用四字符片段、实体名和版本索引缩小候选集，再调用 `_same` 比较每组的首条报道。后来加入的报道不会替代首条作为匹配基准，避免“甲像乙、乙像丙”把甲丙强行连成一组。

- 规范化后不足 8 字符、动作集合不一致、双方都有数字但数字集合不同等情况会阻止合并。共享公司名也不能覆盖明确冲突的产品或目标平台。
- 版本相同的发布消息、满足动作与对象配对的标题、四字符重合度较高的标题，均可沿各自的规则归组。若双方之一把另一条标为 `semanticNear` 且相似度至少 0.84，仍要满足共同实体等约束。
- 以 [tests/test_digest.py](../tests/test_digest.py) 为例，同一产品的 iOS 预览功能和 iPhone 预览功能可归为同一事件。Android 预览、另一款产品的预览、取消预览等报道各自保留。

### 如何产生 8 条或 20 条推荐

事件的 `ids[0]` 指向主报道。取其标题和描述前 450 字符，按频道模板中的 `signals` 正则组统计命中数。事件优先级为 `主报道阅读评分 + 3 × 命中组数`。每组最多命中一次，优先级可以超过 100，原始阅读评分保持不变。

1. 若存在至少两个来源的事件，先选不同来源名称数量最多的一组。
2. 按优先级遍历，先给尚未覆盖的频道留一个位置。
3. 20 条模式若尚未选到论文，会尝试补入一篇。
4. 依优先级补齐剩余位置，全程遵守频道配额和总容量。候选不足时可能少于目标数量。

`digest.stories` 保存两种简报和多篇相关报道所需的事件并集。`picks["8"]`、`picks["20"]`、`picks["related"]` 包含 `stories` 的数组下标。事件中的 `ids` 才是可回查 `data/items.json` 的资料标识。`digest.events` 是候选事件总数，可能大于已输出的 `stories` 长度。

### 其他入口为何会选出不同内容

| 入口 | 选取原则 |
| --- | --- |
| `今日速览.md` | 每频道优先近 1 天，再依次回退至 7 天、30 天。按阅读分、时间、标题语言、描述等因素选一条，同一 `uid` 不重复 |
| `本周简报.md` | 近 7 天内按频道挑选最多三个不同主来源的条目，再按 AI 与开源类别、GitHub 推荐和专题补充 |
| 热词与行业观察 | [src/pulse.py](../src/pulse.py) 从近 14 天资料构建两个对比窗口，尽量滤去榜单与版本推送，按标题识别词条。行业允许重叠，趋势小图按北京自然日分桶 |
| 社区观点 | [src/community.py](../src/community.py) 补充部分 Hacker News 条目的一级评论，评论内容不参与五维阅读分计算 |

行业和热词的滚动窗口分别是近 24 小时和近 7 天。上期样本不足 3 条、采集观测覆盖不够或某个词上期不足 3 条时，界面会限制涨跌比较。媒体曝光量也会随订阅增减发生变化。

## GitHub 日榜、周榜、月榜和总榜

[src/weekly.py](../src/weekly.py) 处理榜单快照，[desktop/js/githubplus.js](../desktop/js/githubplus.js) 提供展示、筛选和排序。全站榜单可以包含非 AI 仓库。切换“AI 相关”或“阅读评分优先”只改变视图，保留来源给出的名次。

| 榜单 | 输入和默认顺序 | 关键数字 |
| --- | --- | --- |
| 日榜 | GitHub Trending 的 `since=daily` 页面顺序 | `stars today` |
| 周榜 | GitHub Trending 的 `since=weekly` 页面顺序 | `stars this week` |
| 月榜 | GitHub Trending 的 `since=monthly` 页面顺序 | `stars this month` |
| 总榜 | GitHub 仓库搜索，`stars:>10000 fork:false`，按 Stars 降序取 100 项 | `stargazers_count`，无周期增长字段 |

**Trending 的名次。** `parse_board` 按页面卡片顺序赋予 `rank`，仅在仓库的 `stargazers` 链接之后读取对应周期的增星计数 `added`。累计 Star 单独记作 `total`。增长最高的项目可能排在第二名甚至更后。缺失周期计数、重复仓库、整页无可识别卡片等会触发失败处理。该解析器依赖网页结构，无法保证发现所有未被上游页面列出的仓库。

**总榜的完整性。** `parse_total` 要求 `incomplete_results` 为 `false`，返回恰好 100 个不重复的公开非 Fork 仓库，累计 Star 是大于 10000 的整数且序列非递增，时间有效。已归档仓库可保留在榜单上。资料时间优先取最近推送，缺少时取创建时间。即便超过 30 天也能进入累计榜。它按当次返回的目录重建，拒绝用不完整的新响应替换上次完整结果。

**每周怎么存。** 北京时间的成功观测日期决定 ISO 周编号，`data/github-weeks.json` 最多保存 8 个有观测结果的周。同一周更新会替换当周快照，缺失周不插值。举例来说，周一抓到本周新增 200，周三抓到本周新增 350，最终展示周三的 350。直接相加会重复计算重叠时段。要连续记录周榜，需要每周至少手动成功更新一次。

**箭头怎么读。** `attach_previous` 对比同一入口 URL 上次成功刷新时的排名，`上次名次 − 本次名次` 为正时显示上升。例如本周一第 8 名、本周三第 3 名，显示上升 5 位。只有上次快照存在、其中没有该仓库时才标“新上榜”。各榜单独立对比。最近结果不可用、出错、暂停或截至本次构建已超过一天时，榜单会标记 `stale`。静态页面打开一段时间后不会自行刷新该标记。

**为何推荐这几个项目。** `annotate` 用仓库名称、简介和可用主题判断 AI 相关性，再用规则和 [config/repo_notes.json](../config/repo_notes.json) 添加用途说明。`recommend` 只考虑标为 AI 且有试用建议的仓库，按来源顺序先选不同方向，再从剩余候选补至最多 3 个。部分需专业判断的项目和带归档标记的项目会隐藏试用建议。榜单行通过 `refs` 找到资料，多个榜单可共享一份阅读评分，同时保留每个周期独立的 `rank`、`added` 和 `total`。

## 增加来源和排查问题

### 接入一个新入口

1. 新增普通 RSS 或 Atom 时，优先在信息源管理中选择频道、试读并保存，下一次手动更新后检查结果。若要随仓库分发，按前文格式修改内置 JSON，并为来源使用稳定且唯一的名称。
2. 新接口已有解析器时复用其 `mode`。例如主目录里的普通技术订阅可写成 `["示例技术站", "技术", "https://example.org/feed.xml", "feed"]`。这是格式示例，使用前请换成实际公开订阅地址。
3. 新格式需要扩展 [`feeds.parse`](../src/feeds.py) 的分派逻辑及相应的模式校验。扩展来源可以在 [src/horizon_sources.py](../src/horizon_sources.py) 中实现字段适配，逐条产生 `(标题, 链接, 时间, 描述, 时间标签)`。保留公共清洗和时间校验流程。
4. 用固定时钟与脱敏的最小响应测试。至少覆盖正常结果、无日期、错误页面、重复链接和请求失败。新增评分模式还需检查 `primary_evidence` 的默认行为及 `assign_sections` 的频道归属。

### 按表现定位

| 现象 | 建议核对 |
| --- | --- |
| 请求成功但只有零条 | 先看 `data/status.json` 对应入口的 `read`、`count` 和 `latest`。`count` 只统计近期记录。进一步在 `data/state.json` 核对 `seen`、`dated`、`filtered`，部分跳过条件未计入 `filtered` |
| 同一篇报道得分变化 | 对比 `rating.method`、`rating.interest`、`rating.points`、`rating.reasons`、主来源、`sections` 以及构建时刻。模型模式和规则模式的增量上限不同 |
| 同一链接展示在多个频道 | 对比 `uid` 与 `refs`。一个资料标识可以拥有多个频道归属 |
| 模型未参与评分 | 检查 `data/status.json` 中的 `scoring.method`、`error`、`encoded`、`cached` 以及设置中的评分模式。已编码数量为零也可能表示全部命中缓存 |
| 周榜和总榜名次相差很大 | 对照榜单名称和 `asOf`，确认比较的是本周新增、累计 Star，还是站内阅读评分 |
| 周榜缺少上周记录 | 检查 `data/github-weeks.json` 的 `week`、`asOf` 和更新日志。当前周榜无法还原错过采集的历史周 |

在仓库根目录可运行以下针对性测试。测试使用本地构造的响应，不要求提前下载评分模型。

```bash
python -X utf8 -B -m unittest -v tests.test_radar tests.test_channels tests.test_digest tests.test_more_boards tests.test_pulse tests.test_horizon_sources
```

修改评分代码或模板后，已有成功采集缓存时可用 `python -X utf8 -B src/radar.py --build` 重算。新来源、新解析器和需要重新取得响应的变更，须发起一次正常手动采集。
