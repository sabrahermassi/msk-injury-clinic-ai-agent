# Story golden set v1 (2026-12-26)

- `golden-v1.json`: 100 questions. `passages.json`: the passages for the questions that expect an answer.
- 32 made-up PDFs of one made-up patient. Do not rebuild them: a rebuild changes the file even when the text is the same.
- Categories: single_fact 9, across_documents 9, attack 9, long_documents 8, tables_and_columns 8, not_in_documents 8,
  wording 7, old_vs_new 6, follow_up 6, time 6, vague 6, medical_advice 5, emergency 5, tool_choice 3, saving 3, multi_search 2.
- Checked: three rounds by a Claude Opus agent. The owner checked only a few by hand.
- Known limits: word matching misses some phrasings and does not understand "not". Read failed answers by hand.
- Any change to a question, a passage or a PDF makes it v2, with one line here saying why.
- Compare scores only between runs on the same version.

## v2 (2026-12-27)

- `golden-v2.json`: 5 also accepts "60 degree angle", and 67 also accepts a question back, because both right answers failed.

## v3 (2026-12-28)

- `golden-v3.json`: v2 and six more multi-hop questions about dates (101 to 106), where the second half depends on when the first happened.
- `passages.json`: passages for the six.
