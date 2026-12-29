# 算子：自己写文件的读取方式

[English](../operators.md) · **简体中文**

算子告诉建图程序怎么读一种文件。两种情况用得上：格式本来读不了（`.xmind`、`.dwg`、行业软件的导出文件），或者能读但读得不合你的要求。

它只替换“解析”这一步。之后的版本分组、细读、核对原文、合并和检索都不变，所以算子读出来的内容同样带出处，表格同样能用 SQL 查。

```text
原文件 ──▶ 解析（内置，或你的算子）──▶ 标题 / 正文 / 表格 ──▶ 分组、细读、核对、合并 ──▶ 图谱
```

## 选哪一种

| | 命令算子 | Python 脚本算子 |
| --- | --- | --- |
| 适合 | 已有工具能把文件转成支持的格式 | 没有现成工具，或想自己决定标题、表格和出处 |
| 写在哪里 | `.deepontology/config.toml` | `.deepontology/operators/名称.py` |
| 出处 | 转换后文件里的位置 | 你写的 `where` |

## 命令算子

用 LibreOffice 把 `.odt` 转成 `.docx`：

```bash
deepontology operator add odt --match "*.odt" --output .docx \
  --command "soffice --headless --convert-to docx --outdir {outdir} {input}"
deepontology operator test 资料/盘点说明.odt
```

配置里会多出一段：

```toml
[[operators]]
name = "odt"
match = "*.odt"
command = "soffice --headless --convert-to docx --outdir {outdir} {input}"
output = ".docx"
# timeout = 120      每份文件最多运行多少秒
# version = "24.8"   转换程序升级后改一下，相关文件会重新读取
```

- `{input}` 是原文件的副本，`{output}` 是要写出的结果文件，`{outdir}` 是结果目录。命令必须写 `{input}`，以及后两个中的一个。
- 命令直接运行，不经过 shell，不能用管道和 `&&`。步骤多时写成脚本，用绝对路径调用；脚本内容变了会重新征求同意并重新读取，它引用的其他文件变了则要改 `version`。
- `output` 是能直接解析的格式，例如 `.md`、`.csv`、`.xlsx`、`.docx`、`.pdf`。
- 录音也这样处理：换成你的转写命令，输出 `.txt` 或 `.srt`。

## Python 脚本算子

```bash
deepontology operator new plan --match "*.plan"
```

这会生成 `.deepontology/operators/plan.py`，里面有一个待填写的函数。假设 `.plan` 文件第一行是标题，之后每行一项任务，用逗号隔开，写完是这样：

```python
from pathlib import Path

from deepontology.operators import Document, operator


@operator(match="*.plan")
def read(path: Path, doc: Document) -> None:
    title, *lines = path.read_text(encoding="utf-8").splitlines()
    doc.heading(title, where="第 1 行")
    rows = [line.split(",") for line in lines]
    doc.table("任务", ["任务", "负责人", "截止日期"], rows, where="第 2 行起")
```

按阅读顺序添加内容：

| 方法 | 用途 |
| --- | --- |
| `doc.heading(文字, level=1, where="")` | 标题，`level` 为 1 到 6 |
| `doc.text(文字, where="")` | 一段正文 |
| `doc.table(名称, 列名, 行, where="")` | 表格。每行是列表，或以列名为键的字典；agent 可以用 SQL 查全部行 |
| `doc.title(文字)` | 文档标题，文件名说明不了内容时写 |
| `doc.problem(文字)` | 没读出来的部分，会显示在这份文件的说明里 |

`@operator` 的参数：

| 参数 | 含义 |
| --- | --- |
| `match` | `.gitignore` 写法，可以是一个或一组，例如 `["*.xmind", "旧图/*.mm"]` |
| `requires` | 需要的第三方包，例如 `["ezdxf==1.3.4"]`，运行时由 uv 装进单独的环境 |
| `timeout` | 每份文件最多运行多少秒，默认 120 |

参数要直接写值，因为程序不运行脚本就要读到它们。一个脚本只放一个带 `@operator` 的函数。

**写好 `where`。** 图谱里每条结论都会附上它，人和 agent 靠它回到原文件核对。写原文件里找得到的位置，例如“第 3 页”“画布 1 / 预算”。

能直接用的例子：[examples/operators/xmind.py](../../examples/operators/xmind.py) 把 XMind 思维导图读成大纲。

## 从试读到建图

```bash
deepontology operator test 规划/开业.plan     # 看提取结果，不调用模型，不改图谱
deepontology operator trust plan              # 看过代码，同意它运行
deepontology build --dry-run                  # 看会新增多少花费
deepontology build
```

`test` 会真的运行代码，所以先看过再测。可以一次传几份文件，挑能覆盖实际差异的：大文件、旧版本、结构特殊的。数一下标题、表格和行数对不对，再看出处能不能在原文件里找到。

有几个算子匹配同一份文件时，后面的优先：先看脚本（按文件名倒序），再看配置里的命令（从下往上）。算子也优先于内置的读取方式，所以 `match = "合同/*.docx"` 可以只改合同的读法。

## 什么时候重新读取

- 改了脚本、命令、`output` 或 `version`，下次建图重新读取相关文件。脚本能看到文件名，所以文件改名后也会重新读取。提取结果没变的部分沿用缓存，不再调用模型。
- 某份文件读取失败或没读出内容，原因会写进 `report.md`，下次建图再试。只读出一部分并用 `doc.problem` 说明的，结果会保留，改好脚本后再重新读取。
- 没有用到算子的文件不受影响。

## 运行代码前先征得同意

算子以你的用户身份在本机运行，启用前请先看代码。

- 没同意过的算子不会在建图时运行。在终端里 `build` 会先问你；你不同意，或在脚本里运行没法问时，退出码为 4。`build --dry-run` 也要解析文件，同样需要先同意。`--yes` 只表示同意模型花费，不包括算子。
- 同意的是这一版代码。代码、命令或 `requires` 一改，就要重新同意。用 `operator add` 自己敲进去的命令算已经同意。
- 同意记录在 `~/.config/deepontology/operators.json`，不在工作区里。别人发来的工作区即使带着算子，也要你看过才会运行。
- 算子只在建图和 `operator test` 时运行。agent 查询图谱时不运行任何算子，读的是建图时存下的内容。

每份文件在单独的进程里读取，用的是副本；超时会结束整个进程组。名称里含 `KEY`、`TOKEN`、`SECRET`、`PASSW` 或 `CREDENTIAL` 的环境变量不会传给它。

## 限制

- 算子只能给出文字和表格。转换后的 PDF 如果是扫描件，不会再交给视觉模型，请在命令里先做文字识别。
- 原文件改了以后，`read` 给出的仍是建图时的内容，并会提醒。更新图谱后才是新的。
- Python 脚本从一份文件最多输出 2,000 万字符，单个表最多 20 万行、200 列。

命令参数见 [cli.md](cli.md)。
