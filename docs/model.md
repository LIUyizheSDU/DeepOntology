# Map document format

**English** · [简体中文](zh-CN/model.md)

The source document for a map is a JSON file. `src/deepontology/model.py` defines and validates it. See `examples/procurement/graph.json` for a complete example.

```
Graph
├── workspace        Workspace name, introduction and language
├── domains[]        Business domains (navigation only)
├── nodes[]          Business nodes
│   ├── attributes[] Attributes that can map to data columns
│   ├── data[]       Files and tables that hold the data
│   ├── notes[]      Rules / metric definitions / procedures / caveats / definitions
│   ├── files[]      Related files in full (wildcards allowed)
│   └── evidence[]   Cited passages
├── edges[]          Directed relations between nodes (can also have notes and evidence)
├── sources[]        Files in the workspace  ┐
├── segments[]       Passages in the files   ┘ Evidence layer
└── disputes[]       Statements that contradict each other and wait for a decision
```

All IDs must be unique across the map. Nodes, relations, statements, passages and business domains share one namespace. IDs can contain only letters, digits and `_ . : -`. Recommended prefixes are `n_` for nodes, `e_` for relations, `r_` for rules, `s_` for passages and `D_` for business domains. Unknown fields raise an error so typos cannot pass unnoticed.

## Node

| Field | Description |
| --- | --- |
| `id`, `name` | Required. `name` is the standard business term |
| `kind` | `entity`, `process`, `metric`, `role`, `event`, `document` (form or document type) or `concept`. Defaults to `entity` |
| `former_ids` | IDs of nodes merged into this one. Looking up an old ID still finds this node |
| `domain` | ID of the business domain this node belongs to |
| `aliases` | Alternative names, former names and abbreviations. Search treats them like the name |
| `summary` | One sentence that appears in every list |
| `description` | Longer description shown only when viewing the node |
| `relevance` | `core` or `support`. Affects the order in the overview |
| `status` | `proposed` (default), `verified` or `disputed` |
| `attributes` | Attributes, described below |
| `data` | Data locations, described below |
| `notes` | Statements, described below |
| `files` | `{path, role, note}`. `path` can contain wildcards, as in `月报/2024-*.xlsx` (monthly reports) |
| `evidence` | `{segment, role, quote}` for cited passages |

Evidence `role` values are `defines` (definition), `rule`, `data`, `template` and `mentions`. The node view lists evidence in this order.

### Attribute

`{name, type, unit, values, column, key, description}`. Allowed `type` values are `text number money date datetime enum bool id ref other`. Set `column` to the corresponding column name in the data file so a search for that column finds the node. `key: true` marks the column as the primary key.

### Data location (DataRef)

`{files, table, header_row, rows, note}` tells the agent where to read data rows for this node. `files` accepts wildcards. `table` names the worksheet or table. Use `note` for data issues such as “PR-2024-006 has no amount.”

### Statement (Note)

| Field | Description |
| --- | --- |
| `type` | `rule`, `metric` (metric definition), `procedure`, `caveat` or `definition` |
| `text` | Write one clear, complete sentence |
| `condition`, `value`, `unit` | The condition and outcome of a rule. For example, “amount ≤ 5000” gives “head of the requesting department” |
| `exceptions` | Exceptional cases |
| `status` | Same as for nodes. `verified` requires at least one piece of evidence with a `quote` |
| `evidence` | Same as for nodes |

## Relation (Edge)

| Field | Description |
| --- | --- |
| `source`, `target` | Start and end nodes |
| `name` | Relation name read from the start node, as in “Purchase request **submitted by** Department” |
| `inverse_name` | Relation name read from the end node, as in “Department **submitted purchase requests**” |
| `category` | `part_of`, `references`, `participates`, `precedes`, `subtype_of`, `same_as`, `depends_on`, `other` |
| `cardinality` | `1:1`, `1:N`, `N:1`, `N:M` |
| `join` | How to join the data, for example `PurchaseRequest.RequestingDepartment = Department.Name` |
| `summary`, `status`, `notes`, `evidence` | Same as for nodes |

