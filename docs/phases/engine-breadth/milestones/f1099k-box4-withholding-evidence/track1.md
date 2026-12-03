# Track 1 evidence — Form 1099-K box 4

Core v120, publication registry v118, and demo release v118 add a Form
1099-K box 4 amount with its own statement-keyed fact, family, and
horizon-keyed closure. The subtotal keeps cents and Form 1040 line 25b
rounds the combined withholding once. The line's saved explanation
reaches each box 4 finding by its recorded statement name.

The upgrade save accepts explicit box 4 answers at the payer, statement,
and tax-year coordinates of the existing records. It checks coverage
before writing the batch, and retracts the replaced answers within that
batch. The original findings remain available to v119 revisions. The
v120 projection asks for missing amounts and asks for statement review
when a box 4 finding lacks a matching gross-amount finding. A readiness
rule reads the coverage issues projected for that run. The existing
Schedule 1 sale checks still apply. The v120 loss-reason rule separately
retires its former backup-withholding stop.

When the v120 closure is open, or it is closed but a box 4 amount is
missing or has no matching statement, line 25b still asks every
question that v119 asked for its other withholding sources. The runner
collects the v11 line's original guards separately from the two new
checks, so the new closure, amount, or review question adds to the
existing questions without replacing them. The box 4 gates name core
v120 exactly; a package test fails if another core carries the v11
line or the box 4 subtotal without being added to them. Statement review on v120 reads box 4 from the successor fact.
After a re-answer or a correction, it shows the current amount and
finding.

## Live controls

1. Changing the supported demo statement from zero to $150 increases
   lines 25b, 25d, and 33 by $150. It increases the demo refund by $150
   and reduces the balance due by $150 in the amount-owed case. Income
   and tax values tie out.
2. Two statements with the same displayed name each contribute $0.29.
   The saved line 25b explanation reaches the two distinct finding IDs
   through the $0.58 subtotal. The combined line rounds to $1. Statement
   names that collide carry the payer name. In headless Chromium, both
   the product page and the harness copy expand line 25b through the
   subtotal and name each box 4 input with its amount by statement and
   payer. Pages without a box 4 input omit the trace labeling and render
   byte-identically to the base.
3. Closed-empty and an explicit zero preserve the payment and refund
   amounts. Missing, false, and displaced box 4 closures block with
   the independent all-statements question.
4. A legacy box-4-only finding asks for statement review. Two payers
   sharing a statement entity still need separate box 4 answers. An
   unreadable amount blocks while the family is closed. A separate
   unsupported sale circumstance still blocks Schedule 1.
5. The pinned v119 revision replays to a snapshot produced on the
   milestone base. The snapshot holds the report, model, findings and
   rendered page digests and the line 25b, 25d, 33 and 35a values, in
   `tests/fixtures/f1099k_box4_v119.json`. Upgrade preserves the
   full statement identity and the explicitly re-entered amount. It
   makes the new finding current, leaves the closure open until it is
   confirmed, and publishes $150 on line 25b once it closes. The
   control covers duplicate save, correction, late entry and removal,
   displaced closure, downgrade refusal, and a zero amount alongside
   Form 1099-G withholding.

On pinned v119, the positive amount leaves line 25b at zero, the
successor subtotal and its explanation are absent, a zero statement
publishes without the new closure, and a box-4-only finding publishes
without a statement-review question. The v119 replay control compares
against the base-produced snapshot, not a second candidate run.

## Recorded replay

The [comparison](track1_replay.py) reads the deduplicated census,
applies the sale migration, and compares every pre-existing published
and displayed value. It supplies a synthetic closed-empty box 4
attestation only for v120 and only after the census confirms the
list carries no Form 1099-K. It compares the values in memory and
reports counts. The census found 0 lists with Form 1099-K. The 11
migration errors occurred before either core ran.

| Versions | Lists | Equal | Sale migration errors | Publication values | Displayed values |
| --- | ---: | ---: | ---: | ---: | ---: |
| v119 / v120 | 775 | 764 | 11 | 207,235 | 32,287 |

## Tests

After the second review repair:

- The focused live and package modules passed all 19 tests, including
  the rendered trace in headless Chromium, the base-produced v119
  snapshot, and the closed-closure amount and review cases.
- `python -m mypy` passed.
- `pytest -m "not live"` passed with 2,425 passed and 8 skipped.
- `pytest` passed with 8,481 passed and 25 skipped.
