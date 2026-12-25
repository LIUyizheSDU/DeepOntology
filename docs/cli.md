# 命令行

在工作区里依次运行 `init`、`build`，以后所有命令都会从当前目录往上找图谱，和 git 的用法一样。

| 命令 | 用途 |
| --- | --- |
| `demo` | 打开自带示例，不需要密钥 |
| `init` | 生成配置。终端里会逐项询问，脚本里用 `--base-url --model --api-key-env` 或 `--no-model` |
| `build` | 建图；再次运行只处理变化的文件和新的修正 |
| `status` | 图谱里有什么，文件有没有变化，有没有还没生效的修正 |
| `doctor` | 检查安装、配置和模型服务。会发一个很小的请求，加 `--offline` 不发 |
| `install 客户端` | 接入 `claude-code`、`cursor`、`vscode`、`gemini`、`codex`；`skill` 教 agent 直接用命令行 |
| `ui` | 在浏览器里查看、试问任务、记录修正 |
| `overview [任务]` | 传入任务，列出可能要用的文件夹、文件、注意事项和节点 |
| `search 问题` | 查一个具体问题 |
| `get ID` | 查看节点、关系或业务域 |
| `read 路径` | 读文件；表格可以用 `--sql` 取数 |
| `fix ...` | 修正图谱：`merge`、`separate`、`rename`、`drop`、`wrong`、`current`、`list`、`undo` |
| `serve` | 运行 MCP 服务，由客户端启动 |
| `check`、`compile`、`embed`、`models` | 手写图谱和语义模型，见 [development.md](development.md) 和 [search.md](search.md) |

每个命令都可以加 `-h` 查看全部参数。

## 文件放在哪里

所有产物都在工作区的 `.deepontology/` 里，不会改动其他文件：

| 文件 | 内容 |
| --- | --- |
| `config.toml` | 配置，全部选项见 [examples/build.toml](../examples/build.toml) |
| `map.sqlite` | 图谱，查询只需要这一个文件 |
| `state.sqlite` | 构建状态和缓存，删掉后要从头建图 |
| `report.md` | 被排除的文件、互相矛盾的说法、被丢弃的结论、用量 |
| `corrections.json` | 人工修正 |

`.deepontology/.gitignore` 默认忽略整个目录，因为图谱里有工作区的原文。建图时也会自动跳过这个目录。想放到别处时，用 `build 工作区 --state 目录`，查询时用 `--map 图谱`，或设置环境变量 `DEEPONTOLOGY_MAP`。

## 花费

`build` 会在两处停下来询问：开始调用模型之前，报出资料整理的上限；选出要细读的材料之后，再报一次估算。估算按几次实际构建的用量推算，可能相差几成。

- `--yes`：不再询问。
- `--max-tokens N`：任何一次估算超过 N 就停下。它比较的是估算值，不是硬上限。
- `--until plan`：只做到选材，用来先看规模。
- 中断后重新运行同一条命令会接着做，已完成的部分不重复付费。

## 给脚本和 agent

- 结果写到标准输出，进度和提示写到标准错误。
- `overview`、`search`、`get`、`status`、`doctor`、`init`、`build` 和 `fix list` 支持 `--json`。
- 任务很长时从标准输入传：`deepontology overview - < task.txt`。
- 出错时只有一行原因和一行建议。设置 `DEEPONTOLOGY_DEBUG=1` 可以看到完整的错误位置。

| 退出码 | 含义 |
| --- | --- |
| 0 | 成功 |
| 1 | 出错 |
| 2 | 参数不对 |
| 3 | 还没有图谱，先运行 `build` |
| 4 | 需要确认花费，没有终端可以询问；同意时加 `--yes` |
