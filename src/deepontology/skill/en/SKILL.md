---
name: deepontology
description: Build and query a knowledge map of a workspace (a folder full of policies, spreadsheets, minutes and other office files) with the DeepOntology command line. Use it in two cases. First, the workspace has a .deepontology folder and the task needs files, rules, definitions, processes or the location of data, so query the map before you start. Second, the user wants to build or update a map of a folder, store a key, say how certain files are handled, correct the map, or connect it to an agent.
---

# DeepOntology

DeepOntology turns the files of a workspace into a map with sources. Business nodes and the relations between them carry rules, definitions, procedures and caveats. The map lives in the workspace's `.deepontology/` folder. No other file is changed.

## Check the current state first

```bash
deepontology status --json
```

This works in any folder inside the workspace. From elsewhere, run `deepontology -C WORKSPACE status --json`.

| Result | What to do |
| --- | --- |
| Exit code 0 with `nodes` | The map is ready. Follow “Query” below |
| `up_to_date` is `false` | You can still query it. Tell the user which changes the map lacks and let them decide whether to update |
| Exit code 0, `map` is empty and `build.state` is `running` | The first build is under way. Work as if there were no map |
| Exit code 3 | There is no map yet. If the user wants one, read [references/setup.md](references/setup.md). Otherwise carry on with the original task |
| Command not found | Ask the user to install it as the project README describes. Do not install a package with a similar name yourself |

If the `deepontology` MCP tools (`overview`, `search`, `get_node`, `read`) are connected, use them for queries. They return the same content. Use the command line for everything else.

## Query

Queries only read. They call no model and cost nothing, so run them freely.

```bash
deepontology overview "the complete task description"
deepontology search "purchase request approval limit"
deepontology get n_1a2b3c n_4d5e6f --about "approval"
deepontology read policies/purchasing-policy.docx
deepontology read data/requests.xlsx --sql "SELECT department, SUM(amount) FROM t1 GROUP BY department"
```

1. **Call `overview` once at the start** with the complete task description. It lists the folders, files, caveats and nodes the task may need, so you can decide what to open instead of searching folder by folder. For a long task, use standard input: `deepontology overview - < task.txt`.
2. **Use `search` when a rule, a definition or the location of some data is missing.** Ask about one thing at a time; a few keywords are enough. If it says that nothing matches directly, do not keep rephrasing.
3. **Use `get` when you need everything about one node.** IDs come from the first two steps.
4. **`read` opens** Word, PDF, PowerPoint, scans and old spreadsheet formats directly, with no conversion. For a large table, first run it without `--sql` to see the tables and columns, then use SQL to fetch only the numbers you need. `read folder/` or `read "*SOP*"` lists every file on disk, including empty files missing from the map, so use it to take stock. Add `--sql tables` to query the tables in those files together.

How to treat the results:

- “Note by the user” after a file marks a fact the user told the build. It is not in the file.
- Statements without a mark were checked against the source and can be used as they are. Check the source of anything marked “unconfirmed” first.
- “Files differ” lists every version with its source and does not stop you. Use the one marked “for now”. If none is, choose by the file the task is about. Say in your work which one you used. Ask the user first only if the choice would clearly change the result and nothing settles it.
- The map gives leads and does not cover everything. If it does not mention something, the workspace may still contain it.
- When you cite a rule, give the path of the original file, not a node of the map.

When you use the map for a task:

- For a longer task, **write the outline of the result to a file first** and fill it in as you read, instead of reading everything before you start.
- Before you deliver, go through the sections, sheets and columns that `overview` lists and check that nothing the task needs is missing.
- Calculate figures by the definitions in the files. Where there is none, state your method and which data you used.
- Then check the file name, the format, the location and every item the user asked for. Totals must agree with the details.

## Other tasks

| What the user wants | Read |
| --- | --- |
| A first build, a cost estimate, a stored key, a connected client | [references/setup.md](references/setup.md) |
| To say what matters, explain internal terms, choose how certain files are handled, or keep files from the model | [references/customize.md](references/customize.md) |
| To read a format that is not built in, or read some files differently (operators) | [references/operators.md](references/operators.md) |
| To update the map, correct mistakes, settle contradictions, check progress or solve a problem | [references/maintain.md](references/maintain.md) |

## Ask the user first

- **Building** (`build` without `--dry-run`) sends file contents to the model service the user configured and costs money. Run the estimate first and tell the user the numbers.
- **Corrections** (`fix`) and **settings** (`rule`, `config set`): go ahead when the user asked for the change. When it is your own idea, ask first.

- **Operators** (`operator add`, `operator trust`) run on this computer as the user. Explain what one does, show the code or the command, and enable it once the user agrees. Consent to a build does not cover operators.

The user always enters keys personally. Never ask them to paste a key into the conversation, and never read, print or repeat one.

Do not search or read files the user wants kept from the model (`treatment` is `private` in `files --json`) to check something or out of curiosity, because command output reaches your own model. To confirm that a rule works, look only at `files --json`. If the task really needs their contents, get the user's consent first.
