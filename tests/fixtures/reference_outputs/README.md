# Reference outputs (Stage 2A oracle)

The oracle for "the pre-1.0 squash changes no tax behavior"
(`docs/plans/simplification-and-python-plan.md`, Stage 2A, PR 2A-1). Built
by `tools/reference_outputs.py`; checked by `tests/test_reference_outputs.py`.
Everything here is synthetic: built from committed `demo.*` fixtures and test
helpers, with no real data and no local paths.

## Files

| File | What it holds |
| --- | --- |
| `inputs.json.xz` | Every list, migrated and prepared to run on core `v125` (registry and release `v123`): the recorded acts, the v110 sale-only migration acts, and the v125 adoption and SSA handover. Distinct acts are stored once in `pool`; `lists` maps each list key to its act indexes. |
| `records.json.xz` | One invariant record per list (format below). |
| `excluded.json` | Lists that could not be migrated to v125, with the stage and reason. They are outside the oracle. |
| `allowed_differences.json` | The reviewed allowlist of intended differences. Empty at generation. |

The two `.xz` files are canonical JSON (sorted keys, no whitespace),
xz-compressed (records repeat across lists far beyond gzip's window), so
regenerating unchanged content gives the same bytes. Read one record with `python3 tools/reference_outputs.py show <key>`.

## Corpus

* `recorded/<key>`: the 775 distinct lists of
  `tools/recorded_replay.recorded_lists()` (sets v81 to v85), each passed
  through `tools/sale_amounts_migration.migrate_recorded_acts` as the
  evidence censuses do.
* `demo/<source>/<key>`: the synthetic starts of the recent censuses, each
  built and migrated the way its census did: citation-labels-plain
  (`demo_lists`), box7-loss-reason (`targeted_starts`, reused by
  box7-reason-polish), line10-both-questions (`targeted_starts`) and the
  blocked-cause-named personas (`prior_starts`, also used by
  blocked-cause-decided). Demos identical to a recorded list are dropped.
  Not included: block-code-kept, f1099k-box4-withholding and f8949-row-codes,
  whose census scripts build their synthetic cases inline rather than as
  reusable lists.

Each list was then finished for v125 by
`tools/recorded_replay.prepare_replay_acts` and run once through
`live_coordinate_run`. The committed inputs are that prepared list, so the
check needs only `packages/` and this directory, not the old-core helpers
that built them.

## What a record keeps (the invariants it guards)

* `outcome`: `success`, `refused` (with the refusal reason, versions and
  paths masked) or `error` (exception class only).
* `run`: `stop_reason`, `authorization_status`, `current`.
* `rows`: every report row, keyed by rule (`artifact_id`; `|symbol` added if
  two rows share a rule): `disposition` (published, blocked, inapplicable),
  `symbol`, block or refusal `code`, `missing` names (sorted), `guard_result`,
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
horizon is named by its id from the input acts (synthetic and stable). A
derived finding is named `finding~<symbol>`, because its id is a hash.

## What is normalized away, and why

A v1-squashed package with the same behavior must give the same record.

| Dropped | Why |
| --- | --- |
| Every `version` of every pin, schema discriminator (`derived-finding.v2`, `form-field.v3`) | The squash renumbers all of them to `v1`. |
| Adoption, package, citation, computation, operation-semantics and field-mapping pins | They name the package and rule text and its version, not a fact. The rule is the row key. |
| Generated finding and act ids (`finding:derived:<hash>`, `act:publication:<hash>`), `finding_id`, `act_id` | Hashes of the pinned versions; they change with any version. A derived dependency is named by symbol instead. |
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
* page model layout: sections order, citation sites and groups, Form 8949
  sale-row display, explanation graph, disposition nodes, provenance blocks;
* the rendered HTML page;
* the inputs' own act ids and wording.

Other limits: only surfaces the corpus reaches are covered (most lists are
sale, 1099-B, 1099-INT/DIV, SSA and dependent returns; mortgage, 1099-K and
gambling coverage is thin), and the lists excluded in `excluded.json` are not
covered at all.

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
  `python3 tools/reference_outputs.py compare`: every list, in parallel.

## Stage 2A-2 note

The committed inputs carry v125-era pins (package adoption, bundles, fact
type versions, the v110 migration acts). When the squash removes those
versions, rewrite the inputs' pins mechanically to the v1 set in the same
PR (records unchanged) and say so in the PR; the records must still match.
