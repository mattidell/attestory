<!-- foreman-context-v1
{
  "version": 1,
  "phase": "Engine Breadth",
  "topic": "blocked-cause-named",
  "status": "Closed 2026-12-02. Core v118; runner and evaluator change.",
  "retrospective": "docs/milestone-retrospectives/2026-12-02-blocked-cause-named.md",
  "scope": [
    "a blocked rule records every cause it could already know, not only the first one evaluation met",
    "the filer sees, in one pass, every question a blocked line is waiting on wherever the engine could know it"
  ],
  "non_goals": [
    "no change to any number or to which rules block",
    "no kernel change; no edit to any published file",
    "no new question wording unless a newly named cause has none",
    "conditional questions that depend on an earlier answer still wait for it"
  ],
  "deep_reads": {
    "planning": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/blocked-cause-named.md",
      "docs/phases/engine-breadth/milestones/all-questions-at-once.md#Outcome"
    ],
    "implementation": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/blocked-cause-named.md"
    ],
    "review": [
      "docs/process/planning-and-development.md",
      "docs/roles/qualitative-review.md",
      "docs/phases/engine-breadth/milestones/blocked-cause-named.md"
    ],
    "new_milestone": [
      "docs/phases/engine-breadth/engine-breadth-roadmap.md#Parked work and open questions"
    ]
  }
}
-->

# A Blocked Line Names Every Cause It Can Know (2025)

Milestone key: blocked-cause-named.
Branch: milestone/blocked-cause-named-2025.
Phase: Engine Breadth, bounded return. Opening plan: 2026-12-01.
Starting point: main after block-code-kept (core v117, derivation-record
v11).
Expected target: a runner or evaluator change in `packages/derivation/`;
possibly a new derivation-record version; no content change expected.

## What we are trying to accomplish

A rule that blocks records the first cause evaluation meets
(roadmap, Parked). The runner checks `requires` before it evaluates
`when`, and an expression that raises on one `ref` does not evaluate the
rest. all-questions-at-once (core v76) moved the knowable completeness
questions into round one by content, but the runner still stops at the
first cause. A filer who answers every question a blocked line shows can
run again and meet another one the engine could have named the first
time. The useful outcome is that one pass of answers is enough wherever
the engine could already know the full set.

## What we know

- Paths that stop early in `packages/derivation/runner.py`: the missing
  `requires` check returns before `when` (with a later-arm exception for
  `any` guards); `when` and `value` each raise `EvalBlocked` on the first
  blocking `ref`.
- `EvalBlocked` carries one category and a `missing` list; `count` already
  carries `later_refs`.
- The page draws questions from the row's `missing` and from closure roots
  (`_closure_question_reasons`).

**What we do not know.** How often a hidden second cause occurs on the
775 recorded lists and the synthetic cases; whether collecting every
cause can change which rule blocks, its code, or any value (it must not);
whether a record field or version must change to carry more names.

## Actions the team will take

1. **P0: census and design.** For every blocked row on the recorded lists
   and synthetic cases, find the causes evaluation did not reach: run a
   shadow evaluation that keeps going past a blocking `ref` and compare
   its set with the recorded `missing`. Count rows and lines where the set
   grows, and name the rule, line and hidden cause. Check that the shadow
   never changes disposition, code or value. Recommend a design (where to
   collect, ordering of `missing`, record version) or recommend closing
   on P0 if hidden causes do not reach a filer. Stop before building.
2. **Decide.**
3. **Track 1 build** with live controls that fail on the base: a line
   with two absent inputs on different paths names both in one run.
4. **Fresh review, repair, close.** Full suite is the gate (a
   `packages/derivation/` change).

## P0 result

See the [P0 evidence](blocked-cause-named-evidence/p0.md). A shadow
evaluation on core v117 keeps going past every blocking node. It never
changed a disposition, code or value. It reproduced 13,646 published
values and 1,043 false guards, and contained the recorded `missing` on all
12,108 shadowed blocked rows.

