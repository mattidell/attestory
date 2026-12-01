<!-- foreman-context-v1
{
  "version": 1,
  "phase": "Engine Breadth",
  "topic": "blocked-text-with-questions",
  "status": "Closed 2026-12-01. Page change only; no model, schema, content bundle or kernel change.",
  "retrospective": "docs/milestone-retrospectives/2026-12-01-blocked-text-with-questions.md",
  "scope": [
    "a blocked line that shows its questions also shows its own plain explanation of why it has no value, when that explanation says something the questions do not",
    "lines that are not blocked, and blocked lines without questions, read as before"
  ],
  "non_goals": [
    "no kernel change; no edit to any published file",
    "no change to any line value, block code, pin or to which returns compute",
    "not the first-cause half of the parked item (a rule naming every cause when it blocks is a derivation change)"
  ],
  "deep_reads": {
    "implementation": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/blocked-text-with-questions.md"
    ],
    "review": [
      "docs/process/planning-and-development.md",
      "docs/roles/qualitative-review.md",
      "docs/phases/engine-breadth/milestones/blocked-text-with-questions.md"
    ],
    "new_milestone": [
      "docs/milestone-retrospectives/2026-12-01-blocked-text-with-questions.md",
      "docs/phases/engine-breadth/engine-breadth-roadmap.md#Parked work and open questions"
    ]
  }
}
-->

# A Blocked Line Keeps Its Own Words Beside Its Questions (2025)

Milestone key: blocked-text-with-questions.
Branch: milestone/blocked-text-with-questions-2025.
Phase: Engine Breadth, bounded return. Opening plan: 2026-12-01.
Starting point: main after tiebreaker-step-shown.
Expected target: a page change (`citation-walk.v1.html`); projection only
if the page lacks the text it needs.

## What we are trying to accomplish

The roadmap parks: "The page hides a blocked line's own text when it
shows questions." When a blocked line can name the questions that would
unblock it, the saved page draws the questions and drops the line's own
explanation (for example why the line has no value, or what it is
waiting for). A filer then sees what to answer but not what the line
is, or why it stopped.

Lessons applied: render before designing; filer words come from text
written for the filer (the page's own plain copy, rule reasons already
drawn elsewhere), not author titles; a change to rendered output runs
every presentation golden module.

## Stages

1. **Track 1 (confirm, design, then build).** First, in the evidence:
   render the saved page for the synthetic and recorded cases where a
   blocked line shows questions, and quote what the filer sees; list the
   text the page has for that line and does not draw. If nothing useful
   is hidden (the dropped text only repeats the questions), stop: the
   milestone closes on evidence and the parked item is corrected.
   Otherwise: the page code path that drops it, and which of the dropped
   text is filer wording. Recommended: draw the line's own short
   explanation above its questions, dropping only text that repeats a
   question. Live controls on the product page that fail on the base;
   show only those blocked lines' text moved.
2. Fresh review and repair; closeout, final review, merge. Full suite is
   the gate.

## Outcome

On a blocked line with question links the page used to draw only "See
the question and affected lines above", dropping the line's stored
explanation. It now draws that explanation above the Why list when it is
not already a linked question or an unlinked reason on the line and
when it names what the line waits for (a line, form or schedule; the
filer-voice "has no value yet" / "is waiting" sentences; records or
amounts a calculation waits on). Sentences that only restate an unnamed
input, a worksheet or source dependency, any authority wording or an
age or blindness answer the question asks, and line 7b's stored sentence,
are skipped. All 45 distinct explanations in the probe set are
classified in the evidence note and pinned by a product-page test (24
kept, 21 skipped). No model, value, block code or pin changed. See the
[Track 1 evidence](blocked-text-with-questions-evidence/track1.md).

## Contracts

- C1. A blocked line that shows questions also shows its own plain
  explanation when that explanation adds something; nothing is said
  twice.
- C2. Unblocked lines, and blocked lines without questions, render as
  before.
- C3. No model, line value, block code or pin changes unless the
  evidence shows the page lacks the text (then any new schema is a new
  version); no published file is edited; no kernel change.