## Evidence layer

### File (Source)

`{path, role, domain, summary, title, applies, version_group, authoritative, parsed, issue, sha256, copies, series, operator}`

- `path` is relative to the workspace root. Absolute paths and paths containing `..` are invalid.
- `role` takes `policy`, `template`, `record`, `report`, `minutes`, `example`, `draft`, `code`, `data` or `other`.
- Give all versions of a file the same `version_group` and mark one `authoritative: true`.
- `title` is the formal title in the document. It takes precedence when the filename and contents disagree. For files with rules, use one sentence in `applies` to identify the issuer, who the rules cover and when they take effect.
- `operator` names the operator that read the file, see [operators.md](operators.md). It is empty for built-in readers.
- `parsed: false` means the file has yet to be parsed (for example, an audio recording). Give the reason in `issue`. The overview and searches with no results alert the agent that the map lacks the contents of these files.

- `copies` lists other paths with identical content. `series` is the group ID for files with the same structure and different contents that are valid at the same time. The build fills in both fields and `sha256`.

### Passage (Segment)

`{id, source, locator, title, heading_path, summary, parent, text}`

A passage is a unit of source material the agent can read in one `read` call. `locator` gives its position in the file. `parent` points to a higher-level passage such as a whole chapter. `text` can embed the text directly, for example a transcript of a recording. In that case the reader skips the locator.

The temporary reader in `locate.py` currently supports these locators.

| Locator | Applies to | Example |
| --- | --- | --- |
| `all` | Full contents of text files | `all` |
| `lines:A-B` | md, txt, code and similar files | `lines:16-21` |
| `rows:A-B` | csv (automatically includes the header and converts to a Markdown table) | `rows:1-6` |
| `sheet:name[!range]` | xlsx | `sheet:明细!A1:H40` (Details sheet) |
| `paragraphs:A-B`, `table:N` | docx | `table:2` |
| `slides:A-B` | pptx | `slides:3-5` |
| `pages:A-B` | pdf | `pages:12` |
| `json:/pointer` | json (JSON Pointer) | `json:/items/2` |

Passages from the build already include `text`, so the reader skips rereading them by locator. The locator tells the agent where the content appears in the file. It can combine several parts separated by semicolons, as in `paragraphs:13-15;table:2`. Compilation stores `text` in a separate table to avoid duplicating it in the map.

Table output is limited to 500 rows. Read paths must stay under the workspace root.

## Business domain (Domain)

`{id, name, summary, shared}`. Business domains are used only for the overview and navigation and play no part in reasoning. `shared: true` marks a common domain such as organizations or people that several domains reference.

## Contradiction (Dispute)

`{id, topic, kind, text, sides}`. `sides` holds two or more lists of statement IDs; statements on one side agree. `kind` is `conflict` when they cannot both hold and `unclear` when the files do not say why they differ. The build writes this list after a review of the files, see [build.md](build.md), and `deepontology conflicts` and the web page read it. The version to use for now is not stored. It is worked out when the map is read, see [mcp.md](mcp.md).

## Validation

Both `deepontology check graph.json` and `compile` run validation first.

**Errors** make the map unusable and require correction. They include duplicate IDs or file paths, references to missing business domains, nodes, passages, files or parent passages, paths outside the workspace, wildcards in `files` or `data` that match no files, and a `verified` statement without a quote.

**Warnings** allow use of the map but merit attention. They cover nodes missing a `summary`, names or aliases shared by multiple nodes, rules or metric definitions without evidence, parsed files that no node or passage references, and version groups with zero or multiple authoritative versions.

Compilation also reports files missing from the workspace (`missing source`) and passages it could not read (`segment error`, which gives exit code 1).
