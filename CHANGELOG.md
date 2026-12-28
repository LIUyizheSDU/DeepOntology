# Changelog

**English** · [简体中文](docs/zh-CN/changelog.md)

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). The repository contains version 0.1.0. No version has been published to PyPI yet.

## 0.1.0 (unreleased)

### Added

- Build a map from a folder: survey, version grouping, close reading, quote checks, conflicts, incremental updates.
- Four read-only MCP tools: `overview`, `search`, `get_node` and `read`, each with a command.
- Command-line tools for building and maintaining maps: `init`, `build`, `status`, `doctor`, `install`, `fix`, `ui`.
- Build settings and file rules specify what to read closely, how to interpret terms and which files to exclude from model requests.
- `read` lists files on disk by folder or glob pattern, including empty files and files left out of the map.
- `read` can query tables across multiple files in one SQL statement and can also query arrays of objects in JSON files.
- `read` shows the formulas of a spreadsheet, with the range each one fills.
- A demo that needs no key, and a skill that teaches agents to build and query maps.
- Documentation in English and Chinese.
- `bench/reproduce.py` recomputes the README results from the recorded sessions, and with `--full` runs the whole experiment again.

### Changed

- `search` starts with the statements that answer the question best, whichever node they belong to.

### Fixed

- Spreadsheet formulas are no longer assigned to adjacent columns by mistake. Maps built before this fix can contain wrong formulas; run `deepontology build` to read the affected spreadsheets again.
