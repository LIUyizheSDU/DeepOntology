<h1 align="center">DeepOntology</h1>

<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/logo-dark.svg"><img src="docs/assets/logo.svg" alt="DeepOntology logo: a blue diamond with four nodes floats above an amber one, tied to it by dashed lines, with the name beside them" width="480"></picture></p>

<p align="center"><b>A knowledge map of your files, so your AI agent finds the right answer and shows where it came from.</b></p>

<p align="center"><img src="docs/assets/hero-en.webp" alt="Your files, one map, answers with sources. Pages on a desk send their key sentences to a map. There the old rule of 5 working days is crossed out and the new one of 3 working days is lit, and a dashed line runs from the meeting minutes through the map to the agent, which answers 3 working days and names the minutes." width="100%"></p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-1f5fd0?style=flat-square" alt="MIT license"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-1f5fd0?style=flat-square" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/MCP-server-1f5fd0?style=flat-square" alt="MCP server">
  <img src="https://img.shields.io/badge/storage-one%20SQLite%20file-1f5fd0?style=flat-square" alt="Stored in one SQLite file">
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#what-you-get">Features</a> ·
  <a href="#results">Results</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#for-agents">For agents</a> ·
  <a href="docs/README.md">Docs</a> ·
  <b>English</b> · <a href="README.zh-CN.md">简体中文</a>
</p>

DeepOntology builds a knowledge map from a folder of office documents. It stores the rules, definitions, metrics and table descriptions in a single SQLite file, with a link to the source of each entry. Claude Code, Cursor, Codex and other agents query the map first via MCP or the command line, then open only the files they need. A model builds the map, and queries run locally.

