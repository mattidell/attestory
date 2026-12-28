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
- `value` — an expression tree, or a `layered` block (below) in place of
  `value` and `selection`;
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
  identity key, a statement with income but no paired withholding row). A
  layered node also uses this code when an explicit child is unresolved, or
  when keyed answers or helper rows cannot be joined.
- `SOURCE_SET_UNCLOSED` — a source family has no closure. **Zero is never
  assumed without a record**: an empty family counts as zero when the
  source-completeness posture admits it (below), which it does unless the person
  turns that off, and the result records it. It also counts as zero when the
  person has said the set is complete, through an adopted closure mapping keyed
  on the current horizon. One closure answer may cover several listed families.
- `LAYER_CONFLICT` — an explicit shortcut and explicit children of one
  layered node disagree. The block names the shortcut finding and the
  deciding children.
- `LOOKUP_MISS`, `CATEGORICAL_DOMAIN_MISMATCH` — a lookup or category outside
  the declared domain.

## Defaults and standing assumptions

There are no invisible defaults. Every operative default is pinned, and a
result that used one carries a `resolution` the explanation can show.

### Workspace postures

Two object-valued facts, one per return, live in
`workspace-posture.bundle.json`:

- `tax.us.2025.posture.ordinary-defaults` — topic scopes for standing
  defaults and the gated declared defaults;
- `tax.us.2025.posture.source-completeness` — one scope per eligible
  document family.

Each value is `{"default": "on"|"off", "overrides": [{"scope": <id>,
"value": "on"|"off"}]}`. `overrides` is sorted and unique by scope. `scope`
is an enum on the fact type: topic ids for ordinary defaults, family ids for
source completeness. Both bind `optional_default` to the `posture-on`
parameter, with no `posture_scope`, so a posture the person never set
publishes as a visible declared default whose value is on. Results that rest
on it pin that finding with origin `declared_default`; a posture the person set
is pinned with origin `assertion`. Postures are bound before every other
default, because they decide whether the others apply. An object-valued declared
default publishes canonical JSON (`packages/kernel/canonical.py`), never
Python `str()`.

A scope is on when the posture's `default` is on, unless an override for
that scope says otherwise. An explicit answer to the item (its shortcut or a
child) beats the topic or family override, which beats the posture's
`default`. The per-item override is the explicit answer itself.

The input path is `packages/tax/posture_recording.py` `set_posture`. It
replaces the whole setting in one save and adopts the vocabulary on first
use. Every change, whether the workspace switch or one override, is a
correction of that one fact, so every result that pinned the posture is
displaced (`act-log-and-currency.md`). A page control is not part of this
engine.

### Declared optional defaults

An `input_bindings` entry with `mode: optional_default` may carry
`posture_scope`. The runner (`runner.py`) and
`subject_dispatch._optional_default` publish the default only while
ordinary-defaults resolves on for that scope. The published finding keeps
`resolved_input.origin: declared_default` and its parameter pin, gains an
`input` pin to the posture finding, and carries `resolution` with level
`standing_default`. Turning the scope off publishes nothing, so consumers
block `DEPENDENCY_ABSENT`.

A posture-gated binding may also carry `when_recorded`
`{fact_types?, answers?, parameter?}`. While a current finding of one of those
fact types, or one of those answers, is in the run, the default takes the other parameter's value and pins those
findings; with no parameter it publishes nothing. It changes only the default:
an answer the person gave is read as usual. `require_paired` treats a row that
a posture-gated default answers as present. With `income_required` it runs the
other way: every row of `withholding` needs a row of at least one `income` fact
type on the same key, so a box can't count without its form.

The core bindings gated this way are sixteen Form 1099-K
(`f1099k-statement`), three Form 1098 (`f1098-statement`) and seventeen
capital gains facts (`capital-gains`). Validation
(`validation/passes_bindings.py`) requires `posture_scope` only on
`optional_default`, and only for a scope of the ordinary-defaults posture.
It applies the tier guard to the bound fact, with two exact-id exemptions
that skip only the numeric check:

- the numeric defaults named there, such as
  `f1099k.box4-federal-withholding` = 0 and `f1098.box9-number-of-properties` = 1;
- the seven Form 1099-K facts whose schema is
  `oneOf(number, "cannot-tell" | "not-asked")` and whose declared default is
  `"not-asked"`: `agreed-item-price`, `buyer-paid-shipping`,
  `platform-fees`, `purchase-cost`, `refund-amount`,
  `sales-tax-collected-by-platform`, `seller-paid-shipping`.

Any new numeric declared default is refused, including one that also admits
`"not-asked"`. The two posture facts themselves stay ungated.

