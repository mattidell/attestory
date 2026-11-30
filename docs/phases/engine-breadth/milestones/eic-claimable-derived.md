<!-- foreman-context-v1
{
  "version": 1,
  "phase": "Engine Breadth",
  "topic": "eic-claimable-derived",
  "status": "Closed 2026-11-29. Core v113, registry v111, release v111.",
  "retrospective": "docs/milestone-retrospectives/2026-11-29-eic-claimable-derived.md",
  "scope": [
    "the earned income credit 'not claimable as a dependent' answer is taken from the line 12a 'someone can claim you' answer when that answer is recorded, so the filer is not asked the same thing twice (Pub. 596 Rule 12)",
    "an explicit not-claimable answer still wins; with neither answer recorded, the return asks as it does today",
    "uses the effective-answer pattern from answers-record-proves; P0 decides whether that suffices"
  ],
  "non_goals": [
    "no kernel change; no edit to any published file",
    "no change to the arithmetic of any line",
    "no other derived answers"
  ],
  "deep_reads": {
    "planning": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/eic-answer-questions.md",
      "docs/phases/engine-breadth/milestones/answers-record-proves.md",
      "docs/milestone-retrospectives/2026-11-29-answers-record-proves.md"
    ],
    "implementation": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/eic-answer-questions.md",
      "docs/phases/engine-breadth/milestones/answers-record-proves.md",
      "docs/phases/engine-breadth/milestones/eic-claimable-derived.md"
    ],
    "review": [
      "docs/process/planning-and-development.md",
      "docs/roles/qualitative-review.md",
      "docs/phases/engine-breadth/milestones/eic-claimable-derived.md"
    ],
    "new_milestone": [
      "docs/milestone-retrospectives/2026-11-29-answers-record-proves.md",
      "docs/phases/engine-breadth/engine-breadth-roadmap.md#Parked work and open questions"
    ]
  }
}
-->

# The Credit Stops Re-Asking Whether Someone Can Claim You (2025)

Milestone key: eic-claimable-derived.
Branch: milestone/eic-claimable-derived-2025.
Phase: Engine Breadth, bounded return. Opening plan: 2026-11-29.
Starting point: main at `a4db0e9f8` (core v112, registry v110, release v110).
Expected target: a successor core; no ADR expected.

## What we are trying to accomplish

The earned income credit asks whether the filer can be claimed as a
dependent, and line 12a already asks whether someone can claim them.
Publication 596 Rule 12 makes these the same question, but content could not
prefer one answer and fall back to another (eic-answer-questions Decision
4), so the filer answers both. answers-record-proves built an
effective-answer rule from accepted parts that reads a recorded answer and
otherwise another source. This milestone applies it: the credit uses its own
answer when recorded, otherwise the line 12a answer, otherwise asks.

## Stages

1. **P0 (design, no build).** On core v112: the current not-claimable and
   line 12a facts, rules and questions (including spouse forms on a joint
   return); whether the two answers match in meaning for every filer the
   credit admits; what an effective-answer rule would read and pin; which
   recorded and synthetic returns change, and that none that publishes
   today newly blocks; what happens when the two answers disagree. Prove on
   a scratch successor with a full-surface replay in parallel shards,
   pinned census and error set, and controls. Stop for owner questions
   only if the language cannot express it.
2. **Tracks (build)**, set after P0, each with a fresh review and repair;
   then closeout, final review, merge.

## Decisions

P0 findings ([evidence](eic-claimable-derived-evidence/p0.md)).

1. **Line 12a supplies a one-way answer.** A current “No” establishes
   the favorable EIC answer. A “Yes” leaves open the exception in
   Publication 596 Rule 12 and Form 1040 Step 4 question 6 for a potential
   claimant without a filing requirement who either does not file or
   files only for a refund of withholding or estimated tax. v112 uses
   the credit question on the applicable single, qualifying surviving
   spouse and unmarried head-of-household paths. It skips the check on
   joint returns, where the line 12a assertion combines the filer and
   spouse boxes.
2. **The existing rule language suffices.** A current explicit EIC
   answer takes priority. Otherwise, a helper proves the favorable
   answer from a current line 12a “No.” For a “Yes” or an absent line
   12a answer, the effective rule routes the block to the existing EIC
   question. The credit's existing applicability guard stays in its
   consumer. The selected credit input pins the explicit assertion or
   the proof of the line 12a answer.
3. **The two apparent disagreements differ.** Line 12a “Yes” and a
   favorable explicit EIC answer can both be correct. An unfavorable
   explicit EIC answer alongside line 12a “No” is inconsistent under
   the questions' stated meanings. Both pairs keep the v112 result
   under explicit precedence.
4. **The scratch replay preserved published results.** Of 797 lists
   (775 recorded, 22 synthetic), 786 ran successfully on both cores.
   The same 11 failed shared migration before either core ran. Four
   synthetic returns now publish line 27a and downstream lines using
   line 12a “No.” No previously published amount changed
   or became blocked. The answer-blind control newly blocked two line
   27a amounts. The two-way control suppressed an unresolved question
   and published zero.

Owner choices for Track 1. Should the successor reuse line 12a “No” and
keep the current question where the exception is unresolved? P0 recommends
this one-way reuse. Should an actual contradiction block? P0 recommends
keeping explicit precedence, since blocking would change a result that v112
publishes.

Foreman dispositions (2026-11-29, on the recommendations under the owner's
standing grant; the owner may change either):

5. **One-way reuse.** Line 12a "No" proves the favorable credit answer;
   a "Yes" or no line 12a answer keeps the existing credit question.
6. **Explicit precedence, no new block.** A recorded credit answer wins
   even beside line 12a "No"; v112's result stands.

## Tracks

1. **Track 1: land the successor.** Publish the P0 design at the next
   unused versions (core, registry, release; helper at `rule-artifact.v16`,
   effective rule at `v17`, consumer successor), with Decisions 5-6;
   loader entries the new core needs (sale-only cores and the like); tests
   through the saved input path for each path (explicit answer, line 12a
   "No", "Yes", absent, joint return skipped) and adoption from every
   source core; full-surface replay with pinned census, provenance on
   unchanged pages, and controls, as `eic-claimable-derived-evidence/track1.md`.
   Fresh review and repair.
