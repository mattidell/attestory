<!-- foreman-context-v1
{
  "version": 1,
  "phase": "Engine Breadth",
  "topic": "f1099k-box4-withholding",
  "status": "Closed 2026-12-02. Core v120; content successors and runner, projection and page change.",
  "retrospective": "docs/milestone-retrospectives/2026-12-02-f1099k-box4-withholding.md",
  "scope": [
    "federal income tax withheld in Form 1099-K box 4 reaches Form 1040 line 25b and the refund or amount owed",
    "a 1099-K box 4 amount the engine cannot read is refused, never left out silently"
  ],
  "non_goals": [
    "no change to what a Form 1099-K computes for income",
    "no kernel change; no edit to any published file; no retroactive change to an existing use of the published box 4 fact",
    "no change to other forms' withholding routes"
  ],
  "deep_reads": {
    "planning": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/f1099k-box4-withholding.md",
      "docs/phases/engine-breadth/milestones/form-1099-withholding.md",
      "docs/phases/engine-breadth/milestones/form-1099-k-income.md#Outcome"
    ],
    "implementation": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/f1099k-box4-withholding.md"
    ],
    "review": [
      "docs/process/planning-and-development.md",
      "docs/roles/qualitative-review.md",
      "docs/phases/engine-breadth/milestones/f1099k-box4-withholding.md"
    ],
    "new_milestone": [
      "docs/phases/engine-breadth/engine-breadth-roadmap.md#Parked work and open questions",
      "docs/milestone-retrospectives/2026-12-02-f1099k-box4-withholding.md"
    ]
  }
}
-->

# Form 1099-K Withholding Reaches Line 25b (2025)

Milestone key: f1099k-box4-withholding.
Branch: milestone/f1099k-box4-withholding-2025.
Phase: Engine Breadth, bounded return. Opening plan: 2026-12-02.
Starting point: main after f8949-row-codes (core v119).
Expected target: unknown until P0; content successors (a successor box 4
fact type or bundle, a family, a subtotal and a line 25b successor) are
the likely route.

## What we are trying to accomplish

Form 1040 line 25b adds federal income tax withheld on Forms 1099, and
the 2025 instructions include Form 1099-K box 4. The engine records
1099-K box 4 but sums it nowhere. form-1099-withholding left it out
because declaring a family on the already-published box 4 fact would
change every existing use of it (SC-R1), and one family may authorize
only one subtotal (ADR-0016). A filer with backup withholding on a
payment card or third-party network statement gets a smaller refund or a
larger balance due than the return should show. The useful outcome is
that the withholding reaches line 25b, the explanation walks to the
statement, and an amount the engine still cannot read is refused.

## What we know

- form-1099-withholding added Form 1099-G, 1099-R and SSA-1099 routes and
  corrected line 25b's text to stop naming 1099-K; its final review found
  a nonzero 1099-K box 4 was not refused at the bottom line.
- form-1099-k-income blocks Schedule 1 line 10 on an unresolved or
  unconfirmed 1099-K from core v60.
- Later milestones added successor fact types and bundles, package
  overlays, sale migrations and companion declarations.

**What we do not know.** Whether a nonzero 1099-K box 4 is refused on
core v119 today; how often box 4 is nonzero on the recorded lists and
synthetic cases; whether a successor fact type or bundle version with
its own family and subtotal avoids SC-R1 and ADR-0016 without a kernel
change, and what that does to workspaces recorded under the current
fact (migration or re-answer).

## Actions the team will take

1. **P0: census and design.** On core v119: whether a nonzero 1099-K
   box 4 is refused, published silently, or ignored; how many recorded
   lists and synthetic cases carry a 1099-K and a nonzero box 4 (counts
   only). Read SC-R1 and ADR-0016 as the code enforces them and the
   form-1099-withholding route for 1099-G/R/SSA. Design the smallest
   route that sums 1099-K box 4 into line 25b with a closure answer,
   names the statement in the explanation, and keeps existing
   workspaces valid; name its version route and its live controls. If
   no route exists without a kernel change or a published-file edit,
   recommend refusing a nonzero box 4 at the bottom line instead and
   say why. Stop before building.
2. **Decide.**
3. **Track 1 build** with live controls that fail on the base: a 1099-K
   with box 4 of a synthetic amount moves line 25b, 33 and the refund
   by that amount; a 1099-K with box 4 of zero changes nothing; an
   unanswered closure asks its question.
