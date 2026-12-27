# 用 Workspace-Bench 评测图谱

[English](README.md) · **简体中文**

同一批题目跑两组：一组只有原始工作区，另一组多一个图谱 MCP 服务，其余完全相同。题目、提示词、运行程序、时间上限和评分器都用[官方仓库](https://github.com/OpenDataBox/Workspace-Bench)的。两轮结果见[总报告](../docs/zh-CN/report.html)第 8 节。

| 文件 | 用途 |
| --- | --- |
| `run.py` | 准备题目、启动会话、评分、列出每题得分 |
| `gate.py` | 同上，但只在模型服务正常时放行，并把服务变慢时跑的题两组成对重做 |
| `stats.py` | 通过率、token、用时的配对比较和 95% 区间 |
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

## 重新评测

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

中途停下后重新运行同一条命令会接着做。只有服务端故障（回答中途被切断，或请求丢了对话内容）才自动重跑，答得不好不会重跑。

## 注意

- `run.py` 目前只支持运营岗位的工作区目录名和中文题目。
- 作答和评分是同一个模型，分数不能直接和官方榜单比较。
- `settings.toml` 不入库；密钥只从环境变量读取。
