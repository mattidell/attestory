# Retrospective: The Return Stops Asking What Its Record Proves

Milestone key: answers-record-proves. Plan:
`docs/phases/engine-breadth/milestones/answers-record-proves.md`.
Closed 2026-11-29. Core v111 and v112, registry v109 and v110, release
v109 and v110. No ADR.

## What happened

The parked item said deriving the line 2a tax-exempt and other-dependent
answers needed an absent-tolerant read in the rule language. P0 showed it
did not: a selection path's presence test (ADR 0077 Part 4) and a block
that names the answer it waits on (ADR 0086) together make an
effective-answer rule that reads the answer when recorded, the record's
proof otherwise, and asks the same question when neither exists. Six
consumers read it instead of the answer, and line 12e's successor brings
back the Form 1098 contradiction block. The foreman settled P0's five
design questions on its recommendations (Decisions 6-10). Track 1
published v111; its review found that an unchecked other-dependent box
counted as proof and that adoption straight from a legacy core left sale
companions current. Core v112 supersedes v111 with affirmative-only marks
and fixes direct sale adoption. Core v111 remains available as explicitly
pinned history and never reached main on its own. The latest-core selector
picks v112. Workspace bootstrap leaves the log without a core, and the
sale-only adopter requires an explicit target. Sub-agents
moved from Opus back to Codex Sol for the review and repair.

The v110 and v112 replay had 797 paired coordinator successes and 12
shared preparation failures during sale-only migration, before either
coordinator ran. Eight synthetic pages moved as expected. Zero recorded
pages moved in the paired runs.

## What worked

- Testing the language across rules, not inside one expression, turned
  an expected ADR into a design built from accepted parts.
- The answer-blind control core showed the census would see a newly
  blocked answered return; without it a zero-move result proves little.

## What to change

- A presence proof must be specified as a value test, not a row test:
  "a marked row" read as "a row with the box present", and only the review
  caught it. Synthetic twins should include a recorded false.
- A change that widens which cores a product path accepts (sale-only
  cores) must test every adoption source, not only the immediate
  predecessor.
- A replay compare that exempts a moved case must still compare the rest
  of that case's report.
