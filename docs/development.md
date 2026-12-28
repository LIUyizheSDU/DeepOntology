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
│   ├── files.py            Workspace file access by path
│   ├── tabular.py          Loading tabular files into SQLite for SQL queries
│   ├── mcp_server.py       MCP server
│   ├── ui.py, ui.html      Web interface with a two-level map, task trials and corrections
│   ├── cli.py              Command-line arguments and query commands
│   ├── manage.py           init, build, status, doctor, fix commands
│   ├── settings.py         auth, config, rule, files commands
│   ├── credentials.py      Keys stored in the user directory
│   ├── jobs.py             Build locks, progress, background runs and stopping
│   ├── skill/              Skill for agents using the command line
│   ├── project.py          Finding .deepontology and handling exit codes
│   ├── clients.py          MCP configuration per client and skill installation
│   ├── corrections.py      Reading and writing manual corrections
│   ├── demo.py, example/   Bundled fictional workspace and prebuilt map
│   └── build/              Build pipeline
│       ├── inventory.py    Survey and exclusion rules
│       ├── parsers.py      Parsers for each format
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
│       ├── merge.py        P9 Entity merging, P10 conflicts, manual corrections
│       ├── assemble.py     Map export and stable node ID assignment
│       ├── config.py       Model and task settings
│       ├── llm.py          Model calls
│       ├── schemas.py      Output formats for 14 tasks
│       └── prompts/        Prompts for 14 tasks
├── examples/procurement/   Fictional example with map JSON and workspace files
├── examples/build.toml     Sample build configuration
├── bench/                  Workspace-Bench scripts and results from two rounds (see bench/README.md)
└── tests/                  pytest
```
