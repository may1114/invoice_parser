# 2026-12-13 Multi-page PDF Reading and Automated Testing

## Objective

- Run the full "PDF read → field extraction → JSON" pipeline on existing e-invoices (general invoices), and replace manual field-by-field checking after every code change with an automated test so improvements can be measured.
- Add multi-page PDF support and fix the issues exposed in the data model and JSON serialization.

## Problems

- **Manual comparison is slow and unmeasured**: with no ground truth, results could only be eyeballed, so a change gave no signal on whether it helped or hurt.
- **Only the first page was read**: the reader assumed one invoice equals one page, so multi-page invoices silently lost content.
- **"Multi-page" is ambiguous**: it can be an itemized attachment, or a single invoice split because there are too many line items.
- **Mixed page types within one PDF**: page 1 has a usable text layer, while page 2 is a scan that must go through OCR.
- **Unstable line-item extraction**: key-value fields outside the table (header, tax number, total) parse reliably, but line-item fields inside the table often fail due to layout variance.
- **Optional field deserialization errors**: a field may or may not have a value; declaring only `str | None` without a default tends to trigger type validation/conversion issues when the object is built from JSON.
- **Decimal cannot be serialized directly**: Python's built-in `json` module cannot serialize a `Decimal` object, raising a TypeError when producing JSON.
- **Two strategy questions remain open**: how to exclude already-extracted fields from the model input; what score is high enough to stop calling the model.

## Approach

- **Build an automated test**: hand-curate existing e-invoices into ground-truth JSON, compare it against recognition output, and re-run after every code change.
- **Roll out parsing in two versions**: V1 sends the text read from the PDF straight to the LLM, falling back to OCR first when the text layer is unreliable, with both scored against the same ground truth; V2 extracts by key-value rules first and sends only what was not captured to the model, cutting cost and variance.
- **Rework the reader to process page by page**: decide OCR per page, classify each page as main invoice content or itemized attachment, and emit them separately, supporting mixed text-layer / scan pages.
- **Give optional fields a default value**: declare fields such as `str | None` together with a default (e.g. `= ""`), so assigning a JSON object to the model causes no type conversion problems.
- **Add a custom serializer**: introduce a `DecimalEncoder` that converts `Decimal` to a string to preserve financial precision instead of casting to float, passed to `json.dumps` via `cls=`.

```python
class DecimalEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, Decimal):
            # Keep as string to preserve financial precision; do not cast to float
            return str(obj)
        return super().default(obj)
```

```python
json.dumps(report, ensure_ascii=False, indent=2, cls=DecimalEncoder)
```

- **Ruled out**: casting `Decimal` to float (loses financial precision); keeping the simplified "first page only" logic (guarantees data loss on multi-page invoices).

## Data

- Test set size: not yet counted; to be filled in after V1 runs, starting with coverage of different layouts and page counts.
- Accuracy: no complete measurement yet, so no X% → Y% comparison is available.
- Observed so far: a single sample passed amount validation, 225.47 + 13.53 = 239.00, matching the total (in words: 贰佰叁拾玖圆整).
- Metrics still to add: field accuracy, processing time per document, number of model calls.

## Deliverables

- Automated test code: ground truth and recognition output now compare automatically.
- Reworked PDF reader: multi-page support and mixed text-layer / scan pages.
- Data model: default values for optional fields in place.
- JSON serialization: `DecimalEncoder` helper implemented.
- Both parsing strategies designed, with V1 validated on real data.

## Open Questions

- **Exclusion mechanism for extracted fields**: how to send only the uncaptured part (mainly line items) to the model, avoiding duplicate parsing and conflicting results.
- **Score threshold for skipping the model**: needs data from V1 before it can be set.
- **Test set size and metric baseline**: samples must keep growing and be measured.
