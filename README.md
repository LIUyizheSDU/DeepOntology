<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/logo-dark.svg">
    <img src="docs/assets/logo.svg" alt="DeepOntology" width="400">
  </picture>
</p>

<p align="center"><b>Turn a folder of office files into a knowledge map your agent can query.</b><br>
Rules, definitions, metrics and tables, each linked to the exact sentence it came from.</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-1d4e7a" alt="MIT license"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-1d4e7a" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/MCP-4%20read--only%20tools-b7791f" alt="MCP server with 4 read-only tools">
  <img src="https://img.shields.io/badge/GPU-not%20needed-b7791f" alt="No GPU needed">
</p>

<p align="center">English · <a href="README.zh-CN.md">简体中文</a></p>

<p align="center"><img src="docs/assets/demo.gif" alt="Asking the demo map for a task: matching nodes and files light up, the text for the agent appears on the right" width="900"></p>

An agent that starts in an unfamiliar folder spends its first steps listing directories and opening files, and it cannot tell which of two policies is the current one. DeepOntology reads the folder once and writes down what is in it. The agent then asks the map and opens only the files that matter.

## Results

Same agent, same files, same tasks, same judge. The only difference is whether the agent can query the map.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/results-en-dark.svg">
    <img src="docs/assets/results-en.svg" alt="Pass rate 56.0% to 59.8%, tokens per task 3.12M to 2.76M, time per task 1053 s to 865 s" width="900">
  </picture>
</p>

| 79 tasks × 2 runs per group | Files only | Files + map | Change | 95% interval |
| --- | ---: | ---: | ---: | ---: |
| Pass rate (share of rubric items met) | 56.0% | **59.8%** | +3.8 points | −0.3 … +7.8 |
| Tokens per task | 3.12 M | **2.76 M** | −11.5% | −21.6 … −0.6 |
| Time per task | 1,053 s | **865 s** | −17.8% | −25.7 … −9.6 |
| Model requests per task | 41.9 | **36.7** | −12.2% | −19.3 … −4.9 |
| Sessions that hit the time limit | 50 of 158 | **31 of 158** | | |

<details>
<summary><b>Experiment setup</b></summary>

