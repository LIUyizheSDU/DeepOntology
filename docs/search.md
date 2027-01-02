# Retrieval and ranking

**English** · [简体中文](zh-CN/search.md)

The implementation lives in `src/deepontology/search.py`, with vector support in `embed.py`.

## Retrieval units

Compilation splits the map into searchable units and stores them in an FTS5 full-text index.

- **Node** names, aliases, descriptions, properties and data columns
- **Note** statement text, conditions, outcomes and exceptions (hits count toward the parent node or relation)
- **Relation** names of both endpoint nodes, relation name, description and join method
- **Passage** filename, heading path, summary and source text (up to 20,000 characters)

- **File** path, title, purpose and first 600 characters. Files in a series share a purpose
- **Folder** path, member filenames and their purposes. A folder of up to 40 files counts as one unit with its subfolders

The first four types answer questions. The last two only locate files. The two groups have separate quotas.

A separate name table stores names, aliases, property names, column names and filenames for exact matching. Chinese tokenization uses jieba. The dictionary includes workspace node names, aliases and property names as custom terms to keep them intact.

## Five channels

| Channel | Method | Weight |
| --- | --- | --- |
| exact | The query **contains** a node name or alias after normalizing character width, case and spaces. Two-character names count only in short queries. In long tasks, words like “channel” and “company” are ordinary terms | 2.0 and placement in tier 0 |
| attribute | The query contains a property name, column name or filename | 1.2 |
| fts | FTS5 BM25 with field weights of 8 for names, 3 for body text and 1 for source text | 1.0 |
| vector | Optional sqlite-vec cosine nearest-neighbor search, top 12 units | 1.0 |
| substring | A query term or identifier such as `PR-2024-004` or `emp_id` occurs in the name table | 0.7 |

## Fusion

1. **Tier 0 first.** Nodes with exact name or alias matches come first.
2. **Reciprocal rank fusion (RRF).** Each channel scores a target by its **best rank** using `weight / (10 + rank)`. Up to 2 more hits in that channel contribute 15% each. This keeps a node with many marginally relevant notes from rising to the top. K is 10 instead of the usual 60 because short candidate lists need more separation between ranks.
3. **Passage attribution.** When a passage matches, nodes and relations citing it also score, 3 ranks lower. The match explanation gives “Source ‘Title’ (passage ID)”.
4. **Small bonuses.** Nodes gain points for importance (core status, relation count, evidence count, note count and verification status). Verified nodes get a further small bonus. Once the current version is confirmed, passages from other versions get a small penalty.
5. **Cutoff.** After 3 results, hide results outside tier 0 that score below 35% of the highest score. Show up to 6 nodes, 4 relations and 4 passages. If the map has no nodes yet, passages can fill the overall result limit, with at most 3 per file.
6. **Collapsing results.** Omit only passages already cited by the opening statements. Previously, displaying a node hid any passage it cited. The displayed node might omit the passage’s content and lose the answer.

Ranking is fully deterministic. The same query always gives the same results.

### Opening statements

The ranking above picks nodes first and then statements within them. To catch answers on lower-ranked nodes, `rank_notes` also ranks statements across the entire map and shows the top 3 first.

- Sum `1 / (10 + rank)` for the top 60 full-text hits and top 40 vector hits.
- Add the share of question terms found in the statement, conditions, source title, section name and node name (weighted by rarity, ×0.08), plus the authority of the source (×0.02).
- Multiply unverified caveats by 0.75 and statements sourced only from older versions by 0.75.
- Drop results below 50% term coverage. Raise the threshold to 70% for external regulations, reference material, reports and similar sources. Annual reports and regulations cover so many topics that a low threshold yields irrelevant answers.

Another model wrote 90 questions from the sources without seeing the map. Direct answers rose from 74 to 79 and average length went from 641 to 655 tokens. For 20 questions with no answer in the workspace, the number that wrongly returned statements fell from 17 (30% threshold) to 5. We set the thresholds using these questions. Expect somewhat worse results on a different set.

The statement index also includes the entire source line containing the quote (up to 240 characters, excluded from semantic embeddings). Extraction often splits a single row in a table of standards into several statements. “Tier 2: resolve within 4 hours” omits “a small number of orders fail”, so a question about the situation misses it. When question terms appear only in the source line, the result includes that line at the end. On a newly extracted operations map, this change raised the count from 72 to 75 out of 90. The original map stayed at 79. Recompile older maps to get this part of the index.

On a different set held out from tuning (a sample of 200 files from the logistics workspace, 45 questions plus 15 with no answer), correct answers stayed at 42. Average length fell from 757 to 699 tokens. Among questions with no answer, the number that incorrectly returned statements rose from 0 to 1. Only the operations map showed an increase in questions answered.

The `search` tool further limits results to 4 nodes, 1 relation and 3 passages.

## Ranking files and folders

`overview` and `search` rank files the same way. They sum channel scores of `weight / (10 + rank)`.

| Channel | Method | File weight | Folder weight |
| --- | --- | ---: | ---: |
| name | Query terms occur in the path. Rarer terms carry more weight | 1.5 | — |
| card | Full-text search over file or folder units | 1.0 | 0.5 |
| text | Full-text search over passages, attributed to files | 0.5 | — |
| node | Files cited by relevant nodes | 0.5 | — |
| vector | Find the nearest files or folders using the whole task embedding | 1.0 | 0.5 |
| sentence | Split the task into sentences, search by vector for each and sum the scores | 1.0 | 0.5 |

