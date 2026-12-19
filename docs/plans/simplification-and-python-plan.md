# Simplification & Python Modernization Plan

**Audience:** Owner and incoming execution agents.  
**Status:** Owner-approved direction; Stages 1, 2A, 4, 5, 6A, 4b and 6B done. Order (owner, 2026-12-09, after the reference-runner measurement in §3b): optional Stage 7 (the Decision Gate reading is under the Stage 6B outcome), then an owner design pause before Stages 2B and 3.
**Base ref:** `origin/main` (`5c0ec450a`).  
**Format choice:** Lean, single-document living plan (replacing the legacy `phase overview + roadmap + milestone plans + foreman-context-v1 capsules + formal charter commits` apparatus).

---

## 1. Why This Plan Is Lean

Historically, multi-stage work in this repository used a four-layer planning structure (`phase overview` → `roadmap` → `milestone plan` with `foreman-context-v1` JSON → committed `docs/reviews/` charters + `build_orientation_block.py` capsules + publication curation + retrospectives).

That structure was designed for earlier agents and now adds ~3,930 lines (~200+ KB) of process overhead and ~20k–35k boot tokens per agent turn. Instead, **this single document is the plan and handoff surface**:

- Each **Stage** below is an independently shippable unit (typically 1–2 focused PRs merged to `main`).
- Each Stage carries its own **Goal, Explicit Decisions, Concrete Deliverables, Verification Criteria, and Stop/Decision Gates**.
- The lightweight per-stage execution loop keeps only the high-value guardrails:
  1. Check branch freshness against `origin/main` and cut a clean branch.
  2. Implement the Stage against the deliverables and invariants below.
  3. Run fast lane (`pytest -m "not live"`) while iterating; run full verification (`pytest`, `mypy`, `envelope_scan`) before marking ready.
  4. Run **one independent fresh-eyes review** (reviewer ≠ author) before merging.
  5. Update the Stage status checkbox and measured metrics right in this document on merge.

---

## 2. Explicit Product & Architecture Decisions (Handoff Contract)

These owner decisions govern every stage below so incoming agents do not have to infer intent or re-litigate settled tradeoffs:

