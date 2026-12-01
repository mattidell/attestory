<!-- foreman-context-v1
{
  "version": 1,
  "phase": "Engine Breadth",
  "topic": "f1098-contradiction-sentence",
  "status": "Closed 2026-12-01 on evidence. The sentence already shows; no code or content change.",
  "retrospective": "docs/milestone-retrospectives/2026-12-01-f1098-contradiction-sentence.md",
  "scope": [
    "when a recorded Form 1098 and the filer's answer about it disagree, the blocked line says so in plain words and names what to fix, instead of the generic blocked text",
    "the same block, value and which returns compute; only the words shown change"
  ],
  "non_goals": [
    "no kernel change; no edit to any published file (a content change ships as the next unused versions)",
    "no change to any line value, block code or to which returns compute",
    "no other-dependent contradiction sentence unless it falls out of the same mechanism at no extra design cost; no other parked mortgage item"
  ],
  "deep_reads": {
    "implementation": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/f1098-contradiction-sentence.md",
      "docs/phases/engine-breadth/milestones/answers-record-proves.md"
    ],
    "review": [
      "docs/process/planning-and-development.md",
      "docs/roles/qualitative-review.md",
      "docs/phases/engine-breadth/milestones/f1098-contradiction-sentence.md"
    ],
    "new_milestone": [
      "docs/milestone-retrospectives/2026-12-01-f1098-contradiction-sentence.md",
      "docs/phases/engine-breadth/engine-breadth-roadmap.md#Parked work and open questions"
    ]
  }
}
-->

# A Form 1098 Contradiction Says Why It Blocks (2025)

Milestone key: f1098-contradiction-sentence.
Branch: milestone/f1098-contradiction-sentence-2025.
Phase: Engine Breadth, bounded return. Opening plan: 2026-12-01.
Starting point: main after claim-names-statement.
Expected target: content (the next unused core, registry and release
versions) or a projection change, whichever the evidence shows carries
the sentence with least new surface.

## What we are trying to accomplish

answers-record-proves restored the Form 1098 contradiction block: when a
current Form 1098 is recorded and the filer's answer says there is none
(or the reverse), the affected line blocks. Its Decision 10 parked the
sentence: the page shows the generic blocked text, so the filer is told
only that the line could not be computed, not that their answer and
their statement disagree or which one to fix. Plain-language block
reasons already exist for other blocks (ADR 0091 answer explanations,
family block explanations, line reasons); this milestone gives this
block one.

## Stages

1. **Track 1 (design, then build).** First, in the evidence: the exact
   rule and block code the restored contradiction produces, which lines
   show it, what text the page draws today, and every existing mechanism
   that puts a specific sentence on a blocked line (with the one that
   fits this block without a new contract). Recommended: reuse the
   existing reason mechanism that already carries a specific sentence
   for a rule block; ship it as the next unused content versions if it
   is content. Proceed on the recommendation unless the evidence shows it
   is wrong; stop and report if every route needs a new ADR. Then build
   it with live controls (a recorded Form 1098 with a "none" answer; the
   reverse if it blocks too) that fail on the base, and show on the
   mortgage synthetic cases and recorded returns that only that text
   moved.
2. Fresh review and repair; closeout, final review, merge. Full suite is
   the gate.

## Outcome

Closed on Track 1 evidence. Line 12e is the only line that carries
`F1098_SCOPE_CONTRADICTION`; the saved page's block copy for that code
already says that a saved answer says there is no mortgage statement but
one is recorded, and to correct the answer or remove the statement. That
copy predates answers-record-proves, whose Decision 10 parked the
sentence as missing. The reverse case (a "yes" answer with no statement)
does not block. Nothing was built; the roadmap's parked item is removed.
See the [Track 1 evidence](f1098-contradiction-sentence-evidence/track1.md).

## Contracts

- C1. A line blocked by the Form 1098 contradiction shows a sentence
  saying the recorded statement and the answer disagree and naming what
  to change, in the page's plain-words register.
- C2. The block itself is unchanged: same disposition, same block code,
  same lines, same values everywhere else.
- C3. Any content change is the next unused versions; no published file
  is edited; earlier cores keep their behavior; no kernel change.
