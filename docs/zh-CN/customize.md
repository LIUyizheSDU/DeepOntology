# 按自己的要求建图

[English](../customize.md) · **简体中文**

建图要求和文件规则写在 `.deepontology/config.toml` 里，修正写在 `.deepontology/corrections.json` 里。可以直接编辑，也可以用命令修改。

| 想做的事 | 写在哪里 | 命令 |
| --- | --- | --- |
| 说明关注什么、解释内部用语 | `[guide]` | `deepontology config` |
| 指定某些文件怎么处理 | `[[files]]` | `deepontology rule` |
| 改正建好的图谱 | `corrections.json` | `deepontology fix`，或在网页上修改 |

改完重新运行 `deepontology build` 才生效。先用 `build --dry-run` 可以看到会重做多少。

## 建图要求

```toml
[guide]
about = "灯具公司的运营部，负责采购、仓储和客服"
focus = ["审批权限和金额门槛", "指标口径"]
skip = ["活动宣传文案"]

[guide.terms]
"GMV" = "含退款，不含运费"
```

| 选项 | 作用 | 改动后重做什么 |
| --- | --- | --- |
| `about` | 用于划分业务域、选核心实体、写新文件的资料卡 | 不会自动重做。要重新划分业务域，加 `--refresh-skeleton` |
| `focus` | 优先细读相关段落，并提醒模型抽取所有相关内容 | 相关段落 |
| `skip` | 只讲这些内容的段落不抽取 | 相关段落 |
| `terms` | 内部用语的含义，抽取和解释表格时告诉模型 | 出现这个词的段落和表格 |

**“相关段落”怎么定。** 每条要求做一次全文检索，取前 40 段，再排除包含的关键词不足一半的段落。所以要写业务上的具体说法，不要写“重要内容”。`focus` 里的要求一段都没匹配到时，报告里会写明。

**建图要求的作用范围。** 要求只影响读哪些、怎么理解名称和单位。程序核对引句和数字时，以及在核验阶段（P8），都不参考这些要求，结论仍然必须有原文依据。所以不能靠要求加进原文没有的规定，也不会因此放松标准。如果模型给出的结论只是重复用户说明，程序就会丢弃这条结论，免得看起来像是文件里写的。

**为什么不能直接替换提示词。** 后面的程序依赖提示词规定的输出，改坏了很难看出来；提示词一变，对应步骤的全部缓存也会失效。需要时可以改源码里的 `build/prompts/`。

## 文件规则

```toml
[[files]]
match = "法规/**"
read = "full"
type = "policy"
note = "国家标准，必须遵守"

[[files]]
match = "订单/*.xlsx"
note = "一行是一个订单，金额单位是万元"

[[files]]
match = ["人事/**", "薪资*.xlsx"]
send = false
```

```bash
deepontology rule add "法规/**" --read full --type policy --note "国家标准，必须遵守"
deepontology rule add "人事/**" "薪资*.xlsx" --no-send
deepontology rule list
```

| 选项 | 取值 | 说明 |
| --- | --- | --- |
| `match` | `.gitignore` 写法 | 一个或几个；不支持 `!` 开头的反向匹配 |
| `read` | `auto` | 由程序判断，默认 |
| | `full` | 全部细读，不受单个文件的上限限制；外部资料、代码和成套文件的每一份也读。总预算仍然有效 |
| | `search` | 不细读，能搜到，仍有资料卡 |
| | `ignore` | 不参与建图 |
| `type` | `policy`、`template`、`record`、`report`、`minutes`、`example`、`draft`、`code`、`data`、`other` | 代替模型对文件类型的判断 |
| `authority` | `official`、`draft`、`personal`、`external`、`unknown` | 代替模型对效力的判断 |
| `note` | 文字 | 文件里没写的事实。会告诉模型，也作为“用户说明”显示在文件的简介里。只重做这些文件 |
| `send` | `true`、`false` | `false` 表示建图时不把内容和文件名发给模型 |

- 一份文件可以匹配几条规则。同一选项以后面的为准，没写的选项不影响前面的；`note` 会合并。
- 内容相同的副本和已确认的旧版本，写了 `full` 也不重复读。
- 不细读的文件里的内容不会进入图谱，之前抽取过的会在下次建图时去掉；缓存还在，改回来不用重新付费。

### `send = false` 的范围

- 这些文件在本地解析，能用 `search` 和 `read` 查到，但不参与任何模型步骤，也不和其他文件比较版本。
- 内容完全相同的副本，只要有一份写了不发送，就都不发送。**内容相近、放在别处的文件不会自动受保护。**
- 这条规则只在建图时生效。agent 之后读到这些文件时，内容会进入 agent 自己的模型。不想让 agent 看到的，用 `read = "ignore"`；agent 能直接访问文件夹时，还要把文件移走。
- 建图后再设置这条规则，无法撤回已发送的内容。

## 读取更多格式

内置不支持的格式，或想换一种方式读的文件，可以写一个算子：一条转换命令，或一小段 Python。见 [operators.md](operators.md)。

## 看效果

```bash
deepontology files                 # 每份文件是细读、只供搜索还是没参与，为什么
deepontology files 法规 --all
deepontology files --only search --json
```

## 图谱的语言

```toml
language = "zh"   # 或 "en"；不写时按文件内容判断
```

用 `deepontology init --lang zh` 或 `deepontology config set language zh` 设置。它决定建图用哪套提示词、简介和提醒用什么语言写、agent 收到什么语言。引用的原文始终保持原样。建图之后再改，下次建图会全部重读。

## 其他设置

```bash
deepontology config list                                   # 全部选项，含默认值
deepontology config set limits.extract_tokens 500000       # 细读的原文上限，费用主要由它决定
deepontology config add scan.ignore "归档/" "*.bak.docx"
deepontology config unset limits.extract_tokens            # 恢复默认
```

修改时保留文件里的注释；配置无效时不会写入。模型、按任务调整等其他选项见 [examples/build.zh-CN.toml](../../examples/build.zh-CN.toml)。