Try it on the bundled example, without an API key ([uv](https://docs.astral.sh/uv/) required):

```bash
git clone https://github.com/LIUyizheSDU/DeepOntology.git
uv tool install './DeepOntology[vector]'
deepontology demo
```

## An example

In the bundled example, the purchasing policy allows five working days to file the paperwork for an emergency purchase. The deadline was later cut to three working days, but only the meeting minutes reflect the change. An agent that opens just the policy gives the old answer. This is what DeepOntology returns:

<p align="center"><img src="docs/assets/terminal-en.svg" alt="deepontology search returns the new deadline of 3 working days from 1 July 2025, a note that the policy will include it at its next revision, and the old deadline of 5 working days, each with its source" width="100%"></p>

**Watch the 40-second walkthrough:**

https://github.com/user-attachments/assets/842270ae-4361-4552-9fca-56eaa94ce0b5

## What you get

<table>
<tr>
<td width="50%" valign="top">
<img src="docs/assets/conflict-en.svg" alt="A policy says 5 working days, a later meeting says 3 working days" width="100%">
<h4>Conflicting rules, side by side</h4>
<p>When two documents give different limits, the agent gets both with their sources, and which one to use until you decide.</p>
</td>
<td width="50%" valign="top">
<img src="docs/assets/quote-en.svg" alt="A statement connected to the highlighted sentence it came from" width="100%">
<h4>Every statement has a source</h4>
<p>Each rule or definition includes the exact sentence it came from. DeepOntology locates the quote in the file, then checks that it supports the statement. Column descriptions point to the source table.</p>
</td>
</tr>
<tr>
<td width="50%" valign="top">
<img src="docs/assets/sql-en.svg" alt="Two CSV files joined into one result" width="100%">
<h4>SQL across files</h4>
<p>Join tables from several files in one query, and see the formulas behind a spreadsheet.</p>
</td>
<td width="50%" valign="top">
<img src="docs/assets/versions-en.svg" alt="Three policies marked as replaced, in force and same text" width="100%">
<h4>Old and current versions</h4>
<p>DeepOntology labels past and current versions, copies and files in a monthly series, so the agent knows which policy applies.</p>
</td>
</tr>
<tr>
<td width="50%" valign="top">
<img src="docs/assets/rules-en.svg" alt="File patterns with instructions, one of them not sent to the model" width="100%">
<h4>Custom build rules</h4>
<p>Say what matters, what a word means in your company, and which files must not go to the model during a build.</p>
</td>
<td width="50%" valign="top">
<img src="docs/assets/file-en.svg" alt="Office files of six kinds flow into one SQLite file" width="100%">
<h4>One local file</h4>
<p>DeepOntology accepts Word, Excel, PowerPoint, PDF, CSV, JSON and Markdown files as well as scans. It stores the map in one SQLite file. Search runs on the CPU.</p>
</td>
</tr>
</table>

## Quick start

After the [installation above](#deepontology), map your own folder:

```bash
cd /path/to/your/workspace
deepontology init                  # asks for an OpenAI-compatible endpoint and key, writes .deepontology/
deepontology build --dry-run       # estimates the cost without calling the model
deepontology build                 # shows an estimate and asks before it spends tokens
deepontology install claude-code   # or cursor, vscode, gemini, codex
```

The map and the build records are kept in `.deepontology/`, and your documents are left as they are. Running `build` again only processes what changed.

> [!NOTE]
> `build` sends file contents to the model endpoint you configure. Folders marked with `--no-send` are not sent during the build, and `build --no-model` indexes everything on your own machine for full-text and semantic search. When you ask a question later, your agent can open whatever files you let it read.

### Let your agent do it

```bash
deepontology install skill --user   # Claude Code; add --to agents for Codex and others
```

With the skill installed, tell your agent something like "Map this folder. Focus on approval limits and keep HR files out of model requests during the build." It writes the settings, reports the expected cost and starts once you agree. You type the key yourself with `deepontology auth set` in your own terminal, so it never enters the conversation.

## Results

Both groups used the same agent and files for the same 79 office tasks from [Workspace-Bench](https://github.com/OpenDataBox/Workspace-Bench). Only one group could query DeepOntology. To calculate *rubric items met*, we scored each answer by the percentage of items it satisfied in the official rubric, then averaged those percentages across tasks.

<p align="center"><img src="docs/assets/results-en.svg" alt="Time per task from 1,053 s to 865 s, −17.8%. Tokens per task from 3.12 M to 2.76 M, −11.5%. Rubric items met from 56.0% to 59.8%, +3.8 points." width="100%"></p>

| 79 tasks × 2 runs | Files only | With DeepOntology | Change |
| --- | ---: | ---: | ---: |
| Time per task | 1,053 s | **865 s** | −17.8% |
| Tokens per task | 3.12 M | **2.76 M** | −11.5% |
| Model requests per task | 41.9 | **36.7** | −12.2% |
| Rubric items met | 56.0% | **59.8%** | +3.8 points |

### Reproduce it

```bash
python3 bench/reproduce.py
```

This recomputes the table from the 316 recorded sessions in a few seconds and compares it with the numbers in this README, the chart and the video. It needs Python 3.11+ and no key.

To rerun the full experiment, you'll need Docker and your own key. The script downloads the data, builds the map, runs both groups and grades the answers.

```bash
export BENCH_API_KEY=...
uv sync --extra vector --group bench
uv run python bench/reproduce.py --full --tasks 160 --reps 1   # one task, 2 sessions
uv run python bench/reproduce.py --full                        # 79 tasks, 316 sessions
```

Building the map on the first full run costs about 49 M tokens. To reuse an existing map, pass `--map FILE`. The script shows the estimated cost and asks for approval before starting. If interrupted, rerun the same command to resume.

<details>
<summary><b>Experiment setup</b></summary>

| | |
| --- | --- |
| Tasks | Workspace-Bench tasks in Chinese for the operations manager role, all sharing one workspace. We used the official task descriptions, runner and rubric-based grader |
| Files | Both groups get the complete original workspace |
| With DeepOntology | This group had access to the MCP server and a brief hint in the prompt about the map. We built the map once in advance without seeing the tasks or rubrics. Per-task figures exclude that build |
| Agent | Claude Code 2.1.107 in the official container, 2 CPUs, 8 GB, at most 2,000 s per task |
| Model | `deepseek-v4.1-flash-1214` for answering and for judging |
| Runs | 2 per task and group, 316 sessions, both groups interleaved |

The recorded sessions are in [`bench/results`](bench/results). For the method and options, see [`bench/README.md`](bench/README.md).

</details>

## How it works

<p align="center"><img src="docs/assets/how-en.svg" alt="Build once: survey, choose, extract, check, compile. Ask many times: overview, search, get_node, read." width="100%"></p>

1. **Survey.** Parse every file, group copies, versions and series, and write a short summary card for each file.
2. **Choose.** Pick the passages worth close reading, within your budget and requirements.
3. **Extract.** Collect rules, definitions and metrics with their quotes, and describe each table column.
4. **Check.** Check quotes and numbers against the source, discard entries that fail verification and record contradictions. An agent goes back to the files to make sure that both sides speak of the same matter.
5. **Compile.** Write the nodes, relations, full-text index and vector index to `map.sqlite`.

After an edit, only the affected parts run again. The [build guide](docs/build.md) describes every step.

## For agents

Four read-only MCP tools, each with a matching command:

| Tool | Command | Purpose |
| --- | --- | --- |
| `overview` | `deepontology overview "the whole task"` | Folders, files, cautions and nodes for a task |
| `search` | `deepontology search "approval limit"` | One specific question, best statements first |
| `get_node` | `deepontology get ID` | All rules, columns, relations and sources of a node |
| `read` | `deepontology read FILE --sql "SELECT ..."` | A file, a folder listing, or a query on one or more tables |

This query joins two files from the bundled example. Run `deepontology demo --no-ui` to see where the example is, and go to that folder first.

```console
$ deepontology read "purchasing/[cs]*.csv" --sql "SELECT t2.name, t2.status, COUNT(*) AS contracts,
    SUM(t1.amount) AS total FROM t1 JOIN t2 USING (supplier_id) GROUP BY 1 ORDER BY 4 DESC LIMIT 3"
| name             | status   | contracts | total  |
| ---------------- | -------- | --------- | ------ |
| Ruian Testing    | approved | 6         | 451600 |
| Qingmu Logistics | approved | 6         | 193200 |
| Mingche Optics   | approved | 4         | 181800 |
t1 = purchasing/contracts.csv
t2 = purchasing/suppliers.csv
```

Agents that work in a shell need no MCP: the skill from `deepontology install skill` teaches them to query, build and maintain a map. Most commands take `--json`, and [exit codes](docs/cli.md) tell an agent what to do next, with code 4 indicating that a person must approve the cost.

## In the browser

<p align="center"><img src="docs/assets/ui-en.webp" alt="The home page shows two files that disagree on the return period. A test query shows the text an agent receives. On the next page one click settles which file holds." width="100%"></p>

`deepontology ui` opens the map in a browser, so you can check and correct what your agents work with.

- **Settle contradictions.** Compare both sides and choose the one that holds. Until then agents still get every version. Where the files give a reason, such as a later date or an internal policy against reference material, one version is marked to use for now. Otherwise the agent chooses by the task and says which one it used, or asks you.
- **Test a query.** Enter what an agent might look up, and see the exact text it would receive.

You can also rename, merge or remove nodes and mark a statement as wrong, or do the same with `deepontology fix`. Changes take effect on the next build.

The interface, the map and the agent skill come in English and Chinese. DeepOntology picks the language of the map from your files.

## Shape the map

Specify which topics to focus on, how your organisation defines terms and which files to exclude from model requests during a build.

```bash
deepontology config add guide.focus "approval limits"               # read these subjects more closely
deepontology config set guide.terms.GMV "includes refunds"          # what a word means in your company
deepontology rule add "regulations/**" --read full                  # read every passage
deepontology rule add "orders/*.xlsx" --note "amounts in 10,000 CNY"   # facts the file does not state
deepontology rule add "hr/**" --no-send                             # not sent to the model during a build
deepontology files                                                  # how each file is treated, and why
```

When you change a setting, the next build repeats only the affected steps. [Details](docs/customize.md)

## Documentation

| Use it | Understand it | Work on it |
| --- | --- | --- |
| [Command line](docs/cli.md) | [How the build works](docs/build.md) | [Development](docs/development.md) |
| [Shaping the map](docs/customize.md) | [Search](docs/search.md) | [Contributing](CONTRIBUTING.md) |
| [MCP tools](docs/mcp.md) | [Design](docs/design.md) and [data model](docs/model.md) | [Benchmark](bench/README.md) |
| [Changelog](CHANGELOG.md) | [Full report](docs/report.html) | [Security](SECURITY.md) |

Every document also exists [in Chinese](docs/zh-CN/README.md).

## License

[MIT](LICENSE). Notes on dependencies are in [THIRD_PARTY.md](THIRD_PARTY.md). To cite the project, see [CITATION.cff](CITATION.cff).
