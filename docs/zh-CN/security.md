# 安全

[English](../../SECURITY.md) · **简体中文**

## 报告安全问题

请在本仓库的 Security 页用 **Report a vulnerability** 私下报告，不要开公开 issue。请写明所用的版本或提交、遇到的情况，以及如何用虚构文件复现。不要附真实的公司文件。

安全问题只在 `main` 分支的最新提交上修复。

## 哪些内容会发到本机以外

| 操作 | 发送的内容 |
| --- | --- |
| `build` | 把文件内容发给你配置的模型服务，跳过匹配 `--no-send` 规则的文件 |
| `build --no-model` | 不发送文件内容。可能会下载一次向量模型 |
| `doctor` | 向模型服务发一个很小的测试请求，加 `--offline` 就不发 |
| `overview`、`search`、`get`、`read`、`ui` | 不发送任何内容。调用这些命令的 agent 会把结果交给它自己的模型 |

`--no-send` 规则只管建图。能访问文件夹的 agent 仍然可以自己打开文件。

## 注意事项

- `.deepontology/map.sqlite` 里有文件原文。图谱和从中导出的页面都要按原文件的密级对待。
- 密钥存在 `~/.config/deepontology/credentials.json`，只有本人能读，绝不写进工作区。
- MCP 工具只读。SQL 在表格的临时副本上运行，绝不直接在原文件上执行。
- 算子是会在本机运行的代码，权限和你本人一样。没有经你同意的算子不会在建图时运行，改动后要重新同意；查询时不运行算子。见 [operators.md](operators.md)。
- `ui` 默认只监听本机，除非你改了 `--host`。它没有登录验证，请勿开放到网络上。
- agent 会读到文件里的文字。来源不可信的文档可能夹带给 agent 的指令。

## 中文摘要

发现安全问题请用仓库 Security 页的 **Report a vulnerability** 私下报告，不要开公开 issue，也不要附真实的公司文件。`build` 会把文件内容发给你配置的模型服务；查询命令不联网，但 agent 会把结果交给它自己的模型。`.deepontology/` 里有文件原文，请按原文件的密级对待。
