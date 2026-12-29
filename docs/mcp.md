# MCP interface

**English** · [简体中文](zh-CN/mcp.md)

The `deepontology` server provides four read-only tools. The server returns plain text formatted as Markdown, in the language of the map. MCP structured output would make clients wrap results in JSON and escape every newline. Each response has an estimated token limit and ends with suggestions for the next call.

Recommended sequence

```
overview(task)  →  search(query)       →  get_node(id)                 →  read(file path or passage)
Find files         Ask about missing rules  Check rules, relations, data   Read files and query tables
```

The server instructions (INSTRUCTIONS) tell the agent to call `overview` once at the start and go straight to the files if the task names them. Ask one question per `search`. If there is no direct match, skip rephrasing and searching again. Use verified statements directly. Where files differ, use the version marked “for now”, or choose by the task and say so, and ask the user only when the choice would clearly change the result. After conversation compression, the agent can call `overview` again. Instructions and tool descriptions travel with every request, so they are short.

**Avoiding repetition within a session.** The server remembers statements from its last 8 searches. `search` lists previously seen statements that are still relevant on one line, leaving room to show new statements in full. `overview` clears this memory. `get_node` can repeat statements within its output limits.

**Where files differ.** An open contradiction never blocks an agent. Wherever one of its statements appears, the other versions follow with their sources, once per response. The program picks a version to use for now, without a model, when the files themselves give a reason:

1. One side comes from a file that binds the workspace and the other only from reference material, a template or a draft.
2. Both sides state a date and the same issuer, or none. The later one is used. Contracts and dates in the future are left out.
3. Only one side is an internal policy.

Otherwise, and for pairs that may only be about different cases, the response names no default and gives every version. It ends with what to do: choose by the file the task is about, say which one was used, and ask the user first if the choice would clearly change the result. A decision made with `deepontology fix` or in the browser replaces all this with the next build.

## overview(task="")

With `task`, the response lists only what the task requires, up to about 2,000 tokens. Without it, the response summarizes the whole workspace in up to about 2,500 tokens.

**With a full task description**

- **Relevant folders**. Up to 4. Each path appears once, followed by matching files and their purposes, then one line with the remaining filenames. For a series, the response gives the count and naming pattern (`202401_… … 202412_… 12 files total`). It identifies the file the description came from because the description covers only that file. Questions often name just a location (“the report on the desktop”), and spreadsheet contents often reveal little about their purpose. Grouping by folder makes these files easiest to find. Folders with more than 60 files are omitted; a series counts as one file.
- **Files in other folders**. Entries in the top 8 outside those folders include the full path, type and a one-sentence description of each file’s purpose. A series takes one slot. Current versions replace older ones scoring below 1. An explicitly named older version can stay in the results.
- **Caveats for use**. Up to 3 task-related caveats from the first 6 file entries. Those still awaiting verification against the source carry `[待确认]` (pending confirmation).
- **Definitions given in the files**. Up to 3 statements from the first 5 file entries on how a figure is calculated, what it is divided by or what it covers. They relate to the task and were checked against the source.
- **What the main files contain**. One line for each of the first 4 file entries with its sections, sheets and columns, so the agent can check its result against them.
- **Relevant nodes**. Up to 5, one sentence each.

See [search.md](search.md) for file and folder ranking.

We checked whether overview led to the files each question needed. Listing the file itself, its series or its folder counted as a hit.

| Method | 26 development questions | Remaining 95 operations questions | 112 logistics questions |
| --- | ---: | ---: | ---: |
| Previous version, 12 file entries + 3 folders | 92% | 87% | 87% |
| Current version without vectors, 8 file entries + 4 folders | 92% | 90% | 86% |
| Current version with vectors (bge-small-zh) | 96% | 94% | 92% |

Most of the gain came from vectors. We set the weights using file lists for the operations questions. The logistics workspace played no part in tuning and had no map, so it better reflects performance on a new workspace. Counting only explicit filenames, the previous version and the current version with vectors both reached 77% on 121 operations questions. Output length fell by about 40% (2,962 → 1,819 characters). On logistics questions, coverage rose from 76% to 78% and length fell from 1,240 to 923 characters.

**Without `task`**

- Workspace name, description and size (counts of nodes, relations, rules, metric definitions, files and unparsed files).
- **Business domains**. One summary line per domain. With at most 20 nodes, the response expands all domains to show nodes, rules and main files.
- **Cross-domain relations**. Up to 6.
- **Caveats**. Up to 5 from important nodes.
- **Files**. Counts by file role and a list of up to 5 unparsed files with reasons.

`task` ranks this response and stays in the session as a fallback for `get_node` when both `about` and a previous search are absent.

## search(query)

Ask one specific question. The limit is about 1,000 tokens and the actual average is about 600. Nodes, relations and passages share a limit of 7 results. Opening statements and files count separately.

- **Most relevant statements** (up to 3). Ranked directly across the map regardless of parent node. This section disappears if none match closely enough.
- **Nodes** (up to 4). Full text and sources for rules, metric definitions and other statements absent above. Up to 2 for the first node and 1 each for the rest. The first two nodes include data locations. Nodes without statements or data stay out because a name and short description cannot answer a question.
- Each source’s first appearance gives its scope and time period. External material includes the publisher. Rules with identical names can come from different organizations or years. Check these details before citing.
- **Source text** (up to 3 passages). Passage ID, file path and the short excerpt with the most keywords. Only passages already cited by the opening statements are omitted.
- **Relations** (up to 1).
- **Files** (up to 3 entries). Agents often search by filename or column name, so each response includes the most relevant files and their purposes.

Three kinds of hints can appear.

- If most question terms never occur in the workspace, the response lists them.
- If no result covers 40% of the question (weighted by term rarity), the response says “No direct match. The following results are only similar.”
- If the question nearly duplicates an earlier one, the response identifies that request.