4. **Fresh review, repair, close.** The full suite is the gate if
   `packages/derivation/` changes.

## P0 result

Core v119 publishes line 25b without 1099-K box 4. In the matched
synthetic statement case, nonzero box 4 blocks Schedule 1 line 10,
total payments and the bottom line with `DEPENDENCY_ABSENT`. Schedule 1
names the unsupported withholding and asks no box 4 question. A separate
box 4 assertion without a box 1a member can be omitted while the bottom
line publishes.

The census found 0 of 775 recorded lists and 8 of 10 synthetic controls
with a 1099-K. Nonzero box 4 appeared in 0 recorded lists and 4 synthetic
controls.

P0 recommends core v120, registry v118 and release v118 with a new box 4
fact id, its own family and closure question, and a subtotal read by
line 25b. Existing statements can be re-answered on upgrade. Existing
v119 revisions replay on their pinned surface. The route uses published
schemas and the current kernel. The [P0 evidence](f1099k-box4-withholding-evidence/p0.md)
contains the replay method, admission checks, version route and live
controls.

## Decisions

Foreman, 2026-12-02, on the P0 evidence.

1. **Route.** Core v120 with registry and release v118 adds a new box 4
   fact id with its own family, closure question and statement-linked
   subtotal, read by a line 25b successor, as the P0 evidence designs it.
   The published box 4 fact and every existing use of it stay as they
   are (SC-R1), and the new family authorizes only this subtotal
   (ADR-0016). No kernel change, no new schema version.
2. **Existing statements re-answer.** On v120 a current v119 statement's
   box 4 is asked again from the named statement and entered through the
   new family; the old answer stays in history. Line 25b and its
   dependents wait while any amount is unanswered. v119 revisions replay
   on their pinned surface unchanged. No recorded list carries a Form
   1099-K, so none is asked again today.
3. **Never silent.** On v120 a box 4 amount with no matching statement
   (the box-4-only assertion P0 found omitted) blocks line 25b with a
   question to review the statement; it is not left out. Statement
   matching uses the full statement identity, not a single key, so two
   payers sharing a statement entity id stay apart.
4. **Explanation.** The line 25b walk reaches each box 4 finding and
   labels it with the recorded statement name.
5. **Live controls** (P0 evidence, controls 1-5): a nonzero box 4 moves
   line 25b, total payments and the refund by its amount; box 4 of zero
   changes nothing; an unanswered closure asks its question; a
   box-4-only assertion blocks with a question; a v119 revision replays
   unchanged and re-answers under v120 to the same amount. Returns
   without a Form 1099-K keep every value.

## Outcome

From core-calculations v120 each Form 1099-K box 4 amount is recorded as
its own statement-keyed fact with its own family and closure, summed in
a subtotal that keeps cents, and added to Form 1040 line 25b, which
rounds the combined withholding once. The published box 4 fact and its
existing uses are unchanged. A statement recorded under v119 is asked
for box 4 again and the new finding becomes current; the old answer
stays in history and v119 revisions replay to a snapshot produced on
the milestone base. A missing amount, an open closure or a box 4
finding with no matching statement blocks line 25b and its dependents
with a question; the questions line 25b already asked on v119 still
show beside the new closure, amount or review question. Schedule 1 line
10 no longer blocks on a nonzero box 4: the v119 loss-reason rule
stopped there because box 4 had no route, and its v120 successor drops
that stop now that box 4 reaches line 25b. A return without a Form 1099-K is
asked the new closure once, like the other withholding families. The
line 25b explanation walks through the subtotal to each statement by
its recorded name, with the payer when names collide (two statements
sharing both name and payer show identical labels), and statement
review reads the successor fact. Core v120 carries v119's members forward
with registry and release v118. On the recorded lists none carries a
Form 1099-K; with the new closure answered empty, the 764 that pass the
sale migration keep all 207,235 publication values and 32,287 displayed
values (11 stop at the sale migration before either core runs). See the
[Track 1 evidence](f1099k-box4-withholding-evidence/track1.md).

## Contracts

- C1. A Form 1099-K box 4 amount is either on line 25b, with an
  explanation walk to its statement, or refused; never silently left
  out.
- C2. No other value changes on a return without 1099-K withholding;
  earlier cores keep their results; no published file is edited; no
  kernel change.