A file earns 1 extra point if its normalized name without the extension has at least 4 characters and occurs in the normalized task. Folders gain normalized scores from the top 30 matching files, one per series. A matching normalized folder name of at least 2 characters earns a bonus that increases for matching parent names and decreases for shared folder names. A final discount based on file count, again with one per series, keeps large folders from always ranking first.

Long tasks often contain several requirements. A single embedding can obscure them all, so we split tasks into sentences. Of the 121 operations questions, 26 were used for development. On the other 95, vector search over file units performed best among individual channels (80% coverage in the top 12). Path matching reached 78% and full-text search 64%.

For each field, identical parts share a lookup but each occurrence still votes. When the only part equals the whole task, the smaller result list can reuse the larger one. A tie within the prefix or at its boundary triggers a separate lookup to preserve ordering. FastEmbed batches uncached parts in 16-character length buckets to limit padding. The full task is encoded separately. See the [MCP comparison](../bench/latency.md#vector-reuse).

## Repeated full-text queries

An open map keeps up to 64 ranked full-text lists in an LRU cache. A hit requires the same query expression, fields, row bounds, result limit and SQLite data version. Limits outside 1–360 and expressions longer than 4,096 characters bypass the cache. Commits from another connection invalidate both the cached rankings and the field ranges. This does not reload the graph. Reopen the map after replacing it.

File ranking reuses normalized paths, names and stems. Scoring reads only the indexed text when it does not use freshness. Source reads and existing change warnings still check the live file. Each request reuses its own query terms and renders a fresh response, including session-specific details. See the [paired measurements](../bench/latency.md#lexical-cache).

## Optional vector search

Each open vector index has its own in-memory LRU cache for the last 128 candidate lists with K from 1 to 64. The key includes the exact query embedding, requested fields, K and SQLite data version. A commit by another connection changes the version. Reopening the map creates a fresh index. Restart the service after replacing the map or changing the embedding model.

Hits skip the nearest-neighbor SQL. They return a new list and still run lexical retrieval, ranking, session handling and source checks. Empty results can be reused too. The cache does not persist across CLI processes. The size limit counts entries, so memory use varies with path and metadata lengths. See the [paired MCP measurements](../bench/latency.md#vector-cache).

Without vector dependencies, the other four channels work as usual. The output says “Semantic search disabled (reason)”.

```bash
uv sync --extra vector                          # install sqlite-vec and fastembed
deepontology models                             # check model status
deepontology models --download bge-small-zh     # download
deepontology embed --model bge-small-zh         # add vectors to the current workspace map
```

With vector dependencies installed, `build` runs this step automatically at the end and downloads the model on first use. Pass `--no-vector` to skip it.

`embed` creates a text “card” for each retrieval unit (name, body and first 400 source characters), computes its embedding and writes it to the map file. The map records the model and queries automatically load the same one. Specifying a different model disables semantic search and explains why. Embeddings are cached by (model, card text hash) in `~/.cache/deepontology/embeddings.sqlite`. Rebuilds reuse embeddings for unchanged units.

Indexing about 43,000 units in the operations workspace took about 2 minutes with bge-small-zh on 24 threads. On 2 cores, `search` takes about 0.3 seconds, `overview` about 1 to 2 seconds and server startup about 4 seconds.

| Model | Dimensions | Size | Details |
| --- | --- | --- | --- |
| `bge-small-zh` (default for Chinese maps) | 512 | About 0.1 GB | BAAI/bge-small-zh-v1.5, ONNX export by Qdrant, Chinese, CPU sufficient |
| `bge-small-en` (default for English maps) | 384 | About 0.1 GB | BAAI/bge-small-en-v1.5, ONNX export by Qdrant, English, CPU sufficient |
| `bge-m3` | 1024 | About 2.3 GB | BAAI/bge-m3, official ONNX, Chinese, English and other languages, better results |

Models run through fastembed (ONNX Runtime, CPU). Files live in `~/.cache/deepontology/models/<model-key>/`. Set `DEEPONTOLOGY_CACHE` to change the cache directory.

### Downloads on restricted networks

If you cannot reach Hugging Face directly, use these options.

- **bge-m3** is available from ModelScope. Set `https_proxy` first if you need a proxy.
  ```bash
  deepontology models --download bge-m3 \
      --mirror 'https://www.modelscope.cn/models/BAAI/bge-m3/resolve/master/onnx/{file}'
  ```
- **bge-small-zh and bge-small-en**. We could not find the ONNX files fastembed uses on ModelScope. Download the model on a machine with access to Hugging Face and copy its entire directory under `models/` over.

The downloader supports resuming interrupted downloads by writing to a `.part` file first. After downloading, we recommend comparing `sha256sum` with the LFS checksum on the HF page. Both models passed this check on 2026-12-21.

### Results on the example

On the fictional procurement example (37 retrieval units), indexing took about 1 second with bge-small-zh and about 7 seconds with bge-m3 (peak memory about 1.7 GB). Consider a question worded very differently from the source, such as “Something broke and needs urgent repair. Can I buy first and do the paperwork later?” Without vectors, the only hit was “Purchase request”. With bge-small-zh, “Purchase approval” ranked second and included the rule allowing purchases before paperwork for emergency repairs. With bge-m3 it ranked first. The example is too small to draw conclusions about performance. A full comparison would require Workspace-Bench.
