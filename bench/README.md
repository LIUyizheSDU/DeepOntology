# Evaluate the map with Workspace-Bench

**English** · [简体中文](README.zh-CN.md)

Run the same tasks in two groups. One group gets the original workspace alone. The other also gets an MCP server for the map. Everything else stays the same. The tasks, prompts, runner, time limit and grader all come from the [official repository](https://github.com/OpenDataBox/Workspace-Bench). See section 8 of the [full report](../docs/report.html) for both rounds of results.

| File | Purpose |
| --- | --- |
| `run.py` | Prepare tasks, start sessions, grade answers and list scores by task |
| `gate.py` | Do the same, but start sessions only when the model service is healthy. Rerun tasks affected by slowdowns in matched pairs across both groups |
| `stats.py` | Paired comparisons and 95% intervals for pass rate, tokens and time |
| `common.py` | Configuration, directory layout and session log reading |
| `settings.example.toml` | Sample configuration. Copy it to `settings.toml` and fill it in |
| `mcp.patch` | The only change to the official runner, one line to connect the MCP server |
| `Dockerfile`, `requirements.txt` | Official image plus the Python environment for the MCP server, with the same versions as round two |
| `tasks_ops79.txt` | The 79 operations tasks in the main evaluation |
| `results/n1.json`, `n2.json` | Scores, tokens, time and tool call counts for each session in both rounds |

## Check the results without rerunning the tasks

```bash
uv run python bench/stats.py --from bench/results/n1.json    # round one, before optimization
uv run python bench/stats.py --from bench/results/n2.json    # round two, after optimization
```

## Rerun the evaluation

You need Docker and a model service compatible with the Anthropic API. **This costs money.** The 316 sessions in round two averaged about 2.94 million tokens each (mostly cache hits), plus usage for grading.

1. Prepare the official runner. Follow the official instructions to build the image and tag it `workspace-bench:local`.

   ```bash
   git clone https://github.com/OpenDataBox/Workspace-Bench .local/official
   git -C .local/official checkout 96cff9c883c2cac51ba96ddfa333b4f7acb307e3
   git -C .local/official apply "$PWD/bench/mcp.patch"
   docker build -t workspace-bench-kg:local bench
   ```

   Install the official runner’s Node dependencies in its `evaluation/` directory. See the official quick start.

2. Download the Chinese tasks and the workspace for the corresponding role from the [official dataset](https://huggingface.co/datasets/Workspace-Bench/Workspace-Bench).

3. Use this project to build a map of the workspace and add embeddings (see the root README). This produces `map.sqlite`. Keep tasks and grading criteria out of the workspace during the build.

4. Fill in the configuration and run the evaluation.

   ```bash
   cp bench/settings.example.toml bench/settings.toml
   export BENCH_API_KEY=...
   uv sync --extra vector --group bench
   uv run python bench/run.py prepare
   uv run python bench/run.py all --tag s1 --tasks 160 --reps 1    # try one task first
   uv run python bench/gate.py --tag r1 --reps 2 --jobs 30         # full run
   uv run python bench/stats.py --tag r1 --json bench/results/r1.json
   ```

After an interruption, rerun the same command to resume. Only server failures (a response cut short or a request missing conversation history) trigger automatic retries. Poor answers do not trigger retries.

## Notes

- `run.py` currently supports only the operations role’s workspace directory name and Chinese tasks.
- The same model answers and grades the tasks. Scores are not directly comparable with the official leaderboard.
- Keep `settings.toml` out of version control. Keys come only from environment variables.
