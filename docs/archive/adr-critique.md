# ADR Critique and Disposition (Stage 1c, 2026-12-05)

Non-binding record of how the archived ADRs (`docs/archive/adr/`) were carried
into the living documents. Each accepted decision got a one-line critique and
one disposition:

- **keep → spec** — the decision survives critique and is stated, in current
  terms, in the named spec under `docs/specs/` (or the invariants/glossary).
- **rewrite → target** — the core idea survives but the ADR's form does not
  (too narrow, version-bound, over-claimed, or tangled with process); the
  target states the reduced version.
- **retire** — the decision is not carried forward. Its reason is given.

This file lives in the archive, not in `docs/specs/`, because it is a one-time
judgment about history, not a statement of current behavior. Keeping it out of
the specs avoids a second home for any rule. The specs are authoritative; this
table only explains where things went.

Spec short names: **DB** data-boundary-and-trust, **AL** act-log-and-currency,
**SP** schemas-and-packages, **RL** rule-language-and-execution, **PE**
presentation-and-explanations, **WA** workspace-authorization, **INV**
`docs/design-invariants.md`, **DOM** `docs/domain/` notes.

Version numbers in decisions (core v86, `rule-artifact.v15`, `artifact-package.v40`,
and so on) are dropped everywhere: Stage 2A squashes every schema family and the
2025 package to `v1`, so a decision whose only content is "from version N" is
restated as unconditional current behavior or retired.

## Accepted ADRs

