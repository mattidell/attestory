<!-- foreman-context-v1
{
  "version": 1,
  "phase": "Engine Breadth",
  "topic": "f1099k-box4-orphan",
  "status": "Closed 2026-12-02. Recorder, review and page change on core v120; no new core.",
  "retrospective": "docs/milestone-retrospectives/2026-12-02-f1099k-box4-orphan.md",
  "scope": [
    "a Form 1099-K box 4 finding left with no matching statement can be resolved through the product, so line 25b is not blocked with no exit",
    "the same-name, same-payer label question is decided as parked (ADR 0089 ordinals)"
  ],
  "non_goals": [
    "no change to any amount on line 25b or elsewhere",
    "no kernel change; no edit to any published file",
    "no silent drop: an unresolved box 4 amount still blocks line 25b with a question"
  ],
  "deep_reads": {
    "planning": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/f1099k-box4-orphan.md",
      "docs/phases/engine-breadth/milestones/f1099k-box4-withholding.md#Outcome"
    ],
    "implementation": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/f1099k-box4-orphan.md",
      "docs/phases/engine-breadth/milestones/f1099k-box4-withholding.md#Decisions"
    ],
    "review": [
      "docs/process/planning-and-development.md",
      "docs/roles/qualitative-review.md",
      "docs/phases/engine-breadth/milestones/f1099k-box4-orphan.md"
    ],
    "new_milestone": [
      "docs/phases/engine-breadth/engine-breadth-roadmap.md#Parked work and open questions",
      "docs/milestone-retrospectives/2026-12-02-f1099k-box4-orphan.md"
    ]
  }
}
-->

# A Leftover Form 1099-K Box 4 Answer Has a Way Out (2025)

Milestone key: f1099k-box4-orphan.
Branch: milestone/f1099k-box4-orphan-2025.
Phase: Engine Breadth, bounded return. Opening plan: 2026-12-02.
Starting point: main after f1099k-box4-withholding (core v120).
Expected target: unknown until P0; a recorder change, possibly with a
content or projection successor.

## What we are trying to accomplish

From core v120 a Form 1099-K box 4 finding recorded under v119 with no
matching statement asks the filer to review the statement, and line 25b
waits. No recorder retracts such a finding, and a newly recorded
statement gets new entity ids, so it cannot match. A filer in that state
cannot finish the return through the product. Separately, two statements
sharing both statement name and payer get identical labels in the line
25b explanation. The useful outcome is that the review question leads to
an answer the product can record (retract the leftover amount, or attach
it to a statement), and that each statement in the explanation is
distinguishable.

## What we know

- f1099k-box4-withholding (core v120) added the successor box 4 fact,
  family, closure and subtotal, and the statement-review question for a
  box 4 finding with no matching gross-amount finding.
- The final review of that milestone found no recorder retracts the
  orphan, and the explanation labels collide when name and payer match.
- No recorded list carries a Form 1099-K.

**What we do not know.** How an orphan arises in practice (only from a
v119 box-4-only assertion, or also from a statement removed after its
box 4 was entered on v120); what the recording surface can retract
today; whether the review question needs new wording; what further
recorded detail (statement position, account or entity) can tell two
same-name, same-payer statements apart without exposing ids.

## Actions the team will take

1. **P0: census and design.** On core v120 with synthetic demo.* cases,
   list every route that leaves a box 4 finding without a matching
   statement, what the page asks, and what the filer can record in
   reply today. Find the smallest change that lets that answer resolve
   the block (retract the amount, or bind it to a recorded statement)
   without dropping an amount silently, and name its version route.
   Find the distinguishing detail for same-name, same-payer labels.
   Stop before building.
2. **Decide.**
3. **Track 1 build** with live controls that fail on the base: a v119
   box-4-only finding, answered through the review question, unblocks
   line 25b with the right amount; a statement removed after its box 4
   was entered does the same; two same-name, same-payer statements show
   distinct labels.
4. **Fresh review, repair, close.** The full suite is the gate if
   `packages/derivation/` changes.

