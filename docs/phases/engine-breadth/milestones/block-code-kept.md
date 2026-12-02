<!-- foreman-context-v1
{
  "version": 1,
  "phase": "Engine Breadth",
  "topic": "block-code-kept",
  "status": "Open 2026-12-01.",
  "retrospective": null,
  "scope": [
    "a blocked row the derivation record now stores as DEPENDENCY_INVALID keeps the code that actually blocked it (for example line 12e's ITEMIZED_TOTAL_WITH_GAMBLING_LOSSES, LOOKUP_MISS, FAMILY_VALIDATION_BLOCKED)",
    "the saved page says, for each kept code, what is wrong in the filer's words instead of the generic sentence"
  ],
  "non_goals": [
    "no change to any number, to which rules block, to missing names or to questions",
    "no kernel change; no edit to any published file (a new derivation-record schema version if the closed code set must grow)",
    "the first-cause-only limit of a blocked rule stays parked",
    "the box 7 loss reason (a value rule carrying a selection reason) stays parked"
  ],
  "deep_reads": {
    "planning": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/block-code-kept.md",
      "docs/phases/engine-breadth/milestones/page-plain-words.md#Decisions"
    ],
    "implementation": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/block-code-kept.md"
    ],
    "review": [
      "docs/process/planning-and-development.md",
      "docs/roles/qualitative-review.md",
      "docs/phases/engine-breadth/milestones/block-code-kept.md"
    ],
    "new_milestone": [
      "docs/phases/engine-breadth/engine-breadth-roadmap.md#Parked work and open questions"
    ]
  }
}
-->

# A Blocked Line Keeps the Reason It Blocked (2025)

Milestone key: block-code-kept.
Branch: milestone/block-code-kept-2025.
Phase: Engine Breadth, bounded return. Opening plan: 2026-12-01.
Starting point: main after blocked-plain-sentences (core v117,
derivation-record v9).
Expected target: derivation-record v11 (v10 is published for derived pins);
runner, projection and page changes; no content change expected.

## What we are trying to accomplish

The runner records a blocked row's code only when it is in
`RECORD_CODES` (`packages/derivation/runner.py`); every other code is
stored as `DEPENDENCY_INVALID`. A rule that refuses itemized deductions
with gambling losses, a table lookup with no row, and a blocked source
family all reach the page as the same code, so the page can only say a
rule could not use the saved information as it stands
(page-plain-words Decision 9). A filer cannot tell which. The useful
outcome is that the record keeps the code that blocked the row, and the
page says what that code means for the line.

## What we know

- Four sites collapse the code: `_record_blocked`, `record_named_block`,
  the per-row ledger path and the blocked-outcome path in `runner.py`.
  The in-memory `self.blocked` list keeps the real code.
- derivation-record v8 and v9 enumerate a closed blocked-code set, so a
  new code needs a new schema version; v9 and earlier stay as published.
- The page's `BLOCKED_CODE_COPY` fails closed on an unknown code.

**What we do not know.** Which codes collapse on recorded returns and
synthetic cases today, and how often; which consumers read the recorded
code (projection, page, recorded-replay pins, goldens, the release
surface); whether a record version switch is per run or per core.

## Actions the team will take

1. **P0: census and design.** List every code that reaches the collapse
   on the 775 recorded lists and the synthetic cases, with the rule and
   line it blocks; every reader of the recorded code; and the version
   route (derivation-record v10 with the added codes, selected how). For
   each code, draft the page sentence from what the rule checks, in the
   2025 instructions' words, and classify it in a test as the
   blocked-text milestones did. Recommend a design; stop before building.
2. **Decide.**
3. **Track 1 build** with live controls that fail on the base: line
   12e with gambling losses, a lookup miss, and a blocked family each
   record and show their own code.
4. **Fresh review, repair, close.** Full suite is the gate (a
   `packages/derivation/` change).

## P0 result

See the [P0 evidence](block-code-kept-evidence/p0.md). On core v117 no
recorded list reaches the collapse (76 compute, 688 refuse earlier on
`RETIRED_SALE_COMPANION`, 11 error). Synthetic cases collapse
`ITEMIZED_TOTAL_WITH_GAMBLING_LOSSES` (line 12e) and
`FAMILY_VALIDATION_BLOCKED` (a sale family's member check); `LOOKUP_MISS`,
`BASIS_NOT_REPORTED_ON_COVERED` and `EXCLUSIVE_PRESENCE_CONFLICT` can
collapse but were not seen. derivation-record v10 already exists (derived
pin origin) with the same code set, so the new version is v11.

## Decisions

Foreman, 2026-12-01, on the P0 evidence.

1. **derivation-record v11** copies v10 and adds the five codes to the
   blocked-code enum. A run writes v11 only when a blocked row carries a
   newly kept code; otherwise v10 when a derived pin is present, else
   v9, exactly as today. Start records stay v9. v9 and v10 bytes and
   manifest entries are untouched.
2. **ADR.** The record's closed code set is a published contract, so
   Track 1 drafts an ADR (proposed) for the v11 code set; the PR waits
   for the owner's acceptance before it is marked ready.
3. **Page sentences** start from the P0 drafts in
   `block-code-kept-evidence/wording.json`, each checked against what
   its rule checks. `FAMILY_VALIDATION_BLOCKED` keeps the member
   constraint names in `missing`; where those already have sentences
   the page shows them as today.
4. **Live controls** for the two seen codes and a fixture for
   `LOOKUP_MISS`; the two unseen codes get unit controls.

## Contracts

- C1. A blocked row records the code its rule blocked with; a code that
  was collapsed before is now recorded, under a new record version.
- C2. Each newly recorded code has a page sentence that names what is
  wrong for that line in filer words; no code reaches the page without
  one.
- C3. Values, which rules block, missing names and questions do not
  change; earlier record versions keep validating; no published file is
  edited; no kernel change.
