# Reference outputs (Stage 2A oracle)

The oracle for "the pre-1.0 squash changes no tax behavior"
(`docs/plans/simplification-and-python-plan.md`, Stage 2A, PR 2A-1). Built
by `tools/reference_outputs.py`; checked by `tests/test_reference_outputs.py`.
Everything here is synthetic: built from committed `demo.*` fixtures and test
helpers, with no real data and no local paths
(`tests/test_reference_outputs_normalize.py` checks inside the `.xz` files,
which `envelope_scan` cannot read).

## Files

| File | What it holds |
| --- | --- |
| `inputs.json.xz` | Per list, its version-free person acts and the ids of the bundles it adopts (below). Distinct acts are stored once in `pool`; `lists` names them by index. |
| `records.json.xz` | One invariant record per list, from the run on core `v125` (registry and release `v123`). |
| `excluded.json` | Lists that could not be migrated or prepared for v125, with the stage and reason. They are outside the oracle. |
| `allowed_differences.json` | The reviewed allowlist of intended differences. Empty at generation. |

Both `.xz` files are canonical JSON (sorted keys, no whitespace),
xz-compressed, so regenerating unchanged content gives the same bytes. Read
one record with `python3 tools/reference_outputs.py show <key>`.

## Version-free inputs

An input names no package, bundle, family or schema version, so Stage 2A-2
can run the same file against the squashed `v1` tree. Each list was
migrated and prepared for v125 (below), then reduced to the person's own
current record (`person_acts`):

* kept: entities; for each current horizon chain of a family the current
  package has, a genesis and one member transition per current member,
  ending at the recorded current horizon id (closure facts key on it); every
  other current finding as a plain assertion; the evidence and contributions
  those findings name. Acts keep their recorded order. Family pins carry only
  the family id.
* left out: bundle adoptions (only the bundle ids are kept), package
  adoptions, family handovers, retractions, withdrawn members, displaced
  corrections, migration acts, and findings on families or fact types the
  current package retired (1,319 findings across the corpus, all keyed on
  horizons of families the current package no longer has).

`materialize` turns an input into a runnable list on whatever tree is
checked out: it adopts the current package's version of each named bundle,
fills each family pin with the current package's family version, numbers the
envelopes, sets every finding to the newest kernel finding schema
(`finding.vN` under `packages/schemas/kernel/`), and appends the adoption of
the newest core-calculations package and release. Proof: every one of the 929 lists, run this way on v125, gives
the same record as the full migrated history did.

## Corpus

