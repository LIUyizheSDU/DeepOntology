# Development

**English** · [简体中文](zh-CN/development.md)

```bash
uv sync --extra vector --group bench     # install all dependencies
uv run pytest -q                         # run tests without a key
uv run ruff check && uv run ruff format --check && uv run mypy
python docs/assets/draw.py               # redraw the README diagrams and results chart
uv run python bench/reproduce.py         # check the README numbers against the recorded sessions
```

Tests for vectors are skipped if you install without `vector`.

## Retrieval performance

An open read-only map loads the name table on first use and remembers the row ID range of each FTS field on the first single-field search. Compilation writes units in groups, so a range narrows the scan. The query still filters by field and uses the same global BM25 weights and tie breaker. Checking whether a word occurs stops at the first match.

During `search` and `overview(task)`, the first freshness check of a path applies to that request only. A file edited during a request is checked again on the next call that uses it. For benchmarks, report the first call separately from repeated queries on an open map.

## Redraw the pictures and the film

`docs/assets/draw.py` draws the cards, the results chart and the diagrams in the README. The benchmark numbers come from `bench/results/n2.json`.

The film, the animation at the top of the README and the social preview image all use the same HTML canvas in `docs/assets/film/`. `film.js` defines the storyboard and `world.js` draws the desk and the map above it. `kit.js` draws the pages, notes and agent. `copy.js` contains all the text. `score.py` synthesizes the music and mixes in recorded sound effects from `sfx/`. File names, rules and totals come from the bundled example. Every frame depends only on its time, so rendering twice gives the same pictures.

```bash
cd docs/assets/film
node render.mjs watch                               # play it in a browser; ?mode=film|hero|social&lang=en|zh
node render.mjs hero en frames                       # the animation at the top of the README
uv run --no-project --with pillow --with numpy webp.py frames ../hero-en.webp
uv run --no-project --with numpy --with scipy score.py score.wav
SCORE=score.wav node render.mjs film en ../film-en.mp4
```

The top of `render.mjs` lists the Node packages it needs. They are not dependencies of this project. Upload `social-preview.png` by hand in the settings of the GitHub repository.

## Text in two languages

Chinese sentences in the code are the keys of `src/deepontology/locale/en.json`. `t()` returns a text in the language of the interface, `w()` in the language of the map, and `pick()` chooses between a Chinese and an English pattern. The tests fail when a text has no translation or its placeholders differ. The texts of the web page have their own list in `ui.html`.

To rebuild the bundled examples, copy `src/deepontology/example/<language>/workspace` elsewhere, build a map there and put its `graph.json` next to `workspace`.

## Publish a release

1. Set the version in `pyproject.toml`, update `CHANGELOG.md` and merge.
2. Push a tag such as `v0.1.0`. `.github/workflows/release.yml` builds the package, tries the demo from the built wheel and uploads it to PyPI.
3. `.github/workflows/pages.yml` publishes the online example whenever `main` changes.

The upload needs a [trusted publisher](https://docs.pypi.org/trusted-publishers/) on PyPI for this repository, with the workflow `release.yml` and the environment `pypi`. The online example needs GitHub Pages with “GitHub Actions” as its source.

## Write a map by hand

You can write a map without a model using the format in [model.md](model.md). See `examples/procurement/` for an example.

```bash
uv run deepontology check examples/procurement/graph.json
uv run deepontology compile examples/procurement/graph.json \
    --root examples/procurement/workspace --out .local/example.sqlite
uv run deepontology search "请购单超过5万谁审批" --map .local/example.sqlite # Who approves purchase requests over 50,000?
```

## Directory tree

```
.
├── README.md               English guide. See README.zh-CN.md for Chinese
├── docs/                   Design and reference docs (start at docs/README.md), Chinese versions in zh-CN/, README images and film in assets/
├── src/deepontology/
│   ├── model.py            Map document model and validation
│   ├── store.py            Compilation to a SQLite map and read-only access
│   ├── text.py             Tokenization (jieba) and token estimates
│   ├── locate.py           Source passage lookup by locator for handwritten maps
│   ├── search.py           Multichannel retrieval and ranking
│   ├── embed.py            Optional vectors, model management, indexing and nearest-neighbor queries
│   ├── views.py            Text output for the four interfaces
│   ├── contents.py         Contents of the main files and definitions of figures in overview
│   ├── disputes.py         Which side of an open contradiction to use for now
│   ├── files.py            Workspace file access by path
│   ├── tabular.py          Loading tabular files into SQLite for SQL queries
│   ├── mcp_server.py       MCP server
│   ├── ui.py, ui.html      Web interface with contradictions, test queries, the map and corrections
│   ├── i18n.py, locale/    Interface and map language, English texts
│   ├── cli.py              Command-line arguments and query commands
│   ├── manage.py           init, build, status, doctor, fix commands
│   ├── settings.py         auth, config, rule, files commands
│   ├── operators.py        What operator scripts import: Document, @operator
│   ├── operator_commands.py  operator commands
│   ├── credentials.py      Keys stored in the user directory
│   ├── jobs.py             Build locks, progress, background runs and stopping
│   ├── skill/              Skill for agents using the command line, one per language
│   ├── project.py          Finding .deepontology and handling exit codes
│   ├── clients.py          MCP configuration per client and skill installation
│   ├── corrections.py      Reading and writing manual corrections
│   ├── demo.py, example/   Bundled fictional workspace and prebuilt map, one per language
│   └── build/              Build pipeline
│       ├── inventory.py    Survey and exclusion rules
│       ├── parsers.py      Parsers for each format
│       ├── operators.py    Load, approve and run operators
│       ├── tables.py       Table region detection and column statistics
│       ├── segment.py      Segmentation and stable passage IDs
│       ├── content.py      Parse results for a single file
│       ├── sketch.py       Estimated overlap between two texts
│       ├── grouping.py     Candidate series, versions, excerpts and copies
│       ├── state.py        Build state and cache
│       ├── pipeline.py     Steps without a model, incremental updates and build reports
│       ├── enrich.py       Coordination of model steps
│       ├── guidance.py     User preferences and file rules
│       ├── progress.py     Progress display and logging
│       ├── work.py         Shared passage index, result storage and error handling for model steps
│       ├── vision.py       P1 Image and scanned page transcription
│       ├── relations.py    P3 File relation decisions
│       ├── cards.py        P2 File cards, P4 folder summaries, P5a/P5b skeleton
│       ├── select.py       Selection and budget
│       ├── extract.py      P6 Text extraction, P8 checking
│       ├── columns.py      P7 Table interpretation
│       ├── lookup.py       Additional material from references, search and column names
│       ├── quotes.py       Quote and number checks
│       ├── policies.py     P2b File provenance, P11 policy comparison
│       ├── tidy.py         P12 Merging statements with duplicate meanings
│       ├── review.py       P13 Reviewing contradictions against the files
│       ├── merge.py        P9 Entity merging, P10 conflicts, manual corrections
│       ├── assemble.py     Map export and stable node ID assignment
│       ├── config.py       Model and task settings
│       ├── llm.py          Model calls
│       ├── schemas.py      Output formats for 14 tasks
│       └── prompts/        Prompts for 15 tasks, English versions in en/
├── examples/procurement/   Fictional example with map JSON and workspace files
├── examples/build.toml     Sample build configuration
├── bench/                  Workspace-Bench scripts and results from two rounds (see bench/README.md)
└── tests/                  pytest
```