**Defaults about a child or relative.** A gated default on a fact keyed on a
listed child or relative is published once for each one, by the per-subject rule
that reads it. Its symbol and `resolved_input.fact_id` are that person's exact
fact, so it is a finding about them. A return that lists nobody publishes none.
The per-child tests run once for each child on the list and read the answer, so
a default can stand in where nothing was recorded. `when_recorded` reads only
answers about the same person.

**Assumptions agree with each other.** When one fact follows from another, its
default follows too: a child who did not live with the filer is not assumed to
have lived with them in the United States. When a recorded answer makes the
ordinary case doubtful, the default is withheld and the question is asked.

### Layered rules

A `layered` block (`rule-artifact.v1` `$defs/layered`) is the one primitive
for a shortcut, its children, and an optional standing default. It excludes
`value`, `selection` and `aggregation`. Its fields:

- `node`: the categorical or boolean fact type whose explicit answer is the shortcut,
  with the node's `qualifies` and `fails` values, and a plain-language
  `description`.
- `children`: possibly empty. Each child is either a `fact_type` (an
  explicit answer) or a `symbol` (a helper rule's result; this carries
  aggregates, rosters, joins such as an inclusion-to-borrowing link, and
  numeric proofs). Each child lists its `qualifies` values and `fails`
  values; any other value, such as `cannot-tell`, is *unresolved*. A symbol
  child counts as explicit only if its own finding records nothing
  `assumed`.
- `asks_first`, optional on a symbol child: the fact type its rule reads, such as
  a birth date. While that fact is not on record, the page asks for it in place of
  the node's question. The node's question is asked only when the fact is on record
  and does not settle the node.
- `combine`, from a closed set: `all`, `any_proves` or `same`.
- `standing_default` (optional): `{posture, scope, value}`.
- Plain-language `description`, per node and per child, and
  `left_with_person`.

A layered rule may be per-subject. Both runners demand the node, then each
child in declared order, then the posture (`layered_symbols` in
`rule_ast/symbols.py`). `requires` must not name those symbols: the layered
block treats them as optional. Resolution lives in
`packages/derivation/runner_parts/layered.py` and is called from the shared
per-rule step (`runner_parts/attempt.py`).

Let G be the children evaluated on explicit answers only:

- **`all`:** G *fails* if any child fails. It *qualifies* if every child qualifies. It is *unresolved* if a child is unresolved and none fails. Otherwise, including with no children, it is *undetermined*.
- **`any_proves`:** G qualifies if any child qualifies. Otherwise it is undetermined, even when every child is explicit and none proves.
- **`same`:** exactly one child, whose value is the node's value. G is undetermined while that child is absent.

Resolution is the same on both runners, in the shared per-rule step. S is the explicit shortcut answer:

| S | G | Posture for scope | Result |
| :--- | :--- | :--- | :--- |
| answered | undetermined, unresolved, or equal to S | any | S, level `shortcut`; explicit children recorded as `said` |
| answered | qualifies or fails, and not S | any | blocked `LAYER_CONFLICT`, naming S's finding and the deciding children |
| absent | qualifies or fails | any | G, level `granular`; the children it read are `said` |
| absent | unresolved | any | blocked `DEPENDENCY_INVALID`, naming the unresolved child; an explicit answer is never replaced by a default. When open families are all that block the children, blocked `SOURCE_SET_UNCLOSED`, naming those families |
| absent | undetermined | on, and `standing_default` declared | `all`: absent children take their first `qualifies` value (`assumed`) and the node qualifies. `same`: the child is assumed at `standing_default.value`. `any_proves` or no children: `standing_default.value`, with no child assumed. Level `granular` if any child is explicit, otherwise `standing_default`. Pins the posture finding |
| absent | undetermined | off, or no `standing_default` | blocked `DEPENDENCY_ABSENT`, naming the node and the absent children |

An input path that follows the supersession preview never writes the conflict row: it asks the person to confirm first. The row stays as the honest result for any record that holds both answers anyway, such as an earlier record, an import, or a path that skips the preview. The conflict row applies to every combiner, including `any_proves`. An explicit answer is never silently ignored, so a shortcut "no" against a proof from another topic is `LAYER_CONFLICT`.

"Posture for scope" follows the precedence above. For `all` and `any_proves`, validation requires `standing_default.value` to be the node's `qualifies` value.

`all` needs one qualifying and one failing node value;
`any_proves` needs one qualifying value. `same` needs exactly one child,
whose qualifying and failing values sit on the same sides as the node's.
One layered producer may publish a given node.

