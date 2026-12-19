# Rule Language and Execution

How tax meaning is declared and how a run executes it. Serves invariants 4, 5,
7, 9, and 11. Code: `packages/derivation/evaluator.py` (facade) and
`evaluation/`, `rule_ast/`, `runner.py` and `runner_parts/`,
`reference_runner.py`, `subject_dispatch.py`, `pairing_dispatch.py`,
`declarative_validation.py`, `package_validation.py` (facade) and
`validation/`.

## A rule

A rule artifact (`rule-artifact.vN`) is one guarded clause:

- `requires` — the symbols it depends on;
- `when` — an optional guard; false means `inapplicable`, never zero;
- `value` — an expression tree;
- `publishes` — exactly one output symbol;
- `blocked` — the declared code when it cannot publish;
- `role` — `computation`, `applicability`, `field-mapping`, or
  `cross-form-bridge`;
- optional `subject`/`joined`/`direction` (per-subject rules), `selection`
  paths, `citations`, `basis`, and plain-language `notes`/`wording`.

Parameters (thresholds, rates, tables) are separate versioned citizens cited by
id; policy values are never inlined. One symbol has exactly one producer in a
package unless the package declares `conflict_semantics` that select one.

## Expressions

Expressions use a closed vocabulary enumerated in the schema: arithmetic
(`add`, `subtract`, `multiply`, `divide`, `max`, `round`), lookups
(`parameter`, `range_lookup`, `bracket_fold`), logic (`all`, `any`, `not`,
`compare`, `categorical_compare`, `date_compare`, `choose`), source reads
(`ref`, with an optional `field` to read one field of an object-valued fact;
`collect`, `count`, `collect_categorical_all_equal`), and guards over sets of statements
(`require_closed`, `require_paired`, `link_coverage`, `link_count`,
`shared_key_count`, `conditional_dependency_set`, `bound_sources`), plus
`block` and `category_literal`. `round`, `range_lookup`, and `bracket_fold`
take their exact semantics from versioned canon in `packages/canon/derivation/`.

The schema the package admits is what the runtime validates against. A rule
that fails validation is a contained, recorded issue; the rest of the run
proceeds.

## Blocking, not guessing

Evaluation records every read in an `AccessLog` and either returns a value or
raises a typed block:

- `DEPENDENCY_ABSENT` — a needed fact has no current finding. The block names
  what is missing; a `block` node may declare exactly which names
  (`missing`), and a conditional dependency set names *every* absent member,
  not just the first.
- `DEPENDENCY_INVALID` — present but unusable (a malformed date, a null
  identity key, a statement with income but no paired withholding row).
- `SOURCE_SET_UNCLOSED` — a source family has no members and no closure
  answer. **Zero is never assumed**: an empty family counts as zero only when
  the person has said the set is complete, through an adopted closure mapping
  keyed on the current horizon. One closure answer may cover several listed
  families.
- `LOOKUP_MISS`, `CATEGORICAL_DOMAIN_MISMATCH` — a lookup or category outside
  the declared domain.

## Defaults and standing assumptions

There are no invisible defaults. Two mechanisms exist today:

- An optional input may carry a declared default; when used it is pinned with
  `origin: declared_default` (`subject_dispatch.py`), so the explanation shows
  it.
- A rule may declare `basis` in four groups — `said`, `derived`, `assumed`,
  `left_with_person` — that the page shows beside the pins. A rule that can
  publish `plain-case-supported` must have non-empty `assumed` and
  `left_with_person` (`package_validation._basis_issues`).

Elective facts (`nature: "elective"`) are never chosen by computation. A
hierarchical, overridable standing-assumption primitive is planned for Stage
2B and is not built.

## Source families and statements

- A statement's identity is its payer, tax year, and the payer's reference
  (the 1099-INT pattern every statement family reuses); prior-year amounts add
  a source tax year key.
- A **source family** (`source-family.v1`) states, in plain words, which
  statements belong to it and which subtotal it authorizes — and only that
  subtotal. Each box's closure is independent.
- Per-statement checks that used to live in runner code are declarative
  structured-member constraints and explicit cross-family identity bindings
  (`declarative_validation.py`).

## Scheduling

`runner.py` (with the run's steps in `runner_parts/`) saturates: it fires every rule whose `requires` are satisfied,
publishes, and repeats until nothing more can fire. It contains no form order
and no form identifiers; applicability and bridges are rules.

- **Per-subject rules** declare a `subject` fact type and run once per current
  subject (each child, each loan), joined to other types by shared identity-key
  names; a missing key fails closed for every subject; another subject's
  findings are never bound. Waiting is on predecessor rule resolution.
- A return-level selection path that reads per-subject results lists them in
  `reads_subject_results` and refuses unless each subject has exactly one
  result. A `source_nonempty` selection path waits only on its `ref` names.
- **Pairing-scoped rules** run once per recorded pairing through the real
  evaluator, so the published rule's expression, not Python, controls the
  value.
- **Attachments** (`attachment-rule.vN`) are interpreted directly. The
  requirement trigger is either a threshold (any listed subtotal over a
  declared amount) or categorical `family_nonempty` (the named family has a
  current member). Not required → `inapplicable`; required and incomplete → `blocked`, naming what
  is missing (completeness may check presence or value); required and complete
  → `published`, pinned to every subtotal and row it consumed. A tie-out
  mismatch fails only that attachment.

Every rule ends the run with one disposition: `published`, `inapplicable`
(false guard, or an unselected conflict loser), or `blocked`. A dependency gap
is reported as `blocked` even when another producer won.

## Portability

`reference_runner.py` schedules backward and demand-driven, sharing only the
pure evaluator and per-rule step. `tests/derivation/test_portability.py`
requires byte-identical published findings from both runners, which is the
check that no scheduler smuggles in meaning.

## Known exception

`packages/tax/` (about 15,000 lines) holds Python that is tax-specific:
statement-class boundaries (for example SSA-1099 box reconciliation in
`ssa_benefits.py`), pairing and nominee coordinators, identity association,
and coverage read models. Some of it only dispatches declared rules; some of
it decides admission. That is in tension with invariant 5 and should shrink
as Stage 6 reworks the engine.

## Tradeoffs & Rationale

- **One clause per rule, one output per symbol** makes every value attributable
  to one rule and makes `delete a rule → only its consequences change` a
  meaningful test.
- **Closed vocabulary over a general language.** Every new op is a schema
  change, which is slow (17 rule-artifact versions pre-release). The benefit is
  that no rule can do something the evaluator and both runners do not know
  about. Several ops (`bound_sources`, `link_coverage`, `require_paired`)
  exist for one or two rules and are candidates for consolidation in Stage 6.
- **Block rather than default.** A blocked line costs the person a question;
  a silent default costs them an unseen wrong number. Stage 2B revisits the
  balance by making common conditions visible standing assumptions rather
  than questions.
- **Open question:** what several statuses for one borrowing do to student-loan
  interest (archived ADR 0076 Part 3) is undecided.
