# 开发

[English](../development.md) · **简体中文**

```bash
uv sync --extra vector --group bench     # 安装全部依赖
uv run pytest -q                         # 测试，不需要密钥
uv run ruff check && uv run ruff format --check && uv run mypy
python docs/assets/draw.py               # 重画 README 的原理图和结果图
```

如果安装时没选 `vector`，会跳过向量相关的测试。

## 检索性能

只读地图首次使用名称表时加载并复用它，首次按单一类型检索时记录各类型在全文索引中的行号范围。编译时同类条目集中写入，因此可以用行号缩小扫描范围。查询仍按类型过滤，保留全局 BM25 权重和同分顺序。判断词是否出现时，找到第一条匹配就停止。

`search` 和 `overview(task)` 在一次请求内沿用每个路径首次检查的结果。若文件在请求期间被修改，下次调用用到该文件时会重新检查。测量性能时，首次调用应与同一张地图上的后续查询分开统计。

## 重做图片和宣传片

README 的卡片、图表和流程图由 `docs/assets/draw.py` 画出，实验数字取自 `bench/results/n2.json`。

演示视频、README 顶部的动图和分享用的预览图都由 `docs/assets/film/` 里同一个网页的 Canvas 渲染。`film.js` 是分镜，`world.js` 是桌面和上方的地图，`kit.js` 画文件、便签和小机器人，`copy.js` 是全部文案，`score.py` 合成配乐，并混入 `sfx/` 里的实录音效。画面里的文件名、规定和金额取自自带示例。每一帧只取决于时间，重复渲染结果相同。

```bash
cd docs/assets/film
node render.mjs watch                               # 在浏览器里播放；?mode=film|hero|social&lang=en|zh
node render.mjs hero zh frames                       # README 顶部的动图
uv run --no-project --with pillow --with numpy webp.py frames ../hero-zh.webp
uv run --no-project --with numpy --with scipy score.py score.wav
SCORE=score.wav node render.mjs film zh ../film-zh.mp4
```

需要的 Node 包写在 `render.mjs` 开头，不属于本项目的依赖。`social-preview.png` 要在 GitHub 的仓库设置里手动上传。

## 两种语言的文字

代码里的中文句子就是 `src/deepontology/locale/en.json` 的键。`t()` 按界面语言取文字，`w()` 按图谱语言取文字，`pick()` 在中文和英文的匹配规则之间选。有文字缺译文，或占位符对不上，测试会失败。网页上的文字在 `ui.html` 里另有一份对照表。

要重建自带示例，把 `src/deepontology/example/<语言>/workspace` 复制到别处建图，再把得到的 `graph.json` 放回 `workspace` 旁边。

## 发布新版本

1. 在 `pyproject.toml` 改版本号，更新 `CHANGELOG.md`，合并。
2. 推送标签，例如 `v0.1.0`。`.github/workflows/release.yml` 会打包、用打好的包试运行示例，再上传到 PyPI。
3. `main` 有更新时，`.github/workflows/pages.yml` 会发布在线示例。

上传需要先在 PyPI 上为这个仓库登记[可信发布者](https://docs.pypi.org/trusted-publishers/)，工作流填 `release.yml`，环境填 `pypi`。在线示例需要开启 GitHub Pages，来源选“GitHub Actions”。

## 手写图谱

图谱也可以不经过模型，直接按 [model.md](model.md) 的格式手写。`examples/procurement/` 是一个例子：

```bash
uv run deepontology check examples/procurement/graph.json
uv run deepontology compile examples/procurement/graph.json \
    --root examples/procurement/workspace --out .local/example.sqlite
uv run deepontology search "请购单超过5万谁审批" --map .local/example.sqlite
```

## 目录

```
.
├── README.md               英文说明；中文见 README.zh-CN.md
├── docs/                   设计和参考文档，英文在 docs/，中文在 docs/zh-CN/，assets/ 是 README 的图和宣传片
├── src/deepontology/
│   ├── model.py            图谱文档模型和校验
│   ├── store.py            编译成 SQLite 地图；只读访问
│   ├── text.py             分词（jieba）、token 估算
│   ├── locate.py           按定位符读取原文段落（供手写图谱使用）
│   ├── search.py           多通道检索和排序
│   ├── embed.py            可选向量：模型管理、建索引、近邻查询
│   ├── views.py            四个接口的文本输出
│   ├── contents.py         overview 里主要文件的内容和口径
│   ├── disputes.py         未处理的冲突暂按哪一种
│   ├── files.py            按路径读工作区文件
│   ├── tabular.py          把表格文件装进 SQLite，供 SQL 查询
│   ├── mcp_server.py       MCP 服务
│   ├── ui.py, ui.html      网页：处理冲突、试查、浏览地图、修正
│   ├── i18n.py, locale/    界面和图谱的语言，英文译文
│   ├── cli.py              命令行：参数和查询命令
│   ├── manage.py           init、build、status、doctor、fix 命令
│   ├── settings.py         auth、config、rule、files 命令
│   ├── operators.py        算子脚本使用的接口：Document、@operator
│   ├── operator_commands.py  operator 命令
│   ├── credentials.py      保存在用户目录里的密钥
│   ├── jobs.py             构建锁、进度、后台运行和停止
│   ├── skill/              教 agent 使用命令行的技能，中英文各一份
│   ├── project.py          .deepontology 目录的查找、退出码
│   ├── clients.py          各客户端的 MCP 配置，安装技能
│   ├── corrections.py      人工修正的读写
│   ├── demo.py, example/   自带示例：虚构工作区和建好的图谱，中英文各一份
│   └── build/              建图流程
│       ├── inventory.py    盘点和排除规则
│       ├── parsers.py      各种格式的解析
│       ├── operators.py    读取、同意和运行算子
│       ├── tables.py       识别表格区域，统计列
│       ├── segment.py      分段和稳定的段落 ID
│       ├── content.py      单个文件的解析结果
│       ├── sketch.py       估算两份内容的重合度
│       ├── grouping.py     找出成套、版本、节选、副本的候选
│       ├── state.py        构建状态和缓存
│       ├── pipeline.py     串起不用模型的步骤，增量更新，构建报告
│       ├── enrich.py       串起用模型的步骤
│       ├── guidance.py     用户的要求和文件规则
│       ├── progress.py     进度显示和记录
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
│       ├── review.py       P13 回到原文复核冲突
│       ├── merge.py        P9 实体合并、P10 冲突、人工修正
│       ├── assemble.py     导出图谱，分配稳定的节点编号
│       ├── config.py       模型和任务配置
│       ├── llm.py          模型调用层
│       ├── schemas.py      14 个任务的输出格式
│       └── prompts/        15 个任务的提示词，英文版在 en/
├── examples/procurement/   虚构示例：图谱 JSON + 工作区文件
├── examples/build.zh-CN.toml  建图配置示例
├── bench/                  Workspace-Bench 评测脚本和两轮结果（见 bench/README.md）
└── tests/                  pytest
```
