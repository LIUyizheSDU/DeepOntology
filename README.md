# DeepOntology v2

DeepOntology v2 把工作区整理成一张**知识地图**：业务节点和关系，规则、口径等挂在节点上，所有说法都能追溯到原文段落。它通过一个只读的 MCP 服务给 agent 使用，帮 agent 回答工作区里的业务问题（主要场景是 Workspace-Bench：同一个工作区要回答很多道题，建一次图，多次复用）。

## 当前状态（2026-12-24）

| 部分 | 状态 |
| --- | --- |
| 本体定义（图谱文档模型、校验） | 已实现 |
| 编译成单文件地图（SQLite + FTS5） | 已实现 |
| MCP 接口：`overview` / `search` / `get_node` / `read` | 已实现 |
| 检索：名称/别名、属性列、全文、子串、可选向量 | 已实现 |
| 按路径读文件，表格用 SQL 取数 | 已实现，见 [docs/mcp.md](docs/mcp.md) |
| 向量检索（sqlite-vec + fastembed，可选） | 已实现，bge-small-zh 和 bge-m3 都已测试 |
| 建图：解析、分组、资料卡、骨架、选材、深抽取、核验、归并，增量更新 | 已实现，见 [docs/build.md](docs/build.md) |
| 评测 | 79 道运营题，两轮：优化前通过率 +3.6 点、总 token +7.5%；优化后 +3.8 点、−11.5%，用时 −17.8%。只有用时的节省比较可靠，见 [总报告](docs/report.html) 和 [bench](bench/README.md) |
| 音视频转写 | 未实现，这类文件只记为未解析 |

建图需要一个兼容 OpenAI 接口的模型（默认配置为 DeepSeek），不需要 GPU。不配模型时，`build` 只解析文件、建全文索引，得到的地图可以搜索和读原文，但没有节点和关系。`examples/procurement/` 是一个手写的小例子。

## 快速开始

