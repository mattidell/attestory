# Track 1 evidence

Core v125 adopts eight v3 Form 1099-B box 7 loss checks. Each successor
changes only the rule-level wording. The sentence names Schedule D line 16
on every line, for one statement or several:

> You answered yes to box 7 for each named statement, and each has a sale
> at a loss. Box 7 marks a sale whose loss is not allowed. This app cannot
> yet work out Schedule D line 16 when a statement with box 7 checked has
> a sale at a loss, so line 16 and the lines that use it are not worked
> out. If no sale on a named statement has box 7 checked, change your box
> 7 answer for it to no.

Registry v123 and demo release v123 pin that package. No new schema
version. The kernel is unchanged. No number, disposition, code, or
refusal changes.

From v125 the walk still records one box 7 loss reason per statement.
The saved page draws that sentence once per line and shows the
statements' labels together, in workspace entry order. Two names join
with "and"; more join with commas and a final "and". A name is the
statement label, plus the payer or broker when the statements share a
label. One statement stays one list item. Differing tax years, or an
empty statement name, stay separate. The joined text is not written
into `statementLabel`.

From v125 the projection stamps `box7LossGroup` on each box 7 loss
reason. The key is the declared box 7 loss check ids joined, shared by
every check, and it is set only when `polishes_box7_loss_reasons` is
true. The saved page joins consecutive reasons that carry the same key
and the same recorded sentence. It does not search the sentence. The
product page keeps the previous reason renderer unless some reason
carries that key. A model without the key is served as the previous
page bytes.

From v125 an unanswered box 7 question on these walks carries its
statement's label, whether or not a loss reason is beside it. A paired
row that cannot name statements is skipped when another row of this fact
type can; if none can, the sentence stays unlabelled. The question still
has no link.

ADR 0089's fifth amendment records both display rules. It is proposed,
with owner acceptance pending. The index row summarizes it. v124 and
earlier stay on the previous wording, one reason per list item, and an
unlabelled box 7 question.

## Live controls

Each of these fails on v124 and passes on v125. Disposition, value,
codes, missing names, and question links stay the same across the two
cores.

- Lines 16, 21, and 7a on a one-loss start show the new wording, for
  each of the eight sale families on line 16 and for covered short-term
  on lines 21 and 7a. The v124 page still shows the previous sentence,
  once per statement.
- A two-statement loss in one family, and the same shape in two
  families, keeps both statement labels in entry order. The page draws
  one sentence. Headless Chromium checks that sentence on the product
  page and the harness, including entry order over label sort and both
  broker names when the statement labels match. The v124 page still
  draws two list items.
- The mixed-family case labels the unanswered box 7 question and leaves
  it unlinked, beside the labelled loss reason.
- An unanswered box 7 question alone is labelled on lines 16, 21, and
  7a, with no loss wording.

Guards pass on both cores. A box 7 yes on a gain and a box 7 no on a
loss still publish their values. An unanswered box 7 beside a loss in
the same family keeps the labelled question and no loss reason. A
missing closure alone keeps its closure question. A loss beside that
missing closure keeps the field explanation and has no loss reason.

## Census

Track 1 mode of `census.py` compares saved v124 and v125 output for all
775 recorded lists, in three disjoint shards with three workers each.
The comparison covers the report, the saved model, and captured
publications. It matches regenerated finding and act ids by publication
symbol. It folds the v125 package pin, the v3 check version, the new
loss sentence, and box 7 statement labels.

| Measure | Recorded lists |
| --- | ---: |
| Inputs | 775 |
| Saved pages | 764 |
| Lists that cannot adopt the sale-only core | 11 |
| Loss-wording lists | 15 |
| Lists whose box 7 question gains a statement label | 165 |
| Lists with both of those changes | 0 |
| Lists otherwise unchanged | 584 |
| Report rows compared | 280,698 |
| Publications compared | 207,767 |
| Protected differences | 0 |

Only those 15 loss refusals and those 165 unanswered-box-7 lists
change, and only in those sentences and labels. v124 and earlier stay
byte-identical: the wording, the one-sentence grouping, and the
question labels are all gated at v125, and the folded v125 snapshot
matches v124.

On 18 of the 165, one unlabelled box 7 question becomes one labelled
reason per statement. The stored section views show 540 such line
occurrences and 1,170 labelled copies. Every run is consecutive, the
recorded label is shared, and none carries a payer name. No other list
has a run of more than one copy. Folding each run back to one sentence
and remapping question links clears the difference. Those 18 lists were
replayed after that fold; each stayed a label-only change with no
protected difference. The other 757 lists have nothing for that fold to
remove, and they already matched.

## Local checks

| Command | Result |
| --- | --- |
| `python3 -m mypy` | No issues in 610 source files |
| `pytest -m "not live"` | 2,467 passed, 8 skipped |
| `pytest` | 8,639 passed, 25 skipped |
| `python3 tools/governance_lint.py` | conformant |

The fast lane ran on its own. The full suite is the gate, because the
projection and the page server sit under `packages/derivation/`.
