# Contributing

**English** · [简体中文](docs/zh-CN/contributing.md)

Issues and pull requests are welcome, in English or Chinese. 欢迎用中文提 issue 和 PR。

## Good first contributions

- **Incorrectly parsed files.** Create a small file with fictional data that reproduces the problem and add it as a test.
- **Another language.** The interface and prompts exist in English and Chinese. Interface text is translated in `src/deepontology/locale/`, prompts live in `src/deepontology/build/prompts/`. Please open an issue first, so we can agree on the approach.
- **Results from another workspace or model.** The main benchmark covers only the operations workspace. Small earlier experiments used a logistics workspace. So far we have tested one model. Negative results are just as useful.

## Set up

```bash
uv sync --extra vector --group bench
uv run pytest -q                                   # no API key needed
uv run ruff check && uv run ruff format --check && uv run mypy
```

For a guide to the source tree and instructions on writing a map by hand, see [docs/development.md](docs/development.md).

## Before you open a pull request

1. Keep it to one topic, and say what was wrong and how you know it is fixed.
2. Add a test that fails without your change.
3. Update the document that describes the behaviour, and [CHANGELOG.md](CHANGELOG.md) if users will notice.
4. Never commit real company files, keys or `.deepontology/` folders. All examples are fictional.

## Rules the code keeps

- A statement without a quotation from a file does not enter the map.
- Agent tools are read-only and flag incomplete lists or results.
- Users see an estimate before any tokens are spent.
- Benchmark numbers come with intervals, limits and raw data. A change that touches prompts or ranking should say what was measured and what was not.
