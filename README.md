<p align="center"><a href="docs/assets/film-en.mp4"><img src="docs/assets/hero-en.webp" alt="Short film. The policy says 5 days. Wrong: a meeting changed the rule, and it is in another file. DeepOntology turns 25 files into a map of 84 nodes, 82 relations and 164 statements, finds both sources and answers 3 days." width="100%"></a></p>

<h1 align="center">Your files disagree. Your agent should know.</h1>

<p align="center">DeepOntology reads a folder of office files once and draws a map of it: rules, definitions, metrics and tables,<br>each tied to the place it came from. <b>Your agent asks the map, then opens only the files that matter.</b></p>

<p align="center">
  <a href="docs/assets/film-en.mp4"><img src="docs/assets/button-film-en.svg" height="46" alt="Watch the film, 28 seconds, with sound"></a>&nbsp;
  <a href="#quick-start"><img src="docs/assets/button-start-en.svg" height="46" alt="Quick start"></a>
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-ffb42e?style=flat-square&labelColor=0b1220" alt="MIT license"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-4d8dff?style=flat-square&labelColor=0b1220" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/MCP-4%20read--only%20tools-4d8dff?style=flat-square&labelColor=0b1220" alt="MCP server with 4 read-only tools">
  <img src="https://img.shields.io/badge/storage-one%20SQLite%20file-4d8dff?style=flat-square&labelColor=0b1220" alt="Stored in one SQLite file">
  <img src="https://img.shields.io/badge/GPU-not%20needed-ff5a30?style=flat-square&labelColor=0b1220" alt="No GPU needed">
</p>

<p align="center">
  <a href="#one-question-two-answers">Demo</a> ·
  <a href="#what-you-get">Features</a> ·
  <a href="#results">Results</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#for-agents">For agents</a> ·
  <a href="docs/README.md">Docs</a> ·
  <b>English</b> · <a href="README.zh-CN.md">简体中文</a>
</p>

---

## One question, two answers

The bundled demo is a fictional lighting company with 25 files. Its purchasing policy gives five working days to file the paperwork of an emergency purchase. A meeting in June 2025 cut that to three, and nobody has updated the policy yet.

| | Opening the obvious file | Asking the map |
| --- | --- | --- |
| **Finds** | the current policy | the policy **and** the meeting minutes |
| **Answers** | 5 days, outdated since 1 July 2025 | **3 days since 1 July 2025**, with both sources |

<p align="center"><img src="docs/assets/terminal-en.svg" alt="deepontology search returns the rule changed to 3 working days from 1 July 2025, the caution that the policy does not contain it yet, and the older rule of 5 working days, each with its source" width="100%"></p>

<sub>Real output, translated and shortened: segment IDs and further hits are left out.</sub>

## What you get

<table>
<tr>
<td width="50%" valign="top">
<img src="docs/assets/conflict-en.svg" alt="A policy says 5 days, a later meeting says 3 days" width="100%">
<h4>Conflicts on the table</h4>
<p>Two documents give different limits? The agent gets both, each with its source and date, instead of whichever file it opened first.</p>
</td>
<td width="50%" valign="top">
<img src="docs/assets/quote-en.svg" alt="A statement connected to the highlighted sentence it came from" width="100%">
<h4>Quotes, not guesses</h4>
<p>Every statement names its source, and whatever was read from text quotes the exact sentence. Quotes that are not in the file are thrown away, and a second pass checks that the quote supports the statement. Notes about table columns point to the table.</p>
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
<h4>Versions told apart</h4>
<p>Old and current editions, copies and monthly series are recognised, so last year's policy is not mistaken for the one in force.</p>
</td>
</tr>
<tr>
<td width="50%" valign="top">
<img src="docs/assets/rules-en.svg" alt="File patterns with instructions, one of them never sent to the model" width="100%">
<h4>Your rules first</h4>
<p>Say what matters, what a word means in your company, and which files a build must never send to the model.</p>
</td>
<td width="50%" valign="top">
<img src="docs/assets/file-en.svg" alt="Office files of six kinds flow into one SQLite file" width="100%">
<h4>Nothing to operate</h4>
<p>Word, Excel, PowerPoint, PDF, scans, CSV, JSON and Markdown go in, one SQLite file comes out. Search runs on the CPU.</p>
</td>
</tr>
</table>

<p align="center"><img src="docs/assets/map-en.webp" alt="The demo map turning slowly: files on the lower layer, nodes and relations on the upper layer, joined by lines of evidence" width="100%"></p>
<p align="center"><sub>The demo map. Below: 25 files. Above: 84 nodes and 82 relations. Every line between them ties a node to a file it comes from.</sub></p>

## Quick start

