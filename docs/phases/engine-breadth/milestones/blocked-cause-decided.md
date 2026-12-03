<!-- foreman-context-v1
{
  "version": 1,
  "phase": "Engine Breadth",
  "topic": "blocked-cause-decided",
  "status": "Closed 2026-12-03. Core v121; evaluator and runner change.",
  "retrospective": "docs/milestone-retrospectives/2026-12-03-blocked-cause-decided.md",
  "scope": [
    "the collecting evaluator settles results already decided while another input is unanswered, so later unconditional causes are named in round one",
    "a blocked line names every cause it could know, wherever the collector was cautious"
  ],
  "non_goals": [
    "no change to any number, disposition, code or to which rules block",
    "no naming of causes behind an unanswered condition, or of invalid or lookup causes",
    "no kernel change; no edit to any published file"
  ],
  "deep_reads": {
    "planning": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/blocked-cause-decided.md",
      "docs/phases/engine-breadth/milestones/blocked-cause-named.md#Outcome"
    ],
    "implementation": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/blocked-cause-decided.md",
      "docs/phases/engine-breadth/milestones/blocked-cause-named.md#Decisions"
    ],
    "review": [
      "docs/process/planning-and-development.md",
      "docs/roles/qualitative-review.md",
      "docs/phases/engine-breadth/milestones/blocked-cause-decided.md"
    ],
    "new_milestone": [
      "docs/phases/engine-breadth/engine-breadth-roadmap.md#Parked work and open questions",
      "docs/milestone-retrospectives/2026-12-03-blocked-cause-decided.md"
    ]
  }
}
-->

# A Blocked Line Names Causes Past Already-Decided Shapes (2025)

Milestone key: blocked-cause-decided.
Branch: milestone/blocked-cause-decided-2025.
Phase: Engine Breadth, bounded return. Opening plan: 2026-12-03.
Starting point: main after f1099k-box4-orphan (core v120).
Expected target: an evaluator change in `packages/derivation/`, likely
gated on a core switch; no content change expected.

## What we are trying to accomplish

From core v118 a blocked rule names the unconditional absent causes its
`when` and `value` reach (blocked-cause-named). The collector reports
"unknown" for some results that are already decided: an `all` with a
pending arm and then a false arm, `not` or a generic op over a pending
node, and `choose` on a pending condition. A later `any` arm after such a
node is then not named, and the filer meets its question only in a later
round. That milestone's final review found line 25b had no such shape;
the rest of the core was not searched. The useful outcome is that the
collector settles what is already decided, so every cause the engine
could know is named in one pass.

## What we know

- The collecting evaluator sits beside `evaluate` in
  `packages/derivation/evaluator.py` and is called from the runner's
  `finalize_unreached` requires branch on core v118 and later.
- Causes are appended after the recorded `missing`, without duplicates;
  `missing[0]` and the code never change.

**What we do not know.** Which rules in core v120 contain a cautious
shape ahead of an unconditional cause; how many recorded lists and
synthetic cases would name a cause sooner; whether settling those shapes
can ever change disposition, code or value (it must not); whether the
change needs a core switch.

## Actions the team will take

1. **P0: census and design.** Search every rule in core v120 for each
   cautious shape and list the ones that sit ahead of a cause the
   collector would otherwise name. On the recorded lists and synthetic
   demo.* cases, run a shadow collector that settles decided shapes and
   compare its names with the current ones: count rows and lines where
   the set grows, and name the rule, line and cause. Check that the
   shadow never names a cause behind an unanswered condition and never
   changes disposition, code, value or `missing[0]`. Recommend a design
   and version route, or closing on P0 if no filer sees a difference.
   Stop before building.
2. **Decide.**
3. **Track 1 build** with live controls that fail on the base.
4. **Fresh review, repair, close.** The full suite is the gate.

## P0 result

See the [P0 census and design](blocked-cause-decided-evidence/p0.md).
The core v120 census covered 529 rules and 8,116 expression nodes.
The 775 recorded lists gained no names or line reasons. The 40 demo.*
starts gained 53 names on 16 blocked rows and reasons on 266 blocked
line occurrences. None changed disposition, code, value or `missing[0]`.

The dependents worksheet gains the taxpayer age and blindness causes
past a determined `choose` condition. Schedule 3 line 1 gains the
direct foreign tax credit election and scope causes past an `all` that
can only finish false. That demo.* start shows questions absent from the
base page on 15 blocked lines.

Build Track 1 behind a successor core switch, carrying forward v120's
members. The existing record schema and question projection suffice.

## Decisions

Foreman, 2026-12-03, on the P0 evidence.

1. **Settle decided shapes in the collector.** The collecting evaluator
   carries a determined result apart from whether the ordinary
   expression still blocks, as the P0 design states: a determined false
   `all`, `not` of a determined Boolean, `choose` on a determined
   condition (or two branches determining the same result), and other
   operators only from fixed operands. Reads behind an unknown
   condition stay conditional and are not named. The scheduler and the
   ordinary evaluator still decide every disposition, value and pin.
2. **Append, never reorder.** New names follow the recorded list
   without duplicates; `missing[0]` and the code never change.
3. **Core v121 switch.** Settling is on from core-calculations v121,
   which carries v120's members forward with registry and release
   successors. v120 and earlier render byte-identically. No record or
   projection change.
4. **Live controls** (P0 evidence): the dependents worksheet line 1 row
   and line 12e gain both taxpayer causes; Schedule 3 line 1 names the
   direct foreign tax credit election and scope causes in round one;
   with no positive box 7 subtotal the scope causes stay out; spouse
   answers stay out of the dependents worksheet additions. Each fails on
   v120. The recorded lists keep every name, value and page.

## Outcome

From core-calculations v121 the collecting evaluator settles a result
only where every completion of the unanswered inputs gives the ordinary
evaluator the same behavior: a decisive `all` arm, a determined `choose`
condition, two branches that agree in every evaluator-visible
representation, and other operators only once their operands are fixed
and known to convert. An explicit block and an empty fold end their path
during collection, and a declared enum whose members are all strings
lets the collector read past an unanswered operand, since every
admitted answer then validates; an enum with any other member stays
cautious. The runner appends
the newly reached absence and closure causes after the recorded
`missing`, once each. Line 12e asks the taxpayer age and blindness
questions in round one, and Schedule 3 line 1 asks the direct foreign
tax credit election and 22 scope questions in round one when box 7 is
positive. Expression controls enumerate the ordinary completions and
check every named cause is reached in each, with the earlier names an
ordered prefix. Core v121 carries v120's members forward with registry
and release v119. On the 775 recorded lists nothing changed (no name,
question, value or page); v120 renders byte-identically. On the 40
demo.* starts 53 names were appended to 16 rows and 15 line occurrences
show a question new to their page. See the
[Track 1 evidence](blocked-cause-decided-evidence/track1.md).

## Contracts

- C1. A blocked row's `missing` names every unconditional absent cause
  its rule could know, including past shapes already decided.
- C2. Which rules block, their codes, values, published results and
  `missing[0]` do not change; earlier cores keep their results; no
  published file is edited; no kernel change.
