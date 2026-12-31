# MCP startup and vector search latency

**English** · [简体中文](latency.zh-CN.md)

Local measurements for [issue #3](https://github.com/LIUyizheSDU/DeepOntology/issues/3). Reuse the server across tasks. For a persistent server, investigate repeated vector lookups on short questions and encoding on long tasks. The benchmark leaves production retrieval unchanged.

## Method

Revision `cdcc404`, Windows, Intel i9-14900HX, Python 3.12.16, SQLite 3.54.1, MCP 1.30.0, FastEmbed 0.10.0 and sqlite-vec 0.1.9. The default Chinese bge-small-zh model uses 512 dimensions and two CPU threads for queries. The demo has 25 mixed-format files and 342 units. The synthetic workspace has 1,500 short Markdown files on disk and 6,060 units with repetitive rules. Each pair uses copies of the same map with vectors added to one copy. The synthetic corpus differs from stage 1.

A real stdio MCP client starts the instrumented serve entry point. Three fresh processes per configuration run 31 sequential calls each, 372 total. Each starts with a search, then six short searches, six short overviews and three long overviews, each immediately repeated. Session state may change the response on repeat. The OS file cache remains warm and model files are local. This excludes agent inference, network, concurrency and retrieval quality.

## Results

All times in milliseconds. Each column shows a separate median. Total is the median of paired initialization and first search sums. Initialization includes process creation, imports, opening the map, attaching the index and the MCP handshake. First search includes initial tool discovery.

| Workspace | Vectors | Init | First search | Total to first result |
|---|---|---:|---:|---:|
| Demo | Off | 589.20 | 429.73 | 1,031.15 |
| Demo | On | 588.55 | 913.97 | 1,485.36 |
| Synthetic | Off | 584.43 | 442.21 | 1,026.54 |
| Synthetic | On | 682.89 | 977.05 | 1,671.47 |

On the synthetic map with vectors, imports took 501.71, map opening 40.70 and index attachment 45.36. First query tokenization took 428.44 and model initialization 466.14. Warming up only shifts costs unless the process is reused or initialization overlaps other work.

| Workload | Off P50 | On P50 | On P95 | On immediate repeat P50 |
|---|---:|---:|---:|---:|
| Demo short search | 10.55 | 24.67 | 28.51 | 18.15 |
| Demo short overview | 9.90 | 27.08 | 37.84 | 19.82 |
| Demo long overview | 15.47 | 151.25 | 169.00 | 31.73 |
| Synthetic short search | 40.42 | 90.57 | 107.18 | 83.84 |
| Synthetic short overview | 41.07 | 106.50 | 133.80 | 99.73 |
| Synthetic long overview | 51.50 | 266.16 | 349.50 | 140.93 |

Each short cell has 18 samples and each long cell has nine. Nearest-rank P95 equals the sample maximum at these sizes. Avoid extrapolating tail latency. Observed ranges for new short searches, short overviews and long overviews with vectors on the synthetic map were 86.01–107.18, 96.62–133.80 and 256.54–349.50.

| New synthetic query | Encoding calls / ms | Vector calls / ms | FTS | File checks | Outside tool |
|---|---:|---:|---:|---:|---:|
| Short search | 1 / 6.20 | 4 / 30.64 | 23.45 | 13.06 | 1.96 |
| Short overview | 1 / 6.59 | 6 / 43.69 | 24.54 | 13.36 | 2.04 |
| Long overview | 4 / 119.35 | 10 / 72.84 | 25.39 | 19.64 | 1.93 |

Vector time excludes model loading and encoding from VectorIndex.search but includes SQLite filtering and result conversion. FTS and file checks measure Map.fts and Map._source_stale only. Outside-tool time subtracts the server function from the client call and includes framework, transport, scheduling and writing the timing log. Other ranking and rendering work remains unclassified.

## Follow-up experiments

1. Reuse the process for frequent launches. Measure readiness and total time across tasks. The small warm overhead gives little reason to change transport.
2. [File and folder ranking](../src/deepontology/search.py#L452-L461) can query the same text and field twice with different K. Check ties and ordering before reusing a larger result prefix. Keep both voting channels and compare full responses.
3. Batch whole-task and passage encoding for long tasks. Measure padding cost, threading and rank changes. A cache hit avoids encoding but still performs ten vector lookups. Evaluate map-specific candidate caching separately and preserve freshness checks.
4. Short search FTS medians also changed with vectors on the synthetic map (13.41 → 23.45). Control for database layout and query order before attributing causes. Check evidence recall at larger scale before considering approximate indexes.

## Reproduce

Use a fresh directory in the repository. Only initial setup requires downloads. Timers run in the benchmark child process.

~~~bash
uv sync --locked --extra vector --group bench
uv run deepontology models --download bge-small-zh
uv run python bench/latency_maps.py .local/latency
uv run python bench/latency.py .local/latency > run.jsonl
uv run python bench/latency_summary.py run.jsonl
~~~

[Raw samples](results/latency.jsonl) contain one call per line, times in milliseconds and counts ending in _n. Check the tables with `uv run python bench/latency_summary.py bench/results/latency.jsonl`.

<a id="vector-reuse"></a>
## Vector reuse and batched segment encoding

For [issue #4](https://github.com/LIUyizheSDU/DeepOntology/issues/4), we reran `bdf48cf` first, then the optimized code on the same maps and queries above using the updated driver for both. All 372 paired tool text hashes matched. The [raw comparison](results/vector-reuse.csv) includes wall time, model calls and vector lookups with durations. The table covers new queries on warm servers with vectors enabled, in milliseconds.

| Query | Samples per side | Baseline P50 | Optimized P50 | Reduction and 95% interval |
|---|---:|---:|---:|---:|
| Demo short search | 18 | 24.45 | 22.47 | 8.1% [5.0%, 12.9%] |
| Demo short overview | 18 | 28.21 | 23.04 | 18.3% [15.2%, 21.6%] |
| Demo long overview | 9 | 158.08 | 144.57 | 8.5% [6.5%, 10.7%] |
| Synthetic short search | 18 | 94.04 | 78.23 | 16.8% [9.2%, 18.1%] |
| Synthetic short overview | 18 | 111.26 | 88.68 | 20.3% [16.8%, 23.9%] |
| Synthetic long overview | 9 | 288.18 | 266.83 | 7.4% [4.2%, 10.4%] |

Synthetic short searches went from four vector lookups to three, short overviews from six to four. Long overviews batched three equal-length parts separately from the whole task, reducing encoder calls from four to two and median encoding time from 122.55 to 114.52. They still made ten vector lookups. Ties can prevent reuse. Single cache misses and uneven lengths can prevent batching. Character counts only approximate token lengths.

Intervals use 5,000 paired bootstrap draws over queries, keeping all three repetitions together and computing one minus the ratio of medians. There are only six or three distinct queries per group. Intervals exclude system load drift. Even on the unchanged non-vector path, synthetic short search medians moved from 41.92 to 45.71. Sequential runs cannot isolate all timing changes. Matching hashes on these samples do not guarantee identical floating-point results or ranks for other models.

Run from the repository root with the maps above. Use the same updated driver on both sides. It imports the server from the src tree next to its bench directory. The encode_n counter measures model calls. The inline_encode timer tracks only single encodings inside vector search and is excluded from knn. Earlier records lack response hashes.

~~~bash
git worktree add --detach ../do-baseline bdf48cf
cp bench/latency.py ../do-baseline/bench/latency.py
uv run python ../do-baseline/bench/latency.py .local/latency > before.jsonl
uv run python bench/latency.py .local/latency > after.jsonl
uv run python bench/latency_compare.py before.jsonl after.jsonl > comparison.csv
~~~

<a id="vector-cache"></a>
## Vector candidate cache

For [issue #5](https://github.com/LIUyizheSDU/DeepOntology/issues/5), compare `10d1efe` with the cache using the same updated driver, map pairs and query sequence above. Each configuration used three fresh processes per version, alternating which version ran first by round. All 372 pairs of MCP tool text hashes matched. The [paired records](results/vector-cache.csv) include vector-on and vector-off controls. The table shows warm calls with vectors enabled, in milliseconds.

| Workload | Samples per side | Baseline P50 | Cached P50 | Reduction and 95% interval |
|---|---:|---:|---:|---:|
| Demo repeated short search | 18 | 25.26 | 18.60 | 26.4% [20.0%, 32.3%] |
| Demo repeated short overview | 18 | 26.21 | 17.89 | 31.7% [29.1%, 37.3%] |
| Demo repeated long overview | 9 | 45.76 | 28.59 | 37.5% [29.1%, 37.7%] |
| Synthetic repeated short search | 18 | 109.69 | 75.61 | 31.1% [27.4%, 32.6%] |
| Synthetic repeated short overview | 18 | 122.11 | 78.47 | 35.7% [33.3%, 40.6%] |
| Synthetic repeated long overview | 9 | 208.19 | 103.34 | 50.4% [47.2%, 53.9%] |
| Synthetic new short search | 18 | 116.79 | 122.83 | −5.2% [−11.4%, 0.6%] |
| Synthetic new short overview | 18 | 131.83 | 133.70 | −1.4% [−3.6%, 4.8%] |
| Synthetic new long overview | 9 | 394.92 | 391.36 | 0.9% [−1.4%, 4.9%] |

**Work avoided.** Across both maps, 90 immediate repeats with vectors enabled went from 432 nearest-neighbor SQL executions to zero. Repeated synthetic long overviews still called VectorIndex.search ten times. Median cumulative time excluding loading and encoding fell from 101.56 to 0.47. SQLite revision checks, full-text lookup and evidence handling still run. New questions executed the same number of nearest-neighbor queries and showed no consistent speedup.

**Scope.** Each repeat immediately follows its original request. Rewording, eviction, separate processes and database changes can cause misses. This workload cannot predict live agent hit rates or token savings. Intervals use 5,000 paired bootstrap draws over questions with all three repetitions kept together. Samples are small and timing varies. Even the unchanged vector-off synthetic long repeat was 19.3% faster. SQL tracing adds overhead, so compare only within this experiment.

**Reproduction.** Use a fresh map directory. The driver creates a paired subdirectory and refuses to overwrite it. The vector_n counter tracks calls to the index, while vector_sql_n counts actual sqlite-vec nearest-neighbor statements. The CSV records one verified matching response hash per pair.

~~~bash
git worktree add --detach ../do-cache-base 10d1efe
uv run python bench/latency_maps.py .local/cache-test
uv run python bench/latency.py .local/cache-test ../do-cache-base/src
uv run python bench/latency_compare.py .local/cache-test/paired/before.jsonl .local/cache-test/paired/after.jsonl > cache.csv
uv run python bench/latency_compare.py --summary cache.csv
~~~

<a id="lexical-cache"></a>
## Where does time go after a vector cache hit?

For [issue #6](https://github.com/LIUyizheSDU/DeepOntology/issues/6), compare against `1d48084`. Both versions use the new driver with full-text SQL tracing. We alternated execution order by round with the same maps, processes per configuration and tasks as the previous experiment. All 372 pairs of MCP responses matched by text hash and had identical vector SQL counts. The [paired records](results/lexical-cache.csv) include vector-on and vector-off results. The table shows the 1,500-file synthetic map with vectors on, in milliseconds.

| Request | Samples per side | Baseline P50 | Optimized P50 | Reduction and 95% interval |
|---|---:|---:|---:|---:|
| Repeated short search | 18 | 91.90 | 12.72 | 86.2% [85.2%, 87.2%] |
| Repeated short overview | 18 | 94.02 | 15.67 | 83.3% [82.6%, 84.4%] |
| Repeated long overview | 9 | 119.90 | 23.30 | 80.6% [75.7%, 81.1%] |
| New short search | 18 | 135.58 | 109.55 | 19.2% [11.6%, 28.0%] |
| New short overview | 18 | 152.20 | 117.51 | 22.8% [16.0%, 24.4%] |
| New long overview | 9 | 401.43 | 362.59 | 9.7% [−3.0%, 15.8%] |

### Median times for repeated long overviews

| Stage | Baseline | Optimized | Interpretation |
|---|---:|---:|---|
| Full-text retrieval | 51.57 | 0.33 | BM25 sorts fell from five to zero per call |
| File checks | 28.06 | 1.32 | Checks fell from 95 to four. Scoring uses the index snapshot, while source reads and change warnings still check files |
| Query tokenization | 4.02 | 0.92 | Four calls became one. Nodes, files, folders and rendering reuse the terms |
| Overview assembly | 2.40 | 3.26 | Some file checks now run during assembly instead of candidate scoring |

Full-text retrieval times Map.fts and file checks time Map._source_stale. We time render_search directly. Overview assembly is tool time minus find_material, including some dispatch overhead. Stages overlap and should not be summed. Repeated short search rendering fell from 0.86 to 0.77. Building the response per session avoids replaying stale evidence and hints. Name substring scans and rule scoring merit further profiling.

Across 90 immediate repeats on both vector-enabled maps, BM25 sorts fell from 414 to zero and file checks from 3,762 to 234. Other SQL, such as word existence and database version checks, still runs. Each map reuses normalized paths. Cached full-text hits require matching fields, expression, limits and database revision. See [search details](../docs/search.md).

Intervals use 5,000 paired bootstrap draws over questions, preserving all three repetitions. Each group contains only three or six questions. Immediate repeats do not estimate live hit rates. The interval for new long tasks crosses zero. Compare only within this experiment because tracing and timers add overhead. We did not measure end-to-end agent latency or costs.

### Reproduce

Use a fresh directory after installing dependencies and downloading the model as above. The CSV records BM25 queries in fts_sql_n, actual file checks in fresh_n, tokenization calls in terms_n and assembly time in render.

~~~bash
git worktree add --detach ../do-lexical-base 1d48084
uv run python bench/latency_maps.py .local/lexical-test
uv run python bench/latency.py .local/lexical-test ../do-lexical-base/src
uv run python bench/latency_compare.py .local/lexical-test/paired/before.jsonl .local/lexical-test/paired/after.jsonl > lexical.csv
uv run python bench/latency_compare.py --summary lexical.csv
~~~
