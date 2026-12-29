# 图谱文档格式

[English](../model.md) · **简体中文**

图谱的源文件采用 JSON 格式，由 `src/deepontology/model.py` 定义和校验。完整例子见 `examples/procurement/graph.json`。

```
Graph
├── workspace        工作区名称、简介、语言
├── domains[]        业务域（只用于导航）
├── nodes[]          业务节点
│   ├── attributes[] 属性，可对应数据列
│   ├── data[]       数据所在的文件和表
│   ├── notes[]      规则 / 口径 / 流程 / 注意 / 定义
│   ├── files[]      关联的整份文件（可用通配符）
│   └── evidence[]   引用的段落
├── edges[]          节点之间的有向关系（也可以带 notes 和 evidence）
├── sources[]        工作区里的文件  ┐
├── segments[]       文件中的段落    ┘ 证据层
└── disputes[]       互相矛盾、等人决定的说法
```

所有 ID 在整张图里唯一（节点、边、知识条目（note）、段落、业务域共用一个命名空间），只能用字母、数字和 `_ . : -`。建议的前缀：节点 `n_`、边 `e_`、规则 `r_`、段落 `s_`、业务域 `D_`。未知字段会直接报错，以免拼错的字段被悄悄忽略。

## 节点 Node

| 字段 | 说明 |
| --- | --- |
| `id`, `name` | 必填。`name` 是业务上的标准叫法 |
| `kind` | `entity` 实体、`process` 流程、`metric` 指标、`role` 角色、`event` 事件、`document` 单据/文档类型、`concept` 概念。默认 `entity` |
| `former_ids` | 并入本节点的旧节点 ID，用旧 ID 查询仍能找到本节点 |
| `domain` | 所属业务域的 ID |
| `aliases` | 别名、旧称、缩写。搜索时与名称同等对待 |
| `summary` | 一句话说明，会出现在所有列表里 |
| `description` | 较长的说明，只在查看节点时显示 |
| `relevance` | `core` 或 `support`。影响总览里的排序 |
| `status` | `proposed`（默认）、`verified`、`disputed` |
| `attributes` | 属性，见下 |
| `data` | 数据位置，见下 |
| `notes` | 知识条目，见下 |
| `files` | `{path, role, note}`。`path` 可以是通配符，如 `月报/2024-*.xlsx` |
| `evidence` | `{segment, role, quote}`，引用的段落 |

`role`（证据作用）取值：`defines` 定义、`rule` 规定、`data` 数据、`template` 模板、`mentions` 提及。查看节点时按这个顺序排列证据。

### 属性 Attribute

`{name, type, unit, values, column, key, description}`。`type` 取 `text number money date datetime enum bool id ref other`；`column` 写数据文件里对应的列名，搜索时可以按列名找到节点；`key: true` 表示这一列是主键。

### 数据 DataRef

`{files, table, header_row, rows, note}`，告诉 agent 去哪里读这个节点的数据行。`files` 可用通配符；`table` 是工作表名或表格名；`note` 写数据上的问题，例如“PR-2024-006 没有金额”。

### 知识条目 Note

| 字段 | 说明 |
| --- | --- |
| `type` | `rule` 规则、`metric` 口径、`procedure` 流程、`caveat` 注意、`definition` 定义 |
| `text` | 用一句完整的话写清楚 |
| `condition`, `value`, `unit` | 规则的条件和结果，例如条件“金额 ≤ 5000”，结果“申请部门负责人” |
| `exceptions` | 例外情况 |
| `status` | 同节点。`verified` 必须至少有一条带 `quote` 的证据 |
| `evidence` | 同节点 |

## 关系 Edge

| 字段 | 说明 |
| --- | --- |
| `source`, `target` | 起点和终点节点 |
| `name` | 从起点读的关系名，例如“采购申请 → **提交部门** → 部门” |
| `inverse_name` | 从终点读的关系名，例如“部门 **提交的采购申请**” |
| `category` | `part_of`、`references`、`participates`、`precedes`、`subtype_of`、`same_as`、`depends_on`、`other` |
| `cardinality` | `1:1`、`1:N`、`N:1`、`N:M` |
| `join` | 数据表的关联条件，例如 `采购申请.申请部门 = 部门.名称` |
| `summary`, `status`, `notes`, `evidence` | 同节点 |

