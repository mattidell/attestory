# Track 1 evidence

Core v123 adopts eight v2 Form 1099-B box 7 loss checks. Each successor adds
the exact wording in Decision 2. Registry and demo release v121 pin the
successor package. Core v123 carries forward the covered-basis refusal and
the sale-only and Form 1099-K box 4 admissions.

The shared saved-page walk explains an empty `DEPENDENCY_ABSENT` block
from a wording-bearing selection rule when its selected path reads a
current subject whose published result differs from the declared expected
value. It emits one reason per statement identity in label and identity
order. Identical statement labels can carry the broker's recorded name
under ADR 0089's collision rule. A walk with an unexplained cause keeps
the field explanation.

## Live controls

The same reason assertions fail on v122 for each of the eight one-loss
families, two statements in one family and in two families, a loss beside
a gain, a box 7 yes loss beside a box 7 no loss, a gain and loss on one
statement, and a loss beside an unanswered box 7 in another family.
Schedule D line 21 and Form 1040 line 7a also fail the v123 reason
expectation on v122. The mixed-family case recovers the existing box 7
question sentence with its existing generic attribution. The loss reason
names the loss statement. A same-label control checks broker labels and
identity order across families. With age and blindness unanswered, a
dependent gains both question sentences along with the loss reason and
retains its existing question links.

The guard controls pass on both cores. A gain with box 7 yes and a loss
with box 7 no publish. An unanswered box 7 alone or beside a loss in its
own family keeps the original question. A missing closure alone keeps
its closure question. A loss beside that missing closure keeps the field
explanation.

Headless Chromium checked Schedule D lines 16 and 21 and Form 1040 line
7a for one statement, two statements in one family, and two statements
in two families. The product page showed the wording under each expected
statement label. The harness example showed the correct number of copies
of the wording. Its blocked-reason renderer omits the statement label
prefixes.

The 20 demo starts were also rendered on v122 and v121 before and after
the projection change. All 40 HTML hashes and saved model and report
hashes matched.

## Census

The Track 1 mode of `census.py` compares saved v122 and v123 output for
all 775 recorded lists across three disjoint shards and for 20 targeted
demo starts. The comparison checks the report, saved model and captured
publications. It matches regenerated finding and act IDs by publication
symbol and accounts for the deliberate package and citizen pin versions.
The initial comparison caught new links to existing questions on some
dependents. After the correction, every loss case was replayed. Cases
whose walks never attached a loss reason reused their completed comparisons.

| Measure | Recorded lists | Targeted demo starts |
| --- | ---: | ---: |
| Inputs | 775 | 20 |
| Saved pages | 764 | 20 |
| Matching migration failures | 11 | 0 |
| Schedule D line 16 refused by a box 7 loss | 15 | 15 |
| Line 16 occurrences gaining the reason | 15 | 14 |
| Dependent line occurrences gaining the reason | 435 | 406 |
| Report rows compared | 280,698 | 7,363 |
| Publications compared | 207,767 | 5,455 |
| Protected differences | 0 | 0 |

Each changed page gains the loss reason on Schedule D line 16 and the
same 29 dependent lines. These are Schedule D line 21, Form 1040 lines
6b, 7a, 9, 11a, 11b, 13b, 14, 15, 16, 19, 20, 22, 24, 27a, 28, 32, 33,
34, 35a and 37, Schedule 3 lines 1 and 8, Schedule 8812 lines 14 and 17
and Credit Limit Worksheet A line 5, and EIC Worksheet A lines 3, 5 and 6.
The fifteenth demo loss shares a walk with an unexplained closure-related
cause and keeps the field explanations.

Existing declared question sentences also become visible as reasons on
285 recorded and 82 demo line occurrences. Values, report rows, pins
apart from the planned version advances, dispositions, block codes,
ordered missing lists, question groups and question references match.

## Local checks

| Command | Result |
| --- | --- |
| `python -m mypy` | No issues in 606 source files |
| `pytest -m "not live"` | 2,456 passed, 8 skipped |
| `pytest` | 8,585 passed, 25 skipped |

The fast lane ran alone.
