# Track 2 — Sale-only successor

Core v110 adopts registry and release v108. Twenty-eight per-sale
rules read proceeds, basis and any adjustment from the ten sale fact
types. Code B column (g) is reported basis less corrected basis plus
the wash-sale amount. The existing subtotal symbols collect the
per-sale results. Form 8949 v8 itemizes all 24 Form 8949 columns.
Schedule D v12 itemizes the four direct sale columns and still
itemizes the independent box 2a distributions.

The successor retires 28 companion facts, their families and closures,
the amounts-agree and amounts-check rules, the loader's companion
pairs for those facts, and the 20 duplicate input questions. The sale
families and their constraints and cross-family identity declarations
retain their published pins. Source closure, covered W separation and
statement boxes 4 and 7 remain part of the adopted graph.

The entry operations write one sale object in an ordinary member
transition. An edit supersedes the current sale with one assertion.
Eight successor question citizens link a blocked wash-sale amount to
the affected sale. The entry operation resolves the pinned question
producer and exact sale identity to either the sale's wash amount or
the covered sale's box 1g amount. A general sale edit also supports
proceeds, reported basis and corrected basis on the same object.

## Validation and agreeing twins

The package compiler follows the derived row's admitted source-family
and publisher pins through the existing validation graph, including
`projects_from` inheritance. It synthesizes the prerequisite on each
column publisher. A published amount pins the validation finding and
the current sale. The subtotal's exact-one subject-result read blocks
if a sale's publisher blocks. Consumers that read a derived subtotal
also retain family accounting through the recognized subtotal
authority.

The live Box C regression uses 1,000 in proceeds and 2,000 in basis.
Both cores publish −980 on Schedule D line 3 with a wash adjustment
of 20. With an adjustment of 1,100, v109 confirms the inputs agree
and both cores record `ADJUSTMENT_EXCEEDS_LOSS`, block line 3 with
`DEPENDENCY_ABSENT`, and block Form 8949. Removing the compiled
publisher and subtotal prerequisites makes the scratch successor publish
100 on line 3 while the attachment still blocks.

The successor proof covers 82 synthetic pairs and 164
saved runs, with an empty error set. It compares every published
Schedule D line and every Form 8949 and Schedule D itemization
amount against v109. Cases cover all ten sale types, every declared
sale member constraint, all 18 declared cross-family pairings, valid wash sales,
reported and corrected code B basis, mixed terms, a genuine zero
row, closed-empty and open sources, supersession, removal,
replacement, two rows in exact subject order, and denied or missing
eligibility answers for B/E, C/F, and code B in both terms. The mixed list
has exactly 28 derived attachment rows. A noncovered or no-Form-1099-B
twin records a column (g) companion on v109 only when it has an
adjustment, as v109 entry did; v110 leaves that zero off Form 8949
(Track 3, numeric form and zero rows), so the genuine-zero twin has two
derived rows. Each cross-core pair has an
expected surface change from the new adoption and publications. The
committed surface pins cover each saved report and model on its
adopted core.

The successor controls refuse an attachment admitting both
representations, a package missing a compiled prerequisite, an entry
request that writes a retired companion, and an edit against a stale
revision. Missing and ambiguous
publication controls block the live subtotal and attachment.
The durable control records a sale once, supersedes it with a
whole-object edit, and uses the linked amount question to correct a
sale field. A same-type sibling is excluded from the correction
target. The Track 1 controls exercise deleted, duplicated,
reordered, misattributed and replaced rows, lost authority and
tie-out, and findings that disagree with their publication acts.

## Recorded replay

Two parallel shards per side replayed the same 775 distinct lists
on adopted core v109. The baseline ran from the ratified v109 merge
in Git history. Both sides saved 691 runs and had the same 84 error
cases. Canonical full-surface comparison found zero changed lists.
The probe pins the census and hashes the sorted error keys. It
rejects a missing list, an error swapped with a success, and a
changed saved output. Recorded adoption migration belongs to Track 3.

## Repair 1

- T2-01 preflights the replacement sale against its schema and pinned
  family constraints before appending. The durable control rejects a negative
  amount and an adjustment exceeding the loss without advancing the revision.
- T2-02 refuses a v110 calculation with a current retired companion. The
  reviewer control adopts the legacy Box C vocabulary, records a sale with
  proceeds of 1,000, and supplies a 9,999 proceeds companion on that identity.
  The run refuses with `RETIRED_SALE_COMPANION`.
- T2-03 restores the v109 eligibility arms for the 18 B/E, C/F, and code B
  column subtotals, including their zero exemption and lazy answer reads.
  The twin comparison checks every retained sale subtotal, Schedule D line,
  and sale check for matching dispositions and block codes. It also
  compares all published sale-subtotal and Schedule D amounts.
- T2-04 applies the compiled family-validation prerequisite to the covered W
  subtotals and the active admission check. The amount-without-flag cases
  record the same `DEPENDENCY_ABSENT` outcomes as v109. Unconstrained direct
  covered subtotals preserve the v109 intermediate outcome using the sale's
  recorded closure. Covered-basis refusals gate their lines and attachments.
- T2-05 links the amount-without-flag finding to the sale's box 1g flag.
  The durable control answers yes on that exact sale in both terms and
  verifies that member validation and the Schedule D line publish.
- T2-06 gives root-relative commands with an explicit Python import path.
  The synthetic proofs, controls, and recorded replay ran from a fresh
  clone with the repair applied.

Run the synthetic proof and controls from the repository root.

```sh
PYTHONPATH=. timeout 650 python3 docs/phases/engine-breadth/milestones/sale-amounts-once-evidence/track2_sales.py --workers 7
PYTHONPATH=. timeout 240 python3 docs/phases/engine-breadth/milestones/sale-amounts-once-evidence/track2_sales.py --controls
PYTHONPATH=. timeout 200 python3 docs/phases/engine-breadth/milestones/sale-amounts-once-evidence/track2_blocker.py
```

Run the recorded replay from a fresh checkout with Python dependencies installed.

```sh
proof=docs/phases/engine-breadth/milestones/sale-amounts-once-evidence
replay_dir=$(mktemp -d)
PYTHONPATH=. timeout 120 python3 "$proof/track2_replay.py" --prepare "$replay_dir/baseline"

(
  cd "$replay_dir/baseline" || exit 1
  PYTHONPATH=. timeout 1200 python3 "$proof/track2_replay.py" --shard 0/2 --workers 3 --part ../baseline-0.json &
  PYTHONPATH=. timeout 1200 python3 "$proof/track2_replay.py" --shard 1/2 --workers 3 --part ../baseline-1.json &
  wait
)
PYTHONPATH=. timeout 1200 python3 "$proof/track2_replay.py" --shard 0/2 --workers 3 --part "$replay_dir/candidate-0.json" &
PYTHONPATH=. timeout 1200 python3 "$proof/track2_replay.py" --shard 1/2 --workers 3 --part "$replay_dir/candidate-1.json" &
wait
PYTHONPATH=. timeout 30 python3 "$proof/track2_replay.py" --compare \
  --baseline-shards "$replay_dir/baseline-0.json" "$replay_dir/baseline-1.json" \
  --candidate-shards "$replay_dir/candidate-0.json" "$replay_dir/candidate-1.json"
```

The focused tests, fast lane, and mypy ran locally. CI verify is the
full-suite gate.