| Source | Lists | What it is |
| --- | --- | --- |
| `recorded/v81` to `v85` | 764 | The 775 lists of `tools/recorded_replay.recorded_lists()`, migrated with `migrate_recorded_acts` as the censuses did; 11 cannot migrate. |
| `demo/citation-labels-plain` | 5 | That census's current-core returns. |
| `demo/box7-loss-reason` | 20 | Its targeted starts (reused by box7-reason-polish). |
| `demo/line10-both-questions` | 24 | Its targeted starts (Form 1099-K statements). |
| `demo/blocked-cause-named` | 39 | Its personas (also blocked-cause-decided's); one cannot prepare. |
| `demo/coverage` | 32 | Complete returns per form family (wages at three levels, Form 1098 mortgage, Form 1098-E, Form W-2G, foreign tax, tax-exempt interest, one to three children, Form 1099-K box 4), with and without estimated payments, the 1099-K box 4 family closed by the product's own writers so the bottom line publishes. |
| `demo/eic` | 16 | The EIC census probe's head-of-household and single/joint returns. |
| `demo/sch8812-line2b` | 25 | Schedule 8812 line 2b controls across its five templates. |
| `demo/ctc`, `demo/dtb` | 4 | The child tax credit and dependent tie-breaker presentation returns. |

Total 929 in the oracle, 12 excluded (`excluded.json`). Not included:
block-code-kept, f1099k-box4-withholding and f8949-row-codes, whose census
scripts build their cases inline.

Nonzero published values reached (lists; counted on the report row's
published value for the named symbol, or the page line's value):
Schedule A line 8a from Form 1098 (`tax.us.2025.schedule-a.line8a`) 5;
Form W-2G Schedule 1 line 8b 6 and line 25c 6; student loan Schedule 1 line
21 7; EIC line 27a 19; Schedule 8812 line 14 9 and Form 1040 line 19 9;
Form 1099-K box 4 line 25b 4; line 24 39; line 34 21; line 37 5.

## What a record keeps (the invariants it guards)

* `outcome`: `success`, `refused` (with the refusal reason, versions and
  paths masked) or `error` (exception class only).
* `run`: `stop_reason`, `authorization_status`, `current`.
* `rows`: every report row, keyed by rule (`artifact_id`). When one rule has
  more than one row in a run, every row of that rule is keyed
  `artifact_id|symbol`, so no key depends on order. Each row keeps
  `disposition` (published, blocked, inapplicable), `symbol`, block or
  refusal `code`, `missing` names (sorted), `guard_result`,
  `no_groups_selected`, the published `value`, and `depends_on`: the sorted
  set of facts the result is computed from.
* `publications`: published findings no row names (for example declared
  defaults): `value`, `origin` and `depends_on`, keyed by symbol.
* `lines`: every page line, keyed by form field id: its `disposition`
  (published_value, computed_zero, closure_backed_zero, blocked,
  guard_inapplicable, ...), `value` and sorted active `codes`.
* `attachments`: each attachment's `disposition` and sorted `codes`.

`depends_on` entries are `<origin or role>:<id>`. Input pins (origin
`assertion`, `derived`, ...) and `parameter` pins count. A user finding or
horizon is named by its synthetic id from the inputs. A derived finding is
named `finding~<symbol>`, because its id is a hash.

## What is normalized away, and why

A v1-squashed package with the same behavior must give the same record.

| Dropped | Why |
| --- | --- |
| Every `version` of every pin, schema discriminator (`derived-finding.v2`, `form-field.v3`), and `version` beside an `id` inside a structured value | The squash renumbers all of them to `v1`. |
| Composition pins: `adoption` (package), `package`, `computation` (the rule that produced a finding), `citation`, `operation-semantics`, `field-mapping` | They name which package and which rule text produced a result, not a fact it reads. The producing rule is already the row key; the rest is authority and wording that the squash renames by version. A change that moves a result to a different rule shows as a changed row set. |
| Generated finding and act ids (`finding:derived:<hash>`, `act:publication:<hash>`), `finding_id`, `act_id`, also inside structured values | Hashes of the pinned versions; they change with any version. A derived reference is named by symbol instead. |
| Run id, `authorization_grant_id`, timestamps | Fixed or run-generated, not behavior. |
| Local paths, version tokens in refusal reasons | Machine- and version-specific. |
| Error messages | Wording; the exception class stays. |
| Order of rows, lines, publications, missing names and codes | Records are keyed or sorted; ordering is presentation. |

## What the oracle intentionally does not guard

Owner ruling (2026-12-05): preserve invariants, not every established bit of
functionality. These may change freely in later stages and are not in the
record:

* sentences, explanations, reasons, labels, pin labels, question wording and
  question groups;
* page model layout: section order, citation sites and groups, Form 8949
  sale-row display, explanation graph, disposition nodes, provenance blocks;
* the rendered HTML page;
* which rule text or citation produced a value (composition pins, above);
* how a history reached its current state. The inputs hold only current
  findings, so corrections (a later finding for the same fact), retractions,
  members withdrawn from a current family, family handovers and migration
  acts are no longer exercised by the oracle. Their behavior is covered
  elsewhere; Stage 2A-3 must keep these tests (or name their replacement):
  `tests/test_currency.py`, `tests/test_correction_authority.py`,
  `tests/test_correction_current_core.py`, `tests/test_member_restoration.py`,
  `tests/test_family_handover_fold.py`, `tests/test_family_handover_actlog.py`,
  `tests/test_family_handover_recording.py`,
  `tests/test_migration_retraction_repair.py`,
  `tests/test_scoped_supersession_new_write_step.py`,
  `tests/test_save_fold_equivalence.py` and, through the live coordinator,
  `tests/test_f1099k_statement_removal_increment_c.py`,
  `tests/test_f1099k_box4_orphan_live.py` and
  `tests/test_nominee_consequences_live.py`.

Other limits: only surfaces the corpus reaches are covered (see the counts
above; Form 1099-K box 4 and line 37 are thin), two dependencies on derived
findings with the same symbol read the same, and the excluded lists are not
covered.

## Intended differences

When a later change deliberately drops or changes a behavior, add an entry to
`allowed_differences.json` instead of regenerating:

```json
{"allowed": [
  {"list": "recorded/v84/*", "path": "rows/tax.us.2025.rule.example/*",
   "reason": "One line: what changed and why it is intended."}
]}
```

`list` and `path` are `fnmatch` globs (`*` also matches `/`) over list keys
and record paths (`rows/<rule>/<field>`, `lines/<field id>/<field>`,
`publications/<symbol>/<field>`, `attachments/<id>/<field>`, `run/<field>`,
`outcome`). Every entry needs a reason, and the full comparison fails on an
entry that matches nothing, so the list stays honest. Regenerate the records
only when most of them legitimately change.

## Running the check

* `pytest tests/test_reference_outputs.py`: one list from each source
  (live lane, part of the full suite).
* `REFERENCE_OUTPUTS=1 pytest tests/test_reference_outputs.py`, or
  `python3 tools/reference_outputs.py compare`: every list, in parallel
  (about 3 minutes on 10 cores).

## Regenerating

`python3 tools/reference_outputs.py build --scratch <dir>` then
`assemble --scratch <dir>`. Building needs the old-core helpers the recorded
lists come from (`tools/recorded_replay.py`, the milestone evidence scripts
and older test modules); the check itself does not.