Causes are split into *unconditional* (reached whatever the unanswered
inputs are) and *conditional* (behind an unknown guard, branch, condition
or earlier `all`/`any` arm).

On the 775 recorded lists (76 run; 688 refuse earlier, 11 error):

- 31 rows in 16 lists gain an unconditional cause.
- 48 line occurrences gain a question the page does not already show:
  Form 1099-B's no-sale box 4 question, on line 25b and the five lines
  downstream, in 8 lists.

On 40 synthetic demo.* starts:

- 568 rows gain an unconditional cause.
- Every withheld start shows a new question: the W-2 box 2 closure and
  amount on line 25a, the Form 1099-INT / 1099-DIV box 4 amounts and the
  no-sale question on line 25b, the 16 direct-credit scope inputs on
  Schedule 3 line 1, and the Form 1099-INT box 8 closure on line 2a.
- Of 147 questions first shown in round 2 or later, 58 were unconditional
  causes the shadow named in round 1.

Line 25a is a regression since core v77. Its `require_closed` guard
escapes the v76 later-arm rule.

All unconditional growth is in `finalize_unreached`. No unconditional
root lacks a question. Appending conditional causes would silence 1,465
recorded line occurrences.

**Recommendation: build Track 1.**

- Collect only unconditional causes, in `finalize_unreached`'s requires
  branch, through a new collecting evaluation beside `evaluate`.
- Append them after the recorded list, in evaluation order.
- No record version is needed (v11 `missing` is an unbounded string
  array). No projection change and no new wording.
- Gate on a core switch from v118, the foreman's call; v118 republishes
  v117's members unchanged.
- Live control: line 25a names both the W-2 wage and box 2 closures in
  round one.

## Decisions

Foreman, 2026-12-01, on the P0 evidence.

1. **Unconditional causes only.** The runner collects causes reached
   whatever the unanswered inputs are, in `finalize_unreached`'s requires
   branch, through a collecting evaluation beside `evaluate`. Causes
   behind an unknown guard, branch, condition or earlier `all`/`any` arm
   are not named; they still wait for the answer they depend on.
2. **Append, never reorder.** New names follow the recorded list in
   evaluation order, without duplicates; `missing[0]` and the code never
   change.
3. **Core v118 switch.** Collection is on from core-calculations v118,
   keyed like the v76 later-arm switch; v118 republishes v117's members
   unchanged with registry and release successors. v117 and earlier
   render byte-identically.
4. **No record version, projection change or new wording.** v11
   `missing` already holds any number of names, and every unconditional
   root has a question.
5. **Live controls** that fail on the base: line 25a names the W-2 wage
   and box 2 closures in round one, and line 25b names the Form 1099-B
   no-sale box 4 question beside the amounts it already names.

## Outcome

From core-calculations v118 a rule blocked on a missing `requires`
appends the absent inputs and unconfirmed families its `when` and
`value` reach whatever the unanswered inputs are (the collector stays
cautious on a few already-decided shapes; see the roadmap's parked
list), after the recorded list and
without duplicates. An `any` arm that can only settle true (a blocked
closure or pairing) ends the `any`, as evaluation does, so the enclosing
`all` keeps naming its later arms. Invalid and lookup causes still block
but are not appended: their names are not questions, and the page drops
every question on a line when one root lacks one. Line 25a names the
W-2 wage and box 2 closures in round one; line 25b names the Form 1099-B
no-sale box 4 question and the Form 1099-DIV, 1099-G and 1099-R
closures. Core v118 republishes v117's members (registry and release
v116). On the 775 recorded lists 48 line occurrences in 8 lists gain a
question; no line went silent, nothing changed order, disposition, code
or pins, and v117 renders byte-identically. See the
[Track 1 evidence](blocked-cause-named-evidence/track1.md).

## Contracts

- C1. A blocked row's `missing` names every absent input its rule could
  know without an earlier answer, in a stable order.
- C2. Which rules block, their codes, values and published results do not
  change; earlier record versions keep validating; no published file is
  edited; no kernel change.
