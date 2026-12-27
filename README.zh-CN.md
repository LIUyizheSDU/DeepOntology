<p align="center"><a href="docs/assets/film-zh.mp4"><img src="docs/assets/hero-zh.webp" alt="短片：制度写着 5 天，但已经过时了，一次例会改了这条规定，而它写在另一份文件里。DeepOntology 把 25 份文件画成 84 个节点、82 条关系、164 条知识的地图，找到两处出处，回答 3 天。" width="100%"></a></p>

<h1 align="center">文件之间会打架，你的 agent 应该知道。</h1>

<p align="center">DeepOntology 把一个办公文件夹通读一遍，画成一张地图：规定、定义、指标口径和数据表，<br>每一条都能找到出处。<b>agent 先问地图，再打开真正有用的文件。</b></p>

<p align="center">
  <a href="docs/assets/film-zh.mp4"><img src="docs/assets/button-film-zh.svg" height="46" alt="看宣传片，28 秒，有声音"></a>&nbsp;
  <a href="#快速开始"><img src="docs/assets/button-start-zh.svg" height="46" alt="快速开始"></a>
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-ffb42e?style=flat-square&labelColor=0b1220" alt="MIT 许可证"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-4d8dff?style=flat-square&labelColor=0b1220" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/MCP-4%20个只读工具-4d8dff?style=flat-square&labelColor=0b1220" alt="MCP 服务，4 个只读工具">
  <img src="https://img.shields.io/badge/存储-一个%20SQLite%20文件-4d8dff?style=flat-square&labelColor=0b1220" alt="只有一个 SQLite 文件">
  <img src="https://img.shields.io/badge/GPU-不需要-ff5a30?style=flat-square&labelColor=0b1220" alt="不需要 GPU">
</p>

<p align="center">
  <a href="#同一个问题两种答案">示例</a> ·
  <a href="#有什么用">有什么用</a> ·
  <a href="#实验结果">实验结果</a> ·
  <a href="#工作原理">工作原理</a> ·
  <a href="#给-agent-用">给 agent 用</a> ·
  <a href="docs/zh-CN/README.md">文档</a> ·
  <a href="README.md">English</a> · <b>简体中文</b>
</p>

---

## 同一个问题，两种答案

自带的示例是一家虚构的灯具公司，共 25 份文件。采购制度写着紧急采购 5 个工作日内补单，2025 年 6 月的一次例会把它改成了 3 个工作日，制度还没来得及修订。

| | 只打开最像的那份文件 | 问地图 |
| --- | --- | --- |
| **找到** | 现行制度 | 现行制度**和**会议纪要 |
| **回答** | 5 天，2025 年 7 月 1 日起已经过时 | **2025 年 7 月 1 日起是 3 天**，两处出处都有 |

<p align="center"><img src="docs/assets/terminal-zh.svg" alt="deepontology search 返回：补单期限从 2025 年 7 月 1 日起缩短为 3 个工作日；制度尚未写入这项调整；原制度规定 5 个工作日。每条都有来源。" width="100%"></p>

<sub>真实输出，有删减和换行：略去了段落编号和其余结果。</sub>

## 有什么用

