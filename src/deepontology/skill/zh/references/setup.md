# 第一次建图

## 1 弄清楚要什么

先确认是哪个文件夹。下面几点能从对话或文件夹里看出来的就不要再问，其余一次问完：

- 这是谁的工作区，做什么业务？
- 最常要查的是哪类内容？（例如审批权限、指标口径）
- 有没有不能发给外部模型的文件？
- 用哪个模型服务？需要接口地址和模型名称，必须兼容 OpenAI 接口。

## 2 生成配置

```bash
deepontology init 工作区路径 --base-url https://api.deepseek.com --model deepseek-flash --vision --about "灯具公司的运营部" --focus "审批权限和金额门槛" --focus "指标口径"
```

- `--vision` 只在模型能读图片时写。没有它，扫描件和图片不会被识别。
- `--api-key-env` 是密钥的名称，默认 `DEEPSEEK_API_KEY`。
- `--lang zh` 或 `--lang en` 指定图谱用哪种语言，默认按文件内容判断。
- 已有配置时会拒绝覆盖。改用 `deepontology config set`，不要轻易加 `--force`。

## 3 请用户保存密钥

```bash
deepontology auth list --json
```

如果所需密钥的 `source` 为空，请用户**在自己的终端里**运行以下命令。输入的密钥不会显示：

```bash
deepontology auth set DEEPSEEK_API_KEY
```

用户说密钥已经在某个文件里时，可以运行 `deepontology auth set DEEPSEEK_API_KEY --from-file 文件路径`，它不会显示内容。

然后检查连接，会发一个很小的请求：

```bash
deepontology doctor --json
```

## 4 设置文件规则

不能外发的文件、特别重要的文件和没用的文件，现在就指定，见 [customize.md](customize.md)。不能外发的文件一定要在建图之前设置好。

## 5 试算，请用户决定

```bash
deepontology -C 工作区路径 build --dry-run --json
```

不调用模型；工作区里有算子时会运行它们，需要先征得同意。告诉用户：

- `files`、`not_sent`、`excluded`：多少份参与，多少份不发送，排除了哪些；
- `unsupported`：哪些格式读不了，各有多少份。其中有业务内容时，问用户要不要写算子，见 [operators.md](operators.md)；
- `organize_tokens`：第一阶段整理文件最多用多少 token；
- `read_tokens`：细读预计用多少。第一次建图时为空，因为整理完才知道，这时说明全程上限是 `most_tokens`；
- 数字是粗略估算，可能相差几成。单价请用户自己核对，不要猜。

花费太高时：用规则把次要的文件夹设为只供搜索，或调低 `limits.extract_tokens`（细读的原文上限），再试算一次。

## 6 建图

用户同意后在后台运行，不占用终端：

```bash
deepontology -C 工作区路径 build --detach --max-tokens 5000000 --json
```

- `--max-tokens N`：细读之前再估算一次，超过 N 就停下。N 用用户同意的数。它比较的是估算值，不是硬上限。
- `--yes`：不设上限，用户明确说可以时才用。

```bash
deepontology -C 工作区路径 status --json
```

看 `build`：`state` 为 `running` 时有 `step`、`done`、`total` 和 `tokens`。大工作区可能要几个小时，不必频繁查看，可以先去做别的事。

| `build.state` | 怎么办 |
| --- | --- |
| `done` | 完成 |
| `needs_approval` | 估算超过了上限，看 `message`，请用户决定后重新运行，会接着做 |
| `failed` | 看 `message` 和 `.deepontology/build.log`，见 [maintain.md](maintain.md) |
| `stopped` | 被中断，重新运行同一条命令会接着做，已完成的不重复付费 |

## 7 看结果，接入客户端

```bash
deepontology -C 工作区路径 files --json
deepontology -C 工作区路径 overview "用户的一个真实任务"
deepontology -C 工作区路径 install claude-code
```

- 用一两个真实任务试一下，重要文件没出现时，用规则把它们设为细读再更新。
- `deepontology conflicts` 列出互相矛盾的说法时，拿给用户看，见 [maintain.md](maintain.md)。
- `install` 支持 `claude-code`、`cursor`、`vscode`、`gemini`、`codex`，会写入工作区里对应的配置文件，保留已有内容。客户端要重新启动才会读到。
- `deepontology ui` 在浏览器里查看，请用户自己运行。
