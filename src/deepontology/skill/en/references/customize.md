# Customize for the user

Every change takes effect with the next build. Run `deepontology build --dry-run --json` first to see how much is redone. Only the affected parts run again.

## Say what matters

```bash
deepontology config set guide.about "Operations team of a lighting company: purchasing, warehousing and customer service"
deepontology config add guide.focus "approval limits" "metric definitions"
deepontology config add guide.skip "campaign copy"
deepontology config set guide.terms.GMV "includes refunds, excludes shipping"
deepontology config list --json
```

| Option | Effect | Redone after a change |
| --- | --- | --- |
| `guide.about` | Shapes the business domains and the cards of new files | Nothing by itself. Add `--refresh-skeleton` to redraw the domains |
| `guide.focus` | Reads matching passages first and reminds the model to extract everything about them | Matching passages |
| `guide.skip` | Skips passages that cover nothing else | Matching passages |
| `guide.terms` | What an internal term means; the map follows it | Passages and tables with the term |

- `focus` matches passages by their words. Use the business term (“approval limits”), not “important content”. `.deepontology/report.md` lists subjects that matched nothing.
- To save money, making files searchable only works better than `skip`.
- These settings change what is read and how it is understood. Every statement in the map still needs a source, so they cannot add a rule that no file contains.

## Choose how certain files are handled

```bash
deepontology rule add "regulations/**" --read full --type policy --note "National standard, mandatory"
deepontology rule add "orders/*.xlsx" --note "One order per row, amounts in thousands of dollars"
deepontology rule add "archive/**" --read search
deepontology rule add "hr/**" --no-send
deepontology rule list --json
deepontology rule remove 2
```

Patterns use `.gitignore` syntax. Several rules can match one file: for the same option the last rule counts, and notes are combined. After you add a rule, the command says how many files match. If it says 0, check the pattern.

| Option | Meaning |
| --- | --- |
| `--read full` | Read all of it closely, without the limit per file, even if it counts as external material |
| `--read search` | No close reading. The file can be found and keeps its one-sentence description |
| `--read ignore` | Leave it out completely. It cannot be found |
| `--read auto` | Let the program decide again, as an exception to a broader rule |
| `--type`, `--authority` | Replace the model's judgement of the file's type and authority |
| `--note` | A fact the file does not state. The model is told, and the file's description shows it as a “note by the user” |
| `--no-send` | Never send it to the model during a build. It is only indexed locally |

Explain `--no-send` to the user clearly:

- Identical copies are not sent either, but **similar files stored elsewhere are not protected automatically**. They need their own rule.
- It covers builds only. When an agent later opens these files with `search` or `read`, the contents reach the agent's own model. For files that no agent may see, use `--read ignore` and move them out of the workspace.
- If you set it after a build, what was sent before cannot be taken back.

Afterwards, check that `treatment` is `private` for these files in `deepontology files --json`. Do not test it with `search` or `read`, which would bring the contents into your own model.

## See how each file is handled

```bash
deepontology files --json
deepontology files regulations --all
deepontology files --only search
```

`treatment` is `read` (closely read; `why` gives the share and why the rest was not read), `search`, `private`, `copy`, `unreadable`, `new` or `ignored`. When the user asks why the map lacks something from a file, look here first.