## 证据层

### 文件 Source

`{path, role, domain, summary, title, applies, version_group, authoritative, parsed, issue, sha256, copies, series, operator}`

- `path` 是相对工作区根目录的路径，不能是绝对路径或包含 `..`。
- `role`：`policy` 制度、`template` 模板、`record` 记录、`report` 报告、`minutes` 纪要、`example` 示例、`draft` 草稿、`code` 代码、`data` 数据、`other`。
- 同一文件的多个版本写相同的 `version_group`，其中一份标 `authoritative: true`。
- `title` 是正文里的正式标题，文件名和内容不符时以它为准。`applies` 用一句话写明含规定的文件由谁发布、适用于谁、何时生效。
- `operator` 是读取这份文件的算子，见 [operators.md](operators.md)；用内置方式读取时为空。
- `parsed: false` 表示文件还没解析（例如录音），`issue` 写原因。总览和无结果的搜索会提醒 agent 这些文件的内容不在图里。

- `copies` 是内容完全相同的其他路径；`series` 是成套文件的组号，同组文件结构相同、内容不同、同时有效。这两项和 `sha256` 由建图流程填写。

### 段落 Segment

`{id, source, locator, title, heading_path, summary, parent, text}`

段落是 agent 一次 `read` 能读完的原文单位。`locator` 说明在文件中的位置，`parent` 指向上级段落（例如整章），`text` 可以直接内嵌文本（例如录音转写），这时就不按定位符读取。

目前支持的定位符（由临时读取器 `locate.py` 实现）：

| 定位符 | 适用 | 例子 |
| --- | --- | --- |
| `all` | 文本类文件全文 | `all` |
| `lines:A-B` | md、txt、代码等 | `lines:16-21` |
| `rows:A-B` | csv（自动带表头，转成 Markdown 表格） | `rows:1-6` |
| `sheet:名称[!区域]` | xlsx | `sheet:明细!A1:H40` |
| `paragraphs:A-B`、`table:N` | docx | `table:2` |
| `slides:A-B` | pptx | `slides:3-5` |
| `pages:A-B` | pdf | `pages:12` |
| `json:/指针` | json（JSON Pointer） | `json:/items/2` |

建图流程生成的段落直接带 `text`，不按定位符重新读取；定位符用来告诉 agent 内容在文件的什么位置，可以是用分号连接的几段，例如 `paragraphs:13-15;table:2`。编译时 `text` 单独存表，不会在图谱里重复保存。

表格最多输出 500 行。只能读取工作区根目录下的文件。

## 业务域 Domain

`{id, name, summary, shared}`。业务域只用于总览和导航，不参与推理。`shared: true` 表示组织、人员这类被多个域引用的公共域。

## 冲突 Dispute

`{id, topic, kind, text, sides}`。`sides` 是两组或更多组条目 ID，同一组的说法一致。`kind` 为 `conflict` 表示不可能都成立，`unclear` 表示文件没有说明为什么不同。由建图流程回到原文复核后写入，见 [build.md](build.md)，`deepontology conflicts` 和网页从这里读取。暂按哪一种不存进图谱，读取时现算，见 [mcp.md](mcp.md)。

## 校验

`deepontology check graph.json` 和 `compile` 都会先校验。

**错误**（图谱无法使用，必须修正）：重复 ID 或重复文件路径；引用了不存在的业务域、节点、段落、文件或上级段落；文件路径越出工作区；`files` 或 `data` 的通配符一个文件都匹配不到；`verified` 的 note 没有引文。

**警告**（可以使用，但建议处理）：节点缺少 `summary`；同一个名称或别名被多个节点使用；规则或口径没有证据；已解析的文件没有被任何节点或段落引用；同一版本组缺少权威版本或有多份权威版本。

编译时另外报告：工作区中不存在的文件（`missing source`）和读取失败的段落（`segment error`，此时退出码为 1）。
