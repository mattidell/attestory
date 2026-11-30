<!-- foreman-context-v1
{
  "version": 1,
  "phase": "Engine Breadth",
  "topic": "answers-record-proves",
  "status": "Open. P0 chartered.",
  "retrospective": null,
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

## Tracks
