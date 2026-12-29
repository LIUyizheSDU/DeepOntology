# First build

## 1 Find out what is needed

First confirm which folder it is. Do not ask about anything you can tell from the conversation or the folder. Ask the rest in one go:

- Whose workspace is it, and what do they do?
- What will be looked up most often, such as approval limits or metric definitions?
- Are there files that must not be sent to an external model?
- Which model service should be used? You need its address and a model name, and it must be compatible with the OpenAI API.

## 2 Create the configuration

```bash
deepontology init WORKSPACE --base-url https://api.deepseek.com --model deepseek-flash --vision --about "Operations team of a lighting company" --focus "approval limits" --focus "metric definitions"
```

- Write `--vision` only if the model can read images. Without it, scans and pictures are not transcribed.
- `--api-key-env` is the name of the key, `DEEPSEEK_API_KEY` by default.
- `--lang en` or `--lang zh` sets the language of the map. By default it is decided from the files.
- An existing configuration is not overwritten. Use `deepontology config set`, and avoid `--force`.

## 3 Ask the user to store the key

```bash
deepontology auth list --json
```

If `source` is empty for the key you need, ask the user to run this **in their own terminal**. The input is not shown:

```bash
deepontology auth set DEEPSEEK_API_KEY
```

If the user says the key is already in a file, you can run `deepontology auth set DEEPSEEK_API_KEY --from-file PATH`. It does not show the contents.

Then check the connection, which sends one very small request:

```bash
deepontology doctor --json
```

## 4 Set the file rules

Name the files that must not be sent, the especially important ones and the useless ones now. See [customize.md](customize.md). Files that must not be sent have to be set before the build.

## 5 Estimate, and let the user decide

```bash
deepontology -C WORKSPACE build --dry-run --json
```

This calls no model. If the workspace has operators, it runs them, so get consent first. Tell the user:

- `files`, `not_sent`, `excluded`: how many files take part, how many are not sent, and what is left out;
- `unsupported`: formats that cannot be read, with the number of files. If they hold business content, ask whether to write an operator, see [operators.md](operators.md);
- `organize_tokens`: the most tokens the first stage, organising the files, can use;
- `read_tokens`: the estimate for close reading. It is empty for a first build because it is known only after organising; in that case give `most_tokens` as the limit for the whole build;
- these are rough estimates that can be off by tens of percent. Ask the user to check the price per token themselves; do not guess it.

If it costs too much, use rules to make less important folders searchable only, or lower `limits.extract_tokens` (the most source text read closely), then estimate again.

## 6 Build

Once the user agrees, run it in the background so that it does not block the terminal:

```bash
deepontology -C WORKSPACE build --detach --max-tokens 5000000 --json
```

- `--max-tokens N`: a second estimate is made before close reading, and the build stops if it is above N. Use the number the user agreed to. It is compared with the estimate and is no hard limit.
- `--yes`: no limit. Use it only when the user clearly said so.

```bash
deepontology -C WORKSPACE status --json
```

Look at `build`: while `state` is `running`, it has `step`, `done`, `total` and `tokens`. A large workspace can take hours. Do not check often; do something else in the meantime.

| `build.state` | What to do |
| --- | --- |
| `done` | Finished |
| `needs_approval` | The estimate is above the limit. Read `message`, ask the user, then run it again; it resumes |
| `failed` | Read `message` and `.deepontology/build.log`, and see [maintain.md](maintain.md) |
| `stopped` | It was interrupted. Run the same command again to resume; finished work is not paid for twice |

## 7 Look at the result and connect a client

```bash
deepontology -C WORKSPACE files --json
deepontology -C WORKSPACE overview "a real task of the user"
deepontology -C WORKSPACE install claude-code
```

- Try one or two real tasks. If an important file does not show up, set a rule to read it closely and update the map.
- If `deepontology conflicts` lists contradictions, show them to the user. See [maintain.md](maintain.md).
- `install` supports `claude-code`, `cursor`, `vscode`, `gemini` and `codex`. It writes the client's configuration file in the workspace and keeps what is already there. The client reads it after a restart.
- `deepontology ui` shows the map in a browser. Ask the user to run it themselves.
