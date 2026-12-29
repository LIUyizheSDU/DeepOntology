# 命令行

[English](../cli.md) · **简体中文**

在工作区里依次运行 `init`、`build`，以后所有命令都会从当前目录往上找图谱，和 git 的用法一样。在别处时写 `deepontology -C 工作区 命令`。

| 命令 | 用途 |
| --- | --- |
| `demo` | 打开自带示例，不需要密钥。`--lang zh` 或 `--lang en` 选中文或英文示例，`--export 网页.html` 导出成一个离线网页 |
| `init` | 生成配置。终端里会逐项询问，脚本里用 `--base-url --model --about --focus` 等参数，或 `--no-model`。`--lang` 指定图谱的语言，不写时按文件内容判断 |
| `auth set`、`list`、`remove` | 保存模型服务的密钥，所有工作区共用 |
| `config list`、`get`、`set`、`add`、`unset`、`path` | 查看和修改配置，见 [customize.md](customize.md) |
| `rule add`、`list`、`remove` | 指定某些文件怎么处理，见 [customize.md](customize.md) |
| `operator new`、`add`、`test`、`trust`、`list` | 用自己的脚本或命令读取更多格式，见 [operators.md](operators.md) |
| `files | 查看每份文件的处理方式（细读、只供搜索或排除）及原因 |
| `build` | 建图；再次运行只处理变化的文件、设置和修正。`--dry-run` 试算，`--detach` 在后台运行，`--stop` 停止 |
| `status` | 查看图谱内容、尚未生效的文件变动、设置和修正，以及当前构建进度 |
| `doctor` | 检查安装、配置和模型服务。会发一个很小的请求，加 `--offline` 不发 |
| `install 客户端` | 接入 `claude-code`、`cursor`、`vscode`、`gemini`、`codex`；`skill` 教 agent 建图、查询和维护 |
| `ui` | 在浏览器里处理互相矛盾的说法、试查 agent 会收到什么、浏览图谱。`--ask "问题"` 把示例问题放到首页 |
| `conflicts` | 列出互相矛盾、等人决定的说法和 agent 暂按哪一种，加 `--all` 连可能有出入的一起列 |
| `overview [任务]` | 传入任务，列出可能要用的文件夹、文件、注意事项和节点 |
| `search 问题` | 查一个具体问题 |
| `get ID` | 查看节点、关系或业务域 |
| `read 路径` | 读文件；表格可以用 `--sql` 取数；路径是文件夹或通配符时列出文件，加 `--sql` 一起查询其中的表格 |
| `fix ...` | 修正图谱：`merge`、`separate`、`rename`、`drop`、`wrong`、`current`、`list`、`undo`；用 `prefer` 或 `both` 处理互相矛盾的说法 |
| `serve` | 运行 MCP 服务，由客户端启动 |
| `check`、`compile`、`embed`、`models` | 手写图谱和语义模型，见 [development.md](development.md) 和 [search.md](search.md) |

每个命令都可以加 `-h` 查看全部参数。

## 语言

命令行、网页和报错跟随系统语言，有中文和英文两种。想自己指定，设置环境变量 `DEEPONTOLOGY_LANG=zh` 或 `DEEPONTOLOGY_LANG=en`。网页右上角也可以切换。

图谱有自己的语言，决定条目用什么语言写、agent 收到什么语言，见 [customize.md](customize.md#图谱的语言)。

## 文件放在哪里

所有产物都在工作区的 `.deepontology/` 里，不会改动其他文件：

| 文件 | 内容 |
| --- | --- |
| `config.toml` | 配置，全部选项见 [examples/build.zh-CN.toml](../../examples/build.zh-CN.toml) |
| `map.sqlite` | 图谱，查询只需要这一个文件 |
| `state.sqlite` | 构建状态和缓存，删掉后要从头建图 |
| `report.md` | 被排除的文件、互相矛盾的说法、被丢弃的结论、用量 |
| `corrections.json` | 人工修正 |
| `progress.json`、`build.log` | 最近一次构建的进度，以及后台构建的输出 |

`.deepontology/.gitignore` 默认忽略整个目录，因为图谱里有工作区的原文。建图时也会自动跳过这个目录。想放到别处时，用 `build 工作区 --state 目录`，查询时用 `--map 图谱`，或设置环境变量 `DEEPONTOLOGY_MAP`。

## 密钥

```bash
deepontology auth set deepseek                    # 输入时不显示
deepontology auth set DEEPSEEK_API_KEY --from-file 文件
```

密钥存在 `~/.config/deepontology/credentials.json`，只有本人能读，不写进工作区。名称和配置里的 `api_key_env` 对应，`deepseek` 是 `DEEPSEEK_API_KEY` 的简写。同名环境变量优先。命令行不接受密钥参数，否则它会留在命令历史和 agent 的对话记录里。环境变量 `DEEPONTOLOGY_HOME` 可以换存放位置。

## 花费

`build --dry-run` 不调用模型，报出要整理多少文件、细读预计用多少 token。第一次建图时，细读的量要等整理完才知道，所以只给上限。

`build` 会在两处停下来询问：开始调用模型之前，报出资料整理的上限；选出要细读的材料之后，再报一次估算。估算按几次实际构建的用量推算，可能相差几成。

- `--yes`：不再询问。
- `--max-tokens N`：选材后的细读估算超过 N 就停下。实际用量可能超过这个上限。
- `--until plan`：只做到选材，用来先看规模。
- 没有得到同意，或用 `--until` 提前停下时，已有的完整图谱保持不变。
- 中断后重新运行同一条命令会接着做，已完成的部分不重复付费。

## 后台构建

```bash
deepontology build --detach --max-tokens 5000000
deepontology status
deepontology build --stop
```

后台建图使用模型时不能询问花费，所以要先写上 `--yes` 或 `--max-tokens`。`status --json` 的 `build.state` 有五种：`running`、`done`、`needs_approval`、`failed`、`stopped`。同一个工作区同时只能有一个构建。

## agent 技能

```bash
deepontology install skill                  # 写入 .claude/skills/，Claude Code 和 Cursor 能读到
deepontology install skill --to agents      # 写入 .agents/skills/，Codex 和 Cursor 能读到
deepontology install skill --user           # 装给当前用户，所有项目都能用
```

技能教 agent 怎么查询、怎么替用户建图、怎么设置规则和修正，以及哪些操作要先征得同意。还没有图谱时也可以装。

## 给脚本和 agent

- 结果写到标准输出，进度和提示写到标准错误。
- `overview`、`search`、`get`、`status`、`doctor`、`init`、`build`、`files`、`config list`、`rule list`、`auth list`、`conflicts` 和 `fix list` 支持 `--json`。
- 任务很长时从标准输入传：`deepontology overview - < task.txt`。
- 出错时只有一行原因和一行建议。设置 `DEEPONTOLOGY_DEBUG=1` 可以看到完整的异常堆栈。

| 退出码 | 含义 |
| --- | --- |
| 0 | 成功 |
| 1 | 出错 |
| 2 | 参数不对 |
| 3 | 还没有配置或图谱，先运行 `init` 或 `build` |
| 4 | 未取得花费许可、用户拒绝、有算子还没同意运行，或细读估算超过 `--max-tokens` |