## P0 result

On core v120 an orphan box 4 comes from a v119 box 4 assertion with no
box 1a, or from a box 1a removal written outside the recorder. Removal and
correction through the product leave none. Line 25b asks the filer to
review the statement, with the box 1a fact at the orphan's identity as its
answer target, but no recorder clears it: the review shows "no Form 1099-K"
or refuses, box 4 answers and removal refuse, and recording the statement
adds a second one. A v119 orphan also cannot pass the v120 upgrade save.

P0 recommends a recorder and review change with no content successor and
no new core. The review shows the orphan and offers two answers: record
the matching statement at the orphan's identity, which reuses the
statement recorder, or "no Form 1099-K shows this amount", which retracts
it with evidence. The upgrade save lets an orphan through to that question.
For two statements with the same name and payer, P0 recommends entry order
under an ADR 0090 amendment. The control for a statement removed after its
box 4 was entered must use a removal written outside the recorder. See the
[P0 evidence](f1099k-box4-orphan-evidence/p0.md).

## Decisions

Foreman, 2026-12-02, on the P0 evidence.

1. **Recorder and review change only.** No content successor, no new
   core, no schema change. The statement review shows a box 4 amount
   with no matching statement, its amount and its statement identity,
   and offers two answers.
2. **"Here is the matching statement."** The statement recorder accepts
   the orphan's existing statement identity, so the recorded box 1a
   matches it and line 25b publishes the amount with a walk to that
   statement. It never creates a second statement for the same amount.
3. **"No Form 1099-K shows this amount."** A new recorder retracts the
   orphan with the filer's evidence; the assertion stays in history.
   Line 25b then publishes without it. Nothing is dropped without that
   answer.
4. **Upgrade.** The v120 upgrade save carries a v119 orphan through to
   this question instead of refusing the log.
5. **Labels parked.** Telling apart two statements with the same name
   and payer needs an entry ordinal, which ADR 0089 holds for its own
   decision. It stays on the roadmap's parked list as an owner question.
   The plan's label control is dropped.
6. **Live controls** that fail on the base: each answer clears the
   block with the right line 25b amount and walk; a v119 orphan
   upgrades and reaches the question; a box 1a removal written outside
   the recorder leaves an orphan that the "no Form 1099-K" answer
   clears. Returns without an orphan keep every value, and v119 replays
   unchanged.

## Outcome

On core v120 the statement review shows a Form 1099-K box 4 amount with
no matching statement: its payer, statement label, amount and statement
identity, every conflicting box 4 finding at that identity, and the two
answers with what each does to line 25b. On the read-only page, each
blocked line 25b question opens a panel for its own amount (with the
entry position within the payer when two panels would otherwise read
the same); the answer itself is saved through the revision-checked
recorders, as for every other question. "Here is the matching
statement" records box 1a and box 4 at the reviewed identity, keeps one
current statement, and binds only when the entered box 4 equals the
reviewed amount in cents, on that answer and on ordinary statement
entry alike; a different amount is refused with both amounts named and
a pointer to removal followed by a normal entry. Where more than one
box 4 finding is current at the identity, binding waits until the filer
removes the others explicitly. A
bound statement can be corrected at the same identity. "No Form 1099-K
shows this amount" (the panel says "Remove this amount from line
25b") records the answer, its evidence and the exact finding in one
save with the retraction; the finding stays in history.
A removed box 1a identity offers only retraction. A v119 log with a
leftover amount now upgrades to v120 and reaches the review instead of
being refused. No content successor, core, schema or kernel change; the
page script is stripped when there is no review data, so other pages
keep their bytes, and v119 replays unchanged. Two statements sharing
name and payer still share a label (Decision 5). See the
[Track 1 evidence](f1099k-box4-orphan-evidence/track1.md).

## Contracts

- C1. A Form 1099-K box 4 amount is on line 25b with a walk to its
  statement, or refused with a question the filer can answer through
  the product.
- C2. No amount changes; earlier cores keep their results; no published
  file is edited; no kernel change.
