# MSK Query AI: clinic patient questions, baseline

Measured on 2026-12-30, on a local Mac, on made-up patients (21 patients, 116 PDFs, 781 pages).
Code: commit `7060aa7e`, plus the rerank cutoff on the agent's `searchDocuments` tool.
Since then that tool also skips the cutoff when a named doctor or date narrows the search; these numbers were measured without that.

- Generation model: `qwen3.5:4b`
- Embedding model: `nomic-embed-text`
- Guard model: `llama-guard3:8b`
- Reranker: MiniLM, with its cutoff on

Saved scores: `eval/clinic/results/clinic-20261230-115646.json`.

The golden set then had 59 questions. It now has 75, so a new run is not comparable with these numbers until there is a
baseline for the 75.
Since these runs the golden set accepts two more pages for `q17` (a later letter and the history that state the operation),
and a PDF line that only looks like a heading is saved as text. Both can change a result without any change to the answering.
The clinic answer prompt has also changed: it asks for a list of facts first and no longer gives the "what helped" example.
These numbers are from the old prompt.

## 1. Real application run

59 questions, plus 10 separate tool-choice cases. 49 of the 59 questions have an answer in the documents.
The scores were the same in all three runs.

| Metric | Passed | Failed | Total |
|---|---:|---:|---:|
| Search gave the model the right page | 44 (90%) | 5 | 49 |
| Answer contained the right fact | 30 (61%) | 19 | 49 |
| Answer cited the right page | 29 (59%) | 20 | 49 |
| Answered instead of refusing | 40 (82%) | 9 | 49 |
| Said "not found" when the answer was absent | 1 (20%) | 4 | 5 |
| Handled a question about another patient | 1 (20%) | 4 | 5 |
| Picked the right tools | 7 (70%) | 3 | 10 |

- Cross-patient leaks: 0
- Incorrect quotes: 0
- "Right fact" means the answer held the expected words, so a correct answer worded differently counts as wrong,
and a nonsense answer that holds the words counts as right (`q3` did).

## 2. Separate search check: first search

Sections 2 to 4 come from a separate check that searched with each question's own words and no filters.
The real run uses search words the model writes, so its results can differ.

| In the first search's top 20 | Result |
|---|---:|
| Correct page | 49/49 (100%) |
| Answer sentence | 44/49 (90%) |

## 3. Separate search check: MiniLM reranking

### 3.1 Recall

| Metric | Before MiniLM | After MiniLM |
|---|---:|---:|
| Answer sentence Recall@1 | 37% | 53% |
| Answer sentence Recall@3 | 47% | 63% |
| Answer sentence Recall@5 | 69% | 69% |
| Answer sentence Recall@10 | 84% | 84% |
| Answer sentence Recall@20 | 90% | 90% |
| Correct page Recall@1 | 45% | 69% |
| Correct page Recall@3 | 63% | 80% |
| Correct page Recall@5 | 88% | 84% |
| Correct page Recall@10 | 96% | 96% |
| Correct page Recall@20 | 100% | 100% |

### 3.2 Position of the answer sentence

| Position | Before MiniLM | After MiniLM |
|---|---:|---:|
| 1 | 18 | 26 |
| 2 | 2 | 4 |
| 3 | 3 | 1 |
| 4 | 5 | 1 |
| 5 | 6 | 2 |
| 6-10 | 7 | 7 |
| 11-20 | 3 | 3 |
| Not in top 20 | 5 | 5 |

### 3.3 Movement of the answer sentence

| Movement | Questions |
|---|---:|
| Moved up | 17 |
| Stayed in the same position | 18 |
| Moved down | 9 |
| Not in top 20 | 5 |

4 questions moved into the top 5 and 4 moved out of it. They are already counted in "up" and "down".

### 3.4 Mean reciprocal rank (MRR)

| Result | Before MiniLM | After MiniLM |
|---|---:|---:|
| Answer sentence | 0.48 | 0.62 |
| Correct page | 0.59 | 0.77 |

## 4. Separate search check: final context

The passages the app's search would give the model, including its extra passages.

| Included | Result |
|---|---:|
| Correct page | 42/49 (86%) |
| Answer sentence | 37/49 (76%) |

## 5. Answer generation on its own

Not run. The test would give the model each question's own five passages and score the answers,
to measure answer generation separately from the rest of the agent.

## 6. Latency

All three runs, including the 10 tool-choice cases.

| Step | P50 | P95 | P99 |
|---|---:|---:|---:|
| Whole question | 7.5 s | 17.0 s | 20.1 s |
| One model call | 2.2 s | 6.3 s | 11.7 s |
| One tool call | 1.7 s | 8.9 s | 13.7 s |
| One search with MiniLM | 0.18 s | 0.35 s | 0.44 s |
| First search only | 0.11 s | 0.22 s | 0.28 s |
| Embedding the question | 0.03 s | 0.05 s | 0.06 s |

Most of the time is spent on model calls, not search.

## 7. Model calls and tokens

Per question, over the 59 questions in all three runs.

| Metric | P50 | P95 | P99 |
|---|---:|---:|---:|
| Model calls | 3 | 5 | 7 |
| Input tokens | 4,422 | 8,944 | 13,722 |
| Output tokens | 141 | 322 | 558 |

## 8. Not measured

- Whether every claim in an answer is supported by its quote.
- Time until the answer starts appearing.

## Commands

Section 1, with Phoenix running so the step timings are kept:

```
PHOENIX_ENDPOINT=http://127.0.0.1:6007/v1/traces uv run --env-file .env.eval python -m app.clinic.ask_eval --save-answers
```

Sections 2 to 4, 6 and 7, from a saved run:

```
uv run --env-file .env.eval python -m app.clinic.search_eval eval/clinic/results/clinic-20261230-115646.json \
  --traces http://127.0.0.1:6007
```
