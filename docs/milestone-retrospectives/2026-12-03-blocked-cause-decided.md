# Retrospective: A Blocked Line Names Causes Past Already-Decided Shapes

Milestone key: blocked-cause-decided. Plan:
`docs/phases/engine-breadth/milestones/blocked-cause-decided.md`.
Closed 2026-12-03. Core v121, registry v119, release v119; evaluator and
runner change; no schema file.

## What happened

blocked-cause-named left the collector cautious on some shapes already
decided. P0 searched all 529 rules of core v120: two shapes hid causes a
filer could meet, on the dependents worksheet (line 12e) and on Schedule
3 line 1. No recorded list was affected; 15 demo line occurrences
gained a question. Track 1 built the settling collector behind core
v121. The fresh review wrote small expressions and found five ways the
collector claimed a settled result the ordinary evaluator would not
reach: decimals equal in value but distinct as lookup keys, a Boolean
fed to arithmetic, an explicit block, an empty fold, and an enum
comparison that lost an earlier name. The repair settles only what
every completion settles and checks it by enumerating completions.
Codex hit its usage limit after the full suite passed but before the
commit; the foreman released its lock and committed the finished work.

## What worked

- Enumerating the completions of each test expression and running the
  ordinary evaluator on each turned "mirror the short-circuits" from a
  review instruction into a check.
- The demo gains survived the stricter rule because a declared
  all-string enum proves every admitted answer validates. The final
  review found the premise fails for an enum with a non-string member;
  a last repair keeps those cautious.

## What to change

- A collector or shadow evaluator that claims a settled result is
  tested against every completion of its unknowns from the first build,
  including representation, conversion, raises and terminal blocks.
- A unit that stops at its limit after testing is finished by
  committing its tree, not by rerunning it; the evidence names the
  results it already has.
