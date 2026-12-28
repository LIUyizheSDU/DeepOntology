<h1 align="center">DeepOntology</h1>

<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/logo-dark.svg"><img src="docs/assets/logo.svg" alt="DeepOntology 标志：带四个节点的蓝色菱形悬在琥珀色菱形上方，用虚线相连，右边是项目名" width="480"></picture></p>

<p align="center"><b>给你的文件画一张知识地图，让 AI 找对答案，并说清出处。</b></p>

<p align="center"><img src="docs/assets/hero-zh.webp" alt="桌上铺着各种文件。一束光扫过，每页的关键句被划出来，升到桌面上方连成一张地图，每一条仍连着原来那一页。AI 助手问紧急采购几天内要补手续，跳到地图上，旧规定 5 个工作日和新规定 3 个工作日连同两页原文一起出现，它回答 3 个工作日。" width="100%"></p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-1f5fd0?style=flat-square" alt="MIT 许可证"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-1f5fd0?style=flat-square" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/MCP-服务-1f5fd0?style=flat-square" alt="MCP 服务">
  <img src="https://img.shields.io/badge/存储-一个%20SQLite%20文件-1f5fd0?style=flat-square" alt="只有一个 SQLite 文件">
</p>

<p align="center">
  <a href="#快速开始">快速开始</a> ·
  <a href="#有什么用">有什么用</a> ·
  <a href="#实验结果">实验结果</a> ·
  <a href="#工作原理">工作原理</a> ·
  <a href="#给-agent-用">给 agent 用</a> ·
  <a href="docs/zh-CN/README.md">文档</a> ·
  <a href="README.md">English</a> · <b>简体中文</b>
</p>

DeepOntology 把一个文件夹里的规定、定义、指标口径和数据表说明整理成一个 SQLite 文件，每一条都连着原文件。Claude Code、Cursor、Codex 等 agent 通过 MCP 或命令行先查它，再打开真正有用的文件。建图时调用模型，查询在本机完成。