1. **Stay in Python + JSON Schema + JSON Content for Transparency & Ubiquity.**  
   A user (or the user's own LLM) must be able to read the exact Python source, JSON Schema contracts, and JSON tax rules and execute them directly on standard CPython. Any compiled acceleration (`jsonschema-rs` or optional `mypyc` `.so` extensions) must preserve plain CPython execution as the single readable source of truth.
2. **Standalone & Deterministic — Zero Built-In LLM Dependency.**  
   The application must function completely without calling an LLM. All code, schemas, rules, derivation records, and assumption trees remain transparent and structured so a user's *own* external LLM can inspect and help navigate them if the user chooses.
3. **Insight vs. Guidance Boundary (Six Concrete Interaction Distinctions).**  
   - **Owned by the system (Insight):** explaining rules/interactions, mapping user-stated life circumstances onto statutory conditions, doing deterministic math, surfacing implicit responsibilities, and isolating grey areas with dollar stakes (so a user can decide or carry a faithful summary—preserving source refs and distinguishing user statements, system suggestions, and derived results—to a CPA/attorney).
   - **Refused by the system (Guidance / Professional Authority):** adjudicating contested real-world facts, selecting/weighing facts to recommend a personal classification or filing option, implying IRS acceptance probability or defensibility through badges/citations, or claiming legal/preparer standing. Calling a personalized recommendation a "proposal" or requiring user confirmation does not change its character, and a product-purpose statement is not a legal safe harbor (external release requires counsel review of actual interactions per jurisdiction).
   - **Concrete distinctions to preserve in UX and explanations:** (1) *reading a document* (transcription ≠ tax treatment); (2) *explaining a calculation* (subtotal/selected inputs ≠ complete reportable income); (3) *working through a classification* (explaining the standard & unresolved parts ≠ recommending a classification); (4) *comparing alternatives* (conditional modeled consequences with visible scope ≠ preselecting or recommending an option); (5) *asking for assurance* (account of support & unresolved issues ≠ predicting IRS acceptance); (6) *carrying a question to a professional* (faithful handoff brief under existing data-boundary/grant rules).
4. **3-Tier Fact & Standing-Assumption Model (Replacing "No Operative Defaults").**  
   Granular `input-question` citizens remain valuable, but must not force interrogation on every entry:
   - **Tier 1 (Required):** inputs with no sensible default (form dollar amounts, filing status, dependents) → block honestly until supplied.
   - **Tier 2 (Standing Assumptions):** conditions that ordinarily hold when a form is entered (e.g., student loan qualifies → enrolled at least half-time, accredited institution). Operative by default, **explicitly pinned in the derivation record and explanation tree** via the 4-group `basis` model (`said`, `derived`, `assumed`, `left_with_the_person`), organized under higher-level pinning questions so users stay at the high level unless they drill down, acknowledge responsibility, or override.
   - **Tier 3 (Open Judgment):** legally grey or discretionary choices → surface factors and stakes; refuse to pick a side.
5. **Pre-1.0 Immutability Reset (Zero Live Users & No Local Workspaces to Preserve).**  
   Owner confirmed there are **no live users and no existing local workspaces** under `local-data/` that must remain replayable against pre-squash schemas/packages. We will **test versioning/immutability/migration *mechanisms* via tiny synthetic `v1 → v2` fixtures**, squash pre-release schemas and 2025 tax content to a clean `v1` baseline (Stage 2A), and re-enable strict additive immutability at 1.0 launch.
6. **Living Specs & Grounded Invariants Replace Append-Only ADRs, Legalese & Capsule Tooling.**  
   Archive the 92 ADRs and v0.1 legal-code governance docs as non-binding history; replace them with concise, editable plain-English invariants, a short glossary, ~6 living subsystem specs, and editable tax domain notes. Owner confirmed retiring `tools/foreman_context.py`, `tools/build_orientation_block.py`, and the statutory article/parentage/register checks in `tools/governance_lint.py`. Git history is the supersession log.
7. **Data Safety Boundary Remains Absolute.**  
   Real personal data never enters the repo, tests, fixtures, logs, or chat (`envelope_scan` stays mandatory).
8. **Record Fidelity ≠ Substantive Correctness, and No "Legally Weightless" Overclaim.**  
   Keep three concepts explicitly apart in invariants, glossary, and explanations: **standing** (what the workspace treats as operative and why), **reproducibility** (same declared inputs + rules yield the same outputs), and **substantive correctness** (whether an answer accurately describes real life and appropriately applies tax law). The workspace can hold a mistaken user finding—what the system guarantees is a *faithful record* of what was reported, remembered, asserted, assumed, derived, or left unresolved, never presenting assertion as verification, adoption as external endorsement, or reproducibility as proof of correctness. Likewise, drop the old v0.1 claim that working records before filing are "legally weightless" (preparation records can have evidentiary/examination significance, and product privacy is not legal privilege); instead, simply distinguish preparation, authorization, transmission, and acknowledgment events without inferring one from another.

---

## 2a. Owner Rulings on Execution (2026-12-05)

- Agents may read and edit any document in the repository, including `docs/governance/`, `docs/adr/`, published schemas, content and `packages/kernel/`. Stage 1 rewrites the agent requirements to match.
- Keep only what is needed. Cheap mechanical checks stay; other guardrails go. Nothing has to be kept as-is; everything is subject to rewrite.
- ADR decisions are not carried over wholesale. Each accepted decision gets a short critique and a disposition (keep in a spec, rewrite, or retire) in a mapping table; only decisions that survive critique enter the specs.
- Stages may be split into as many PRs as makes sense. Reviews are unlimited: review and repair until a review is clean.
- Execution pauses before Stage 2B to settle the operative-defaults design with the owner. Product changes are intended there.
- **2026-12-07 sequence update:** Owner approved moving **Stages 2B and 3 after Stages 4–6 (and optional Stage 7)** so all behavior-preserving code, typing, and CI-speed improvements land against the 2A-1 reference-outputs oracle first, and product/UX changes (questions, findings, facts, standing assumptions) are designed and built once on the fast, typed, split codebase. Pre-1.0 schema flexibility stays open until after Stage 2B. All individual question/default/content findings surfaced during Stage 2A-3 are deferred to that post-4–7 product pass (see Section 5a).
- Stages 4–7 are provisional; their design is reviewed when each is reached.
- The foreman orchestrates with sub-agents and merges each PR on a green `verify`.

## 2b. Execution Split

| PR | Content |
| :--- | :--- |
| **1a** | Lean `AGENTS.md` and `docs/workflow.md`; archive `PROJECT_PLANNING.md`, `docs/roles/`, `docs/process/`; retire `tools/foreman_context.py`, `tools/foreman_context_followup.py`, `tools/build_orientation_block.py`, the session-start hook (`tools/worktree_state_hook.py`, which depends on the capsule tool; agents run `git status` instead), and the statutory checks in `tools/governance_lint.py` (keep the cheap mechanical ones); retire their tests. |
| **1b** | `docs/design-invariants.md` and `docs/glossary.md` distilled from `docs/governance/`, which is archived. |
| **1c** | `docs/adr/` critique table (each accepted decision: keep / rewrite / retire, with a one-line reason), the ~6 living specs from the kept decisions, `docs/domain/` notes; archive `docs/adr/`. |
| **2A-1** | Reference outputs: migrate every recorded list and demo case to the current core and commit its report rows, publications and saved page as synthetic reference files, with a test comparing a run to them (ignoring package pins and generated ids). This is the oracle for "zero tax-behavior change". Tag `pre-1.0-squash` on `main` before 2A-2 merges. |
| **2A-2** | Schema and content squash to `v1`; collapse version-keyed engine code; synthetic `v1 → v2` mechanism fixtures. Must match the 2A-1 reference outputs. |
| **2A-3** | Retarget tests onto the canonical package; retire tests that only guarded dead versions, each naming the current test that still covers its behavior; record the new CI and local baseline. |

---

## 3. Measured Baseline (Pre-Plan Snapshot)

Measured on the repository prior to Stage 1 so every stage can report concrete deltas:

| Dimension | Baseline Measurement | Primary Source |
| :--- | :--- | :--- |
| CI full suite (4 shards) | ~13,060 worker-s (~12,809 CPU-s / 3.55 CPU-hrs); slowest shard ~15.5 min | `docs/phases/engineering-health/milestones/test-cost-remaining-evidence/track3-ci.md` |
| Local full suite (10 cores) | ~582–716s wall (~5,746 CPU-s); exceeds 5-min prompt-cache TTL | `docs/phases/engineering-health/milestones/test-cost-remaining-evidence/p0-measurement.md`, `docs/runner-economy.md` |
| CI share pinned to old pre-release packages | **74.8%** (9,764s / 13,060s across 86 modules; 176 test files pin 112 versions `v2..v113`) | `docs/phases/engineering-health/milestones/test-cost-remaining-evidence/ci-node-durations.json` |
| Published schemas | **175 files** across 58 families (`artifact-package`: 46, `rule-artifact`: 17, `attachment-rule`: 12) | `packages/schemas/` |
| Content JSON files | **2,202 files** (`package.core-calculations`: 115 versions `v2..v116`; `published-packages`: 113) | `packages/content/` |
| Active ADRs | **92 files / 14,392 lines** (79 active/binding) | `docs/adr/INDEX.md` |
| Agent process & role docs | **~3,930 lines (~200+ KB)** (`AGENTS.md` 21.5 KB, `PROJECT_PLANNING.md` 87 KB, `INDEX.md` 33 KB) | `AGENTS.md`, `PROJECT_PLANNING.md` |
| Hot untyped `dict[str, Any]` usage | **626 occurrences** in `packages/kernel/` + `packages/derivation/`; **0** `slots=True` dataclasses | `packages/kernel/`, `packages/derivation/` |
| Largest monoliths | `presentation_projection.py` (8,709 lines), `package_validation.py` (4,418), `runner.py` (3,403), `findings.py` (2,008) | `packages/derivation/`, `packages/kernel/` |
| Cold schema/package load | `SchemaRegistry` cold compile 1.7–3.7s/worker; cold `resolve_production_package` 20–29s profiled | `tests/conftest.py`, `docs/phases/engineering-health/milestones/test-and-ci-efficiency-evidence/p0-suite-ranking.md` |

### 3a. Post-Stage 2A Measured Snapshot

After Stage 2A-1 (reference outputs), Stage 2A-2 (schema & core squash to `v1`), and Stage 2A-3 (all 2,784 pending tests retargeted or retired with ledgers under `docs/archive/stage-2a3-retired/`, `tests/pending_retarget_2a3.json` deleted, 24 dead `tools/generate_*.py` scripts and 5 obsolete `packages/sample_data/*` directories pruned):

| Dimension | Pre-Plan Baseline | Post-Stage 2A | Delta |
| :--- | :--- | :--- | :--- |
| Published schemas (`packages/schemas/`) | 175 files | **59 files** | **-116 (-66.3%)** |
| Content JSON files (`packages/content/`) | 2,202 files (115 core versions `v2..v116`) | **1,250 files (1 core `v1`)** | **-952 (-43.2%)** |
| Tests pinned to pre-squash versions | 2,784 node IDs (74.8% of CI cost) | **0** (`pending_retarget_2a3.json` deleted) | **-2,784 (-100%)** |
| Dead generator scripts / obsolete sample dirs | 38 `tools/generate_*.py` | **14 live** (24 pruned) + 5 sample dirs (13 files) pruned | **-37 dead files** |
| Collected test suite (`pytest --collect-only`) | — | **5,339 tests** across 402 modules (1.54s collect) | — |
| Local fast lane (`pytest -n 4 -m "not live"`) | — | **1,918 passed, 8 skipped, 5,263 subtests in 11.38s** | — |
| `mypy` source count | — | **536 source files** (0 issues) | — |
| Python LOC (`packages/` / `tests/` / `tools/`, at base ref `5c0ec450a`) | 51,209 / 187,305 / 23,943 | **49,726 / 171,868 / 13,774** | **-1,483 / -15,437 / -10,169** |
| CI full suite (`verify`, 4 shards) | 3,574 tests; ~13,060 worker-s; ~3,370 s summed shard time; slowest shard ~15.5 min | **~12,000 s summed shard time** (shards 34.8, 43.1, 51.8, 70.6 min); worker-s not recorded | Not flat: summed shard time grew about 3.6× (cause not measured; the suite also grew, and Stage 2A retargeted tests onto the full current core). Shards badly unbalanced because `ci-node-durations.json` still weights pre-squash tests (refresh moved to Stage 4) |

### 3b. Post-Stage 4 Measured Snapshot

Stage 4 (PR #363) replaced `jsonschema` with `jsonschema-rs` behind `packages/kernel/json_schema.py` and refreshed the CI shard weights.

| Dimension | Post-Stage 2A | Post-Stage 4 | Note |
| :--- | :--- | :--- | :--- |
| Cold `SchemaRegistry` + resolve and validate the canonical package (one process) | 50.1s | **0.58s** | Exit criterion (<1s) met; `_VALIDATION_VERDICTS` and the warm-up/restore fixtures in `tests/conftest.py` retired |
| Local full suite (`pytest`, this machine) | — | **2,281s wall, 18,870s user CPU** | 5,318 tests, 10,500 subtests |
| CI full suite (`verify`, 4 shards) | ~12,000 s summed shard time; slowest shard 70.6 min | **5,350 tests; 47,711 worker-s; 12,160 s summed shard time**; shards 41.4, 40.9, 60.3, 60.0 min on the stale weights | Weights now in `tools/ci-node-durations.json`, imported from all four shards of that run; packing predicts ~49.7 min per shard (the same model predicted 40.8/40.1/59.5/58.5 on the old weights) |

After Stage 4, PR #365 stopped the reference runner (`packages/derivation/reference_runner.py`) from re-asking eligibility of not-yet-eligible rules on every demand walk (619,399 calls for 538 rules on one return; output byte-identical). CI run 48393779420 on `main`: **29,221 worker-s (−39%)**, 7,477 s summed shard time, shards 33.5, 30.0, 34.8, 26.4 min on the Stage 4 weights; weights re-imported from that run (packing predicts ~30.4 min per shard). Local full suite: 24 min wall, 12,150 s user CPU (from 38 min, 18,870 s). Student-loan family 24,800 → 9,178 worker-s (52% → 31%); mortgage 4,838 (17%); `live`-marked modules 86%; browser modules 21%. The remaining per-case cost is mostly kernel replay while recording answers (`findings.project` → `facts.view` → `_lattice_metadata`, which copies every fact-type declaration per call): about 80% of a profiled mortgage test, and 9.5 s of about 13 s in a student-loan case. Stage 6A now names it (rebuilding lattice metadata on every view).

Ceiling probe on the five slowest non-browser tests (throwaway; 4 xdist workers, one run each):

| Test | CPython (`main`) | CPython + `jsonschema-rs` | PyPy 3.11 (`main`) |
| :--- | ---: | ---: | ---: |
| `test_sli_track13_explicit_relationship_recording` (claim lifecycles) | 422.7s | 388.9s | 255.5s |
| `test_sli_deduction_end_to_end` (`test_the_story`) | 399.5s | 351.0s | 235.8s |
| `test_sli_track11_collection_declarations` (expected members) | 378.4s | 349.8s | 244.1s |
| `test_sli_track5_worksheet_integration` (retained answer) | 182.9s | 162.1s | 144.5s |
| `test_incremental_lattice` (duplicate-labels prefix) | 73.0s | 99.8s (overlapping runs; 64s vs 68s on `main` run alone) | 138.0s |
| Run wall (CPU) | 425s (1,285s user) | 390s | 258s (984s user) |

Reading: schema validation was a cold-start cost, not what makes the heavy tests slow; `jsonschema-rs` buys 8–12% there. PyPy's ~40% on the end-to-end tests says the rest is plain interpreted Python in the kernel and derivation loops, which is Stage 6's target. PyPy is slower on the lattice test and is not adopted.

---

## 4. Stage Sequence & Dependencies

```mermaid
flowchart TD
    S1["Stage 1: Governance, Living Specs & Lean Agent Workflow"] --> S2A["Stage 2A: Pre-1.0 Schema/Content Squash & Test Retargeting"]
    S2A --> S4["Stage 4: Baseline Probe & Native Schema Validation (jsonschema-rs)"]
    S4 --> S5["Stage 5: Explicit Test Seams (Retire mock.patch on Hot Internals)"]
    S5 --> S6A["Stage 6A: Kernel Typing & Replay Cost"]
    S6A --> S4b["Stage 4b: Test Layering (student-loan pilot, then mortgage & snapshots)"]
    S4b --> S6B["Stage 6B: Derivation Typing & Monolith Split"]
    S6B --> G{"Decision Gate: Is CI & local speed now fast enough?"}
    G -->|"Yes — skip mypyc"| S2B["Stage 2B: First-Class Standing Assumptions (basis) — Owner Design Pause"]
    G -->|"Need more CPU headroom"| S7["Stage 7: Selective mypyc (5-7 Hot Files) & CI Resize"]
    S7 --> S2B
    S2B --> S3["Stage 3: Owner E2E Walkthrough & Question-Burden Calibration"]
```

| Stage | Status | Primary Lever | Expected Effort | Main Payoff |
| :--- | :--- | :--- | :--- | :--- |
| **1** | `[x]` Done | Governance, ADR → Living Specs, Lean `AGENTS.md`, retire capsule/statutory tools | 2–4 days | Cuts agent boot tokens ~75%; removes legalistic drag |
| **2A** | `[x]` Done | Pure Pre-1.0 Squash (175→59 schemas, 115→1 core) & full test retargeting (zero tax-behavior change) | Complete | 0 pre-squash version pins; 59 schemas, 1,250 content files; tests guard live `v1` package |
| **4** | `[x]` Done | Ceiling probe (CPython vs `jsonschema-rs` vs PyPy) + `jsonschema-rs` swap; refresh CI shard duration weights (carried from 2A) | Complete | Cold registry + package validation 50.1s → 0.58s; shard weights refreshed (§3b) |
| **4b** | `[x]` Done (pilot #378–#382, browser #384, mortgage #386, goldens #390 and closeout) | Move tax case grids to rule-slice tests and page checks to the view model; one live witness per input path; retire what that makes redundant | 1–2 weeks | CI fell from 19,356 to 13,809 worker-s. Live tests still account for 99.1%, including slow slices marked for the fast-lane budget. |
| **5** | `[x]` Done | Replace `mock.patch` on hot internals with explicit seams | 2–4 days | Less brittle tests; removes #1 blocker to `mypyc` |
| **6** | `[x]` Done (6A PRs #369–#375; 6B PRs #394–#408 and the closeout) | Slotted kernel types, parse-once derivation AST, split 4k–8k monoliths | 2–3 weeks | Dict walkers replaced by one parsed AST, 0 internal patches left, no `packages/derivation/` module split by 6B above 700 lines (the four monoliths are now facades). CI worker-s did not fall (§6B outcome). |
| **7** | `[ ]` Optional | Selective `mypyc` on 5–7 typed hot files + staleness guard + CI resize | 3–5 days | Further 3x–8x on Python CPU; shrink CI from 4 → 1–2 shards |
| **2B** | `[ ]` Deferred (post-4–7) | Promote hierarchical `basis` standing assumptions as first-class rule/UX primitive (owner design pause) | 3–5 days | Replaces forced interrogation with inspectable, overridable pinned assumptions on the fast, typed codebase |
| **3** | `[ ]` Deferred (post-2B) | Owner E2E walkthrough on 2–3 realistic scenarios | 1–2 hours (owner) | Calibrates standing-assumption UX & question burden before 1.0 |

---

## 5. Detailed Stage Specifications

### Stage 1 — Governance, Living Specs & Lean Agent Workflow

**Goal:** Cut agent boot-context burn, remove statutory legalese and append-only ADR drag, retire capsule tooling, and give humans and agents one clear, plain-English map of how the system works today.

**Deliverables:**
1. **De-formalize Governance (`docs/governance/` → 2 plain-English docs):**
   - Archive `docs/governance/` to `docs/archive/governance/` with a non-binding history banner.
   - Create `docs/design-invariants.md`: ~12–15 grounded product & engineering invariants keeping the sharp core convictions (*"The record remains faithful, even when understanding is incomplete"*, *"Obtuse is permitted; hidden is not"*, *"Facts belong to acts, not documents"*, data quarantine, delete-and-rerun reproducibility), explicitly split into **Active Invariants** vs. **Future Boundaries** (grants, context assembly, filing). Incorporate the updated product principles from Section 2: **Visible, Pinned Standing Assumptions**, the **6-interaction Insight vs. Guidance boundary** (without claiming legal safe harbor), **Standing ≠ Reproducibility ≠ Substantive Correctness** (summaries must preserve material qualifications and never present assertion as verification or reproducibility as correctness), and **Filing event separation** (distinguish preparation/authorization/transmission/acknowledgment without claiming working records are legally weightless). Drop Article numbers, Roman numerals, parentage rules, and governance-version pinning in process records.
   - Create `docs/glossary.md`: concise 1–2 page plain-English glossary of the ~15 load-bearing terms (`workspace`, `act`, `fact type` / `fact` / `finding`, `citizen`, `horizon`, `pin`, `revision`, `adoption`, `currency`, `basis`, `standing assumption`).
   - Retire the statutory article-count, parentage, and italic-register checks in `tools/governance_lint.py` (and remove `governance_lint` from `.github/workflows/ci.yml` if no mechanical checks remain useful).
2. **Consolidate the 92 ADRs into ~6 Living Specs + Editable Domain Notes:**
   - Archive `docs/adr/` to `docs/archive/adr/` as non-binding historical record.
   - Create `docs/specs/` with concise (1–3 page), editable specs describing current behavior (each including a brief `## Tradeoffs & Rationale` section where helpful):
     - `data-boundary-and-trust.md`
     - `act-log-and-currency.md`
     - `schemas-and-packages.md`
     - `rule-language-and-execution.md`
     - `presentation-and-explanations.md`
     - `workspace-authorization.md`
   - Create `docs/domain/` for lightweight, editable tax-form notes (matching `OWNER_MODEL.md`'s *Domain Model Model*) where tax-form specifics from old ADRs need documentation outside the JSON content itself.
3. **Slim Down Agent Instructions & Retire Capsule Tooling:**
   - Trim `AGENTS.md` from 389 lines (21.5 KB) to **~80–100 lines (~4 KB)**: data safety, test lanes, git/worktree staleness hygiene, independent-review rule, and a 10-line pointer table to `OWNER_MODEL.md`, `docs/design-invariants.md`, `docs/glossary.md`, `docs/specs/`, and `docs/workflow.md`.
   - Collapse `PROJECT_PLANNING.md` (1,431 lines), `docs/roles/*.md` (6 files), and `docs/process/*.md` (2 files) into one concise `docs/workflow.md` (~120–150 lines) covering: *Plan → Build → Independent Review → Merge*, branch/worktree discipline, and token-conscious subagent usage (stay warm in one worker for edit→test→fix loops; spawn fresh only for independent review or true parallelism; use faster/cheaper models for mechanical grep/inventory work). Archive superseded process docs under `docs/archive/process/`.
   - Retire `tools/build_orientation_block.py` and `tools/foreman_context.py` (and any tests exclusively testing their capsule schemas).

**Verification / Exit Criteria:**
- Always-loaded agent boot set (`AGENTS.md` + `OWNER_MODEL.md` + spec index) is under ~15 KB total (down from ~73+ KB).
- CI passes (`mypy`, `envelope_scan`, `pytest`) with no broken doc-path or retired-tool tests.
- Independent reviewer verifies no active product or data-safety invariant was accidentally dropped during distillation.

---

### Stage 2A — Pure Pre-1.0 Schema/Content Squash & Test Retargeting *(Zero Tax-Behavior Change)*

**Goal:** Eliminate dead pre-release version baggage (175 schemas → ~58; 115 core packages → 1), retarget real tax tests onto the single canonical 2025 package, and strip dead multi-version engine branching—with **zero intentional changes to tax calculation behavior** so the before/after CI measurement is completely clean.

**Deliverables:**
1. **Schema Squash (175 → ~58 canonical `v1` schemas):**
   - Collapse each schema family under `packages/schemas/` (`artifact-package`, `rule-artifact`, `attachment-rule`, `quantity-vocabulary`, `derivation-record`, `derived-finding`, `source-closure-mapping`, `dividend-universe`, `npe-walk`, `act-member-transition`, `bundle`, `fact-type`, `form-field`) to its single current canonical shape at `v1`.
   - Regenerate `published.json` manifests cleanly from the squashed `v1` set.
   - Keep **small, self-contained synthetic `demo.v1` / `demo.v2` test fixtures** (under `tests/fixtures/`) that thoroughly test every versioning, immutability-rejection, pinning, handover, and migration-refusal *mechanism* in <2 seconds.
2. **Tax Content Squash (115 core versions → 1 canonical 2025 package):**
   - Retain one canonical current `package.core-calculations.v1.json` (built from the latest pre-squash core content) and one canonical `published-packages.v1.json`, plus only the content citizens referenced by that package.
   - Remove retired pre-release intermediate snapshots and obsolete pre-release legacy stacks (e.g., superseded twin/triple scalar sale stacks and pre-pairing accrued-interest legacy paths that only existed for pre-release migrations).
   - Prune obsolete one-off generator scripts in `tools/generate_*.py` that only existed to emit dead intermediate versions.
3. **Engine Cleanup (Delete Dead Multi-Version Branching):**
   - Simplify `packages/derivation/schema_capabilities.py`, `packages/derivation/package_validation.py`, `packages/derivation/marshal.py`, `packages/derivation/runner.py`, and `packages/derivation/presentation_projection.py` to target the single canonical `v1` schema set instead of branching across 17 rule versions and 46 package versions.
4. **Test Suite Retargeting & Pruning:**
   - Retarget all real tax vertical tests (mortgage, student loan, 1099-K, 1098, Schedule D/Form 8949, EIC, CTC, SSA, etc.) onto the **single current 2025 package**, so every tax test guards the actual shipping product.
   - Retire tests whose *sole* purpose was guarding dead pre-release snapshots or one-off historical migrations (`v21`, `v40`, `v45`, `v54` pre-release quirks), while ensuring every versioning/migration *mechanism* remains covered by the fast synthetic `v1 → v2` suite.
   - Record the exact new local and CI CPU baseline (done, §3a). Refreshing `docs/phases/engineering-health/milestones/test-cost-remaining-evidence/ci-node-durations.json` (or moving duration weights to a clean `tools/` path) moved to Stage 4, which did it: the weights now live in `tools/ci-node-durations.json` (§3b).

**Verification / Exit Criteria:**
- All tax verticals pass against the single canonical 2025 package with unchanged tax results.
- Synthetic `v1 → v2` tests pass for schema immutability, pinning reproducibility, supersession, handover, and migration refusal.
- Measured schema count, content file count, LOC, and CI worker-seconds recorded against Section 3 baseline.

---

### Stage 2B — First-Class Hierarchical Standing Assumptions (`basis`)

**Goal:** Promote the 4-group `basis` structure (`said`, `derived`, `assumed`, `left_with_the_person`) into a clean, first-class rule/derivation/presentation primitive so granular `input-question` citizens stay organized behind higher-level standing assumptions rather than forcing blocking interrogation.

**Deliverables:**
1. **Engine & Schema Support:**
   - First-class support for Tier 2 standing assumptions in canonical `rule-artifact.v1`, derivation records, and presentation projection: an operative standing assumption is explicitly pinned in the derivation record (never invisible) and distinguishes *unreviewed assumption*, *user-acknowledged responsibility*, and *user-asserted override*.
   - Support hierarchical pinning (e.g., high-level *"this student loan qualifies"* carries default standing assumptions for downstream `input-question` facts like enrollment/accreditation, any of which can be inspected, acknowledged, or overridden individually).
2. **Canonical 2025 Content Adoption:**
   - Convert appropriate pre-existing mandatory-blocking eligibility/absence checks on the canonical 2025 package (starting with student loan interest and Schedule 1 absences, plus other clear Tier 2 conditions) into visible, pinned standing assumptions.
3. **Tests:**
   - Verify default calculation proceeds with pinned assumption visibility, drilling down shows exact downstream responsibilities, acknowledging records an accountable act, and overriding flips/blocks the calculation identically to direct assertion.

**Verification / Exit Criteria:**
- Zero invisible defaults: every operative standing assumption appears in the derivation record and presentation explanation tree.
- Full CI green; independent review confirms clean separation of Tier 1 (required), Tier 2 (standing assumption), and Tier 3 (open judgment).

---

### Stage 3 — Owner End-to-End Walkthrough & Question-Burden Calibration

**Goal:** Validate the real user experience as Customer Zero before further engineering investment.

**Deliverables (Owner-Led, ~1–2 hours):**
- Step through **2–3 realistic synthetic end-to-end scenarios**:
  - (a) W-2 + 1099-INT + 1098-E student loan interest
  - (b) 1099-B / Form 8949 sales + Form 1098 mortgage interest
  - (c) An override/exception case where a standing assumption does *not* hold
- Capture concrete observations:
  - How many forced blocking questions appeared before seeing a useful return number?
  - Was it immediately clear what standing assumptions were active and how to inspect/override them?
  - Did explanations stay cleanly on the **Insight** side of the Insight vs. Guidance boundary, and did any status label, badge, summary, or confirmation prompt accidentally imply verification, completeness, or IRS assurance beyond what the underlying grounds establish?
- Make any targeted Tier 1 vs. Tier 2 calibration adjustments before proceeding to pure performance engineering.

---

### Stage 4 — Performance Baseline Probe & Native Schema Validation (`jsonschema-rs`)

**Goal:** Measure post-squash bottlenecks accurately, establish a PyPy reference point, and eliminate Python `jsonschema` cold-start overhead.

**Deliverables:**
1. **2-Hour Ceiling Probe (throwaway, non-committed):**
   - Profile the top 5 slowest post-Stage-2 tests under: (a) CPython, (b) CPython + `jsonschema-rs`, and (c) PyPy 3.11. Record wall time and CPU time.
2. **Swap `jsonschema` → `jsonschema-rs`:**
   - Replace `jsonschema.Draft202012Validator` behind a clean adapter in `packages/kernel/schema_registry.py` and the remaining 5 import sites (`facts.py`, `findings.py`, `entry_loop.py`, `obligation_acquisition_mapping.py`, `nominee_allocation_recording.py`).
   - Add differential parity tests covering error formatting, `$ref`/`#/$defs` resolution, `tuple` vs `list` rejection, and `NaN`/`Infinity` rejection.
   - Re-measure cold load and canonical package validation. If cold validation is <1s, retire `_VALIDATION_VERDICTS` (eliminating `json.dumps` cache-key generation on every call) and the warm-up/restore fixtures in `tests/conftest.py`.

**Verification / Exit Criteria:**
- Cold `SchemaRegistry` load + canonical package validation drops from >15s to <1s.
- All schema-registry and data-safety tests pass; full CI green.

**Outcome (PR #363):** Done; measurements in §3b.
- `packages/kernel/json_schema.py` is the one module that imports a JSON Schema library. It is stricter than the library: a tuple, a non-string key, NaN or an infinity, or a subclass of `str` or `float`, is refused as not JSON, rather than read as an array or a number. Formats stay annotations. `check_schema` also compiles the document, because the metaschema does not assert the `regex` format, so a bad `pattern` is refused at admission.
- `tests/test_json_schema_adapter.py` holds the parity tests against the pure-Python `jsonschema`, which stays a test-only reference.
- Validation messages now quote with JSON double quotes (`"basis" is a required property`) and render instances as JSON. Some messages are reworded too (`anyOf`: "is not valid under any of the schemas listed in the 'anyOf' keyword"). Current-run expectations were updated (`tests/fixtures/reference_outputs/excluded.json`, two sale-family assertions, the `test_track1_validation_index` issue hash: same issues, codes and count). Expected tables frozen from retired cores keep the old wording.
- The CI shard weights moved to `tools/ci-node-durations.json`. `python3 -m tools.ci_gate import-durations` merges every shard's junit and requires `--source-run` and `--source-commit`. The file under `docs/phases/engineering-health/` stays as the cited pre-plan evidence. The weights' `source_commit` is the PR's pre-curation head, which `main` does not contain; that run differed from the merged tree only in the expectation fixes, which do not change test durations.

---

### Stage 4b — Test Layering (Student-Loan Pilot First)

**Why now (as planned; see the post-#365 measurement in §3b, which moved most of the cost to kernel replay):** at Stage 4, `live`-marked tests (`tests/conftest.py::_module_is_live`: modules that drive the live coordinator or a subprocess) were 90% of CI worker-seconds, modules that render pages in Chrome 21.5%, and the student-loan family 52% (50% live, 2% below the coordinator). A typical student-loan case grid runs the whole return through the coordinator and both runners for every row (about 100s a case); the same family's rule-slice harness runs a case in about 2s. Browser tests assert tax copy and layout that the owner expects to change with the UI. Stage 6 rewrites the code these tests drive, so every Stage 6 PR would re-run them and repair them for reasons unrelated to tax behavior. At Stage 4, of about 80 `mock.patch`/`patch.object`/`monkeypatch.setattr` call sites in `tests/` whose target resolves into `packages/kernel/` or `packages/derivation/` (counted by resolving each target through the module's imports), about 23 were in student-loan modules; Stage 5 now handles them first.

**Rules:** "Test layers" in `docs/workflow.md`.

**Deliverables:**
1. **Student-loan pilot (2–3 PRs, one full CI run each):**
   - Build two shared test harnesses in `tests/helpers/` (first PR), so tests stop importing helpers from other test modules:
     - a rule-slice harness: package only the topic's rules, validate, run both runners, compare (generalizing `run_inclusion_chain` in `tests/test_sli_track4_support_chain.py`, without its reach into the coordinator's private `_resolved_run_material` where a public path exists);
     - a view-model harness: build the presentation model from a slice run without the live coordinator. `build_presentation_model` (`packages/derivation/presentation_projection.py`) takes coordinator-assembled state today; if a test cannot supply it without the coordinator, add the smallest public entry point that can, with no change to what it produces.
   - Move the case grids (`test_sli_track1_combined_standing`, `test_sli_track5_worksheet_integration`, `test_sli_line21_explanation_data` and similar) to those harnesses.
   - Keep one live witness per student-loan input path (statement entry, relationship recording, answers, correction session, saved explanation), each naming its path.
   - Turn page assertions (`test_sli_line21_explanation_page`, the page parts of the correction tests) into view-model assertions; keep only tax-agnostic interaction checks in the browser.
   - Internal patches: Stage 5 runs first and replaces them with explicit seams; tests rewritten here use those seams, not `mock.patch`.
   - Retire what is then redundant, with a ledger under `docs/archive/` naming what covers each retired test.
   - Measure: student-loan CI time before and after (about 25,000 test-seconds at Stage 4).
2. **Extend (after the pilot is measured):** mortgage (`test_mortgage_borrowing_calculation`, 11% of CI time at Stage 4, 15% after PR #365), the 42 presentation-model goldens in `packages/sample_data/` (463k lines), and the remaining browser modules (including the two browser-harness patches Stage 5 assigned here: `live_session.PAGE_RELATIVE_PATH`, `live_viewing._wait_for_devtools`). Decide whether the recorded-replay corpus (`tools/recorded_replay.py`, the v82–v86 fixtures) is kept as a reference corpus or retired. Record an inventory of the other topics with `live`-marked tests (Form 1099-B and 1099-K, child tax credit, SSA, dependent tie-breaker and the rest) with each one's CI worker-seconds, so their layering is chosen by measured payoff rather than done wholesale.

**Not in scope:** product, rule, schema or content changes; the factoring of topic code in `presentation_projection.py` and `packages/tax/` (Stage 6 or the Stage 2B design pass).

**Pilot outcome (PRs #378-#381, 2026-12-13).**
- Harnesses: `tests/helpers/rule_slice.py` (every slice from a passing package validation, compiled members) and `tests/helpers/view_model.py` (`build_presentation_model` with the arguments `live.py` passes); one production change, `live.compile_run_material`. Ledgers: `docs/archive/stage-4b-retired/pr1.md`, `pr2.md`, `pr3.md`.
- Live witnesses kept: W-links, W-statement-amendment, W-statement, W-answers, W-replay, W-save, W-experimental-claim, W-session, W-reopen, plus coordinator witnesses comparing the slice with the coordinator (Track 10 saved account, Track 11 consumer-first, the correction stand-in). Seven tax-free browser journeys remain; the line 21 page modules are retired. The two Stage 4b browser-harness patches are retired.
- Measured: CI run 49159659745 on `main` after #381: **15,155 worker-s** (from 19,356 after Stage 6A, −22%); the student-loan and correction family **4,713 → 916 worker-s** (−81%, about 3,800 saved). Shards 13.3, 13.0, 22.7, 17.6 min (shards 0-3) on the post-6A weights; weights re-imported from that run pack to about 15.8 min. Full local suite 19.2 min before the pilot (after #375) → 15.5 min after #380. The largest modules are now `tests/test_incremental_lattice.py` (22%) and `tests/test_mortgage_borrowing_calculation.py` (13%).
- Lesson: slice tests at 1.5–2.5 s locally ran 3–13 s on GitHub runners, so the CI `quick` job failed on `main` after #378–#380 although every local fast-lane run passed; #381 marked the 89 fast-lane tests CI measured at ≥ 1.5 s as `live` with their CI time. A PR that moves tests into the fast lane checks its own `quick` job before merge, not only a local run.
- At pilot close, the filtered worksheet timeout and six cross-test builder imports remained open. See the outcome below.

**Deliverable 2 plan (2026-12-15).** Costs are from the weights in `tools/ci-node-durations.json` (run 49159659745 on `main` after #381: 15,155 worker-s). Topic groups are by module filename, so they are approximate.
- Starting point:
  - Mortgage and Form 1098: 16 modules, 2,555 worker-s (17%), not counting the three Form 1098-E modules the pilot covered. `tests/test_mortgage_borrowing_calculation.py` is 1,973 of them: one class, 71 tests, about 28 s each; 70 of them call `live_coordinate_run`. Of Stage 6B's five mortgage patches, it holds three (`_mortgage_borrowing_explanation`, `currency.compute_currency` twice); `tests/test_f1098_circumstances_explanation.py` holds the other two (`_mortgage_interest_explanation`).
  - Browser: 21 modules import a browser helper (`tests.helpers.browsers`, `chrome_startup_slot`, `sale_page_observation`, `live_viewing`, `correction_browser_owner`, or the `_test_browser_resources` fixture), 856 worker-s (5.6%). That rule is approximate: it counts `test_sale_page_observation_reasons` (no browser) and misses modules that draw a page another way: `test_entry_loop_t1` (291) drives the W-2 entry surface in Chrome through its own clients, and `test_statement_question_labels_live` (102) and `test_dtb_presentation` (87) read the product page's DOM through Node. The largest are topic modules: `test_eic_child_answers_v101` (156), `test_f1099k_box4_withholding_live` (142), `test_f1099k_box4_orphan_live` (121), `test_line12d_boxes_v90` (89), `test_box7_reason_polish_live` (69), `test_line6b_reason_v93` (56), `test_page_alerts_v92` (33), `test_f8949_row_codes_live` (31). PR 2 starts by listing every module that draws a page, in Chrome or through Node, and checks each one for tax copy, amounts or layout.
  - Goldens: 42 presentation-model files (463,300 lines) under `packages/sample_data/*/presentation/` and `packages/sample_data/derivation/explanation_sharing/`. 8 to 13 test modules load them, depending on how an indirect load is counted; PR 3 starts by listing every reader exactly. Two generators write them (`tools/generate_k1_interest_breadth_goldens.py`, `tools/generate_schedule_d_presentation_t3_goldens.py`). A separate set of 13 page fixtures (29,484 lines) lives in `tools/presentation_harness/examples/pages/citation-walk-fixtures/`; `tools/generate_presentation_l2_golden.py` writes one of them (`production-shaped.v1.json`). PR 3 covers that set too.
  - Recorded replay: `tools/recorded_replay.py` is imported by about 18 test modules, including the two Form 1099-K browser modules; the tool itself loads four test modules by path (`test_sale_family_audit_v82`, `test_f1099b_backup_withholding_v83`, `test_f1099b_box7_loss_v84`, `test_f1099b_box4_only_v85`).
  - Other topics, by module filename: EIC (13 modules, 1,067 worker-s), child tax credit, ODC and Schedule 8812 (528), Form 1099-K (499), SSA (238), dependent tie-breaker (172). Form 1099-B and sales, Form 1099 withholding and statements, 1099-DIV, 1099-INT and K-1, and age, blindness and senior deduction depend on which filenames are counted; the close PR records each topic from a named module list.
- PRs, one full CI run each. Each opens as a draft and waits for its own `quick` job before it is marked ready (the pilot lesson), and records CI worker-seconds before and after, overall and for the modules it changes:
  1. **Mortgage.** Move the case grids of `test_mortgage_borrowing_calculation` and the other Form 1098 modules to `tests/helpers/rule_slice.py` and `tests/helpers/view_model.py`. Keep one live witness per mortgage input path (statement entry, borrowing recording, answers, review and repair, saved explanation). Where the moved tests no longer need the Stage 6B patches, the patches retire; the rest stay for Stage 6B. Move the six builders `tests/helpers/sli_reader_surface.py` imports from test modules into `tests/helpers/`. Ledger: `docs/archive/stage-4b-retired/pr4.md`.
  2. **Browser.** For each remaining browser module, move tax assertions to the view model or a slice, and keep only tax-agnostic journeys on synthetic view models. Ledger: `pr5.md`.
  3. **Goldens and replay.** Replace each whole-model comparison with assertions on the fields the test is about, and retire golden files and generators nothing then reads. Record whether the recorded-replay corpus stays as a reference corpus or retires, with the reason. Ledger: `pr6.md`.
  4. **Close.** Record the topic inventory with each topic's worker-seconds, the stage measurements (local full suite and CI worker-seconds), refreshed shard weights, and status; Stage 6B is next.
- `run_reference` hang: run its reproduction on the parent of #365's merge. If the hang is older, record that. If #365 introduced it, report to the owner; the fix is a product change outside this stage.
- Done when the stage's Verification / Exit Criteria below all hold.

**Stage 4b outcome (2026-12-18).** Stage 6B is next. The full local suite went from 19.2 min wall / 8,529 s user CPU after #375 to 13.6 min / 5,726 s after #390. CI went from 19,356 to 13,809 worker-s (29% less). These are single runs on different revisions. Runner variance and overlapping PRs make the differences unsuitable for adding up savings.

| Deliverable 2 | CI runs before → after | Suite worker-s | Changed modules, worker-s |
| --- | --- | ---: | ---: |
| Browser #384 | 49159659745 → 49743899870 | 15,155 → 14,107 | 1,947 → 1,591 (33 modules) |
| Mortgage #386 | 49760389588 → 49895979550 | 18,920 → 12,963 | 3,250 → 921 (16 modules) |
| Goldens and replay #390 | 49159659745 → 50250023505 | 15,155 → 13,317 | 266.5 → 229.7 (9 modules) |

The table uses each PR's reported baseline and green head run. The #390 baseline includes the work later changed by #384 and #386. For the pilot, summed JUnit worker-s on successive main runs were 21,214 (#377, 48667544333), 19,955 (#378, 48677393882), 15,721 (#379, 48704276052), 17,816 (#380, 49154977938) and 15,155 (#381, 49159659745). The middle three runs had full shard data despite the separate fast-lane failures noted above.

- **Exit checks.** The six [retirement ledgers](../archive/stage-4b-retired/) map retired checks to coverage or explain their removal. The pilot witnesses above remain. [Mortgage](../archive/stage-4b-retired/pr4.md) keeps one coordinator witness each for statement entry, borrowing recording, answers, review and repair, and saved explanation. The six builders used by the student-loan reader moved to `tests/helpers/return_act_builders.py`. [Browser tests](../archive/stage-4b-retired/pr5.md) check interaction mechanics. Tax content, amounts and layout are no longer browser assertions. [Presentation tests](../archive/stage-4b-retired/pr6.md) use field assertions. Surviving models are projection or validation inputs, with no whole-model golden comparisons.
- **Replay stays.** The 775 recorded lists plus demo starts supply 929 whole-return reference cases for the Stage 6B rewrite. They check normalized invariants and runner agreement. CI samples them cheaply, and other tests use the harness and raw tables directly.
- **Measurements and weights.** Green main run 50253236562 after #390 supplies both the [live inventory by topic and module](../archive/stage-4b-retired/live-inventory.md) and the refreshed shard weights. All 5,310 nodes matched across four shards. 13,690 worker-s were live. The incremental lattice alone took 3,324 worker-s, about 24% of the suite. The closeout PR records its own CI measurement against this baseline.
- **The filtered worksheet timeout predates #365.** Following [the reproduction](../archive/stage-4b-retired/pr2.md#open-items), build the acts after #390 with `Return(neighbors=False)`, then `plain()` and `acts()`. Pass those 131 acts to the Track 5 module's `run_live` on the first parent of #365's merge (the old builder lacks the filter). The coordinator and forward runner returned. After 100 s the reference runner was still in repeated `resolve` calls leading to `demand_names`. With default `Return()` (339 acts), the reference runner returned in 32 s and the runners agreed. The hang remains open outside this stage.

**Verification / Exit Criteria:**
- Every retired test names the test that now covers its behavior, or why none is needed.
- Pilot: the student-loan family has one live witness per input path, and no student-loan browser test asserts tax copy, amounts or layout.
- Stage close: the same holds for mortgage; no browser module asserts tax copy, amounts or layout; no presentation-model file is used as a whole-model golden; and the inventory of remaining topics is recorded.
- CI worker-seconds recorded before and after each PR; full CI green.

---

### Stage 5 — Explicit Test Seams (Retire `mock.patch` on Hot Internals)

**Goal:** Decouple tests from private helper names/import paths and remove the #1 blocker to compiling hot modules with `mypyc`.

**Deliverables:**
1. Inventory all `mock.patch` / `patch.object` / `monkeypatch` calls in `tests/` targeting `packages/kernel/` and `packages/derivation/` (including `ActLog._write_pending_line`, `ActLog.append_batch`, `os.replace`, `validate_package`, `currency._historical_lattice_for_currency`, `marshal_live_run_context`, `_closure_question_reasons`).
2. Replace patches with small, explicit optional seams (e.g., an optional atomic-commit/write hook on `ActLog` for crash-interruption tests, optional validator/observer protocols at boundary entry points) while keeping default production call sites unchanged.

**Inventory (2026-12-09):** 84 call sites, 38 targets, 31 modules, in three groups:
- **A. Save interruptions (15 sites):** `ActLog` writes and the commit rename. Done in the first PR: `act_log.SaveObserver` / `observing_saves`, with the faults in `tests/helpers/act_log_faults.py`.
- **B. Kernel memo internals (~26 sites, mostly `tests/test_incremental_lattice.py` and the lattice-reuse tests):** `_HISTORICAL_LATTICES`, `_replay_lattices`, `_CurrentLatticeHolder.for_state`, counting `Fact`, `facts_of`, `_project_fact_lattice`, `check_schema`, `_apply_project_act`, `companion_registry_in_force`, `_historical_lattice_for_currency`. These test the lattice memo that Stage 6A replaces, so they move to Stage 6A and are rewritten against its new design rather than given seams now.
- **C. Everything else (~43 sites):** in derivation, `live_coordinate_run` in the correction session and entry loop, request-handler response drops, `marshal_live_run_context` and `build_presentation_model` spies, explanation-builder faults, `validate_package` / `citizen_checksum` / `_MEMBER_CACHE_LIMIT`; in the kernel outside the memo, `act_log.enforce_new_write_invariants` (a spy that the new-write step runs), `findings._ADMISSION_ENFORCERS` and the enforcers it names, and `currency.compute_currency` (the mortgage ordering test). Second PR.

**Outcome (PRs #367, #368):** done for the seams that survive the coming stages.
- Group A: `act_log.SaveObserver`.
- Group C: `coordinate_run` on the correction and entry-loop runtimes, `surface_for` on `CorrectionRuntime.initialize`, `alter_response` on both loopback servers (`packages/derivation/response_seam.py`), and `live.LiveRunObserver` (`before_material`, `mortgage_payment_applicability`, `context`, `before_presentation`). Test helpers: `tests/helpers/act_log_faults.py`, `lost_responses.py`, `live_run_probes.py`.
- At Stage 5 close, the remaining 51 sites (46 direct patches, plus 5 reached through a helper's `patch.object(module, ...)`, a patched instance, or a worker's `setattr`) were assigned to the stages that would rewrite those internals.
  - **Stage 6A (36):** group B (26, including the `facts.facts_of` count in `tests/test_sli_replay_requires_applicability.py`), the kernel admission spies (`act_log.enforce_new_write_invariants`, `findings._ADMISSION_ENFORCERS` and its enforcers: 4), the fold-counting spies (`live.project`, `live.compute_currency` in that test, and `correction_session.project` in `tests/test_projection_reuse_track2.py`: 3), and the schema-check counters in the lattice tests (`json_schema.Validator.errors` and a `Validator`'s `_compiled` in `tests/test_incremental_lattice.py`, a `SchemaRegistry`'s `validate_declared` in `tests/test_schema_and_historical_lattice_reuse.py`: 3).
  - **Stage 6B (13 assigned, 10 remain after Stage 4b):** #386 retired three mortgage explanation-builder patches (`_mortgage_interest_explanation` and `_mortgage_borrowing_explanation`). The remaining sites are the mortgage `currency.compute_currency` ordering patches (2), the resolver and validation memo counters (`production_resolver.validate_package`, `_MEMBER_CACHE_LIMIT`, `citizen_checksum` in `production_resolver` and `package_validation`: 7), and the open-run worker's `production_executor.execute_marshaled` (`tests/helpers/sli_resumption_open_run_worker.py`: 1).
  - **Stage 4b (2):** the browser harness patches (`live_session.PAGE_RELATIVE_PATH`, `live_viewing._wait_for_devtools`: 2).

**Verification / Exit Criteria:**
- No test patches an internal symbol of the act-log save path, the correction and entry-loop runtimes and servers, or the live coordinator's steps; tests use their public seams (`SaveObserver`, `coordinate_run`, `surface_for`, `alter_response`, `LiveRunObserver`). Every other internal patch is assigned to the stage that rewrites its code.
- Full CI green.

---

### Stage 6 — Deep Type Refactoring & Monolith Split (`kernel/` & `derivation/`)

**Goal:** Replace untyped `dict[str, Any]` bags and unslotted dataclasses with clean "parse once at the boundary" typed models, split giant monoliths to cut agent token burn, and prepare the hot core for optional `mypyc` compilation.

**Deliverables:**
1. **Stage 6A — Kernel Typing (`packages/kernel/`):**
   - Convert hot value types (`Fact`, `KernelState`, `FindingState`, `EvidenceLifecycle`, `DisplacementReason`, `CurrencyView`, etc.) to `@dataclass(frozen=True, slots=True)` (or `NamedTuple` for small immutable records).
     *Done (PRs #369, #375):* `Fact`, `KernelState`, `FindingState`, `EvidenceLifecycle`, `DisplacementReason` and `CurrencyView` are frozen and slotted; declarations, entities, findings and evidence are typed records after admission, with detached plain JSON at strict boundaries. Standalone `dataclasses.asdict()` and `pickle` of an `EvidenceLifecycle` raise `TypeError`; nothing reaches either.
   - Replace reflection-based `dataclasses.replace(state, ...)` in fold loops (`packages/kernel/facts.py`, `packages/kernel/findings.py`) with direct copy/transition methods.
     *Done (PR #374):* fold paths build successor states with direct typed constructors; `replace` still works for fixture callers.
   - Parse validated JSON dicts (`fact_type`, `entity`, `finding`, `evidence`) *once* at admission into typed slotted records (retaining raw payloads only where serialization/audit requires them); update `_project_fact_lattice` and `packages/kernel/currency.py` to read typed fields instead of string-keyed dicts.
     *Done (PRs #369, #375):* fact types and entity lifecycles (#369) and findings and evidence (#375) are parsed once at admission; `_project_fact_lattice` and `currency.py` read typed fields.
   - Stop rebuilding lattice metadata on every view: `_lattice_metadata` (`packages/kernel/facts.py`) copies every fact-type declaration and current entity per `view` call (32,110 calls in one profiled mortgage test), the largest remaining test cost after PR #365. Rebuild only when declarations or entities change, keeping the guarantee its docstring protects (callers that mutate nested dictionaries cannot change a cached view).
     *Done (PRs #369, #370):* declarations and entity lifecycles are sealed at admission, `_LatticeIndex.view` reuses metadata for identical map pairs, current and historical replay share declaration metadata, and the independent full projector sorts entities once. The profiled mortgage test fell from 54.5 s to 28.7 s across both PRs; #369 cut its metadata scans from 32,110 to 4,808.
   - Rewrite the tests that patch kernel internals (Stage 5's group B: `tests/test_incremental_lattice.py`, the lattice-reuse tests, the admission-enforcer and new-write-step spies, the fold counting in `tests/test_sli_replay_requires_applicability.py` and `tests/test_projection_reuse_track2.py`, and the schema-check counters in the lattice tests) against the new design through explicit seams, not `mock.patch` on its internals.
     *Progress:* #370 retired 5 (lattice observer), #371 retired 7 (schema-check and new-write seams), #372 retired 18 (scoped fold session). #374 retired the last 6 (admission observation, fold, currency and live-applicability observation). No Stage 6A patch remains.
   - Replace `weakref.ref(KernelState)` in `_HistoricalLatticeMemo` (`packages/kernel/facts.py`) with a non-weakref design (explicit bounded cache or fold-scoped holder) so `KernelState` is `mypyc`-compatible.
     *Done (PR #372):* each `KernelState` owns its exact historical lattice in a private memo cell, outside its value; no weak references or global table.
2. **Stage 6B — Derivation Typing & Monolith Split (`packages/derivation/`):**
   - Immediately after `DerivationSchemas` validates a citizen against its published schema, parse it *once* into a closed union of slotted dataclasses (`ParsedRuleArtifact`, `ParsedAttachmentRule`, `RefExpr`, `CollectExpr`, `CompareExpr`, etc.).
   - Pre-compute `referenced_symbols`, `source_sets`, and `required_symbols` on parse, retiring repeated recursive `_iter_ref_names` / `_iter_source_sets` dict walks in `marshal.py` and `package_validation.py`.
   - Replace `marshal.py`'s `@dataclass(frozen=True, init=False)` + `object.__setattr__` pattern with a standard factory constructor.
   - Split giant monolithic files (`presentation_projection.py`, `package_validation.py`, `runner.py`, `findings.py`) into cohesive ~300–600 line modules grouped by responsibility, drastically reducing context-window load when agents navigate or edit them.
   - Rewrite the tests that patch the code this splits (Stage 5's assignment: the two remaining mortgage `compute_currency` ordering patches after #386 retired the three explanation-builder patches; the `production_resolver` / `package_validation` memo counters; the open-run worker's `production_executor.execute_marshaled`) against explicit seams.
   - Topic code in the engine (audit, 2026-12-09): `presentation_projection.py` names 96 distinct `tax.us.2025.*` ids (on 132 lines) and hand-builds per-topic explanations (student loans ~990 lines, mortgage ~1,280, Form 1099-B ~500, Form 1099-K ~400); each topic also has its own recording and review modules in `packages/tax/` (student loans 2,257 lines, Form 1099-K 3,121). Splitting the file should not just move this code: decide, with the Stage 2B design pass and the dynamic-UI direction, whether explanations become declared content or one shared mechanism, so a new topic stops costing 2–3k lines of Python.

#### Stage 6B execution slices (planned 2026-12-18)

**Owner decisions (2026-12-18):**
- **Topic explanations are isolated by topic, not redesigned.** Each topic's explanation builder and its validator move to `packages/derivation/presentation/topics/<topic>.py` behind one shared call interface, with no change in behavior. The Stage 2B pause still decides whether explanations become declared content or one shared mechanism. That work then replaces these modules.
- **The evaluator evaluates typed nodes.** The runner and evaluator read the parsed nodes. Raw citizen dicts remain for checksums, records and output.

**Inventory at base `235428287`** (line counts; "readers" counts modules under `packages/`, `tests/` and `tools/` that import the module):

| File | Lines | Shape | Readers | Private names read elsewhere |
| :--- | ---: | :--- | ---: | :--- |
| `packages/derivation/presentation_projection.py` | 9,123 | 123 top-level definitions; the four topic explanations span about 4034–6764 | 61 | 27 names in 23 test files |
| `packages/derivation/package_validation.py` | 4,364 | `validate_package` is a single 2,474-line function (from 1891), whose body is already numbered passes 1–12 | 105 | 14 names, mostly the expression walkers read by `authorization_closure.py`, plus 3 tests |
| `packages/derivation/runner.py` | 3,458 | `_Run` is a 2,848-line class with 62 methods (from 489) | 96 | `_Run` (20 modules), `_content_id`, `_sorted_pins`, `_value_str`, `_execute` |
| `packages/kernel/findings.py` | 2,238 | 70 top-level definitions | 168 | 11 names: `act_log.py` reads `_CurrentLatticeHolder` and `_apply_project_act`; 5 tests read the rest |
| `packages/derivation/evaluator.py` | 1,639 | `_evaluate` dispatches on the dict `op` | 40 | 3 date and category helpers read by tests |
| `packages/derivation/marshal.py` | 844 | `MarshalledRunContext` (`init=False` + `object.__setattr__`) and its own copy of `_iter_ref_names` | 49 | `_rule_required_symbols` |

Core v1 holds 530 rule and attachment citizens, which use 32 expression ops. The most common are `ref` (2,287 nodes), `category_literal` (1,422), `choose` (943), `categorical_compare` (823) and `compare` (720). The remaining 10 patch sites are listed under the Stage 5 outcome.

**Planner decisions** (apply these; a builder who finds one wrong says so on its PR):
1. **A split moves code without changing it.** No golden, reference output or fixture changes in 6B. `tests/test_reference_outputs.py` passes unchanged in every PR.
2. **The old paths stay as facades.** `presentation_projection.py`, `package_validation.py`, `runner.py`, `evaluator.py` and `packages/kernel/findings.py` keep exporting their public names. They also keep each private name that another `packages/` module imports. In a split PR, a test that imports a moved private name is retargeted to the new module, unless the facade keeps that name for a `packages/` importer, in which case the test's import stays. A facade does not re-export a private name only for tests.
3. **Modules are about 300–600 lines, and none exceeds about 800.** A long function or class is cut into named steps, not moved whole. `validate_package` becomes ordered pass functions over one `_ValidationContext`. The methods of `_Run` become groups of module functions over the run's state, and `_Run` keeps its state and entry points. No mixins: mypyc compiles multiple inheritance only as traits.
4. **Parse point.** `packages/derivation/rule_ast/` parses a schema-valid citizen into frozen, slotted nodes and keeps the raw dict. An op outside the union raises at parse time. `_Run` parses `RunContext.rules` once per run, so fixture-built contexts can keep passing dicts. Parsed forms are reused across runs only if R3's measurement shows parsing costs enough to matter.
5. **New package locations.** `packages/derivation/presentation/`, `packages/derivation/validation/`, `packages/derivation/runner_parts/` (the run's steps; `runners/` keeps the entry points) and `packages/derivation/evaluation/`. The kernel stays flat, so its new modules are `packages/kernel/finding_*.py`.
6. **Testing.** Every PR except 6B-Z changes `packages/derivation/` or `packages/kernel/`, so each one iterates on the inner loop and fast lane, runs `mypy` and the envelope scan, and runs the full local `pytest` once at the end. None of them is docs-only.
7. **Control-plane files** (this plan and `tools/ci-node-durations.json`) change only in the closeout. Any retirement ledger goes to its own file under `docs/archive/stage-6b/`.

**Order:** 6B-0, then 6B-1. After both merge, lanes P, V, R and F run in parallel. Each lane is serial inside, and R3 also waits for F2 and V4. 6B-Z closes the stage. 6B-0 and 6B-1 touch disjoint files but stay serial so that each lane starts from both.

**Lane file boundaries (disjoint):**

| Lane | Owns | PRs |
| :--- | :--- | :--- |
| **P** (presentation) | `presentation_projection.py`, `packages/derivation/presentation/**`, the 23 tests that import its private names, `tests/test_mortgage_borrowing_calculation.py`, `tests/derivation/test_attachment_rule_v11.py` | P1–P4 |
| **V** (validation) | `package_validation.py`, `packages/derivation/validation/**`, `authorization_closure.py`, `marshal.py`, `tests/derivation/test_rule_ast.py` (in V4), `tests/derivation/test_ambiguous_parameter_admission.py`, `tests/test_selection_collect_by_family.py`, `tests/test_frrs_t4_w2_live_integration.py` | V1–V4 |
| **R** (runner) | `runner.py`, `packages/derivation/runner_parts/**`, `reference_runner.py`; in R3 also `packages/derivation/evaluation/**`, `evaluator.py` and the last walker in `packages/derivation/validation/**` (after F2 and V4) | R1–R3 |
| **F** (findings and evaluator split) | `packages/kernel/findings.py`, `packages/kernel/finding_*.py`, the 5 tests that import findings' private names; then `evaluator.py`, `packages/derivation/evaluation/**` and the tests that import evaluator's private names | F1, F2 |

`tests/derivation/test_attachment_rule_v11.py` reads private names from both `presentation_projection` and `package_validation`. Lane P owns edits to it, and lane V leaves `_families_reached` in `package_validation.py`.

**Closeout coordinator:** the lane P thread. Before launching 6B-Z, it checks `gh pr list --state merged` to confirm that all 13 lane PRs merged. It also checks `gh pr list --state open` and `git branch -r` to confirm that no closeout PR or branch exists. If any lane PR is open, unstarted or closed without merging, it stops instead.

##### 6B-0 `[serial]` Memo and worker seams (8 of the 10 remaining patches)
- **Scope:** `packages/derivation/production_resolver.py` (`_validate_once` at :148, `_MEMBER_CACHE_LIMIT` at :200, `_member_candidates` at :319); `packages/derivation/package_validation.py` (only `citizen_checksum` at :409); `packages/derivation/production_executor.py` (the `execute_marshaled` call at :80) and `live.LiveRunObserver` in `packages/derivation/live.py`; tests `tests/test_track1_memos.py` (3 patches), `tests/test_validation_checksum_reuse.py` (3), `tests/test_member_reads_once.py` (1), `tests/helpers/sli_resumption_open_run_worker.py` (its `setattr` at :80), and `tests/helpers/live_run_probes.py` if a probe is needed. Use the idioms already in the repo: an injectable validator and cache limit with production defaults, a checksum observer shaped like `findings.observing_admission`, and a `LiveRunObserver` step between the started record and execution.
- **Out of scope:** moving or splitting code, and the two mortgage `compute_currency` patches (P3).
- **Verify:** the inner loop on the three test modules and `tests/test_sli_correction_resumption.py` (which runs the worker helper); `python3 -m mypy`; full `pytest`; `python3 tools/envelope_scan.py --range origin/main..HEAD`.
- **Done:** `git grep -nE "patch.*(validate_package|_MEMBER_CACHE_LIMIT|citizen_checksum)|setattr\(production_executor" tests` returns nothing, and no production call site passes a seam argument.

##### 6B-1 `[serial]` Parsed rule AST, not yet read by anything
- **Scope:** new `packages/derivation/rule_ast/` (for example `nodes.py`, `parse.py`, `symbols.py`), containing a closed union of frozen, slotted node classes for the 32 ops plus `ParsedRuleArtifact` and `ParsedAttachmentRule`, which keep `raw`. Each parsed citizen carries `referenced_symbols`, `source_sets` and `required_symbols`, plus whatever other node sets the walkers in `package_validation.py` (488–1010, `_rule_expression_nodes` at :1514), `authorization_closure.py` and `marshal._iter_ref_names` (:62) compute. Add a new `tests/derivation/test_rule_ast.py`. Its parity test parses every rule and attachment citizen in `packages/content/` and checks each precomputed set against today's walkers. It also checks that `raw` is the input and that an unknown op raises. Record one unprofiled parse time for the whole core in the PR body.
- **Out of scope:** any consumer, meaning nothing in `packages/` imports `rule_ast` yet.
- **Verify:** `tests/derivation/test_rule_ast.py`; `mypy` (the new package is fully typed with no `Any` in node fields beyond literal values); full `pytest`; envelope scan.
- **Done:** parity holds on every core v1 citizen, every node class is `frozen=True, slots=True`, and each new module is at most 600 lines.

##### P1 `[parallel]` lane P 1/4: presentation scaffolding, walk and calculation view
- **Scope:** create `packages/derivation/presentation/` and move into it the shared helpers (`presentation_projection.py` 100–262), the explanation walk and pins (2744–2944), titles and labels, including the tie-breaker decisions (2945–3478), and the calculation view (3479–4033). Retarget the tests that import `_calculation_view`, `_mortgage_answer_description`, `_leaf_pins`, `_reasons_beside` and `_plain_title_clause` (`_validate_calculation_view`, at :8299, moves in P4).
- **Out of scope:** questions, topics, attachments, model assembly and validation (P2–P4); any change to what is emitted.
- **Verify:** the inner loop on the retargeted tests, `tests/test_reference_outputs.py`, `tests/derivation/test_calculation_view_projection.py` and `tests/derivation/test_explanation_graph.py`; `mypy`; full `pytest`; envelope scan.
- **Done:** `presentation_projection.py` is about 1,450 lines shorter, each new module is at most 600 lines, and the diff moves code without editing bodies (`git diff --color-moved` shows only moves plus import lines).

##### P2 `[parallel]` lane P 2/4: questions and reasons (after P1)
- **Scope:** move 263–2743 into `presentation/questions/`: selection-blocked reasons, `_RosterMembers`, `_StatementQuestions` (576 lines), `_SaleQuestions` (353), `_closure_question_reasons` (a single 666-line function, cut into named steps), statement reasons and the question-group catalog. Retarget the 12 or so tests that import these names (`tests/test_all_questions_at_once.py`, `tests/test_statement_question_labels_walk.py`, `tests/test_presentation_question_groups_v3.py`, …).
- **Out of scope:** changing question wording, ordering or grouping, including the §5a items (line 25b `statementLabel`, spouse questions), which stay for 2B.
- **Verify:** the inner loop on the retargeted tests and the question-group tests; `tests/test_reference_outputs.py`; `mypy`; full `pytest`; envelope scan.
- **Done:** no module exceeds about 800 lines, and the strict `xfail` markers in `tests/test_statement_question_labels_live.py` still xfail.

##### P3 `[parallel]` lane P 3/4: topic modules and the mortgage ordering seam (after P2)
- **Scope:** move the student-loan explanation (4034–5348, less `_mortgage_basis_answers` at 4349–4574, which goes with mortgage), the mortgage explanations (5349–6391), the Form 1099-K explanation (6392–6764) and the Form 1099-B / 8949 pieces (`_f8949_*`) to `presentation/topics/<topic>`. A topic over about 800 lines is a subpackage (`topics/student_loans/`, `topics/mortgage/`) with private helper modules. Each topic exposes the same small interface: build its block from what `build_presentation_model` already holds, and validate it. For 1099-B the interface also covers the Form 8949 attachment-part hooks (sale rows at :7509 and :8765, pinned parts at :8794, part validation at :8974). The model calls the topics through one ordered tuple. The mortgage borrowing explanation receives the current finding ids from its caller instead of calling `compute_currency` itself (today it does so at :5652 and :5660–5661, called from :8121). The caller's `current_ids` at :8094 exists only when mortgage borrowing is adopted, and the explanation returns `None` on the unadopted path, so the caller computes the ids where the explanation runs. `tests/test_mortgage_borrowing_calculation.py` (:1297, :1301) then passes the reversed and ordered ids directly, which retires the last 2 patches. Retarget the topic tests (`tests/test_sli_line21_explanation_data.py`, `tests/test_f1099k_*`, `tests/test_f1098_production_review_repair.py`, `tests/derivation/test_presentation_rule_basis.py`).
- **Out of scope:** declaring explanations as content or merging the topics into one mechanism (2B); changing any emitted block.
- **Verify:** the inner loop on the topic tests and `tests/test_mortgage_borrowing_calculation.py`; `tests/test_reference_outputs.py`; `mypy`; full `pytest`; envelope scan.
- **Done:** `git grep -n "compute_currency" tests | grep patch` returns nothing, and no topic module exceeds about 800 lines. Adding a topic means adding a module plus one tuple entry.

##### P4 `[parallel]` lane P 4/4: attachments, model and validation; facade (after P3)
- **Scope:** move citations and adjustments (6765–7193), attachments (7194–7652, `_resolve_attachment`), `build_presentation_model` (7653–8136, cut into named steps), and validation and projection (8137–9123) into `presentation/`. `presentation_projection.py` becomes the facade: `build_presentation_model`, `validate_presentation_model`, `project_presentation_v1`, `PresentationModelError` and the constants other modules read. Retarget `tests/derivation/test_attachment_rule_v11.py`, the `_validate_calculation_view` test and the `_validate_resolved` tests.
- **Out of scope:** `_validate_legacy_presentation_model`, which moves as it is even if it looks dead (its retirement needs its own evidence); the `tools/presentation_harness/` example renderer (§5a item 10).
- **Verify:** as in P3, plus `tests/test_citation_walk_page_mechanics.py`.
- **Done:** `presentation_projection.py` is at most about 150 lines, and no file under `packages/derivation/presentation/` exceeds about 800.

##### V1 `[parallel]` lane V 1/4: validation helpers out of `package_validation.py`
- **Scope:** move the module-level helper families into `packages/derivation/validation/`: closure and reach (50–360), expression walkers (488–1010), selection checks (1010–1491, `_v13_selection_issues`, reader roles), and expression-node, field-ref binding, category-literal and validation-graph helpers (1492–1890). The result types, checksums and published-package loaders (362–483) stay in `package_validation.py`, along with `_families_reached` (see the lane table). `authorization_closure.py` imports the walkers from their new homes. Retarget `tests/derivation/test_ambiguous_parameter_admission.py` and `tests/test_selection_collect_by_family.py`.
- **Out of scope:** the body of `validate_package` (V2, V3) and retiring walkers (V4).
- **Verify:** the inner loop on `tests/derivation/` validation tests and the retargeted tests; `tests/test_reference_outputs.py`; `mypy`; full `pytest`; envelope scan.
- **Done:** the diff is move-only plus imports, and each new module is at most 600 lines.

##### V2 `[parallel]` lane V 2/4: `validate_package` passes 1–7 (after V1)
- **Scope:** introduce `_ValidationContext`, holding the locals that later passes read (resolved members, fact surface, issue list, and so on). Extract passes 1–7 (1994–3143: fact surface, member checks, input bindings, form-field closure, quantities, same-quantity aggregation, composition obligations, and the core-calculations check at :3079) into ordered functions in `validation/passes_*.py`. Issues must come out in the same order.
- **Out of scope:** passes 8–12 (V3) and walker retirement (V4).
- **Verify:** as in V1, plus the full `tests/derivation/` directory in the inner loop.
- **Done:** passes 1–7 are functions of the context, the issue order is unchanged (the existing issue-code tests pass), and every new module is at most 600 lines.

##### V3 `[parallel]` lane V 3/4: `validate_package` passes 8–12 (after V2)
- **Scope:** extract passes 8–12 (3144–4363: inbound reachability, which is 480 lines and is cut into named steps; the universe guard; the attachment answer encoding guard; unique output ownership; declarative constraints) into ordered functions. `validate_package` becomes the orchestrator.
- **Out of scope:** walker retirement (V4).
- **Verify:** as in V2.
- **Done:** `validate_package` is at most about 150 lines, and `package_validation.py` is at most about 600.

##### V4 `[parallel]` lane V 4/4: consume the AST in validation, closure and marshalling; marshal factory (after V3)
- **Scope:** `validation/**`, `authorization_closure.py` and `marshal.py` read the precomputed sets from parsed citizens (6B-1). Delete the dict walkers whose callers are then gone: both copies of `_iter_ref_names`, `_iter_source_sets`, `_iter_collect_*` and the other `_iter_*` node walkers, except `_iter_link_coverage_nodes`, which `runner.py:973` still imports (R3 retires it). Update `tests/derivation/test_rule_ast.py` so its parity checks no longer compare against deleted walkers; it keeps a check against the expected sets. Replace `MarshalledRunContext`'s `init=False` + `object.__setattr__` with a plain frozen, slotted dataclass minted only through a factory, keeping the guarantee that only `marshal_live_run_context` can mint one (`tests/test_frrs_t4_w2_live_integration.py:289` still raises `TypeError`).
- **Out of scope:** the runner and evaluator (R3); `presentation/`.
- **Verify:** the inner loop on `tests/derivation/`, `tests/test_frrs_t4_w2_live_integration.py` and the `authorization_closure` tests; `tests/test_reference_outputs.py`; `mypy`; full `pytest`; envelope scan. Measure one unprofiled `resolve_production_package` before and after, and put both in the PR body.
- **Done:** `git grep -nE "def _iter_(ref_names|source_sets)" packages` returns nothing, and `git grep -n "object.__setattr__" packages/derivation/marshal.py` returns nothing.

##### R1 `[parallel]` lane R 1/3: run records, helpers, scheduling and selection
- **Scope:** move `InputFinding`, `SourceFact`, `RunContext`, `Publication`, `RunResult` and the module helpers (78–488) into `packages/derivation/runner_parts/`. Move `_Run`'s eligibility and scheduling methods (870–1004) and its selection methods (1005–1500: line 2b selection, v13 selection, `_selection_*`) into module functions over the run state. `runner.py` keeps `_Run`, `run`, `run_and_record`, `append_publications` and every name another package module imports (`_Run`, `_content_id`, `_sorted_pins`, `_value_str`, `_execute`). Those names stay importable from `runner.py`, so the tests that import them (`tests/derivation/test_subject_dispatch.py`, `tests/derivation/test_conditional_multi_dependency.py`, `tests/test_f8949_row_codes_live.py`, `tests/test_sli_circumstance_association_a4_pass2.py`) keep their imports.
- **Out of scope:** `attempt`, attachments, family validation, scoped rules and publication (R2); the evaluator (F2, R3).
- **Verify:** the inner loop on `tests/derivation/` runner tests and `tests/derivation/test_subject_dispatch.py`; `tests/test_reference_outputs.py`; `mypy`; full `pytest`; envelope scan.
- **Done:** `_Run` is about 1,000 lines shorter, each new module is at most 600 lines, and no importer outside lane R changes.

##### R2 `[parallel]` lane R 2/3: attempt, attachments, family validation, scoped rules and publication (after R1)
- **Scope:** move `attempt` (247 lines) and `_attempt_subject_scoped`, attachment attempts (1767–2236 and `attempt_attachment` at 2236, which is 439 lines and is cut into named steps), `_evaluate_family_validation` (229), pairing- and subject-scoped evaluation (2746–2932), and live sources, publication and `finalize_unreached` (2933–3337) into `runner_parts/`.
- **Out of scope:** typed evaluation (R3).
- **Verify:** as in R1, plus `tests/test_attachment_limited_part.py`.
- **Done:** `runner.py` is at most about 600 lines, and no `runner_parts/` module exceeds about 800.

##### F1 `[parallel]` lane F 1/2: split `packages/kernel/findings.py`
- **Scope:** keep in `findings.py` the records, `FindingState`, `apply_act`, `project`, the fold session and the names `act_log.py` imports. Move the admission enforcers (432–897) to `packages/kernel/finding_enforcers.py`, member transitions, horizons, handover and claim refusals (1088–1615) to `packages/kernel/finding_members.py`, and the new-write invariants (1991–2238) to `packages/kernel/finding_new_writes.py`. `_ADMISSION_ENFORCERS` stays the one registry. Retarget the 5 tests that import moved private names (`tests/test_assertion_standing_track0.py`, `tests/test_assertion_standing_integration.py`, `tests/test_nominee_allocation_recording.py`, `tests/test_noncovered_sales_companions.py`, `tests/test_projection_lattice_reuse.py`).
- **Out of scope:** changing any kernel behavior or memo; Stage 6A's seams (`observing_admission`, `observing_projections`, `fold_session`) keep their names and homes.
- **Verify:** the inner loop on `tests/test_incremental_lattice.py` and the retargeted tests; `mypy`; full `pytest` (required for `packages/kernel/`); envelope scan.
- **Done:** `findings.py` is at most about 1,000 lines (moving evidence and standing, 98–360, too would bring it near 750), and each new module is at most 600.

##### F2 `[parallel]` lane F 2/2: split `evaluator.py` (after F1)
- **Scope:** move the evaluator into `packages/derivation/evaluation/`: environment and access log (139–273), collection and causes (436–795), `evaluate` (398) and `_evaluate` (796–1031), coverage, link count and pairing (1032–1283), and arguments, comparison, dates and categories (1284 to the end). `evaluator.py` stays as the facade of its public names (`evaluate`, `EvalBlocked`, `AccessLog`, `Environment`, `PairedSourceRow`, `paired_coverage`, …), which `runner.py`, `subject_dispatch.py`, `pairing_dispatch.py`, `presentation/` and `packages/tax/` import. Retarget the tests that import its private names.
- **Out of scope:** typed nodes (R3).
- **Verify:** the inner loop on `tests/derivation/` evaluator tests; `tests/test_reference_outputs.py`; `mypy`; full `pytest`; envelope scan.
- **Done:** the diff is move-only plus imports, and each module is at most 600 lines.

##### R3 `[parallel]` lane R 3/3: evaluate typed nodes (after R2, F2 and V4)
- **Scope:** `_Run` parses `RunContext.rules` once per run (planner decision 4), and `runner_parts/` and `evaluation/` dispatch on node type instead of `expr["op"]`. The dict entry `evaluate(expr, env, access)` stays for callers outside the runner (`subject_dispatch.py`, `pairing_dispatch.py`, `packages/tax/`); it parses and then evaluates. `reference_runner.py` follows `_Run`. The runner's link-coverage read (`runner.py:973`) moves to the precomputed set, and `_iter_link_coverage_nodes` is deleted.
- **Out of scope:** converting callers outside the runner; reusing parsed rules across runs unless the measurement below shows the need; Stage 7 compilation.
- **Verify:** `tests/test_reference_outputs.py` byte-identical; the inner loop on `tests/derivation/`; `mypy`; full `pytest`; envelope scan. In the PR body, record before and after (unprofiled, same machine): one reference run of a student-loan case, `tests/test_sli_deduction_end_to_end.py` wall time, and the full local suite's wall time and CPU.
- **Done:** `git grep -nE '\["op"\]|get\("op"\)' -- packages/derivation/runner.py packages/derivation/runner_parts packages/derivation/evaluator.py packages/derivation/evaluation` (non-empty at base) returns nothing, or each remaining match is named in the PR body. `git grep -n "_iter_link_coverage_nodes" packages` returns nothing, and the measurements are recorded. A slowdown is reported, not hidden; if one appears, stop for an owner decision before merging.

##### 6B-Z `[serial]` Closeout
- **Scope:** this plan (stage status, Stage 6B measurements, and updating the line citations in §5a items 8 and 10 to the new paths); path citations in `docs/specs/presentation-and-explanations.md`, `docs/specs/rule-language-and-execution.md`, `docs/specs/schemas-and-packages.md`, `docs/glossary.md` and `docs/domain/*.md`; `tools/ci-node-durations.json` imported from the first `main` CI run after the last lane merge; retirement ledgers under `docs/archive/stage-6b/`, if any.
- **Out of scope:** code changes, and Stage 7 work.
- **Verify:** `git diff --check`; envelope scan; `pytest tests/test_ci_gate.py`.
- **Done:** the plan records CI worker-seconds and shard times (against 13,809 worker-s after Stage 4b), local full-suite wall and CPU time, the largest `packages/derivation/` and `packages/kernel/` file sizes, the `dict[str, Any]` count in `packages/derivation/` (579 in `packages/derivation/` and `runners/` at base), and 0 remaining internal patches. It also states the Stage 7 Decision Gate reading.

Stage 6A and Stage 6B run as separate stages, with Stage 4b between them.

**Stage 6B outcome (2026-12-19).** The 15 PRs before this closeout merged: 6B-0 #394, 6B-1 #395, lane P #397, #398, #401, #403, lane V #396, #399, #400, #402, lane R #404, #406, #408, lane F #405, #407. This closeout is the sixteenth. Every split moved code without editing bodies, and `tests/test_reference_outputs.py` passed unchanged in every PR.

- **Facades.** `presentation_projection.py` 9,123 → 54 lines (code in `packages/derivation/presentation/`), `package_validation.py` 4,364 → 304 (`validation/`), `runner.py` 3,458 → 554 (`runner_parts/`), `evaluator.py` 1,639 → 51 (`evaluation/`). `packages/kernel/findings.py` 2,238 → 1,000 lines, with `finding_enforcers.py` (487), `finding_members.py` (552) and `finding_new_writes.py` (294).
- **Parsed AST.** `packages/derivation/rule_ast/` parses each rule expression once per run (`runner_parts/parsed.py`) into frozen, slotted nodes (R3), and validation, closure and marshalling read its precomputed sets (V4). `_iter_ref_names`, `_iter_source_sets`, the other `_iter_*` walkers and `_iter_link_coverage_nodes` are gone. `MarshalledRunContext` is a frozen, slotted dataclass minted by a factory. The runner and evaluator dispatch on node type, not `expr["op"]`. Behavior notes from R3: an op outside the closed union fails at run start; `rule_ast` accepts a `collect` without `source_set`; the runner's link-coverage read moved from `runner.py:973` to `runner_parts/scheduling.py` through `runner_parts/parsed.py`.
- **Internal patches: 0.** `git grep -nE "patch.*(validate_package|_MEMBER_CACHE_LIMIT|citizen_checksum)|setattr\(production_executor" tests` and `git grep -n "compute_currency" tests | grep patch` both return nothing.
- **Largest files after 6B.** `packages/derivation/`: `correction_session.py` 1,793, `entry_loop.py` 1,444, `live.py` 1,099, `subject_dispatch.py` 1,000, `marshal.py` 788, `production_resolver.py` 698. Among `packages/derivation/` modules 6B created, the largest is 662 lines (`presentation/model.py`); the kernel's `findings.py`, which F1 split, stays at 1,000. `packages/kernel/`: `findings.py` 1,000, `facts.py` 983, `finding_members.py` 552. Apart from `findings.py` (F1's target was about 1,000), the files still over 800 lines were outside 6B's list.
- **`dict[str, Any]` in `packages/derivation/`: 579 → 695** (occurrences, `git grep -o`; `runners/` 14 → 14). The count rose. The parsed nodes cover evaluation, but the moved modules keep the dict signatures they had (`runner_parts/` 162, `presentation/` 160, `validation/` 84, `evaluation/` 13, `rule_ast/` 5). Typing those signatures is not in 6B's scope and is open.
- **Parse cost (R3, unprofiled, same machine, before → after).** One reference run of a student-loan case 1.512 s → 1.519 s; a forward run 0.092 s → 0.106 s (the one-time parse of about 8,000 nodes plus `subject_dispatch` parsing per call); `tests/test_sli_deduction_end_to_end.py` 5.60 s → 5.64 s; full local suite 843 s → 830 s wall, 5,861 s → 6,013 s user CPU (+2.6%). The owner accepted this as within expectations, so parsed rules are not reused across runs.
- **Local full suite after 6B** (R3's run on the final code): 830 s (13.8 min) wall, 6,013 s user CPU; Stage 4b closed at 13.6 min and 5,726 s.
- **CI after the last lane merge** (run 50513396253 on `main` at bd98e09, 5,334 tests): **17,009 worker-s** against 13,809 after Stage 4b (+23%), summed shard session 4,550 s, shard jobs 17.1, 20.4, 20.7 and 20.1 min (shards 0–3) on the 4b weights; summed shard user CPU 16,522 s. The run is a single sample on different runners, and its cause is not isolated: R3's measured slowdown is about 3% of CPU, which does not account for +23%. Weights re-imported from this run are in `tools/ci-node-durations.json`. The same run's `quick` job failed on one fast-lane test at 3.1 s against the 3.0 s budget (`tests/test_f1098e_student_loan_interest_track8_explanation.py::ExplanationChainOnV1::test_report_recurses_through_the_route_own_pin_chain`, 0.95 s locally). The budget was not raised. It needs a rerun to tell a slow runner from a regression, and if it recurs it should be made fast or marked `live`.
- **Stage 7 Decision Gate reading.** The gate's stop condition (local full `pytest` under about 60–90 s, and CI clean on 1–2 runners in 3–5 min) is not met: local wall is 830 s, CI is 4 shards at about 20 min, and 6B did not reduce either. Python CPU is still the bottleneck, so the gate points to Stage 7. Whether Stage 7 earns its cost is the owner's call. The typed nodes and the facades are the groundwork it needs, and the largest single share of CI remains `tests/test_incremental_lattice.py`.

**Stage 6A measurements (2026-12-10).** Full local suite (one run each, this machine): 24.8 min wall / 11,975 s user CPU before #369; 18.0 min / 8,330 s after #372; 18.0 min / 8,314 s after #374; 19.2 min / 8,529 s after #375 (about 3% more on a single run; #375's paired node timings were flat or faster, and the full-suite step is within this machine's run-to-run noise but not shown to be noise). 5,342 passed after #375. Internal test patches left: 15 (14 direct calls, plus a worker's `setattr`): Stage 6B 13, Stage 4b 2; the Stage 5 inventory found 84 call sites before its seams. CI run 48529676879 on `main` after #375: **19,356 worker-s** (from 29,221 after #365 and 47,711 before it), 4,898 s summed shard time, shards 18.0, 18.5, 17.1, 28.0 min (shards 0-3) on the post-#365 weights; weights re-imported from that run pack to about 20.2 min per shard. Student-loan family 9,178 → 4,587 worker-s; mortgage module 4,407 → 2,180. `tests/test_incremental_lattice.py` grew from 2,702 to 3,309 worker-s and is now the largest module (17%); its every-prefix oracle steps through #372's fold session, which is the first thing to measure for the harness candidate below.

**Measured costs outside Stage 6A's units (candidates, not yet scheduled).** From the cProfile runs taken while planning 6A (local, `-n 0`; profiler overhead inflates every figure, so each needs an unprofiled measurement before a decision):
- Test harness: `tests/test_incremental_lattice.py`'s every-prefix oracle spent most of its profiled time (about 243 s inclusive) canonicalizing and snapshotting rows in the test code itself; that module was about 9% of CI worker-seconds after #365.
- Kernel: `json_schema._not_json` (`packages/kernel/json_schema.py`, the strictness walk Stage 4 added before every validation) had the largest own time in both profiled live tests (about 3 s each, profiled). It is kernel code and could join 6A.
- Derivation: the reference runner (`packages/derivation/reference_runner.py`) took 8.7 s of a 25.5 s profiled student-loan case, 6.5 s of it under `runner.demand_names`; unprofiled, one reference run was about 1.6 s after #365, so its real share is unmeasured.
Decide on these after 6A, from unprofiled measurements.

**Decision Gate (Mandatory Before Stage 7):**
Re-measure local full `pytest` wall time, CI total CPU, and slowest CI shard wall time.
- **If local full `pytest` is already under ~60–90s** (safely under the 5-min prompt-cache TTL) and **CI runs cleanly on 1–2 runners in <3–5 min**: **stop here** and keep 100% pure interpreted CPython + `jsonschema-rs` with zero C-extension build step.
- **If Python CPU is still a bottleneck:** proceed to Stage 7.

---

### Stage 7 — Optional Selective `mypyc` Accelerator (Part B) & CI Resize

**Goal:** Compile *only* the tight, typed hot core (5–7 modules) as an optional CPython accelerator while keeping `.py` source as the sole authority and resizing CI runners.

**Deliverables:**
1. **Allowlisted Compilation:** Add a minimal `pyproject.toml` / `tools/build_mypyc.py` compiling only the hot core (`packages/kernel/{facts,findings,currency}.py` and the typed derivation inner loop: parsed AST, `evaluator.py`, `marshal.py`, core validation helpers). Keep `packages/tax/`, presentation layers, and tools as pure interpreted Python.
2. **Stale-Binary Guard (Mandatory):** Add a startup check in `tests/conftest.py` (and a clean helper command) that **fails loudly** if any compiled `.so` file is older than its `.py` source—preventing humans or agents from ever testing stale binaries. Keep `.so` and `build/` `.gitignore`d and excluded from `envelope_scan`.
3. **CI Build-Once + Pure-Python Parity Gate:**
   - Compile the 5–7 modules once in CI `precheck` (cached by hash of those files) and pass the compiled artifact to the test runner(s).
   - Keep the `quick` job running **without** `.so` files (pure CPython) to continuously prove compiled and uncompiled execution stay identical.
   - Re-size `.github/workflows/ci.yml` from 4 shards down to 1–2 runners (and drop custom sharding complexity if 1 runner finishes in <3 minutes).
4. **Tail Check:** Re-profile once more to see if non-Python overhead (especially the ~394s headless-Chrome waits in `test_sli_correction_resumption.py` or remaining repeated live-coordinator loops) is now the dominant wall-time contributor, and scope any small follow-up only if warranted.

---

## 5a. Post-Stage 4–7 / Pre-2B Deferred Product & Content Backlog

Items surfaced during Stage 2A-3 and intentionally deferred until the post-4–7 product design pass (Stage 2B) establishes the unified model for questions, findings, facts, and defaults:

1. **Form 1040 line 2b negative-income overage bug (`rule.form1040-line2b.v8.json`):** Introduced in `a43c00982` (core v38, pre-Stage 2A). All three selection branches (`neither`, `legacy`, `new`) use `"when": true`, dropping the `positive_total >= adjustments_total` guard still documented in `form1040.line-2b.form-field.v7.json`. A `$1,200` nominee adjustment against `$1,000` Box 1 interest publishes `-200` on line 2b and lowers line 9 (`50,000 → 49,800`). Guarded by strict `xfail` in `tests/test_schedule_b_interest_adjustments.py::AdjustmentLifecycleCases::test_overage_never_publishes_negative_line2b`.
2. **Unused QDCG answer (`schedule-d-required`):** Still declared in the QDCG vocabulary even though no question asks it and line 16 reads Exception 1 instead. Owner call: remove in the post-4–7 pass.
3. **Asymmetric sale validation:** `record_sale` accepts invalid wash / code-W sales that `correct_sale` refuses.
4. **Reference-corpus coverage gaps:** Zero committed reference returns in `tests/fixtures/reference_outputs/` have positive qualified dividends (line 3a) or answer age/blindness `"yes"`; coverage currently relies solely on retargeted live tests (`QualifiedDividendArithmetic`, `tests/test_age_blindness_asked.py`).
5. **Sale question naming:** Code that names the specific sale in a question only matches retired per-column sale facts (ADR 0092) and never fires on `v1`. Decide whether to delete or extend to per-sale questions.
6. **Spouse identification questions on single returns:** `v1` asks spouse identification questions on every return; unanswered, the two spouse-TIN credit rules (`ctc.spouse-ssn-or-itin-effective`, `odc.spouse-tin-effective`) stay blocked on 912 of 929 reference returns.
7. **Question rationales:** Re-evaluate the 26 `"no"`-is-material questions (~10 absence-phrased reword candidates, ~16 IRS-phrased eligibility tests) in `docs/plans/question-rationale/report.md` once the Stage 2B standing-assumption design is set.
8. **Form 1040 line 25b `statementLabel` drop (`rule.form1040-line25b.v11.json` / `packages/derivation/presentation/questions/statement.py`, `_StatementQuestions.targets`):** `rule.form1040-line25b.v11.json` evaluates `box4-amounts-ready` before `require_paired` and the runner pins that finding with `origin="assertion"`, causing `_StatementQuestions.targets` to fail closed and drop `statementLabel` on line 25b questions. Guarded by strict `xfail` (`_LINE25B_REGRESSION_XFAIL`, 17 cases) in `tests/test_statement_question_labels_live.py` so fixing it will fail loudly and prompt removing the marker.
9. **Schedule 8812 line 18a reads EIC `no-unsupported-situations` on every return (`rule.ctc-sch8812-line-18a`):** Even a childless return with income far above EIC limits blocks Schedule 8812 (and downstream Form 1040 lines 19, 24, 28–37) until `eic.no-unsupported-situations` is answered, even though EIC itself would not ask it there. Candidate over-asking to settle in the Stage 2B question/defaults pass.
10. **Example citation-walk HTML renderer skips `explanationGraph` on `presentation-model.v1` (`tools/presentation_harness/examples/pages/citation-walk.v1.html:316`):** `sharedSection()` returns `null` when `FIXTURE.schema === "presentation-model.v1"`, while the engine now emits only `presentation-model.v1` (`PRESENTATION_MODEL_VERSION` in `packages/derivation/presentation/shared.py`). The real product page passes; the example-harness variant is guarded by a strict `xfail` in `tests/test_f1099k_box4_withholding_live.py::test_rendered_box4_trace_names_each_colliding_statement_and_its_amount[harness]`.
11. **Broken Form 1099-B Track 0 evidence loader (`docs/phases/engine-breadth/milestones/sale-family-audit-evidence/prototype.py`):** Reads removed `package.core-calculations.v81.json` at import time, breaking `tools/recorded_replay.recorded_lists()` and `tools/reference_outputs.py corpus()`. Decide in the post-4–7 pass whether to retire or retarget the corpus helper.

---

## 6. Handoff Rules for Incoming Agents

- **Do not expand scope across stages.** Finish, measure, independently review, and merge one stage before starting the next.
- **No synthetic shortcuts on real invariants.** Keep data safety (`envelope_scan`), strict schema rejection on published schemas, and delete-and-rerun reproducibility intact at every commit.
- **Measure before and after.** Every performance-affecting stage (Stages 2A, 4, 4b, 6, 7) records local wall/CPU time and CI worker-seconds (summed test time across workers; the summed shard time is a different number) directly in the PR description and updates this plan's status table.
- **Prefer small, readable modules.** Avoid growing any single Python file past ~600–800 lines when refactoring.
