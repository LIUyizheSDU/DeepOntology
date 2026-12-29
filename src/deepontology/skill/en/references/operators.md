# Write an operator to read more formats

When a format cannot be read, or the built-in reader does not suit the user, write an operator for it. An operator only turns a file into headings, text and tables. Extraction, checks and search stay the same.

## Decide whether it is worth it

```bash
deepontology files --only ignored --json
deepontology operator list --json
```

The first command lists the files that were left out and why, the second the operators that already exist. `build` and `build --dry-run` also list the formats they could not read, with counts. Icons, fonts and caches can usually be skipped. Tell the user how many files there are of each format and what they probably hold, and let the user decide.

## Look at a file first

Open one or two samples to learn the real structure: `file SAMPLE`, `unzip -l SAMPLE` (many formats are zip archives), `head -c 400 SAMPLE`. Do not guess from the extension. Files with `"send": false` in `files --json` must not reach a model, so leave them closed and ask the user to describe the format or to provide an invented sample.

## Choose a kind

**When a tool can convert the file** to a supported format (docx, xlsx, csv, md, txt, pdf, html, json and others), use a command. `operator add` enables it at once, so show the user the command and get their consent first:

```bash
deepontology operator add odt --match "*.odt" --output .docx --command "soffice --headless --convert-to docx --outdir {outdir} {input}"
```

The command needs `{input}` and either `{output}` (the result) or `{outdir}` (the folder for results). It runs without a shell, so pipes, `&&` and relative paths do not work.

**When there is no such tool, or the structure needs care**, write a Python script:

```bash
deepontology operator new xmind --match "*.xmind"
```

`operator new` creates `.deepontology/operators/xmind.py`. Complete the function in it, for example:

```python
import json
import zipfile
from pathlib import Path

from deepontology.operators import Document, operator


@operator(match="*.xmind")
def read(path: Path, doc: Document) -> None:
    with zipfile.ZipFile(path) as archive:
        sheets = json.loads(archive.read("content.json"))
    for sheet in sheets:
        root = sheet["rootTopic"]
        doc.heading(root["title"], where=sheet["title"])
        for topic in children(root):
            place = f"{sheet['title']} / {topic['title']}"
            doc.heading(topic["title"], level=2, where=place)
            doc.text("\n".join(lines(topic)), where=place)


def children(topic: dict) -> list[dict]:
    found = topic.get("children", {})
    return found.get("attached", []) + found.get("detached", [])


def lines(topic: dict, depth: int = 0) -> list[str]:
    out = ["  " * depth + "- " + topic["title"]]
    if note := topic.get("notes", {}).get("plain", {}).get("content"):
        out.append("  " * (depth + 1) + note)
    for child in children(topic):
        out += lines(child, depth + 1)
    return out
```

| Call | Purpose |
| --- | --- |
| `doc.heading(text, level=1, where="")` | A heading, level 1 to 6 |
| `doc.text(text, where="")` | Text |
| `doc.table(name, columns, rows, where="")` | A table; rows are lists or dictionaries. Agents can query all rows with SQL |
| `doc.title(text)` | When the file name does not tell what the document is |
| `doc.problem(text)` | What could not be read |
| `@operator(match=…, requires=["package==version"], timeout=seconds)` | Plain values only, no variables or expressions |

## While writing

- **Let `where` name a place that can be found in the original**, such as “page 3” or “canvas 1 / Budget”. Every statement in the map gives it as its source.
- **Carry the text over as it is. Do not summarize, reword or add.** Quotations in the map are checked against this text.
- Use `doc.table` for anything with rows and columns instead of joining it into text. Keep numbers as numbers, without units or thousands separators.
- Write one passage per subject, under a heading. A single `doc.text` for the whole file leaves nothing to point to.
- When something cannot be read, let the error through or say what is missing with `doc.problem`. Never write `except: pass` or return empty content, because the user would believe that the file was read in full.
- Read only the file at `path`. Do not use the network, change other files or read keys.
- Prefer the standard library to `requires`. If you need a package, give its version.

## Check the result

```bash
deepontology operator test sample1.xmind sample2.xmind --json
```

This calls no model and leaves the map alone, but it does run the code. Use it only for code you have just written or the user has seen. Choose samples that differ, above all large files, older versions and unusual ones (empty, with pictures). For each, check that:

1. the number of `headings` and `tables`, and the `rows` of each table, agree with the original;
2. `preview` has no garbled characters and no markup or styles mistaken for text;
3. the places in square brackets can be found in the original;
4. content that is easy to miss, such as notes, comments and hidden sheets, is there, and `issue` tells what was not read;
5. if `complete` is `false`, `preview` shows only the beginning. Test that file alone, or compare the counts.

If the exit code is not 0, read the message in the terminal and the `error` of each file. If `characters` is 0, nothing was read; look at `issue` and the script. Fix it and test again.

## Get consent before using it

An operator runs on this computer as the user, during builds and estimates, so the user has to agree first:

1. Tell the user which files it reads, which packages it installs and which command it runs. Give the path of the script and show what it extracted.
2. Scripts: once the test is right and the user has agreed, run `deepontology operator trust NAME`. Commands: **ask before you run `operator add`**, because it approves the command at once, and test it afterwards.
3. Consent to a build is not consent to run an operator. Ask for each.
4. If the workspace came with operators you did not write, read the code and tell the user what it does. Do not `trust` it on the user's behalf.

Then estimate, and update the map once the user has agreed to the cost:

```bash
deepontology build --dry-run --json
deepontology build --yes
```

## Changes and problems

| Situation | What to do |
| --- | --- |
| `build` exits with 4 and names operators that have not been approved | The code is new or changed. Show the change to the user, then `operator trust` once they agree |
| Some files were not read | See the parsing problems in `.deepontology/report.md` and reproduce them with `operator test`. The next build tries these files again |
| No file matches | `match` uses `.gitignore` syntax relative to the workspace. Check `operator` in `deepontology files "*.xmind" --json` |
| A built-in format should be read differently | Use a narrow `match` such as `"contracts/*.docx"`. Operators win over built-in readers |
| Several operators match one file | Scripts win over commands. Among scripts the last file name wins, among commands the last entry |
| An operator is no longer wanted | With the user's consent, delete the script or its section in the configuration, then build again |
