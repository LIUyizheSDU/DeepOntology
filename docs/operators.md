# Operators: read files your own way

**English** · [简体中文](zh-CN/operators.md)

An operator tells the build how to read one kind of file. Use one when a format cannot be read at all (`.xmind`, `.dwg`, exports of industry software), or when the built-in reader does not give you what you need.

It replaces only the parsing step. Version grouping, close reading, quote checks, merging and search stay the same. Whatever an operator reads therefore keeps its source, and its tables can be queried with SQL.

```text
file ──▶ parsing (built in, or your operator) ──▶ headings / text / tables ──▶ grouping, reading, checks, merging ──▶ map
```

## Which kind

| | Command | Python script |
| --- | --- | --- |
| Use it when | A tool can convert the file to a supported format | There is no such tool, or you want to decide on headings, tables and sources |
| Where it lives | `.deepontology/config.toml` | `.deepontology/operators/name.py` |
| Source shown | The place in the converted file | The `where` you write |

## Commands

This converts `.odt` to `.docx` with LibreOffice:

```bash
deepontology operator add odt --match "*.odt" --output .docx \
  --command "soffice --headless --convert-to docx --outdir {outdir} {input}"
deepontology operator test docs/stocktaking.odt
```

It adds a section to the configuration:

```toml
[[operators]]
name = "odt"
match = "*.odt"
command = "soffice --headless --convert-to docx --outdir {outdir} {input}"
output = ".docx"
# timeout = 120      seconds per file
# version = "24.8"   change it after updating the converter, and the files are read again
```

- `{input}` is a copy of the file, `{output}` the file to write and `{outdir}` the folder for results. A command needs `{input}` and one of the other two.
- Commands run directly, without a shell, so pipes and `&&` do not work. Put several steps into a script and call it by its absolute path. After an edit to that script the build asks for approval again and reads the files again. If something the script uses has changed, change `version`.
- `output` is a format that can be parsed directly, such as `.md`, `.csv`, `.xlsx`, `.docx` or `.pdf`.
- Recordings work the same way: use your transcription command and write `.txt` or `.srt`.

## Python scripts

```bash
deepontology operator new plan --match "*.plan"
```

This creates `.deepontology/operators/plan.py` with a function for you to fill in. The example below reads a `.plan` file that has a title on the first line and one task per line after it, separated by commas:

```python
from pathlib import Path

from deepontology.operators import Document, operator


@operator(match="*.plan")
def read(path: Path, doc: Document) -> None:
    title, *lines = path.read_text(encoding="utf-8").splitlines()
    doc.heading(title, where="line 1")
    rows = [line.split(",") for line in lines]
    doc.table("Tasks", ["task", "owner", "due"], rows, where="from line 2")
```

Add the content in reading order:

| Method | Purpose |
| --- | --- |
| `doc.heading(text, level=1, where="")` | A heading, `level` 1 to 6 |
| `doc.text(text, where="")` | A passage of text |
| `doc.table(name, columns, rows, where="")` | A table. Each row is a list, or a dictionary keyed by column. Agents can query all rows with SQL |
| `doc.title(text)` | The title of the document, when the file name does not tell it |
| `doc.problem(text)` | A part that could not be read. It is shown with the file |

Arguments of `@operator`:

| Argument | Meaning |
| --- | --- |
| `match` | One pattern or a list in `.gitignore` syntax, such as `["*.xmind", "old maps/*.mm"]` |
| `requires` | Packages it needs, such as `["ezdxf==1.3.4"]`. uv installs them in a separate environment |
| `timeout` | Seconds per file, 120 by default |

Write the arguments as plain values, because they are read without running the script. Each script has exactly one function with `@operator`.

**Take care with `where`.** It appears with every statement in the map, and people and agents use it to check the original. Name a place that can be found there, such as “page 3” or “canvas 1 / Budget”.

[examples/operators/xmind.py](../examples/operators/xmind.py) is ready to use. It reads XMind mind maps as an outline.

## From a first try to the map

```bash
deepontology operator test plans/opening.plan    # see the result; no model, no change to the map
deepontology operator trust plan                 # you have read the code and it may run
deepontology build --dry-run                     # see what it will cost
deepontology build
```

`test` runs the code, so read it first. It accepts several files. Choose ones that differ: large files, files from older versions, files with an unusual structure. Count the headings, tables and rows, then look up a few sources in the original.

When several operators match a file, the last one wins. Scripts come after the commands of the configuration, sorted by file name. Operators also win over built-in readers, so `match = "contracts/*.docx"` changes how contracts are read and nothing else.

## When files are read again

- After a change to the script, the command, `output` or `version`, the next build reads the matching files again. Scripts can see the file name, so renamed files are read again too. Parts whose text stayed the same come from the cache without a model call.
- When reading a file fails or yields nothing, `report.md` gives the reason and the next build tries again. A partial result with a `doc.problem` is kept until you change the script.
- Files without an operator are not affected.

## Consent before code runs

Operators run with the permissions of your user account. Review the code before you enable one.

- A build never runs an operator you have not approved. In a terminal it asks first. If you decline, or nobody can be asked, it stops with exit code 4. `build --dry-run` parses files as well and needs the same approval. `--yes` approves model costs, not operators.
- Your approval covers one version of the code. A change to the code, the command or `requires` needs a new approval. A command you type with `operator add` counts as approved.
- Approvals are kept in `~/.config/deepontology/operators.json`, outside the workspace. Operators that arrive with somebody else's workspace wait until you have looked at them.
- Operators run only during a build and `operator test`. Queries never run them; agents get what the build stored.

Each file is read in a process of its own, from a copy. A timeout ends the whole process group. Environment variables with `KEY`, `TOKEN`, `SECRET`, `PASSW` or `CREDENTIAL` in their name are not passed on.

## Limits

- Operators deliver text and tables. A converted PDF that turns out to be a scan is not sent to the vision model, so run text recognition within the command.
- After the original changes, `read` still gives the content from the build and says so. Update the map to get the new content.
- A Python script can return up to 20 million characters from one file, and tables of up to 200,000 rows and 200 columns.

See [cli.md](cli.md) for the command options.
