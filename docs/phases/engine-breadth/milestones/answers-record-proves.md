<!-- foreman-context-v1
{
  "version": 1,
  "phase": "Engine Breadth",
  "topic": "answers-record-proves",
  "status": "Closed 2026-11-29. Core v112, registry v110, release v110.",
  "retrospective": "docs/milestone-retrospectives/2026-11-29-answers-record-proves.md",
  "scope": [
    "the two answers the record already proves (line 2a Form 1099-INT tax-exempt interest from a closed box 8 above 0, and the other-dependent answer from a marked roster row) are derived instead of asked, without any return that publishes today newly blocking",
    "the Form 1098 and other-dependent contradiction blocks given up on core v74 come back where the record and an answer disagree",
    "P0 decides whether that needs an absent-tolerant read in the rule language and, if so, drafts the ADR"
  ],
  "non_goals": [
    "no kernel change; no edit to any published file",
    "no change to arithmetic of any line",
    "no other derived answers beyond the two named and the two restored blocks",
    "a recording surface must not turn a yes to a group question into a value for every member"
  ],
  "deep_reads": {
    "planning": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/derived-answers.md",
      "docs/milestone-retrospectives/2026-11-03-derived-answers.md",
      "docs/phases/engine-breadth/milestones/answers-record-proves.md"
    ],
    "implementation": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/derived-answers.md",
      "docs/phases/engine-breadth/milestones/answers-record-proves.md"
    ],
    "review": [
      "docs/process/planning-and-development.md",
      "docs/roles/qualitative-review.md",
      "docs/phases/engine-breadth/milestones/answers-record-proves.md"
    ],
    "new_milestone": [
      "docs/milestone-retrospectives/2026-11-29-sale-amounts-once.md",
      "docs/phases/engine-breadth/engine-breadth-roadmap.md#Parked work and open questions"
    ]
  }
}
-->

# The Return Stops Asking What Its Record Proves (2025)

Milestone key: answers-record-proves.
Branch: milestone/answers-record-proves-2025.
Phase: Engine Breadth, bounded return. Opening plan: 2026-11-29.
Starting point: main at `f20839e34` (core v110, registry v108, release v108).
Expected target: a successor core, and a rule-language ADR if P0 finds the
read must change, which the owner must accept before Track 1.

## What we are trying to accomplish

The roadmap's parked item:

- "Two answers the record proves are still asked: line 2a Form 1099-INT
  tax-exempt interest (a closed box 8 above 0) and the other-dependent
  answer (a marked roster row). Deriving them needs the proof's family
  closed, so a return that answered with that family open would newly
  block; it needs an absent-tolerant read (an engine change), which would
  also restore the Form 1098 and other-dependent contradiction blocks v74
  gives up."

derived-answers (core v74) held these two back because the proof reads a
family closure that an answered return never needed, and `ref` raises on
an absent name. The owner's direction (2026-11-27) is that the filer is
not asked for what the record already holds. If a rule can read the
proof when it is present and fall back to the answer when it is not, the
filer answers less, and a contradiction between the record and an answer
blocks again instead of silently favoring the record.

## Stages

1. **P0 (design, no build).** On core v110, for each of the two answers
   and the two lost contradiction blocks: state what the record proves and
   when, which reads the derived rule would add, and which returns that
   publish today would newly block. Test whether the rule language can
   express "the proof if its family is closed, else the answer" and "block
   when proof and answer disagree" without raising on an absent name. If
   it cannot, specify the smallest evaluator change (an absent-tolerant
   read or a guarded alternative), its semantics for absent, blocked and
   unclosed inputs, and how it keeps provenance; prove it on a scratch
   successor with a full-surface replay over every recorded and synthetic
   list, pinning the outcome census and error set, with controls. Draft the
   ADR and stop for the owner.
2. **Tracks (build)**, set after P0, each with a fresh review and repair;
   then closeout, final review, merge.

## Decisions

Facts P0 established ([P0](answers-record-proves-evidence/p0.md)); no
choice is made here.