| ADR | Title | Decision (one line) | Disposition | Critique |
| --- | --- | --- | --- | --- |
| 0001 | Governance set v0.1 ratified | The five governance documents are the sole contract authority. | retire | Replaced by editable invariants and glossary; a ratified legal-register corpus nobody but one seat could read was the drag Stage 1 removes. |
| 0002 | Append-only JSONL act log | One `acts.jsonl` per workspace; partial tail detected, never repaired; everything else is a projection. | keep → AL | Simple, testable, and the foundation of delete-and-rerun. |
| 0003 | JSON Schema citizens, opaque ids | Citizens are JSON Schema 2020-12 files; strict validation; opaque ids. | keep → SP | Load-bearing. Immutability is relaxed once for the pre-1.0 squash, then strict again. |
| 0006 | Rule-artifact language | Guarded single-publication rules; closed op vocabulary; schema is runtime authority; parameters separate; closed packages; unique output owner; typed blocking. | keep → RL | The core engine contract. "No operative defaults" (D8) is rewritten as "no *invisible* defaults" per plan §2 decision 4. |
| 0007 | Derived publication act kind | Derived findings enter via `derived-publication`, attributed through the adoption pin, with role-bearing pins and content-addressed ids. | keep → AL | Keep. The `governance` pin role (D3–D4) pins documents that are now archived; vestigial — see open questions. |
| 0008 | Derivation record placement | Paired `started`/closing run records in their own stream; structured; distinguish inapplicable from never reached. | keep → AL | Cheap and it is what makes "why did this not compute" answerable. |
| 0009 | Derived-finding shape | Machine findings are a separate citizen; authority lives in the attribution chain, not the payload. | keep → AL | Shape is sound; the long doctrinal framing (recorded instrument) is dropped. |
| 0010 | Derived-finding projection and currency | Currency composes over the kernel; `input`/`choice` pins are the only derivation edges; derived findings are targets, never roots. | keep → AL | Clean layering; the reason currency stays two-edge. |
| 0011 | Tax fact identity and source closure | Identity keys define facts; an empty source set is never silently zero — closure is declared. | keep → RL | "Zero is never assumed" is one of the most valuable product rules. |
| 0012 | Form-field citizens, rendered dispositions | Form fields are citizens; one disposition kind per rendered state, no state-in-value. | keep → PE | Prevents "0" meaning blocked. |
| 0014 | Adopted source-closure mapping | Closure mappings are adopted, immutable package content. | keep → RL | Needed so a closure answer's meaning is pinned. |
| 0015 | 1099-INT statement-instance identity | Statements keyed by payer + tax year + payer reference; template for all statement families. | keep → RL | Generic and reused across every statement family. |
| 0016 | Source-family claim and composition | A family's subtotal authorizes only its own claim; per-box closure is independent. | keep → RL | Prevents one closure answer from vouching for unrelated lines. |
| 0017 | Recorded family horizons | Membership horizons are recorded entities; closure keyed on a stale horizon is displaced. | keep → AL | The mechanism that makes "no more 1099s" go stale when a 1099 arrives. |
| 0020 | Non-publication explanation walking | Every rule gets a disposition row; the walker projects the ledger, never re-evaluates. | keep → PE | Core of "every value carries its explanation", including blocked ones. |
| 0023 | Member assertion vs transition | Family membership changes only through `member-transition` acts. | keep → AL | Keeps horizons honest. |
| 0024 | Conditional structures | Guards and `choose`; false guard is `inapplicable`, not zero. | keep → RL | Generic, small, used everywhere. |
| 0025 | Expression extensions | Declared optional defaults and categorical comparison. | rewrite → RL | Keep categorical comparison. Optional defaults survive only as declared, visible defaults on optional inputs — they must not become a back door for standing assumptions (Stage 2B design). |
| 0026 | Line 2b interest composition | Coextensive declared interest composition; named deferrals. | rewrite → DOM | Tax specifics belong in content and the interest domain note, not a contract. |
| 0027 | Adopted-content manifests | The package is the only adoption unit; closed typed graph; exclusive execution; co-located files inert. | keep → SP | Load-bearing for "only adopted content runs". |
| 0028 | Package fact surface and composition obligation | Packages declare their fact surface; composing a symbol triggers a declared composition obligation. | rewrite → SP | Keep "a package declares the fact types it reads"; the composition-obligation trigger is heavy machinery whose cost should be re-checked at Stage 2A. |
| 0029 | Citation resolution contract | Citations are versioned package members, exact pins, explanatory only. | keep → PE | Cheap and prevents decorative citations from changing behavior. |
| 0031 | Real-data residency boundary | Live workspace outside every repo; fail-closed classification; commit and push envelope gates; no committed locator. | rewrite → DB | The rule is absolute and kept. The ADR over-claims enforcement ("total classification of every crossing artifact"); the shipped gate is a marker scan plus hooks. The spec states what is actually enforced and what is discipline. |
| 0032 | Contribution boundary | Contribution is its own event; runs consume current facts, never request values; contribution pin is provenance only. | keep → AL | "Runs consume facts, not inputs" is essential; the marshal-only `RunContext` is the structural half. |
| 0033 | Production package resolver | Adoption pins a verified release; bytes verified before an exclusive graph resolves; typed refusals. | keep → SP | Right shape; the disposition-ledger and prerequisite labels are dropped. |
| 0035 | 1099-DIV and lines 3a/3b | Two per-box families, dividend universe, 1b ≤ 1a rejection. | rewrite → DOM | Tax specifics; the content is authoritative. Generic admission-locus rejection stays in RL. |
| 0036 | Schedule attachment ontology | Attachment citizen with three atomic outcomes; declared requirement; itemization tie-out. | keep → RL | Generic across schedules and visible on the page. |
| 0037 | Conditional multi-dependency non-publication | One walk names every absent member of a conditional dependency set. | keep → RL | Makes a blocked line name all of what is missing, not the first thing. |
| 0038 | QDCG worksheet and declared absence | Line 16 worksheet as rule content; capital-gain inputs bound to declared-absence facts; contradiction interlock. | rewrite → DOM | Tax specifics into the capital-gains note; the pattern (declared absence) is RL's closure rule. |
| 0041 | Correction-authority policy | Supersession policy is closed to `free`/`locked`/`closed-on-attestation`; state-gated, no actor concept. | keep → AL | Small closed vocabulary; good. |
| 0044 | Live-run trust domains | Four trust domains; permitted crossings; residuals named; guarded transport is publication integrity. | rewrite → DB | The domain table and honest residuals survive; the four-way vocabulary is reduced to what the code enforces. |
| 0045 | Agent-instruction consolidation | `AGENTS.md` is a router; process leaves the ADR corpus; seven process ADRs retired. | retire | Process; superseded by the Stage 1a workflow. |
| 0046 | Presentation surface contract | Zero-authority projection, honest blocking, fail-loud, blast containment, structural citation identity, accessibility baseline. | keep → PE | The page rules users see; all still enforced. |
| 0047 | Live viewing environment | Viewing is an activity in the live-data domain; four-class channel classification; diagnostics emit reason codes, never locators. | rewrite → DB | Keep: no locator in any diagnostic, refusals for residency backup/indexing, no false isolation claim. The 522-line channel taxonomy is not carried. |
| 0048 | Entry boundary | D1 browser entry vehicle (superseded by 0051); D2 contribution boundary. | retire | D1 superseded; D2 restates 0032. |
| 0049 | Surface artifact | UI bytes cross through a separate `surface-adoption`, digest-verified per file, never package members. | keep → SP | Keeps UI code out of the tax package graph; small. |
| 0050 | Capital gain distributions, line 7a | Exception-1 components, box-2a family, line 7a/9/16 partition. | rewrite → DOM | Tax specifics; content authoritative. |
| 0051 | Entry surface contract | Entry surfaces: contribution-only entry, fail-closed admission, redacted failure, no false isolation claim. | keep → DB | Honest scope; short. |
| 0052 | Covered LTCG, Schedule D line 8a | Anchor-keyed transaction family; nine-part completeness; selected-preferential-base pin contract. | rewrite → DOM | Tax specifics; "exactly one producer per symbol" is already RL (0006 D7). |
| 0053 | Covered LTCG attachment and producer substrate | `family_nonempty` attachment trigger; single rule with internal `choose`. | rewrite → RL | The categorical `family_nonempty` requirement trigger is live and generic (attachments bullet in RL); the single-producer `choose` part is already 0006 D7. |
| 0054 | Covered LTCG twin scalars | Two scalar sibling fact types for proceeds and basis. | retire | A workaround superseded by 0092 (capture once). Retired at Stage 2A; code enforces it on legacy stacks until removed. |
| 0055 | Attachment completeness by value | `check: "value"` completeness shape. | keep → RL | Closes a real false-complete gap; small. |
| 0056 | Attachment disposition visibility | Blocked/inapplicable attachments render; renderer-owned closed code allowlist. | keep → PE | Without it, blocked attachments vanish — a hidden state. |
| 0057 | Covered gain-or-loss families | Short- and long-term gain-or-loss families; non-double-count via exclusive adoption. | rewrite → DOM | Tax specifics. |
| 0058 | Signed Schedule D and line 21 | Signed Schedule D; §1211 cap; preferential base floor. | rewrite → DOM | Tax specifics. |
| 0059 | Prior-return capital-loss authority | Five 2024 line facts; two-path completeness on declared absence. | rewrite → DOM | Tax specifics; the "source tax year" identity key pattern is noted in RL. |
| 0060 | Capital loss carryover worksheet | Worksheet as rule content on path B. | rewrite → DOM | Tax specifics. |
| 0061 | Covered wash-sale authority | Wash-sale transaction fact type, twin/triple scalars, two-path completeness. | retire | Mechanism superseded by 0066 and scalars by 0092; the remaining tax content lives in the package. Retired at Stage 2A; code enforces it until removed. |
| 0062 | Form 8949 attachment arithmetic | 8949 as attachment; column (h) as rule; validation meanings. | rewrite → DOM | Tax specifics; its runner guard was replaced by 0066. |
| 0063 | Migration artifact as supersession root | An adopted migration retires named predecessors and instantiates successors; a fourth displacement root. | keep → AL | Needed at 1.0 for real schema change; tested by synthetic v1→v2 fixtures after Stage 2A. |
| 0064 | Arithmetic and categorical ops | `multiply`, `divide`, `collect_categorical_all_equal`. | keep → RL | Ordinary vocabulary growth. |
| 0065 | Schedule 1 Part II completeness | Mixed absent/present/structural-zero total; blocks on any "no". | rewrite → DOM | Tax specifics; the composition rule is 0016. |
| 0066 | Declarative structured validation | Structured-member constraints and explicit identity bindings replace hard-coded runner guards. | keep → RL | Moves tax meaning out of the runner — directly serves "obtuse is permitted; hidden is not". |
| 0067 | Canonical field-ref access | Per-item `field_ref` reads of object-valued facts. | keep → RL | Small, generic. |
| 0068 | Acquisition-report identity association | Pairing record; explicit accountable confirmation; no real-world entity resolution claimed. | rewrite → DOM | Belongs in the taxable-interest domain note; "a match alone never associates" is an INV-11 instance. |
| 0069 | Standing workspace authorization | Out-of-kernel fold; taxpayer/year mismatch; re-authorization boundary is rule-scoped closure digest; absence resolves to explicit non-current. | keep → WA | Real behavior shown on the page. Ten decisions compress to one page. |
| 0070 | Accrued-amount supportability | Per-pairing and aggregate supportability; over-claim retracts and blocks. | rewrite → DOM | Tax specifics. |
| 0071 | Rule-owned current-year and basis consequences | Pairing-scoped rules evaluated through the real evaluator so the declared expression controls. | keep → RL | Generic principle: a published rule's expression, not Python, controls the value. |
| 0072 | Legacy pairing coexistence | Legacy accrued-interest surface retired; collision trigger; migration refuses nonzero legacy claims. | retire | A one-off pre-release migration contract; no saved returns need it (plan §2 decision 5). Retired at Stage 2A; code enforces it until removed. The general rule (a migration never silently discards a live nonzero claim) is kept in AL. |
| 0073 | Assertion standing and retraction | `finding-retracted` ends a finding's standing; one `compute_currency` path for every reader. | keep → AL | Closed a real fail-open gap; the single read path is essential. |
| 0074 | Bound sources and nominee ledger | `bound_sources` operator for one coordinator-selected group; nominee disposition ledger. | rewrite → RL | Keep the operator's fail-closed contract; the single-rule special-casing is a smell to revisit in Stage 6. |
| 0075 | `link_coverage` operation | Reduction total over joined links per subject; block unless every link resolves. | keep → RL | Generic and fail-closed. |
| 0076 | Per-subject scheduling and binding | Rules declare `subject`; dispatch per subject; containment-checked relationships. Part 3 open. | keep → RL | Core of per-dependent/per-loan computation. Part 3 remains an open question. |
| 0077 | Shared-key count, basis, same-run read | `count_shared_key`; four-group `basis`; `reads_subject_results`. | keep → RL, PE | `basis` is the seed of standing assumptions (INV-9). |
| 0078 | `date_compare` | Compare a date expression to a fixed ISO date. | keep → RL | Minimal, fail-closed. |
| 0079 | Family-version handover | `family-handover` act; remembered retirement; containment refusal. | keep → AL | Needed whenever a family versions; keep even after the squash. |
| 0080 | Source-family member restoration | Restoration only along the recorded removal lineage. | keep → AL | Small narrowing of 0073 that real use needed. |
| 0081 | Per-subject conditional dependencies | Conditional dependency sets bind per subject only. | keep → RL | Prevents cross-subject leakage. |
| 0082 | Package-scoped companion admission | Companion pairs and value domains resolve from the adopted package. | rewrite → SP | Keep "admission resolves from the adopted package"; the global-map fallback exists for dead versions and goes at Stage 2A. |
| 0083 | `require_paired` | Every income statement key must have a withholding row; reads keys, not values. | keep → RL | Generic, fail-closed. |
| 0084 | Grouped source closure | One closure answer admits each listed family; covered sale with basis not reported blocks. | keep → RL | Fewer questions for the person with the same honesty. |
| 0085 | Selection collect by family | A `source_nonempty` selection path waits only on its `ref` names. | rewrite → RL | Restated as unconditional scheduling behavior; the "from core v86" scoping dies with the squash. |
| 0086 | Block declares missing names | A `block` may name exactly which names are missing; routing only. | keep → RL | Improves blocked explanations at no authority cost. |
| 0087 | Question walk follows roster members | Walk follows a blocked subject key to that member's rows; `memberLabel`. | keep → PE | Explanation only; users see which child or relative. |
| 0088 | Family block explanations | `family-block-explanation.v1` plain explanations keyed by family and code. | keep → PE | Puts explanation text in content, not code. |
| 0089 | Statement question labels | One reason per unanswered statement with `statementLabel`. | keep → PE | Explanation only. |
| 0090 | Same-label member ordinal | `memberOrdinal` disambiguates same-named members by entry order. | keep → PE | Small and visible. |
| 0091 | Answer explanations | `answer-explanation.v1`: a plain sentence per (fact type, answer). | keep → PE | Content-owned explanation text. |
| 0092 | Sale columns derived from the sale | Capture amounts once; 8949 columns derived per sale; twin/triple scalars retire. | rewrite → INV, DOM | "Capture once" is kept as part of INV-2; the per-sale derivation is in the capital-gains domain note; the migration classes are one-off and retire. |
| 0093 | Citation names | `citation-name.v1`: a plain name per fact-type pin. | keep → PE | Content-owned label. |

## Already inert before this stage

| ADR | Status | Note |
| --- | --- | --- |
| 0004 | rejected | Never binding. |
| 0005, 0013, 0030, 0039, 0040, 0042, 0043 | retired | Process; retired by 0045. |
| 0018 | superseded | By 0029. |
| 0019 | rejected | Replaced by 0024. |
| 0021 | proposed | Duplicate of 0026. |
| 0022 | superseded | By 0027. |
| 0034 | superseded | By 0043 (itself retired). |

## Counts

80 accepted ADRs: **51 keep**, **23 rewrite**, **6 retire** (0001, 0045,
0048, 0054, 0061, 0072). 13 were already inert. Of the 23 rewrites, 14
move tax specifics into domain notes; the JSON package remains their primary
home.
