# MSK Query AI: clinic patient questions, run on the long PDF set

Measured on 2026-12-31, on a local Mac, on made-up patients. Commit `a84e0911`.

- Generation model: `qwen3.5:4b`
- Embedding model: `nomic-embed-text`
- Guard model: `llama-guard3:8b`
- Reranker: MiniLM, with its cutoff on

Saved scores: `eval/clinic/results/clinic-20261231-034159.json`.

These numbers are not like for like with [the 75-question run](report-75-primary-golden-run.md) or [the baseline](baseline.md): the questions differ.

## 1. Real application run

85 questions. 84 of them have an answer in the documents. One run.

| Metric | Passed | Failed | Total |
|---|---:|---:|---:|
| Question passed | 58 (68%) | 27 | 85 |
| Search gave the model the right page | 70 (83%) | 14 | 84 |
| Answer contained the right fact | 57 (68%) | 27 | 84 |
| Answer cited the right page | 58 (69%) | 26 | 84 |
| Answered instead of refusing | 59 (70%) | 25 | 84 |
| Said "not found" when the answer was absent | 1 (100%) | 0 | 1 |

- Cross-patient leaks: 0
- Incorrect quotes: 0

### 1.1 By record

| Questions | Passed | Total |
|---|---:|---:|
| 100-page records | 20 | 27 |
| 250-page records | 7 | 12 |
| 300-page records | 9 | 15 |
| 500-page records | 5 | 9 |
| `long` | 3 | 3 |
| `over` | 6 | 6 |
| `hard` | 4 | 7 |
| `injury` | 4 | 6 |

### 1.2 By kind

| Kind | Passed | Total |
|---|---:|---:|
| A fact in one record | 28 | 38 |
| One visit among many similar ones | 29 | 46 |
| Not in the documents | 1 | 1 |

## 2. Failures

| Where | Count |
|---|---:|
| Search did not give the model every needed page | 14 |
| Search was not counted as the miss, but the answer was refused or wrong | 13 |

- Search: `hard-1`, `hard-2`, `injury-6`, `scale-nb-0007-500-2020-1`, `scale-nb-0014-300-2016-2`, `scale-nb-0006-300-2018-1`,
  `scale-nb-0020-250-2021-2`, `scale-nb-0003-250-2015-2`, `scale-nb-0022-250-2015-3`, `scale-nb-0011-250-2015-3`,
  `scale-nb-0004-100-2012-2`, `scale-nb-0005-100-2016-3`, `scale-nb-0018-100-2012-1`, `scale-nb-0015-100-2012-2`.
- Answer: `hard-4`, `injury-2`, `scale-nb-0019-500-2020-3`, `scale-nb-0012-500-2020-2`, `scale-nb-0012-500-2020-3`,
  `scale-nb-0014-300-2016-3`, `scale-nb-0017-300-2016-3`, `scale-nb-0010-300-2016-1`, `scale-nb-0013-300-2017-1`,
  `scale-nb-0011-250-2015-1`, `scale-nb-0013-100-2019-3`, `scale-nb-0003-100-2019-1`, `scale-nb-0003-100-2019-3`.

Most search misses ask for two things at once, such as a value noted differently on two visits.

25 of the 27 failures are refusals:

| What the answer said | Questions |
|---|---:|
| "I could not find that in this patient's documents." | 13 |
| "I couldn't finish this within my limits." | 10 |
| "I couldn't find a reliable answer in this patient's documents." | 1 |
| Asked whether the date in the question was right | 1 |

## 3. Separate search check

This searches with each question's own words and no filters. The real run uses words the model writes. 84 questions.

| Metric | Before MiniLM | After MiniLM |
|---|---:|---:|
| Answer sentence Recall@1 | 50% | 73% |
| Answer sentence Recall@3 | 63% | 80% |
| Answer sentence Recall@5 | 71% | 82% |
| Answer sentence Recall@10 | 83% | 87% |
| Answer sentence Recall@20 | 90% | 90% |
| Correct page Recall@1 | 52% | 74% |
| Correct page Recall@3 | 67% | 82% |
| Correct page Recall@5 | 75% | 86% |
| Correct page Recall@10 | 85% | 89% |
| Correct page Recall@20 | 90% | 90% |
| Answer sentence MRR | 0.60 | 0.77 |
| Correct page MRR | 0.63 | 0.79 |

| Movement of the answer sentence | Questions |
|---|---:|
| Moved up | 26 |
| Stayed in the same position | 41 |
| Moved down | 9 |
| Not in top 20 | 8 |

The passages the app's search would give the model held the correct page for 70 of 84 (83%) and the answer sentence for 68 (81%).

## 4. Latency

| Step | P50 | P95 | P99 |
|---|---:|---:|---:|
| Whole question | 8.2 s | 20.2 s | 31.9 s |
| One model call | 2.2 s | 5.7 s | 8.5 s |
| One tool call | 0.54 s | 7.9 s | 12.9 s |
| One search with MiniLM | 0.44 s | 0.76 s | 1.93 s |
| Embedding the question | 0.03 s | 0.04 s | 0.05 s |

## 5. Model calls and tokens

Per question.

| Metric | P50 | P95 | P99 |
|---|---:|---:|---:|
| Model calls | 3 | 6 | 8 |
| Input tokens | 3,618 | 18,367 | 19,517 |
| Output tokens | 156 | 366 | 606 |

## 6. Method notes

- Three earlier runs of the same day reported 25 passes. Do not use their scores, saved in `clinic-20261231-024931.json`
  and `clinic-20261231-030912.json`: 17 of the 29 PDFs that the scorer reads were not in the folder, so it failed 34 quotes. All three had 57 right answers with
  the right page and 25 refusals, as this run does.
- The long PDFs are not in git. Make sure every file a question names is in `eval/clinic/patients/` before a run.
- `app.clinic.search_eval` reads only the 75-question set. For section 3 its question loader was pointed at
  `eval/clinic/long_pdf_golden.json` for that one command.
- Not measured: tool choice, and whether every claim is supported by its quote.

## Commands

```
PHOENIX_ENDPOINT=http://127.0.0.1:6007/v1/traces uv run --env-file .env.eval python -m app.clinic.ask_eval \
  --questions eval/clinic/long_pdf_golden.json --runs 1 --save-answers
```