<table>
<tr>
<td width="50%" valign="top">
<img src="docs/assets/conflict-zh.svg" alt="制度写 5 天，后来的例会改成 3 天" width="100%">
<h4>矛盾摆在明面上</h4>
<p>两份文件的限额不一样？两种说法、各自的出处和时间都会告诉 agent，而不是先打开哪份就信哪份。</p>
</td>
<td width="50%" valign="top">
<img src="docs/assets/quote-zh.svg" alt="一条知识连着原文里标亮的那句话" width="100%">
<h4>有原文，不靠猜</h4>
<p>每条知识都注明来源，从文字里读到的还带原文引句。在文件里找不到的引句会被丢弃，再单独核对一次引句是否支持结论。关于表格列的说明则指向那张表。</p>
</td>
</tr>
<tr>
<td width="50%" valign="top">
<img src="docs/assets/sql-zh.svg" alt="两份 CSV 联查成一行结果" width="100%">
<h4>跨文件用 SQL</h4>
<p>一条查询就能联查几份文件里的表，还能看到表格背后的公式。</p>
</td>
<td width="50%" valign="top">
<img src="docs/assets/versions-zh.svg" alt="三份制度，分别标着已被替代、现行、内容相同" width="100%">
<h4>分得清新旧版本</h4>
<p>能认出新旧版、副本和按月成套的文件，不会把去年的制度当成现行的。</p>
</td>
</tr>
<tr>
<td width="50%" valign="top">
<img src="docs/assets/rules-zh.svg" alt="给文件写的要求，其中一条是不发给模型" width="100%">
<h4>按你的要求来</h4>
<p>可以说明最关心什么、内部用语是什么意思、建图时哪些文件不许发给模型。</p>
</td>
<td width="50%" valign="top">
<img src="docs/assets/file-zh.svg" alt="六种办公文件汇入一个 SQLite 文件" width="100%">
<h4>不用部署服务</h4>
<p>Word、Excel、PPT、PDF、扫描件、CSV、JSON 和 Markdown 进去，出来一个 SQLite 文件，用 CPU 就能检索。</p>
</td>
</tr>
</table>

<p align="center"><img src="docs/assets/map-zh.webp" alt="示例地图缓慢转动：下层是文件，上层是节点和关系，中间是连到原文的线" width="100%"></p>
<p align="center"><sub>自带示例的地图。下层是 25 份文件，上层是 84 个节点和 82 条关系，中间的线把每个节点连到它的来源文件。</sub></p>

## 快速开始

