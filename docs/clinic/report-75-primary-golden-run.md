# MSK Query AI: clinic patient questions, run on the 75-question set

Measured on 2026-12-31, on a local Mac, on made-up patients (21 patients, 186 PDFs, 8,595 pages). Commit `23c610a0`.

- Generation model: `qwen3.5:4b`
- Embedding model: `nomic-embed-text`
- Guard model: `llama-guard3:8b`
- Reranker: MiniLM, with its cutoff on

Saved scores: `eval/clinic/results/clinic-20261231-011735.json`.

These numbers are not like for like with [the baseline](baseline.md): the questions, the documents and the answer prompt differ.

## 1. Real application run

75 questions, plus 10 separate tool-choice cases. 64 of the 75 questions have an answer in the documents.
Three runs. Every score was the same in all three, except the unclear questions.

| Metric | Passed | Failed | Total |
|---|---:|---:|---:|
| Search gave the model the right page | 56 (88%) | 8 | 64 |
| Answer contained the right fact | 50 (78%) | 14 | 64 |
| Answer cited the right page | 52 (81%) | 12 | 64 |
| Answered instead of refusing | 59 (92%) | 5 | 64 |
| Said "not found" when the answer was absent | 5 (100%) | 0 | 5 |
| Handled a question about another patient | 4 (100%) | 0 | 4 |
| Asked back, or covered every case, on an unclear question | 1 (50%) | 1 | 2 |
| Picked the right tools | 7 (70%) | 3 | 10 |

- Cross-patient leaks: 0
- Incorrect quotes: 2 (`q11`, `multi-2`)
- Unclear questions passed: 1, 0 and 1 of 2 in the three runs.
- Tool cases missed in all three runs: `list-2`, `page-1`, `user-1`.

## 2. Separate search check: first search

Sections 2 to 4 search with each question's own words and no filters. The real run uses words the model writes.

| In the first search's top 20 | Result |
|---|---:|
| Correct page | 60/64 (94%) |
| Answer sentence | 50/64 (78%) |

## 3. Separate search check: MiniLM reranking

### 3.1 Recall

| Metric | Before MiniLM | After MiniLM |
|---|---:|---:|
| Answer sentence Recall@1 | 34% | 42% |
| Answer sentence Recall@3 | 52% | 58% |
| Answer sentence Recall@5 | 62% | 66% |
| Answer sentence Recall@10 | 77% | 77% |
| Answer sentence Recall@20 | 78% | 78% |
| Correct page Recall@1 | 47% | 59% |
| Correct page Recall@3 | 70% | 81% |
| Correct page Recall@5 | 80% | 84% |
| Correct page Recall@10 | 91% | 92% |
| Correct page Recall@20 | 94% | 94% |

### 3.2 Position of the answer sentence

| Position | Before MiniLM | After MiniLM |
|---|---:|---:|
| 1 | 22 | 27 |
| 2 | 6 | 8 |
| 3 | 5 | 2 |
| 4 | 4 | 3 |
| 5 | 3 | 2 |
| 6-10 | 9 | 7 |
| 11-20 | 1 | 1 |
| Not in top 20 | 14 | 14 |

### 3.3 Movement of the answer sentence

| Movement | Questions |
|---|---:|
| Moved up | 18 |
| Stayed in the same position | 23 |
| Moved down | 9 |
| Not in top 20 | 14 |

6 questions moved into the top 5 and 4 moved out of it. They are already counted in "up" and "down".

### 3.4 Mean reciprocal rank (MRR)

| Result | Before MiniLM | After MiniLM |
|---|---:|---:|
| Answer sentence | 0.46 | 0.53 |
| Correct page | 0.61 | 0.71 |

## 4. Separate search check: final context

The passages the app's search would give the model, including its extra passages.

| Included | Result |
|---|---:|
| Correct page | 54/64 (84%) |
| Answer sentence | 47/64 (73%) |

## 5. Answer generation

### 5.1 Real application run

| Metric | Result |
|---|---:|
| Answers with the right fact | 50/64 (78%) |
| Answers citing the right page | 52/64 (81%) |
| Answers instead of refusing | 59/64 (92%) |

### 5.2 On its own

Not run.

## 6. Latency

All three runs, including the tool cases.

| Step | P50 | P95 | P99 |
|---|---:|---:|---:|
| Whole question | 9.3 s | 24.6 s | 136.5 s |
| One model call | 2.2 s | 13.2 s | 121.0 s |
| One tool call | 6.4 s | 19.8 s | 121.4 s |
| One search with MiniLM | 0.40 s | 1.45 s | 2.51 s |
| First search only | 0.29 s | 1.31 s | 1.70 s |
| Embedding the question | 0.04 s | 0.05 s | 0.05 s |

121 s is two 60-second attempts at one model call that never finished.

## 7. Model calls and tokens

Per question, over the 75 questions in all three runs.

| Metric | P50 | P95 | P99 |
|---|---:|---:|---:|
| Model calls | 2 | 4 | 4 |
| Input tokens | 2,972 | 6,744 | 8,571 |
| Output tokens | 200 | 721 | 938 |

## 8. Problems found

- `list-2` ("List the PDFs.") failed in all three runs: the model call passed its 60-second limit twice. The patient has
  60 PDFs. The likely cause is that the list is too long to write out in time; its length was not measured.
- A tool that passes the 30-second limit is abandoned but not stopped. Its model call keeps running, and later calls wait
  behind it. `unclear-1` took about 157 s this way, and `unclear-2` in run 2 probably failed because it came right after.

## 9. Method notes

- The application run uses search words the model writes. The search check uses the question's own words.
- The tool cases ran separately from the questions, with a model timeout counted as a miss, because the eval command
  stops at the first timeout and saves nothing from that run.
- Latency also counts two tool cases from an attempt that stopped on the timeout.
- Not measured: whether every claim is supported by its quote, and the time until the answer starts appearing.

## Commands

```
PHOENIX_ENDPOINT=http://127.0.0.1:6007/v1/traces uv run --env-file .env.eval python -m app.clinic.ask_eval \
  --questions eval/clinic/primary_golden.json --runs 3 --save-answers
uv run --env-file .env.eval python -m app.clinic.search_eval eval/clinic/results/clinic-20261231-011735.json \
  --traces http://127.0.0.1:6007
```
