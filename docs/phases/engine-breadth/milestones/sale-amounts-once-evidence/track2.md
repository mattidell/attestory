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
`DEPENDENCY_ABSENT`, and block Form 8949. Removing just the three
compiled publisher prerequisites makes the scratch successor publish
100 on line 3 while the attachment still blocks.

The published successor proof covers 70 synthetic pairs and 140
saved runs, with an empty error set. It compares every published
Schedule D line and every Form 8949 and Schedule D itemization
amount against v109. Cases cover all ten sale types, every declared
sale member constraint, all 18 declared cross-family pairings, valid wash sales,
reported and corrected code B basis, mixed terms, a genuine zero
row, closed-empty and open sources, supersession, removal,
replacement, and two rows in exact subject order. The mixed list
has exactly 28 derived attachment rows. Each cross-core pair has an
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

Run the synthetic proof and controls from the repository root.

```sh
PYTHONPATH=. timeout 650 python3 docs/phases/engine-breadth/milestones/sale-amounts-once-evidence/track2_sales.py --workers 7
PYTHONPATH=. timeout 240 python3 docs/phases/engine-breadth/milestones/sale-amounts-once-evidence/track2_sales.py --controls
PYTHONPATH=. timeout 200 python3 docs/phases/engine-breadth/milestones/sale-amounts-once-evidence/track2_blocker.py
```

For the recorded replay, use `track2_replay.py --prepare` to create a
historical snapshot under an ignored directory. Run the script in the
historical snapshot and in the current tree with `--shard 0/2` and
`--shard 1/2`, using a distinct `--part` per process. Pass the two
historical parts and the two current parts to `--compare
--baseline-shards` and `--candidate-shards`.

The focused tests, fast lane, and mypy ran locally. CI verify is the
full-suite gate.