A child that is a proof, such as a `*-current-yes` rule, says nothing when the
other topic's answer is "no", because its zero also means silence. Where that
"no" makes the ordinary case doubtful, content adds a helper that reads it, and
the default is withheld: the node blocks and its own question is asked. The
excluded-income facts and the credit topics do this for Form 2555, Form 4563
and excluded Puerto Rico income.

A fact that several topics need is recorded once, under an area of its own
(`income-exclusions`), and every topic reads its one layered result. Because a
node has one producer, it also has one standing default and one posture scope,
so two topics cannot assume different things about it. Two questions share a
fact only when one answer is always right for both. Otherwise they stay
separate facts, linked by a proof or a contradiction.

A boolean value matches only a boolean: `true` is never the integer 1. A
helper that can prove only one side of a node, such as "a statement is
recorded", is inapplicable when it proves nothing, so the child is absent
and a default may supply it. The page then asks the node's question alone.

A helper that depended on a standing assumption, even through intervening
input pins, is not explicit evidence. A helper that only tests a guarded
fact is allowed; a helper that republishes a guarded fact unchanged is
refused as a child that would be assumed. A numeric symbol child cannot be
assumed under `all`, so a rule that uses numeric proofs with a standing
default uses `any_proves`. Entity-keyed answers join only on shared
identity. Disagreeing or unjoinable rows block rather than authorize a
default, unless an explicit shortcut or deciding sibling already settles
the node. A helper keyed only by year supplies a return-wide result.

### Provenance

One `resolution` shape:
`{node, level, items: [{source, provenance: said|derived|assumed|unresolved|missing, finding_id?}], posture?: {posture, scope, finding_id}, conflict?: {shortcut, children}, closure_basis?: [...]}`,
with `items` sorted by `source`.

- A published layered result carries it on `derived-finding.v1`.
- A blocked one carries it on its disposition in `derivation-record.v1`, so
  `npe-walk.v1` and the projector read what the run recorded and
  re-evaluate nothing.
- The posture pin is an ordinary `input` pin, so it is a displacement edge. Its
  origin is `assertion` for a posture the person set and `declared_default` for
  one they never set.
- `LAYER_CONFLICT` is a block code in the derivation record and the npe
  walk.
- A gated declared default carries `resolution` with level
  `standing_default` and the posture that enabled it.
- A result that treated a family as complete under the source-completeness
  posture records `closure_basis` (below). `resolution` may be only
  `{closure_basis}`, or carry it beside a layered resolution.

### Tier guard

Package validation (`validation/passes_layered.py`) refuses a standing
default on:

- a numeric fact;
- `tax.us.2025.filing-status`;
- a fact with no ordinary answer (`NO_ORDINARY_ANSWER_FACT_TYPES`): ages,
  and whether a relative earned too much or was supported;
- any elective fact (`nature: elective`).

Under `all` and `same`, a child that would be assumed is refused if
answering it answers one of those facts, including through a helper that
republishes the fact. Tier 3 questions get no layered default. The rationale report
also gives no default to marital-status facts (`eic.married-taxpayer`,
`eic.separated-spouse`, `hoh.tests-met`,
`qss.tests-met`, `mfs-lived-apart-all-year`); validation does not refuse
those, and content must not default them.

A posture's value schema must be the closed object shape above and nothing
else. Only titles, descriptions and `uniqueItems` on `overrides` may be
added.

### Source completeness under posture

Source completeness lives in closure admission
(`packages/derivation/source_authority.py` `posture_closure_admissions`).
It covers all 48 mapped families, the lists of children and relatives
included. While the posture is on for a family and no explicit closure
answer is current on any mapping covering it, the family is admitted as
closed. Members do not matter: `require_closed` and `count` ask a
non-empty family the same question `collect` asks an empty one. An
explicit answer keeps its own semantics, grouped mappings included, and is
never a conflict. `refused_families` still drops a family after admission.

The admission's `closure_finding_id` is the posture finding, so
`runner_parts/pins.py` pins it. The admission also records the horizon it
saw, or none if the family has no horizon, and the result's `resolution`
records that `closure_basis` `{family, family_version, horizon_id?,
closure_fact_type, closure_horizon_key?}`. Only an empty family's result
counts as assumed evidence for layered rules. A non-empty result rests on
recorded documents.

### Rule `basis`

A rule may still declare `basis` in four groups — `said`, `derived`,
`assumed`, `left_with_person` — that the page shows beside the pins. A
rule that can publish `plain-case-supported` must have non-empty `assumed`
and `left_with_person` (`package_validation._basis_issues`), or share its
subject with a layered rule that states both on its node. The student loan
and mortgage rules declare no `basis`; their layered declarations and content
wording cover them.

Elective facts (`nature: "elective"`) are never chosen by computation.

### Supersession preview

