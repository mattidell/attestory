# Workspace Authorization

Whether a run's result may be read as *the* current calculation for one
taxpayer and one tax year. Serves invariants 1 and 10. Code:
`packages/derivation/authorization.py`, `authorization_closure.py`, and the
call in `packages/derivation/live.py` (`_resolve_run_authorization`).

## What it answers

Source-family closure says "this set of statements is complete". It does not
say "this workspace is the complete record for this taxpayer's 2025
calculation". Standing authorization is that second statement, made once by an
act and kept until something material changes — rather than re-asked whenever
a statement is added.

It does not stop a run. A run always executes and records; authorization
decides whether its result is marked current.

## The acts

All three are ordinary act-log entries outside the kernel; the kernel ignores
them and this fold ignores everything else except `entity-superseded`.

- `calculation-authorization` carries a `workspace-calculation-authorization.v1`
  citizen: `subject_id` (the taxpayer entity), `tax_year`, `universe_id`, and an
  optional `supersedes` naming the prior grant at the same subject and year.
- `calculation-authorization-end` suspends or withdraws a grant. Both are
  distinct from absence.
- `calculation-scope-declaration` carries `workspace-calculation-scope.v1`:
  the rule ids the calculation composes for a subject and year. A later
  declaration at the same key replaces the earlier one.

## The boundary (`universe_id`)

`universe_id` is a digest of the rule-scoped dependency closure of the package
content the run actually executes (`authorization_closure.package_boundary_digest`).
If that content changes, the grant no longer matches. The scope declaration
can only widen the boundary — `resolve_for_composition` unions its rules into
the executed root — never narrow it below what the run publishes. Ordinary
source-family membership changes do not touch authorization.

## Resolution

`resolve` is fail-closed and checks, in order:

1. a named grant id that is no longer current → `AUTHORIZATION_STALE`;
2. the exact (subject, year) grant has ended → `AUTHORIZATION_SUSPENDED` or
   `AUTHORIZATION_WITHDRAWN`;
3. its subject entity was superseded → `AUTHORIZATION_SUBJECT_SUPERSEDED`
   (the successor entity does not inherit the grant);
4. its `universe_id` differs from the run's → `AUTHORIZATION_UNIVERSE_SUPERSEDED`;
5. otherwise → `admitted`;
6. with no exact grant: a live grant for the same subject in another year →
   `AUTHORIZATION_YEAR_MISMATCH`; for another subject in the same year →
   `AUTHORIZATION_TAXPAYER_MISMATCH`;
7. else → `AUTHORIZATION_ABSENT`.

The live run writes `current`, `authorization_status`, and
`authorization_grant_id` into its durable result file, and the presentation
model carries the same provenance. Nothing about authorization is a finding
or is readable by a rule.

## Tradeoffs & Rationale

- **Decoupled from closure** so that adding a statement re-opens one family
  without forcing the person to re-authorize the whole return.
- **Rule-scoped digest, not whole-package** so that an unrelated content
  change does not invalidate a grant; the "only widen" rule keeps the digest
  from covering less than what actually ran.
- **Mismatch is classified, not merged.** A grant for another year or another
  taxpayer is reported as such, because silently treating "no grant here" the
  same as "grant elsewhere" hides a likely mistake.
- **Cost.** Ten decisions and an out-of-kernel fold for one status is heavy for
  a single-user, single-year product. Revisit when the page actually displays
  it (see the open gap in `presentation-and-explanations.md`).
