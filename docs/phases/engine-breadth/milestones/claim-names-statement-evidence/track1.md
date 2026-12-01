# Claim names its statement, Track 1

A borrowing-wide answer that belongs to one statement now names that
statement on the saved page. The name is the same heading the report card
already uses. Answers that belong to the borrowing as a whole are unchanged.

## Which claims carry a statement

`_mortgage_borrowing_explanation` puts a current finding into
`recordedApplicableClaims` when the fact has a `borrowing` key and its type
starts with `tax.us.2025.mortgage.` (or is the borrowing-year ceiling).
`_mortgage_support_slot` keeps the fact type as the slot when the only
identity keys are `borrowing` and `tax-year`. Any other non-empty string key
is packed into the slot. A statement identity is a non-empty `statement` key.
The payer is packed with it, and a support marker also packs `support-kind`.

These declared fact types carry `payer`, `statement`, `tax-year`, and
`borrowing`, so a current finding of one of them is a statement-keyed claim:

| Fact type | Extra slot key |
| --- | --- |
| `tax.us.2025.mortgage.report-payment-comparison` | none |
| `tax.us.2025.mortgage.report-payment-copy-or-correction` | none |
| `tax.us.2025.mortgage.report-payment-comparison-unresolved` | none |
| `tax.us.2025.mortgage.report-payment-comparison-withdrawn` | none |
| `tax.us.2025.mortgage.payment-comparison-support-marker` | `support-kind` |
| `tax.us.2025.mortgage.report-membership` | none |
| `tax.us.2025.mortgage.report-link-status` | none |
| `tax.us.2025.mortgage.f1098-link-support` | none |
| `tax.us.2025.mortgage.effective-proceeds-support-count` | none |

`tax.us.2025.mortgage.report-effective-support-coverage` and
`tax.us.2025.mortgage.local-proceeds-answer-count` have a statement and no
borrowing, so they never enter a group. The marshal's
`payment-comparison-applicability-unresolved` source is not a fact-lattice
finding, so the projector does not list it. Form 1098 link facts
(`tax.us.2025.f1098.borrowing-inclusion` and its siblings) are report
relationships, not recorded claims.

On the connected two-report run, the current statement-keyed claims are the
two payment comparisons. A copy-or-correction run lists the two copy facts
instead. An ordinary asserted support marker is a current claim; the
fully supported run does not itself publish marker findings into this list.
The bridge fact types above were not current claims on that run. The label
is attached from the keys, not from a fixed list of fact types, so a later
current finding of one of those types is named the same way.

## What the key resolves to

The report card heading is the recorded statement label, the recorded payer
label, and the tax year, joined with commas and dropping any blank part:

```text
[statementLabel.statement, statementLabel.lender, report.taxYear]
```

`_statement_label` supplies those recorded entity labels. The card includes
the payer whenever the payer entity has a current label, including when the
statement labels already differ. A statement-keyed claim stores that same
string on `statementLabel`. The keys on the claim are the ones resolved, so
a support marker names the payer and statement on its own slot.

The stock synthetic pair records both statements as "Synthetic Form 1098"
and both payers as "Synthetic lender", so both cards, and both labeled
rows, share one heading. That is the card's own limit. Giving the two
payers different labels makes the headings, and the rows, differ. A
different string from the card would break the contract that the row uses
the card's label.

Borrowing-wide claims have no `statement` key and no `statementLabel`.

## Readers

| Reader | What it does with `recordedApplicableClaims` |
| --- | --- |
| `packages/presentation/pages/citation-walk.v1.html` | `Object.entries` draws title, value, and whether `findingId` is in `consumedFindingIds`. A non-empty string `statementLabel` is appended as `— for <label>` between the value and that consumption clause. |
| `tools/presentation_harness/examples/pages/citation-walk.v1.html` | The same functions. `tests/test_f1098_circumstances_explanation.py` requires the two copies to match. |
| `_validate_mortgage_borrowing_explanation` | A v4 claim with a statement key must carry a non-empty `statementLabel`. A borrowing-wide claim, and every earlier explanation version, must not. |
| `tools/recorded_replay.py` | Still records only this dictionary's key order (`recordedApplicableClaims@keys`). The slot keys are unchanged. |
| Tests | `tests/test_mortgage_borrowing_calculation.py` looks up borrowing-wide claims by fact type and now renders the product page for the two statement-keyed controls. `tests/test_recorded_replay_full_surface.py` checks key order on a synthetic dictionary. |

