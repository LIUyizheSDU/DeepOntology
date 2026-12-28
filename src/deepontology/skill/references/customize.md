# 按用户的要求定制

改完以后都要重新建图才生效。先用 `deepontology build --dry-run --json` 看会重做多少；只重做受影响的部分。

## 说明关注什么

```bash
deepontology config set guide.about "灯具公司的运营部，负责采购、仓储和客服"
deepontology config add guide.focus "审批权限和金额门槛" "指标口径"
deepontology config add guide.skip "活动宣传文案"
deepontology config set guide.terms.GMV "含退款，不含运费"
deepontology config list --json
```

| 选项 | 作用 | 改动后重做什么 |
| --- | --- | --- |
| `guide.about` | 影响业务域划分和新文件的资料卡 | 不会自动重做。要重新划分业务域，请加 `--refresh-skeleton` |
| `guide.focus` | 优先细读相关段落，并提醒模型完整提取相关信息 | 相关段落 |
| `guide.skip` | 只讲这些的段落不抽取 | 相关段落 |
| `guide.terms` | 内部用语的含义，图谱按它理解 | 出现这个词的段落和表格 |

- `focus` 按文字匹配段落，写业务上的具体说法（“审批权限”），不要写“重要内容”。没找到相关段落的会写在 `.deepontology/report.md` 里。
- 要省钱时，把文件设为只供搜索比写 `skip` 更有效。
- 要求只影响读什么、怎么理解。图谱里的结论仍然必须有原文依据，不能靠要求加进原文没有的规定。

## 指定某些文件怎么处理

```bash
deepontology rule add "法规/**" --read full --type policy --note "国家标准，必须遵守"
deepontology rule add "订单/*.xlsx" --note "一行是一个订单，金额单位是万元"
deepontology rule add "归档/**" --read search
deepontology rule add "人事/**" --no-send
deepontology rule list --json
deepontology rule remove 2
```

匹配写法同 `.gitignore`。一份文件可以匹配多条规则，同一选项以后面的为准，说明会合并。添加后会显示匹配了多少份，是 0 时检查写法。

| 选项 | 含义 |
| --- | --- |
| `--read full` | 全部细读，不受单个文件的上限限制，被当作外部资料的也读 |
| `--read search` | 不细读，能搜到，仍有一句话说明 |
| `--read ignore` | 完全不参与，搜不到 |
| `--read auto` | 恢复由程序判断，可为适用范围较广的规则指定例外 |
| `--type`、`--authority` | 代替模型对文件类型和效力的判断 |
| `--note` | 文件里没写的事实。会告诉模型，也作为“用户说明”显示在文件简介里 |
| `--no-send` | 建图时不发给模型，只在本地建全文索引 |

`--no-send` 要跟用户说清楚：

- 内容相同的副本也不会发送；但**内容相近、放在别处的文件不会自动受保护**，要另写规则。
- 它只管建图。以后 agent 用 `search` 或 `read` 看到这些文件时，内容会进入 agent 自己的模型。完全不能让 agent 看到的，用 `--read ignore`，并把文件移出工作区。
- 建图之后才设置的，之前已经发送过了，不能撤回。

设置之后，用 `deepontology files --json` 看这些文件的 `treatment` 是不是 `private`，不要用 `search` 或 `read` 去试，那样会把内容带进你自己的模型。

## 看每份文件是怎么处理的

```bash
deepontology files --json
deepontology files 法规 --all
deepontology files --only search
```

`treatment` 是 `read`（细读，`why` 说明细读比例和其余部分未细读的原因）、`search`、`private`、`copy`、`unreadable`、`new` 或 `ignored`。用户问“为什么图谱里没有某份文件的内容”时，先看这里。