1. **What the record proves.** Current Form 1099-INT box 8 members summing
   above 0 prove the line 2a answer (the fact's `no`); a current
   other-dependent box on either roster proves the other-dependent answer
   (`no`); a current Form 1098 box 1 member proves the Form 1098 answer
   (`false`). Presence only, and no closure is needed for it. A recorded
   zero or an empty family proves nothing.
2. **Contradictions on v110.** The Form 1098 block is lost (a "no
   statement" answer beside a statement publishes 40,000). The
   other-dependent blocks are kept, because derived-answers held those
   readers. Line 2a has none to restore: admission refuses a "none" answer
   beside a non-null box 8.
3. **Language.** No expression can read an absent answer or test closure
   without raising. A selection path's `source_nonempty` activity (ADR 0077
   Part 4, one path on `rule-artifact.v16` per ADR 0085) is a presence test
   that raises nothing, and a block may name the answer it waits on (ADR
   0086, `rule-artifact.v17`). An effective-answer rule built from them, read
   by successors of the six consumers, does both behaviors with no
   evaluator, operation or schema change. No ADR was drafted.
4. **A rule cannot publish the answer's own symbol.** The runner records it
   inapplicable with neither `guard_result` nor `superseded_by` when the
   answer is recorded, and `derivation-record.v9` rejects the run.
5. **Replay.** Of 809 lists (775 recorded, 34 synthetic), 797 succeeded
   in paired coordinator runs on v110 and the scratch successor. Another 12
   failed shared preparation during migration, before either core ran.
   No recorded list's page moved. Nine synthetic lists move where an answer
   was proved, the Form 1098 contradiction blocks, or an unanswered question
   changes. Only the contradiction newly blocks a return that publishes on
   v110.

Owner questions (P0 section 5): accept the design or ask for a language
ADR; ask completeness instead of the question when a proving row's family
is open; presence provenance for marked rows and Form 1098; the Form 1098
question beside completeness when nothing is recorded and the family is
open; a sentence for the restored contradiction.

Foreman dispositions (2026-11-29, taken on the recommendations under the
owner's standing grant; the owner may change any of them):

6. **Design.** The effective-answer design, with no rule-language change.
7. **Proving row, family open, unanswered:** ask the completeness question
   only (line 2a box 8, other-dependent roster), as Form 1098 already does.
8. **Presence provenance.** The other-dependent answer cites the marked-row
   helper, which reads the current affirmative marks. The box 8 answer
   cites its helper, which pins every recorded box 8 amount. A proved Form
   1098 answer cites the recorded box 1 statement, its closure finding, and
   the family directly.
9. **Form 1098, nothing recorded, family open, unanswered:** keep the
   closed-family proof for Form 1098 only (the `effective-closed` shape),
   so the return asks only completeness, as v110 does. No new question.
10. **Contradiction sentence.** Parked; the restored block shows the
    generic blocked text.

## Tracks

1. **Track 1: land the successor.** Publish the P0 design as the next
   unused versions (core, registry, release; rule artifacts at
   `rule-artifact.v16`/`v17`), with dispositions 6-10: two answer-level
   presence helpers for box 8 and other dependents, three effective-answer
   rules, and six consumer successors. Form 1098 reads the closed family
   directly. The repair uses per-member readings of the checkbox values
   for the marked-row helper and the two roster conflict guards. Loader entries the new
   core needs. Tests for each answer path (recorded, proved, unproved,
   proving row with family open), the restored Form 1098 block, and the
   older core unchanged. Full-surface replay in parallel shards with
   pinned census and error set, and controls, as committed evidence
   `answers-record-proves-evidence/track1.md`. Fresh review and repair.

   Core v112 supersedes v111, whose presence-only check counted unchecked
   boxes as affirmative marks. Core v111 remains available as explicitly
   pinned history. The latest-core selector picks v112, and workspace
   bootstrap and sale-only adoption require an explicit pin to run a core.
