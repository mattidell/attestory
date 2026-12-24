# Design Invariants

These are the product and engineering commitments the system keeps. They are
plain-English, editable, and short on purpose. When one changes, edit it here;
git history is the change log. Terms are defined in `docs/glossary.md`; how
each subsystem keeps these today is in `docs/specs/`.

The old governance set (Constitution, Ontology, Principles, Engineering
Constraints, Commentary) is archived under `docs/archive/governance/` as
non-binding history. Nothing here inherits its article numbers or legal
register.

**Active invariants** hold in the code today and a change that breaks one is a
defect. **Future boundaries** describe surfaces the product does not have yet
(extraction, grants, context assembly, filing); they say what those surfaces
must respect when they are built.

## Active invariants

### 1. The record remains faithful, even when understanding is incomplete

The workspace may be missing anything; it may misstate nothing. A run can stop
anywhere and leave the workspace incomplete, with valid recorded transitions
and faithfully represented state. An interrupted write
leaves a valid shorter log, never a repaired one. A blocked line says what is
missing rather than showing a guess. Nothing the workspace holds is hidden from
its owner behind a flow or a mode.

*Changing (owner, 2026-12-24).* A blocked line will also say what still follows
from what is on record. An ordinary assumption that is on the record is not a
guess (invariant 9).

### 2. Facts belong to acts, not documents

A fact's identity comes from its fact type's identity keys (this taxpayer, this
year, this payer, this statement reference), never from a file. A document is
evidence for answers; it does not own them. Uploading, replacing, or removing a
document changes what supports an answer, not the answer's existence. Every
change to the workspace is an act with an actor, recorded in order. An amount
is captured once, on the thing it describes (a sale, a statement); any second
representation is derived from it in the run, never stored beside it.

### 3. History only accumulates; currency is computed

Acts and findings are never edited or deleted. A correction is a new finding
that displaces the old one; a retraction ends a finding's current standing
without inventing a replacement. What is "current" is recomputed from the
record every time, never stored as a flag. Displacement spreads along exactly
two edges — a derived result depends on the findings it pinned, and a fact
depends on the entities that individuate it — and nothing else.

### 4. Delete and rerun: computation is reproducible

All derived results can be deleted and rebuilt from the act log and the adopted
package, and the same results come back byte for byte (ids are content
hashes of canonical payloads). Rules are pure functions of their declared
inputs: no clock, randomness, network, or ambient state. Computation only adds
complete derived findings; it never edits user answers or keeps totals in
lockstep.

### 5. Obtuse is permitted; hidden is not

All tax meaning lives in declared, versioned JSON content — rules, parameters,
families, mappings, attachments, form fields, questions, explanations — not in
Python. Content may be complicated; it may not be secret. The engine executes
what content declares and contributes no tax meaning of its own, so a second
conforming runner yields the same findings. A user, or the user's own LLM, can
read the exact rules that ran. Known exception: Python in `packages/tax/`
still decides some admission (statement-class boundaries, coordinators); see
`docs/specs/rule-language-and-execution.md`. Stage 6 shrinks it.

### 6. The schema, not the reader, says what a thing is

Everything the workspace holds names its JSON Schema version and is validated
strictly. There are no tolerant readers and no repairing parsers; malformed
input is rejected, not fixed. A new kind of thing gets a schema before any
instance exists. Published versions do not change in place.
(Pre-1.0 exception. Until 1.0, edit pre-1.0 `v1` schemas in place
without a `v2` file or version dispatch. Keep changes additive (optional
properties, enum values or `$defs`) unless the PR explains why. Replace
only the edited file's line in `published.json` with its new
`shasum -a 256` digest. Never delete entries.
Publish new schemas with `write_manifest`. Edit content citizens in place
with the same `(id, version)` and run `python3 tools/republish_core.py` to
refresh dependent checksums. Strict additive immutability returns at 1.0.)

### 7. Every derived value pins what it stood on

A derived finding records the exact findings, rules, parameters, and package
adoption that produced it. Derivation reads only current findings and adopted
content — never an unasserted value, a run request, or a process record. When a
pinned input is displaced, the result is displaced with it, never rewritten.
Every run, including a failed or interrupted one, leaves a record, and a run
may start only against an adopted package.

### 8. Every value carries its explanation

From any number on the page a reader can walk to the rule, inputs, parameters,
and acts behind it, using what the run recorded — never a re-evaluation or a
plausible story. A line that did not publish has its own walkable reason
(blocked, inapplicable, not reached). No explanation ends at "the software
calculated it."

### 9. Standing assumptions are visible and pinned, never silent defaults

*Changing (owner, 2026-12-24).* The product may make any ordinary assumption
that is on the record and can be found, reversed or clarified. Assumptions will
work without being turned on, and will cover facts about people where there is
an ordinary answer. See `docs/domain/logic-of-findings.md`. The text below
describes the code until that is built (`docs/plans/logic-paper-test.md`).

