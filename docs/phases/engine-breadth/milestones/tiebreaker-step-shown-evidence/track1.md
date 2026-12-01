# Track 1 evidence: the page names the tie-breaker step

Page under test: `packages/presentation/pages/citation-walk.v1.html`.
Cases: the two committed tie-breaker presentation returns in
`tests/test_dtb_presentation.py` (single parent wins a contested child;
single grandparent loses the child to a parent who will claim). Synthetic
`demo.*` data only. The page did not already name the deciding step, so
this track continues.

## What the filer saw

Each committed exact-pins presentation golden was injected into the product
page. Closed technical details stayed closed.

Parent wins. Schedule 8812 line 4 (qualifying children under 17 with a valid
SSN) shows 1. Form 1040 line 19 shows 1475, line 27a shows 3261, and line 28
shows 725. Beside those lines the page draws the field explanation and
citation buttons. The buttons are the long fact-type titles, including
"No decides: the filer wins. Yes advances to the tie-breaker." and the
parent and other-parent titles. The recorded child label
`Synthetic demo-child-1` does not appear. Nothing says which of those
questions decided this child, or that the result was a win.

Grandparent loses. Line 4 shows 0, line 19 shows 0, line 27a shows 83, and
line 28 shows 0. The same kind of buttons appear, including the title that
says "Yes means they will claim or you do not know, and the filer loses."
The child label does not appear. Nothing says that this step, rather than
another question, is the one that decided the child, or that the result was
a loss.

Two sections on each golden-rendered page failed closed ("missing display
instructions" and "a value with no source reference"). Those saved files are
the historical view. The lines that did draw still do not name the step.

## Where the step is recorded

The rule is `tax.us.2025.rule.dtb-child.tie-breaker-clear` in
`packages/content/tax/2025/rule.dtb-child.tie-breaker-clear.json`. It
publishes `tax.us.2025.dtb.child.tie-breaker-clear`. The published value is
only a number: 1 when the filer wins, 0 when the filer loses, or a block
(`DEPENDENCY_INVALID`) outside the supported class. There is no separate
finding whose value is the deciding step.

The current answers are findings. Each is
`tax.us.2025.dtb.child.<step>|child=<entity>,tax-year=2025`, pinned as an
input of the clear publication. The deciding step is the comparison in the
rule's own value expression that selected the published 0 or 1.

An answer of no on `another-could-claim` publishes 1 immediately. That is
not a tie-breaker decision. `multiple-other-claimants` yes, Form 8332 yes,
and an equal-AGI yes block. Those stay outside this class.

On the parent-wins return the path is filer-is-parent yes and
other-is-parent no, and the published value is 1. The deciding fact is
`tax.us.2025.dtb.child.other-is-parent`, answer no.

On the grandparent-loses return the path is filer-is-parent no,
other-is-parent yes, and other-will-claim yes, and the published value is 0.
The deciding fact is `tax.us.2025.dtb.child.other-will-claim`, answer yes.
That path does not use filer-agi-higher.

## Wording the content already carries

Each step's fact-type title in `dtb-questions.bundle.json` states a Yes
sentence and a No sentence. Those sentences are question glosses. Several
do not name the comparison, and the higher-AGI title says a No "advances"
on the path where that No decides a loss. The repair does not copy them.

The child label is the entity label the workspace recorded
(`Synthetic demo-child-1` on these returns). The sentences below are the
page's own words, the same place the page keeps its block-code copy.

## Route

The projection walks the adopted rule value against the current answer
findings and records the deciding fact type, the answer, and the route.
It does not copy a title. It attaches that list only on the section whose
field binds `tax.us.2025.ctc.sch8812.line-4`, under the optional key
`tieBreakerDecisions`. The product page looks up one sentence for that key.
The sentence names the child, says what the comparison established, and
says once whom the child counts for. A key with no sentence is an error on
the page.

The published presentation-model schema already allows an extra key on a
section. The Python validator accepts this one optional key and rejects a
malformed list. No published file changes, and no new schema version is
opened. The step is recorded in the current findings plus the declared
rule, so this does not need a new ADR. A missing walk or a disagreement
with the published 0 or 1 fails the projection closed.

## Sentences read against the tie-breaker order

Read against the order in `dtb-questions.bundle.json`: a parent over a
person who is not a parent; then, for two parents with no Form 8332
release, more nights, then higher AGI, then whether the other person will
claim; a non-parent takes the child from a parent who will not claim only
with higher AGI; two people who are not parents are decided by higher AGI,
then by whether the other person will claim. Each row is one
`live_coordinate_run` of the in-class terminal. The child is
`Synthetic demo-child-1`.

1. Other person is not the parent (published 1). You are the parent and
   the other person is not, so the parent comparison decides for you.
   `Synthetic demo-child-1 counts for you. The other person is not this child's parent.`

2. More nights with you (published 1). Both are parents, and the child
   lived with you for more nights.
   `Synthetic demo-child-1 counts for you. This child lived with you for more nights than with the other person.`

3. Equal nights, your AGI higher (published 1). The nights were equal, and
   higher AGI decides for you.
   `Synthetic demo-child-1 counts for you. Your adjusted gross income is higher than the other person's.`

4. You are not the parent, the parent will not claim, your AGI is higher
   (published 1). Higher AGI is what lets you count the child.
   `Synthetic demo-child-1 counts for you. Your adjusted gross income is higher than the other person's.`

5. Neither of you is the parent, your AGI is higher (published 1). Higher
   AGI decides for you.
   `Synthetic demo-child-1 counts for you. Your adjusted gross income is higher than the other person's.`

6. You are not the parent, the parent will not claim, your AGI is not
   higher (published 0). This No decides a loss. It does not advance.
   `Synthetic demo-child-1 counts for the other person. Your adjusted gross income is not higher than the other person's.`

7. Fewer nights, the other person will claim (published 0). The claim
   comparison decides for them. Yes covers a claim and not knowing.
   `Synthetic demo-child-1 counts for the other person. The other person will claim this child, or you do not know whether they will.`

8. You are not the parent, and the parent will claim (published 0). The
   same claim comparison decides for them.
   `Synthetic demo-child-1 counts for the other person. The other person will claim this child, or you do not know whether they will.`

9. Equal nights, your AGI is not higher, the other person will not claim
   (published 1). The claim comparison decides for you.
   `Synthetic demo-child-1 counts for you. The other person will not claim this child.`

10. Fewer nights, the other person will not claim (published 1). The same
    comparison decides for you.
    `Synthetic demo-child-1 counts for you. The other person will not claim this child.`

11. Neither of you is the parent, your AGI is not higher, the other person
    will not claim (published 1). The same comparison decides for you.
    `Synthetic demo-child-1 counts for you. The other person will not claim this child.`

12. Equal nights, the other person will claim, your AGI is lower
    (published 0). AGI is not the same, and the earlier higher-AGI answer
    was no, so yours is lower.
    `Synthetic demo-child-1 counts for the other person. Your adjusted gross income is lower than the other person's.`

13. Neither of you is the parent, the other person will claim, your AGI is
    lower (published 0). The same lower-AGI comparison decides for them.
    `Synthetic demo-child-1 counts for the other person. Your adjusted gross income is lower than the other person's.`