You need Python 3.11+ and [uv](https://docs.astral.sh/uv/). The package is not on PyPI yet, so install it from a clone of this repository:

```bash
uv tool install './DeepOntology[vector]'   # the path of the cloned folder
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

## Results

Same agent, same files, same tasks, same judge. The only difference is whether the agent can query the map.

<p align="center"><img src="docs/assets/results-en.svg" alt="Time per task 1,053 s to 865 s, −17.8%, interval −25.7 to −9.6. Tokens per task 3.12 M to 2.76 M, −11.5%, interval −21.6 to −0.6. Pass rate 56.0% to 59.8%, +3.8 points, interval −0.3 to +7.8, includes zero." width="100%"></p>

**The time saving is the firmest result. The gain in pass rate may be chance**, because its interval includes zero.

<p align="center"><img src="docs/assets/tasks-en.svg" alt="Change in time for each of the 79 tasks: faster on 50, slower on 29" width="100%"></p>

<details>
<summary><b>The numbers as a table</b></summary>

| 79 tasks × 2 runs per group | Files only | Files + map | Change | 95% interval |
| --- | ---: | ---: | ---: | ---: |
| Pass rate (share of rubric items met) | 56.0% | **59.8%** | +3.8 points | −0.3 … +7.8 |
| Tokens per task | 3.12 M | **2.76 M** | −11.5% | −21.6 … −0.6 |
| Time per task | 1,053 s | **865 s** | −17.8% | −25.7 … −9.6 |
| Model requests per task | 41.9 | **36.7** | −12.2% | −19.3 … −4.9 |
| Sessions that hit the time limit | 50 of 158 | **31 of 158** | | |

</details>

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

<details>
<summary><b>What these numbers do not show</b> (please read before quoting them)</summary>

- The pass rate interval includes zero, so the gain may be chance. The time saving is the most reliable result.
- The model service slowed down during the run. When that happened, both sessions of a pair were repeated (44 pairs). This rule looks only at waiting times, but it was added midway, and it matters: with the first results of the 33 pairs that had them, the gain in pass rate is +0.8 points (−3.9 … +5.6), tokens −9.0% (−19.2 … +1.4) and time −15.2% (−23.0 … −7.1).
- This is the second round, on tasks we had already used to improve the tool. In the first round the map group scored +3.6 points but used 7.5% **more** tokens.
- The files-only group used 18% more tokens than in the first round. Compared with both of its rounds together, the token saving is about 4%.
- Building this map took about 49 M tokens. At the measured saving of 0.36 M per task, that pays back in tokens after roughly 137 tasks. The map suits folders that are used again and again.
- One workspace, one model, and the same model answers and judges. The scores cannot be compared with the official leaderboard.
- They were measured on 24 December 2026. Search, reading and formula handling have changed since, and this benchmark has not been repeated.

</details>

## How it works

<p align="center"><img src="docs/assets/how-en.svg" alt="Build once: survey, choose, extract, check, compile. Ask many times: overview, search, get_node, read." width="100%"></p>

1. **Survey.** Parse every file, group copies, versions and series, and write a short card for each.
2. **Choose.** Pick the passages worth close reading, within your budget and wishes.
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

A join across two files of the demo, with names translated:

```console
$ deepontology read "purchasing/*.csv" --sql "SELECT t2.name, t2.status, COUNT(*) AS contracts,
    SUM(t1.amount) AS total FROM t1 JOIN t2 USING (supplier_id) GROUP BY 1 ORDER BY 4 DESC LIMIT 3"
| name             | status   | contracts | total  |
| ---------------- | -------- | --------- | ------ |
| Ruian Testing    | approved | 6         | 451600 |
| Qingmu Logistics | approved | 6         | 193200 |
| Mingche Optics   | approved | 4         | 181800 |
t1 = purchasing/contracts_2025.csv
t2 = purchasing/approved_suppliers.csv
```

Agents that work in a shell need no MCP: the skill from `deepontology install skill` teaches them to query, build and maintain a map. Most commands take `--json`, and [exit codes](docs/cli.md) tell an agent what to do next, for example 4 when a person has to approve the cost.

**For people**, `deepontology ui` opens the map in the browser. Type a task to see exactly what an agent would receive. If the map is wrong, fix it there (rename, merge, remove, mark a statement as wrong) or with `deepontology fix`; the next build applies it.

## Shape the map

```bash
deepontology config add guide.focus "approval limits"               # read these subjects more closely
deepontology config set guide.terms.GMV "includes refunds"          # what a word means in your company
deepontology rule add "regulations/**" --read full                  # read every passage
deepontology rule add "orders/*.xlsx" --note "amounts in 10,000 CNY"   # facts the file does not state
deepontology rule add "hr/**" --no-send                             # never send these to the model during a build
deepontology files                                                  # how each file is treated, and why
```

Changing a wish repeats only the work it concerns. Wishes decide what is read and how it is understood; they do not loosen the checks, so a rule still needs a quotation from a file. [Details](docs/customize.md)

## Is it for you?

| A good fit | Probably not |
| --- | --- |
| A shared drive that agents or people ask about again and again | A folder you will use once: building costs more than it saves |
| Answers depend on policies, definitions and exceptions spread over many files | The task names the one file it needs |
| You must be able to show where an answer came from | Content is mainly audio, video or source code |

## Good to know

- Tool output, prompts and the browser view are in **Chinese** today, and we have only tested with Chinese workspaces.
- Cost grows with the amount of text. `build --max-tokens N` stops when the estimate for close reading is above N. In three full builds the total was 40 to 48 times the text chosen for close reading; small folders cost relatively more. The 25-file demo took about 0.5 M tokens.
- The map contains text from your files. `.deepontology/` ignores itself in git; think before you share it or an exported page.
- Audio and video are not transcribed.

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