需要 Python 3.11 以上和 [uv](https://docs.astral.sh/uv/)。可选：装 LibreOffice 后能读旧格式的 doc、ppt。

```bash
uv sync                    # 基础功能
uv sync --extra vector     # 需要向量检索时再装 sqlite-vec 和 fastembed

B=.venv/bin/deepontology-v2
$B check examples/procurement/graph.json
$B compile examples/procurement/graph.json \
    --root examples/procurement/workspace --out .local/example.sqlite
$B overview .local/example.sqlite --task "研发部设备采购还剩多少预算"
$B search   .local/example.sqlite "请购单超过5万谁审批"
$B get      .local/example.sqlite n_approval
$B read     .local/example.sqlite s_policy_approval           # 传段落 ID，或文件路径

# 可选：向量检索
$B models                                   # 查看模型是否已下载
$B models --download bge-small-zh           # 下载（网络受限时见 docs/search.md）
$B embed  .local/example.sqlite --model bge-small-zh
```

## 处理自己的工作区

```bash
cp examples/build.toml my.toml               # 填写模型地址和名称
export DEEPSEEK_API_KEY=...                  # 密钥只从环境变量读取
$B llm-check my.toml                         # 检查密钥和格式是否可用

W=/path/to/workspace; S=.local/build/demo
$B build $W --state $S --config my.toml --plan          # 只看文件有哪些变化
$B build $W --state $S --config my.toml --until plan    # 做到选材，看要抽多少内容
$B build $W --state $S --config my.toml                 # 完整建图，以后只处理变化
$B search $S/map.sqlite "出差住宿标准"
```

- 中途停下或出错，重新运行同一条命令会接着做，已完成的部分不会重复付费。
- `--no-model` 只建全文索引；`--until groups/skeleton/plan` 做到某一步停下；`--refresh-skeleton` 重新确定业务域和核心实体。
- `--state` 目录必须放在工作区之外。其中 `report.md` 列出用量、被排除的文件、文件关系、互相矛盾的说法和被丢弃的结论；`corrections.json` 用来写人工修正。
- 不想处理的文件写进工作区根目录的 `.ontologyignore`（`.gitignore` 语法）。

**运行时，文件内容会发送给所配置的模型服务。**

## 在浏览器里看图谱

```bash
$B ui $S/map.sqlite                          # 打开 http://127.0.0.1:8790/
$B ui $S/map.sqlite --export graph.html      # 导出单个文件，离线可看
```

上层是本体（节点和关系，按业务域分区），下层是证据文件，同一位置是同一个业务域。点节点看规定和来源，点文件看它支撑了什么，点引句看原文。加 `--tasks 文件.json` 可以同时查看评测题目和得分（格式见 `ui.py` 开头）。页面只读。**导出的文件里含有全部原文段落**，分享前请确认。

## 接入 MCP 客户端

```json
{
  "mcpServers": {
    "workspace-map": {
      "command": "/path/to/DeepOntology-v2/.venv/bin/deepontology-v2",
      "args": ["serve", "/path/to/map.sqlite"]
    }
  }
}
```

地图记录了编译时的工作区根目录。工作区挪了位置时，加 `--root /新路径`。

## 目录

```
.
├── README.md               本文件
├── docs/                   设计和参考文档（从 docs/README.md 开始读）
├── src/deepontology_v2/
│   ├── model.py            图谱文档模型和校验
│   ├── store.py            编译成 SQLite 地图；只读访问
│   ├── text.py             分词（jieba）、token 估算
│   ├── locate.py           按定位符读取原文段落（供手写图谱使用）
│   ├── search.py           多通道检索和排序
│   ├── embed.py            可选向量：模型管理、建索引、近邻查询
│   ├── views.py            四个接口的文本输出
│   ├── files.py            按路径读工作区文件
│   ├── tabular.py          把表格文件装进 SQLite，供 SQL 查询
│   ├── mcp_server.py       MCP 服务
│   ├── ui.py, ui.html      双层图谱界面（只读）
│   ├── cli.py              命令行
│   └── build/              建图流程
│       ├── inventory.py    盘点和排除规则
│       ├── parsers.py      各种格式的解析
│       ├── tables.py       识别表格区域，统计列
│       ├── segment.py      分段和稳定的段落 ID
│       ├── content.py      单个文件的解析结果
│       ├── sketch.py       估算两份内容的重合度
│       ├── grouping.py     找出成套、版本、节选、副本的候选
│       ├── state.py        构建状态和缓存
│       ├── pipeline.py     串起不用模型的步骤，增量更新，构建报告
│       ├── enrich.py       串起用模型的步骤
│       ├── work.py         模型步骤共用：段落索引、保存结果、出错处理
│       ├── vision.py       P1 图片和扫描页转写
│       ├── relations.py    P3 判断文件关系
│       ├── cards.py        P2 资料卡、P4 目录小结、P5a/P5b 骨架
│       ├── select.py       选材和预算
│       ├── extract.py      P6 文字抽取、P8 核验
│       ├── columns.py      P7 表格理解
│       ├── lookup.py       按引用、检索、列名补充材料
│       ├── quotes.py       核对引句和数字
│       ├── policies.py     P2b 文件来历、P11 制度比对
│       ├── tidy.py         P12 合并意思重复的条目
│       ├── merge.py        P9 实体合并、P10 冲突、人工修正
│       ├── assemble.py     导出图谱，分配稳定的节点编号
│       ├── config.py       模型和任务配置
│       ├── llm.py          模型调用层
│       ├── schemas.py      14 个任务的输出格式
│       └── prompts/        14 个任务的提示词
├── examples/procurement/   虚构示例：图谱 JSON + 工作区文件
├── examples/build.toml     建图配置示例
├── bench/                  Workspace-Bench 评测脚本和两轮结果（见 bench/README.md）
└── tests/                  pytest
```

## 开发

```bash
uv sync --extra vector --group bench
uv run pytest
uv run ruff check && uv run ruff format --check
uv run mypy
```

构建状态、地图、下载的数据都放在 `.local/`，不入库。

## 许可证

[MIT](LICENSE)。引用的第三方内容见 [THIRD_PARTY.md](THIRD_PARTY.md)。
