<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/logo-dark.svg">
    <img src="docs/assets/logo.svg" alt="DeepOntology" width="400">
  </picture>
</p>

<p align="center"><b>把一堆办公文件整理成 agent 能查询的知识图谱。</b><br>
规定、定义、指标口径和数据表，每一条都能找到原文里的那句话。</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-1d4e7a" alt="MIT 许可证"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-1d4e7a" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/MCP-4%20个只读工具-b7791f" alt="MCP 服务，4 个只读工具">
  <img src="https://img.shields.io/badge/GPU-不需要-b7791f" alt="不需要 GPU">
</p>

<p align="center"><a href="README.md">English</a> · 简体中文</p>

<p align="center"><img src="docs/assets/demo.gif" alt="在示例图谱里输入任务：相关的节点和文件亮起，右侧显示 agent 收到的内容" width="900"></p>

agent 进入一个陌生的文件夹，前几步都花在列目录、开文件上，而且分不清两份制度哪份是现行的。DeepOntology 先把文件夹通读一遍，把里面有什么记下来。agent 做任务时先问图谱，只打开真正有用的文件。

## 实验结果

同一个 agent、同样的文件、同样的题目、同一个评分器，唯一的区别是能不能查图谱。

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/results-zh-dark.svg">
    <img src="docs/assets/results-zh.svg" alt="通过率从 56.0% 到 59.8%，每题 token 从 312 万到 276 万，每题用时从 1053 秒到 865 秒" width="900">
  </picture>
</p>

| 79 题，每组各跑 2 遍 | 只有文件 | 文件 + 图谱 | 变化 | 95% 区间 |
| --- | ---: | ---: | ---: | ---: |
| 通过率（满足的评分细则占比） | 56.0% | **59.8%** | +3.8 个百分点 | −0.3 到 +7.8 |
| 每题 token | 312 万 | **276 万** | −11.5% | −21.6 到 −0.6 |
| 每题用时 | 1,053 秒 | **865 秒** | −17.8% | −25.7 到 −9.6 |
| 每题模型请求数 | 41.9 | **36.7** | −12.2% | −19.3 到 −4.9 |
| 撞到时间上限的会话 | 50 / 158 | **31 / 158** | | |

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

每次会话的得分、token 和用时都在 [`bench/results`](bench/results)。运行 `uv run python bench/stats.py --from bench/results/n2.json` 可以重新算出上表，重跑实验的方法见 [`bench/README.md`](bench/README.md)。

</details>

**这些数字说明不了的事**

- 通过率的区间包含 0，提升有可能是波动。最可靠的是用时的减少。
- 运行期间模型服务一度变慢，受影响的题两组成对重跑，共 44 对。这条规则只看等待时间，但它是中途加的，而且对结果有影响：其中 33 对有完整的首次结果，换回首次结果后，通过率只高 0.8 个百分点（−3.9 到 +5.6），token 少 9.0%（−19.2 到 +1.4），用时少 15.2%（−23.0 到 −7.1）。
- 这是第二轮，题目在改进工具时已经用过。第一轮图谱组的通过率高 3.6 个百分点，但 token **多用**了 7.5%。
- 这一轮“只有文件”组的 token 比第一轮多 18%。拿它两轮的平均来比，图谱组大约只省 4%。
- 建这张图约用 4,900 万 token。按每题省 36 万算，约 137 题才能把 token 赚回来，所以它适合反复使用的文件夹。
- 只测了一个工作区和一个模型，而且作答和评分是同一个模型。分数不能和官方榜单比较。

## 快速开始