Published `presentation-model.v2` and `presentation-model.v3` declare
`mortgageBorrowingExplanation` as an empty object, so they do not constrain
a claim. No new schema version. The explanation stays
`mortgage-borrowing-explanation.v4`.

## Shape

The plan's recommendation holds. The projection adds `statementLabel` only
on a claim whose keys include a statement. Both page copies append
`— for <statementLabel>` to that row. Borrowing-wide rows render as before.

## Live controls

Both controls use `live_coordinate_run`. The page under test is the product
`citation-walk.v1.html` renderer, not a reimplemented string.

The payment-comparison control is two reports on one borrowing, with the
shared statement label and distinct payer labels "Synthetic lender A" and
"Synthetic lender B". On the plan commit's projector and page, the two
rendered rows were the same sentence:

```text
All payments on this report are separate from the exact peer report: different-payments — used in this result
```

The support-marker control asserts one comparison marker on the first
report only. On that base the row was:

```text
Current exact-pair support used by the payment-comparison readiness gate: ready — not shown as used
```

With the label, the comparison rows differ and each ends its claim with
`— for Synthetic Form 1098, Synthetic lender A, 2025` or the lender B
heading, then `— used in this result`. The marker row names lender A and
does not name lender B. Borrowing-wide rows have no `— for`.

## Nothing else moved

Twelve before-and-after projections: eight synthetic mortgage cases, the
closed-empty family, and three recorded demo histories. Every derivation
report matched. After removing `statementLabel` from claim objects, every
presentation model matched. The field was added only on statement-keyed
payment-comparison or copy-or-correction claims, and only in `conflict`,
`connected`, `copy`, `orphan`, `separate-payments`, and `unlinked`. Each
added value was `Synthetic Form 1098, Synthetic lender, 2025`.
`two-borrowings`, `singleton`, `closed-empty`, and the three recorded
histories were unchanged. No line value, block code, or other block moved.

## Checks

`tests/test_mortgage_borrowing_calculation.py` passed (71 tests). The
other mortgage modules (`test_mortgage_borrowing_recording.py`,
`test_mortgage_borrowing_review.py`, `test_mortgage_projection_reuse.py`,
`test_mortgage_borrowing_checksum_generator.py`), the page-parity module,
and `tests/test_recorded_replay_full_surface.py` passed in the same run
aside from the one v3 downgrade that still carried the new field. That
downgrade now strips `statementLabel` the way it already strips
`peerIdentityStatus`, and the calculation module was re-run green.
`tests/test_presentation_*.py` passed 113 tests. Three
`test_presentation_runner_cleanup.py` cases failed while Node wrote a
color warning onto stderr that the test parses as JSON. The same one of
those cases fails on the plan tree under that environment, and the three
pass when `FORCE_COLOR` and `NO_COLOR` are unset. `node tools/presentation_harness/check_mortgage_renderer.mjs`
passed. `python3 -m mypy` passed across 587 source files. Envelope scan of
`github/main..HEAD` is clean.

CI remains the merge gate. The full suite was not run.

## Reproduce the replay

Run from the repository root. The base projector is the plan commit, found
by its subject, loaded at the same module entry. Compare derivation reports
byte for byte. Strip `statementLabel` and compare the rest of each
presentation model.

```bash
set -e
WORK="$(mktemp -d)"
export TMPDIR="$WORK" PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0
BASE="$(git log --format=%H -1 --grep='^plan(claim-names-statement)')"
git show "$BASE:packages/derivation/presentation_projection.py" > "$WORK/base.py"
```

The capture and compare follow the mortgage-explanation-membership Track 1
replay: `before` execs `base.py` into `packages.derivation.presentation_projection`
before importing `tests.test_mortgage_borrowing_calculation`, then runs
`connected`, `separate-payments`, `copy`, `conflict`, `unlinked`,
`two-borrowings`, `orphan`, `singleton`, `closed-empty`, and the three
recorded demo histories `entry_loop_t1/workspace/acts.jsonl`,
`entry_loop_v70/workspace/acts.jsonl`, and
`entry_loop_v70/complete-core-return.jsonl` through `live_coordinate_run`.
`after` uses the tree as it stands. Equality is the derivation report, and
the presentation model with `statementLabel` removed from each claim.
