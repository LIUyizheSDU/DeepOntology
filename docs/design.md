# Design notes

**English** · [简体中文](zh-CN/design.md)

## The problem

When an agent answers business questions in an unfamiliar company workspace with thousands or tens of thousands of files (policies, ledgers, reports, minutes, templates and more), three problems cost the most time and cause the most errors.

1. **Finding the files.** The agent has no idea which files matter. The question says “requisition form” and the files say “purchase request”.
2. **Getting the full picture.** The agent finds one file but misses an exception, a metric definition or a gap in the data in another file.
3. **Knowing what to trust.** A policy has several versions, or the rules are scattered across meeting minutes.

The v2 knowledge graph, or map, addresses all three. It organizes business concepts and their relations under consistent names. It attaches rules, definitions and caveats to the relevant concepts. Each statement points to a readable source passage, and the map marks the authoritative version.

The main use case is **Workspace-Bench**. Since agents use the same map to answer many questions about each workspace, the extra build cost is worthwhile.

## Design principles

1. **The map contains only nodes and relations.** Nodes represent business objects such as entities, processes, metrics, roles and events. Relations connect nodes. Everything else is a field on a node or relation.
2. **Statements belong to nodes or relations.** Rules, metric definitions, procedures, caveats and general definitions are all notes distinguished by `type`. They have no separate nodes.
3. **Evidence has its own layer.** Files (source) and passages (segment) sit outside the business nodes. Nodes, relations and notes reference passages through `evidence` and link to whole files or groups of files through `files`.
4. **Claims must be verifiable.** A `verified` note must include a quote from the source. Rules and metric definitions without evidence trigger warnings.
5. **Keep the interface small and stable.** Agents use just four read-only tools for an overview, search, inspection and reading sources. Each tool limits output length and suggests what the agent can do next.
6. **Vectors are optional.** Without vector dependencies or model downloads, everything works except the semantic matching channel.

## Key decisions

| Question | Decision | Reason |
| --- | --- | --- |
| Node types | 7 possible values for kind (entity, process, metric, role, event, document, concept) | kind affects only display and filtering. The structure stays the same. Rules and similar statements are no longer node types |
| Hierarchy | One level of business domains (domain) for navigation only | The first version skips multilevel classification. Domains roughly match top-level directories or business areas. `shared` marks domains used across areas, such as organizations and people |
| Linking files and nodes | Passage evidence (`evidence`) plus file links (`files`, with wildcard support) | Entire files can be relevant to a node, such as a set of monthly reports. Citing each passage would be tedious |
| Data location | A node’s `data` field records the data file, table name, header row and row count. A property’s `column` identifies the corresponding column | Agents doing their own calculations know which file to open and column to read |
| Multiple versions | Files record `version_group` and `authoritative` | Search and inspection identify the authoritative version |
| Reading part of a file | The `read` tool reads a specific part of a source by passage ID (a page, several lines or a table region) | Agents can read just the part relevant to the business question. Palantir’s Action writes data, a capability v2 doesn’t need. Notes of type `procedure` describe procedures |
| Storage | Compile to one SQLite file with FTS5 for full-text indexing and sqlite-vec for vector indexing | Distribute by copying one file. No server process required |
| Whether to rewrite | Rewrite from scratch instead of modifying v1 | Both the v1 data model and build pipeline need replacing. Changing them in place costs more. We keep v1 separately for comparison |

## Relationship to Palantir’s ontology

The design borrows several core ideas from Palantir’s ontology, including object types, mappings between properties and data sources, links between objects and traceable origins for objects. We left out the following features.

- **Action (writes)**. The v2 map is read-only and leaves business data unchanged.
- **Functions, permissions and writing back to data sources**. These enterprise platform features fall outside the current scope.
- **Object instances**. Palantir object types correspond to v2 nodes. Individual rows (each purchase request) stay in the original data files outside the map. Find them through `data` and `column`.

## Data flow

```
Workspace files
   │  deepontology build (survey, parsing, segmentation and grouping implemented, see build.md)
   ▼
Map JSON (nodes and relations extracted by the build pipeline or written by hand)
   │  deepontology check / compile
   ▼
Map file map.sqlite (map + name table + full-text index + passage text cache)
   │  deepontology embed (optional)
   ▼
map.sqlite + vector index
   │  deepontology serve
   ▼
MCP: overview / search / get_node / read
```

The compiler reads each passage using its locator, stores the text in the map and records file size and modification time. If a file changes later, `read` warns that the file has changed since the build.

## Building the map

See [build.md](build.md) for the full pipeline design. Here are the key decisions.

| Question | Decision | Reason |
| --- | --- | --- |
| How to support tens of thousands of files | Parse, segment and index all files. Use model extraction only on important passages | The number of business concepts determines map size, independently of file count |
| Custom code or framework | Write the pipeline ourselves. Use existing libraries for parsing, storage and model SDKs | The pipeline needs to handle file series, distinguish versions and verify quotes. We found no support for them in existing GraphRAG-style frameworks |
| Whether to use an agent | The program calls the model in a fixed sequence. The model can make limited requests for more material | Predictable coverage and cost, easy caching and resumption |
| Who decides whether files are versions or a series | Code finds candidates. The model decides. Handle each file separately when uncertain | Manual review found only 5 plausible groups among 24 groups classified as versions by rules |
| GPU required? | No. CPU and model APIs only | Easy to use directly once open sourced |
| One-off or incremental builds | Extract each file separately and keep results long term. Merge them into the map on each build | Supports parallel work and precise removal of contributions when files change or disappear |

## Work still to do

1. **More evaluation**. On 79 validation questions in the operations workspace, the pass rate rose 3.6 points and total tokens rose 7.5%. Both changes fall within the range of variation (see build.md). The main benchmark covers only the operations workspace. Small earlier experiments used a logistics workspace. We have yet to test other models or compare with methods such as LightRAG.
2. **Audio and video transcription**.
3. **Find synonymous entities with vectors**. Merge candidates currently depend only on names and aliases.
4. **Use an agent to find omissions**. First see what the evaluation missed, then decide whether an agent would help.