需要 Python 3.11 以上和 [uv](https://docs.astral.sh/uv/)。目前还没有发布到 PyPI，请克隆本仓库后安装：

```bash
uv tool install './DeepOntology[vector]'   # 在克隆下来的文件夹旁边运行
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

## 按自己的要求建图

```bash
deepontology config add guide.focus "审批权限和金额门槛"            # 这些内容读得更细
deepontology config set guide.terms.GMV "含退款，不含运费"          # 内部用语
deepontology rule add "法规/**" --read full                         # 每一段都细读
deepontology rule add "订单/*.xlsx" --note "金额单位是万元"         # 文件里没写的事实
deepontology rule add "人事/**" --no-send                           # 建图时不发给模型
deepontology files                                                  # 每份文件怎么处理的，为什么
```

改一条要求只重做相关的部分。要求决定读什么、怎么理解，不会放松核对：每条结论仍然要有原文引句。[详细说明](docs/customize.md)

## agent 看到什么

下面是自带示例的真实输出。示例是一家虚构的灯具公司，共 25 份文件。制度上写着紧急采购 5 个工作日内补单，但后来的一次例会改了规定：

```console
$ deepontology search "紧急采购 补单 期限"
1. 紧急采购（n_18ea9abc8c）
   - 规则：紧急采购补单期限由 5 个工作日缩短为 3 个工作日。｜条件：从 2025 年 7 月 1 日起｜来源 2025-06-18_运营例会纪要.md
   - 注意：补单期限缩短为 3 个工作日的调整在制度下次修订时写入，目前尚未写入制度。｜来源 2025-06-18_运营例会纪要.md
   - 规则：产线停工或安全事故所需物资可以先采购后补单，应在 5 个工作日内补齐请购单和审批。｜来源 《采购管理办法（2025 版）》
```

| | 只打开最像的那份文件 | 问图谱 |
| --- | --- | --- |
| 找到 | 现行制度：5 个工作日 | 现行制度**和**会议纪要 |
| 结论 | 5 天，2025 年 7 月 1 日起已经过时 | 2025 年 7 月 1 日起是 3 天，两处出处都有 |

<sub>输出有删减：略去了段落编号和后面的结果。</sub>

## 工作原理

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/how-zh-dark.svg">
    <img src="docs/assets/how-zh.svg" alt="文件经过建图变成一个 SQLite 文件，agent 通过 MCP 或命令行查询" width="900">
  </picture>
</p>

- **每一条都能追溯。** 条目带着原文引句，在文件里找不到的引句会被丢弃，再单独核对一次引句是否支持结论。
- **矛盾会摆出来。** 两份文件的限额不同时，两种说法和各自的出处都会告诉 agent。
- **直接读办公文件。** Word、Excel、PPT、PDF、扫描件、CSV 和 Markdown，大表可以用 SQL 取数。
- **只有文件，没有服务要部署。** SQLite 全文检索，加上可选的本地向量模型，用 CPU 就能跑。

## 给 agent 用

四个只读的 MCP 工具，命令行里都有对应的命令：

| 工具 | 命令 | 用途 |
| --- | --- | --- |
| `overview` | `deepontology overview "完整的任务描述"` | 列出任务相关的文件夹、文件、注意事项和节点 |
| `search` | `deepontology search "审批 限额"` | 查一个具体问题 |
| `get_node` | `deepontology get ID` | 一个节点的全部规定、数据列、关系和来源 |
| `read` | `deepontology read 文件 --sql "SELECT ..."` | 读文件原文，或从表格取数 |

在终端里工作的 agent 可以不接 MCP：`deepontology install skill` 写入的技能会教它查询、建图和维护。多数命令支持 `--json`，[退出码](docs/cli.md)会告诉 agent 下一步该做什么，例如 4 表示需要人来确认花费。

## 给人用

`deepontology ui` 在浏览器里打开图谱。输入一个任务，就能看到 agent 会收到的原文。发现图谱有错时，可以在页面上改名、合并、去掉节点或标记有误的条目，也可以用 `deepontology fix`，下次建图时生效。

## 使用前请了解

- 工具输出、提示词和界面目前都是**中文**，也只在中文工作区上测试过。
- 费用随文字量增长。`build --max-tokens N` 会在估算超过 N 时停下。三次完整构建的总用量是选中细读的原文的 40 到 48 倍，小文件夹的比例更高：25 份文件的示例约用了 50 万 token。
- 图谱里有你的文件原文。`.deepontology/` 默认不进 git，分享它或导出的网页之前请先确认。
- 音频和视频不会转写。

## 文档

[命令行](docs/cli.md) · [按要求建图](docs/customize.md) · [MCP 工具](docs/mcp.md) · [建图流程](docs/build.md) · [检索](docs/search.md) · [设计](docs/design.md) · [数据模型](docs/model.md) · [开发](docs/development.md) · [完整报告](docs/report.html)

## 许可证

[MIT](LICENSE)。依赖的许可说明见 [THIRD_PARTY.md](THIRD_PARTY.md)。
