# Track 1 evidence — blocked codes kept

Core v117. The base tree is the milestone tip before this track
(this milestone's plan commit, which holds the P0 result). The branch tree is the
working tree that keeps the four codes (`ITEMIZED_TOTAL_WITH_GAMBLING_LOSSES`,
`FAMILY_VALIDATION_BLOCKED`, `LOOKUP_MISS`, `EXCLUSIVE_PRESENCE_CONFLICT`). Both replays use the same recorded
lists and the same six synthetic returns as the P0 census.

## Recorded lists

775 lists. Outcomes match on both trees: 76 success, 688 refused
(`RETIRED_SALE_COMPANION`), 11 error. Closing-record selection on the
successful runs matches too: 71 `derivation-record.v9`, 5
`derivation-record.v10`, and no `derivation-record.v11`. Every list's
snapshot digest is the same on both trees. Nothing in a recorded list
changed.

## Synthetic returns

Four controls are the same on both trees, including values, reason
sentences, questions, active codes, snapshot, and record schema:
`base-return`, `gambling-losses-no-itemized-assertion`,
`itemized-assertion-no-losses` (all v9), and
`family-validation-valid-loss-control` (v10, because a derived pin is
present and no kept code is).

`itemized-total-with-gambling-losses` changes one blocked row,
`tax.us.2025.rule.form1040-line12e`, from `DEPENDENCY_INVALID` to
`ITEMIZED_TOTAL_WITH_GAMBLING_LOSSES`. The closing record moves from v9 to
v11. That line's active code changes with it, so the saved page uses the
new sentence. Values, reason sentences, and questions do not change.

`family-validation-code-w-on-gain` changes one blocked row,
`tax.us.2025.f1099b.covered-w-st.member-validation.synthesized`, from
`DEPENDENCY_INVALID` to `FAMILY_VALIDATION_BLOCKED`. The closing record
moves from v10 to v11 because the kept code wins over the derived pin.
Values, reason sentences, questions, and active codes do not change. No
form field binds that synthesized rule, so the page keeps the wash-sale
sentences it already showed and does not draw the new code sentence.

## Repair after review

The replays above ran on the first build, which also kept
`BASIS_NOT_REPORTED_ON_COVERED`. The owner dropped that code
(2026-12-01): the covered-flag row records `DEPENDENCY_INVALID` with the
token in `missing`, as ADR 0084 Decision 3 says, so no row on those
replays changes because of it. The first build also stopped a Box C or
Box F question from naming its sale when the member check recorded
`FAMILY_VALIDATION_BLOCKED`. The repair reads that code the way the
question used to read `DEPENDENCY_INVALID`, and
`tests/test_sale_question_names_live.py` covers the gain cases. The
775-list replay was not re-run after the repair.

## What this does not claim

The full `pytest` suite is the merge gate and was not re-run here. The
fast lane, mypy, and the touched live modules are in the track report.
