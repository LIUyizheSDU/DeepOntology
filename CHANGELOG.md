# Changelog

**English** · [简体中文](docs/zh-CN/changelog.md)

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Nothing has been released to PyPI yet; version 0.1.0 is what the repository contains.

## 0.1.0 (unreleased)

### Added

- Build a map from a folder: survey, version grouping, close reading, quote checks, conflicts, incremental updates.
- Four read-only MCP tools: `overview`, `search`, `get_node` and `read`, each with a command.
- Command line for the whole life of a map: `init`, `build`, `status`, `doctor`, `install`, `fix`, `ui`.
- Wishes and file rules: what to read closely, what words mean, which files a build must not send.
- `read` lists a folder or a pattern from disk, including empty files and files left out of the map.
- `read` queries tables of several files in one SQL statement, and arrays of objects in JSON files.
- `read` shows the formulas of a spreadsheet, with the range each one fills.
- A demo that needs no key, and a skill that teaches agents to build and query maps.
- Documentation in English and Chinese.
- `bench/reproduce.py` recomputes the README results from the recorded sessions, and with `--full` runs the whole experiment again.

### Changed

- `search` starts with the statements that answer the question best, whichever node they belong to.

### Fixed

- Neighbouring spreadsheet columns no longer get each other's formula. Maps built before this fix can contain wrong formulas; run `deepontology build` to read the affected spreadsheets again.
