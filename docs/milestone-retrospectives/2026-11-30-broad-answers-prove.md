# Retrospective: A Broad Answer Settles the Narrower Question

Milestone key: broad-answers-prove. Plan:
`docs/phases/engine-breadth/milestones/broad-answers-prove.md`.
Closed 2026-11-30. Core v115, registry v113, release v113. No ADR.

## What happened

capture-once-inventory deferred five overlapping-answer pairs. P0 read
both questions of each pair against the local instructions and searched
the content for more, finding fifteen narrower facts that a current
recorded answer settles one way (Schedule 1 lines 24a-24z, the IRA and
line 15 deductions, Schedule 2 line 17 and Part I, line 12a and the
student loan worksheet, the SSN-or-ITIN answers, Form 2555 and the
Puerto Rico and American Samoa exclusions). The two age questions and
the credit and senior SSN questions do not imply each other and stay
separate. The Track 1 review found that the Schedule 8812 line 22
expression reads line 15 without declaring it. On a Part II-B return,
that direct read kept asking after the other consumers used the proof.
Track 1 redirected line 22 and tested expression and declaration reads
across the adopted package.

Final review parked A15. The SSA territorial answer settles lines 2a and
2c of Schedule 8812. Line 2d also needs the Form 2555 amounts in line 2b,
including the housing deduction. Downstream credit gates could keep the
credit blocked while the subtotal and modified AGI had already published.
The rebuilt v115 uses v114's line 2d and adopts 17 proof helpers, 14
effective answers and eight consumer successors. No recorded list's
saved page moved. Fifty-eight synthetic lists changed, with agreement on
all 788 fields that resolved. See the [published replay and controls](../phases/engine-breadth/milestones/broad-answers-prove-evidence/track1.md#replay).

Claude builders and reviewers ran the earlier units after Codex reached
its usage limit. One repair resumed after a session limit.

## What worked

- Searching the content for pairs, rather than taking the plan's five,
  tripled the value of the milestone.
- The reviewer reproduced the line 22 gap on a saved return instead of
  reasoning about it.

## What to change

- Finding a fact's readers by `requires` alone misses expression reads.
  Consumer inventories should search every reference to the symbol; the
  new package test now enforces it for these facts.
- A milestone that touches a grouped question should state, per member,
  what the proof answers and what still gates the rest of the sentence.
- A consumer that publishes a sum needs evidence for each component at
  the point of publication. A downstream gate can leave earlier fields
  exposed to an incomplete proof.
