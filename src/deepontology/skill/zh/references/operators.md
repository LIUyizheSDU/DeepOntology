# 写算子，读取更多格式

用户的文件格式读不了，或内置的读法不合要求时，为它写一个算子。算子只负责把文件变成标题、正文和表格，后面的抽取、核对和检索不变。

## 先判断要不要写

```bash
deepontology files --only ignored --json
deepontology operator list --json
```

第一条列出没参与的文件和原因，第二条列出已有的算子。`build` 和 `build --dry-run` 也会列出读不了的格式和份数。图标、字体和缓存通常可以跳过。告诉用户哪种格式有多少份、你估计里面是什么，由用户决定要不要读。

## 先看文件里有什么

动手前打开一两份样本，确认真实结构：`file 样本`、`unzip -l 样本`（很多格式其实是压缩包）、`head -c 400 样本`。不要凭扩展名猜。`files --json` 里带 `"send": false` 的文件，用户不让发给模型，不要打开，请用户描述格式或提供虚构样本。

## 选一种写法

**已有工具能转成支持的格式**（docx、xlsx、csv、md、txt、pdf、html、json 等）就用命令。`operator add` 会立即启用它，所以先把命令给用户看，同意后再运行：

```bash
deepontology operator add odt --match "*.odt" --output .docx --command "soffice --headless --convert-to docx --outdir {outdir} {input}"
```

命令里要有 `{input}`，以及 `{output}`（结果文件）或 `{outdir}`（结果目录）。命令不经过 shell，不能用管道、`&&` 和相对路径。

**没有现成工具，或要自己决定结构**，就写 Python 脚本：

```bash
deepontology operator new xmind --match "*.xmind"
```

`operator new` 会生成 `.deepontology/operators/xmind.py`，把里面的函数写完，例如：

```python
import json
import zipfile
from pathlib import Path

from deepontology.operators import Document, operator


@operator(match="*.xmind")
def read(path: Path, doc: Document) -> None:
    with zipfile.ZipFile(path) as archive:
        sheets = json.loads(archive.read("content.json"))
    for sheet in sheets:
        root = sheet["rootTopic"]
        doc.heading(root["title"], where=sheet["title"])
        for topic in children(root):
            place = f"{sheet['title']} / {topic['title']}"
            doc.heading(topic["title"], level=2, where=place)
            doc.text("\n".join(lines(topic)), where=place)


def children(topic: dict) -> list[dict]:
    found = topic.get("children", {})
    return found.get("attached", []) + found.get("detached", [])


def lines(topic: dict, depth: int = 0) -> list[str]:
    out = ["  " * depth + "- " + topic["title"]]
    if note := topic.get("notes", {}).get("plain", {}).get("content"):
        out.append("  " * (depth + 1) + note)
    for child in children(topic):
        out += lines(child, depth + 1)
    return out
```

| 写法 | 用途 |
| --- | --- |
| `doc.heading(文字, level=1, where="")` | 标题，1 到 6 级 |
| `doc.text(文字, where="")` | 正文 |
| `doc.table(名称, 列名, 行, where="")` | 表格，行是列表或字典。agent 能用 SQL 查全部行 |
| `doc.title(文字)` | 文件名说明不了内容时写 |
| `doc.problem(文字)` | 哪部分没读出来 |
| `@operator(match=…, requires=["包==版本"], timeout=秒)` | 参数直接写值，不能用变量或表达式 |

## 写的时候注意

- **`where` 写原文件里找得到的位置**：“第 3 页”“画布 1 / 预算”。图谱里每条结论都用它作出处。
- **只搬原文，不概括、不改写、不补充。** 图谱要拿结论逐字核对这里的文字。
- 有行有列的内容用 `doc.table`，不要拼成文字；数字保持数字类型，不加单位和千分位。
- 一个主题一段，上面加标题。不要整份文件只写一次 `doc.text`，那样出处没法定位。
- 读不了就让它报错，或用 `doc.problem` 写明缺了什么。不要写 `except: pass`，不要用空内容顶替，用户会以为读全了。
- 只读 `path` 这一份文件。不联网，不改别的文件，不读密钥。
- 能用标准库就不加 `requires`；要加时写明版本。

## 检查提取结果

```bash
deepontology operator test 样本1.xmind 样本2.xmind --json
```

它不调用模型，也不改图谱，但会真的运行代码，所以只测你自己刚写的，或用户已经看过的。样本要能覆盖实际差异，重点是大文件、旧版本和结构特殊的（空的、含图片的）。逐份核对：

1. `headings`、`tables` 的数量和每个表的 `rows`，和原文件对得上；
2. `preview` 没有乱码，没有把标记、样式当成正文；
3. 方括号里的出处能在原文件里找到；
4. 备注、批注、隐藏页这类容易漏的内容也在；没读到的部分，`issue` 里写清了；
5. `complete` 是 `false` 时，`preview` 只有开头，单独再测这一份，或直接核对数量。

退出码不是 0 时，先看终端里的错误和每份文件的 `error`；`characters` 是 0 说明什么也没读出来，看 `issue` 和脚本。改好再测。

## 征得同意再启用

算子以用户的身份在本机运行，建图和试算都会用到它，必须先由用户同意：

1. 告诉用户它读什么文件、装什么包、运行什么命令，给出脚本路径，并展示提取结果。
2. 脚本：测试没问题、用户同意后，再运行 `deepontology operator trust 名称`。命令：**运行 `operator add` 之前就要问**，它添加的命令直接视为已同意，加好后再测试。
3. 用户说“同意建图”不等于同意运行算子，两件事分开问。
4. 工作区里本来就有、不是你写的算子，先读代码，把它做什么告诉用户。不要替用户 `trust`。

然后先试算；用户同意花费后，再更新图谱：

```bash
deepontology build --dry-run --json
deepontology build --yes
```

## 改动和排查

| 情况 | 怎么办 |
| --- | --- |
| `build` 退出码 4，提示还没有同意运行算子 | 代码是新的或改过。给用户看改动，同意后再 `operator trust` |
| 有几份文件没读出来 | 看 `.deepontology/report.md` 的“解析问题”，用 `operator test` 重现。改好后再建图会自动重试 |
| 匹配不到文件 | `match` 用 `.gitignore` 写法，路径相对工作区；用 `deepontology files "*.xmind" --json` 看 `operator` 一栏 |
| 想改内置格式的读法 | 写更窄的 `match`，如 `"合同/*.docx"`。算子优先于内置读法 |
| 几个算子匹配同一份文件 | 脚本优先于命令；脚本里文件名排后的优先，命令里写在后面的优先 |
| 不想要某个算子了 | 用户同意后，删掉脚本或配置里那一段，再重新建图 |
