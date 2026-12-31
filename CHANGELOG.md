# Changelog

**English** · [简体中文](docs/zh-CN/changelog.md)

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). The repository contains version 0.1.0. No version has been published to PyPI yet.

## 0.1.0 (unreleased)

### Performance

- Reuse ranked full-text candidates and normalized paths. Score indexed passages without checking every candidate file, and reuse the query terms when building responses.
- Keep the 128 most recently used small vector result sets per index. Repeated lookups still check source files and rebuild the tool response.
- Reuse duplicate file and folder vector lookups and batch similar-length task segments on cache misses.
- Reduce repeated file checks and full-text ranking work in `search` and `overview(task)`. Existing maps work without recompilation.

### Added

- Build a map from a folder: survey, version grouping, close reading, quote checks, conflicts, incremental updates.
- Four read-only MCP tools: `overview`, `search`, `get_node` and `read`, each with a command.
- Command-line tools for building and maintaining maps: `init`, `build`, `status`, `doctor`, `install`, `fix`, `ui`, `conflicts`.
- Build settings and file rules specify what to read closely, how to interpret terms and which files to exclude from model requests.
- `read` lists files on disk by folder or glob pattern, including empty files and files left out of the map.
- `read` can query tables across multiple files in one SQL statement and can also query arrays of objects in JSON files.
- `read` shows the formulas of a spreadsheet, with the range each one fills.
- Operators: a command or a few lines of Python read a format that is not built in, or read some files differently. `deepontology operator` creates, tries and approves them, and their tables can be queried with SQL. Code runs only after the user has approved it.
- `overview` names the sections, sheets and columns of the main files and the definitions of figures they give, to check a result against.
- Builds, `--dry-run` and `report.md` list the formats that could not be read, with counts.
- A demo that needs no key, and a skill that teaches agents to build and query maps.
- Documentation, commands, web page, prompts, tool output, agent skill and example in English and Chinese.
- Contradictions wait for a decision: `deepontology conflicts` and a page in `deepontology ui` show both sides with their sources, and one click or `fix prefer` settles them. Until then agents get every version and, where the files give a reason, the one to use for now.
- Before a contradiction is listed, a reviewing agent goes back to the files. It clears up those where the two sides speak of different matters, and has to quote the text that shows it.
- `deepontology demo --export` writes the example as one offline web page.
- `bench/reproduce.py` recomputes the README results from the recorded sessions, and with `--full` runs the whole experiment again.

### Changed

- When `overview` ranks folders, a series counts as one file and more of the matching files are considered. Folders with many like files, or with only a few files, are found more often.
- `deepontology ui` opens with the contradictions to settle and a test query that shows what an agent receives. The map has its own page.
- The page of a node puts verified caveats first and folds remarks on reading a table into one line per file.
- `search` starts with the statements that answer the question best, whichever node they belong to, together with what other files say on the same subject.

### Fixed

- Spreadsheet formulas are no longer assigned to adjacent columns by mistake. Maps built before this fix can contain wrong formulas; run `deepontology build` to read the affected spreadsheets again.
