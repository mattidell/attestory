# Glossary

The load-bearing terms, defined as the code uses them. Paths point at where
each term lives. The invariants these terms serve are in
`docs/design-invariants.md`; subsystem behavior is in `docs/specs/`.

**Workspace.** Everything the system authoritatively holds about one
taxpayer's affairs: an append-only act log (`acts.jsonl`, `packages/kernel/act_log.py`)
plus the derivation record stream (`derivation_records.jsonl`,
`packages/derivation/records.py`). Every other view — current state, pages,
caches — is rebuilt from those two files. A live workspace sits outside every
repository worktree; committed workspaces are synthetic fixtures.

**Act.** One authoritative event in the act log: an `act.v1` envelope naming
its `kind`, actor, the revision it committed against, and a payload validated
against the kind's own schema. Acts are the only way the workspace changes.
Kernel kinds include `evidence-submitted`, `assertion`, `entity-introduced`,
`entity-superseded`, `bundle-adoption`, `horizon-genesis`,
`member-transition`, `family-handover`, `contribution`, `migration-adoption`,
and `finding-retracted` (`packages/kernel/findings.py`, `KERNEL_ACT_KINDS`);
derivation adds `derived-publication`, `package-adoption`,
`surface-adoption`, and the calculation-authorization kinds.

**Revision.** A position in the act sequence: revision *N* is the state after
the first *N* acts. It is computed from the log, never stored beside it.

**Citizen.** Anything the workspace or a package holds as a thing in its own
right — act, finding, entity, evidence, fact type, rule, package, record. Every
citizen names its schema version (`"schema": "finding.v2"`), and the schema
under `packages/schemas/` is the only authority on its shape
(`packages/kernel/schema_registry.py`).

**Fact type / fact / finding.** Three things ordinary language calls "a fact".
A *fact type* (`fact-type.v3`) declares a kind of question: its id, its
`identity_keys` (entity or literal keys), its `value_schema`, whether it is
`determinable` or `elective`, and its supersession policy (`free`, `locked`,
or `closed-on-attestation`). A *fact* is one such question for this
workspace — a fact type plus concrete identity-key values — and exists whether
or not it is answered; with no current finding it is *open*. A *finding*
(`finding.v2`) is one immutable answer to a fact, with a `basis` of
`documentary`, `attested`, or `elective`, optional evidence ids, and optional
`capture` of what was presented versus asserted. A *derived finding*
(`derived-finding.vN`; v1, v2 and v3 are in use) is a machine answer: it publishes a rule `symbol`
rather than answering a `fact_id`, and carries pins instead of a human basis.

**Entity.** A thing facts are keyed on — a payer, an account, a person, a
horizon (`entity.v1`). Superseding an entity displaces every fact keyed on it
(the *individuation* edge).

**Horizon.** A recorded membership state of one source family within one scope
(`family-horizon.v1`, `packages/kernel/horizons.py`). Horizons form an explicit
chain: one genesis, then successors via `member-transition` and, across family
versions, `family-handover`. Closure answers ("there are no more 1099-INTs")
are keyed on the horizon current when they were given, so adding or removing a
member starts a new horizon and displaces stale closure answers.

**Pin.** An exact `{role, id, version}` reference from one citizen to another.
A derived finding's pins are its full lineage: `input` and `choice` findings,
`computation` rule, `parameter`, `operation-semantics`, `adoption`,
`governance`, and so on (roles are fixed by `role-canon.v1`). Only `input` and
`choice` pins are displacement edges; the rest are provenance. A pin to
something mutable pins nothing, which is why published versions are
immutable.

**Currency.** Which findings, evidence, and adoptions are current right now.
Computed fresh from the act log by `compute_currency`
(`packages/kernel/currency.py`): start from displacement roots (a correcting
finding, a retraction, a member withdrawal, a superseded entity, an adopted
migration) and walk only the two declared edges, derivation and
individuation. Never a stored flag. Every reader uses this one projection.

**Adoption.** The act by which the user takes up machinery as a whole. A
`package-adoption` pins an exact package and release by checksum
(`act-package-adoption.v1`); `bundle-adoption` takes up fact types;
`migration-adoption` takes up a migration; `surface-adoption` takes up the UI
program bytes. Every derived finding traces through its run to an adoption.
Adoption is not an endorsement of correctness.

**Package.** A closed manifest of exact member pins (`artifact-package.vN`,
content under `packages/content/tax/2025/`): rules, parameters, families,
mappings, attachments, form fields, questions, explanations, citations. Only
members of the adopted package execute or render; co-located files are inert.
The production resolver (`packages/derivation/production_resolver.py`)
verifies release and package bytes and refuses rather than guess.

