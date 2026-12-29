# Security

**English** · [简体中文](docs/zh-CN/security.md)

## Reporting a problem

Please do not open a public issue. Use **Report a vulnerability** on the Security tab of this repository. Say which version or commit you used, what happens, and how to reproduce it with made-up files. Do not attach real company documents.

Only the latest commit on `main` receives fixes.

## What leaves your machine

| Action | What is sent |
| --- | --- |
| `build` | Contents of the files, to the model endpoint you configured. Files under a `--no-send` rule are left out |
| `build --no-model` | No file contents. The embedding model may be downloaded once |
| `doctor` | One very small test request to the endpoint; `--offline` sends nothing |
| `overview`, `search`, `get`, `read`, `ui` | The tools send nothing. An agent that calls them passes the results to its own model |

A `--no-send` rule applies to builds. It does not stop an agent with access to the folder from opening the file itself.

## Things to keep in mind

- `.deepontology/map.sqlite` contains text from your files. Treat it, and pages exported from it, like the files themselves.
- Keys live in `~/.config/deepontology/credentials.json`, readable only by you, and never in the workspace.
- The MCP tools are read-only. SQL runs on a temporary copy of the tables, never on your files.
- Operators are code that runs on your computer with your permissions. A build runs none that you have not approved, and asks again after a change. Queries never run them. See [operators.md](docs/operators.md).
- `ui` listens on this machine only, unless you change `--host`. It has no login, so do not expose it to a network.
- Text in your files reaches the agent. A document from an untrusted source can contain instructions aimed at it.

## 中文摘要

发现安全问题请用仓库 Security 页的 **Report a vulnerability** 私下报告，不要开公开 issue，也不要附真实的公司文件。`build` 会把文件内容发给你配置的模型服务；查询命令不联网，但 agent 会把结果交给它自己的模型。`.deepontology/` 里有文件原文，请按原文件的密级对待。
