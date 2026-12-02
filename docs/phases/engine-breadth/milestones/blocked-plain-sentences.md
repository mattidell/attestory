<!-- foreman-context-v1
{
  "version": 1,
  "phase": "Engine Breadth",
  "topic": "blocked-plain-sentences",
  "status": "Closed 2026-12-01. Core v117, registry v115, release v115.",
  "retrospective": "docs/milestone-retrospectives/2026-12-01-blocked-plain-sentences.md",
  "scope": [
    "each of the 21 stored blocked-line sentences that blocked-text-with-questions skipped as engine voice says, in the filer's words, what the line is waiting for",
    "the new sentences pass the page's blockedExplainNamesTheWait test, so a blocked line with questions shows them above its Why list"
  ],
  "non_goals": [
    "no change to any number, block code, refusal code, missing name, question or which path a rule takes",
    "no engine, projection, page, schema or kernel change; no edit to any published file",
    "rule descriptions and notes no page draws stay as they are",
    "the first-cause-only limit of a blocked rule and the DEPENDENCY_INVALID code collapse stay parked"
  ],
  "deep_reads": {
    "implementation": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/blocked-plain-sentences.md",
      "docs/phases/engine-breadth/milestones/blocked-text-with-questions-evidence/track1.md",
      "docs/phases/engine-breadth/milestones/plain-line-texts.md#Decisions"
    ],
    "review": [
      "docs/process/planning-and-development.md",
      "docs/roles/qualitative-review.md",
      "docs/phases/engine-breadth/milestones/blocked-plain-sentences.md",
      "docs/phases/engine-breadth/milestones/blocked-text-with-questions-evidence/track1.md"
    ],
    "new_milestone": [
      "docs/phases/engine-breadth/engine-breadth-roadmap.md#Parked work and open questions"
    ]
  }
}
-->

# Blocked Lines Say What They Wait For (2025)

Milestone key: blocked-plain-sentences.
Branch: milestone/blocked-plain-sentences-2025.
Phase: Engine Breadth, bounded return. Opening plan: 2026-12-01.
Starting point: main after blocked-text-with-questions (core v116,
registry v114, release v114).
Expected target: core v117, registry v115, release v115 (content
successors only).

## What we are trying to accomplish

blocked-text-with-questions shows a blocked line's own sentence beside
its questions only when the sentence names what the line waits for. It
skipped 21 stored sentences (the SKIP lists in its
[Track 1 evidence](blocked-text-with-questions-evidence/track1.md)),
such as "Form 1040 line 19 is blocked because an input it needs is
missing or invalid." Those sentences also show, unchanged, on blocked
lines without questions. A filer reading them learns only that
something is wrong. The useful outcome is that each says, the way the
kept sentences already do, "<line> has no value yet. It is waiting
for …", naming the lines, forms or answers the rule actually reads.

## What we know

- The 24 KEEP sentences set the voice: what the line is, that it has no
  value yet, and what it waits for, in the 2025 instructions' names.
- Each sentence lives in a content file's blocked explanation; a
  content successor in core v117 can replace it without touching
  numbers or codes (the plain-line-texts route).
- The page test `blockedExplainNamesTheWait` rejects "an input it needs",
  "worksheet or source dependency", "authority" and the line 7b jargon.

**What we do not know.** For each sentence, which inputs the rule reads
on the published core and how to name them so the sentence is true on
every path that blocks it; whether any sentence is shared by more than
one citizen.

## Actions the team will take

1. **Track 1 (design, then build).** For each of the 21 sentences, find
   the citizen and field that supply it on core v116, read the rule's
   inputs, and write the replacement in the filer's words from the
   2025 instructions (never from author titles, rule ids or notes). A
   sentence names what the rule reads; where it can block on several
   inputs it names them all, not only one. Ship content successors
   in core v117 with registry and release v115. Evidence: a table of
   old and new sentence per citizen, the inputs each names, and a
   replay of the recorded returns and synthetic cases showing only
   those sentences changed. Update the blocked-text-with-questions
   test lists so the new sentences are KEEP and none is SKIP.
2. **Fresh review, repair, close.** Full suite is the gate.

## Outcome

Twenty-four form fields gained a version whose blocked sentence says the
line has no value yet and names what its rule waits for, in the 2025
instructions' words: the earned income credit (with its early-stop
checks), lines 19, 24, 28, 32, 33 and 34, Schedule 8812 lines 14 and
17, Credit Limit Worksheet A line 5, EIC Worksheet A lines 3, 5 and 6,
lines 6d and 7b, and each line 12d box with its not-checked twin. Four
of the 21 skipped sentences (line 6b, tax after credits, Schedule 3
lines 1 and 8) were already plain on their v116 pins and stay. Every
new sentence passes the page's `blockedExplainNamesTheWait`, so it also
shows beside the line's questions. The replay of all 775 recorded lists
on v116 against v117 found 0 unexpected differences; only those
sentences and their version pins moved. See the
[Track 1 evidence](blocked-plain-sentences-evidence/track1.md).

## Contracts

- C1. Each replaced sentence says the line has no value yet and names
  what it waits for, in words the 2025 instructions use, and is true
  for every input that can block it on core v117.
- C2. On every recorded return and synthetic case, only the replaced
  sentences differ between v116 and v117: values, block and refusal
  codes, missing names, questions and other texts are equal.
- C3. Published files are not edited; new versions only. No engine,
  projection, page, schema or kernel change.