Results involving old and new versions or files with identical body text include a reminder.

## get_node(id, about="")

Use get_node to look up any of the following ID types.

| ID type | Response |
| --- | --- |
| Node | Description, data location, properties (including data columns), statements (caveats, rules, metric definitions, procedures and definitions, with sources), relations and related files |
| Relation | Start and end nodes, how to read the relation, cardinality, join method (join), statements and evidence |
| Business domain | Nodes and rules in the domain, files no node mentions and relations to other domains |
| note | Statement and its parent node or relation |
| Contradiction | Every version with its source, and which one to use for now |
| Passage | Passage details and a prompt to use `read` |

The limit is about 1,500 tokens. Separate multiple IDs with commas, up to 6 per call and about 2,250 tokens total.

**With many statements, relevant ones come first.** Some nodes carry over 100 statements. Specify your question in `about`. By default, the tool uses the latest search in this session, falling back to the task description. Ranking considers relevance and source authority (internal company policies > contracts and templates > external regulations > reference material). The response gives only a count for omitted statements. They remain in the map.

The CLI command `get --with-text` can include source passages. The tool omits that option because agents used to enable it by habit and left most of the text unused.

For unknown IDs, the tool returns candidates with similar names and suggests `search`.

## read(target, page=1, sheet="", sql="")

Read source text. `target` accepts a file path, passage ID, folder or wildcard. It tries the complete path first to keep filenames containing commas or parentheses intact. Use `read` to retrieve just the part of a file relevant to the task.

**With a file path**, read docx, doc, pdf, pptx, ppt, xlsx, xls, csv, images, scans and text without converting them first.

- Partial paths work. Lookup tries the full path, identical copies, path suffix and filename in order. If none match, the response lists similarly named files.
- Text files return about 3,000 tokens per page. Images and scans return text transcribed during the build.
- Small tables return all rows with original row numbers.
- Large tables first return a directory of sheets and table regions (t1, t2…), column names, row counts and two sample rows. Then choose how to retrieve data.
  - `sheet="sheet name"` shows rows with pagination.
  - `sql="SELECT 部门, SUM(金额) FROM t1 GROUP BY 部门"` filters and aggregates data (the query sums amounts by department). Each region becomes a SQLite table with an extra `行号` (row number) column pointing back to the original sheet. Amounts stored as text become numbers. Codes like `007` stay intact. Only SELECT is allowed, with a 15-second timeout and at most 2,000 rows returned. Send multiple queries together by ending each with a semicolon and newline. An error in one leaves the others unaffected.
- Formulas appear by fill range (`D2:D13 =C2/B2 (references move with the cell, D13 is =C13/B13)`). Cells with errors or blank results show the formula alongside. Large table directories report only the formula count. Formulas are unavailable for legacy `.xls` files. Including the final cell’s formula helps avoid reading a horizontal fill such as `K5:M5 =D7/D5` as one formula shared by three metrics.
- The response flags files modified since the build and distinguishes empty, unreadable and unlisted files.

**With a folder (`制度/`, policies) or wildcard (`*SOP*`, `数据/2024*.csv` for data)**, the tool lists all files currently on disk, including sizes, whether each is empty and why the map excluded it. It gives the total and says whether the list is complete. Use this for surveys and archiving because the map underlying `overview` excludes empty and unreadable files. Wildcards without `/` match filenames across all folders, ignoring case.

**Query several tables together** by putting one path per line in `target` or using a folder or wildcard, then adding `sql`.

- Start with `sql="tables"` to see table names and columns. Tables across files share one numbering sequence, t1, t2… Each row has two extra columns, `来源文件` (source file) and `行号` (row number).
- Tables remain separate by default. For tables with identical columns, the tool also provides a combined table `u1` and counts the rows that appear in multiple files. Some summary files in the operations workspace contain a subset of the detail records. Adding them directly would double-count those rows.
- JSON arrays of similar objects also count as tables. `行号` (row number) gives the record number. Reading JSON alone shows the original content followed by query syntax.
- Queries cover only files in the map and exclude files ignored by rules. Each call handles at most 60 files and about 114 MB.

Evaluation logs for operations questions motivated this feature. Reading Office files accounted for about a third of tool output. Agents had to write scripts and convert legacy xls files (53 errors from missing `xlrd` alone) and often printed entire tables.

**With a passage ID**, the response includes the following.

- File path, role and authoritative version status.
- Passage location, including heading path, locator and IDs of the previous, next and parent passages.
- Source text, paginated at about 2,000 tokens per page with a hint to call `read("ID", page=2)` for more.
- Nodes and relations citing the passage.
- A warning if the file changed after the build and the authoritative version if it belongs to a version group.

If the server starts without `--root` and the build directory no longer exists, it checks the workspace containing the map and then the current directory for these files. It uses the first match as the workspace.

## Command-line equivalents

Use `get` for `get_node` on the command line. The other commands share their tools’ names. Commands find the map automatically inside the workspace. You can also specify it with `--map`.

```bash
deepontology overview [task] [--json]
deepontology search   query [--limit N] [--json]
deepontology get      ID [--about question] [--with-text] [--json]
deepontology read     path-or-passage-ID [--page N] [--sheet sheet] [--sql query]
deepontology serve    [--map map] [--root workspace-directory]
```

See [cli.md](cli.md) for all commands. Connect a client with `deepontology install client`.

Use `--root` if the workspace has moved. Use `--model` to specify the query embedding model. It must match the indexing model or semantic search turns off with an explanation.

## Known issues

- When no files are truly relevant, `overview` and `search` still list similar files that may mislead the agent (question 160).
- The cost of querying the map roughly offsets the savings from reading fewer files. See [build.md](build.md).
