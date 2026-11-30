# Track 1. The return answers what its record proves

Scope is in the [milestone plan's Track 1 entry](../answers-record-proves.md#tracks)
and dispositions are in [Decisions 6–10](../answers-record-proves.md#decisions).
See [P0](p0.md) for the design. Synthetic `demo.*` data only.

## What changed

Core v111, registry v109 and release v109, generated from v110, v108 and
v108 by `tools/package_successor.py` through
[`track1_build.py`](track1_build.py). The build record is
`track1-build.json`: the change set, the generated digests and each rule
file's digest. No inherited inconsistency. No schema, operation, evaluator,
runner or kernel change; no published file edited.

Eleven rules, all `computation`:

| Rule | Version | Schema | What it is |
| --- | --- | --- | --- |
| `rule.f1099int.b8-recorded-amount` | v1 | `rule-artifact.v16` | Presence helper: sum of current box 8 members, no closure; 0 with none |
| `rule.odc.other-dependent-marked-rows` | v1 | `rule-artifact.v16` | Presence helper: 1 when a current other-dependent box is on either roster; else 0 |
| `rule.line2a-scope.f1099int-tax-exempt-effective` | v1 | `rule-artifact.v17` | Effective answer: the answer if current; else box 8 above 0 proves `no`; else asks |
| `rule.ctc.other-dependent-effective` | v1 | `rule-artifact.v17` | Effective answer: the answer if current; else a marked row proves `no`; else asks |
| `rule.f1098-scope.mortgage-statement-effective` | v1 | `rule-artifact.v17` | Effective answer: the answer if current; else a closed Form 1098 family with a box 1 member proves `false`; else asks (Decision 9) |
| `rule.form1040-line2a` | v5 | `rule-artifact.v3` | v4's expression on the effective answer |
| `rule.form1040-line12e` | v5 | `rule-artifact.v4` | **v3's** expression on the effective answer, so `F1098_SCOPE_CONTRADICTION` returns |
| `rule.ctc-sch8812-line-6` | v3 | `rule-artifact.v14` | v2's expression on the effective answer |
| `rule.odc-dependent-present` | v2 | `rule-artifact.v14` | v1's expression on the effective answer |
| `rule.odc-child-marked-conflict` | v2 | `rule-artifact.v14` | v1's expression on the effective answer |
| `rule.odc-relative-marked-conflict` | v2 | `rule-artifact.v14` | v1's expression on the effective answer |

Each consumer differs from the file it is copied from only in its version,
its notes (the predecessor's notes plus one sentence), and the answer's
name replaced by the effective answer in `ref`, `requires`, pins and
`blocked.missing`. A category literal keeps the answer's fact type.

The repair published core v112, registry v110 and release v110 using
`tools/package_successor.py`. The v112 package replaces the marked-row
helper and both conflict guards and adds two per-member rules. Its registry
appends all five citizen checksums and the v112 package checksum. The release
pins the new registry. Published versions and schemas retain their bytes.
Core v112 supersedes v111, which treated the presence of a checkbox as an
affirmative mark. Core v111 remains available as explicitly pinned history.
The numeric latest-core selector picks v112. A fresh workspace has no
adoption pin, and sale-only adoption requires an explicit target.

## Answer paths

- **Line 2a.** The effective answer uses the current recorded answer if
  present. Otherwise a positive subtotal of current Form 1099-INT box 8
  amounts proves presence. The helper pins each amount, and line 2a still
  requires closure to calculate the amount.
- **Other dependent.** The effective answer uses the current recorded
  answer if present. Otherwise the marked-row helper proves presence
  when either roster has a current affirmative box. Core v112's two
  per-member rules read each box independently of closure and credit
  eligibility. The helper and both conflict guards read those results.
  An unchecked box contributes zero. A current affirmative box paired
  with an answer that no other dependent was claimed still blocks. With
  an unanswered question and a proving box on an open roster, the line
  asks for completeness.
- **Form 1098.** The effective answer takes the recorded answer if present.
  Otherwise it reads the closed family directly. The proved answer pins
  the box 1 finding, the closure finding, and the family. An open family
  with no recorded statement still asks only for completeness (Decision 9).
  Line 12e restores `F1098_SCOPE_CONTRADICTION` with the generic wording
  (Decision 10).

## Sale adoption

Core v110, v111 and v112 use the sale-object writer and the same retired
companion set. Direct adoption uses the v109 sale retirement vocabulary
even when the immediate predecessor is already sale-only. The migration
removes or retracts current retired facts and checks the projected
candidate for any survivor before appending the batch. A migrated v110
or v111 workspace adopts v112 with one adoption act. The saved-log tests
exercise v78, which permits orphan companions, and v109, which requires
matched sales, as well as both sale-only predecessors. The writer tests
enter a fresh sale on v112 and correct a sale after adoption. Coordinator
runs on the saved logs check the derived proceeds and their sale pins,
and the tests check that no retired sale facts remain current.

## Verification

The original v111 coverage remains in place.

- `tests/test_answers_record_proves_v111_package.py` (fast, 16): v111 moves
  only the eleven rules and adds no Form 1098 helper; each consumer is its
  source expression with the effective answer and no `ref` to the answer;
  line 12e v5's contradiction guard reads the effective answer beside the
  statement count; each effective answer's path is `source_nonempty` on the
  answer and its default never reads the answer; the helpers need no
  closure and default to 0; registry v109 is add-only with the eleven
  citizens' checksums and the v111 package; release v109 moves only the
  registry; loader entries carry v110; no scratch text in the published
  rules and no product module names the evidence directory.
- `tests/test_answers_record_proves_v111_live.py` (`live`, 12): through
  `live_coordinate_run` on v110 and v111, each answer's recorded, proved,
  unproved and proving-row-family-open paths; the answered open-family hold
  cases of derived-answers; the restored Form 1098 block with generic text
  (Decision 10); Form 1098 with nothing recorded and the family open asks
  only completeness, as v110 (Decision 9); the answered base publishes
  v110's amounts; the effective answers' provenance.

The saved-input cases cover checked and unchecked boxes on both rosters,
a correction from checked to unchecked, and completeness questions with
an open roster. Provenance assertions identify the recorded answer, both
box 8 findings in the two-amount case, the exact marked-row helper edge,
and the Form 1098 member and closure. Publication checks verify the
successor delta and loader entries. The affected modules, schema registry,
fast lane and mypy checks passed.

## Replay

[track1_replay.py](track1_replay.py) compares committed v110 and v112
through the real coordinator. It reuses the P0 inputs and snapshots.
The replay migrates each input to the sale-only surface before comparing
the two cores. The separate saved-log adoption tests cover the direct
upgrade path.

[The pins](track1-replay-pins.json) record the outcomes, preparation failures
and page moves. For paired runs with unchanged pages, they also fingerprint
the report delta for each list, including the dispositions and pins on
added rows. [The summary](track1-replay-summary.json) gives the census.
[The expected move deltas](track1-move-deltas.json) pin all report changes
and the residual page, model and explanation graph changes by synthetic
case. The Form 1098 exception requires a current statement, the current
contradicting answer and the actual `F1098_SCOPE_CONTRADICTION` report
row.

- 809 lists across three shards, including 775 recorded and 34 synthetic.
- 797 lists reached both coordinator runs and succeeded on both cores.
  The other 12 had shared preparation failures during the sale-only
  migration, before either coordinator ran.
- Zero recorded lists moved on the page. Eight synthetic lists moved
  as expected. A proved mark publishes 13 fields on each of the child,
  relative and combined cases. A positive box 8 subtotal publishes 24
  fields on each of two cases and changes four blocked reasons on each.
  The closed Form 1098 contradiction blocks 19 fields. The open box 8
  and child roster cases change 28 and 13 reasons, respectively.
- The final comparison leaves zero unexpected differences. The recorded
  corpus has no unanswered proof or Form 1098 contradiction. Those paths
  are demonstrated by the synthetic cases.

[The controls](track1-replay-controls.json) reject the twelve standard
mutations, a nominee-reduction report code change on a moving page, and
the removal of the recorded-answer input pin from the effective answer's
report row on the unchanged `synthetic/ctc-child-agreed` page. The four
answer-blind controls expose newly blocked fields on the scratch core.
The committed successor preserves publication on those four returns.
