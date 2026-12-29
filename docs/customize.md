# Customize a build

**English** · [简体中文](zh-CN/customize.md)

Build preferences and file rules go in `.deepontology/config.toml`. Corrections go in `.deepontology/corrections.json`. Edit the files directly or use commands.

| Goal | Where to write it | Command |
| --- | --- | --- |
| Explain your priorities and internal terms | `[guide]` | `deepontology config` |
| Specify how to handle certain files | `[[files]]` | `deepontology rule` |
| Correct an existing map, settle contradictions | `corrections.json` | `deepontology fix` or click in the web interface |

Run `deepontology build` again for changes to take effect. Use `build --dry-run` first to see how much work will repeat.

## Build preferences

```toml
[guide]
about = "Operations department of a lighting company, responsible for purchasing, warehousing and customer service"
focus = ["Approval authority and amount thresholds", "Metric definitions"]
skip = ["Event promotions"]

[guide.terms]
"GMV" = "Includes refunds, excludes shipping"
```

| Option | Effect | Work repeated after a change |
| --- | --- | --- |
| `about` | Helps define business domains, select core entities and write file cards for new files | Nothing automatically. Add `--refresh-skeleton` to redefine domains |
| `focus` | Moves relevant passages to the front of the close reading queue and reminds the model to extract everything relevant | Relevant passages |
| `skip` | Skips extraction for passages devoted entirely to these topics | Relevant passages |
| `terms` | Gives the model internal definitions during extraction and table interpretation | Passages and tables containing the term |

**How the build identifies relevant passages.** A full-text search for each preference takes the top 40 passages, then drops those with fewer than half the keywords. Use specific business terms. Avoid vague phrases like “important content”. The report lists `focus` preferences that match no passages.

**How preferences affect the build.** Preferences affect only what to read and how to interpret names and units. The build ignores these preferences when it checks quotes and numbers and during verification (P8). Conclusions still need source evidence. Preferences cannot introduce rules absent from the files or relax the standards. The system discards conclusions that merely repeat user instructions so they won’t appear to come from a file.

**Why you can’t replace prompts directly.** Later code depends on the output specified in each prompt. Problems caused by edits can be hard to spot. Changing a prompt also invalidates the entire cache for that step. If necessary, edit `build/prompts/` in the source.

## File rules

```toml
[[files]]
match = "法规/**" # Regulations
read = "full"
type = "policy"
note = "Mandatory national standard"

[[files]]
match = "订单/*.xlsx" # Orders
note = "One order per row, amounts in tens of thousands of yuan"

[[files]]
match = ["人事/**", "薪资*.xlsx"] # Personnel, payroll
send = false
```

```bash
deepontology rule add "法规/**" --read full --type policy --note "Mandatory national standard" # Regulations
deepontology rule add "人事/**" "薪资*.xlsx" --no-send # Personnel, payroll
deepontology rule list
```

| Option | Values | Meaning |
| --- | --- | --- |
| `match` | `.gitignore` syntax | One or more patterns. Negation with a leading `!` is unsupported |
| `read` | `auto` | Let the program decide (default) |
| | `full` | Read everything closely without the per-file cap, including external material, code and every file in a series. The total budget still applies |
| | `search` | Skip close reading. The file remains searchable and keeps its file card |
| | `ignore` | Exclude from the build |
| `type` | `policy`, `template`, `record`, `report`, `minutes`, `example`, `draft`, `code`, `data`, `other` | Override the model’s file type decision |
| `authority` | `official`, `draft`, `personal`, `external`, `unknown` | Override the model’s assessment of authority |
| `note` | Text | Facts missing from the file. The model sees them and the file summary shows them as a user note. Only these files are reprocessed |
| `send` | `true`, `false` | `false` keeps contents and filenames from the model during builds |

- Several rules can match one file. Later values override earlier ones. Omitted options leave earlier values intact. The build combines notes (`note`).
- Even `full` skips rereading identical copies and confirmed older versions.
- Content from files skipped for close reading stays out of the map. The next build removes previous extractions. The cache remains so you can switch back without paying again.

### Scope of `send = false`

- These files are parsed locally and available through `search` and `read`. They skip all model steps and version comparisons with other files.
- If any identical copy has a no-send rule, none of the copies are sent. **Similar files elsewhere receive no automatic protection.**
- This applies only to builds. If an agent reads these files later, its own model sees the contents. Use `read = "ignore"` to hide them from the agent. If the agent can access the folder directly, move the files out too.
- Setting this after a build cannot recall what was already sent.

## Read more formats

For a format that is not built in, or files you want read differently, write an operator: a command that converts them, or a few lines of Python. See [operators.md](operators.md).

## Check the effect

```bash
deepontology files                 # close reading, search only or excluded, and why
deepontology files 法规 --all       # Regulations
deepontology files --only search --json
```

## Language of the map

```toml
language = "en"   # or "zh"; decided from the files if left out
```

Set it with `deepontology init --lang en` or `deepontology config set language en`. The language decides which prompts the build uses, how it words summaries and caveats, and what agents receive. Quotes always stay in the language of the source. Changing it later makes the next build read everything again.

## Other settings

```bash
deepontology config list                                   # all options, including defaults
deepontology config set limits.extract_tokens 500000       # source text cap for close reading, the main cost factor
deepontology config add scan.ignore "归档/" "*.bak.docx"    # Archive folder
deepontology config unset limits.extract_tokens            # restore default
```

Edits preserve comments in the file. Invalid changes never get written. See [examples/build.toml](../examples/build.toml) for model settings, per-task adjustments and other options.
