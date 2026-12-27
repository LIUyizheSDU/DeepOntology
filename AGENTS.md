# Notes for coding agents

DeepOntology turns a folder of office files into one SQLite map with quoted sources, and serves it through four read-only MCP tools and a command line. To *use* a map, read `src/deepontology/skill/SKILL.md`. This file is for changing the code.

## Commands

```bash
uv sync --extra vector --group bench
uv run pytest -q                       # everything runs without a key or network model
uv run pytest -q tests/test_search.py  # one area
uv run ruff check && uv run ruff format --check && uv run mypy
uv run deepontology demo --no-ui       # prepares the example and prints the path of its map
```

## Where things are

- `views.py` writes every tool answer; `search.py` ranks; `tabular.py` and `files.py` read files.
- `build/pipeline.py` runs the steps without a model, `build/enrich.py` those with one. Prompts are in `build/prompts/`.
- `docs/development.md` lists every module, `docs/build.md` explains every step.

## Conventions

- Tool output and prompts are Chinese; code, comments and commit messages are English.
- Documents exist twice: English in `docs/`, `bench/` and the root, Chinese in `docs/zh-CN/`, `bench/README.zh-CN.md` and `README.zh-CN.md`. Change both.
- `mypy` is strict. Tests use made-up files and a fake model; do not add tests that call a real one.
- When the parsing of a format changes, raise `PARSER_VERSION`, or old results stay cached.
- When tool output changes, update `mcp.md` in both languages, the skill, both READMEs and the terminal picture in `docs/assets/draw.py`.

## Do not

- Run `deepontology build` with a model on your own: it costs money and sends file contents away. `--dry-run` is free.
- Delete `state.sqlite`. It holds the paid work that updates build on.
- Loosen the quote checks to make a result look better.
