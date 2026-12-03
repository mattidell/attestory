# Track 1 evidence

The v120 statement review shows each current unmatched box 4 finding
with its amount, full statement identity, and recorded labels. “Here is
the matching statement” records box 1a and box 4 at the reviewed identity
when exactly one unmatched finding remains and its amount matches in cents.
It retires the legacy finding when the matching amount takes its place. “No Form 1099-K shows this amount”
records the filer's answer and the exact finding shown in one save with
its retraction or family removal. The original finding stays in history.
A removed box 1a identity offers only the retraction answer. Removing a
successor box 4 member advances its family horizon and reopens closure.

The v120 upgrade save carries unmatched box 4 findings forward to
review. It still requires box 4 answers for current statements. The
track uses the existing core, content, and act schemas.

## Live controls

The four resolution controls ran against the charter's base product code
before implementation. They drive the real coordinator on synthetic
returns and inspect the saved page, explanation walk, and finding state.

| Control | Base failure | Verified behavior |
| --- | --- | --- |
| Legacy orphan, no matching statement | Review reported closed empty and showed no amount or identity. | Review shows the $150 finding. The answer records evidence, keeps the finding in history, and publishes $0 on line 25b with the retracted finding absent from its walk. |
| Legacy orphan, matching statement | Review reported closed empty and gave no route to bind at the target identity. | The recorded box 1a matches the page's answer target. Exactly one statement is current, line 25b publishes $150, and its walk reaches the successor box 4 finding with the statement label. |
| v119 upgrade | Upgrade save refused a box 4 amount whose statement could never be answered. | The v120 page asks the review question. The retraction clears it, and the pinned v119 report, presentation, and findings replay identically. |
| Box 1a removed outside the recorder | The page asked for review, but preparing review refused. | The retraction removes the box 4 family member and keeps the finding and answer evidence. The page asks for box 4 closure, then publishes $0 without the finding in its walk. |

The recorder refusal control checks binding at an identity without a
current orphan and retracting a box 4 that already has a matching
statement. Both leave the journal intact. Review also refuses a stale
revision, the retraction recorder refuses a wrong finding id, and the
statement recorder refuses to bind a removed identity. The orphan-free
upgrade control passed on the base and compares every displayed value
and its disposition after upgrade.

## Local verification

- `python -m mypy` found no issues in 602 source files.
- `pytest -m "not live"` completed with 2,425 passed and 8 skipped.
- `pytest` completed with 8,487 passed and 25 skipped, including all six
  Track 1 controls.

## Review repair

| Finding | Failure on the repair base | Control after repair |
| --- | --- | --- |
| A different box 4 amount could be bound | After upgrade, the matching answer accepted $0 for the reviewed $150. | The save compares the amounts in cents, names both amounts, and leaves the journal and blocked line intact. The filer can record the retraction answer, then enter the actual statement as a new statement. The retraction evidence retains the reviewed amount and reason, and the new statement records its own amount. |
| Saved review read another statement's Schedule 1 result | A normal statement published $880 on Schedule 1 beside the orphan, and reviewing the orphan raised `TypeError`. | The saved review associates the current run and returns the orphan state before reading Schedule 1 output. Reviewing the normal statement still returns its supported loss. |
| The page offered no path to an individual orphan review | In Chromium the blocked line opened zero review panels for two orphans from the same payer. | Each link on line 25b opens the panel for its exact question group, showing the payer, amount, available answers, and their effects on line 25b. Headless Chromium exercises both templates. The live run supplies review display data in memory, and the product and fixture server strip the script when they have no review data. Both templates match their base bytes with the script stripped. |
| A corrected form could not target the bound identity | The recorder refused the exact keys of the statement after binding. | The correction keeps one current statement with the same keys and supersedes its two findings. The walk reaches the corrected $151.25 finding, and the form line publishes $151 under its existing whole-dollar rounding. |

Repair verification

- `python -m mypy` found no issues in 602 source files.
- The fast lane completed with 2,425 passed and 8 skipped.
- The final full suite completed with 8,491 passed and 25 skipped, including
  the four repair controls. The first full run caught a test assertion that compared
  the serialized subtotal to a number. The focused control passed after
  the assertion was corrected, and the full suite was rerun on the final tree.
- All four harness server tests passed.

## Final review repair

Opening the line 25b panel shows the recorded statement, the payer, the
amounts, and what each answer does. The panel is read-only. Recording an
answer is a separate revision-checked save through the statement recorder.
After a box 1a removal, the recorder offers only the answer that removes
the amount from line 25b.

| Control | Failure on the curated base | Verified behavior |
| --- | --- | --- |
| Ordinary entry at the orphan's identity | Entering $0 by payer and reference accepted the save and retired the $150 orphan. | Both entry routes check the orphan at the resolved identity. The refusal names both amounts, leaves the journal intact, and preserves the block. An exact entry publishes $150 once with a walk to its statement. |
| Two current amounts at one identity | Review showed only the successor $125 and allowed the unseen legacy $150 to be retired. | Review shows both findings and offers removal for a selected entry. Both findings stay current until the filer chooses which to remove. Either removal records evidence for that finding, preserves its history, and lets the filer bind the remaining amount. |
| Equal amounts from one payer | The Chromium panels showed identical amounts without the statement names or entry positions. | Each panel names its statement and payer. When those labels and amounts coincide within a payer, the panel shows the statement's entry position among that payer's recorded statements. |
| Dependent question links | The product rewrote the shared links and made clicks on the dependent lines open the panel. | Only line 25b links change. Headless Chromium checks that lines 25d, 33, 35a, and 37 retain the original link markup and click behavior in both page copies. |
| Removal wording | The Chromium panel used “retract.” | The panel says “Remove this amount from line 25b.” |

Both templates are identical outside the existing gated block. The
product and fixture server continue to strip that block for pages
without review data.

Final review repair verification

- Seven focused cases failed on the curated base. The final run includes
  both disposition orders and all four headless Chromium cases.
- `python -m mypy` found no issues in 602 source files.
- The fast lane completed with 2,425 passed and 8 skipped.
- The full suite completed with 8,497 passed and 25 skipped.
