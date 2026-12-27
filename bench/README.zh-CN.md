# 用 Workspace-Bench 评测图谱

[English](README.md) · **简体中文**

同一批题目跑两组：一组只有原始工作区，另一组多一个图谱 MCP 服务，提示词里也多一小段“可以查图谱”的说明，其余相同。题目、提示词、运行程序、时间上限和评分器都用[官方仓库](https://github.com/OpenDataBox/Workspace-Bench)的。两轮结果见[总报告](../docs/zh-CN/report.html)第 8 节。

## 一条命令

```bash
python3 bench/reproduce.py                                       # 用会话记录重算结果

uv sync --extra vector --group bench
uv run python bench/reproduce.py --full --tasks 160 --reps 1     # 真实实验，只做一道题
uv run python bench/reproduce.py --full                          # 真实实验，79 题 × 2 遍 × 2 组
```

第一条只需要 Python 3.11 以上，几秒完成。它先确认 316 次会话的记录齐全，再重算统计，并和 README、图表、视频里的数字比对。测试里也会运行它。

`--full` 需要 git、Docker、约 40 GB 磁盘和一个模型服务。它会下载官方运行程序、题目，以及工作区压缩包里属于本岗位的 0.8 GB，然后构建镜像和图谱，运行两组并评分，最后把原来的结果和这次的结果一起列出来。开始前会列出预计用多少 token、使用哪些地址，并征求同意。中途停下或有会话没跑成，再运行同一条命令会接着补；每次会话都有得分后才会给出对比。换了模型、图谱或工作区，会话会放进另一个文件夹。密钥或地址被拒绝时立即停下。所有东西都在 `.local/reproduce` 里。

建图约用 4,900 万 token，只做一次，只试一道题时也需要。每次会话约 290 万 token。已经有这个工作区的图谱时，可以用 `--map` 指定。

| 选项 | 用途 |
| --- | --- |
| `BENCH_API_KEY` | 存放密钥的环境变量 |
| `BUILD_API_KEY` | 建图服务要用另一个密钥时填写 |
| `--tasks`、`--reps`、`--jobs` | 跑哪些题、每题每组几遍、同时跑几个会话 |
| `--model`、`--base-url` | 作答和评分用的模型，以及兼容 Anthropic 接口的地址 |
| `--build-model`、`--build-url` | 建图用的模型和地址，兼容 OpenAI 接口 |
| `--map`、`--workspace` | 直接使用建好的图谱，或已有的工作区 |
| `--network`、`--probe-url` | 容器和本机要用不同地址访问模型服务时使用 |

图谱用当前代码构建，模型每次作答也不完全相同，所以重跑得到的是相近的数字，不会一模一样。

## 文件

| 文件 | 用途 |
| --- | --- |
| `reproduce.py` | 上面的命令 |
| `run.py` | 准备题目、启动会话、评分、列出每题得分 |
| `gate.py` | 同上，但只在模型服务正常时放行，并把服务变慢时跑的题两组成对重做 |
| `stats.py` | 评分细则达成率（报告里叫通过率）、token、用时的配对比较和 95% 区间 |
| `common.py` | 配置、目录结构、读取会话记录 |
| `settings.example.toml` | 配置示例，复制为 `settings.toml` 后填写 |
| `mcp.patch` | 对官方运行程序的唯一改动：接入 MCP 服务的一行 |
| `Dockerfile`、`requirements.txt` | 官方镜像加上 MCP 服务的 Python 环境，版本与第二轮一致 |
| `tasks_ops79.txt` | 主评测的 79 道运营题 |
| `results/n1.json`、`n2.json` | 两轮每次会话的得分、token、用时和工具调用次数 |

## 不用重跑就能核对结果

```bash
uv run python bench/stats.py --from bench/results/n1.json    # 第一轮，优化前
uv run python bench/stats.py --from bench/results/n2.json    # 第二轮，优化后
```

## 分步操作

需要 Docker，以及一个兼容 Anthropic 接口的模型服务。**会产生费用**：第二轮的 316 次会话平均每次约 294 万 token（大部分命中缓存），另有评分用量。

1. 准备官方程序，并按官方说明构建镜像，标记为 `workspace-bench:local`：

   ```bash
   git clone https://github.com/OpenDataBox/Workspace-Bench .local/official
   git -C .local/official checkout 96cff9c883c2cac51ba96ddfa333b4f7acb307e3
   git -C .local/official apply "$PWD/bench/mcp.patch"
   docker build -t workspace-bench-kg:local bench
   ```

   官方程序的 Node 依赖要装在它的 `evaluation/` 目录里，见官方的快速开始。

2. 从官方[数据集](https://huggingface.co/datasets/Workspace-Bench/Workspace-Bench)下载中文题目和对应岗位的工作区。

3. 用本项目给工作区建图并加上向量（见根目录的 README），得到 `map.sqlite`。建图时不要让题目和评分条进入工作区。

4. 填写配置并运行：

   ```bash
   cp bench/settings.example.toml bench/settings.toml
   export BENCH_API_KEY=...
   uv sync --extra vector --group bench
   uv run python bench/run.py prepare
   uv run python bench/run.py all --tag s1 --tasks 160 --reps 1    # 先试一题
   uv run python bench/gate.py --tag r1 --reps 2 --jobs 30         # 正式运行
   uv run python bench/stats.py --tag r1 --json bench/results/r1.json
   ```

中途停下后重新运行同一条命令会接着做。服务端故障（回答中途被切断，或请求丢了对话内容）会自动重跑。`gate.py` 还会把模型服务变慢时做的题两组一起重做。答得不好不会重跑。

## 注意

- `run.py` 目前只支持运营岗位的工作区目录名和中文题目。
- 作答和评分是同一个模型，分数不能直接和官方榜单比较。
- `settings.toml` 不入库；密钥只从环境变量读取。
