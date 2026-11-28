# Track 1 — derived attachment rows

ADR 0092 Decision 3 is demonstrated on a checksum-verified scratch core
v110. The scratch package adds one Form 8949 Box C proceeds itemization.
The two sales carry proceeds of 2,100 and 3,300, and the demo attachment
saves a subtotal of 5,400 with citations to both sale findings. The
production page renderer embeds the validated saved model. The incumbent
Form 8949 on that scratch package still depends on the scalar proceeds rows.
The production sale definitions, core members, and return migration are
outside this track.

## Implementation

- `attachment-rule.v13` adds positive `collect_subject_results` rows to the
  v8 shape. Each row set names the exact publisher and subject pins, result
  symbol, and source family. `artifact-package.v46` admits the new attachment
  schema. Each registry manifest adds one checksum.
- Package admission joins the exact publisher and subject to the family,
  closure mapping, subtotal calculation, and tie-out. A derived part has a
  single family and subtotal and no adjustments. Its active subtotal path
  sums the declared per-subject results over that family and its empty path
  requires closure before publishing zero. Admission rejects an asserted
  result symbol or a column with both row sources. The validation graph
  still requires member validation before the attachment publishes.
- The runner reads the subtotal's exact-one current-subject resolver, in
  subject order. It blocks on absent, ambiguous, or blocked results before
  tie-out. Derived row pins cause the attachment to use the existing
  `derived-finding.v3` format. The v8 assertion path retains its prior format.
- The projector checks the attachment, subtotal, and row findings against
  their same-run publication acts. The shared check recomputes the finding
  ID from its symbol, value, and pins and separately verifies the act ID.
  The projector checks the declared publisher's same-run publications for
  every current sale before matching the subtotal's pins to the ordered
  rows. Each selected row's input pin must lead to the current sale.

## Replay and controls

Run from the repository root with `timeout 200 python3
docs/phases/engine-breadth/milestones/sale-amounts-once-evidence/track1_probe.py`
as a single shell line.

| Case | Expected result |
| --- | --- |
| Published v108 and v109 | Both save incumbent Box C proceeds rows in order. Baseline census is two saved runs and zero errors. The error set is empty. The probe verifies the core, release, registry, and attachment bytes against the ratified main merge. |
| Paired v109 and scratch v110 | Exactly one paired synthetic act list changes. The ledger adds the two sale publications in subject order, the 5,400 subtotal, and the demo attachment in that order. Existing sections, attachment dispositions, and ledger outcomes remain equal. |
| Scratch v110 with no asserted proceeds | The demo attachment saves ordered derived rows of 2,100 and 3,300. The saved page contains the exact validated model and its two sale citations. |
| Real zero and closed empty | A sale with zero proceeds contributes an actual row alongside the 3,300 sale. A closed empty family yields a zero subtotal and an inapplicable attachment. |
| Missing, ambiguous, and blocked subjects | The subtotal and attachment both block `DEPENDENCY_INVALID` naming the affected sale. The ambiguity control injects a second same-subject publication in the live runner. |
| Unclosed family | The subtotal blocks `SOURCE_SET_UNCLOSED`. The attachment blocks at its missing family-validation prerequisite. |
| Closed family with an invalid member | A long-term sale in the short-term family produces a `HOLDING_PERIOD_MISMATCH` witness. Both proceeds results and the 5,400 subtotal publish. The attachment blocks on its missing member-validation prerequisite and produces no publication or citation group. The live control removes only that compiled prerequisite. The same member failure and subtotal remain, and the control publishes the attachment. |
| Removal | The remaining sale contributes the sole 3,300 row and citation. |
| Correction | A superseding sale finding changes the first row to 2,200 and the subtotal to 5,500. The citation follows the superseding sale finding. |

The committed projector controls delete, duplicate, reorder, misattribute,
or replace a serialized row, make a row finding disagree with its act,
and change the part tie-out. They also delete a real zero and restore a
removed or superseded row. The forged-ID control rewrites the publication
act, ledger, subtotal pins, and attachment row to agree with the forged
ID, and recomputes both parent IDs. The ambiguity control adds a second
correctly hashed publication and ledger row for a current sale and its
declared publisher, with the subtotal still pinning the original result.

The package controls attempt to admit both representations, duplicate a
column identifier, remove closure or member validation, substitute the
publisher pin, and lose the declared tie-out. Replay controls remove,
duplicate, or reorder a new ledger row and change one incumbent outcome.
Each control checks that its intended gate refuses the change.

This is one-column synthetic evidence against two older cores and a scratch
successor. The recorded-return census and migration belong to Tracks 2 and 3.
