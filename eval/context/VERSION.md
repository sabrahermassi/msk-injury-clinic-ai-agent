# Context test set v1 (2026-12-27)

Does an answer survive the text being cut into pieces? Made-up PDFs of two made-up patients (`make_pdfs.py`).

- `dev.json` and `dev/`: for trying fixes. `locked.json` and `locked/`: run once, to confirm a winner. One account each.
- `*-passages.json`: the pieces of text each question needs.
- 30 questions per half, 5 of each kind: `later_entry`, `back_reference`, `far_above`, `outside_table`, `page_break`, `filler`.
- Checked by code: every needed piece is in a chunk; except for `filler`, the two pieces are in different chunks.
- Known limits: written by Claude, including the locked half, and not checked by hand. Short, clean, computer-made PDFs.
- Do not rebuild the PDFs: a rebuild changes a file even when its text is the same.