Answers fall into three tiers.

- **Required.** Some answers have no sensible default (amounts, filing status,
  dependents, a person's identity). A line that needs one blocks honestly.
- **Standing assumptions.** Some conditions ordinarily hold when a form is
  entered (the interest was not paid to a relative; no rare adjustment
  applies). The system may proceed on them, but only while the person's
  *posture* allows it. There are two postures, *ordinary defaults* and *source
  completeness*. Each is an ordinary recorded fact, off until the person turns
  it on, for the whole return or for one topic or document family.
- **Open judgment.** Elections and grey choices are never picked by
  computation. The system surfaces the factors and the stakes, and an act by
  the person closes the path.

A result that used an assumption pins the posture that allowed it, records
what was assumed, and shows it in the assumption tree. Turning the posture off
displaces it. A declared default is held to the same rule. An explicit answer
always beats an assumption. When a direct answer and a more detailed one
contradict each other, the line shows a conflict and waits, and saving an
answer that would cause one asks the person first.

*Layered rules* declare which conditions may be assumed, in content. A *tier
guard* in package validation refuses a standing default on an amount, filing
status, a fact about one child or relative, an identity attribute, or an
election. Its few exemptions are listed by exact id in
`docs/specs/rule-language-and-execution.md`. No default operates invisibly.

### 10. Standing, reproducibility, and correctness are three different things

*Standing* is what the workspace treats as current and why. *Reproducibility*
is that the same inputs and rules give the same outputs. *Substantive
correctness* is whether an answer describes real life and applies tax law
properly. The workspace can faithfully hold a mistaken answer. Summaries and
explanations must keep material qualifications and must never present an
assertion as verified, an adoption as endorsement, or reproducibility as proof
of correctness.

### 11. Insight, not professional guidance

The system explains rules and interactions, maps stated circumstances onto
statutory conditions, does deterministic math, surfaces responsibilities the
person may not know they carry, and isolates grey areas with their dollar
stakes. It does not adjudicate contested facts, weigh facts to recommend a
classification or option, imply IRS acceptance or defensibility, or claim
preparer or legal standing. Calling a recommendation a "proposal" or requiring
user confirmation does not change its character. Six interactions need care in wording and UX:

1. *Reading a document* — a transcription is not a tax treatment.
2. *Explaining a calculation* — a subtotal or selected inputs is not complete
   reportable income.
3. *Working through a classification* — explaining the standard and what is
   unresolved is not recommending a classification.
4. *Comparing alternatives* — conditional modeled consequences with visible
   scope, never a preselected or recommended option.
5. *Asking for assurance* — an account of support and open issues, never a
   prediction of IRS acceptance.
6. *Carrying a question to a professional* — a faithful handoff that keeps
   source references and separates what the person said, what the system
   suggested, and what was derived, under the data boundary.

This boundary is a product commitment, not a legal safe harbor. Any external
release needs counsel review of the actual interactions per jurisdiction.

### 12. Real data stays quarantined

Real personal values, documents, workspace locations, and anything derived
from or describing them never enter the repository, a branch, a fixture, a
log, a review, or a chat. The live workspace lives outside every worktree and
is reached by a runtime capability, not a committed path. Everything in the
repo is synthetic — constructed, never derived from a real record — and labeled
`demo.*`. Uncertainty about whether something may cross is a refusal. If a bug
reproduces only on real data, the synthetic tooling is what is broken.

### 13. Standalone and deterministic

The product works with no LLM in the loop. Python on standard CPython, JSON
Schema, and JSON content are the single readable source of truth; any compiled
acceleration must leave plain CPython execution intact and authoritative.

## Future boundaries

These surfaces do not exist yet. When they are built they must keep to these.

### 14. Proposals are shown before they stand

Anything a nondeterministic process produces (document extraction, a
suggestion) becomes an answer only when the person asserts it, having been
shown it exactly as it will stand; the act keeps what was presented and what
was asserted (`finding.v2` already carries this `capture`). Proceeding is not
acceptance, and there is no load-bearing pending queue.

### 15. Reading the user's data needs a specific grant; context is inspectable

Holding data is not permission to consult it. A process that reads the user's
situation does so under a grant specific to material and purpose, visible,
revocable, and on the record, and the record names what it read. What is
operative for a task is a selection the person can inspect and change; the
system may propose context but its relevance judgment never silently becomes
the record.

### 16. Filing events are separate events

Preparation, authorization, transmission, and acknowledgment are distinct
events and none is inferred from another. A rendered return is not a filed
return. Filing pins the exact representation the person saw and signed;
transmission may not introduce values absent from it; an amendment supersedes
and erases nothing. The system does not claim preparation records are legally
weightless — they may matter in an examination, and product privacy is not
legal privilege.
