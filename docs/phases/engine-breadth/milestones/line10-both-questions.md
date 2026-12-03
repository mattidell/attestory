<!-- foreman-context-v1
{
  "version": 1,
  "phase": "Engine Breadth",
  "topic": "line10-both-questions",
  "status": "Open 2026-12-03. P0 census and design.",
  "scope": [
    "when Schedule 1 line 10 waits on both a Part I absence answer and a Form 1099-K question, the filer sees both in one round",
    "selection rules name their unconditional causes past a missing requires, as ordinary rules do from core v118"
  ],
  "non_goals": [
    "no change to any number, disposition or code, or to which rules block",
    "no naming of questions behind an unanswered condition",
    "no kernel change; no edit to any published file"
  ],
  "deep_reads": {
    "planning": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/line10-both-questions.md",
      "docs/phases/engine-breadth/milestones/blocked-cause-decided.md#Outcome",
      "docs/phases/engine-breadth/milestones/form-1099-k-income.md#Outcome"
    ],
    "implementation": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/line10-both-questions.md"
    ],
    "review": [
      "docs/process/planning-and-development.md",
      "docs/roles/qualitative-review.md",
      "docs/phases/engine-breadth/milestones/line10-both-questions.md"
    ],
    "new_milestone": [
      "docs/phases/engine-breadth/engine-breadth-roadmap.md#Parked work and open questions"
    ]
  }
}
-->

# Schedule 1 Line 10 Asks Both Questions at Once (2025)

Milestone key: line10-both-questions.
Branch: milestone/line10-both-questions-2025.
Phase: Engine Breadth, bounded return. Opening plan: 2026-12-03.
Starting point: main after blocked-cause-decided (core v121).
Expected target: unknown until P0; possibly no change if core v121
already names both, or a rule successor or collector change.

## What we are trying to accomplish

The roadmap parks this: when a Schedule 1 Part I absence answer is also
missing, line 10 names the absence first and the Form 1099-K only once
the absence is answered. A filer answers one question, runs again, and
meets the next. The useful outcome is that both appear in one round
wherever the engine could already know both, or a recorded reason why
the second must wait.

## What we know

- form-1099-k-income blocks Schedule 1 line 10 on an unresolved or
  unconfirmed 1099-K from core v60.
- blocked-cause-named (core v118) and blocked-cause-decided (core v121)
  name unconditional causes past the first one and past shapes already
  decided.

**What we do not know.** Whether core v121 still shows the two questions
in separate rounds; which rule shape holds the 1099-K question back
(a conditional, an `any`, or a separate rule the page reads later);
whether the 1099-K question is unconditional given the missing absence
answer; how many recorded lists and synthetic cases hit it.

## Actions the team will take

1. **P0: census and design.** On core v121 with synthetic demo.* cases
   and the 775 recorded lists, find every line 10 occurrence that is
   blocked on a Part I absence answer while a Form 1099-K question is
   also open, and what the page asks in each round. Trace why the
   1099-K question waits: name the rule, the expression shape, and
   whether the question is reachable for every answer to the absence
   question. Recommend a design and version route, or close on P0 if
   v121 already asks both or the wait is correct (say why). Stop before
   building.
2. **Decide.**
3. **Track 1 build** with live controls that fail on the base.
4. **Fresh review, repair, close.** The full suite is the gate if
   `packages/derivation/` changes.

## P0 result

See the [P0 census and design](line10-both-questions-evidence/p0.md). On
core v121, line 10 waits on an absence answer with a Form 1099-K question
open in 0 of 775 recorded lists, 8 of 40 prior demo.* starts and 8 of 24
targeted ones. `_attempt_v13_selection` stops at missing `requires` without
collecting causes. In 14 of those 16 starts the 1099-K closure (the second
`when` arm) is needed whatever the answer, yet line 10 asks it only in round
two. The unresolved statement sits behind the guard, so its wait is correct,
and line 10 already shows its reason. Build Track 1: from core v122, append
the v121 collector's causes on line 10's requires-blocked row, line 10 only
(the generic route grows 707 other rows; park it). No rule, schema or
projection change.

## Decisions

Foreman, 2026-12-03, on the P0 evidence.

1. **Every selection rule, not line 10 alone.** When a selection rule's
   selected declaration is blocked on a missing `requires`, the runner
   appends the causes the core v121 collector reaches in that
   declaration's `when` (and its `value` only when the guard settles
   true), using the environment `_attempt_v13_selection` already builds.
   This is the selection branch's version of the v118 step, with the
   same collector; naming one rule id in the runner or loader would
   leave the same gap on the 26 other selection rules. P0 found zero
   protected-output violations on both routes. Line 10 gains the 1099-K
   closure (and the unemployment closure when open), never the
   unresolved statement; the sale subtotals and the SLI worksheet gain
   their family closures.
2. **Append, never reorder.** After the recorded `missing`, once each;
   `missing[0]`, codes, dispositions, values and pins never change.
3. **Core v122 switch.** On from core-calculations v122, carrying v121's
   members and admission settings forward with registry and release
   successors and the inherited Form 1099-K box 4 gates extended to
   v122. v121 and earlier keep their results and render
   byte-identically. No rule, schema, record or projection change.
4. **Live controls** (P0 evidence) that fail on v121: the targeted
   no-statement, supported-statement and unresolved-statement starts and
   the demo empty start, with the guard controls that pass on both
   cores; plus one sale subtotal row from the demo starts that gains its
   family closure, with its line's new question. The 775 recorded lists
   change no line question, value or page. Record the demo counts (rows,
   lines, new questions) in the Track 1 evidence.

## Contracts

- C1. Line 10 shows every question it waits on that every answer to the
  other open questions would still need, in one round.
- C2. No value, disposition or code changes; earlier cores keep their
  results; no published file is edited; no kernel change.
