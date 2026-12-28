<h1 align="center">DeepOntology</h1>

<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/logo-dark.svg"><img src="docs/assets/logo.svg" alt="DeepOntology logo: a blue diamond with four nodes floats above an amber one, tied to it by dashed lines, with the name beside them" width="480"></picture></p>

<p align="center"><b>A knowledge map of your files, so your AI agent finds the right answer and shows where it came from.</b></p>

<p align="center"><img src="docs/assets/hero-en.webp" alt="Files lie on a desk. A reading light marks the key sentence on each page, and the sentences rise to form a map above the desk, each still tied to its page. An AI agent asks when the paperwork for an emergency purchase is due, lands on the map, gets the old rule of 5 working days and the new rule of 3 working days with both pages, and answers 3 working days." width="100%"></p>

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

DeepOntology turns a folder of office files into one SQLite file of rules, definitions, metrics and table descriptions, each linked to its source. Claude Code, Cursor, Codex and other agents look things up there first, over MCP or the command line, and then open only the files that matter. A model builds the map; lookups run on your own machine.

Try it on the bundled example, without an API key ([uv](https://docs.astral.sh/uv/) required):

```bash
git clone https://github.com/LIUyizheSDU/DeepOntology.git
uv tool install './DeepOntology[vector]'
deepontology demo
```

## An example

In the bundled example, the purchasing policy allows five working days to file the paperwork for an emergency purchase. A later meeting cut that to three, and the change is only in the minutes. An agent that opens just the policy gives the old answer. This is what DeepOntology returns:

<p align="center"><img src="docs/assets/terminal-en.svg" alt="deepontology search returns the rule changed to 3 working days from 1 July 2025, the caution that the policy does not contain it yet, and the older rule of 5 working days, each with its source" width="100%"></p>

**Watch the 40-second walkthrough:**

<p align="center"><a href="docs/assets/film-en.mp4"><img src="docs/assets/film-en.jpg" alt="Play the 40-second video" width="80%"></a></p>

## What you get

<table>
<tr>
<td width="50%" valign="top">
<img src="docs/assets/conflict-en.svg" alt="A policy says 5 working days, a later meeting says 3 working days" width="100%">
<h4>Conflicting rules, side by side</h4>
<p>When two documents give different limits, the agent gets both, each with its source and date.</p>
</td>
<td width="50%" valign="top">
<img src="docs/assets/quote-en.svg" alt="A statement connected to the highlighted sentence it came from" width="100%">
<h4>Every statement has a source</h4>
<p>Rules and definitions quote the exact sentence. Each quote is looked up in the file, and a second pass checks that it supports the statement. Notes about columns point to their table.</p>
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
<p>Old and current editions, copies and monthly series are recognised and marked, so the agent knows which policy applies.</p>
</td>
</tr>
<tr>
<td width="50%" valign="top">
<img src="docs/assets/rules-en.svg" alt="File patterns with instructions, one of them not sent to the model" width="100%">
<h4>Built to your requirements</h4>
<p>Say what matters, what a word means in your company, and which files must not go to the model during a build.</p>
</td>
<td width="50%" valign="top">
<img src="docs/assets/file-en.svg" alt="Office files of six kinds flow into one SQLite file" width="100%">
<h4>One local file</h4>
<p>Word, Excel, PowerPoint, PDF, scans, CSV, JSON and Markdown go in, one SQLite file comes out. Search runs on the CPU.</p>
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

With the skill installed, tell your agent something like "build a map of this folder, don't send the HR files to the model while building, I mostly care about approval limits". It writes the settings, reports the expected cost and starts once you agree. You type the key yourself with `deepontology auth set` in your own terminal, so it never enters the conversation.

## Results

Same agent, same files, same 79 office tasks from [Workspace-Bench](https://github.com/OpenDataBox/Workspace-Bench). One group can also query DeepOntology. Each task is graded against its official rubric; *rubric items met* is the share of items an answer satisfies, averaged over the tasks.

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

To run the whole experiment yourself, from the download to the map, both groups and the grading, use Docker and your own key:

```bash
export BENCH_API_KEY=...
uv sync --extra vector --group bench
uv run python bench/reproduce.py --full --tasks 160 --reps 1   # one task, 2 sessions
uv run python bench/reproduce.py --full                        # 79 tasks, 316 sessions
```

The first full run also builds the map, which takes about 49 M tokens once; `--map FILE` uses a map you already have. The script shows the expected cost and asks before it starts, and the same command continues after an interruption.

<details>
<summary><b>Experiment setup</b></summary>

| | |
| --- | --- |
| Tasks | The Chinese operations manager tasks of Workspace-Bench that share one workspace, with the official texts, runner and rubric judge |
| Files | Both groups get the complete original workspace |
| With DeepOntology | The MCP server and a short hint in the prompt that it exists. The map was built once, beforehand, without looking at tasks or rubrics; the numbers per task do not include that build |
| Agent | Claude Code 2.1.107 in the official container, 2 CPUs, 8 GB, at most 2,000 s per task |
| Model | `deepseek-v4.1-flash-1214` for answering and for judging |
| Runs | 2 per task and group, 316 sessions, both groups interleaved |

The recorded sessions are in [`bench/results`](bench/results), the method and options in [`bench/README.md`](bench/README.md).

</details>

## How it works

<p align="center"><img src="docs/assets/how-en.svg" alt="Build once: survey, choose, extract, check, compile. Ask many times: overview, search, get_node, read." width="100%"></p>

1. **Survey.** Parse every file, group copies, versions and series, and write a short card for each.
2. **Choose.** Pick the passages worth close reading, within your budget and requirements.
3. **Extract.** Collect rules, definitions and metrics with their quotes, and explain the columns of tables.
4. **Check.** Compare quotes and numbers with the file, drop what does not hold, record contradictions.
5. **Compile.** Write nodes, relations, full-text and vector index into `map.sqlite`.

After an edit, only the affected parts run again. The [build guide](docs/build.md) describes every step.

## For agents

Four read-only MCP tools, each with a matching command:

| Tool | Command | Purpose |
| --- | --- | --- |
| `overview` | `deepontology overview "the whole task"` | Folders, files, cautions and nodes for a task |
| `search` | `deepontology search "approval limit"` | One specific question, best statements first |
| `get_node` | `deepontology get ID` | All rules, columns, relations and sources of a node |
| `read` | `deepontology read FILE --sql "SELECT ..."` | A file, a folder listing, or a query on one or more tables |

A join across two files of the example. Its files are in Chinese; names are translated here, and the [Chinese README](README.zh-CN.md#给-agent-用) has the command to copy.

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

Agents that work in a shell need no MCP: the skill from `deepontology install skill` teaches them to query, build and maintain a map. Most commands take `--json`, and [exit codes](docs/cli.md) tell an agent what to do next, for example 4 when a person has to approve the cost.

**For people**, `deepontology ui` opens the map in the browser. Type a task to see exactly what an agent would receive. If the map is wrong, fix it there (rename, merge, remove, mark a statement as wrong) or with `deepontology fix`; the next build applies it.

## Shape the map

Tell it what matters to you, what your words mean, and what to keep from the model:

```bash
deepontology config add guide.focus "approval limits"               # read these subjects more closely
deepontology config set guide.terms.GMV "includes refunds"          # what a word means in your company
deepontology rule add "regulations/**" --read full                  # read every passage
deepontology rule add "orders/*.xlsx" --note "amounts in 10,000 CNY"   # facts the file does not state
deepontology rule add "hr/**" --no-send                             # not sent to the model during a build
deepontology files                                                  # how each file is treated, and why
```

After a change, only the work it concerns is repeated. [Details](docs/customize.md)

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
