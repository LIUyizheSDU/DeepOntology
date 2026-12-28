# Update, correct and troubleshoot

## Update

```bash
deepontology status --json
deepontology build --dry-run --json
```

`changes` lists file changes the map does not reflect yet, `settings_changed` says whether settings changed, and `corrections_pending` counts corrections that have not taken effect. An update uses the same command as the first build and processes only what changed. It also needs an estimate and consent first. When the estimate is 0 tokens, you can run `deepontology build --yes` right away.

```bash
deepontology build --stop
```

This stops a running build. Finished work is kept.

## Settle contradictions

```bash
deepontology conflicts --json
deepontology fix prefer r_1a2b3c
deepontology fix both x_1a2b3c
```

`conflicts` lists statements that contradict each other, with the source on each side and the version agents use for now. Add `--all` to include pairs that may only differ. Which side holds is the user's decision: show both sides with their files and dates, then record the answer.

| Action | Purpose |
| --- | --- |
| `prefer` | This statement holds. Give its ID; the other side leaves the map with the next build |
| `both` | Both are right. Give the ID of the contradiction; it is no longer reported |

## Correct mistakes in the map

```bash
deepontology fix merge "Purchase request" Requisition
deepontology fix separate Expense "Expense form"
deepontology fix rename Request "Purchase request"
deepontology fix drop "Sample company"
deepontology fix wrong r_1a2b3c
deepontology fix current policies/purchasing-policy-v3.docx
deepontology fix list --json
deepontology fix undo 1
```

| Action | Purpose |
| --- | --- |
| `merge` | Two nodes are the same thing. The first name is kept |
| `separate` | Two nodes are different things and must not be merged |
| `rename` | Change a name |
| `drop` | Remove a node |
| `wrong` | This statement is wrong. Give its ID, shown by `deepontology get NODE_ID --json` |
| `current` | Which of several versions is in force |

- Arguments can be names or IDs. Corrections take effect with the next build and stay in force.
- Check the source with `read` before you mark something as wrong. If the source itself is wrong, change that file instead of the map.
- Do not edit `map.sqlite` or `graph.json`. The next build overwrites them.

## Troubleshoot

| Symptom | What to do |
| --- | --- |
| Exit code 4 | The user has to approve the cost. Add `--yes` or `--max-tokens N` |
| No key | Ask the user to run `deepontology auth set` in their own terminal |
| Another build is running | `deepontology status` shows its progress |
| The model service fails or is very slow | Check with `deepontology doctor`, lower `models.default.concurrency`, then run the build again; it resumes |
| A file has no content | `deepontology files PATH`. doc and ppt need LibreOffice, scans need a model that reads images |
| An important file was not read closely | `deepontology rule add PATH --read full` |
| You need the full error message | Put `DEEPONTOLOGY_DEBUG=1` in front of the command |

`.deepontology/report.md` lists excluded files, contradictory statements, conclusions that failed the check, and usage per step.

Exit codes: 0 success, 1 error, 2 invalid arguments, 3 no map yet, 4 the user has to approve the cost.
