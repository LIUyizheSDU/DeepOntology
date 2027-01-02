# DeepOntology performance and task quality roadmap

**English** · [简体中文](zh-CN/roadmap.md)

Help agents find enough evidence to complete tasks in mixed-format workspaces with fewer reads and model calls. Track the total cost per successful task, including building, updating and querying the map and running the agent.

This is a proposal. Stage 1 and part of stage 2 have local measurements. Later stages depend on the evidence. Performance work uses `perf/1-retrieval`, starting with [issue #1](https://github.com/LIUyizheSDU/DeepOntology/issues/1). Each change should be independently testable and reviewable.

## Priorities

| Stage | Question | Deliverable | Decision criterion |
| --- | --- | --- | --- |
| 1 · Measured | Can we return the same results faster? | Reduce repeated file checks, name reads and full-text ranking | Identical responses, lower warm mean and P95 |
| 2 · In progress | Where does time go with real files and vectors? | Separate cold, warm, MCP and agent measurements on fixed queries | Reproduce the main bottleneck and quantify its share |
| 3 · Correctness | Which evidence applies now? | Tests for versions, conditions, exceptions and amendments | Preserve critical rules and historical lookup |
| 4 · Task cost | Can one call cover the evidence needed? | Task routing, evidence selection under a token budget and incremental responses | Maintain held-out task quality and reduce uncached input or actual fees |
| 5 · Build cost | How often do we process the same passage? | Shared verification context, targeted invalidation and on-demand extraction | Measure build and update gains separately while preserving verification quality |
| 6 · Generalization | Do gains transfer? | Comparisons across workspaces, models and tasks | Document useful defaults, limits and cases with no gain |

## 1. Retrieval baseline

Compare `576464c` with `9ece0bc`. Reuse each file check within one request and check again on the next call. Cache names per read-only map. Stop at the first match for word existence checks. Bound single-field FTS scans by row ID while keeping the field filter, global BM25 weights and tie breaker.

| Workload | Mean ms | P95 ms | Mean reduction |
| --- | ---: | ---: | ---: |
| 25 files, search | 12.87 → 6.63 | 23.84 → 10.70 | 48.4% |
| 25 files, overview | 14.51 → 6.60 | 24.90 → 10.19 | 54.5% |
| 1,500 files, search | 161.12 → 68.27 | 263.49 → 106.89 | 57.6% |
| 1,500 files, overview | 135.57 → 78.85 | 226.50 → 132.27 | 41.8% |

Two single-threaded Python 3.12 processes on Windows alternated queries against the same map with vectors off. Each function ran three rounds of 10 questions on the Chinese example and 25 on synthetic data. All 210 response pairs had matching hashes. The synthetic map has repetitive rules and no physical source files. First searches took hundreds of milliseconds. One observation per configuration cannot establish a cold-start improvement. See [per-query measurements and confidence intervals in PR #2](https://github.com/LIUyizheSDU/DeepOntology/pull/2).

## 2. Profile before changing algorithms

See [vector search, startup and sequential MCP measurements](../bench/latency.md). Concurrency and end-to-end agent tests remain open.

Time map opening, first tokenization, first vector encoding, SQL, evidence reads, rendering and MCP round trips separately. Record model requests, tool order, new input per turn and peak context. Use query IDs to join measurements and omit workspace text by default.

| Observed bottleneck | Candidate change | Also measure |
| --- | --- | --- |
| Repeated CLI startup | Reuse a persistent MCP server and optionally warm the tokenizer and model | Time to first result, resident memory, startup without vectors |
| Name and path scans | Precompute normalized paths and filter candidates with a character bigram index before checking original match conditions | Short terms, aliases, file names and misses |
| Common terms in FTS | Count candidates by field, reuse equivalent searches and test per-field top K | Global scores, ties and long-tail recall |
| Vector queries | Reuse the largest K for identical queries and fields within one request, then consider approximate indexes if needed | Recall@K against exact search, evidence recall, index size and update latency |
| Model round trips | Prioritize stages 3 and 4 | End-to-end time, fees and task quality |

Hold queries and corpora fixed. Compare vectors on and off, short and long tasks, first and repeated calls. Add a medium-sized public or fictional workspace with Word, PDF, spreadsheet and Markdown files on disk. Measure serial calls first, then P95, throughput, memory and file freshness across independent concurrent sessions.

## 3. Retrieve applicable rules and exceptions

Start with the purchase example. A CNY 25,000 order needs the tax-inclusive approval band, approver, 30-day aggregation rule for the same supplier, quote count and single-source exception. For emergency orders, check that meeting minutes amend only the paperwork deadline. Add dates before the change, boundary amounts, unresolved conflicts and edits.

Label required evidence, applicable dates and superseded clauses before comparing retrieval methods. Distinguish full replacement from partial amendment. Retain both sources for unresolved conflicts. Evaluate unambiguous values, units and dates in code and flag uncertain boundaries for the agent.

## 4. Cover task requirements in fewer calls

1. Read explicitly named files directly. Locate tables and fields before computing aggregates with read-only SQL. Prioritize conditions, exceptions and versions for policy questions. Keep overviews for exploration.
2. Expand from core entities along relevant relations with a depth limit. Rank by new evidence coverage per token. Preserve critical exceptions and citations first, identify gaps and allow source reads.
3. Replay tasks through existing tools before considering an optional `resolve(task, budget, as_of)`. Scope cross-tool deduplication to the session and file version. Allow rereads after edits, context compaction or explicit requests.

In the [second benchmark round](https://github.com/LIUyizheSDU/DeepOntology/blob/576464c/bench/results/n2.json), total tokens fell about 11.5% while uncached input rose about 2.6%. Report cached reads, new input, output and actual fees separately. Include follow-up questions caused by shorter responses.

## 5. Reduce build and update costs

Measure requests, input, output, repeated evidence and time for extraction and verification separately. Share passages across batched checks while retaining quotes, verdicts and retries per claim. Test numbers, negation, conditions and exceptions. Check invalidation and reuse after no changes, a single edit, deletion, renaming and cross-file amendments. Charge on-demand extraction to the first query that needs it.

## 6. Validation and rollback

- Compare raw files, full text, full text with vectors, the current map and each change independently. Fix the model, prompt, tasks, time limit and grader.
- Require identical output for implementation optimizations. For ranking changes, predefine acceptable quality differences and evaluate required evidence recall, wrong versions, missed exceptions and task scores on held-out workspaces. Keep existing defaults when results are inconclusive.
- Report means, P50, P95, paired intervals by task, failures and timeouts. Investigate cases with higher cost and lower scores by task type. Divide total build, update and execution costs by the number of tasks meeting a predefined success criterion.
- Keep changes independently reversible. Prioritize measured gains on held-out tasks that preserve quality.