When a new answer would contradict an explicit answer already on record at
another level of the same layered node, recording asks for confirmation
first. `packages/derivation/supersession.py`
`preview_supersession(record, adopted, submission)` takes the current
act-log acts (`record`, not a projected `FindingState`), the adopted
package (`AdoptedPackage`: package, resolved members and schemas) and the
acts a recorder staged but has not committed (`submission`). It runs the
ordinary forward runner on the record and on the record with the
submission appended. These are hypothetical runs, never published. A
contradiction that reaches a layered rule through helper symbols is found
exactly as the run would find it.

The preview selects each `LAYER_CONFLICT` in the later run that is new or
changed against the earlier run and whose `resolution` traces, through
pins, to a proposed answer. A conflict that already stood before, and does
not involve the submission, is left alone. After selecting findings to
supersede, the preview re-runs with those retractions applied until no new
conflict appears: an inner conflict can hide the one above it.

The preview follows the opposite side of each selected conflict through
pins down to asserted findings (origin `assertion`), deduplicated:

- A child contradicting a shortcut supersedes the shortcut.
- A shortcut contradicting children supersedes only the deciding children.
- A proposed answer contradicting a proof supersedes the asserted answers
  the proof was derived from.
- The filing status is superseded only when nothing else lies on that side. It
  is the context for the other answers, and correcting one of them should leave
  it alone even where it affects the result.
- When the opposite side reaches no single retractable answer, the preview
  marks the conflict `not_retractable` and names the evidence: a statement
  amount, a roster member, an aggregate of several members, a derived
  finding with no asserted input, a submission that contradicts itself
  (`submitted_answer`), or a finding the kernel would refuse to retract
  (`retraction_refused`). The guard then refuses the submission with that
  evidence named. It never guesses which member to remove.

The result is plain JSON, `supersession-preview.v1`, with the workspace
revision, the proposed answers, each finding to be superseded (id, fact
type, subject keys, value, the layered rule involved, and the adopted
`input-question` sentence, or null when none asks the fact), and any
`not_retractable` conflicts. The preview is a response, never held in the
workspace, and computes no tax value of its own. A standing default is
never in a preview. Postures are never superseded this way.

`packages/tax/answer_supersession.py` wraps recorders. A submission with a
non-empty preview is refused with `SupersessionRequired` carrying the
preview, unless the caller confirms with `revision=` equal to the
preview's revision and `supersede=` equal to exactly the preview's finding
ids. On confirmation, the recorder stages the submission, then one
retraction (`act-finding-retracted.v1`) per superseded finding that
belongs to a different fact, and commits answers and retractions together
in one `ActLog.append_batch`. A superseded finding of the same fact is
displaced by the new answer as an ordinary correction. Topic recorders
that write a layered node's facts go through this guard; the generic
`record_answers_durably` covers plain input-question answers.

The same preview says what each offered answer would replace *before* the
person answers. `previews_by_answer` runs a recorder once per answer and stops
it where it would commit, so the notice follows the real save and writes
nothing. `question_previews` does this for any fact type that lists its
answers. An amount or a date lists none, so only its save can say. The notice
never replaces the guard, which still runs at save.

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
- `link_count` counts the current rows that belong to the subject. A rule that
  declares `joined` counts that one type. Without `joined` it may count several
  types, each naming the subject's entities, more than those, or a part of
  them. A counted row missing an identity key that every
  version of its type declares blocks every subject.
- A return-level selection path that reads per-subject results lists them in
  `reads_subject_results` and refuses unless each subject has exactly one
  result. A `source_nonempty` selection path waits only on its `ref` names.
  With no entry, the default rests on what is assumed in its place, such as a
  box left blank. A path that only looks for an entry says
  `assumes_nothing_when_empty`, and then nothing is assumed.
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
- **Layered rules** wait until every producer in the transitive cone of
  their symbol children has settled, then resolve as above.
- A rule that reads another rule's result only through a
  `conditional_dependency_set` does not list it in `requires`. Both runners
  hold such a rule back while a member it would block on may still arrive, so
  the outcome does not depend on the order of package members. A per-subject
  rule reads a conditional member about its own subject, or a rule's result for
  the whole return. A recorded answer without the subject's keys is not bound.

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
- **Block rather than default, unless the default is visible.** A blocked
  line costs the person a question; a silent default costs them an unseen
  wrong number. Standing defaults apply only while a posture is on, pin that
  posture, and appear in `resolution` and `assumptionTree`.
- **Preview by re-running.** The supersession preview uses the same runner
  the live path uses, so it cannot drift from what a confirmed save would
  compute.
- **Open question:** what several statuses for one borrowing do to student-loan
  interest (archived ADR 0076 Part 3) is undecided.
