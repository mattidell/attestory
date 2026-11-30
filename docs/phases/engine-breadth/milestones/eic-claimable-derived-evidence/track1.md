# Track 1. The credit stops re-asking whether someone can claim you

Scope is in the [milestone plan's Track 1 entry](../eic-claimable-derived.md#tracks)
and dispositions are in [Decisions 5–6](../eic-claimable-derived.md#decisions).
See [P0](p0.md) for the design. Synthetic `demo.*` data only.

## What changed

Core v113, registry v111 and release v111, generated from v112, v110 and
v110 by `tools/package_successor.py` through
[`track1_build.py`](track1_build.py). The build record is
`track1-build.json`: the change set, the generated digests and each rule
file's digest. No inherited inconsistency. No schema, operation, evaluator,
runner or kernel change; no published file edited.

Three rules, all `computation`:

| Rule | Version | Schema | What it is |
| --- | --- | --- | --- |
| `rule.eic.line12a-proves-not-claimable` | v1 | `rule-artifact.v16` | Presence helper: 1 when the current line 12a answer is No; 0 when that answer is Yes or when no line 12a answer is current |
| `rule.eic.not-claimable-as-dependent-effective` | v1 | `rule-artifact.v17` | Effective answer: the recorded credit answer if current; otherwise a helper result of 1 proves yes; otherwise the existing credit question |
| `rule.eic-answer.not-claimable-as-dependent` | v5 | `rule-artifact.v14` | v4's expression, reading the effective answer |

The helper's 0 is presence evidence, not an answer. A recorded Yes selects
the line 12a path and still emits 0. The effective rule's answered path
copies the recorded credit answer and does not read line 12a. Its default
reads the helper. A helper result of 1 publishes yes on the credit fact.
Any other helper result blocks with `DEPENDENCY_ABSENT` and names the
credit fact, so the existing question is asked. There is no new
contradiction block (Decision 6). A category literal keeps the credit
fact's type.

The consumer differs from v4 in its version, its notes (the predecessor's
notes plus one sentence), and the two lazy reads of the credit fact, which
now name the effective answer. Its `requires` and pins do not name the
credit fact. It is not an entrypoint. Entrypoints are unchanged.

Core v113 is in the sale-only set. Its companion declaration and
covered-flag map carry v112's entries. The numeric latest-core selector
picks v113. Core v112 remains available and still reads the recorded
credit fact.

## Answer paths

A current explicit credit answer is the answer, beside line 12a No and
beside line 12a Yes. Line 12a No, with no credit answer, proves the
favorable answer and the credit question is not asked. Line 12a Yes proves
nothing, and with neither answer recorded the credit question stays.
A joint return does not read the effective answer; the existing
applicability guard still skips the check. A correction from line 12a Yes
to a current No proves the favorable answer from the current assertion.

On the proved single, unmarried head of household, and corrected single
returns, line 27a publishes 537. On the proved qualifying surviving spouse
return it publishes 236. Lines 32, 33, 34, 35a and 37 publish with them.
The other synthetic returns keep v112's line 27a, including an explicit
yes at 537, an explicit no at 0, and a joint return at 649.

## Sale adoption

Core v113 records each sale amount once, on the sale, with v112's retired
companion set. Direct adoption from v78 and from v109 retires current
companions and checks derived proceeds on v113. Sale-only adoption from
v110, v111 and v112 appends one adoption act, and a later sale correction
still derives proceeds. A fresh noncovered short-term sale can be entered
on v113.

## Verification

- `tests/test_eic_claimable_derived_v113_package.py` (fast): v113 moves
  only the consumer from v4 to v5 and adds the helper and the effective
  rule; the consumer is v4 with those two names swapped; the helper emits
  1 only for a recorded No; the answered path keeps the recorded credit
  answer and does not read line 12a; registry v111 is add-only; release
  v111 moves only the registry; loader entries carry v112; v112 is
  unchanged; no product module names this evidence directory.
- `tests/test_eic_claimable_derived_v113_live.py` (`live`): through
  `live_coordinate_run` on v112 and v113, an explicit answer beside line
  12a No and beside line 12a Yes, line 12a No, line 12a Yes, neither
  answer, a corrected line 12a assertion, and a skipped joint return.
  Provenance assertions name the exact finding ids. The two proved returns
  publish 537 on v113 and stay blocked on v112. Every other case keeps
  v112's line 27a and the same question.
- `tests/test_sale_only_adoption.py` (`live`) adopts onto v113 from v78,
  v109, v110, v111 and v112, and enters a fresh sale on v113.
- `tests/test_answers_record_proves_v111_package.py` and
  `tests/test_noncovered_sales_v78_switch.py` expect the latest core and
  the covered-flag set to include v113.

The package tests, schema registry, mypy on the changed modules, the fast
lane, the live credit tests and the sale-adoption tests passed.

## Replay

[track1_replay.py](track1_replay.py) compares committed v112 and v113
through the real coordinator. It reuses the design replay's inputs,
snapshots and provenance checks. Each list is prepared with the existing
sale-amount migration before either core runs. A migration exception is
recorded on both sides and neither coordinator runs.

[The pins](track1-replay-pins.json) record the outcomes, the preparation
failures, the page moves, synthetic provenance, the full-surface digest,
and a digest of report dispositions and provenance on pages whose fields
did not move.

- 797 lists across three shards: 775 recorded and 22 synthetic.
- 786 lists succeeded on both cores. The other 11 failed in sale-amount
  migration before either coordinator ran. The error records are the
  design replay's error set: 10 `FindingModelError` and 1
  `HorizonModelError`. These are shared preparation failures.
- The successful recorded runs add the adoption version and two report
  rows. No recorded field amount, disposition or credit question moved.
- Four synthetic lists with a current line 12a No and no credit answer
  move from a blocked line 27a to a published amount, and their credit
  question disappears. Line 27a is 537 for single, unmarried head of
  household, and the corrected single case, and 236 for qualifying
  surviving spouse. Lines 32, 33, 34, 35a and 37 move with line 27a.
  Each of those fields was blocked on v112. No previously published field
  changed amount or became blocked.
- The other 18 synthetic lists keep their field values, dispositions and
  credit questions. The counted-child probe's column count is 1 and the
  no-valid-SSN child's column count is 0. Both still require the remaining
  credit questions and still have a qualifying child present, and both
  bypass this question.
- 782 successful lists have no field move. Their report-disposition digest
  is `ea669726a675e5966d7ca646db58a3129a2e722319d147301415ae21a54eee9c`
  and their provenance digest is
  `79a3d3dafe78bf1806ed5767ad0b4cdb0156dde70573da6d5aa9e17bc0cfaa16`.
  The full-surface digest over all 797 lists is
  `7ab331b071472ac9dc13c29d23ecf3f08aa749d64c556fd2b7e3c42ee7a2b895`.

The executable compare checks exact synthetic provenance: the helper pins
the current line 12a assertion when one exists, emits 1 only for a
recorded No, and the effective answer pins either the explicit credit
assertion or that proof.

[The controls](track1-replay-controls.json) reject all 14 available
standard mutations on three synthetic outputs (a question, a graph value,
a report disposition, and an unrelated line amount are among them). The
answer-blind scratch core blocks the published line 27a amounts of 537 on
the explicit eligible return and on the filing-exception return, and it
publishes 537 where the safe cores publish zero on the explicit
unfavorable answer beside line 12a No. The two-way scratch core publishes
zero and removes the question on the unresolved line 12a Yes return. The
same line 12a Yes beside an explicit favorable answer still publishes 537,
and beside an explicit unfavorable answer still publishes zero. Dropping
the recorded-answer input pin from the effective rule's report row on the
unchanged `synthetic/single-explicit-eligible` page changes the surface
digest and does not move a field. The control cores are built in a
temporary directory at the next versions after the published tree
(package v114, registry v112, release v112, consumer v5).

To reproduce from the repository root, give the run its own system
temporary directory. The commands require the project's Python dependencies.

```sh
E=docs/phases/engine-breadth/milestones/eic-claimable-derived-evidence
P0_DIR="$(python3 -c 'import tempfile; print(tempfile.mkdtemp(prefix="eic-claimable-t1."))')"
mkdir "$P0_DIR/runtime"
export TMPDIR="$P0_DIR/runtime"
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH=.
python3 "$E/replay.py" prepare "$P0_DIR/inputs"
for shard in 0 1 2; do
  python3 "$E/track1_replay.py" shard "$P0_DIR/inputs/input-$shard.json" \
    "$P0_DIR/part-$shard.json" --workers 3 &
done
wait
python3 "$E/track1_replay.py" compare "$P0_DIR/inputs" "$P0_DIR"/part-*.json
python3 "$E/track1_replay.py" controls
```
