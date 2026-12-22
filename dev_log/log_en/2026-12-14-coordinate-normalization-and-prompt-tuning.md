# 2026-12-13 Coordinate Normalization and Prompt Tuning

## Objective

What today's work had to solve:

- Validate the path "OCR reads text from images → hand it to the LLM for invoice parsing", and compare it against the PDF text-layer path.
- Find out why the OCR path and the PDF path disagreed, and bring the field-level scores of both paths into alignment.
- Use a medical receipt as a sample to test how the prompt affects line-item parsing quality.

## Problems

- Symptom: OCR text was sorted by `y1` first and by `x1` when `y1` tied, then handed to the LLM. The parsed result **swapped the seller tax number with the buyer tax number**, scoring `field_score 64.29 / item_f1 100.0 / final_score 75.0`, while the same invoice via the PDF text layer scored `100.0 / 100.0 / 100.0`.
  - Why it matters: one invoice, two paths, two different results means the error is not in recognition quality but in text line ordering; and a buyer/seller swap propagates straight into business logic, which is unacceptable.
- Symptom: Comparing the OCR output with coordinates against the invoice image confirmed that text boxes **visually on the same line differ in `y1` by roughly 3–6 px**.
  - Why it matters: under strict `(y1, x1)` sorting, a box whose `y1` is slightly larger gets pushed after that line, reversing left/right order within the line and causing field misassignment.
- Symptom: The medical receipt prompt asked only for quantities, not units, so the parser **merged two line items into one**.
  - Why it matters: with an incomplete field list, the model merges rows on its own interpretation, corrupting both the line count and the amount allocation.
- Side observation: on the uncorrected OCR path, `item_f1` was already `100.0`, meaning the line items themselves were fine and the errors were concentrated in fields outside the table (buyer/seller tax numbers).

## Approach

- What was tried: **row normalization on `y1`** — text boxes whose `y1` differ by ≤20 are treated as the same row; within a row, all boxes take the row's minimum `y1`; then sort by `(y1, x1)` and send to the LLM.
  - Why this one: the drift comes from uneven text baselines or slight skew on the same line, not from recognition error; unifying the row baseline is more direct and touches less code than further tuning the sort rule.
  - What was dropped: keeping strict per-row `y1` comparison after loosening the sort tolerance, and re-running OCR for higher accuracy — the coordinates themselves were not misrecognized, only the row baseline was inconsistent.
- Where the threshold 20 comes from: the invoice's row height is about 30–40 px, so half a row height absorbs within-row `y1` jitter without merging two vertically adjacent rows into one.
- What was tried: revise the medical receipt prompt to **explicitly include "unit" in the field list and require per-line item output**.
  - Why this one: the missing field was not a model capability issue but a prompt omission; completing the field list resolves it.
  - What was dropped: post-processing to split the merged line items — reconstructing the original two rows from already-merged text is impossible, the information is gone.

## Data

- E-invoice (PDF text-layer path): `field_score 100.0 / item_f1 100.0 / final_score 100.0`
- E-invoice (OCR path, `y1` unnormalized): `field_score 64.29 / item_f1 100.0 / final_score 75.0`
- E-invoice (OCR path, after `y1` normalization): `field_score 100.0 / item_f1 100.0 / final_score 100.0`
- Medical receipt (before prompt revision): two line items merged into one; **no quantitative score recorded**
- Medical receipt (after prompt revision): line items parsed correctly row by row; **no quantitative score recorded**
- Test set size: single-invoice validation only (1 e-invoice, 1 medical receipt); no batch run yet. LLM call count and latency were not recorded.

## Deliverables

- The `y1` row-normalization logic: same-row detection by difference threshold + row-wide minimum `y1` + `(y1, x1)` sorting.
- A revised prompt for medical receipts (adds the "unit" field, requires per-line item output).
- The three scoring records above, for later regression comparison.

## Open Questions

- The threshold 20 is currently a fixed constant; it should adapt to document type and render DPI, or be derived automatically from row height.
- Row normalization only fixes left/right order within a row; merged cells spanning rows and column assignment in multi-column layouts are still unverified.
- The medical receipt path has only a qualitative conclusion and no quantitative score; it needs to be folded into the same evaluation scheme.
- The test set is still dominated by single invoices; sample size and document-type coverage are insufficient to claim a stable gain.
- `item_f1` stayed at `100.0` even in the failing case, showing the current metric is insensitive to errors in fields outside the table; field weights and coverage need review.