先用自带的示例试试，不需要密钥（要先装好 [uv](https://docs.astral.sh/uv/)）：

```bash
git clone https://github.com/LIUyizheSDU/DeepOntology.git
uv tool install './DeepOntology[vector]'
deepontology demo
```

## 一个例子

自带的示例里，采购制度规定紧急采购要在 5 个工作日内补手续。后来一次例会改成了 3 个工作日，但改动只写在会议纪要里。只打开制度的 agent 会给出旧答案。用 DeepOntology 查，得到的是：

<p align="center"><img src="docs/assets/terminal-zh.svg" alt="deepontology search 返回：补单期限从 2025 年 7 月 1 日起缩短为 3 个工作日；制度尚未写入这项调整；原制度规定 5 个工作日。每条都有来源。" width="100%"></p>

**看 40 秒演示：**

<p align="center"><a href="docs/assets/film-zh.mp4"><img src="docs/assets/film-zh.jpg" alt="播放 40 秒演示视频" width="80%"></a></p>

## 有什么用

<table>
<tr>
<td width="50%" valign="top">
<img src="docs/assets/conflict-zh.svg" alt="制度写 5 个工作日，后来的例会改成 3 个工作日" width="100%">
<h4>互相矛盾的规定一起列出</h4>
<p>两份文件的说法不一样时，agent 会同时看到两种说法，以及各自的出处和时间。</p>
</td>
<td width="50%" valign="top">
<img src="docs/assets/quote-zh.svg" alt="一条知识连着原文里标亮的那句话" width="100%">
<h4>每条都有出处</h4>
<p>规定和定义都带原文引句。引句会拿回文件里核对，再检查一遍它是否支持结论。表格列的说明指向那张表。</p>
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
<p>能认出新旧版、副本和按月成套的文件并标出来，agent 知道该用哪一份。</p>
</td>
</tr>
<tr>
<td width="50%" valign="top">
<img src="docs/assets/rules-zh.svg" alt="给文件写的要求，其中一条是不发给模型" width="100%">
<h4>按你的要求来</h4>
<p>可以说明最关心什么、内部用语是什么意思、建图时哪些文件不发给模型。</p>
</td>
<td width="50%" valign="top">
<img src="docs/assets/file-zh.svg" alt="六种办公文件汇入一个 SQLite 文件" width="100%">
<h4>不用部署服务</h4>
<p>Word、Excel、PPT、PDF、扫描件、CSV、JSON 和 Markdown 进去，出来一个 SQLite 文件，用 CPU 就能检索。</p>
</td>
</tr>
</table>

## 快速开始

按[上面的命令](#deepontology)装好后，给自己的文件夹建图：

```bash
cd /path/to/your/workspace
deepontology init                  # 填写兼容 OpenAI 的接口和密钥，生成 .deepontology/
deepontology build --dry-run       # 试算花费，不调用模型
deepontology build                 # 再报一次估算，同意后才花 token
deepontology install claude-code   # 或 cursor、vscode、gemini、codex
```

图谱和构建记录保存在 `.deepontology/` 里，你的文档保持原样。再次运行 `build` 只处理变化的部分。

> [!NOTE]
> `build` 会把文件内容发给你配置的模型服务。用 `--no-send` 标出的文件夹，建图时不会发送；`build --no-model` 则全部在本机建索引，支持全文和语义检索。以后提问时，agent 能打开哪些文件，由你给它的权限决定。

### 让 agent 替你做

```bash
deepontology install skill --user   # Claude Code；Codex 等加 --to agents
```

装好技能后，直接对 agent 说“给这个文件夹建图，建图时不要把人事资料发给模型，我最关心审批权限”。它会写好配置，报出预计花费，等你同意后再开始。密钥由你自己在终端里用 `deepontology auth set` 输入，不经过对话。

## 实验结果

同一个 agent、同样的文件、同样 79 道来自 [Workspace-Bench](https://github.com/OpenDataBox/Workspace-Bench) 的办公题，其中一组可以查询 DeepOntology。每道题按官方的评分细则打分，“评分细则达成率”是答案满足的细则占比，按题平均。

<p align="center"><img src="docs/assets/results-zh.svg" alt="每题用时从 1,053 秒到 865 秒，−17.8%。每题 token 从 312 万到 276 万，−11.5%。评分细则达成率从 56.0% 到 59.8%，+3.8 个百分点。" width="100%"></p>

| 79 题，每题各跑 2 遍 | 只有文件 | 加上 DeepOntology | 变化 |
| --- | ---: | ---: | ---: |
| 每题用时 | 1,053 秒 | **865 秒** | −17.8% |
| 每题 token | 312 万 | **276 万** | −11.5% |
| 每题模型请求数 | 41.9 | **36.7** | −12.2% |
| 评分细则达成率 | 56.0% | **59.8%** | +3.8 个百分点 |

### 一键复现

```bash
python3 bench/reproduce.py
```

几秒钟就能用 316 次会话的记录重算上表，并和 README、图表、视频里的数字逐个比对。只需要 Python 3.11 以上，不需要密钥。

想从头重跑整个实验（下载数据、建图、两组作答、评分），准备好 Docker 和自己的密钥：

```bash
export BENCH_API_KEY=...
uv sync --extra vector --group bench
uv run python bench/reproduce.py --full --tasks 160 --reps 1   # 一道题，2 次会话
uv run python bench/reproduce.py --full                        # 79 道题，316 次会话
```

第一次完整运行会先建图，约用 4,900 万 token，只需一次；已有图谱可以用 `--map 文件` 指定。脚本会先列出预计花费，同意后才开始；中途停下，再运行同一条命令会接着做。

<details>
<summary><b>实验设置</b></summary>

| | |
| --- | --- |
| 题目 | Workspace-Bench 运营经理岗位共用一个工作区的中文题，题面、运行程序和评分细则都用官方的 |
| 文件 | 两组都能看到完整的原始工作区 |
| 加上 DeepOntology | 多了 MCP 服务，以及提示词里一小段“可以查图谱”的说明。图谱事先建好，建图时没有看题目和评分细则；上表的每题数字不含建图 |
| agent | Claude Code 2.1.107，官方容器，2 核 8 GB，每题最多 2,000 秒 |
| 模型 | 作答和评分都用 `deepseek-v4.1-flash-1214` |
| 次数 | 每题每组 2 遍，共 316 次会话，两组交替运行 |

每次会话的记录在 [`bench/results`](bench/results)，方法和参数见 [`bench/README.zh-CN.md`](bench/README.zh-CN.md)。

</details>

## 工作原理

<p align="center"><img src="docs/assets/how-zh.svg" alt="建一次：盘点、选材、抽取、核对、编译。问很多次：overview、search、get_node、read。" width="100%"></p>

1. **盘点。** 解析每份文件，认出副本、版本和成套文件，给每份写一张简短的资料卡。
2. **选材。** 按你的预算和要求，挑出值得细读的段落。
3. **抽取。** 整理规定、定义和口径，都带引句；再解释表格的列。
4. **核对。** 拿引句和数字去对原文，对不上的去掉，互相矛盾的记下来。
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

在示例里联查两份文件（`deepontology demo --no-ui` 会显示示例文件夹的位置，先进入那里）：

```console
$ deepontology read "02_采购/合*.csv" --sql "SELECT t2.供应商名称, t2.状态, COUNT(*) AS 合同数, SUM(t1.合同金额_元) AS 合计_元
    FROM t1 JOIN t2 USING (供应商编号) GROUP BY 1 ORDER BY 4 DESC LIMIT 3"
2 个文件，2 个表。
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

告诉它你最关心什么、内部用语是什么意思、建图时哪些内容不外发：

```bash
deepontology config add guide.focus "审批权限和金额门槛"            # 这些内容读得更细
deepontology config set guide.terms.GMV "含退款，不含运费"          # 内部用语
deepontology rule add "法规/**" --read full                         # 每一段都细读
deepontology rule add "订单/*.xlsx" --note "金额单位是万元"         # 文件里没写的事实
deepontology rule add "人事/**" --no-send                           # 建图时不发给模型
deepontology files                                                  # 每份文件怎么处理的，为什么
```

改一条要求，只重做相关的部分。[详细说明](docs/zh-CN/customize.md)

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
