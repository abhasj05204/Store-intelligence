# Offline counting accuracy evaluation

Use only authorized, manually annotated footage. Prepare a CSV header:
camera_id,start,end,entries,exits. Times must include explicit offsets,
windows are half-open, and windows for a camera must not overlap. Counts
must follow the same eligible crossing definition as the intended product.
Preserve the exact model and calibration versions and label policy alongside
each evaluation dataset; keep raw footage and annotations outside Git.

```bash
uv run --locked python -m packages.vision.src.vision.evaluate \
  --truth /local/manual_counts.csv --observations /local/events.jsonl
```

The report contains separate entry and exit WAPE, total absolute error,
per-camera error, zero-truth false positives, and crossings outside labeled
windows. WAPE is undefined when total truth is zero; that case cannot
satisfy the aggregate target. Window-level absolute errors are summed
before division so overcounts cannot cancel undercounts. The 5% numerical
target is provisional and not a release approval. The evaluator cannot
verify manual label quality, staff classification, model/clip provenance,
camera uptime, observation coverage, or representativeness of the
evaluation set. All such evidence and worst-camera results need review.
No authorized retail evaluation data was supplied in this development
increment; no accuracy result is asserted.