需要 Python 3.11 以上和 [uv](https://docs.astral.sh/uv/)。目前还没有发布到 PyPI，请克隆本仓库后安装：

```bash
uv tool install './DeepOntology[vector]'   # 写克隆下来的文件夹路径
deepontology demo                          # 打开建好的示例，不需要密钥
```

然后给自己的文件夹建图：

```bash
cd /path/to/your/workspace
deepontology init                  # 填写兼容 OpenAI 的接口和密钥，生成 .deepontology/
deepontology build --dry-run       # 试算花费，不调用模型
deepontology build                 # 再报一次估算，同意后才花 token
deepontology install claude-code   # 或 cursor、vscode、gemini、codex
```

所有产物都在 `.deepontology/` 里，不会改动你的文件。再次运行 `build` 只处理变化的部分。

> [!IMPORTANT]
> `build` 会把文件内容发送给你配置的模型服务。`build --no-model` 只在本机处理（首次会下载向量模型），可以做全文和语义检索，但没有知识图谱。

### 让 agent 替你做

```bash
deepontology install skill --user   # Claude Code；Codex 等加 --to agents
```

装好技能后，直接对 agent 说“给这个文件夹建图，人事资料不要外发，我最关心审批权限”。它会写好配置，报出预计花费，等你同意后再开始。密钥由你自己在终端里用 `deepontology auth set` 输入，不经过对话。

## 实验结果

同一个 agent、同样的文件、同样的题目、同一个评分器，唯一的区别是能不能查图谱。

<p align="center"><img src="docs/assets/results-zh.svg" alt="每题用时从 1,053 秒到 865 秒，−17.8%，区间 −25.7 到 −9.6。每题 token 从 312 万到 276 万，−11.5%，区间 −21.6 到 −0.6。通过率从 56.0% 到 59.8%，高 3.8 个百分点，区间 −0.3 到 +7.8，包含 0。" width="100%"></p>

**最可靠的是省时间，通过率的提升有可能只是波动**，因为它的区间包含 0。

<p align="center"><img src="docs/assets/tasks-zh.svg" alt="79 道题各自的用时变化：50 题更快，29 题更慢" width="100%"></p>

<details>
<summary><b>用表格看这些数字</b></summary>

| 79 题，每组各跑 2 遍 | 只有文件 | 文件 + 图谱 | 变化 | 95% 区间 |
| --- | ---: | ---: | ---: | ---: |
| 通过率（满足的评分细则占比） | 56.0% | **59.8%** | +3.8 个百分点 | −0.3 到 +7.8 |
| 每题 token | 312 万 | **276 万** | −11.5% | −21.6 到 −0.6 |
| 每题用时 | 1,053 秒 | **865 秒** | −17.8% | −25.7 到 −9.6 |
| 每题模型请求数 | 41.9 | **36.7** | −12.2% | −19.3 到 −4.9 |
| 撞到时间上限的会话 | 50 / 158 | **31 / 158** | | |

</details>

<details>
<summary><b>实验设置</b></summary>

| | |
| --- | --- |
| 评测集 | [Workspace-Bench](https://github.com/OpenDataBox/Workspace-Bench) 运营经理岗位的中文题，79 道题共用一个工作区；题面、运行程序和评分细则都用官方的 |
| 工作区 | 2,544 份文件，去重后有 1,244 份参与建图。两组都能看到完整的原始工作区 |
| 图谱 | 5,730 个节点、16,345 条知识，建图时没有看题目和评分细则；向量模型为 `bge-small-zh` |
| 图谱组多出的东西 | MCP 服务，以及提示词里一小段“可以查图谱”的说明 |
| agent | Claude Code 2.1.107，官方容器，2 核 8 GB，每题最多 2,000 秒 |
| 模型 | 作答和评分都用 `deepseek-v4.1-flash-1214` |
| 次数 | 每题每组 2 遍，共 316 次会话，两组交替运行 |
| 统计 | 按题配对，对题目做自助抽样；token 包含命中缓存的输入 |

每次会话的得分、token 和用时都在 [`bench/results`](bench/results)。运行 `uv run python bench/stats.py --from bench/results/n2.json` 可以重新算出上表，重跑实验的方法见 [`bench/README.zh-CN.md`](bench/README.zh-CN.md)。

</details>

<details>
<summary><b>这些数字说明不了的事</b>（引用之前请先看）</summary>

- 通过率的区间包含 0，提升有可能是波动。最可靠的是用时的减少。
- 运行期间模型服务一度变慢，受影响的题两组成对重跑，共 44 对。这条规则只看等待时间，但它是中途加的，而且对结果有影响：其中 33 对有完整的首次结果，换回首次结果后，通过率只高 0.8 个百分点（−3.9 到 +5.6），token 少 9.0%（−19.2 到 +1.4），用时少 15.2%（−23.0 到 −7.1）。
- 这是第二轮，题目在改进工具时已经用过。第一轮图谱组的通过率高 3.6 个百分点，但 token **多用**了 7.5%。
- 这一轮“只有文件”组的 token 比第一轮多 18%。拿它两轮的平均来比，图谱组大约只省 4%。
- 建这张图约用 4,900 万 token。按每题省 36 万算，约 137 题才能把 token 赚回来，所以它适合反复使用的文件夹。
- 只测了一个工作区和一个模型，而且作答和评分是同一个模型。分数不能和官方榜单比较。
- 数据测于 2026 年 12 月 24 日。之后检索、读文件和公式处理都有改动，这项评测没有重跑。

</details>

## 工作原理

<p align="center"><img src="docs/assets/how-zh.svg" alt="建一次：盘点、选材、抽取、核对、编译。问很多次：overview、search、get_node、read。" width="100%"></p>

1. **盘点。** 解析每份文件，认出副本、版本和成套文件，给每份写一张简短的资料卡。
2. **选材。** 按你的预算和要求，挑出值得细读的段落。
3. **抽取。** 整理规定、定义和口径，都带引句；再解释表格的列。
4. **核对。** 拿引句和数字去对原文，站不住的丢掉，互相矛盾的记下来。
5. **编译。** 把节点、关系、全文索引和向量索引写进 `map.sqlite`。

文件改动之后，只重做受影响的部分。每一步的细节见[建图流程](docs/zh-CN/build.md)。

## 给 agent 用

四个只读的 MCP 工具，命令行里都有对应的命令：

| 工具 | 命令 | 用途 |
| --- | --- | --- |
| `overview` | `deepontology overview "完整的任务描述"` | 列出任务相关的文件夹、文件、注意事项和节点 |
| `search` | `deepontology search "审批 限额"` | 查一个具体问题，最相关的条目排在最前 |
| `get_node` | `deepontology get ID` | 一个节点的全部规定、数据列、关系和来源 |
| `read` | `deepontology read 文件 --sql "SELECT ..."` | 读原文、列文件夹，或查询一张、几张表 |

同一个示例里，联查两份文件：

```console
$ deepontology read "02_采购/*.csv" --sql "SELECT t2.供应商名称, t2.状态, COUNT(*) AS 合同数, SUM(t1.合同金额_元) AS 合计_元
    FROM t1 JOIN t2 USING (供应商编号) GROUP BY 1 ORDER BY 4 DESC LIMIT 3"
3 个文件，3 个表。
查询结果：3 行
| 供应商名称 | 状态 | 合同数 | 合计_元 |
| --- | --- | --- | --- |
| 瑞安检测 | 合格 | 6 | 451600 |
| 青木物流 | 合格 | 6 | 193200 |
| 明澈光电 | 合格 | 4 | 181800 |
t1 = 02_采购/合同台账_2025.csv
t2 = 02_采购/合格供应商名录.csv
```

在终端里工作的 agent 可以不接 MCP：`deepontology install skill` 写入的技能会教它查询、建图和维护。多数命令支持 `--json`，[退出码](docs/zh-CN/cli.md)会告诉 agent 下一步该做什么，例如 4 表示需要人来确认花费。

## 给人用

<p align="center"><img src="docs/assets/demo.gif" alt="在浏览器里给示例图谱输入任务：相关的节点和文件亮起，右侧显示 agent 收到的内容" width="100%"></p>

`deepontology ui` 在浏览器里打开图谱。输入一个任务，就能看到 agent 会收到的原文。发现图谱有错时，可以在页面上改名、合并、去掉节点或标记有误的条目，也可以用 `deepontology fix`，下次建图时生效。

## 按自己的要求建图

```bash
deepontology config add guide.focus "审批权限和金额门槛"            # 这些内容读得更细
deepontology config set guide.terms.GMV "含退款，不含运费"          # 内部用语
deepontology rule add "法规/**" --read full                         # 每一段都细读
deepontology rule add "订单/*.xlsx" --note "金额单位是万元"         # 文件里没写的事实
deepontology rule add "人事/**" --no-send                           # 建图时不发给模型
deepontology files                                                  # 每份文件怎么处理的，为什么
```

改一条要求只重做相关的部分。要求决定读什么、怎么理解，不会放松核对：每条规定仍然要有原文引句。[详细说明](docs/zh-CN/customize.md)

## 适不适合你

| 适合 | 多半不适合 |
| --- | --- |
| 共享盘会被 agent 或同事反复查询 | 文件夹只用一次，建图花的比省的多 |
| 答案取决于散在许多文件里的制度、口径和例外 | 任务已经写明要用哪一份文件 |
| 需要说清楚结论出自哪里 | 内容主要是音频、视频或源代码 |

## 使用前请了解

- 工具输出、提示词和界面目前都是**中文**，也只在中文工作区上测试过。
- 费用随文字量增长。`build --max-tokens N` 会在细读的估算超过 N 时停下。三次完整构建的总用量是选中细读的原文的 40 到 48 倍，小文件夹的比例更高：25 份文件的示例约用了 50 万 token。
- 图谱里有你的文件原文。`.deepontology/` 默认不进 git，分享它或导出的网页之前请先确认。
- 音频和视频不会转写。

## 文档

| 使用 | 原理 | 参与 |
| --- | --- | --- |
| [命令行](docs/zh-CN/cli.md) | [建图流程](docs/zh-CN/build.md) | [开发](docs/zh-CN/development.md) |
| [按要求建图](docs/zh-CN/customize.md) | [检索](docs/zh-CN/search.md) | [参与贡献](docs/zh-CN/contributing.md) |
| [MCP 工具](docs/zh-CN/mcp.md) | [设计](docs/zh-CN/design.md)和[数据模型](docs/zh-CN/model.md) | [评测](bench/README.zh-CN.md) |
| [更新记录](docs/zh-CN/changelog.md) | [完整报告](docs/zh-CN/report.html) | [安全](docs/zh-CN/security.md) |

每份文档都有[英文版](docs/README.md)。

## 许可证

[MIT](LICENSE)。依赖的许可说明见 [第三方内容](docs/zh-CN/third-party.md)，引用本项目见 [CITATION.cff](CITATION.cff)。
