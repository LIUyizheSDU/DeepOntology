# Command line

**English** · [简体中文](zh-CN/cli.md)

Run `init` and then `build` in your workspace. After that, all commands look for the map by walking up from the current directory, just like git. From elsewhere, use `deepontology -C workspace command`.

| Command | Purpose |
| --- | --- |
| `demo` | Open the bundled example without a key. `--lang en` or `--lang zh` picks the English or Chinese one, `--export page.html` writes it as one offline web page |
| `init` | Generate a configuration. In a terminal, answer each prompt. In scripts, use options such as `--base-url --model --about --focus` or `--no-model`. `--lang` sets the language of the map, otherwise the build decides it from the files |
| `auth set`, `list`, `remove` | Store model service keys shared across workspaces |
| `config list`, `get`, `set`, `add`, `unset`, `path` | View and edit settings. See [customize.md](customize.md) |
| `rule add`, `list`, `remove` | Specify how to handle particular files. See [customize.md](customize.md) |
| `operator new`, `add`, `test`, `trust`, `list` | Read further formats with your own scripts or commands. See [operators.md](operators.md) |
| `files [scope]` | See which files get a close reading, which are searchable only and which are excluded, and why |
| `build` | Build the map. Subsequent runs process only changes to files, settings and corrections. Use `--dry-run` for an estimate, `--detach` to run in the background and `--stop` to stop |
| `status` | See what the map contains, which changes to files, settings or corrections are pending and the progress of a running build |
| `doctor` | Check the installation, configuration and model service. Sends a very small request unless you pass `--offline` |
| `install client` | Connect `claude-code`, `cursor`, `vscode`, `gemini` or `codex`. Use `skill` to teach agents to build, query and maintain maps |
| `ui` | Settle contradictions, test what agents receive and browse the map in a browser. `--ask "question"` puts example questions on the home page |
| `conflicts` | List contradictory statements that wait for a decision, with the version agents use for now. `--all` includes those that may only differ |
| `overview [task]` | List folders, files, caveats and nodes that may help with a task |
| `search question` | Look up a specific question |
| `get ID` | View a node, relation or business domain |
| `read path` | Read a file or use `--sql` to query tables. A folder or wildcard lists files. Add `--sql` to query their tables together |
| `fix ...` | Correct the map with `merge`, `separate`, `rename`, `drop`, `wrong`, `current`, `list` or `undo`. Settle a contradiction with `prefer` or `both` |
| `serve` | Run the MCP server. The client starts it |
| `check`, `compile`, `embed`, `models` | Work with handwritten maps and semantic models. See [development.md](development.md) and [search.md](search.md) |

Add `-h` to any command to see all arguments.

## Language

Commands, the web page and error messages follow your system language, in English or Chinese. To choose, set `DEEPONTOLOGY_LANG=en` or `DEEPONTOLOGY_LANG=zh`. The web page also has its own switch.

A map has its own language, which decides how statements are worded and what agents receive. See [customize.md](customize.md#language-of-the-map).

## File locations

All outputs go in the workspace’s `.deepontology/` directory. Other files stay unchanged.

| File | Contents |
| --- | --- |
| `config.toml` | Settings. See [examples/build.toml](../examples/build.toml) for all options |
| `map.sqlite` | The map. Queries need only this file |
| `state.sqlite` | Build state and cache. Deleting it forces a rebuild from scratch |
| `report.md` | Excluded files, contradictory claims, discarded conclusions and usage |
| `corrections.json` | Manual corrections |
| `progress.json`, `build.log` | Latest build progress and background build output |

By default, `.deepontology/.gitignore` ignores the entire directory because the map contains original workspace text. Builds automatically skip this directory too. To store outputs elsewhere, use `build workspace --state directory`. For queries, use `--map map` or set `DEEPONTOLOGY_MAP`.

## Keys

```bash
deepontology auth set deepseek                    # hides input
deepontology auth set DEEPSEEK_API_KEY --from-file file
```

Keys go in `~/.config/deepontology/credentials.json`, readable only by you, outside the workspace. The name matches `api_key_env` in the configuration. `deepseek` is shorthand for `DEEPSEEK_API_KEY`. An environment variable of the same name takes precedence. You cannot pass a key directly as an argument because it would remain in shell history and agent transcripts. Set `DEEPONTOLOGY_HOME` to change the storage location.

## Cost

`build --dry-run` makes no model calls. It reports how many files need organizing and estimates tokens for close reading. On the first build, the amount of close reading is unknown until organization finishes, so you get only an upper bound.

`build` pauses twice for approval. Before the first model call, it gives an upper bound for organizing the material. After selection, it gives another estimate. Estimates are based on token usage from several real builds and may be off by tens of percent.

- `--yes` skips the prompts.
- `--max-tokens N` stops if the close reading estimate after selection exceeds N. Actual token usage can exceed this limit.
- `--until plan` stops after selection so you can check the scale first.
- Without approval or when `--until` stops a build early, the existing complete map stays intact.
- After an interruption, rerun the same command to resume. You pay nothing more for completed work.

## Background builds

```bash
deepontology build --detach --max-tokens 5000000
deepontology status
deepontology build --stop
```

Background builds that use a model cannot ask for cost approval, so specify `--yes` or `--max-tokens` up front. In `status --json`, `build.state` has five possible values, `running`, `done`, `needs_approval`, `failed` and `stopped`. Only one build can run per workspace at a time.

## Agent skill

```bash
deepontology install skill                  # writes to .claude/skills/ for Claude Code and Cursor
deepontology install skill --to agents      # writes to .agents/skills/ for Codex and Cursor
deepontology install skill --user           # installs for the current user across all projects
```

The skill teaches agents how to query, build maps for users, set rules and make corrections. It explains which actions need prior consent. You can install it before you have a map.

## For scripts and agents

- Results go to stdout. Progress and prompts go to stderr.
- `overview`, `search`, `get`, `status`, `doctor`, `init`, `build`, `files`, `config list`, `rule list`, `auth list`, `conflicts` and `fix list` support `--json`.
- Pass long tasks through stdin with `deepontology overview - < task.txt`.
- Errors give one line for the cause and one for a suggestion. Set `DEEPONTOLOGY_DEBUG=1` for the full traceback.

| Exit code | Meaning |
| --- | --- |
| 0 | Success |
| 1 | Error |
| 2 | Invalid arguments |
| 3 | Missing configuration or map. Run `init` or `build` first |
| 4 | Cost approval missing or declined, operators not approved yet, or the close reading estimate exceeds `--max-tokens` |