**Rule artifact.** One declared unit of derivation logic (`rule-artifact.vN`):
`requires`, an optional `when` guard, a `value` expression over a closed,
schema-enumerated operation vocabulary, exactly one `publishes` symbol, a
`role`, and optionally `basis` and citations. Evaluated by
`packages/derivation/evaluator.py` (the code is in `evaluation/`, over the
parsed nodes of `rule_ast/`); scheduled to a fixpoint by
`packages/derivation/runner.py` (steps in `runner_parts/`).

**Publication.** A derived finding entering the record through a
`derived-publication` act, attributed to the user through the adoption pin,
never an `assertion`. Each run also records one *disposition* per rule —
`published`, `inapplicable` (false guard or unselected producer), or `blocked`
with a code such as `DEPENDENCY_ABSENT` or `DEPENDENCY_INVALID` and the
missing names.

**Attachment.** A schedule or form attached to the return (Schedule B,
Schedule D, Form 8949), declared by an `attachment-rule.vN` citizen with a
requirement, itemizations, and completeness checks. It has three outcomes:
not required (`inapplicable`), required and incomplete (`blocked`, naming
what is missing), required and complete (`published`). A tie-out mismatch
fails the attachment alone.

**Basis.** Two meanings; context disambiguates. On a *finding*, `basis` is how
the answer stands: `documentary`, `attested`, or `elective`. On a *rule*,
`basis` is four groups of plain sentences — `said` (what the person told us),
`derived` (what was computed), `assumed` (what the rule takes as true without
asking), `left_with_person` (what the person remains responsible for) — shown
beside the pins. It is optional prose about a rule. What a particular run
assumed is recorded in the result's `resolution`, not here, and most topics now
explain themselves from that. A rule that can publish `plain-case-supported`
must state `assumed` and `left_with_person`, or share its subject with a
layered rule that states both.

**Standing assumption.** A condition that ordinarily holds when a form is
entered and on which a result proceeds without asking — declared in content,
allowed by a posture, recorded as `assumed`, and shown in the assumption tree.
It comes from a *standing default*, or from a *posture* that treats a document
family as complete.

**Posture.** One of two workspace settings, each an ordinary year-keyed fact
with a `default` and per-scope `overrides`. *Ordinary defaults* allows
standing defaults, by topic. *Source completeness* treats a document family
with no closure answer as complete, by family. A posture the person
never set is on.
Changing one is a correction of that fact, so every result that pinned it is
displaced (`packages/tax/posture_recording.py`).

**Layered rule.** A rule with a `layered` block in place of a `value`. It
resolves one question (its *node*) from the person's direct answer, from more
detailed *children*, or from a standing default, in a fixed order both runners
share (`packages/derivation/runner_parts/layered.py`). Its `combine` says how
the children decide: `all`, `any_proves` or `same`.

**Shortcut.** A person's direct answer to a layered rule's node, given without
answering its children.

**Zoom-in.** Answering a node's children instead of the node, all of them or
only some. The page calls nothing by this name; the recorded level is
`granular`.

**Standing default.** The value a layered rule's node, or a posture-gated input
binding, takes when no explicit answer supplies it and its scope's posture is
on. On a layered rule it is `standing_default: {posture, scope, value}`; on a
binding it is `optional_default` with a `posture_scope`.

**`LAYER_CONFLICT`.** The block code for a node whose shortcut and children
contradict each other. The disposition names both sides, and nothing is
published until one is withdrawn or corrected.

**Assumption tree.** `assumptionTree` on the presentation model: what each
layered result, declared default and assumed-complete family rested on, built
only from what the run recorded.

**Supersession preview.** What saving an answer would displace when it
contradicts an explicit answer at another level: the earlier answers, their
questions, and any evidence that cannot simply be withdrawn
(`supersession-preview.v1`). The recorder saves only after the person confirms
exactly that list.

**Standing.** Whether the workspace treats a finding as current and why. Not
the same as reproducibility (same inputs give same outputs) or correctness
(the answer is true and the law was applied properly).

**Source family and closure.** A *source family* (`source-family.v1`) declares
a set of statements whose members sum to a subtotal (all 1099-INT box 1
amounts). *Closure* is the person's answer that the set is complete, mapped by
a `source-closure-mapping` and keyed on the current horizon. An empty family
with no closure answer is treated as complete, on the record, unless the person
turned source completeness off. Then it blocks.

**Derivation record.** The paired `started` / closing record of one run, in
its own stream outside the act log, listing what published, what was
inapplicable, what blocked and why, and why the run stopped. Records explain
runs; derivation never reads them.
