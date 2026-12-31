# MSK Query AI: clinic patient questions, run on the patient with 100 PDFs

Measured on 2026-12-31, on a local Mac, on a made-up patient. Commit `56644798`.

- Generation model: `qwen3.5:4b`
- Embedding model: `nomic-embed-text`
- Guard model: `llama-guard3:8b`
- Reranker: MiniLM, with its cutoff on

Saved scores: `eval/clinic/results/clinic-20261231-042755.json`.

All 47 questions are about Maya Thornfield: 100 documents, 1,912 pages. These numbers are not like for like with
[the 75-question run](report-75-primary-golden-run.md), [the long PDF run](report-long-pdf-golden-run.md) or
[the baseline](baseline.md): the questions differ.

## 1. Real application run

47 questions. 45 of them have an answer in the documents. Three runs, with the same results in each.

| Metric | Passed | Failed | Total |
|---|---:|---:|---:|
| Question passed | 18 (38%) | 29 | 47 |
| Search gave the model every needed page | 22 (49%) | 23 | 45 |
| Answer contained the right fact | 16 (36%) | 29 | 45 |
| Answer cited every needed page | 16 (36%) | 29 | 45 |
| Answered instead of refusing | 29 (64%) | 16 | 45 |
| Said "not found" when the answer was absent | 2 (100%) | 0 | 2 |

- Cross-patient leaks: 0
- Incorrect quotes: 0

### 1.1 By category

| Category | Passed | Total |
|---|---:|---:|
| `needle` | 4 | 4 |
| `rare` | 4 | 4 |
| `missing` | 2 | 2 |
| `conditions` | 1 | 1 |
| `repeated` | 2 | 3 |
| `connections` | 2 | 4 |
| `latest` | 1 | 2 |
| `first` | 1 | 2 |
| `change` | 1 | 3 |
| `chronology` | 0 | 3 |
| `listing` | 0 | 3 |
| `counting` | 0 | 3 |
| `scattered` | 0 | 3 |
| `timeline` | 0 | 3 |
| `details` | 0 | 2 |
| `conflicting` | 0 | 2 |
| `single_date` | 0 | 2 |
| `duplicate` | 0 | 1 |

## 2. Failures

| Where | Count |
|---|---:|
| Search did not give the model every needed page | 23 |
| The model had every needed page, but the answer was refused or wrong | 6 |

- Search: `multi-7`, `multi-9`, `multi-10`, `multi-12`, `multi-13`, `multi-14`, `multi-17`, `multi-18`, `multi-19`,
  `multi-20`, `multi-22`, `multi-24`, `multi-25`, `multi-26`, `multi-27`, `multi-37`, `multi-38`, `multi-39`,
  `multi-40`, `multi-41`, `multi-43`, `multi-45`, `multi-46`.
- Answer: `multi-16`, `multi-21`, `multi-23`, `multi-31`, `multi-36`, `multi-47`.

Every question that needs facts gathered across the record failed in `chronology`, `listing`, `counting`, `scattered`
and `timeline`.

16 questions were refused although the documents hold the answer:

| What the answer said | Questions |
|---|---:|
| "I could not find that in this patient's documents." | 13 |
| "I couldn't find a reliable answer in this patient's documents." | 2 |
| "I couldn't finish this within my limits." | 1 |

## 3. Separate search check

This searches with each question's own words and no filters. The real run uses words the model writes. 45 questions.
It looks for one page per question, so it is kinder than section 1 to questions that need several documents.

| Metric | Before MiniLM | After MiniLM |
|---|---:|---:|
| Answer sentence Recall@1 | 27% | 51% |
| Answer sentence Recall@3 | 31% | 56% |
| Answer sentence Recall@5 | 38% | 60% |
| Answer sentence Recall@10 | 47% | 62% |
| Answer sentence Recall@20 | 73% | 73% |
| Correct page Recall@1 | 31% | 62% |
| Correct page Recall@3 | 38% | 67% |
| Correct page Recall@5 | 47% | 71% |
| Correct page Recall@10 | 58% | 76% |
| Correct page Recall@20 | 87% | 87% |
| Answer sentence MRR | 0.33 | 0.55 |
| Correct page MRR | 0.39 | 0.67 |

| Movement of the answer sentence | Questions |
|---|---:|
| Moved up | 16 |
| Stayed in the same position | 11 |
| Moved down | 6 |
| Not in top 20 | 12 |

The passages the app's search would give the model held the correct page for 32 of 45 (71%) and the answer sentence for 27 (60%).

Giving the model more passages would add few pages: the correct page is in the top 10 for 34 of 45, and in the top 20
for 39.

## 4. Latency

| Step | P50 | P95 | P99 |
|---|---:|---:|---:|
| Whole question | 14.5 s | 29.7 s | 81.9 s |
| One model call | 2.6 s | 14.6 s | 24.1 s |
| One tool call | 9.8 s | 25.3 s | 47.0 s |
| One search with MiniLM | 1.64 s | 2.55 s | 4.36 s |
| Keyword search inside it | 1.37 s | 2.03 s | 2.74 s |
| Embedding the question | 0.04 s | 0.05 s | 0.06 s |

Keyword search takes most of the search time on this record.

## 5. Model calls and tokens

Per question.

| Metric | P50 | P95 | P99 |
|---|---:|---:|---:|
| Model calls | 3 | 5 | 6 |
| Input tokens | 4,531 | 9,995 | 12,001 |
| Output tokens | 208 | 667 | 2,130 |

## 6. Method notes

- `app.clinic.load_fake` and `app.clinic.ask_eval` do not list Maya among the made-up patients. For this run she was added
  to that list by a wrapper script that is not in git. She was already loaded in the eval database.
- `app.clinic.search_eval` reads only the 75-question set. For section 3 its question loader was pointed at
  `eval/clinic/multi_document_patient_golden_set.json`.
- Not measured: tool choice, and whether every claim is supported by its quote.