| | |
| --- | --- |
| Benchmark | [Workspace-Bench](https://github.com/OpenDataBox/Workspace-Bench), Chinese tasks for the operations manager: 79 tasks on one shared workspace, official task texts, runner and rubric judge |
| Workspace | 2,544 files, of which 1,244 distinct ones went into the map. Both groups get the complete original workspace |
| Map | 5,730 nodes and 16,345 statements, built without looking at tasks or rubrics; `bge-small-zh` vectors |
| Map group gets in addition | the MCP server and a short hint in the prompt that it exists |
| Agent | Claude Code 2.1.107 in the official container, 2 CPUs, 8 GB, at most 2,000 s per task |
| Model | `deepseek-v4.1-flash-1214` for answering and for judging |
| Runs | 2 per task and group, 316 sessions, both groups interleaved |
| Statistics | paired by task, bootstrap over tasks; tokens include cached input |

Scores, tokens and times of every session are in [`bench/results`](bench/results). `uv run python bench/stats.py --from bench/results/n2.json` reproduces the table, and [`bench/README.md`](bench/README.md) explains how to run it again.

</details>

**What these numbers do not show**

- The pass rate interval includes zero, so the gain may be chance. The time saving is the most reliable result.
- The model service slowed down during the run. When that happened, both sessions of a pair were repeated (44 pairs). This rule looks only at waiting times, but it was added midway, and it matters: with the first results of the 33 pairs that had them, the gain in pass rate is +0.8 points (−3.9 … +5.6), tokens −9.0% (−19.2 … +1.4) and time −15.2% (−23.0 … −7.1).
- This is the second round, on tasks we had already used to improve the tool. In the first round the map group scored +3.6 points but used 7.5% **more** tokens.
- The files-only group used 18% more tokens than in the first round. Compared with both of its rounds together, the token saving is about 4%.
- Building this map took about 49 M tokens. At the measured saving of 0.36 M per task, that pays back in tokens after roughly 137 tasks. The map suits folders that are used again and again.
- One workspace, one model, and the same model answers and judges. The scores cannot be compared with the official leaderboard.

## Quick start

You need Python 3.11+ and [uv](https://docs.astral.sh/uv/). The package is not on PyPI yet, so install it from a clone of this repository:

```bash
uv tool install './DeepOntology[vector]'   # run next to the cloned folder
deepontology demo                          # a finished example, no API key needed
```

Then map your own folder:

```bash
cd /path/to/your/workspace
deepontology init                  # asks for an OpenAI-compatible endpoint and key, writes .deepontology/
deepontology build --dry-run       # estimates the cost without calling the model
deepontology build                 # shows an estimate and asks before it spends tokens
deepontology install claude-code   # or cursor, vscode, gemini, codex
```

Everything stays in `.deepontology/`, your files are never changed, and running `build` again only processes what changed.

> [!IMPORTANT]
> `build` sends file contents to the model endpoint you configure. `build --no-model` works on your machine only (it downloads the embedding model once) and gives you full-text and semantic search without the knowledge graph.

### Let your agent do it

```bash
deepontology install skill --user   # Claude Code; add --to agents for Codex and others
```

With the skill installed, tell your agent something like "build a map of this folder, keep the HR files private, I mostly care about approval limits". It writes the settings, reports the expected cost and starts once you agree. You type the key yourself with `deepontology auth set` in your own terminal, so it never enters the conversation.

## Shape the map

```bash
deepontology config add guide.focus "approval limits"               # read these subjects more closely
deepontology config set guide.terms.GMV "includes refunds"          # what a word means in your company
deepontology rule add "regulations/**" --read full                  # read every passage
deepontology rule add "orders/*.xlsx" --note "amounts in 10,000 CNY"   # facts the file does not state
deepontology rule add "hr/**" --no-send                             # never send these to the model during a build
deepontology files                                                  # how each file is treated, and why
```

Changing a wish repeats only the work it concerns. Wishes decide what is read and how it is understood; they do not loosen the checks, so every statement still needs a quotation from a file. [Details](docs/customize.md)

## What the agent sees

Real output for the bundled demo, a fictional lighting company with 25 files. The policy still says five working days for the paperwork of an emergency purchase, but a meeting changed that:

```console
$ deepontology search "紧急采购 补单 期限"          # emergency purchase, paperwork, deadline
1. 紧急采购（n_18ea9abc8c）
   - 规则：紧急采购补单期限由 5 个工作日缩短为 3 个工作日。｜条件：从 2025 年 7 月 1 日起｜来源 2025-06-18_运营例会纪要.md
   - 注意：补单期限缩短为 3 个工作日的调整在制度下次修订时写入，目前尚未写入制度。｜来源 2025-06-18_运营例会纪要.md
   - 规则：产线停工或安全事故所需物资可以先采购后补单，应在 5 个工作日内补齐请购单和审批。｜来源 《采购管理办法（2025 版）》
```

| | Opening the obvious file | Asking the map |
| --- | --- | --- |
| Finds | the current policy: 5 working days | the policy **and** the meeting minutes |
| Answer | 5 days, outdated since 1 July 2025 | 3 days since 1 July 2025, with both sources |

<sub>Output shortened: segment IDs and further hits are left out.</sub>

## How it works

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/how-en-dark.svg">
    <img src="docs/assets/how-en.svg" alt="Your files are built into one SQLite file, which your agent queries through MCP or the command line" width="900">
  </picture>
</p>

- **Every statement is traceable.** It carries the quoted sentence, and quotes that do not appear in the file are thrown away. A second pass checks that the quote supports the statement.
- **Conflicts are shown.** If two documents give different limits, the agent gets both with their sources.
- **It reads office files directly.** Word, Excel, PowerPoint, PDF, scans, CSV and Markdown. Large tables are queried with SQL.
- **Plain files, no services.** SQLite with full-text search and optional local embeddings on the CPU.

## For agents

Four read-only MCP tools, each with the same command on the command line:

| Tool | Command | Purpose |
| --- | --- | --- |
| `overview` | `deepontology overview "the whole task"` | Folders, files, cautions and nodes for a task |
| `search` | `deepontology search "approval limit"` | One specific question |
| `get_node` | `deepontology get ID` | All rules, columns, relations and sources of a node |
| `read` | `deepontology read FILE --sql "SELECT ..."` | Text of a file or a query on a table |

Agents that work in a shell need no MCP: the skill from `deepontology install skill` teaches them to query, build and maintain a map. Most commands take `--json`, and [exit codes](docs/cli.md) tell an agent what to do next, for example 4 when a person has to approve the cost.

## For people

`deepontology ui` opens the map in the browser. Type a task to see exactly what an agent would receive. If the map is wrong, fix it there (rename, merge, remove, mark a statement as wrong) or with `deepontology fix`; the next build applies it.

## Good to know

- Tool output, prompts and the browser view are in **Chinese** today, and we have only tested with Chinese workspaces.
- Cost grows with the amount of text. `build --max-tokens N` stops before an estimate above N. In three full builds the total was 40 to 48 times the text chosen for close reading; small folders cost relatively more. The 25-file demo took about 0.5 M tokens.
- The map contains text from your files. `.deepontology/` ignores itself in git; think before you share it or an exported page.
- Audio and video are not transcribed.

## Documentation

[Command line](docs/cli.md) · [Shaping the map](docs/customize.md) · [MCP tools](docs/mcp.md) · [How the build works](docs/build.md) · [Search](docs/search.md) · [Design](docs/design.md) · [Data model](docs/model.md) · [Development](docs/development.md) · [Full report](docs/report.html) (all in Chinese)

## License

[MIT](LICENSE). Notes on dependencies are in [THIRD_PARTY.md](THIRD_PARTY.md).
