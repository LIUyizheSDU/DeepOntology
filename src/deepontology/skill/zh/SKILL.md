---
name: deepontology
description: 用 DeepOntology 命令行为工作区（装满制度、表格、纪要等办公文件的文件夹）建立知识图谱并查询。两种情况使用：一是工作区里有 .deepontology 文件夹，而任务需要找文件、规定、口径、流程或数据位置，先查图谱再动手；二是用户要给某个文件夹建图、更新图谱、设置密钥、指定哪些文件怎么处理、修正图谱内容，或把图谱接入 agent。Use when a workspace has a .deepontology folder, or when the user wants to build, query, customize or fix a knowledge map of office files.
---

# DeepOntology

把一个工作区的文件变成一份带出处的图谱：业务节点和关系，上面挂着规则、口径、流程和注意事项。图谱放在工作区的 `.deepontology/` 里，不改动其他文件。

## 先看现在是什么情况

```bash
deepontology status --json
```

在工作区内任何目录都能运行；在别处时写 `deepontology -C 工作区路径 status --json`。

| 结果 | 接下来 |
| --- | --- |
| 退出码 0，有 `nodes` | 图谱可用，按下面“查询”使用 |
| `up_to_date` 为 `false` | 仍然可以查。告诉用户有哪些变化没进图谱，要不要更新由用户定 |
| 退出码 0，`map` 为空，`build.state` 是 `running` | 正在第一次建图，先按没有图谱处理任务 |
| 退出码 3 | 还没有图谱。用户要建图时读 [references/setup.md](references/setup.md)；否则直接做原来的任务 |
| 找不到命令 | 请用户按项目 README 安装。不要自行安装名称相近的包 |

已经接入 `deepontology` 的 MCP 工具（`overview`、`search`、`get_node`、`read`）时，查询用 MCP 工具，内容相同；其余操作用命令行。

## 查询

只读，不调用模型，不花钱，可以放心运行。

```bash
deepontology overview "完整的任务描述"
deepontology search "请购单 审批权限"
deepontology get n_1a2b3c n_4d5e6f --about "审批"
deepontology read 制度/采购管理办法.docx
deepontology read 数据/申请.xlsx --sql "SELECT 部门, SUM(金额) FROM t1 GROUP BY 部门"
```

1. **开始时调用一次 `overview`**，传入完整的任务描述。它列出可能要用的文件夹、文件、注意事项和节点，据此决定看什么，不必再逐个目录翻找。任务很长时用标准输入：`deepontology overview - < task.txt`。
2. **缺某条规定、口径或数据位置时用 `search`**，一次问一件事，几个关键词即可。提示没有直接对应的内容时，不要反复换说法重搜。
3. **需要某个对象的全部内容时用 `get`**，ID 来自前两步的结果。
4. **`read` 能直接读** Word、PDF、PPT、扫描件和旧版表格，不必先转换。大表先不带 `--sql` 看有哪些表和列，再用 SQL 只取需要的数字。`read 文件夹/` 或 `read "*SOP*"` 列出磁盘上的全部文件，包括图谱里没有的空文件，盘点时用它；加 `--sql tables` 可以把其中的表格一起查。

怎么看待结果：

- 文件后面写着“用户说明”的，是用户告诉建图程序的事实，不在文件原文里。
- 没有特别标注的条目已对照原文核实，可以直接使用。标“待确认”的，先看原文。
- 标“说法不一”的，各种说法和出处都已列出，不影响继续做：写了“暂按”的先照它做，没写的按任务涉及的文件选一种，并在成果里写明采用了哪种。会明显改变结果又判断不了时，才先问用户。
- 图谱是线索，不是全部。它没提到某件事，不代表工作区里没有。
- 引用规定时写原文件的路径，不要写图谱节点。

用图谱完成任务时：

- 任务较长时，**先把成果的框架写成文件**，读完一部分材料就填一部分，不要全部读完才动笔。
- 交付前，按 `overview` 列出的章节、工作表和列，核对任务需要的内容有没有漏。
- 用文件里写明的口径计算。文件没写时，在成果里写明你的算法和取数范围。
- 再核对一遍文件名、格式、存放位置和用户要求的每一项，汇总数要和明细对得上。

## 其他操作

| 用户想做的事 | 读 |
| --- | --- |
| 第一次建图、估算花费、保存密钥、接入客户端 | [references/setup.md](references/setup.md) |
| 说明关注什么、解释内部用语、指定某些文件怎么处理、不让某些文件发给模型 | [references/customize.md](references/customize.md) |
| 读取内置不支持的格式，或换一种方式读某类文件（写算子） | [references/operators.md](references/operators.md) |
| 更新图谱、改正错误、处理互相矛盾的说法、查看进度、排查问题 | [references/maintain.md](references/maintain.md) |

## 必须先征得用户同意

- **建图**（`build`，不含 `--dry-run`）：文件内容会发给用户配置的模型服务，并产生费用。先试算，把数字告诉用户。
- **修正图谱**（`fix`）和**修改设置**（`rule`、`config set`）：用户已经明确提出时直接做；是你自己的建议时，先问。

- **算子**（`operator add`、`operator trust`）：算子以用户的身份在本机运行。先说明它做什么，给用户看代码或命令，同意后再启用。同意建图不等于同意运行算子。

密钥始终由用户自己输入。不要让用户把密钥贴到对话里，不要读取、打印或转述密钥。

用户要求不发给模型的文件（`files --json` 里 `treatment` 是 `private`），不要为了检查或好奇去搜索、读取：命令输出会进入你自己的模型。要确认规则生效，只看 `files --json`。任务确实需要其中内容时，先征得用户同意。
