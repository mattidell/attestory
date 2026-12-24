# Simplification & Python Modernization Plan

**Audience:** Owner and incoming execution agents.  
**Status:** Owner-approved direction; Stages 1, 2A, 2B, 4, 5, 6 and 7 done. Stage 2C (logic first) is next, then Stage 3, the owner's walkthrough. The owner has ruled on the first five decisions from Stage 2B ("Owner rulings on Stage 2B"); the rest wait in the "Provisional decisions rolled from" lists under each wave.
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
    G -->|"Yes — skip mypyc"| S2B["Stage 2B: Layered facts, postures and one assumption projector (4 waves)"]
    G -->|"Need more CPU headroom"| S7["Stage 7: 7A algorithms, 7B mypyc, 7C native lab, 7D CI collapse"]
    S7 --> S2B
    S2B --> S2C["Stage 2C: Logic first"]
    S2C --> S3["Stage 3: Owner E2E Walkthrough & Question-Burden Calibration"]
```

| Stage | Status | Primary Lever | Expected Effort | Main Payoff |
| :--- | :--- | :--- | :--- | :--- |
| **1** | `[x]` Done | Governance, ADR → Living Specs, Lean `AGENTS.md`, retire capsule/statutory tools | 2–4 days | Cuts agent boot tokens ~75%; removes legalistic drag |
| **2A** | `[x]` Done | Pure Pre-1.0 Squash (175→59 schemas, 115→1 core) & full test retargeting (zero tax-behavior change) | Complete | 0 pre-squash version pins; 59 schemas, 1,250 content files; tests guard live `v1` package |
| **4** | `[x]` Done | Ceiling probe (CPython vs `jsonschema-rs` vs PyPy) + `jsonschema-rs` swap; refresh CI shard duration weights (carried from 2A) | Complete | Cold registry + package validation 50.1s → 0.58s; shard weights refreshed (§3b) |
| **4b** | `[x]` Done (pilot #378–#382, browser #384, mortgage #386, goldens #390 and closeout) | Move tax case grids to rule-slice tests and page checks to the view model; one live witness per input path; retire what that makes redundant | 1–2 weeks | CI fell from 19,356 to 13,809 worker-s. Live tests still account for 99.1%, including slow slices marked for the fast-lane budget. |
| **5** | `[x]` Done | Replace `mock.patch` on hot internals with explicit seams | 2–4 days | Less brittle tests; removes #1 blocker to `mypyc` |
| **6** | `[x]` Done (6A PRs #369–#375; 6B PRs #394–#408 and the closeout) | Slotted kernel types, parse-once derivation AST, split 4k–8k monoliths | 2–3 weeks | Dict walkers replaced by one parsed AST, 0 internal patches left, no `packages/derivation/` module split by 6B above 700 lines (the four monoliths are now facades). CI worker-s did not fall (§6B outcome). |
| **7** | `[x]` Done (7A #411–#419; 7B #421–#424, 7B-3 skipped by its rubric; 7C #426–#429, both experiments archived by Gate C; 7D #431–#433 and the closeout) | 7A measurement harness and pure-Python algorithm and cache fixes; 7B hot-boundary typing and selective `mypyc` with a stale-binary guard; 7C native (Rust) ceiling lab behind an automatic per-experiment keep-or-archive gate; 7D test-execution tuning and CI collapse | 3–5 weeks | Local full suite 824.6 → 415.8 s (−52% user CPU), short of the 300 s target; CI at 5,534 worker-s (−61%), with a 15.4 min median wait on 2 standard runners against the 10-min target, then moved back to 4 runners for the shorter wait (owner decision, 2026-12-20); a measured lesson for each technique (`docs/specs/performance.md`) |
| **2B** | `[x]` Done (Wave 2B-1: #439 2B-1a, #440 2B-1b, #441 2B-1d, #442 2B-1c, #443 2B-1e, #444 2B-1f; Wave 2B-2: #446 2B-2a, #447 2B-2b, #448 2B-2c, #449 2B-2d, #450 2B-2e, #451 2B-2f; Wave 2B-3: #453 2B-3a, #454 2B-3c, #455 2B-3b, #456 2B-3d; Wave 2B-4: #458 2B-4c, #459 2B-4a, #460 2B-4f, #461 2B-4b, #462 2B-4e, #463 2B-4d, #464 2B-4g; and the closeouts) | Workspace postures, one layered-fact primitive on both runners, one generic assumption projector; student-loan and mortgage pilot, then the whole return | 27 PRs | Assumptions the person can see, override or turn off replace forced questions. The Stage 3 returns ask 8 to 13 questions before line 37 with defaults on, against 100 to 108 with them off |
| **2C** | `[ ]` Next ([`logic-paper-test.md`](logic-paper-test.md)) | Apply `docs/domain/logic-of-findings.md`: assumptions on by default and recorded as findings, completeness questions dropped, a logic review in every milestone | Six changes | The product concludes what it can from what it has, and says what it rests on |
| **3** | `[ ]` Waits for 2C (workspaces in `packages/sample_data/stage3/`) | Owner E2E walkthrough on 2–3 realistic scenarios | 1–2 hours (owner) | Calibrates standing-assumption UX & question burden before 1.0 |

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

### Stage 2B — Layered Facts, Workspace Postures and One Assumption Projector

**Goal:** A return computes as soon as its documents are in, on standing defaults the person can see, pin, override item by item, or turn off. Granular questions stay, organized behind higher-level nodes the person answers only when they want to. Everything stays deterministic, declared in content, and explained from what the run recorded.

#### Owner decisions (design pause, 2026-12-20)

1. **Deterministic and downstream of tax obligations.** The 163 input questions stay. Nothing non-deterministic enters the runtime, and no general finance content is added. Plain-language descriptions on nodes are authoring and reading aids (for a person or their own LLM), never runtime inputs.
2. **Two workspace postures, stored as ordinary acts.** *Ordinary defaults* (workspace-wide, overridable per topic or per item) and *source completeness* (workspace-wide across the source families, overridable per family). A result that used a standing default pins the posture finding, so turning a posture off displaces it through ordinary currency, with no special invalidation.
3. **One layered-fact primitive** replaces the "input fact or derived symbol" split behind the hand-written `*-effective` wrappers. A node resolves from (1) its children, with partial zoom-in, (2) a direct shortcut answer on the node, or (3) a standing default, which applies only while the posture is on and no explicit answer supplies the node. An explicit answer always overrides a standing default without conflict. An explicit shortcut that contradicts explicit child answers is an explicit conflict. Tier 1 facts (amounts, filing status, dependents, open judgment calls) never get a standing default. All new contracts are plain JSON Schema data a later Rust port can implement from the spec.
4. **One generic assumption projector** in `packages/derivation/presentation/`, driven by the recorded resolution (`said`, `derived`, `assumed`, `left_with_person`, `conflict`, and the children available to drill into), replaces prose-only `basis` and the per-topic `basis.py` code.
5. **Four waves:** 2B-1 clean ground (§5a items 1–6 and 8–11), 2B-2 the primitive and the projector, 2B-3 the student-loan and mortgage pilot, 2B-4 the whole-return rollout, §5a item 7 and the living docs. The stage ends ready for Stage 3.
6. **Balanced provider rotation** across Claude, Codex, Antigravity and Grok Build, with a cross-family review on every PR and Pipeline-at-Ready on single-parent serial chains (below).
7. **Confirm before superseding** (owner, 2026-12-20, after #436). When a new answer contradicts an explicit answer already on record at another level of the same node, the app knows it at run time. It tells the person which earlier answer the new one would supersede, and records the new answer only once the person confirms. An answer that only replaces a standing default needs no confirmation.

#### Inventory at base `e6e3afa98`

| What | Today | Where |
| :--- | :--- | :--- |
| Input questions | 163. Default classes from `docs/plans/question-rationale/report.md`: 59 scope exclusions, 27 document boxes, 17 closures, 14 per-person eligibility, 10 identity, 4 elections, 2 prior-return, 10 other, and 20 with no default | `packages/content/tax/2025/input-question.*.json` |
| Wrapper rules | 19 wrappers: 18 `*-effective` rules (`selection.mode: exclusive_presence`, an `answered` path, else a default path built from other evidence) and `f1099b.no-sale-box4-effective-presence` (path `explicit`). Their default paths read the 18 `*-current-yes`/`*-current-no` proofs (numeric 1/0 indicators), aggregate evidence (`f1099b.no-sale-box4-effective-presence`) or roster evidence (`ctc.other-dependent-effective`). 110 rules use `exclusive_presence` in all, counting both `rule.*` and `tax.us.2025.rule.*` files | `rule.*-effective*.json`, `rule.*-current-{yes,no}.v1.json` |
| Mortgage wrappers | 5 `*-effective-answer` rules per borrowing inclusion (the local statement answer or the shared borrowing answer; disagreement blocks `DEPENDENCY_INVALID`), read through 10 local and shared count rules | `tax.us.2025.rule.*-effective-answer.json`, `*-local-*-count.json`, `mortgage-shared-*-count.v2.json` |
| Declared defaults | 20 `optional_default` bindings (16 Form 1099-K, 3 Form 1098, `deductions.itemized`), always on, published pinning a parameter with `resolved_input.origin: declared_default`; the value passes through `_value_str` (`runner_parts/helpers.py`), which falls back to Python `str()` for objects | `runner.py` 344–390, `subject_dispatch.py` `_optional_default` (:166) |
| Rule `basis` | 4 rules: `rule.form1040-standard-deduction.v3`, `rule.sli-statement-combined-standing`, `rule.sli-statement-loan-support`, `tax.us.2025.rule.f1098-line8a.v6`. Validation requires `basis` on `plain-case-supported` producers (`validation/walkers.py` `_basis_issues`, :352), and the topic readers reject its absence | rule-artifact `$defs/basis` |
| Bespoke explanation code | `presentation/topics/student_loans/` 1,183 lines (`basis.py` 188, `said.py` 172); `presentation/topics/mortgage/` 1,504 lines (`basis.py` 240, `borrowing.py` 603); `line21Explanation`, `mortgage*Explanation` and `f1099kStatementExplanation` in `presentation-model.v1` | `packages/derivation/presentation/topics/` |
| Source closure | 49 families. 45 `source-closure-mapping` citizens cover 48 (`f1099b.b4` closes through `rule.closure-check.*`); three grouped mappings (`f1099b.noncovered`, `f8949.no1099b`, `f1099b.code-b`) cover six families, where "no" admits an empty family and "yes" holds until a later member; 4 families are rosters (`ctc.child-roster`, `eic.child-roster`, `odc.child-roster`, `odc.relative-roster`). Closure is read only for an empty family (`evaluation/core.py` `_collect`) | `source_authority.py`, `validation/closure.py`, `marshal.py`, `runner_parts/pins.py` |
| Currency of derived results | `compute_derivation_currency` (`packages/derivation/projection.py`) displaces a derived finding only when a finding it pins is displaced; a superseded horizon or a new member displaces nothing derived unless a pinned finding goes with it | `packages/kernel/currency.py`, `projection.py` `workspace_currency` |
| Runners | The per-rule step `_Run.attempt` (`runner_parts/attempt.py`) is shared; `reference_runner.py` (114 lines) keeps its own demand order through `demand_names` (`runner_parts/scheduling.py`); parity is `tests/derivation/test_portability.py` | `runner.py`, `runner_parts/`, `reference_runner.py` |
| Core v1 republication | Unchanged since 2A-2. A content edit must update the citizen and package checksums in `published-packages.v1.json`, `package_checksum`, the release's `package_registry_sha256` (`packages/sample_data/student_loan_worksheet_integration/publication_surface/releases/`), and the package checksum and bundle bodies in 6 committed act logs (`packages/sample_data/entry_loop_current/`, `sli_correction_t1/`). The package's `members` and `input_bindings` are not sorted. No tool does any of this | `tools/package_successor.py` builds successors only |
| Reference corpus | 929 lists: 764 recorded (775 minus 11 that cannot migrate) and 165 demo; `allowed_differences.json` empty. Records cannot be rebuilt today: `build` calls `tools/recorded_replay.recorded_lists()`, which fails reading the removed `package.core-calculations.v81.json` (§5a item 11) | `tools/reference_outputs.py`, `tests/fixtures/reference_outputs/` |

#### Planner decisions (all of Stage 2B; a builder who finds one wrong says so on its PR)

1. **Posture off is today's product, except for the 20 declared defaults.** An absent posture is off. From 2B-2f the 20 existing declared defaults are gated by the ordinary-defaults posture (decision 9), and every one of the 936 lists uses at least one of them. The seven `demo/coverage` lists added in 2B-1f each publish all 20 with origin `declared_default`. So from 2B-2f, `materialize` gives each list that records no ordinary-defaults act of its own (every list before 2B-4g) `ordinary-defaults` set to `{"default": "off", "overrides": [the three declared-default scopes, "on"]}`. That reproduces today's behavior exactly and keeps every newer standing default off. With that posture, every list keeps its record except for changes a PR names under decision 2. Posture-on behavior is tested below the corpus (decision 10), and 2B-4g adds posture-on lists to the corpus.
2. **Corpus protocol for an intended change.** Run the full corpus with `python3 tools/reference_outputs.py compare --summary` (2B-1a). The summary assigns every changed path to exactly one of five classes, and it fails rather than print a summary with an unclassified path:
   - (a) *producer move*: a row removed and a row added with the same symbol and equal fields;
   - (b) *retired*: a row of a rule the PR retires; a `publications/` entry of a symbol it retires; or a `publications/` entry the PR replaces with an assertion (the ordinary-defaults posture in 2B-2f);
   - (c) *added*: a row of a rule the PR adds, or a `publications/` entry of a symbol it adds (the two posture declared defaults in 2B-2b);
   - (d) *dependency change*: `depends_on` or `missing` changes only by names the PR retires, adds or newly pins (the posture finding that 2B-2f pins on the gated defaults);
   - (e) *value change*: anything else, including any changed `value`, `disposition`, `code`, `guard_result`, `no_groups_selected`, `outcome`, `run` field, line or attachment.

   With posture off, class (e) is allowed only for three things: the PR's named §5a fixes; the shortcut-against-proof conflicts of decision 5; and, in 2B-3c, a mortgage local/shared disagreement whose block code moves from `DEPENDENCY_INVALID` to `LAYER_CONFLICT` with the same lines blocked. The summary gives counts per rule for every class, and before → after values for every path in (d) and (e). The PR body carries the summary, and the reviewer reads (d) and (e) in full against the PR's list before the author runs `refresh`. A refreshed record is the new oracle, so `allowed_differences.json` stays empty at every merge. 2B-1a rewrites the README's allowlist policy to say so.
3. **Schemas and content stay editable in place through Stage 2B** (extended to 1.0 on 2026-12-23, owner ruling 5; §2a: pre-1.0 flexibility holds until after 2B). How the check works: `SchemaRegistry` hashes every `*.schema.json` against its directory's `published.json`. A mismatch raises `published schema was mutated`, so every test that loads the registry fails until the entry changes. `write_manifest` adds entries for new files but refuses to republish a changed entry or drop one. `tests/test_schema_registry.py` tests those mechanisms on a temporary `demo-citizen` directory and never reads the real manifests, so it neither blocks nor checks an in-place edit. **The rule:** a 2B PR changes a `v1` schema in place, with no `v2` file and no version dispatch. Changes are additive (new optional properties, enum values or `$defs`) unless the PR says why. The PR replaces that file's single line in `published.json` with its new `shasum -a 256` and never deletes entries. A new schema file is published with `write_manifest`. Content citizens keep their `(id, version)` when edited, and `tools/republish_core.py` refreshes every checksum that depends on them. **This is a prerequisite:** 2B-1a rewrites the "Schemas" paragraph of `AGENTS.md`, invariant 6's pre-1.0 parenthetical in `docs/design-invariants.md`, and the pre-1.0 paragraph of `docs/specs/schemas-and-packages.md` to cover Stage 2B, before any PR edits a published schema or citizen. Strict additive immutability returns at 1.0.
4. **Postures are two object-valued facts, one per return.** A new `workspace-posture.bundle.json` declares `tax.us.2025.posture.ordinary-defaults` and `tax.us.2025.posture.source-completeness`, keyed on the tax year. Each value is `{"default": "on"|"off", "overrides": [{"scope": <id>, "value": "on"|"off"}]}`, with `overrides` sorted and unique by scope, and `scope` an enum declared in the fact type: topic ids for ordinary defaults, family ids for source completeness. Both bind `optional_default` to a `posture-off` parameter, so an absent posture is visible as a declared default. 2B-2b makes an object-valued declared default publish canonical JSON (`packages/kernel/canonical.py`), never `str()`, on both runners. Every change, whether the workspace switch or one override, is a correction of that one fact. *Why one fact:* displacement spreads only along pins, and a result cannot pin the absence of an override. If an override were a separate fact, adding one would leave earlier defaulted results current. With one fact, every change displaces every result that pinned the posture. **Precedence:** an explicit answer to the item (its shortcut or a child) beats the topic or family override, which beats the posture's `default`. The per-item override is the explicit answer itself, so items need no ids of their own. The input path is `packages/tax/posture_recording.py`. A page control is not in 2B (owner question 2: no page control in 2B).
5. **The layered rule.** `rule-artifact.v1` gains `layered`, which excludes `value` and `selection`. Its fields:
   - `node`: the categorical fact type whose explicit answer is the shortcut, with the node's `qualifies` and `fails` values.
   - `children`: possibly empty. Each child is either a `fact_type` (an explicit answer) or a `symbol` (a helper rule's result; this carries aggregates, rosters, joins such as the SLI inclusion-to-borrowing link, and the numeric proofs). Each child lists its `qualifies` values and `fails` values; any other value, such as `cannot-tell`, is *unresolved*. A symbol child counts as explicit only if its own finding records nothing `assumed`.
   - `combine`, from a closed set: `all`, `any_proves` or `same`.
   - `standing_default` (optional): `{posture, scope, value}`.
   - Plain-language `description`, per node and per child, and `left_with_person`.

   A layered rule may be per-subject. Let G be the children evaluated on explicit answers only:
   - **`all`:** G *fails* if any child fails. It *qualifies* if every child qualifies. It is *unresolved* if a child is unresolved and none fails. Otherwise, including with no children, it is *undetermined*.
   - **`any_proves`:** G qualifies if any child qualifies. Otherwise it is undetermined, even when every child is explicit and none proves.
   - **`same`:** exactly one child, whose value is the node's value. G is undetermined while that child is absent.

   Resolution is the same on both runners, in the shared per-rule step. S is the explicit shortcut answer:

   | S | G | Posture for scope | Result |
   | :--- | :--- | :--- | :--- |
   | answered | undetermined, unresolved, or equal to S | any | S, level `shortcut`; explicit children recorded as `said` |
   | answered | qualifies or fails, and not S | any | blocked `LAYER_CONFLICT`, naming S's finding and the deciding children |
   | absent | qualifies or fails | any | G, level `granular`; the children it read are `said` |
   | absent | unresolved | any | blocked `DEPENDENCY_INVALID`, naming the unresolved child; an explicit answer is never replaced by a default |
   | absent | undetermined | on, and `standing_default` declared | `all`: absent children take their first `qualifies` value (`assumed`) and the node qualifies. `same`: the child is assumed at `standing_default.value`. `any_proves` or no children: `standing_default.value`, with no child assumed. Level `granular` if any child is explicit, otherwise `standing_default`. Pins the posture finding |
   | absent | undetermined | off, or no `standing_default` | blocked `DEPENDENCY_ABSENT`, naming the node and the absent children |

   An input path that follows decision 14 never writes the conflict row: it asks the person to confirm first. The row stays as the honest result for any record that holds both answers anyway, such as an earlier record, an import, or a path that skips the preview. The conflict row applies to every combiner, including `any_proves`. Today the proof-backed wrappers let an answered shortcut win and skip the proof (for example `rule.sli-scope.no-form-2555-effective.v1.json`). Under owner decision 3, an explicit answer is never silently ignored, so a shortcut "no" against a proof from another context becomes `LAYER_CONFLICT`. Each migration PR lists every corpus list where this happens as class (e) and adds a regression case for it.

   "Posture for scope" follows decision 4's precedence. For `all` and `any_proves`, validation requires `standing_default.value` to be the node's `qualifies` value.
6. **Tier guard, in package validation (`validation/passes_layered.py`).** Validation refuses a standing default on:
   - a numeric fact;
   - `tax.us.2025.filing-status`;
   - any fact keyed on a child or relative roster entity (dependents, per-child eligibility, tie-breakers);
   - an identity attribute (age, blindness, SSN validity; the report says these may default only from the same attribute);
   - any elective fact (`nature: elective`; owner question 3: none).

   Source completeness never closes the four roster families. Tier 3 questions get no layered default.
7. **Provenance.** One `resolution` shape: `{node, level, items: [{source, provenance: said|derived|assumed|unresolved|missing, finding_id?}], posture?: {posture, scope, finding_id}, conflict?: {shortcut, children}}`, with `items` sorted by `source`.
   - A published layered result carries it on `derived-finding.v1`.
   - A blocked one carries it on its disposition in `derivation-record.v1`, so `npe-walk.v1` and the projector read what the run recorded and re-evaluate nothing.
   - The posture pin is an ordinary `input` pin (origin `assertion`), so it is a displacement edge.
   - `LAYER_CONFLICT` is a new block code in the derivation record and the npe walk.
   - `presentation-model.v1` gains `assumptionTree`.
   - The 20 existing `optional_default` bindings keep their `declared_default` origin and gain the posture pin (decision 9).
8. **Source completeness lives in closure admission.** The original text said the posture matters only for empty families, because a non-empty family never reads closure. That holds for `collect`, but `require_closed` and `count` ask a non-empty family the same question, so 2B-2c admits any covered family the posture is on for, members or not (Wave 2B-2 outcome). It covers 44 document families: the 48 mapped families minus the 4 rosters. The eligible families are the source-completeness scope enum, and `source-closure-mapping.v1` does not change.
   - **When it admits.** While the posture is on for a family and no explicit closure answer is current on any mapping covering it, the family is admitted as closed. An explicit answer keeps today's semantics, grouped mappings included, and is never a conflict. `refused_families` still drops a family after admission. Only an empty family's result counts as assumed evidence for layered rules.
   - **What the admission records.** `closure_finding_id` is the posture finding, so `runner_parts/pins.py` pins it. The admission also records the horizon it saw, or none if the family has no horizon, and the subtotal's `resolution` records that closure basis `{family, horizon_id}`.
   - **Displacement.** Adding a member displaces no pinned finding. So 2B-2c adds one root to `compute_derivation_currency`, derived from the record: a derived finding whose recorded closure basis is the posture is displaced when either of two things holds. (i) The basis names a horizon that is no longer the family's current one, or names none when the family now has one. (ii) An explicit closure answer covering the family is now current on any mapping, grouped mappings included, even on the same horizon. This is a root, not a new edge kind, so invariant 3's two edges stay.
   - **Stop.** If the current horizon cannot be read from the act log without new kernel state, the builder stops and asks.
9. **The 20 existing declared defaults are gated by the ordinary-defaults posture** (owner, 2026-12-20, owner question 1). They are the 16 Form 1099-K bindings, the 3 Form 1098 bindings and `deductions.itemized`.
   - **Mechanism.** Each `input_bindings` entry with `mode: optional_default` gains `posture_scope`: `f1099k-statement` (16), `f1098-statement` (3) or `itemized-deductions` (1). The runner (`runner.py` 344–390) and `subject_dispatch._optional_default` publish the default only while the posture resolves on for that scope.
   - **Provenance.** The default keeps `resolved_input.origin: declared_default` and its parameter pin. It gains a pin to the posture finding, so turning the scope off displaces it, and a `resolution` with level `standing_default`, so the tree shows it as assumed.
   - **What turning it off means.** The person then answers each of these before its lines compute. For `deductions.itemized`, whose default is 0 (the standard deduction), that means every return asks for its itemized deductions. That burden is accepted (owner, 2026-12-20). The experience layer handles it. It will offer higher-level, simpler questions (the layered rules' shortcuts) in place of a topic's granular ones, and probably further kinds of default toggles, each its own posture the way source completeness is. The engine plan adds no extra questions, wording or special cases to soften posture off.
   - **Scope of the rule.** These grandfathered defaults keep their existing parameters. Three of them are numeric, each with its own meaning:
     - `deductions.itemized` = 0: a return-level assumption, no itemized deductions, so the standard deduction;
     - `f1099k.box4-federal-withholding` = 0: a blank Form 1099-K box 4 means no withholding;
     - `f1098.box9-number-of-properties` = 1: a blank Form 1098 box 9 means one property.

     Validation exempts exactly these three fact types, by id, from decision 6's refusal of numeric standing defaults. 2B-2f found that seven further Form 1099-K bindings (`agreed-item-price`, `buyer-paid-shipping`, `platform-fees`, `purchase-cost`, `refund-amount`, `sales-tax-collected-by-platform`, `seller-paid-shipping`) admit numbers via `oneOf(number, "cannot-tell" | "not-asked")` while defaulting to the non-numeric `"not-asked"` sentinel. Those seven ids are exempted by exact id only when the default is `"not-asked"`, and only from the numeric check; every other tier-guard check still runs. That refusal still applies to layered rules and to any new declared default.
   - **The posture facts themselves** stay ungated: they bind `posture-off`, with no `posture_scope`.
10. **Test layers** (`docs/workflow.md`, "Test layers").
    - Resolution and posture case grids run at the rule slice on both runners (`tests/helpers/rule_slice.py`).
    - What the person sees is asserted on the view model (`tests/helpers/view_model.py`).
    - One live witness covers each input path: recording a posture, a shortcut answer, a child answer, and a closure under posture.
    - Currency claims are checked through `workspace_currency` with real acts, not `compute_currency` alone.
    - Browser tests run on synthetic models with no tax copy.
    - Every PR touching `packages/derivation/` or `packages/kernel/` runs `tests/derivation/test_portability.py` and full `pytest` once at the end. `FAST_LANE_BUDGET_SECONDS` is never raised.
11. **Shared files.** Control-plane files (this plan and `tools/ci-node-durations.json`) change only in closeouts, and ledgers go under `docs/archive/stage-2b/`.
    - **Package composition is scripted.** Members and `input_bindings` change only through `tools/republish_core.py members add|remove` and `bindings add|remove`, whose commands each PR lists in its body. After a rebase, take `origin/main`'s package, replay those commands, then run `republish_core.py` and `refresh`.
    - **Generated files are never hand-merged:** `published-packages.v1.json`, `package_checksum`, the release, the sample act logs, `published.json` lines and `records.json.xz`.
    - "Disjoint" in a `[parallel]` tag means authored files.
12. **Portable contracts.** New contracts use plain JSON (closed enums, sorted arrays, string categories, decimals as today) and carry no Python-only meaning. The combiner definitions and the resolution table go into `docs/specs/rule-language-and-execution.md` verbatim in 2B-2Z.
13. **Conventions.**
    - Branches are `stage-2b/<slot>-<purpose>`, and test commands follow Stage 7 decision 10.
    - Full `pytest`, corpus `compare`/`refresh` and `perf_probe` take the shared heavy-run lock (`mkdir "$(git rev-parse --git-common-dir)/stage7-heavy-run.lock"`).
    - At most three lanes run at once per machine.
    - Performance is reported, not gated: 2B-2b records a `perf_probe.py` A/B, and each closeout records the full local suite.
14. **Supersession preview and confirmation** (owner decision 7). Built in 2B-2e.
    - **Preview by re-running, not by re-implementing.** `packages/derivation/supersession.py` `preview_supersession(state, package, proposed)` takes the current record, the adopted package and a staged submission: one or more proposed answers. It runs the ordinary forward runner twice, once on the record and once on the record with the submission appended. These are hypothetical runs, never published. So a contradiction that reaches a layered rule through helper symbols (for example `sli-scope.no-form-2555-effective` reading a proof built from an EIC answer) is found exactly as the run would find it. No tax logic in Python is involved beyond the shared runner.
    - **Only conflicts the submission takes part in.** The preview selects each `LAYER_CONFLICT` in the second run that is new or changed against the first run and whose `resolution` traces, through pins, to a proposed answer. A conflict that already stood before, and does not involve the submission, is left alone and never offered.
    - **What gets superseded.** The preview follows the opposite side of each selected conflict through pins down to asserted findings (origin `assertion`), deduplicated:
      - A child contradicting a shortcut supersedes the shortcut.
      - A shortcut contradicting children supersedes only the deciding children.
      - A proposed answer contradicting a proof supersedes the asserted answers the proof was derived from.
      - When the opposite side reaches no single retractable answer, the preview marks the conflict `not_retractable` and names the evidence: for example a statement amount, a roster member, an aggregate of several members, or a derived finding with no asserted input. The guard then refuses the submission with that evidence named, so the person changes it at its source. It never guesses which member to remove.
    - **Preview contents.** The result is plain JSON, `supersession-preview.v1`, with:
      - the workspace revision it was computed on;
      - the proposed answers;
      - for each finding to be superseded: its id, fact type, subject keys, value, level, the layered rule involved and the adopted `input-question` sentence;
      - any `not_retractable` conflicts.

      The preview is a response, never held in the workspace, and computes no tax value of its own.
    - **Confirmation.** `packages/tax/answer_supersession.py` wraps the topic recorders, and gives plain input-question answers (such as the `f1098e.no-*` answers, which have no recorder today) a generic `record_answers_durably`.
      - A submission with a non-empty preview is refused with a typed `SupersessionRequired` carrying the preview, unless the caller confirms with both of these: `revision=` equal to the preview's revision; and `supersede=` equal to exactly the preview's finding ids.
      - A stale, partial or other-revision confirmation is refused in the same way, as correction authority refuses a superseded finding id.
      - On confirmation, the recorder stages the submission exactly as it does today. It then stages one retraction (`act-finding-retracted.v1`) per superseded finding that belongs to a different fact, and commits the answers and retractions together in one `ActLog.append_batch`. Recorders already stage and then commit once (`record_f1098_statement_answers_durably` through `_commit`), and each wired recorder gains a `supersede` step before its commit. A superseded finding of the same fact is displaced by the new answer as an ordinary correction.
      - Because the write is one batch, it commits at `append_batch`'s atomic rename. An interruption before the rename leaves the prior revision intact. An interruption after it leaves the whole supersession committed, even if the caller never sees success. Neither outcome leaves a partial supersession. If the person declines, nothing is written.
    - **Boundaries.** The kernel stays generic: it admits contradicting answers, and the layered meaning stays in content and derivation. A standing default is never in a preview. Postures are never superseded this way.

**§5a mapping:** items 1 and 2 → 2B-1b; 3 and 8 → 2B-1d; 4 → 2B-1f; 5 and 10 → 2B-1e; 6 and 9 → 2B-1c; 7 → the 2B-4 lanes, recorded in 2B-4g; 11 → 2B-1a.

#### Order

```mermaid
flowchart TD
    A["2B-1a oracle + republish tools + 2B policy"] --> B["1b line 2b + QDCG"] & C["1c spouse IDs + 8812 18a"] & D["1d sale validation + 25b label"] & E["1e dead sale code + harness"] & F["1f corpus coverage"]
    B & C & D & E & F --> Z1["2B-1Z closeout"]
    Z1 --> P2a["2B-2a contracts"] --> P2b["2B-2b layered runners + postures"] --> P2c["2B-2c source completeness"] --> P2d["2B-2d generic projector"] --> P2e["2B-2e supersession preview + guard"] --> P2f["2B-2f gate the 20 declared defaults"] --> Z2["2B-2Z closeout + specs"]
    Z2 --> S1["3a SLI layered"] --> S2["3b SLI projector"]
    Z2 --> M1["3c mortgage layered"]
    S2 & M1 --> M2["3d mortgage projector"] --> Z3["2B-3Z closeout"]
    Z3 --> R1["4a Schedule 1"] & R2["4b line 2a, W-2G, 1-A, return lines"] & R3["4c direct FTC"] & R4["4d SS benefits"] & R5["4e capital"] & R6["4f credits"]
    R1 & R2 & R3 & R4 & R5 & R6 --> R7["4g sweep + posture-on corpus + Stage 3 scenarios"] --> Z4["2B-4Z closeout + docs"]
```

Waves are serial, and each starts after the previous closeout merges. Each `[parallel]` lane starts from `origin/main` after its prerequisite merges. Under the three-lane cap, launch in this order: Wave 2B-1 starts with 1c, 1d and 1b, then 1e and 1f; Wave 2B-4 starts with 4a, 4c and 4f, then 4b, 4e and 4d.

#### Wave 2B-1 — Clean ground

##### 2B-1a `[serial]` Oracle refresh, core republication tools, and the 2B edit policy (§5a 11)
- **Scope:**
  - **`tools/reference_outputs.py`:**
    - New `refresh` reruns every committed input on this tree and rewrites `records.json.xz`.
    - New `add` appends demo lists' version-free inputs and records.
    - `compare --summary` produces the five classes of decision 2.
    - `corpus()`/`build` stop calling `tools/recorded_replay.recorded_lists()`, because the 764 recorded lists already live in `inputs.json.xz`.
  - **Removed cores:** retire `recorded_lists()` and the v81/v82 Track 0 loaders that read removed cores. Move `docs/phases/engine-breadth/milestones/sale-family-audit-evidence/prototype.py` to `docs/archive/stage-2b/`, along with `rerun_v81.py`, `track0.py` and `probe.py` if `git grep` finds nothing under `tests/` or `tools/` loading them. `audit_harness.py` stays.
  - **New `tools/republish_core.py`:** refreshes every checksum, the release and the sample act logs in the inventory; `members`/`bindings` subcommands (decision 11); `--check` fails on drift.
  - **Tests:** new `tests/test_republish_core.py` and `tests/test_reference_outputs_tool.py`; the latter checks the five classes on synthetic records.
  - **Docs:** `tests/fixtures/reference_outputs/README.md` (refresh and allowlist policy); the decision 3 policy text in `AGENTS.md`, `docs/design-invariants.md` (invariant 6) and `docs/specs/schemas-and-packages.md`.
- **Out of scope:** content, schema or engine changes; any record change.
- **Verify:** `pytest tests/test_republish_core.py tests/test_reference_outputs_tool.py tests/test_reference_outputs.py tests/test_f1099k_box4_withholding_live.py`. `refresh` on the unchanged tree leaves `records.json.xz` byte-identical. `republish_core.py --check` passes. Then `mypy`, fast lane and envelope scan.
- **Done:** nothing under `tools/` reads a removed core, `refresh` is an identity on `main`, `--check` passes, and no instruction file still limits in-place edits to Stage 2A.

##### 2B-1b `[parallel]` Line 2b overage guard; drop the unused QDCG answer (§5a 1, 2)
- **Scope:**
  - `rule.form1040-line2b.v8.json`: restore the `positive_total >= adjustments_total` guard on all three selection branches, as `form1040.line-2b.form-field.v7.json` documents.
  - Remove `tax.us.2025.schedule-d-required` from `qdcg.bundle.json` and from its readers (`tests/helpers/production_shaped_run.py:181`). Confirm that `packages/presentation/pages/citation-walk.v1.html:1506` matches only the `.conclusion` fact.
  - Drop the strict `xfail` on `tests/test_schedule_b_interest_adjustments.py::AdjustmentLifecycleCases::test_overage_never_publishes_negative_line2b`.
  - Republish, then refresh the corpus.
- **Out of scope:** other line 2b behavior; Exception 1 and `schedule-d-required.conclusion`.
- **Verify:** the two test modules plus `tests/test_capital_gain_distributions_line7a_t1_citizens.py`. The corpus summary's class (e) should hold only line 2b rows and lines, plus line 9 on overage lists. `republish_core.py --check`, `mypy`, fast lane and envelope scan.
- **Done:** $1,200 of nominee interest against $1,000 in box 1 leaves line 2b `guard_inapplicable`, and `git grep -n '"tax.us.2025.schedule-d-required"' packages tests` returns nothing.

##### 2B-1c `[parallel]` No spouse IDs on single returns; no EIC question on a childless Schedule 8812 (§5a 6, 9)
- **Scope:**
  - `rule.ctc.spouse-ssn-or-itin-effective.v1.json` and `rule.odc.spouse-tin-effective.v1.json` become inapplicable unless the return is married filing jointly. Confirm that `rule.ctc-spouse-gate.v2.json` and `rule.odc-spouse-gate.v2.json` read them only when there is a spouse.
  - `rule.ctc-sch8812-line-18a.json` reads `eic.no-unsupported-situations` only where the additional child tax credit is reachable. The PR states the guard and its instruction source.
  - Update the tests that asserted the old asks (`git grep -ln "spouse-ssn-or-itin-effective\|odc.spouse-tin-effective\|sch8812.line-18a" tests`).
  - Add a rule-slice grid of single and joint filers, with and without children, on both runners.
  - Republish, then refresh.
- **Out of scope:** spouse questions on joint returns; EIC's own questions; layered rules (2B-4f).
- **Verify:** the targeted tests. Class (e) should hold only the two spouse rules moving from blocked to inapplicable on single-filer lists, and line 18a plus Form 1040 lines 19, 24 and 28–37 releasing on childless lists. Then `mypy`, fast lane and envelope scan.
- **Done:** a single, childless return asks neither question, and the summary matches the expected set.

##### 2B-1d `[parallel]` Symmetric sale validation; line 25b statement label (§5a 3, 8)
- **Scope:**
  - `packages/tax/sale_recording.py`: `record_sale` runs the same declarative family validation and identity-exclusivity checks as `_append_correction`, through one shared helper. Find the sale tests with `git grep -ln record_sale tests`.
  - Line 25b: attribute the statement on the `box4-amounts-ready` path in `_StatementQuestions.targets` (`presentation/questions/statement.py`). Prefer that over reordering `rule.form1040-line25b.v11.json`, since it changes no pin or id.
  - Remove `_LINE25B_REGRESSION_XFAIL` (17 cases) from `tests/test_statement_question_labels_live.py`.
- **Out of scope:** sale correction behavior; other statement labels.
- **Verify:** the two areas' tests. The corpus should show no change if the fix is in presentation; if the rule changes, the summary covers line 25b only, followed by republish and refresh. Then `mypy`, full `pytest` and envelope scan.
- **Done:** one parametrized test shows `record_sale` refusing every sale `correct_sale` refuses, and the 17 cases pass with no marker.

##### 2B-1e `[parallel]` Dead sale-naming code; the example harness (§5a 5, 10)
- **Scope:**
  - Delete `packages/derivation/presentation/questions/sale.py` (400 lines). `_SaleQuestions` matches only the per-column sale facts retired with archived ADR 0092 and never fires on core v1.
  - Remove its uses in `presentation/model.py`, `questions/closure.py`, `questions/closure_walk.py`, `walk.py` (`_SaleQuestionTrace`) and `tests/test_core_v1_gates.py`.
  - In `tools/presentation_harness/examples/pages/citation-walk.v1.html:316`, render `explanationGraph` for `presentation-model.v1`.
  - Drop the strict `xfail` param of `tests/test_citation_walk_page_mechanics.py::test_shared_explanation_disclosure_is_available`.
- **Out of scope:** per-sale question naming (not planned); the product page.
- **Verify:** `pytest tests/test_citation_walk_page_mechanics.py tests/test_core_v1_gates.py tests/derivation/test_explanation_graph.py tests/test_reference_outputs.py`; the full corpus `compare` shows no difference; `mypy`, full `pytest` and envelope scan.
- **Done:** `git grep -n "_SaleQuestions\|_SaleQuestionTrace" packages tests` returns nothing, and the example case passes with no marker.

##### 2B-1f `[parallel]` Corpus coverage: qualified dividends and age or blindness "yes" (§5a 4)
- **Scope:** new `demo/coverage/` builders in `tools/reference_outputs.py` (positive Form 1099-DIV box 1b reaching line 3a and the QDCG worksheet; taxpayer and spouse 65 or older or blind on single and joint returns), appended with `add`; the two `.xz` files; README counts.
- **Out of scope:** existing records; content.
- **Verify:** full `compare`; `pytest tests/test_reference_outputs.py tests/test_reference_outputs_normalize.py`; envelope scan.
- **Done:** the README's nonzero-values table lists line 3a and the age and blindness additions to the standard deduction, each reached by at least two lists, and `compare` is clean.

##### 2B-1Z `[serial]` Closeout
- **Scope:** this plan (§4 status; mark §5a items 1–6 and 8–11 done with PR numbers); `tools/ci-node-durations.json` from the first `main` run after the last lane merges; ledgers.
- **Out of scope:** code.
- **Verify:** `git diff --check`; envelope scan; `pytest tests/test_ci_gate.py`.
- **Done:** every 2B-1 PR is recorded and the weights match that run (zero missing or stale).

**Wave 2B-1 outcome (2026-12-21).** The six lane PRs merged: 2B-1a #439, 2B-1b #440, 2B-1d #441, 2B-1c #442, 2B-1e #443, 2B-1f #444. The ledger is `docs/archive/stage-2b/wave-2b-1.md`. The live corpus is 936 lists (39 `demo/coverage`). §5a items 1–6 and 8–11 are done; item 7 stays with the 2B-4 lanes.

Where the plan was wrong:
- 2B-1c predicted that Form 1040 lines 19, 24 and 28–37 would release on childless lists. No Form 1040 line moves: line 19 reads Schedule 8812 line 14, which is upstream of line 18a. Line 18a follows both Part II-A stops (16b zero, then 16a zero) through two exclusive producers, including the new `rule.ctc-sch8812-line-18a-zero-16b`.
- 2B-1d named `require_paired` ordering on `rule.form1040-line25b.v11.json` as the line 25b label cause. The cause was the `origin == "derived"` check in `_StatementQuestions.targets`; the pin is `origin="assertion"`. The rule is unchanged.
- 2B-1b guarded only `rule.form1040-line2b.v8.json`. `rule.form1040-line2b-rounded.json` is unchanged: declared selection is authorized only on line 2b v8, and no rule reads a producer's disposition.
- 2B-1e's Verify line named `tests/test_core_v1_gates.py`, which that PR deleted because its only test checked the removed gate.

**Open items carried from Wave 2B-1.**
- From 2B-1b, for the assumption projector (2B-2d onward): on a line 2b overage the rounded form line fails closed (blocked, no number), and its `blocked` explanation misdescribes the cause ("constituent interest families are unclosed or their dependencies are missing"). The `guard_inapplicable` explanation is accurate but cannot be reached through the rounded rule.
- From 2B-1a, later cleanup (none of these is on the reference-output path): dead old-core paths in `tools/recorded_replay.py`; the broken `tests/test_f1099b_backup_withholding_v83.py::track0()` loader; five dormant generators (`generate_frrs_t3_fixtures`, `generate_k1_interest_breadth`, `generate_mortgage_borrowing_consumer_successors`, `generate_other_dependents_credit_content`, `generate_ssa_no_activity_content`); historical sale-page pins.

#### Wave 2B-2 — The primitive and the projector

This wave is serial because each PR builds on the contracts and records of the one before.

##### 2B-2a `[serial]` Contracts: layered rules, provenance, conflict and the assumption tree
- **Scope:**
  - **In-place schema edits** (decision 3), with their `published.json` lines:
    - `rule-artifact.v1`: `$defs/layered`, with fact-type and symbol children.
    - `derived-finding.v1`: `resolution`.
    - `derivation-record.v1`: `resolution` on a disposition and `LAYER_CONFLICT`.
    - `npe-walk.v1`: `LAYER_CONFLICT`.
    - `presentation-model.v1`: `assumptionTree`.
    - New `supersession-preview.v1` (decision 14), with positive and negative `demo.*` instances in the contracts test.
  - **`packages/derivation/rule_ast/`** (`nodes.py`, `parse.py`, `symbols.py`): a `layered` node whose required and referenced symbols include the node, its children and the posture. Extend the parity test in `tests/derivation/test_rule_ast.py`.
  - **New `validation/passes_layered.py`**, registered in `validation/passes.py`. It enforces decision 6, the scope enum, `qualifies`/`fails` values in each child's domain, the `standing_default.value` rule, `same` having one child, and one producer per node.
  - **New `tests/derivation/test_layered_contracts.py`:** positive and negative `demo.*` citizens, one per combiner, plus a symbol child, an unresolved child value and a childless node.
- **Out of scope:** runner behavior; core v1 content.
- **Verify:** `pytest tests/derivation/test_layered_contracts.py tests/derivation/test_rule_ast.py tests/test_schema_registry.py tests/derivation/test_language_schemas.py tests/test_reference_outputs.py`; `mypy`; full `pytest`; envelope scan.
- **Done:** every new field validates or fails as declared, every core v1 citizen still validates, and no runner module reads `layered` yet.

##### 2B-2b `[serial]` Layered resolution on both runners; posture facts and their recorder
- **Scope:**
  - **Runners:**
    - New `packages/derivation/runner_parts/layered.py` (decision 5), called from `_Run.attempt` (`runner_parts/attempt.py`).
    - `subject_dispatch.py` handles per-subject nodes, alongside `_optional_default`.
    - `demand_names` and `reference_runner.py` demand the node, then its children, then the posture, in a fixed order.
    - `marshal.py` marshals posture bindings and child symbols.
    - `runner_parts/pins.py` and `publication.py` add the posture pin and the published `resolution`; `finalize.py` and `records.py` add the disposition `resolution` and `LAYER_CONFLICT`.
    - `runner.py` and `runner_parts/helpers.py` publish an object-valued declared default as canonical JSON.
  - **Content and recorder:**
    - `workspace-posture.bundle.json` and the `posture-off` parameter, added through `republish_core.py members`/`bindings`.
    - New `packages/tax/posture_recording.py` (`set_posture`).
  - **Tests:**
    - `tests/derivation/test_layered_resolution.py`: every combiner rule and table row as a case grid on a synthetic slice, both runners.
    - New layered cases in `tests/derivation/test_portability.py`.
    - `tests/test_posture_recording_live.py`: the live witness runs recorder, ActLog, resolution, marshalling, coordinator and saved output. Then a posture correction displaces the default through `workspace_currency`.
  - Republish, then refresh.
- **Out of scope:** layered rules in core v1 (2B-3); closure postures (2B-2c); presentation (2B-2d).
- **Verify:** the new tests; `pytest tests/derivation/test_portability.py tests/test_reference_outputs.py`. The corpus summary should show only class (c): the two posture `publications/` entries on every list. Run `perf_probe.py ab --base origin/main` (`run`, `reference`, `live`) and put the result in the PR body. Then `mypy`, full `pytest` and envelope scan.
- **Done:** every combiner rule and table row passes on both runners with byte-identical findings. `workspace_currency` shows a posture correction displacing every result that pinned the posture. Records are otherwise unchanged.

##### 2B-2c `[serial]` Source completeness in closure admission
- **Scope:**
  - Decision 8, in `packages/derivation/source_authority.py`, `validation/closure.py`, the closure path in `marshal.py` and `evaluation/core.py` (`_collect`), and `runner_parts/pins.py`.
  - The derived-currency root in `packages/derivation/projection.py` (`compute_derivation_currency`).
  - The 44-family scope enum in `workspace-posture.bundle.json`.
  - `presentation/questions/closure.py` shows a posture-closed family's closure question as an assumption, not a block.
  - **Tests:** a rule-slice grid on both runners covering an empty family; one member; explicit yes and explicit no; a grouped mapping's "no" and "yes"; a family with no horizon; a refused family; a family override off; and workspace off. Plus live witnesses, through `workspace_currency`, for the three displacements of a posture-closed run: adding a member; recording an explicit closure answer on the same horizon (single and grouped mapping); and correcting the posture. Republish.
- **Out of scope:** rosters; `rule.closure-check.*`; `presentation/assumptions.py` (2B-2d).
- **Verify:** the new tests; the full corpus `compare` shows no difference with posture off; portability; `mypy`; full `pytest`; envelope scan.
- **Done:** with the posture on, an empty Form 1099-INT family publishes a zero subtotal whose `resolution` records the posture and the horizon. Adding a member, or correcting the posture to off, displaces it in `workspace_currency`. Every explicit closure answer behaves as today.

##### 2B-2d `[serial]` One generic assumption projector
- **Scope:**
  - **New `packages/derivation/presentation/assumptions.py`** (at most 600 lines). For each layered result, it builds an `assumptionTree` node from the recorded `resolution` (the finding's when published, the disposition's when blocked), the pins, and the declared `description` and `left_with_person`.
  - **What a tree node carries:** `said`, `derived`, `assumed` (with the posture scope and finding), `unresolved`, `missing`, `left_with_person`, `conflict` (both sides), the posture-closed families from 2B-2c, and the children to drill into.
  - **Rule `basis`:** it also renders a rule's declared `basis` groups, so one projector covers both.
  - **Wiring:** call it from `presentation/model.py`. `validate_parts.py` and `validate.py` validate the tree and fail loudly. `packages/presentation/pages/citation-walk.v1.html` renders it from constructed nodes.
  - **Open from 2B-1b:** on a line 2b overage the rounded form line is blocked and its `blocked` explanation misdescribes the cause. Carry the producer's disposition through so the person sees the overage, not a missing-family story.
  - **Tests:** new `tests/derivation/test_assumption_tree.py` (view model on the 2B-2b and 2B-2c slices, including a blocked conflict and a blocked missing input), and one browser mechanics test on a synthetic model.
- **Out of scope:** removing topic modules (2B-3).
- **Verify:** the new tests; `tests/test_citation_walk_page_mechanics.py`; `mypy`; full `pytest`; envelope scan.
- **Done:** every provenance class, a conflict and a posture-closed family show on the view model. The tree holds no value the run did not publish or record. `assumptions.py` imports nothing from `presentation/topics/`.

##### 2B-2e `[serial]` Supersession preview and the confirmation guard (after 2B-2d)
- **Scope:**
  - Decision 14: new `packages/derivation/supersession.py` (`preview_supersession`, over the forward runner) and new `packages/tax/answer_supersession.py` (`SupersessionRequired`, the confirmation check, retraction appends, `record_answers_durably`).
  - `presentation/assumptions.py` names, on a conflict node, the answers a confirmation would supersede.
  - **Tests:**
    - `tests/derivation/test_supersession_preview.py` (synthetic slices): a child against a shortcut; a shortcut against deciding children only; an answer against a proof built through a helper symbol, in both directions; several proofs at once; a proof from aggregate evidence (`not_retractable`); an answer that matches; an answer that replaces only a standing default (empty preview); an unresolved child (empty preview); a pre-existing unrelated conflict (left alone); and a batch with two contradictions sharing one superseded finding (deduplicated).
    - `tests/test_answer_supersession_live.py` (live witness): an unconfirmed contradicting answer is refused with the preview and writes nothing; a stale `supersede=` or `revision=` is refused; a confirmed answer leaves no `LAYER_CONFLICT` and the superseded finding displaced in `workspace_currency`; a confirmed batch through a batch recorder stays atomic; an injected interruption before the commit (`tests/helpers/act_log_faults.py`) leaves the log at its prior revision, and one just after the rename leaves the whole supersession current. That is checked for a single answer, a Form 1098 batch, and a supersession with several retractions, including one where the first retraction alone would end the conflict.
- **Out of scope:** wiring topic recorders (2B-3, 2B-4); kernel admission.
- **Verify:** the new tests; portability; `mypy`; full `pytest`; envelope scan.
- **Done:** every case above passes, and `supersession.py` contains no rule evaluation of its own: `git grep -n "evaluation\.\|rule_ast" packages/derivation/supersession.py` shows only runner entry points.

##### 2B-2f `[serial]` Gate the 20 declared defaults by posture (after 2B-2e)
- **Scope:**
  - Decision 9: `posture_scope` on `input_bindings` in `artifact-package.v1` (in place, decision 3, with its `published.json` line), validated in `validation/passes_bindings.py` (the scope is in the posture enum, and the mode is `optional_default`).
  - The three scope ids in `workspace-posture.bundle.json`.
  - The gate and the posture pin in `runner.py`, `subject_dispatch.py` and `runner_parts/pins.py`.
  - The 20 bindings in `package.core-calculations.v1.json`, through `republish_core.py bindings`.
  - `presentation/topics/f1099k.py`'s declared-default reader, plus `assumptions.py`, show the posture.
  - `tools/reference_outputs.py` `materialize` appends the decision 1 posture act only to a list that records no ordinary-defaults act of its own, with a test of both paths.
  - **Tests:** a rule-slice grid on both runners (each scope on, each off, workspace on with one scope off, an explicit answer with the scope off); a live witness that turns `itemized-deductions` off on a W-2 return, sees line 12 block on the itemized amount, answers it and sees it compute; and `workspace_currency` showing the toggle displacing the old default.
  - Republish, then refresh.
- **Out of scope:** new defaults; changing any default's value.
- **Verify:** the new tests. The corpus summary should hold exactly two kinds of change. Class (b): the `publications/` entry of `tax.us.2025.posture.ordinary-defaults` goes, since the posture is now asserted. Class (d): each published gated default's `publications/…/depends_on` gains the posture finding. No consuming row changes, because rows pin the gated default, not the posture. Run `tests/derivation/test_portability.py`, `mypy`, full `pytest` and the envelope scan.
- **Done:** with the materialized posture, every list's values, dispositions and lines are unchanged. With the posture absent, a W-2-only return blocks on `deductions.itemized` and tells the person what is missing.

##### 2B-2Z `[serial]` Closeout and specs
- **Scope:**
  - `docs/specs/rule-language-and-execution.md`: rewrite "Defaults and standing assumptions" to cover layered rules, the combiners and resolution table, postures, the tier guard, `LAYER_CONFLICT` and closure under posture.
  - `docs/specs/presentation-and-explanations.md`: the assumption tree.
  - `docs/specs/act-log-and-currency.md`: a posture is an ordinary fact; how a correction and a member change displace; how a confirmed supersession uses a retraction or a correction.
  - `docs/specs/presentation-and-explanations.md` and `rule-language-and-execution.md`: the supersession preview, and when the conflict row can still appear.
  - This plan and the shard weights.
- **Out of scope:** code; the invariants and glossary (2B-4Z).
- **Verify:** `git diff --check`; envelope scan; `pytest tests/test_ci_gate.py`.
- **Done:** a 2B-3 builder can implement a pilot from the specs alone.

**Wave 2B-2 outcome (2026-12-21).** The six serial PRs merged: 2B-2a #446, 2B-2b #447, 2B-2c #448, 2B-2d #449, 2B-2e #450, 2B-2f #451. The ledger is `docs/archive/stage-2b/wave-2b-2.md`. Core v1 still has no layered tax rule; Wave 2B-3 is the first pilot. The living specs now describe the primitive, the projector, postures, closure under posture, and the supersession preview. Full local suite at 2B-2f: 6,022 passed, 28 skipped, 9,142 subtests passed in 433.30s. CI after 2B-2f is [main run 50941487708](https://github.com/mattidell/attestory/actions/runs/50941487708) at `d11ea1321`: 6,050 tests, 6,622 worker-s, 1,718 s summed shard session, 6,342 s user CPU; shard jobs 8.6, 6.4, 9.7 and 6.9 min (shards 0–3) on the 2B-1 weights. Weights re-imported from this run are in `tools/ci-node-durations.json` (matched 6050 / missing 0 / stale 0).

Where the plan was wrong:
- Decision 8 said source completeness matters only for empty families. `require_closed` and `count` ask a non-empty family the same question, so 2B-2c admits any covered family the posture is on for. Only an empty family's result counts as assumed evidence for layered rules.
- Decision 9 named three numeric declared defaults. Seven Form 1099-K bindings also admit numbers via `oneOf` while defaulting to `"not-asked"`; 2B-2f exempts those exact ids from the numeric check only.

**Provisional decisions rolled from Wave 2B-2** (for post-2B owner review):
- **2B-2a.** The tier guard follows helpers that republish a guarded fact. `all` needs one qualifying and one failing node value; `any_proves` needs one qualifying value. A numeric symbol child cannot be assumed under `all`. `requires` cannot name what the layered block reads. A posture's value schema is decision 4's shape and nothing else. An assumption-tree node names either its `rule` or its `defaultParameter`. A preview's `question` is always present, and null when no adopted question asks the fact. The guard covers decision 6's list only; marital-status facts stay undefaulted by the 2B-4 lanes, not by validation.
- **2B-2b.** The posture bundle is a core entrypoint. The recorder accepts the whole setting and adopts the vocabulary on first use. A helper that depends on a standing assumption cannot contradict an explicit answer. Entity-specific answers stay separate from ordinary collection inputs; disagreeing or unjoinable rows block rather than authorize a default. Multi-producer symbols keep the mutually-exclusive-guard contract. The page got minimal fallback text for `LAYER_CONFLICT`.
- **2B-2c.** The posture closes non-empty families too. Only an empty family's result counts as assumed evidence for layered rules. `resolution` may be only `{closure_basis}`. The view shows assumed closures on published lines.
- **2B-2d.** Synthesized `member-validation` findings with `closure_basis` are not standalone tree nodes. Childless and `any_proves` standing defaults record the node itself under `assumed`. Line 2b overage keeps `blocked` and attaches the field's `guard_inapplicable.explain`. Assumed closures render both on published lines and in the tree.
- **2B-2e.** The preview re-runs with retractions applied until no new conflict appears. Two evidence kinds: `submitted_answer` and `retraction_refused`. An opposite side that rests on any amount or family member is not retractable as a whole. A nested layered result is followed only through what decided it. A per-subject row's subject counts as an answer only when nothing else under that row decides. The Form 1098 batch recorder takes an optional `supersede` step; other topic recorders wait for 2B-3 and 2B-4. The page does not yet render `conflict.supersedes`.
- **2B-2f.** The seven Form 1099-K `"not-asked"` defaults are exempted by exact id, alongside the three grandfathered numeric defaults, while every other tier-guard check still runs. Ungated `optional_default` remains admissible for the two posture facts and for synthetic slices that exercise `optional_default` without postures.

**Open items carried from Wave 2B-2.**
- From 2B-2c: a non-empty family's exact sums or "all" proofs still count as explicit evidence against a shortcut. No current rule does this. 2B-3 should settle it before a layered rule reads such a helper.
- From 2B-2e: the page does not render `conflict.supersedes`.
- From 2B-1, still open: dead old-core paths in `tools/recorded_replay.py`; the broken `track0()` loader; five dormant generators; historical sale-page pins.
- Glossary and invariants still describe standing assumptions as planned (2B-4Z).

#### Wave 2B-3 — Student loan and mortgage pilot

Content PRs (3a, 3c) keep every rule's `basis` and every presentation reader working. The presentation PRs (3b, 3d) retire `basis` together with its validation requirement and its readers, so each PR passes on its own.

##### 2B-3a `[parallel]` lane S 1/2: student loan interest on layered rules
- **Scope:**
  - **The per-statement node.** `tax.us.2025.sli.loan-qualifies` gets a new fact type and a shortcut input question, with `combine: all` and scope `student-loan-interest`. Its children are:
    - the five `f1098e.no-*` answers, as fact-type children;
    - the linked borrowing's enrollment and loan-cost answers, as symbol children. The existing `rule.sli-inclusion-enrollment-answer-count.json` and `rule.sli-inclusion-loan-cost-answer-count.json` publish `shared_key_count`, which cannot tell yes from no, so 3a adds two per-statement helpers that publish the categorical answer: `sli.statement-enrollment-answer` and `sli.statement-loan-cost-answer`. Each follows the statement's single current inclusion to its borrowing and reads presence, then value, as `rule.sli-inclusion-support-reason.json` does. No inclusion means absent, and more than one means `DEPENDENCY_INVALID`. `cannot-tell` stays unresolved.
  - **The scope wrappers.** The four `rule.sli-scope.*-effective` wrappers become layered rules with `any_proves` symbol children over the existing proofs.
  - **Readers.** `rule.sli-worksheet.v7.json`, `rule.sli-statement-loan-support.json` and `rule.sli-statement-combined-standing.json` read the node.
  - **Retirement.** Retire the five `rule.sli-answer-status-*.json` and the replaced wrappers, and copy their `basis` sentences into the node and child declarations; the rules' own `basis` stays until 3b. Ledger `docs/archive/stage-2b/3a-sli.md`.
  - **Tests.** New `tests/test_sli_layered_slice.py` (both runners) covers seven states:
    - posture on: line 21 computes with every child assumed;
    - one child "no": the node fails and the other children are untouched;
    - one child "yes": mixed provenance;
    - a child `cannot-tell`: unresolved;
    - each helper with yes, no, cannot-tell and no answer, and with zero, one and two inclusions;
    - shortcut "yes": `said`;
    - shortcut "yes" with a child "no" already on record: `LAYER_CONFLICT`;
    - recording that child "no" through the SLI recorders while the shortcut "yes" is current: refused with a preview naming the shortcut, then confirmed, leaving the node failed and the shortcut retracted.
    - posture off: today's blocks.

    Retarget the tests that name retired ids, and add one live witness for a child answer. The SLI recorders go through `answer_supersession.py`: in `packages/tax/sli_relationship_recording.py`, `record_submission_durably`, `answer_relationship_claim_durably`, `correct_relationship_claim_durably`, `record_borrowing_answer_durably` and `correct_borrowing_answer_durably`; and `record_answers_durably` for the five `f1098e.no-*` answers and the new shortcut.
  - Republish, then refresh.
- **Out of scope:** `presentation/topics/student_loans/` and `validation/walkers.py` (3b); changing what the relationship-recording chain records, other than routing its recorders through the guard; mortgage.
- **Verify:** new and retargeted tests. The corpus summary should hold only classes (a)–(d) for SLI rows. Class (e) under posture off is allowed only for decision 5's shortcut-against-proof conflicts, each list named in the PR body with a regression case. Then portability, `mypy`, full `pytest` and envelope scan.
- **Done:** all seven states and the helper cases pass on both runners, and `git grep -n "sli-answer-status" packages/content tests` returns nothing.

##### 2B-3b `[serial]` lane S 2/2: the student-loan explanation from the projector (after 3a)
- **Scope:**
  - **Topic code.** In `presentation/topics/student_loans/`, remove the basis and said code in favor of `assumptionTree`: `basis.py`, `said.py`, and whatever in `explanation.py`, `policy.py` and `validate.py` only served them.
  - **`basis` itself.** Remove `basis` from the two SLI rules, and let `validation/walkers.py` `_basis_issues` accept a layered rule's declarations in its place.
  - **`line21Explanation`.** It keeps only what the tree lacks, or its schema property goes if nothing remains. Update its readers in `correction_session.py` (`_line21_section_reasons`, `_line21_view`).
  - **Projector.** Make the changes the pilot needs; this lane owns `presentation/assumptions.py` in Wave 2B-3.
  - **Tests.** New `tests/test_sli_layered_view_model.py` walks five UX steps:
    - defaults on, the line computed and the assumptions visible;
    - one child overridden;
    - a child unresolved;
    - the shortcut answered;
    - an answer against the shortcut: `correction_session.py` returns the supersession preview in its response, shows the earlier answer and its question, and records only after the person confirms;
    - the shortcut against a child already on record, shown as a conflict.

    Retarget the presentation tests that import removed names.
  - Republish.
- **Out of scope:** mortgage; projector redesign beyond the pilot.
- **Verify:** view-model tests; the remaining `tests/test_sli_correction*` live witnesses; page mechanics; the full corpus `compare` (no change); `mypy`; full `pytest`; envelope scan.
- **Done:** the walk reads correctly by meaning, `git grep -n "_sli_support_basis\|_sli_cover_basis\|_sli_collect_said" packages` returns nothing, and `topics/student_loans/` shrinks.

##### 2B-3c `[parallel]` lane M 1/2: mortgage on layered rules
- **Scope:**
  - **The five answers.** The five `tax.us.2025.rule.*-effective-answer.json` become layered rules per borrowing inclusion. The shortcut is the shared borrowing answer and the one child is the statement-local answer (`combine: same`). The PR names each child's source, and the ten local and shared count helpers stay where they are that source. Disagreement becomes `LAYER_CONFLICT` instead of a bare `DEPENDENCY_INVALID`.
  - **Standing defaults.** Scope `mortgage-interest`, with standing defaults only where the 2025 instructions' ordinary case supports one; the PR names each value and its source. There is none for `what-the-money-paid-for`, which is a classification.
  - **Also in scope:** `rule.f1098-scope.mortgage-statement-effective.json`. `tax.us.2025.rule.f1098-line8a.v6` keeps its `basis` until 3d. The three Form 1098 `optional_default` bindings are gated by posture in 2B-2f (decision 9); this PR leaves them as 2B-2f set them.
  - **Tests.** New `tests/test_mortgage_layered_slice.py` through `tests/helpers/mortgage_slice.py`; retarget the mortgage tests that name retired ids; one live witness, including a confirmed supersession. The mortgage recorders (`mortgage_borrowing_review.py` `record_mortgage_borrowing_review_answer` and `correct_mortgage_borrowing_review_answer`; `mortgage_borrowing_recording.py` `record_mortgage_borrowing_claim_durably` and `correct_mortgage_borrowing_claim_durably`; `f1098_statement_recording.py` `record_f1098_statement_answers_durably` and `correct_f1098_statement_answer_durably`) go through `answer_supersession.py`. Ledger.
  - Republish, then refresh.
- **Out of scope:** changing what borrowing recording records, other than routing its recorders through the guard; `presentation/topics/mortgage/` (3d).
- **Verify:** the new and retargeted tests; the corpus summary holds only classes (a)–(d) for mortgage rows, except for decision 5 conflicts, each named with a regression case (local/shared disagreement already blocks today, so a block code moving from `DEPENDENCY_INVALID` to `LAYER_CONFLICT` is one of these); portability; `mypy`; full `pytest`; envelope scan.
- **Done:** local/shared agreement, disagreement (conflict), shortcut only, child only, and posture on and off all pass on both runners.

##### 2B-3d `[serial]` lane M 2/2: mortgage explanations from the projector (after 3b and 3c)
- **Scope:**
  - Retire `presentation/topics/mortgage/basis.py`. Replace `_attach_answer_conflicts` and `_attach_derived_answers` in `borrowing.py` with tree nodes. Slim `borrowing_validate.py` and `interest.py`.
  - Remove `basis` from `tax.us.2025.rule.f1098-line8a.v6`.
  - `mortgageBorrowingExplanation` and `mortgageInterestExplanation` keep only what the tree lacks.
  - View-model tests run 3b's walk for a borrowing, and the mortgage presentation tests are retargeted.
  - Republish.
- **Out of scope:** SLI; the Form 1099-K topic.
- **Verify:** view-model tests; `tests/test_mortgage_borrowing_calculation.py` and the mortgage live witnesses; page mechanics; the full corpus `compare` (no change); `mypy`; full `pytest`; envelope scan.
- **Done:** `basis.py` is gone, the walk reads correctly, and `topics/mortgage/` shrinks.

##### 2B-3Z `[serial]` Closeout
- **Scope:** this plan, including a table naming, for each topic, the test that shows each state of the walk; shard weights; ledgers.
- **Out of scope:** code.
- **Verify:** `git diff --check`; envelope scan; `pytest tests/test_ci_gate.py`.
- **Done:** every 2B-3 PR is recorded, and the weights match the first `main` run after 3d.

**Wave 2B-3 outcome (2026-12-21).** The four PRs merged: 2B-3a #453, 2B-3c #454, 2B-3b #455, 2B-3d #456. The ledgers are `docs/archive/stage-2b/3a-sli.md`, `3b-sli.md`, `3c-mortgage.md`, `3d-mortgage.md` and `wave-2b-3.md`. Student loan interest and mortgage now resolve on layered rules, and both topics explain themselves from the assumption tree. Full local suite at 2B-3d: 6,079 passed, 28 skipped. CI after 2B-3d is [main run 50990097137](https://github.com/mattidell/attestory/actions/runs/50990097137) at `9487111ed`: 6,107 tests, 5,366 worker-s, 1,408 s summed shard session, 5,174 s user CPU; shard jobs 6.6, 5.7, 6.0 and 8.2 min (shards 0–3) on the 2B-2 weights. Weights re-imported from this run are in `tools/ci-node-durations.json` (matched 6107 / missing 0 / stale 0).

The walk, by topic:

| State | Student loan interest | Mortgage |
| --- | --- | --- |
| Defaults on, the line computed and the assumptions visible | `tests/test_sli_layered_view_model.py::Walk::test_defaults_on_computes_the_line_and_shows_what_was_assumed` | `tests/test_mortgage_layered_view_model.py::Walk::test_defaults_on_computes_the_line_and_shows_what_was_assumed` |
| One child overridden | `tests/test_sli_layered_view_model.py::Walk::test_one_child_answered_no_fails_the_node_and_keeps_the_others_assumed` | `tests/test_mortgage_layered_view_model.py::Walk::test_one_statement_answered_no_overrides_only_that_default` |
| A child unresolved | `tests/test_sli_layered_view_model.py::Walk::test_an_unresolved_child_is_named_and_counts_nothing` | `tests/test_mortgage_layered_view_model.py::Walk::test_an_uncertain_answer_is_shown_as_said_and_withholds_the_line` |
| The shortcut answered | `tests/test_sli_layered_view_model.py::Walk::test_the_shortcut_answer_is_shown_as_said` | `tests/test_mortgage_layered_view_model.py::Walk::test_the_borrowing_answer_is_shown_as_said` |
| An answer against the shortcut, saved only after confirmation | `tests/test_sli_layered_view_model.py::ConfirmInTheCorrectionSession::test_an_answer_against_the_shortcut_is_saved_only_after_confirmation` | `tests/test_mortgage_layered_live.py::test_mortgage_recorders_confirm_supersession_and_keep_run_conflict_free` |
| The shortcut against a child already on record, shown as a conflict | `tests/test_sli_layered_view_model.py::Walk::test_a_shortcut_against_a_recorded_child_shows_both_sides` | `tests/test_mortgage_layered_view_model.py::Walk::test_a_borrowing_answer_against_a_statement_answer_shows_both_sides` |

Where the plan was wrong:
- 2B-3c said the ten local and shared count helpers stay where they are the child's source. Layered `combine: same` reads the shared and local fact types directly, so those ten helpers retired.
- 2B-3d asked the mortgage walk to include an unresolved child. Mortgage lists `cannot-tell` with the `fails` values, so that answer is shown as said and withholds line 8a.

**Provisional decisions rolled from Wave 2B-3** (for post-2B owner review):
- **2B-3a.** One inclusion-level categorical result per borrowing question before checking statement coverage. Both complete legacy paths stay with defaults off; the worksheet's remaining exclusions and standing stay separate from the older explanation account. Keyed producers settle before optional categorical collections are read. Durable saves and their review entry points use the existing supersession callback. The four proof-backed scope questions have no standing default. A shortcut settles an unresolved enrollment or cost child; it cannot supply a missing financing relationship or cure a disputed link. Each legacy worksheet path keeps its block code; a standing refusal uses `DEPENDENCY_INVALID`; a remaining exclusion on an otherwise supported statement uses `SLI_UNIVERSAL_COMPONENT_VIOLATION`. The review API accepts the preview step. A missing qualification has one prompt per statement; the tree carries the individual children.
- **2B-3c.** With `mortgage-interest` on, an unanswered mortgage is taken as: you owe it, no one else does, it is the original loan, and no credit certificate was received. With that posture on and a closed, empty Form 1098 family, "no Form 1098 was received" is taken as given. "I can't tell" stays a published answer to the five questions, so it conflicts with a definite answer at the other level. An open family is reported as `SOURCE_SET_UNCLOSED`, not as an invalid child. The save guard also covers the Form 1098 review entry points.
- **2B-3b.** The row no longer shows "older yes stands in for" sentences, "recorded, not used" lines or answer history. A statement counted through its loan record states what the qualification node's declaration takes as given. A `DEPENDENCY_ABSENT` tree node reads "not answered" on the page. The guard is skipped only when the workspace has no adopted package. Loans on one statement that share a name are told apart by what they financed, else by number. The correction page locks its controls, Cancel included, while a confirmation is in flight.
- **2B-3d.** The line 8a limits live in the `qualified` reason description, and for a linked borrowing also in `left_with_person` on the proceeds-use node. A denied, unresolved or withdrawn link no longer calls out a disagreement between the statement answer and the borrowing answer. "Used / not used in line 8a" is dropped for effective answers. Earlier mortgage block versions are no longer read. Answer labels on the single-statement account come from the workspace's recorded fact types. Assumption-tree subjects still show recorded identifiers, not names. The harness copy of the page has no assumption tree, so it no longer shows mortgage conflicts.

**Open items carried from Wave 2B-3.**
- Assumption-tree subjects show recorded identifiers, not names; the statement cards carry the names.
- The page does not render `conflict.supersedes`.
- The dead `F1098_SCOPE_CONTRADICTION` branch on line 12e is left to 2B-4g.
- From 2B-2c: Wave 2B-3 did not settle whether a non-empty family's exact sums or "all" proofs count as explicit evidence against a shortcut. No 2B-3 layered rule reads such a helper. The mortgage scope helper `statement-recorded` counts recorded Form 1098 statements; a non-empty count is recorded-document evidence and conflicts with an explicit "no statement". Exact sums and "all" proofs stay open for 2B-4, especially 2B-4e.
- From 2B-1, still open: dead old-core paths in `tools/recorded_replay.py`; the broken `track0()` loader; five dormant generators; historical sale-page pins.
- Glossary and invariants still describe standing assumptions as planned (2B-4Z).

#### Wave 2B-4 — Whole-return rollout and docs

Each lane does the same work for its area:
- It declares layered rules with standing defaults for the area's Tier 2 questions, using the classes in `rationale.json`.
- It folds the area's `*-effective` wrappers and `*-current-yes/-no` proofs into `any_proves` symbol children. A proof is retired only when no reader remains; otherwise it is left for 4g.
- It settles the area's share of §5a item 7. Absence questions (where `"no"` is material) are absorbed by a standing default or reworded. IRS-phrased eligibility tests keep their wording, with the reason recorded in the ledger.
- Any recorder for the area's answers goes through `answer_supersession.py`.
- It republishes and refreshes, with classes (a)–(d) only. Class (e) under posture off is allowed only for decision 5's shortcut-against-proof conflicts, each list named in the PR body with a regression case.

The lanes share a verify, called *the wave check* below: a rule-slice grid (posture on, posture off, topic override, shortcut, and a conflict where children exist) on both runners; the retargeted tests; the corpus summary; portability; `mypy`; full `pytest`; and the envelope scan.

##### 2B-4a `[parallel]` Schedule 1, Parts I and II
- **Scope:** `schedule1-part1-scope-*` (9) and `schedule1-adjustments-scope-*` (13). Retire `schedule1-adjustments-scope.no-line15-deductible-se-effective.v1`, `…no-line24z-writein-effective.v1` and their proofs. Ledger.
- **Out of scope:** other areas' files; Schedule 1 amounts.
- **Verify:** the wave check.
- **Done:** a W-2-only return with both postures on reaches line 37 with no Schedule 1 question asked, and every assumed item shows in the tree.

##### 2B-4b `[parallel]` Line 2a, W-2G, Schedule 1-A and QBI, and return-level lines
- **Scope:** `line2a-scope-*` (8), `w2g-scope-*`, `schedule1a-*`, `qbi-*`, `schedule2-partii-scope-*`, `lines29-31-scope-*` and `line38-scope-*`. Retire `line2a-scope.f1099int-tax-exempt-effective`. Ledger.
- **Out of scope:** `line26-estimated-payments` and `line36-applied-to-2026` (amounts, Tier 1); other areas.
- **Verify:** the wave check.
- **Done:** a return with Form 1099-INT box 8 reaches line 2a on assumptions.

##### 2B-4c `[parallel]` Direct foreign tax credit scope
- **Scope:** `direct-ftc-scope-*` (23). Retire `direct-ftc-scope.no-schedule2-regular-tax-add-effective.v1`. `direct-ftc-election` gets no standing default (decision 6, owner question 3: none). The "foreign tax creditable" and "16-day holding period" tests keep their wording. Ledger.
- **Out of scope:** Form 1116; other areas.
- **Verify:** the wave check, plus three cases: the election unanswered, declined, and made.
- **Done:** with the election unanswered, the credit blocks and lists the election as left with the person. With an explicit election and the posture on, a Form 1099-DIV box 7 return under the $300/$600 limit computes the credit on assumed scope answers.

##### 2B-4d `[parallel]` Social Security benefits scope (bounded)
- **Scope:** `ss-benefits-scope-*` (10) and `ssa1099-box6`. Retire `ss-benefits-scope.no-form-2555-effective`, `…no-form-4563-effective` and `…no-traditional-ira-deduction-effective` once no reader remains. Ledger.
- **Out of scope:** other areas.
- **Verify:** the wave check.
- **Done:** an SSA-1099 return computes line 6b on assumptions.

##### 2B-4e `[parallel]` Capital gains: Exception 1, Schedule D boundary, sale document boxes
- **Scope:**
  - `exception1-*` (4, all absence questions under §5a item 7).
  - `schedule-d-boundary-*` (5 in all, including the 2 in-class questions).
  - The Form 1099-B and Form 8949 document-box questions (`f1099b-*`, `f8949-no1099b-*`).
  - Retire `f1099b.no-sale-box4-effective-presence.v1`, with its aggregate evidence as a symbol child. Ledger.
- **Out of scope:** sale amounts and sale recording.
- **Verify:** the wave check.
- **Done:** a box 2a-only return takes line 7a with no Exception 1 question asked, and a covered-sale return reaches Schedule D on assumptions.

##### 2B-4f `[parallel]` Credits, return-level only
- **Scope:**
  - **Questions:** the return-level CTC, ODC, EIC and Schedule 8812 scope questions (`ctc-no-puerto-rico-or-4563-exclusion`, `sch8812-line2b-no-form-2555-amounts`, `eic-no-unsupported-situations`).
  - **Wrappers:** fold `ctc.spouse-ssn-or-itin-effective`, `odc.spouse-tin-effective`, `odc.taxpayer-tin-effective`, `odc.no-form-2555-effective`, `eic.not-claimable-as-dependent-effective` and `ctc.other-dependent-effective` into layered rules with `any_proves` symbol children (the roster evidence among them). They get no standing default, because they are identity attributes (decision 6).
  - **Wording:** the citizenship, SSN, main-home, joint-return and `dtb-child-other-will-claim` tests keep their IRS wording.
  - Ledger.
- **Out of scope:** per-child eligibility, rosters, filing status, the marital tests and the tie-breaker, which all keep blocking.
- **Verify:** the wave check.
- **Done:** a single return with one child computes CTC once the Tier 1 child facts are answered, with no return-level scope question asked.

##### 2B-4g `[serial]` Sweep, posture-on corpus, Stage 3 scenarios (after 4a–4f)
- **Scope:**
  - Retire every remaining wrapper and proof with no reader (`git grep` of each id).
  - Add posture-on lists (both postures on, one override, one conflict, one posture-closed family) to the corpus with `add`.
  - Add synthetic `demo.*` workspaces for Stage 3's scenarios (a)–(c) under `packages/sample_data/stage3/`, built by a generator in `tools/` with `--check`.
  - Record the disposition of the 26 questions under item 7 in `docs/plans/question-rationale/report.md`.
- **Out of scope:** new layered rules.
- **Verify:** full corpus `compare --summary`, with classes (b) and (d) only for the retired proofs; the generator's `--check`; `mypy`; full `pytest`; envelope scan.
- **Done:** `git grep -c "exclusive_presence" packages/content/tax/2025` has fallen from 110, with the remaining uses listed and justified in the PR, and each Stage 3 scenario opens on the page with its assumptions visible.

##### 2B-4Z `[serial]` Closeout and living docs
- **Scope:**
  - `docs/design-invariants.md`: invariant 9 covers postures, layered rules and the tier guard.
  - `docs/glossary.md`: add posture, layered rule, shortcut, standing default, zoom-in, `LAYER_CONFLICT` and supersession preview; revise "Basis" and "Standing assumption".
  - Final passes on the 2B-2Z specs.
  - This plan: §4 status, §5a item 7, and a measured snapshot (input questions asked before line 37 on the Stage 3 scenarios with postures off and on, rules retired, local suite and CI).
  - Shard weights.
- **Out of scope:** code.
- **Verify:** `git diff --check`; envelope scan; `pytest tests/test_ci_gate.py`.
- **Done:** no living doc says the primitive is planned, and Stage 3 can start.

**Wave 2B-4 outcome (2026-12-23).** The seven PRs merged: 2B-4c #458, 2B-4a #459, 2B-4f #460, 2B-4b #461, 2B-4e #462, 2B-4d #463, 2B-4g #464. The ledgers are `docs/archive/stage-2b/4a-schedule1.md` to `4g-sweep.md` and `wave-2b-4.md`. Every topic with Tier 2 questions now takes standing defaults by posture, and Stage 3 has four workspaces that open on the page. The corpus is 943 lists, seven of them with a posture on. Full local suite at 2B-4g: 6,251 passed, 28 skipped in 453 s (one of these failed in that run on a named list of codes, was fixed in the test, and passed when its file was rerun). CI after 2B-4g is [main run 51386679659](https://github.com/mattidell/attestory/actions/runs/51386679659) at `8c0d99e7f`: 6,279 tests, 6,984 worker-s, 1,809 s summed shard session, 6,716 s user CPU; shard jobs 9.3, 10.4, 5.9 and 7.5 min (shards 0–3) on the 2B-3 weights. Weights re-imported from this run are in `tools/ci-node-durations.json` (matched 6279 / missing 0 / stale 0).

Where the plan was wrong:
- 2B-4e planned layered rules for capital gains. A layered rule publishes a new symbol, and moving every reader to it dropped answer and question sentences from the page. All but one of those answers are posture-gated declared defaults instead, with an additive `when_recorded` that lets a recorded sale change or withhold the default.
- 2B-4d and 2B-4f planned plain proofs. A proof's zero means both "no" and silence, so a default beside it could contradict what the person said in another topic. Both lanes added helpers that withhold the default in that case.
- 2B-4f needed an engine fix the plan did not foresee: a rule that reads another rule's result only on a condition could block before that result existed. Both runners now wait.
- 2B-4g listed no new defaults. One was needed (the noncovered sale, below).

Two defects 2B-4g found by running whole returns, both fixed in #464:
- A return with a Form 8949 refused to open once source completeness was on. The attachment's finding id commits to its recorded resolution, and the explanation graph had dropped it. Graph nodes now carry the resolution.
- A noncovered sale waited on `schedule-d-boundary.noncovered-in-class`, a fact no question asks. It now takes the same posture-gated default as its siblings.

**Provisional decisions rolled from Wave 2B-4** (for post-2B owner review):
- **2B-4a.** One posture scope, `schedule1`, covers both parts. Lines 15 and 24z take a default although they also have a proof, because a W-2-only return must reach line 37 without them. A "no" beside a proving answer is `LAYER_CONFLICT`. The questions keep their inverted group wording. The 23 class (e) records are the attachment's answer names changing, with every value the same.
- **2B-4b.** Four posture scopes, one per topic. The Form 1099-INT box 8 answer follows source completeness, not ordinary defaults, because it asks whether the statements are complete; an explicit "not complete" does not withhold it while that posture is on. Schedule 1-A, lines 29 to 31 and QBI take defaults although their rationale is weak or moderate, and the tree says what to check. The box 8 conflict is reachable only on a record that skipped admission.
- **2B-4c.** One scope, `direct-ftc`, covers the 23 conditions wherever they are read, including the shared line 17 and Schedule 3 checks. The Schedule A condition assumes the same taxes are not also deducted; that is a check, not an election. The credit election stays asked. The remaining Form 1116 check stays behind the existing amount guard. Each answer has its own `-resolved` symbol. The common recorder is enough, so there is no foreign tax credit recorder.
- **2B-4d.** One scope, `social-security-benefits`, covers nine defaults. The lump-sum election stays asked. Form SSA-1099 box 6 stays a required amount. Pension line 5b and other line 1 income follow ordinary defaults, because their document families are not recorded. The child tax credit exclusion answer withholds both the Puerto Rico and the Form 4563 default, because it does not say which applies. An earned income credit "one of these applies" does not withhold the Form 2555 default, because it covers ten situations.
- **2B-4e.** Declared defaults, not layered rules, for all but the box 4 presence. A recorded fact changes only the default; an answer the person gave still wins against a recorded sale. Box 4 "reported" and both box 4 amounts stay asked. Box 7 defaults to unchecked. "No capital losses" stays "yes" beside a recorded loss sale, since no figure depends on it. A declared default does not pin what was absent, so a first sale recorded later changes the assumption at the next run, not before.
- **2B-4f.** The earned income credit question takes a default although a Form 8862 requirement is known only from an IRS letter; the PR marks this one as most worth a second look. One scope covers both credits. Form 2555 recorded in another topic decides the earned income credit answer, with defaults on or off. "No other dependent" stays asked. `odc.no-form-2555` has no default. An earned income credit "can be claimed" answer now conflicts with a line 12a "no one can claim you". The two spouse rules lost an unread `symbol` label on 15 lists with no filing status. The scheduler fix went into this PR. Question wording is unchanged.
- **2B-4g.** Scenario (c) has two workspaces, because an exception can change a figure or withhold it. The mortgage scenarios link the statement to its borrowing. The workspaces hold the answers no default may supply. `F1098_SCOPE_CONTRADICTION` stays in the schema and page vocabulary though no rule raises it. The noncovered default is new behavior. The line 21 proof stays, because Schedule 1 line 15 reads it.
- **2B-4Z.** Questions are counted from the run's record of what line 37 waited on, not from the page's list (below). The rule that lets `v1` schemas change in place was left as written, although it said "through Stage 2B" (open item 7, settled 2026-12-23).

**Stage 2B outcome (2026-12-23).** All four waves are done (#439 to #464 and the closeouts). A return can compute as soon as its documents and the answers only the person can give are in. Everything else is assumed on a setting the person controls, shown in the assumption tree, and replaced by any answer they give. Elections, filing status, dependents and identity are never assumed. Neither are amounts, except the three grandfathered numeric defaults in decision 9 (such as zero itemized deductions), which the posture now controls. With the corpus posture, the corpus matches the records from before the stage except for the changes the PRs name, and both runners stay byte-identical.

Questions asked before line 37, on the Stage 3 workspaces:

| Workspace | Postures on | Postures off | Off, on the workspace as committed |
| :--- | ---: | ---: | ---: |
| `wages-interest-student-loan` | 13 | 102 | 89 |
| `sales-mortgage` | 9 | 108 | 99 |
| `exception-itemized` | 13 | 101 | 88 |
| `exception-cosigned-mortgage` (line 37 never computes) | 8 | 100 | 92 |

How this was counted:
- **Starting point.** The committed workspaces already hold 17 answers no default may supply (16 for the cosigned mortgage), so with postures on they ask nothing before line 37. The first two columns remove those answers and count each one line 37 waits on as asked. The last column leaves them in.
- **What stays in.** The documents, the mortgage loan details and the links between records stay in. So does the answer that makes each scenario (c) an exception.
- **One count per answer.** With postures on, two of each count are "is this list complete?" answers for the child rosters; with postures off, 35 are completeness answers. The rest are questions, plus answers no adopted question asks: one, 11, none and six with postures off, none with them on. Some questions share a sentence. Counted by distinct sentence there are fewer: 9, 7, 9 and 6 with postures on, and 39, 37, 39 and 34 with them off.
- **How it was run.** This is a simulation, not a count of prompts seen on the page. A script followed what line 37 waited on in the run's record, supplied each missing answer, and ran again until line 37 published. Where the record named only an invalid statement or loan, the script supplied the unanswered student loan or mortgage questions the same run had blocked on. Each answer is the workspace's own, else the value the default had assumed, else the ordinary one ("yes", or zero Form 1099-B withholding). In the three that compute, line 37 and lines 9 to 34 came out the same on and off. A few answers settle others: with postures on, one of the 13 in each student loan return, and with postures off, one to four per return, stop being needed once the rest are in. The cosigned mortgage was counted until nothing was left to ask.
- **Off is not the product before this stage.** It also turns off the 20 declared defaults that were always on.

| Measure | Stage start (`e6e3afa98`) | Stage end (`8c0d99e7f`) |
| :--- | ---: | ---: |
| Rules in the core package | 524 | 599 (24 retired, 99 added) |
| Layered rules (with a standing default) | 0 | 91 (78) |
| Declared defaults gated by a posture | 0 (20 ungated) | 37 |
| Input questions | 163 | 164 |
| Content files using `exclusive_presence` (all rules but the Schedule B attachment) | 111 | 94 |
| Reference corpus | 929 lists | 943 lists |
| Local full suite | 415.8 s (Stage 7) | 453 s, 6,251 passed |
| CI (`verify` on `main`) | 5,534 worker-s (Stage 7) | 6,984 worker-s, slowest shard 10.4 min |

**Open items after Stage 2B**, for the owner first:
1. **A plain Form 1098 gets no mortgage defaults.** They resolve per link between a statement and its borrowing. With one unlinked statement, the most ordinary mortgage case, `f1098-residence-interest-reason` reads the statement's own answers and the person is asked all five questions. Ruled 2026-12-23; the design is not written (see below).
2. Student loan interest still asks five return-level questions with defaults on: the four proof-backed scope questions, and whether the person was legally obligated for the interest. *(Settled 2026-12-23, ruling 4 below.)* Only the dependent question is still asked, unless the standard deduction answer settles it.
3. `odc.no-form-2555` is asked on a return with no dependents, and the six Schedule A boundary questions on a return that takes the standard deduction. No form line waits on either.
4. An explicit answer that replaces a declared default leaves the assumption tree. It shows only among the line's sources.
5. A line blocked by a `LAYER_CONFLICT` further up has no reason sentence of its own, in any topic. The tree shows both answers.
6. A blocked line shows no reason sentences at all when one thing it waits on has no question. The cosigned mortgage workspace shows this on line 37, and so does the sales workspace with postures off. Found while counting questions.
7. *(Settled 2026-12-23.)* The rule that lets `v1` schemas and content change in place said "through Stage 2B". It now says "until 1.0".
8. The assumption tree shows recorded identifiers, not names. The page does not render `conflict.supersedes`.
9. From 2B-2c: whether a family's exact sums or "all" proofs count as explicit evidence against a shortcut has no general rule. Wave 2B-4 used one narrow form: a recorded amount above zero in Form 1099-INT box 8 or Form 1099-B box 4 is evidence, and zero proves nothing.
10. From Wave 2B-1: dead old-core paths in `tools/recorded_replay.py`; the broken `track0()` loader; five dormant generators; historical sale-page pins.

#### Owner rulings on Stage 2B (2026-12-23)

**The principle.** What the product can represent and whether it insists on an answer are separate choices. Whether to assume or ask is a product setting. It need not be settled now, and it must stay reversible: an assumption is worked out on each run and is never saved as something the person said. Owner review is spent on what the model can represent.

1. **A Form 1098 with no loan recorded.** The person is not asked about the qualities of a loan they never recorded, because those questions have nothing to refer to. There are two paths to "this interest qualifies, in whole or in part":
   - *No loan recorded:* one claim about the interest on the statement, that nothing about the loan or home behind it limits the interest. It is a claim of its own, not a summary of smaller answers. Ordinary defaults assume it.
   - *Loan recorded and linked:* the finding is worked out from the loan's own facts.
2. **Earned income credit.** The "none of these situations apply" default stays. Watch the Form 8862 requirement in Stage 3.
3. **Schedule 1-A, lines 29 to 31 and the business income deduction.** The defaults stay.
4. **Student loan interest.**
   - The three foreign-income questions (Form 2555, Form 4563, Puerto Rico or American Samoa) follow Social Security: look for a contrary answer first, then assume.
   - Whether someone claims the person as a dependent stays asked, unless the standard deduction answer settles it.
   - "Legally obligated to pay" is assumed and listed as something to check.
   - *Built.* The `student-loan-interest` setting covers all four defaults (the three foreign-income ones later moved to `income-exclusions`, see "One fact, recorded once"). An answer in another topic that points the other way withholds the foreign-income default and the question is asked. The four Stage 3 returns no longer record these answers and reach the same results.
5. **Editing in place** continues until 1.0. The owner will return to the rule later.
6. **General and specific answers.** The record must stay logically consistent.
   - A specific answer that settles the matter differently replaces the general answer. The product knows when this can happen. It says so when it asks the specific question, and again before it saves.
   - A specific answer that does not settle the matter replaces nothing, and the general answer is used.

**Design list:**
- **The Form 1098 claim in ruling 1.** *Built.* Settled with the owner. Points marked *(design)* follow from the owner's guidance and were not put to the owner one by one.
  - *The question.* "How much of the interest on this statement qualifies for the mortgage deduction?" All of it / Only some / None / I'm not sure. The nine answers an unlinked statement needs today are no longer required.
  - *With no loan recorded.* No answer, with ordinary defaults on: all of it is assumed, and the page lists the usual reasons that could be wrong. "All of it" counts in full and "None" gives $0. "Only some" and "I'm not sure" leave the line waiting and invite the person to record the loan.
  - *With a loan linked.* An assumed "all of it" drops away. The loan's facts reach one of two kinds of result:
    - They settle how much qualifies: all, some or none. That result stands. If the person's general answer disagrees, ruling 6 applies.
    - They do not settle it, because a fact is missing or the product has no rule for the case, such as a refinance. The person's general answer stands, and the page says the amount rests on it. With no general answer, the line waits.
  - *(design)* "Settled as only some" covers facts that show a limit when the product cannot work out the amount: a mortgage credit certificate, interest paid partly by others, or a balance over the debt limit on a loan made after December 15, 2017. "All of it" cannot stand against them, and the line waits. An older loan over the limit settles nothing, because a higher limit may apply to it.
  - *(design)* The statement's own balance and property count are still checked on either path. An answer already on record that points the other way, such as a co-owner outside the return, withholds the assumption.
  - *(design)* Only recorded answers and boxes can contradict the person's general answer. A loan result that rests on an assumption cannot.
  - *(design)* When all nine answers are recorded and only the box 9 property count is blank, those answers decide, with box 9's own default. The whole statement is not assumed over them.
  - *(design)* When a statement waits, the page gives the specific reason where one is on record.
  - *Open.* The "only some" results are cautious in two places. The debt limit applies to the year's average balance (Publication 936), so a box 2 balance a little over the limit can still qualify in full. "Someone else paid some or all" of the interest also covers someone else paying all of it, which is none, not some. Both make the line wait and never add an amount. Ask for the average balance, and split that answer, when partial deductions are built.
  - *Later.* Two or more unlinked statements, and working out a partial deduction.
- **Notice when a question is asked (ruling 6).** *Built.* The product tries each offered answer without saving it, and names the earlier answer each one would replace. It works for any question with listed answers, in every topic and in both directions. The student loan correction page shows it. That page is the only one today where a person answers a question, so a later question page needs only to show the same notice. An amount or a date is checked only when saved.
- **One fact, recorded once.** "Did you file Form 2555?" is one fact about the person's year, but student loan interest, Social Security and the credits each keep their own version, and rules carry answers between them. Record such a fact once and let every topic read it. *Built for the three excluded-income facts.*
  - *Ruling.* Two questions are merged when they ask for the same fact, so one answer is always right for both. Questions that can have different answers stay separate and linked: "*can* someone claim you" and "*is* someone claiming you".
  - *Form 2555, Form 4563, and excluded income from sources within Puerto Rico.* Student loan interest and Social Security read one recorded answer each. The 2025 instructions give both worksheets the same three conditions (pages 31 and 98).
  - *(design)* The Social Security question used to ask whether a resident of Puerto Rico or American Samoa had any income. The instructions ask only about income that is *excluded*, so the shared question does too. A resident whose income is all taxed can now use the worksheet. American Samoa is covered by Form 4563.
  - *(design)* The other-dependents credit checked Form 2555 for Schedule 8812 line 2b, which is about the amounts on the form. It now reads the line 2b answer that the child tax credit reads. With ordinary defaults on, it is therefore assumed with that line, where it used to be asked. The Stage 3 returns record only what no default supplies, so they no longer record this answer.
  - *(design)* One fact has one assumption. The three facts have their own setting, `income-exclusions`, so one topic cannot assume what another asks.
  - *(design)* The child tax credit question about Puerto Rico and Form 4563 stays, as a general answer over two of the facts. Either exclusion settles it. A filed Form 2555 is different: it does not say whether line 45 or 50 has an amount, so the line 2b question is asked.
  - *Not carried over.* An existing workspace's answers to the replaced questions are not read by the new ones. They have to be answered again.
  - *Next.* Social Security numbers valid for work, which the earned income credit and the senior deduction ask separately. The two questions differ on the due date and on the card legend, so the wording has to be settled first.

#### Execution: rotation, effort and baton

Builders rotate across the four live providers, and every review is cross-family.
- **Effort.** `medium` for builds, repairs and first-pass reviews; `high` for 2B-2a and 2B-2b, for both the build and the first-pass review; `low` for re-checks.
- **Grok-sized.** The flag marks a PR that is tightly bounded: at most 30–40 turns, with a clean file scope.
- **Frontier PRs.** The schema and runner PRs (2B-2a, 2B-2b) go to Claude Opus and Codex at `high`.

| PR | Builder (`providerInstanceId` / model) | Reviewer | Grok-sized |
| :--- | :--- | :--- | :---: |
| 2B-1a | `codex` / `gpt-6.3-astra` | `claudeAgent` / `claude-sonnet-5-5` | |
| 2B-1b | `grok` / `grok-4.7` | `codex` | yes |
| 2B-1c | `antigravity` / `gemini-4-neon` | `codex` | |
| 2B-1d | `claudeAgent` / `claude-sonnet-5-5` | `codex` | |
| 2B-1e | `grok` / `grok-4.7` | `antigravity` | yes |
| 2B-1f | `codex` | `antigravity` | |
| 2B-1Z | `grok` | `codex` (`low`) | yes |
| 2B-2a | `claudeAgent` / `claude-opus-5-5` (`high`) | `codex` (`high`) | |
| 2B-2b | `codex` (`high`) | `claudeAgent` / `claude-opus-5-5` (`high`) | |
| 2B-2c | `antigravity` | `codex` | |
| 2B-2d | `claudeAgent` / `claude-sonnet-5-5` | `antigravity` | |
| 2B-2e | `antigravity` | `codex` | |
| 2B-2f | `claudeAgent` / `claude-sonnet-5-5` | `codex` | |
| 2B-2Z | `grok` | `codex` | yes |
| 2B-3a | `codex` | `claudeAgent` / `claude-sonnet-5-5` | |
| 2B-3b | `claudeAgent` / `claude-sonnet-5-5` | `codex` | |
| 2B-3c | `antigravity` | `claudeAgent` / `claude-sonnet-5-5` | |
| 2B-3d | `codex` | `antigravity` | |
| 2B-3Z | `grok` | `codex` (`low`) | yes |
| 2B-4a | `antigravity` | `codex` | |
| 2B-4b | `claudeAgent` / `claude-sonnet-5-5` | `codex` | |
| 2B-4c | `codex` | `claudeAgent` / `claude-sonnet-5-5` | |
| 2B-4d | `grok` | `antigravity` | yes |
| 2B-4e | `claudeAgent` / `claude-sonnet-5-5` | `codex` | |
| 2B-4f | `claudeAgent` / `claude-opus-5-5` | `codex` | |
| 2B-4g | `antigravity` | `claudeAgent` / `claude-sonnet-5-5` | |
| 2B-4Z | `codex` | `claudeAgent` / `claude-sonnet-5-5` | |

Builders: Claude 8, Codex 7, Antigravity 6, Grok 6 (27 PRs). If a provider is out of quota, take the next row's builder and keep the reviewer cross-family.

**Baton Envelope for Stage 2B** (used only when the owner asks to chain; `docs/workflow.md`, "Autonomous multi-PR chaining"):
- **Chain scope and stop:** Waves 2B-1 to 2B-4, stopping after 2B-4Z merges, without starting Stage 3. Stop early on any of:
  - an owner product question the plan does not settle;
  - a corpus difference outside the PR's declared classes;
  - a portability divergence;
  - failing tests.
- **Assigned PR:** one slot from the list above, with its builder and reviewer from the table.
- **Pipeline-at-Ready edges** (single-parent serial): 2B-2a → 2B-2b → 2B-2c → 2B-2d → 2B-2e → 2B-2f, and 2B-3a → 2B-3b.
- **Merge gates** (cut from `origin/main` after merge): the 2B-1a fan-out, the wave starts after each closeout, 2B-3d (two parents), 2B-4g (six parents), and every closeout (each imports shard weights from `main`).
- **Closeout coordinator:** whichever lane merges last claims `mkdir "$(git rev-parse --git-common-dir)/stage-2b-<wave>-closeout.lock"`. Before launching, it confirms with `gh pr list --state merged`, `gh pr list --state open` and `git ls-remote --heads origin` that every wave PR merged and no closeout exists; otherwise it releases the lock and stops.
- **Concurrency:** at most three lanes at once per machine, launched in the order under "Order".

#### Owner questions (all answered 2026-12-20)

1. ~~Should the 20 existing `optional_default` bindings become posture-gated?~~ **Answered yes** (owner, 2026-12-20): decision 9 and 2B-2f.
2. ~~Does Stage 3 need an on-page posture control?~~ **Answered no.** 2B provides the recorder (`set_posture`) and prepared scenario workspaces (2B-4g). A posture switch, simpler higher-level questions and any further kinds of default toggle are later work for the experience layer, informed by Stage 3.
3. ~~May an election take a standing default of "no election"?~~ **Answered no.** Elections stay asked and show as left with the person (decision 6). Invariant 9 and the rule-language spec stand.

**Exit criteria (whole stage):** no invisible default, meaning every operative standing default appears in the derivation record and in `assumptionTree` with its posture pin; run with decision 1's corpus posture, the corpus matches today's records apart from the changes listed above; both runners stay byte-identical; every recorder that writes a layered node's facts asks for confirmation before superseding an explicit answer; independent review confirms Tier 1, Tier 2 and Tier 3 stay separate.

---

### Stage 2C — Logic First

**Goal:** The product concludes what it can from what it has, and says what that rests on. The owner set this direction on 2026-12-24, ahead of the walkthrough.

- **Model:** `docs/domain/logic-of-findings.md`.
- **Specification:** [`logic-paper-test.md`](logic-paper-test.md) has the evidence, what changes, and the order of work. Slice each item into PRs there before building it.
- **Specs and invariants** still describe the code. Change them in the PR that changes the behavior.

---

### Stage 3 — Owner End-to-End Walkthrough & Question-Burden Calibration

**Goal:** Validate the real user experience as Customer Zero before further engineering investment. Waits for Stage 2C, which removes many of the questions it would otherwise measure.

**Deliverables (Owner-Led, ~1–2 hours):**
- Step through **2–3 realistic synthetic end-to-end scenarios** (2B-4g commits them as `demo.*` workspaces under `packages/sample_data/stage3/`):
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

### Stage 7 — Performance Stack: Measure, Algorithms, `mypyc`, Native Lab, CI Collapse

**Goal:** Make local full `pytest` (830 s wall, 6,013 s user CPU after 6B) and CI (4 shards, 17,009 worker-s, 55–78 summed shard-minutes across PRs #390–#408) as fast as the evidence allows, and record a crisp lesson for each technique by measuring it alone against the same oracle. The order runs from cheapest and most transparent to most invasive: fix the algorithms in plain Python first, then compile the typed hot core, then measure a native ceiling, then restructure test execution and CI. Each wave is measured on top of the one before, so the scorecard attributes each gain to one layer.

**Owner decisions (2026-12-19):** four waves, 7A → 7B → 7C → 7D, pushed as far as the evidence goes. Stage 7 is no longer optional. The Decision Gate reading under the Stage 6B outcome stands.

**Targets** (not predictions; the scorecard reports what happened): local full `pytest` under 300 s (the prompt-cache TTL), stretch 90 s; CI `verify` under 10 min on 1–2 runners, stretch 5 min.

#### Stage 7 inventory (profiled 2026-12-19 on `main` at `985f437ee`, Apple Silicon, CPython 3.14.3)

Unprofiled medians on the Track 5 return (`tests/helpers/sli_recording.py`, `Return().plain()`: 339 acts, 538 rules): `findings.project` 34.4 ms, `currency.compute_currency` 0.06 ms, `runner.run` 104.8 ms, `live_coordinate_run` 1,147 ms (11× `runner.run`), `reference_runner.run_reference` 1,520 ms (14.5× `runner.run`). The hotspots below were checked against the source while planning. cProfile shares are inflated by the profiler, so every PR measures unprofiled.

| # | Hotspot | Where | Evidence | Wave |
| :--- | :--- | :--- | :--- | :--- |
| H1 | Every-prefix oracle harness | `tests/test_incremental_lattice.py` `_canonical`/`tree` (:36), `_registry_phase` (:152) | The file is 4,113 of 17,009 CI worker-s (24.2%). 93% of the `acts.blocked.jsonl`/`current` case (110 s local, 428 s CI) is harness: 36.5M `isinstance`, 4.5M `typing.Mapping` and 4.5M `is_dataclass` checks over 80 prefixes, and `_registry_phase` re-canonicalizes every validator schema on every prefix (38.9%). The kernel is under 5%. | 7A-K1 |
| H2 | Sentence splitter | `packages/derivation/presentation/labels.py:87` `_split_sentences` | 36.5% of `live_coordinate_run`. Every character slices `text[index+1:]`, strips it and runs `_AUTHOR_NOTE.match`, but the result matters only at a candidate boundary (`.!?` outside quotes and parentheses, before a space). 4.53M `re.match` calls in 5 runs over the same static titles (`_plain_title_clause` :240). | 7A-D1 |
| H3 | Admission view | `packages/kernel/findings.py:369` `_admission_view_if_declared` | 43.1% of the slowest mortgage test (`tests/test_mortgage_borrowing_calculation.py`, 20.7 s local, 86.4 s CI): 36,714 `compute_currency` calls. Once domain maps are installed, every admission computes the full view before any enforcer looks at it. The docstring says each enforcer still resolves its own view when handed `None`. | 7A-K2 |
| H4 | Repeated full-log projection | `packages/tax/*_recording.py`, `*_review.py` (about 65 `project(` call sites; `sli_relationship_recording.py` 25, `mortgage_borrowing_recording.py` 11) | 156 full-log `findings.project()` calls in the slowest mortgage test. | 7A-K3 |
| H5 | Strictness walk | `packages/kernel/json_schema.py:109` `_not_json` | 11.1% of the slowest mortgage test, 10.4M calls: it builds `(*path, key)` on every node of valid JSON, though the path is only read on failure. | 7A-K2 |
| H6 | Reference-runner diamonds | `packages/derivation/reference_runner.py:42` `resolve` | `ineligible_at` is checked after the rule's `demand_names` are recursed, so shared prerequisites are re-walked: 2.67M `resolve` and 619k `demand_names` calls per run. | 7A-D3 |
| H7 | Linear scans in the forward run | `runner_parts/scheduling.py:153` (`_subject_scheduling_eligible` scans all rules per predecessor name; `is_nominee_aggregate_rule` scans too), `evaluation/categories.py:18` (`_domain_versions` scans every domain key, 616×/run, 15.4% of `runner.run`), `subject_dispatch.py:150–296` (`_fact_version_of` scans `input_bindings`; `_declared_link_operator_names`, `_shared_key_count_fact_types` and `_iter_cds_member_names` still walk expression dicts, 675k calls / 20 runs) | 15% of `runner.run` in scheduling alone. | 7A-D2 |
| H8 | `typing.Mapping` predicates | `packages/derivation/shapes.py` | `isinstance(x, typing.Mapping)` on every predicate: 7.8M `typing.__subclasscheck__` calls in 3 runs. | 7A-D2 |
| H9 | Core rules parsed three times per live run | `authorization_closure.py:148` (`parse_rule` × 533, 15.2% of the live run), `marshal.py:81` (`parse_citizen`), `runner_parts/parsed.py` (about 10–11 ms/run) | The same immutable core v1 citizens. | 7A-D4 |
| H10 | One test, 39 serial live runs | `tests/test_age_blindness_asked.py:249` `test_authority_matrix_and_late_on_the_current_core` | 169.1 s CI in one test function, so xdist cannot spread it. | 7D-1 |

CI noise, measured: worker-s rose 13,809 → 17,009 across 6B, but summed shard-minutes on PRs #390–#408 ranged 55.2–78.4 on GitHub's runner fleet, with the docs-only #391 at 78.4 on identical code. The controlled local CPU change across 6B was +5.0% (+2.6% from R3's per-run parse). **A single CI run is not evidence of a speedup or a slowdown.**

#### Planner decisions (all of Stage 7; a builder who finds one wrong says so on its PR)

1. **Zero behavior change.** No golden, reference output, fixture or emitted byte changes anywhere in Stage 7. Every PR that touches `packages/` passes the whole 929-case corpus, not just the sample: `REFERENCE_OUTPUTS=1 env -u NO_COLOR -u FORCE_COLOR python3 -m pytest tests/test_reference_outputs.py -q` (or `python3 tools/reference_outputs.py compare`), with no new entry in `allowed_differences.json`. It also passes `tests/derivation/test_portability.py`, where both runners must publish byte-identical findings.
2. **Plain CPython stays authoritative** (§2 decision 1, invariant 13). Every accelerator in 7B and 7C is off by default or falls back exactly. The pure path runs in CI on every PR. Compiled or native code is never the only thing that proves a behavior.
3. **Portability holds** (`docs/specs/rule-language-and-execution.md`, "Portability"). The reference runner keeps its own backward, demand-driven traversal. Any memo it gains is local to one `run_reference` call and shares nothing with the forward runner beyond what it already shares (the evaluator, `_Run.attempt`, `demand_names`, `is_eligible`). The sequence of rule attempts stays identical, and the test proves it (7A-D3). A per-run index that is a pure function of the run's fixed inputs (`ctx.rules`, `ctx.input_bindings`, the fact types) only makes a shared helper such as `is_eligible` faster without changing what it returns, so both runners may read it. State that records traversal, meaning which rules were attempted, found ineligible or demanded, stays private to the runner that keeps it.
4. **Admission stays sound.** The kernel may defer work, but it may never skip it on a guess. A deferred currency view is computed from the same prospective state, the first time any enforcer needs it, and at most once per admission. An enforcer may skip a declared pair only when the registry's declared pairs show the act cannot reach it. Refusal messages and their order do not change.
5. **Caches.** A cache lives inside one run, call or fold session, or it is keyed by content (an exact pin or a checksum already computed), never by a global `id()` of a mutable dict. `functools.lru_cache` goes only on pure functions of immutable arguments, returning immutable values. Every cache has a test showing that a changed input misses.
6. **The test oracle keeps its strength.** In `tests/test_incremental_lattice.py` every prefix is still checked and full bytes are still compared, oracle against candidate, through one serializer. A faster serializer emits the same bytes as the old one, and a test shows it. The registry-phase key changes whenever today's canonical bytes would change, including an in-place nested mutation of a registered schema.
7. **Measurement protocol.** Each PR records, in its body, one **lesson row**: technique, layer, workload, before → after median with spread, full local suite wall and user CPU, corpus result, and a one-sentence lesson. Before and after come from `tools/perf_probe.py ab` (7A-0) on the same machine in one session, alternating base and head, with at least 7 repeats. The full suite runs once per PR for regressions, not for attribution. CI numbers are read only at a wave boundary, as the median of 3 full `verify` runs of one revision: the closeout's base on `main`. Runs beyond the first come from re-running all jobs, never "re-run failed jobs", which leaves `verify` reading the first attempt's shard results. Docs-only runs are excluded. A field an older artifact lacks (the CPU model before 7A-0) is reported as unknown, not estimated. A slowdown on the targeted workload, or more than 2% on the full suite, is reported, not hidden. If one appears, stop for an owner decision before merging (as in R3).
8. **One heavy run at a time per machine.** Full `pytest`, the 929-case corpus and `perf_probe` runs take `mkdir "$(git rev-parse --git-common-dir)/stage7-heavy-run.lock"` (the commit-lock idiom; the common dir is shared by every worktree) and remove it after. With the lock held elsewhere, wait. This keeps measurements clean and is why waves run at most **2 parallel lanes**.
9. **Control-plane files** (this plan and `tools/ci-node-durations.json`) change only in each wave's closeout. Retirement ledgers, if any, go to `docs/archive/stage-7/`. `FAST_LANE_BUDGET_SECONDS` is never raised, and lane markers are not moved to hide cost.
10. **Branches and test commands.** Branches are `stage-7a/<slot>-<purpose>` (and `stage-7b/`, `stage-7c/`, `stage-7d/`). In this section, `pytest <args>` means `env -u NO_COLOR -u FORCE_COLOR python3 -m pytest <args> -q --tb=short` (keeping `-n auto` from `pytest.ini`), "fast lane" means `pytest -m "not live"`, "full `pytest`" means the whole suite, `mypy` means `python3 -m mypy`, and "envelope scan" means `python3 tools/envelope_scan.py --range origin/main..HEAD`. Every PR that touches `packages/` iterates on the inner loop and fast lane, runs `mypy` and the envelope scan first, then full `pytest` once at the end. Profiling (`perf_probe.py profile`, and `node:` workloads) runs serially with `-n 0` in its own process. It is evidence, not verification, and does not replace any pytest step.

#### Stage 7 execution chain and baton topology

```mermaid
flowchart TD
    A0["7A-0 perf_probe + Post-6B baseline"] --> K1 & D1
    subgraph LaneK["Lane K (kernel, tax, lattice harness)"]
      K1["K1 lattice harness"] --> K2["K2 lazy admission view + _not_json"] --> K3["K3 tax re-projection"]
    end
    subgraph LaneD["Lane D (derivation)"]
      D1["D1 sentence splitter"] --> D2["D2 indexes + shapes"] --> D3["D3 reference-runner memo"] --> D4["D4 parse once"]
    end
    K3 & D4 --> AZ["7A-Z closeout + re-profile; locks 7B allowlist"]
    AZ --> B0["7B-0 build tool + stale guard"] --> B1["7B-1 compile allowlist as-is"]
    B1 --> B2K["7B-2K type kernel targets"] & B2D["7B-2D type derivation targets"]
    B2K & B2D --> B3["7B-3 CI build-once + pure gate (or skipped by the rubric)"] --> BZ["7B-Z closeout"]
    BZ --> C0["7C-0 lab scaffold + native guard"] --> C1["7C-1 Rust JSON/canonical/SHA-256"] & C2["7C-2 Python bytecode VM"]
    C1 & C2 --> C3["7C-3 Rust VM"]
    C3 --> GC{"Gate C: automatic keep or archive, per experiment"}
    GC --> CZ["7C-Z integrate or archive"] --> E1["7D-1 test splits"] & E2["7D-2 runner tuning"]
    E1 & E2 --> E3["7D-3 CI collapse to fewest standard runners"] --> EZ["7D-Z scorecard + lessons"]
```

- **Waves are serial.** A wave starts only after the previous closeout merges, so each scorecard column measures one layer. Inside a wave, at most two lanes run, each serial inside, with disjoint files.
- **Lane files (7A).** Lane K owns `packages/kernel/**`, `packages/tax/**`, `tests/test_incremental_lattice.py` and the kernel and tax tests it touches. Lane D owns `packages/derivation/**` and `tests/derivation/**`, plus the presentation and runner tests it touches. Neither edits `tools/perf_probe.py`; 7A-0 lands every workload both lanes need. If lane D finds a needed change in `packages/tax/` (the eligibility helpers `is_eligible` imports), it waits for K3 to merge, or says so on its PR. **7B-2:** K owns the allowlisted `packages/kernel/` modules and D the allowlisted `packages/derivation/` modules. **7C:** 7C-1 and 7C-2 run in parallel. 7C-1 owns the crate (`lab/native/**`) and `packages/kernel/canonical.py`. 7C-2 is pure Python under `packages/derivation/` and does not touch the crate. 7C-3 edits the crate after both merge. **7D:** 7D-1 owns test modules; 7D-2 owns `pytest.ini`, `tests/conftest.py`, `tests/helpers/` fixtures and the `setup-python` version in `.github/workflows/ci.yml`; 7D-3 edits `ci.yml` after both. A skipped 7B-3 (the rubric said no) is a valid terminal state, and 7B-Z closes the wave without it.
- **Closeout coordinators.** The lane D thread closes 7A; the 7B-2D thread closes 7B; the 7C-3 thread applies Gate C and closes 7C; the 7D-2 thread closes 7D. Before launching a closeout, the coordinator checks `gh pr list --state merged` for every PR in the wave, and `gh pr list --state open` and `git branch -r` for an existing closeout. If anything is open, unstarted or closed without merging, it stops instead.
- **Stop gates** (owner directive, 2026-12-19). The chain runs 7A through 7D without owner stops. *Gate A* (7A-Z) and *Gate B* (7B-Z) continue automatically, and an accelerator that fails its rubric is kept out of the default path, not escalated. *Gate C* is automatic too: 7C-3 applies the Gate C rubric to 7C-1 and 7C-3 separately and hands explicit keep or archive verdicts to 7C-Z. 7D-3 never uses paid runners: one standard runner if the suite is predicted under about 10 min, otherwise the smallest standard count that fits. A flat or slower intermediate result on a stepping-stone PR (7B-1, 7C-2) is recorded in its lesson row, not a stop. The chain stops only on a corpus difference, a portability divergence, a broken invariant, failing tests, or an unresolvable regression of more than 2% on full local suite user CPU.
- **Providers** follow `docs/workflow.md` (roles and the Baton Envelope). Every PR gets a cross-family review. 7C's Rust PRs get a reviewer who reads Rust, and their first-pass review is `high` effort.

#### Stage 7A — Measurement harness and pure-Python algorithmic and caching wins

##### 7A-0 `[serial]` `tools/perf_probe.py` and the Post-6B baseline
- **Scope:** new `tools/perf_probe.py` with these subcommands. `run` runs named synthetic workloads unprofiled and prints median, IQR, min and max as JSON. `profile` prints a cProfile top-N by own time with call counts. `ab --base <ref>` runs the same workloads on a temporary detached worktree of `<ref>` under `temp/perf-probe/` (ignored, removed after) and on the working tree, alternating, then prints a markdown delta table for the PR body. `ci-summary <artifact dirs>` reads `gh run download` shard artifacts and prints worker-s, summed shard session, user CPU and the runner CPU model. Workloads: `project`, `currency`, `run`, `reference`, `live` (all on the Track 5 return from `tests/helpers/sli_recording.py`), and `node:<pytest id>` (one test, `-n 0`, in a subprocess) with presets `lattice-blocked-current`, `mortgage-slowest` and `age-blindness`. `--repeat` defaults to 7. Add a CPU-model line (`lscpu` or `/proc/cpuinfo`) to the shard artifact in `.github/workflows/ci.yml` so fleet variance becomes visible. Add `tests/test_perf_probe.py`, a fast-lane smoke test of argument parsing, the JSON shape and one tiny workload.
- **Out of scope:** any change under `packages/`; committing probe output (it goes in the PR body).
- **Verify:** `pytest tests/test_perf_probe.py tests/test_ci_gate.py`; `mypy`; fast lane; envelope scan; one `perf_probe.py run` of every workload and one `ab --base origin/main` (an identity A/B, showing the noise floor) in the PR body.
- **Done:** the PR body has the Post-6B baseline (every workload, plus full local suite wall and user CPU under the heavy lock), the identity-A/B noise floor per workload, and the `ci-summary` reading of the last three `main` runs. The 7A-Z scorecard starts from these numbers.

##### 7A-K1 `[parallel]` lane K 1/3: the lattice oracle harness (H1)
- **Scope:** `tests/test_incremental_lattice.py` only. Give `tree()` an exact-type fast path (`type(item) is dict/list/tuple/str/int/float/bool/NoneType` first; the slotted kernel records by exact class through a dispatch dict; generic `is_dataclass`/`Mapping` only as the fallback) with byte-identical output. Make `_registry_phase` cheap: canonicalize each validator schema once per immutable registry state rather than once per prefix, with a key that still changes on any change today's bytes would see (decision 6). The 19-step checkpoint keeps its independent cold replay of prefix `length-1`. Keep a frozen copy of the current `tree` in the module as `_canonical_reference`, and assert equality with the new serializer on the first, middle and last prefix of every log and on the seeded random histories.
- **Out of scope:** the kernel; reducing prefixes, logs or parametrizations; replacing byte comparison with hashes; the `live` marker.
- **Verify:** `pytest tests/test_incremental_lattice.py`; a new test that mutates one nested schema value in place mid-log and expects a cold restart (alongside `test_forward_harness_cold_restarts_for_retroactive_registry_change`); `perf_probe.py ab --base origin/main --workload node:lattice-blocked-current`; `mypy`; full `pytest`; envelope scan.
- **Done:** every prefix is still compared byte for byte, the reference-serializer equality and in-place-mutation tests pass, and the PR body has the module's local wall time before and after (target at least 5× on `lattice-blocked-current`).

##### 7A-K2 `[parallel]` lane K 2/3: lazy admission view and `_not_json` fast path (H3, H5)
- **Scope:** `packages/kernel/findings.py`, `finding_enforcers.py`, `finding_members.py`: replace the eager `_admission_view_if_declared` with a per-admission lazy holder that computes `compute_currency(prospective)` at most once, the first time an enforcer needs a view. Each enforcer forces it only after confirming that a declared pair involves the touched fact ids or fact types (decision 4). `_current_value_for_fact`'s `view=None` default stays. `packages/kernel/json_schema.py`: a path-free validity walk (`type()` dispatch, no tuple building) for the common valid case. Only when that walk finds a fault does the existing path-building `_not_json` run, to report the same `InstanceError` (same path, same message, same first fault). New tests: count `compute_currency` calls through `currency.observing_currency` on a log whose acts touch no declared pair (expect 0) and on one that does (expect 1 per admission), and a `_not_json` equivalence test over valid and invalid inputs (tuples, non-string keys, `str` and `float` subclasses, NaN, nested faults) comparing it with a frozen copy of today's walk.
- **Out of scope:** changing what any enforcer checks or refuses; `compute_currency` itself; Stage 6A's seam names and homes.
- **Verify:** `pytest tests/test_incremental_lattice.py tests/test_json_schema_adapter.py tests/test_assertion_standing_track0.py tests/test_assertion_standing_integration.py tests/test_mortgage_borrowing_calculation.py`; `perf_probe.py ab` on `project`, `live` and `node:mortgage-slowest`; `mypy`; full `pytest`; the 929-case corpus; envelope scan.
- **Done:** the call-count tests pass, every refusal test passes unchanged, and `compute_currency` calls in the slowest mortgage test fall from 36,714 (recorded before and after in the PR body).

##### 7A-K3 `[parallel]` lane K 3/3: stop re-projecting the same log in tax helpers (H4)
- **Scope:** `packages/tax/` recording and review helpers. Inventory full-log `findings.project` calls per operation through `findings.observing_projections` on the slowest mortgage test and the SLI relationship recording tests. Where one operation projects the same log more than once, project once and pass the state down. Where an operation appends an act and reprojects, it may step the existing state with the public fold API (`findings.apply_act` or `fold_session().step`) instead, but only when the effective registry is unchanged. `findings.project` selects the companion registry over the whole log (`companion_registry_in_force` in `finding_enforcers.py`), and a package adoption can retroactively change earlier admissions. So the helper compares `companion_registry_in_force` for the old and new logs and projects cold whenever it differs or equivalence cannot be shown. No module-level cache. Tests compare the stepped result with a full replay in three cases: an unchanged registry, an act that adopts a package and changes the registry, and a refused act.
- **Out of scope:** changing any recording or review decision, refusal or act shape; `packages/kernel/`.
- **Verify:** the inner loop on the touched tax tests and `tests/test_mortgage_borrowing_calculation.py`; a test asserting the new projection count for one representative operation; `perf_probe.py ab` on `node:mortgage-slowest`; `mypy`; full `pytest`; the corpus; envelope scan.
- **Done:** projections in the slowest mortgage test fall by at least half (156 at base), or the PR body names each remaining call and why it must reproject.

##### 7A-D1 `[parallel]` lane D 1/4: single-pass sentence splitter (H2)
- **Scope:** `packages/derivation/presentation/labels.py`. Rewrite `_split_sentences` as one index-based pass that evaluates the lookahead (`_AUTHOR_NOTE.match(text, pos)` at the first non-space, capital or quote) only at a candidate boundary, with no slicing. `_split_sentences` returns a tuple behind a `functools.lru_cache` (pure function of `str`; callers that need a list convert). The same goes for `_plain_title_clause` and `_first_sentence` if they are pure. Add a parity test comparing it with a frozen copy of today's splitter on every title, label and text string in `packages/content/` plus a seeded generated corpus (quotes, nested and unbalanced parentheses, "Pub. 970", "U.S.", author notes, trailing whitespace).
- **Out of scope:** any wording or split change; other presentation modules.
- **Verify:** the parity test, `pytest tests/derivation/test_calculation_view_projection.py tests/derivation/test_explanation_graph.py`, and `git grep -l _plain_title_clause tests`; `tests/test_reference_outputs.py`; `perf_probe.py ab` on `live`; `mypy`; full `pytest`; the corpus; envelope scan.
- **Done:** parity holds on every content string, and `live` falls by most of the splitter's share (record it).

##### 7A-D2 `[parallel]` lane D 2/4: per-run indexes and `shapes.py` fast paths (H7, H8)
- **Scope:** `runner.py` and `runner_parts/` (a per-run producer index `publishes → rule ids`, built once, used by `_subject_scheduling_eligible` and the nominee-aggregate scan; first confirm `ctx.rules` cannot change during a run, or index prepared successors as they are added); `evaluation/environment.py` and `categories.py` (a `fact_type_id → versions` index built where `categorical_domains` is filled, after confirming nothing mutates it once an `Environment` exists); `subject_dispatch.py` (an `input_bindings` index from symbol to that symbol's bindings as an ordered tuple in declaration order. Each reader keeps its own first-match predicate over the tuple: `_fact_version_of` takes the first binding with a string version, then falls back to `symbol_fact_versions`, and `_optional_default` takes the first `optional_default` binding. That way no single "the binding for a symbol" is introduced. The three expression-dict walkers read the run's parsed nodes through `state.parsed`, falling back to parsing for an expression the run has not parsed); `shapes.py` (`type(x) is dict` first, then `collections.abc.Mapping`, with identical results for `MappingProxyType` and other `Mapping`s).
  These indexes are pure functions of the run's fixed inputs (decision 3), so `is_eligible` returns the same answer for both runners. Add equivalence tests that compare each indexed lookup with the old scan on every core v1 rule and binding, including symbols with several bindings.
- **Out of scope:** the reference runner (D3); parsing across runs (D4); `packages/tax/`.
- **Verify:** the equivalence tests, `pytest tests/derivation/test_subject_dispatch.py tests/derivation/test_per_subject_scheduling.py tests/derivation/test_portability.py tests/derivation/test_derived_category_types.py tests/derivation/test_collect_categorical_all_equal.py`, then `pytest tests/derivation`; `perf_probe.py ab` on `run` and `live`; `mypy`; full `pytest`; the corpus; envelope scan.
- **Done:** `git grep -n "for r in state.ctx.rules" packages/derivation/runner_parts/scheduling.py` returns nothing, no `typing.Mapping` isinstance remains in `shapes.py`, and `run` improves (record it).

##### 7A-D3 `[parallel]` lane D 3/4: reference-runner memo without changing demand order (H6)
- **Scope:** `packages/derivation/reference_runner.py`, plus one keyword seam `run_reference(ctx, schemas, *, on_attempt=None)` that reports each attempted rule id (production passes nothing). Cut the diamond re-walks with memos local to the call and keyed on the attempt epoch (`attempts`): skip re-recursing a rule's `demand_names` when the rule is already `ineligible_at == attempts`, and memoize `demand_names(state, rule)` per epoch. Soundness: at a given epoch the run state is unchanged, so a re-walk can only differ through the `resolving` cycle guard. The PR either shows that the cycle guard cannot make a re-walk productive, or narrows the memo to symbols resolved with an empty `resolving` stack. Add a test that records the `on_attempt` sequence for every scenario in `tests/derivation/test_portability.py` and the 16 reference-output samples, and asserts it equals the sequence from a frozen copy of today's `run_reference` kept in the test module.
- **Out of scope:** sharing scheduling state with the forward runner (decision 3); changing what `demand_names` or `is_eligible` return.
- **Verify:** `tests/derivation/test_portability.py`, the attempt-sequence test, and the tests that call `run_reference` (`git grep -l run_reference tests`); `perf_probe.py ab` on `reference`; `mypy`; full `pytest`; the corpus; envelope scan.
- **Done:** identical attempt sequences and published findings, `resolve` and `demand_names` call counts before and after in the PR body, and `reference` improves (target at least 3×).

##### 7A-D4 `[parallel]` lane D 4/4: parse each core citizen once per process (H9)
- **Scope:** `packages/derivation/rule_ast/` gains a bounded parse cache keyed by content: the citizen's exact pin plus the checksum the resolved package already carries, or `citizen_checksum` where that is cheaper than the parse (measure it). `authorization_closure.py`, `marshal.py` and `runner_parts/parsed.py` read parsed citizens through it, so a live run parses each core citizen at most once per process. Fixture-built contexts with no pin keep today's per-run parse. Parsed citizens keep a mutable `raw` dict, as do nested parts such as selection arms (`rule_ast/parse.py`). So the cache holds only deeply immutable parsed components: nodes and precomputed symbol sets, with no reference to any raw dict. A hit re-attaches the **caller's own** raw dict (and its nested arms), so one caller never receives another's mutable data. `runner_parts/parsed.py` keeps parsing expressions only, not whole citizens, and keeps failing at run start on an op outside the union. Re-measuring R3's accepted +2.6% is part of the lesson row.
- **Out of scope:** changing what is parsed or the closed op union; caching by `id()` of a mutable dict (decision 5).
- **Verify:** `tests/derivation/test_rule_ast.py` plus tests that (a) a changed citizen with the same id misses, (b) two equal-content citizens that hit the same entry each get back their own `raw` objects, and mutating one leaves the other and the cache unchanged, and (c) an unknown op still fails the run at start; the authorization-closure and marshal tests; `perf_probe.py ab` on `run` and `live`; `mypy`; full `pytest`; the corpus; envelope scan.
- **Done:** `parse_rule`/`parse_citizen` run at most once per pinned citizen per process in a profiled `live` (counts in the PR body), and the per-run parse share is gone.

##### 7A-Z `[serial]` Closeout and the post-7A re-profile gate
- **Scope:** this plan (7A status and the Post-7A scorecard column); `tools/ci-node-durations.json` imported from the first `main` CI run after the last lane merge; `docs/archive/stage-7/` if any ledger. Re-profile (`perf_probe.py profile`) `run`, `live`, `reference`, `project` and the top 10 tests by CI worker-s from the new weights, and record a table of own-time share by module (`packages/kernel/`, `packages/derivation/`, other).
- **Out of scope:** code changes.
- **Verify:** `git diff --check`; envelope scan; `pytest tests/test_ci_gate.py`.
- **Done:** the plan records the Post-7A column (every 7A-0 workload, full local suite wall and CPU, CI median of 3 runs via `ci-summary`) and the lesson rows of K1–K3 and D1–D4. It also **locks the 7B allowlist**: the smallest set of at most about 8 modules under `packages/kernel/` and `packages/derivation/` that covers at least 60% of package own-time in the `live` and top-10 profiles. If 8 modules cannot reach 60%, the allowlist is the top 8 by share, and the coverage they do reach is recorded. A flat profile is itself a lesson and predicts a small mypyc gain. A module outside those packages, or a presentation module, joins only with a stated case. Each module is listed with its share and its mypyc hazards (closures in hot loops, `Any`-typed fields, dynamic attribute access, interpreted subclasses).

##### Gate A outcome — 7B allowlist locked

**Compile seven modules in 7B-1.** The largest six eligible modules cover only 55.49% of live package own-time. Adding `marshal.py` reaches 60.86% and the same set covers 96.50% across the ten slowest CI cases (96.33–96.66% individually). Require 60% on each workload group so the long lattice profiles cannot drown out live execution. Both typing lanes apply. The single-module `shapes.py` build in 7B-0 is just the guard trial.

| Module under `packages/` | Live | Top ten pooled | What to check when compiling |
| :--- | ---: | ---: | :--- |
| `kernel/facts.py` | 19.45% | 95.15% | Tests subclass `LatticeObserver` in Python. Preserve those hooks, generic mapping wrappers and copy semantics. |
| `derivation/authorization_closure.py` | 9.49% | <0.01% | The dependency walk reads heterogeneous `dict[str, Any]` citizens and optional fields. |
| `derivation/live.py` | 8.26% | <0.01% | Interpreted `LiveRunObserver` subclasses and recursive generators over raw dictionaries. |
| `kernel/json_schema.py` | 6.41% | 1.35% | The recursive fast path uses exact types. Subclasses must still reach the diagnostic walk. |
| `derivation/production_resolver.py` | 6.36% | <0.01% | Recursive JSON copying, mapping wrappers and a nested validation callback. |
| `derivation/rule_ast/symbols.py` | 5.52% | <0.01% | Dataclass field walks use dynamic `getattr` across node types. |
| `derivation/marshal.py` | 5.37% | <0.01% | Raw finding dictionaries, a nested key function and guarded construction of `MarshalledRunContext`. |

For this table, divide each module’s unrounded cProfile self time by all self time under `packages/`, summing seconds before division for the ten tests. This includes `tax/coverage.py` (8.03% live) and presentation in the denominator. Neither is needed to reach the threshold inside the planned boundaries. Coverage does not predict an equal speedup. Most lattice time is outside the kernel, including the oracle serializer and JSON encoder.

**Profile breakdown.** Each row below uses total self time, including builtins, as its denominator. Other includes everything outside kernel and derivation. The last column is the first CI attempt’s unprofiled worker time. All ten nodes are `test_every_fixture_prefix_matches_isolated_full_rebuild` in `tests/test_incremental_lattice.py`, listed by descending weight. Unless marked otherwise they use `sli_correction_t1/workspace/acts[.variant].jsonl`. Values round independently.

| Probe or fixture variant and mode | Kernel | Derivation | Other | CI worker-s |
| :--- | ---: | ---: | ---: | ---: |
| `run` | 2.6% | 60.6% | 36.8% | — |
| `reference` | 2.2% | 58.6% | 39.2% | — |
| `project` | 77.4% | 0.0% | 22.6% | — |
| `live` | 15.0% | 32.4% | 52.6% | — |
| duplicate-labels, historical | 40.6% | 0.0% | 59.4% | 184.22 |
| d1, historical | 40.7% | 0.0% | 59.3% | 182.47 |
| default, historical | 41.0% | 0.0% | 59.0% | 175.53 |
| blocked, historical | 41.0% | 0.0% | 59.0% | 160.58 |
| d1, current | 40.9% | 0.0% | 59.1% | 147.29 |
| duplicate-labels, current | 40.9% | 0.0% | 59.1% | 141.38 |
| default, current | 41.3% | 0.0% | 58.7% | 138.04 |
| blocked, current | 41.1% | 0.0% | 58.9% | 121.41 |
| shared, historical | 41.4% | 0.0% | 58.6% | 116.25 |
| `entry_loop_current` default, current | 40.9% | 0.0% | 59.1% | 113.67 |

#### Stage 7B — Hot-boundary typing, selective `mypyc`, parity and staleness guard

The wave measures a 2×2: {as-is, typed} × {pure CPython, compiled}. Lesson rows say what typing alone buys on CPython (expected about nothing), what mypyc buys on `Any`-heavy code, and what it buys once the boundaries are typed.

**Mechanics** (decided here): `mypy==2.4.1` already pins mypyc. `tools/build_mypyc.py` compiles in place, so the `.so` sits next to its `.py` and shadows it on import. It writes `generated/mypyc/manifest.json` with each module's source SHA-256, plus a build-input hash (`tools/build_mypyc.py`, the allowlist, the mypy version and the mypyc options), the Python cache tag and `EXT_SUFFIX`. CI runs 3.13 and this machine 3.14, so builds are per interpreter, and a build for another interpreter silently does not load: the guard checks both ways. `*.so`, `build/`, mypyc's shared runtime module and `generated/mypyc/` are added to `.gitignore` explicitly (today only `generated/user/` is ignored) and stay out of `envelope_scan`'s scope. An environment switch, `ATTESTORY_ACCEL`, takes `off` (assert no allowlisted module loaded from a `.so`), `auto` (default; use a fresh build if present) or `require` (assert every allowlisted module loaded compiled).

##### 7B-0 `[serial]` Build tool, stale-binary guard, accel switch
- **Scope:** `tools/build_mypyc.py` (`build`, `clean`, `status`) with the allowlist as one constant, set to `packages/derivation/shapes.py` only in this PR; the guard module `packages/accel_guard.py` (stdlib only). It runs from `packages/__init__.py`, before any allowlisted module can be imported, so every process is covered, not just pytest: the application, `tools/`, workers. It also runs from `tools/build_mypyc.py status`. When no `.so` exists under `packages/` and no manifest exists, it costs one directory check. It **fails loudly** in these cases:
  - any `.so` under `packages/` is missing from the manifest or belongs to a non-allowlisted module;
  - a `.so` was built from different source bytes or build inputs (hash, not mtime) or for another interpreter;
  - `ATTESTORY_ACCEL` is violated.

  Also in scope: `.gitignore`, and `tests/test_accel_guard.py`, covering a stale source hash, a changed build-input hash, a foreign `.so`, a wrong interpreter tag and each switch value on synthetic temp trees. The tests also start an ordinary subprocess (`python3 -c "import packages.derivation.shapes"`) in fresh, stale and `off` modes.
- **Out of scope:** compiling anything else; CI changes.
- **Verify:** `pytest tests/test_accel_guard.py`; build, then fast lane with `ATTESTORY_ACCEL=require`; `clean`, then fast lane with `ATTESTORY_ACCEL=off`; `mypy`; full `pytest`; envelope scan.
- **Done:** editing `shapes.py` after a build makes the next `pytest`, or any process importing `packages`, refuse to start until rebuild or clean, and `git status` after a build is clean.

##### 7B-1 `[serial]` Compile the locked allowlist as it is
- **Scope:** the allowlist constant set to 7A-Z's locked list. Make the minimum source changes mypyc requires (no behavior change; each named in the PR body). A module that cannot compile without a real rewrite comes off the list, and that is recorded as a lesson.
- **Out of scope:** typing work beyond what compilation requires (7B-2).
- **Verify:** compiled (`ATTESTORY_ACCEL=require`) and pure (`off`): full `pytest` and the corpus each, plus the portability test; `perf_probe.py run` both ways; `mypy`; envelope scan.
- **Done:** the PR body has the as-is pure versus compiled rows for every workload and the full suite.

##### 7B-2K / 7B-2D `[parallel]` Type the hot boundaries (kernel / derivation)
- **Scope:** inside the allowlisted modules only (K: the `packages/kernel/` entries; D: the `packages/derivation/` entries): replace `dict[str, Any]` and `Any` at hot internal boundaries with the typed records and parsed nodes 6A and 6B introduced, or `TypedDict`/`Final` where the data must stay a dict; avoid closures and nested functions in hot loops; mark leaf classes `@final`. Raw dicts stay where checksums, records or output need them (6B decision). Each lane records pure and compiled before and after.
- **Out of scope:** modules off the allowlist; public signatures used by `packages/tax/` or tests (they keep accepting what they accept).
- **Verify:** as 7B-1, both modes; `git grep -o "dict\[str, Any\]"` count per touched module before and after in the PR body.
- **Done:** both lanes merged with their 2×2 rows, and nothing outside the allowlist changed.

##### 7B-3 `[serial]` CI build-once and the pure-CPython parity gate (only if the rubric keeps mypyc)
- **Rubric:** wire mypyc into CI only if typed-compiled beats typed-pure by at least 1.3× on full local suite user CPU, and the corpus and portability test pass compiled. Otherwise skip 7B-3, keep `tools/build_mypyc.py` for local use, and record why.
- **Scope:** `.github/workflows/ci.yml`: `precheck` builds the allowlist once (cache key: SHA-256 of the allowlisted sources and `tools/build_mypyc.py`, Python version, mypy version) and uploads it; shards download it and run with `ATTESTORY_ACCEL=require`. `quick` is not a dependency of the required `verify`, so pure parity cannot live there alone. A new job, `pure-parity`, needs `precheck`, is skipped on the docs-only path, and runs with `ATTESTORY_ACCEL=off`: `tests/test_reference_outputs.py` (the sample), `tests/derivation/test_portability.py` and the fast lane. `verify` adds it to `needs` and checks its result explicitly. It must be `success`, or `skipped` only when `precheck` reported docs-only. Any other result, including a skip on a code PR, fails `verify`. `quick` also stays pure. `tools/ci_gate.py` changes only where the docs-only path must skip the build and `pure-parity`. `tests/test_ci_gate.py` covers a failed, a cancelled and a wrongly skipped `pure-parity`.
- **Out of scope:** shard count (7D-3).
- **Verify:** `pytest tests/test_ci_gate.py tests/test_accel_guard.py`; a draft-PR `quick` run and a ready `verify` run, both green; envelope scan.
- **Done:** `verify` runs compiled with an exact-hash cache hit on a re-run, requires a green `pure-parity`, and the docs-only fast path still passes without the build.

##### 7B-Z `[serial]` Closeout
- **Scope:** this plan (7B status, the Post-7B column, the 2×2 lesson table); `tools/ci-node-durations.json` from the first `main` CI run after the last 7B merge; `docs/archive/stage-7/` if any ledger.
- **Out of scope:** code changes.
- **Verify:** `git diff --check`; envelope scan; `pytest tests/test_ci_gate.py`.
- **Done:** the plan states whether mypyc is in CI, or that 7B-3 was skipped and why. It also records the measured cost of the build step and the CI median of 3 (decision 7).

#### Stage 7C — Native ceiling lab (`PyO3`/Rust), with an explicit keep-or-archive gate

The lab asks how much of the remaining cost is the interpreter itself, on two seams that are hot, closed and easy to check. Nothing in the default path depends on it. Lessons are recorded whichever way Gate C goes.

**Mechanics** (decided here):
- **Crate and build.** One crate at `lab/native/` (`Cargo.toml`, `Cargo.lock`, `build.rs`, `pyproject.toml` for `maturin`, `src/`). Each experiment gets its own Rust module (`src/canonical.rs`, `src/vm.rs`) and registration function, and 7C-0 creates `src/lib.rs` with both registration points. It is built with `maturin develop --release` into a lab virtualenv under `temp/`, never into the shared interpreter.
- **Freshness.** `build.rs` bakes into the module a SHA-256 over every build input: `src/`, `Cargo.toml`, `Cargo.lock`, `build.rs` and `pyproject.toml`. The opt-in seam `packages/kernel/native.py` recomputes that hash on load and refuses a build whose hash differs (the 7B guard's rule). `lab/native/target/` is ignored.
- **Switches.** The seam loads the module only under `ATTESTORY_NATIVE=1`, or under `check`, which runs native and pure side by side and raises on the first difference, with its location. Each experiment also has its own switch value, so they can be kept or archived separately.
- **Size.** The crate stays under about 1,500 lines of Rust.
- **Linux evidence before Gate C.** 7C-0 adds a non-required `.github/workflows/native-lab.yml` that runs only on `workflow_dispatch`, never on PRs or pushes. It builds the crate from clean on `ubuntu-latest` with a cached toolchain, then runs the native parity tests. GitHub dispatches only a workflow that exists on the default branch, so the first dispatch runs right after 7C-0 merges (`gh workflow run native-lab.yml --ref main`). 7C-1 and 7C-2 start only once that run is green. After that, each experiment PR dispatches it with `--ref <its branch>` and records the build time and result. macOS arm64 evidence comes from this machine. CI integration (7C-Z) happens only for a kept experiment.

##### 7C-0 `[serial]` Lab scaffold and native guard
- **Scope:**
  - `lab/native/` with stub registration points and one trivial exported function;
  - `packages/kernel/native.py`;
  - `.github/workflows/native-lab.yml` (dispatch only);
  - `.gitignore`;
  - `tests/test_native_guard.py`, which runs where the module is built and is skipped otherwise. The hash-mismatch logic (including a changed `Cargo.toml` or `build.rs`) and the switch logic are tested on synthetic data in every environment;
  - `lab/native/README.md` with the build commands.
- **Out of scope:** any seam use; required CI.
- **Verify:** `pytest tests/test_native_guard.py`, built and not built; `mypy`; full `pytest` (the PR touches `packages/kernel/`); envelope scan. The first dispatch of the workflow is a post-merge step, recorded on the PR.
- **Done:**
  - a stale native build refuses to load under `ATTESTORY_NATIVE=1`;
  - nothing changes when the variable is unset;
  - after merge, the first `--ref main` dispatch run is green and its link is on the PR. This step gates 7C-1 and 7C-2.

##### 7C-1 `[parallel]` Rust strict-JSON check, canonical bytes and SHA-256 (two contracts)
- **Scope:** two separate contracts. They are not merged, because they accept different inputs today.
  - **Strict check.** It matches `json_schema._not_json` exactly: same acceptance, same first fault, same path and message.
  - **Canonical serialization.** A pure-Python `packages/kernel/canonical.py` provides `canonical_json(value)` and `canonical_sha256(value)`, byte-identical to `json.dumps(value, sort_keys=True, separators=(",", ":"))` with its defaults. That means it keeps `json.dumps`'s acceptance: tuples serialize as arrays, `str`/`int`/`float` subclasses are accepted, NaN and infinities become `NaN`/`Infinity`, and a non-string key is coerced or refused as `json.dumps` does, with the same exception type and message.
  - **Routing.** Only call sites with exactly those options go through `canonical.py`: `authorization_closure.py:82` and `:491`, `package_validation.py:147` and `:171`, and others whose options match. Each caller keeps its current acceptance and error behavior.
  - **Rust side.** Functions behind `ATTESTORY_NATIVE`. The canonical function handles only plain values (exact `dict`/`list`/`str`/`int`/finite `float`/`bool`/`None`). For anything else it returns "not handled", and the Python path serializes, so no caller's acceptance changes. A fused check, serialize and hash pass is offered only to a caller that today runs the strict check and then the checksum on the same value.
  - **Parity hazards the tests must cover:** Python float `repr` (`1e+16`, `1.0`, `-0.0`); arbitrary-size ints; `bool` as distinct from int; `\uXXXX` escapes and surrogate pairs under `ensure_ascii`; key order (code-point order, which UTF-8 byte order matches); subclass values and keys; tuples; NaN and infinity.
  - **Tests.** A seeded generator of JSON-like values and every citizen in `packages/content/`. Each contract is tested native against its existing Python implementation.
- **Out of scope:** call sites with other options (indent, `ensure_ascii=False`); the evaluator; `src/vm.rs`.
- **Verify:** the parity tests; full `pytest` and the corpus with `ATTESTORY_NATIVE=check`; `perf_probe.py run`, pure against native; one `native-lab.yml` dispatch; `mypy`; envelope scan.
- **Done:** byte and error parity on every generated and content value for both contracts, and lesson rows for the seam alone and for the full suite.

##### 7C-2 `[parallel]` Closed 32-op AST to flat bytecode, pure-Python VM
- **Scope:**
  - **Files.** `packages/derivation/rule_ast/bytecode.py` compiles a parsed expression into a flat instruction tuple, and `packages/derivation/evaluation/vm.py` runs it. This is behind `ATTESTORY_EVAL=bytecode`; the default stays the tree walk.
  - **Op coverage.** The closed union has 29 expression ops and 3 attachment row-source ops. The PR body lists all 32, each marked as compiled or as falling back. A fallback is an instruction that calls the tree walker or the row-source reader for that subtree, so coverage can grow one op at a time and no op is left unspecified.
  - **Equal results.** The VM must produce, exactly:
    - the same value and result type (`Decimal` against `int`, list against tuple, under the evaluator's `Decimal` context);
    - the same `AccessLog` contents, including its sets and result-type metadata;
    - the same `EvalBlocked`: code, names, `from_count`, `later_refs` and `from_declaring_block`;
    - the same calls to a caller's `read` callback, in the same order.
  - **Check mode.** `ATTESTORY_EVAL=check` evaluates each expression twice, each time with its own fresh `AccessLog`, then compares all of the above and raises on the first difference. A fresh log does not isolate a stateful `read` callback: `_collect_operation`'s `read` in `evaluation/collection.py` mutates closure state (`reads`, `unknown`, `deferred`, `sampled_enum`) and the caller's `names`. So check mode records, for each callback call made by the tree walker, three things: the operand, the outcome (the returned value, or the raised exception such as `_IndeterminateOperand`), and the changes the call made to the supplied `AccessLog` (added `refs`, a changed `result_fact_type`, and any other field). It replays all three to the VM without re-invoking the callback, applying the recorded log changes to the VM's log and re-raising the recorded exception. Then it compares the call sequences. The caller sees exactly one set of effects. Regression tests run a `collect` through check mode in two cases, a resolved reference and an indeterminate operand. Each asserts that `names`, the decided result or raised outcome, and the `AccessLog` all equal a plain tree-walk run.
  - **Coverage counter.** A counter reports how many nodes were executed by bytecode and how many fell back.
- **Out of scope:** Rust (7C-3); changing the tree walker.
- **Verify:** `ATTESTORY_EVAL=check pytest tests/derivation`, then `ATTESTORY_EVAL=check` full `pytest` and the corpus; `perf_probe.py run` on `run` and `live`, tree against bytecode; `mypy`; envelope scan.
- **Done:**
  - zero differences under `check`;
  - a positive count of bytecode-executed nodes on every workload, with the covered share recorded;
  - the pure-Python dispatch lesson row.

##### 7C-3 `[serial]` Rust VM over the same bytecode (after 7C-1 and 7C-2)
- **Scope:**
  - **Rust interpreter.** It lives in `lab/native/src/vm.rs` and covers the bytecode ops whose values it can represent exactly. Start with `ref`, `category_literal`, `choose`, `categorical_compare` and `compare`, the five most common, plus integer or fixed-scale arithmetic that matches `Decimal` under the evaluator's context.
  - **Fallback.** Any other op, any value outside the exact domain, or any instruction that needs a Python `read` callback falls back to the Python VM for that rule.
  - **Switches.** It runs under `ATTESTORY_EVAL=native`, and `native-check` compares it against the tree walker on everything 7C-2's `check` compares.
  - **Counter.** It counts rules executed natively and rules that fell back.
  - **Gate C table.** The PR body ends with the **Gate C rubric table** for 7C-1 and 7C-3, using the measured numbers and both dispatch builds.
- **Out of scope:** wiring into required CI or the default path; `src/canonical.rs`.
- **Verify:** `ATTESTORY_EVAL=native-check` with full `pytest` and the corpus; `perf_probe.py run` for tree, bytecode and native; one `native-lab.yml` dispatch; `mypy`; envelope scan.
- **Done:**
  - zero differences under `native-check`;
  - a positive native-executed count on `run` and `live` (an implementation that always falls back fails here);
  - the rubric table is filled.

**Gate C keep-or-archive rubric.** Each experiment (7C-1 canonical, 7C-3 VM) is judged separately, so one can be kept while the other is archived. 7C-3 applies the rubric strictly and hands explicit verdicts to 7C-Z, with no owner stop (owner directive, 2026-12-19).

| Criterion | Keep needs |
| :--- | :--- |
| Parity | Zero differences under `check` on full `pytest` and the 929-case corpus; native-against-pure tests over all content and the seeded generator |
| Gain | At least a 15% cut in full local suite user CPU on top of Post-7B, measured native against pure on the same head (decision 7). A win on the targeted workload alone, below that, is archived. CI wall is not a pre-gate criterion, because native CI integration exists only after 7C-Z; 7C-Z records it |
| Cost | Builds from clean in under 3 min with a cached toolchain, on macOS arm64 (this machine) and Linux x86_64 (`native-lab.yml`); adds at most one CI build step; no new required runtime dependency for a user running from source |
| Transparency | Default off or exact fallback; plain Python stays the reference semantics and keeps running in the required gate (decision 2, 7B-3's `pure-parity`); the Rust is under about 1,500 lines and has its own README |

##### 7C-Z `[serial]` Closeout: integrate or archive, per experiment (after 7C-3's Gate C verdicts)
- **Scope:**
  - **For each kept experiment:**
    - in `precheck`, a `PyO3`/`maturin` build step, cached by the crate's build-input hash and uploaded like 7B's artifact;
    - shards run with the kept switch value;
    - the required `pure-parity` job and `quick` stay pure. If 7B-3 was skipped, `pure-parity` does not exist yet, so 7C-Z creates it exactly as 7B-3 specifies: needed by `verify`, result checked fail-closed, skipped only on docs-only, with its `tests/test_ci_gate.py` cases;
    - `tests/test_native_guard.py` joins `pure-parity`;
    - `native-lab.yml` is retired.
  - **For each archived experiment:**
    - delete its Rust module, its registration, its switch value, its seam code and its tests;
    - if both are archived, delete `lab/native/`, `packages/kernel/native.py` and `native-lab.yml`;
    - `packages/kernel/canonical.py` (pure) stays if it simplified call sites;
    - record the lesson rows and the rubric table in this plan;
    - write a short `docs/archive/stage-7/native-lab.md` naming the branch the code remains on, and push that branch, `lab/stage-7c-native`, without deleting it.
  - **In every case:** this plan (7C status and the Post-7C column) and `tools/ci-node-durations.json` from the first `main` CI run after the last 7C merge.
- **Out of scope:** 7D work; changing an experiment's semantics after Gate C.
- **Verify:**
  - `pytest tests/test_ci_gate.py`, plus `tests/test_native_guard.py` when anything is kept;
  - for a keep, a ready `verify` run that is green;
  - for a full archive, `git grep -n "ATTESTORY_NATIVE\|ATTESTORY_EVAL" packages tests` returns nothing;
  - for a partial archive, the grep returns only the kept switch values;
  - `git diff --check`; envelope scan.
- **Done:** each experiment is either in CI or archived with its lessons, and the Post-7C column is in the plan.

#### Stage 7D — Test execution architecture and CI collapse

##### 7D-1 `[parallel]` Split serial multi-run tests so xdist can spread them (H10)
- **Scope:** `tests/test_age_blindness_asked.py`: build the digest groups at collection time and parametrize the test per group (39 cases, ids from the digest), with the same assertions per group. The `ABA_CASES` progress prints become per-case. Then the same treatment for any other single test over 60 CI worker-s that loops over independent live runs (inventory from the Post-7C weights, listed in the PR body). Moving case grids to rule slices (`docs/workflow.md`, "Test layers") is out of scope here. It would change what is covered, so it is a candidate for its own PR.
- **Out of scope:** assertions, cases, fixtures; `pytest.ini`, `tests/conftest.py` (7D-2).
- **Verify:** `pytest tests/test_age_blindness_asked.py` and each other touched module; collected node count before and after in the PR body; `mypy`; full `pytest`; envelope scan.
- **Done:** no single test over about 60 CI worker-s is a loop over independent runs, or the PR body names why one stays.

##### 7D-2 `[parallel]` Runner tuning, measured one knob at a time
- **Scope:** `pytest.ini`, `tests/conftest.py`, `tests/helpers/` session fixtures, and only the `setup-python` version lines in `.github/workflows/ci.yml` (for the interpreter knob). Each knob is measured on its own with full-suite wall and user CPU, and kept only if it helps: `--dist` mode (`worksteal` against `load`/`loadgroup`), worker count against cores, per-worker warm-ups of the immutable registry and core package, `gc.freeze()` after warm-up and the GC threshold, and Python 3.14 against 3.13 in CI (`setup-python`; a lesson either way).
- **Out of scope:** shard count and the rest of `ci.yml`; test bodies; `tools/ci-node-durations.json`.
- **Verify:** full `pytest` per knob, kept or rejected, under the heavy lock; `mypy`; `pytest tests/test_ci_gate.py` if `ci.yml` changed; one CI run per kept knob, labeled as a single sample; envelope scan.
- **Done:** a lesson row per knob, kept or rejected.

##### 7D-3 `[serial]` Collapse CI from 4 shards to 1–2 runners
- **Scope:** `.github/workflows/ci.yml` (shard matrix), `tools/ci_gate.py` (`SHARD_COUNT`, `--count` and packing), `tests/test_ci_gate.py`. The existing weights pack for any shard count, so the re-import waits for 7D-Z (decision 9). One runner if the Post-7D-2 suite is predicted under about 10 min on a standard runner, otherwise two, or the smallest standard-runner count that fits. The required check stays `verify`, and per-test coverage still proves each collected test ran exactly once. Never use larger or paid runners (owner directive, 2026-12-19).
- **Out of scope:** removing the docs-only fast path, `quick` or the `pure-parity` gate; `tools/ci-node-durations.json`.
- **Verify:** `pytest tests/test_ci_gate.py`; `mypy`; three full `verify` runs of the PR head (decision 7: re-run all jobs, never failed only), median recorded; envelope scan.
- **Done:** `verify` green on the smallest standard-runner count that fits (target 1–2), with the median wall recorded.

##### 7D-Z `[serial]` Closeout and Stage 7 scorecard
- **Scope:** this plan (Stage 7 status, outcome and the final scorecard); `tools/ci-node-durations.json` imported from the first `main` CI run on the collapsed runners; a new living spec `docs/specs/performance.md` (and its row in `docs/specs/README.md`) holding what stays true after Stage 7: the hot paths and their invariants (decisions 3–6), how to build and guard any accelerator, the measurement protocol and `perf_probe.py`, and the lessons that generalize.
- **Out of scope:** code and CI changes.
- **Verify:** `git diff --check`; envelope scan; `pytest tests/test_ci_gate.py`.
- **Done:** the scorecard below is filled, every lesson row is carried in, and the §4 status table is updated.

**Stage 7 scorecard** (filled by each closeout; medians; local is this machine, CI is the median of 3 `main` runs):

| Measure | Post-6B | Post-7A | Post-7B | Post-7C | Post-7D |
| :--- | ---: | ---: | ---: | ---: | ---: |
| Local full `pytest` wall / user CPU | 824.6 s / 5,936 s | 458.3 s / 3,200.7 s | 436.0 s / 3,044.4 s | 441.9 s / 3,088.6 s | 415.8 s / 2,853.7 s |
| CI worker-s / summed shard-min / slowest shard | 14,091 / 63.2 / 18.6 min | 7,931 / 33.6 / 10.6 min | 7,901 / 33.6 / 10.2 min | 7,833 / 33.4 / 10.9 min | 5,534 / 23.5 / 13.6 min |
| CI runners | 4 | 4 | 4 | 4 | 2 |
| `runner.run` / `run_reference` / `live_coordinate_run` | 110.8 / 1,542.8 / 1,164.6 ms | 76.9 / 86.0 / 507.4 ms | 71.3 / 77.5 / 478.9 ms | 72.0 / 80.1 / 481.7 ms | 71.6 / 80.3 / 484.9 ms |
| `findings.project` (Track 5) | 40.4 ms | 41.1 ms | 40.3 ms | 41.4 ms | 41.3 ms |
| `compute_currency` (Track 5) | 114 µs | 135 µs | 130 µs | 130 µs | 128 µs |
| `lattice-blocked-current` / `mortgage-slowest` / `age-blindness` (local) | 109.80 / 21.14 / 52.49 s | 38.22 / 9.39 / 30.07 s | 33.80 / 8.83 / 28.72 s | 34.22 / 8.85 / 28.60 s | 31.34 / 8.44 / 28.02 s |
| Lesson rows recorded | #411 baseline | K1–K3, D1–D4 | 7B-0, 7B-1, 7B-2K, 7B-2D (2×2) | 7C-0, 7C-1, 7C-2, 7C-3; Gate C archived both | 7D-1, 7D-2 (one per knob), 7D-3 |

#### 7A results and lessons

The Post-6B column uses #411’s harness baseline in place of the planning estimates. Its CI sample spans #406, #407 and #409, with runner models unknown. Post-7A uses seven local repeats per workload and one full suite on the merged code. CI uses [main run 50554173002](https://github.com/mattidell/attestory/actions/runs/50554173002) after #419, attempts 1–3, all jobs each time. The weights come from attempt 1 (5,421 matches, zero missing or stale). Shard times are JUnit sessions. The slowest column takes the median of each attempt’s maximum.

Full-suite user CPU fell 46% and wall time fell 44%. The 300 s wall target remains open. Standalone currency rose 21 µs and projection rose 0.7 ms across sessions. K2’s gain came from calling currency less often. The CI comparison spans different revisions and runner assignments at baseline, so use the paired measurements below to attribute gains.

The harness (#411) measured up to 1.2% variation in an identity A/B. Each row below compares the two revisions of that PR in one session. Times are wall medians with IQR in parentheses. Full-suite wall and user CPU are single regression checks on different lane heads, so their differences cannot isolate a technique. Every production change matched all 929 reference cases. K1 changed only the test harness.

| PR and layer | Technique and workload | Before → after (IQR) | Full wall / user CPU (s) | Lesson |
| :--- | :--- | :--- | ---: | :--- |
| K1 #414, test harness | Exact-type serialization and registry fingerprints, lattice blocked/current | 110.70 (0.54) → 45.96 (0.46) s | 680.2 / 5,152.7 | Checking every prefix became 2.4× faster. Cold rebuilds still exercise the kernel. |
| K2 #416, kernel | Lazy currency and path-free valid JSON checks, slowest mortgage | 21.64 (0.092) → 13.27 (0.046) s | 523.1 / 3,813.9 | Checking applicability first cut currency calls from 36,714 to 517. |
| K3 #418, tax helpers | Call-scoped reuse and guarded fold stepping, slowest mortgage | 13.12 (0.955) → 9.47 (0.315) s | 505.0 / 3,641.8 | Reusing a projection while the prefix and companion registry agree halved helper projections. |
| D1 #413, presentation | Single-pass splitting and bounded text caches, live | 1,210 (28.2) → 726.7 (45.7) ms | 747.2 / 5,233.4 | Checking plausible boundaries and reusing titles saved 40% of live time. |
| D2 #415, derivation | Per-run indexes, parsed expressions and exact-dict checks, run / live | 114.1 (2.5) → 80.8 (2.0) ms / 698.4 (9.5) → 666.7 (10.3) ms | 846.9 / 4,998.7 | Indexing fixed inputs saved 29% on the forward run without sharing traversal state. |
| D3 #417, reference runner | Memoize fully explored demand subtrees by epoch, reference | 983.0 (4.3) → 89.8 (1.1) ms | 567 / 4,195 | Avoiding repeated walks cut resolve calls from 2.67 million to 8,589 while preserving all 537 attempts in order. |
| D4 #419, rule AST | Cache parsed citizens by content, live / run | 633.9 (20.3) → 514.9 (8.5) ms / 82.1 (5.8) → 81.7 (3.1) ms | 463 / 3,271 | Closure and marshalling benefited. On the forward run the key cost absorbed the parse saving, leaving R3’s 2.6% overhead unrecovered. |

#### 7B results and lessons

**mypyc is not in CI. 7B-3 was skipped by its rubric.** The rubric asked typed-compiled to beat typed-pure by at least 1.3× on full local suite user CPU. With both typing lanes merged (`main` at `07c3d016e`), one full `pytest` per mode under the heavy-run lock gave typed pure (`ATTESTORY_ACCEL=off`) 5,420 passed, 436.0 s wall / 3,044.4 s user CPU, and typed compiled (`ATTESTORY_ACCEL=require`, fresh build) 5,420 passed, 418.8 s / 2,814.8 s. That is **1.08×**. The corpus (929 lists, no unexpected differences) and the portability test passed in both modes on each lane. Most suite time is outside the seven-module allowlist (the runner, the evaluator, the lattice oracle's serializer and the JSON encoder), and typing helped plain CPython about as much as it helped compiled code. `tools/build_mypyc.py` and the stale-binary guard stay for local use; `ATTESTORY_ACCEL` defaults to `auto`, so a checkout with no build runs pure. CI keeps four pure shards.

**Build cost.** A clean local build of the seven modules (eight `.so` files with mypyc's shared runtime) takes about 11 s on this machine (11.0–12.9 s across 7B-1, 7B-2K and 7B-2D). No CI build step exists, so CI pays nothing.

**Post-7B column.** Local numbers are the default pure path on `main` at `07c3d016e`: the full suite above, and `perf_probe.py run` with seven repeats under `ATTESTORY_ACCEL=off`. CI is [main run 50579782030](https://github.com/mattidell/attestory/actions/runs/50579782030) after #424, attempts 1–3 with all jobs each time; all passed, four shards each. Worker-s were 8,472 / 7,667 / 7,901, summed JUnit sessions 2,181 / 1,959 / 2,014 s, slowest session 668.5 / 613.2 / 602.5 s and user CPU 8,087 / 7,337 / 7,486 s; the column takes the medians. CI against Post-7A is flat (7,931 → 7,901 worker-s): CI runs pure, and the pure typing gains are a few percent, inside the runner spread. The weights in `tools/ci-node-durations.json` come from attempt 1 (5,467 matches, zero missing or stale).

**The 2×2** (full local suite, one run per cell, Apple M1 Max, CPython 3.14.3, mypy 2.4.1). As-is is 7B-1 (#422); typed is `main` after #423 and #424.

| Full suite wall / user CPU | Pure CPython | Compiled (mypyc) | Compiled vs pure, user CPU |
| :--- | ---: | ---: | ---: |
| As is (7B-1) | 451.6 s / 3,194 s | 422.8 s / 2,883 s | 1.11× |
| Typed (both lanes) | 436.0 s / 3,044.4 s | 418.8 s / 2,814.8 s | 1.08× |
| Typed vs as is, user CPU | −4.7% | −2.4% | |

Typing gained more on CPython than under compilation, so the compiled advantage shrank. Each lane's own measurements were taken on its own head, with the other lane untyped:

| PR and layer | Technique and workload | Before → after (IQR) | Full wall / user CPU (s) | Lesson |
| :--- | :--- | :--- | ---: | :--- |
| 7B-0 #421, build and guard | mypyc on `shapes.py` alone, compiled vs pure, live | 506.6 → 497.9 ms (IQRs 1–14 ms) | 455 / 3,211 pure | One tiny module compiled alone stays inside noise, so the guard could be trusted before the real build. The guard costs about 1.4 ms per process. |
| 7B-1 #422, seven modules as is | Compiled vs pure, project / live / slowest mortgage / lattice blocked-current | 41.1 (0.2) → 33.3 (0.3) ms / 513.2 (6.4) → 451.4 (4.5) ms / 9.02 (0.04) → 7.16 (0.05) s / 37.74 (0.48) → 32.31 (0.35) s | 451.6 / 3,194 pure; 422.8 / 2,883 compiled | Compiling unchanged code saved 6–10% on the suite and up to 21% on targeted workloads. `run` and `reference` stayed flat because their time is off the list. The cost lay in object-model hazards (frozen dataclasses over ABCs, tuple identity, weakrefs, pickling, interpreted subclasses, one type per local name), not in the compile. |
| 7B-2K #423, kernel typing | Typed records, `@final`, no generators or lambdas in per-fact loops; lattice blocked-current pure / compiled | 37.84 (0.08) → 33.46 (0.25) s / 32.06 (0.13) → 31.97 (0.18) s | 437.7 / 3,076 pure; 442.2 / 2,875 compiled | Removing generators and repeated attribute reads cut the lattice workload 12% on CPython; compiled code was already fast there and gained under 3%. |
| 7B-2D #424, derivation typing | Explicit walks instead of recursive generators and per-visit `fields()`; run / reference / live, pure A/B and compiled vs 7B-1 | pure −8.0% / −6.2% / −3.5%; compiled −11.6% / −7.3% / −3.6% | 451.7 / 3,162 pure; 417.9 / 2,828 compiled | The gain came from removing reflection and generators and showed on CPython about as much as compiled. The walkers still read uncompiled node classes and raw dicts, and the runner and evaluator are off the list. |

**Open items carried forward.**
- *Compiled flake risk.* Once, a compiled fast-lane xdist worker crashed in `tests/test_incremental_lattice.py::test_historical_first_read_snapshot_survives_fold_without_retaining_index`, which exercises compiled `kernel/facts.py` through weakrefs and garbage collection. It did not reproduce alone (three runs), in the full compiled runs, or on the rebased 7B-2D head. Any future compiled CI must treat it as a known risk to reproduce or rule out first.
- *Algorithmic leads, outside typing.* `authorization_closure.build_pinned_dependency_edges` rescans the whole corpus for each link-coverage, shared-key and require-paired node. `marshal_run_context`'s sources loop recomputes each finding's type id once per emission name. Both are candidates for a later pure-Python pass.

#### 7C results and lessons

**Both native experiments were archived by Gate C.** Each passed parity, cost and transparency and failed the gain criterion. The code is on `lab/stage-7c-native` at `c9fb15ada`, and [`docs/archive/stage-7/native-lab.md`](../archive/stage-7/native-lab.md) carries the lessons. 7C-Z removed `lab/native/`, `packages/kernel/native.py`, `native-lab.yml`, the native tests and every seam. 7C-2's pure-Python bytecode VM went too: it existed only as 7C-3's substrate and ran the evaluator 17% slower than the tree walk, so `ATTESTORY_EVAL` is gone and `git grep -n "ATTESTORY_NATIVE\|ATTESTORY_EVAL" packages tests` returns nothing. `packages/kernel/canonical.py` stays as plain Python, because it gave the 14 identical `json.dumps(..., sort_keys=True, separators=(",", ":"))` calls one definition. `tests/test_canonical.py` holds its contract.

**Gate C** (Apple M1 Max, CPython 3.14.3; native and pure measured on the same head):

| Criterion | 7C-1 `canonical` (#427) | 7C-3 `vm` (#429) |
| :--- | :--- | :--- |
| Parity | Pass: `ATTESTORY_NATIVE=check` full suite with zero differences; the corpus under check; 200,000 float bit patterns, a seeded generator and every content citizen | Pass: `ATTESTORY_EVAL=native-check` full suite (5,532 passed) with zero differences; the 929-case corpus under native-check; a seeded generator and every content expression |
| Gain (at least 15% of full-suite user CPU) | **Fail: −6.1%** (pure 439.8 / 3,072.3 s → native 418.6 / 2,885.3 s) | **Fail: +0.2%** (pure 442.5 / 3,066.0 s → native 441.6 / 3,071.2 s) |
| Cost (clean build under 3 min, macOS arm64 and Linux x86_64) | Pass: macOS 14.73 s cargo, 16.65 s `maturin develop`; Linux 10.91 s ([run 50589922925](https://github.com/mattidell/attestory/actions/runs/50589922925)); crates `ryu`, `sha2` | Pass: macOS 12 s; Linux 12 s ([run 50597223768](https://github.com/mattidell/attestory/actions/runs/50597223768)) and 13 s on the final head ([run 50599951984](https://github.com/mattidell/attestory/actions/runs/50599951984)); no new crate |
| Transparency | Pass | Pass: off by default; exact fallback per rule; 1,234 lines of Rust (`vm.rs` 845); README |
| **Verdict** | **Archive** | **Archive** |

| PR and layer | Technique and workload | Before → after (IQR) | Full wall / user CPU (s) | Lesson |
| :--- | :--- | :--- | ---: | :--- |
| 7C-0 #426, lab scaffold | Crate, build-input hash guard, dispatch-only `native-lab.yml` | none (no seam) | 445.2 / 3,059.4 | Unset, the guard costs nothing, because the extension is never imported. The first `--ref main` dispatch was green (link on #426), which gated 7C-1 and 7C-2. |
| 7C-1 #427, kernel JSON | Rust strict-JSON check, canonical bytes and SHA-256; project / run / reference / live / slowest mortgage | 40.95 (0.8, 0.9) → 40.15 (2.8, 1.4) ms / 71.4 (0.6, 0.5) → 66.6 (2.4, 0.3) ms / 79.7 (1.7, 1.5) → 73.8 (3.4, 0.5) ms / 482.5 (8.6, 4.6) → 448.1 (5.6, 5.9) ms, one IQR per alternating round / 8,634 (33.5, 35.6) → 7,839 (49.0, 52.0) ms (−9.2%) | 439.8 / 3,072.3 pure; 418.6 / 2,885.3 native; 445.3 / 3,117.3 check | JSON recognition and serialization are under a tenth of suite CPU, so even a much faster Rust walk cannot reach 15%. |
| 7C-2 #428, evaluator | Flat bytecode and a pure-Python stack VM; evaluator alone / run / reference / live | 3.88 (0.03) → 4.54 (0.57) ms (+17%) / 71.2 (0.3–0.8) → 72.5 (2.7–3.8) ms / 78.8 (0.6–1.2) → 80.3 (1.0–2.2) ms / 479.5 (10–12) → 486.9 (4–14) ms; 2,445 nodes executed as bytecode, 42 fallbacks (98.3%) | 450.7 / 3,061.4 tree; 446.3 / 3,088.0 bytecode; 463.7 / 3,278.1 check | `if`/`elif` dispatch plus stack traffic costs more than direct handler calls, and evaluation is about 5% of a run. |
| 7C-3 #429, evaluator | Rust dispatch over Python-object values; tree / bytecode / native, run / reference / live / evaluator alone | 71.3 (0.5) / 73.6 (1.2) / 71.8 (2.6) ms; 79.3 (0.7) / 80.4 (2.1) / 84.1 (6.2) ms; 487.3 (21.6) / 498.7 (14.1) / 484.0 (18.1) ms; 3.92 / 4.47 / 4.16 ms; 350 of 400 rules native (87.5%) | 442.5 / 3,066.0 pure; 441.6 / 3,071.2 native; 467.1 / 3,302.3 native-check | Moving dispatch to Rust beat the Python VM by 7% but stayed 6% behind the tree walk. Exact parity kept every value a Python object and every shared helper a Python call. |

**Why exactness erased the gain.** 7C-3's first high-effort review found native paths drifting from Python's protocols: `isinstance` against an exact type, `__class__` and proxies, `list.extend` length hints, a generator's `StopIteration` becoming `RuntimeError`, attribute lookup before argument evaluation, and Decimal context flags in check mode. Each fix called back into Python. The 50 rules that stayed in Python were 34 `any` under `record_later_any_refs` and 16 holding `divide`, a table lookup or a categorical collect.

**Post-7C column.** After the archive, the default path is Post-7B's plus the pure `canonical.py` routing, so this column checks that nothing regressed. It does not measure a gain. Local numbers come from this PR's head: one full `pytest` under the heavy-run lock (5,422 passed, 441.9 s wall / 3,088.6 s user CPU, +1.5% user CPU against Post-7B, under the 2% line), and `perf_probe.py run` with seven repeats in one session (IQRs: run 0.35 ms, reference 1.0 ms, live 6.4 ms, lattice 0.30 s, mortgage 0.04 s, age-blindness 0.17 s). CI is [main run 50601312582](https://github.com/mattidell/attestory/actions/runs/50601312582) after #429 at `c9fb15ada`, four shards, all jobs re-run each time and every attempt green. Re-running replaces a run's artifacts, and attempt 1's were gone before they were downloaded, so the column takes attempts 2–4. Worker-s were 7,364 / 9,252 / 7,833, summed JUnit sessions 1,880 / 2,362 / 2,001 s, slowest session 594.2 / 652.1 / 698.1 s and user CPU 7,026 / 8,814 / 7,508 s; the column takes the medians. CI against Post-7B is flat (7,901 → 7,833 worker-s), inside the runner spread. The weights in `tools/ci-node-durations.json` come from attempt 2: 5,467 matches, 116 stale rows (the removed lab tests) and 2 missing (`tests/test_canonical.py`, which take the median weight).

#### 7D results and lessons

**CI runs on two standard runners, and the suite runs faster everywhere it runs.** 7D-1 split three serial multi-run tests per case. 7D-2 kept a larger GC threshold and CPython 3.14 in CI. 7D-3 cut the shard count from four to two. Every original case is still covered with the same assertions per case: 7D-1 restructured three test bodies to run per case and replaced one `checked == 30` guard with an inventory test over the case list, and 7D-3 made three workflow-contract tests derive their shard count from `SHARD_COUNT`. No fixture, marker or `FAST_LANE_BUDGET_SECONDS` changed, and no change touched `packages/`.

| PR and layer | Technique and workload | Before → after (IQR) | Full wall / user CPU (s) | Lesson |
| :--- | :--- | :--- | ---: | :--- |
| 7D-1 #431, test layout | Parametrize three serial multi-run live tests per case (39, 38 and 38 cases); `node:age-blindness` serial `-n 0`, 3 repeats (below decision 7's seven) | 31.27 (0.3) → 31.31 (2.4) s (+0.1%) | 441.1 / 3,079.7 | A loop over independent runs is free to split: serially it costs nothing. Any gain is under xdist and was not measured alone: three 57–89 s single-worker tests become cases of about 1.5 s that worksteal can place. 5,469 → 5,584 collected nodes. The lattice prefix fold stays one test per fixture, because each prefix folds from the one before. |
| 7D-2 #432, runner | `--dist load` against `worksteal`; full suite | 437 / 3,030 → 622.8 / 3,173.5 (+42% wall) | rejected | With a few long tests, `load` leaves workers idle at the tail. |
| 7D-2 #432, runner | Worker count, `-n 8` and `-n 12` against `-n auto` (10); full suite | `-n 8` 458.8 / 2,800.1 (+5% wall, −7.6% CPU); `-n 12` about −2% wall, flat CPU | rejected | Fewer workers save CPU and lengthen the tail; more than cores is inside noise. |
| 7D-2 #432, runner | Per-worker warm-up of registries and the core package; full suite | 433.6 / 3,021.4 (−0.8% / −0.3%) | rejected | Workers import every module at collection, and a registry costs about 5 ms to build. |
| 7D-2 #432, runner | `gc.freeze()` after collection; full suite | 535.5 and 494.9 / 3,466.6 and 3,508.0 (+22.5% and +13.2% wall / +14.4% and +15.8% CPU) | rejected | Under 3.14's collector, freezing made later collections cost more. |
| 7D-2 #432, runner | **GC threshold (50,000, 20, 20)** in `tests/conftest.py`; full suite | 437 / 3,030 → median 407.5 / 2,783.3 of three runs (−6.8% / −8.1%) | kept | The suite allocates large graphs in bursts, so the default young threshold collects often and frees little. 200,000 did no better and 10,000 gained half. On 3.13 it cut user CPU about 20%. |
| 7D-2 #432, CI interpreter | **CPython 3.14 against 3.13** (`setup-python`); full suite locally | 3.13 about 560 / 3,691 → 3.14 about 437 / 3,030 (−22% / −18%) | kept | CI had stayed on 3.13 while the code ran locally on 3.14. The interpreter alone saved about a fifth. Final head: 410.4 / 2,804.1. |
| 7D-3 #433, CI | Four shards → two standard runners (`SHARD_COUNT = 2`); three `verify` runs of the PR head | 4-shard `main` sample: 6,489 worker-s, slowest job about 9.7 min, wait about 11.2 min → 2 runners: median 7,786 worker-s, slowest job 17.7 min, wait 19.1 min | no local change | One runner would need about 28 min, so two. Job-minutes stayed about flat (about 35 against 31) and the wait grew. Those three runs landed mostly on EPYC 7763 hosts, which run the same work about 1.4× slower than EPYC 9V45/9V74. |

**Post-7D column.** Local numbers come from `main` at `f5076fe0d` (this PR changes no code). Full `pytest` ran twice under the heavy-run lock with no other pytest process: 5,537 passed, 418.4 s / 2,879.5 s and 413.2 s / 2,827.8 s. The column takes their mean, −7.6% user CPU against Post-7C. `perf_probe.py run` used seven repeats in one session (IQRs: project 1.1 ms, run 0.34 ms, reference 3.2 ms, live 7.7 ms, lattice 0.37 s, mortgage 0.04 s, age-blindness 0.17 s). The in-process workloads (`project` through `live`) do not load `tests/conftest.py`, so 7D's GC threshold does not reach them and they stay flat. The `node:` workloads run pytest, which loads it: lattice −8.4% and mortgage −4.6% against Post-7C. Age-blindness (−2.0%) now runs 39 cases instead of one test. CI is [main run 50637923604](https://github.com/mattidell/attestory/actions/runs/50637923604), the push of the 7D-3 merge, two runners, attempts 1–3 with all jobs re-run each time and every attempt green. Artifacts were downloaded before each re-run. Worker-s were 5,534 / 6,737 / 5,246, summed JUnit sessions 1,411 / 1,723 / 1,339 s, slowest session 814.1 / 887.8 / 784.4 s and user CPU 5,210 / 6,508 / 4,918 s; the column takes the medians. The slowest shard job, including setup, took 14.2 / 15.4 / 13.9 min and the workflow wait 15.4 / 16.7 / 15.0 min (median 15.4). This run landed on faster hosts (EPYC 9V74, Xeon 6975P-C and Xeon 8573C) than 7D-3's three samples, which accounts for most of the 7,786 → 5,534 worker-s difference. The weights in `tools/ci-node-durations.json` come from attempt 1: 5,584 matches, zero missing or stale. The three tests 7D-1 split now carry per-case weights. Attempt 1's shards were uneven (597 and 814 s) on the old weights and mixed hosts.

#### Stage 7 outcome

Stage 7 is complete. Against Post-6B, the local full suite fell from 824.6 s / 5,936 s to 415.8 s / 2,853.7 s (−50% wall, −52% user CPU). CI fell from 14,091 to 5,534 worker-s (−61%) on half the runners. Every production change matched all 929 reference cases and the portability test, and plain CPython stays the only path CI runs.

| Target | Result | Met |
| :--- | :--- | :--- |
| Local full `pytest` under 300 s (stretch 90 s) | 415.8 s | No |
| CI `verify` under 10 min on 1–2 runners (stretch 5 min) | 2 runners; median wait 15.4 min, 13.6 min slowest session; 19.1 min on 7D-3's slower hosts | No |
| A measured lesson for each technique | 7A-0 through 7D-3, carried in above; the durable ones are in [`docs/specs/performance.md`](../specs/performance.md) | Yes |

Most of the gain came from the cheapest layer. 7A's plain-Python algorithm and cache fixes cut 46% of user CPU, and 7D's runner settings about 8% more. mypyc (1.08×) and both native experiments failed their gates and are not in CI. The remaining suite time is spread across the runner, the evaluator, the lattice oracle and live coordinator tests. Neither target is close to a single remaining hotspot, so a further cut means a new measured plan, such as moving live case grids to rule slices (`docs/workflow.md`, "Test layers"), or a third runner if the CI wait matters more than runner-minutes. Neither is started here.

**After the closeout: back to four runners** (owner decision, 2026-12-20). The repository is public and the owner rarely runs PRs concurrently, so total wait is the metric, not the fewest viable runners. Four runners waited about 11.2 min after 7D-2 (`main` run 50631293990), against a 15.4–19.1 min median on two, for about the same job-minutes. `SHARD_COUNT` and the `ci.yml` matrix return to 4; the weights pack for any count, so they were not re-imported, and no new timing runs were taken. The scorecard's Post-7D column still records the two-runner measurement.

**Open items carried forward.** The algorithmic leads recorded under 7B (`build_pinned_dependency_edges` rescans and the `marshal_run_context` sources loop). Known flakes: `tests/test_chrome_test_resources.py::test_owner_without_trace_fails_at_injected_allowance` (`BrokenPipeError`) and the one-off xdist worker crash in `tests/test_incremental_lattice.py::test_historical_first_read_snapshot_survives_fold_without_retaining_index` (7B).

---

## 5a. Post-Stage 4–7 / Pre-2B Deferred Product & Content Backlog

Items surfaced during Stage 2A-3 and intentionally deferred until the post-4–7 product design pass (Stage 2B) establishes the unified model for questions, findings, facts, and defaults. Stage 2B plans every item (Stage 2B, "§5a mapping"):

1. **Form 1040 line 2b negative-income overage bug (`rule.form1040-line2b.v8.json`):** Introduced in `a43c00982` (core v38, pre-Stage 2A). All three selection branches (`neither`, `legacy`, `new`) use `"when": true`, dropping the `positive_total >= adjustments_total` guard still documented in `form1040.line-2b.form-field.v7.json`. A `$1,200` nominee adjustment against `$1,000` Box 1 interest publishes `-200` on line 2b and lowers line 9 (`50,000 → 49,800`). Guarded by strict `xfail` in `tests/test_schedule_b_interest_adjustments.py::AdjustmentLifecycleCases::test_overage_never_publishes_negative_line2b`. **Done (#440).** The guard is restored on `rule.form1040-line2b.v8.json` only. `rule.form1040-line2b-rounded.json` is unchanged; on an overage the rounded form line fails closed, and its `blocked` explanation misdescribes the cause (open for 2B-2d onward).
2. **Unused QDCG answer (`schedule-d-required`):** Still declared in the QDCG vocabulary even though no question asks it and line 16 reads Exception 1 instead. Owner call: remove in the post-4–7 pass. **Done (#440).** Removed `tax.us.2025.schedule-d-required` from the QDCG vocabulary and its test readers; the `.conclusion` fact stays.
3. **Asymmetric sale validation:** `record_sale` accepts invalid wash / code-W sales that `correct_sale` refuses. **Done (#441).** `record_sale` runs the same declarative family validation and identity-exclusivity checks as `correct_sale`.
4. **Reference-corpus coverage gaps:** Zero committed reference returns in `tests/fixtures/reference_outputs/` have positive qualified dividends (line 3a) or answer age/blindness `"yes"`; coverage currently relies solely on retargeted live tests (`QualifiedDividendArithmetic`, `tests/test_age_blindness_asked.py`). **Done (#444).** Seven `demo/coverage` lists cover qualified dividends and age or blindness "yes"; the live corpus is 936 lists.
5. **Sale question naming:** Code that names the specific sale in a question only matches retired per-column sale facts (ADR 0092) and never fires on `v1`. Decide whether to delete or extend to per-sale questions. **Done (#443).** Deleted the dead sale-naming code.
6. **Spouse identification questions on single returns:** `v1` asks spouse identification questions on every return; unanswered, the two spouse-TIN credit rules (`ctc.spouse-ssn-or-itin-effective`, `odc.spouse-tin-effective`) stay blocked on 912 of 929 reference returns. **Done (#442).** Those two rules are inapplicable unless the return is married filing jointly.
7. **Question rationales:** Re-evaluate the 26 `"no"`-is-material questions (~10 absence-phrased reword candidates, ~16 IRS-phrased eligibility tests) in `docs/plans/question-rationale/report.md` once the Stage 2B standing-assumption design is set. **Done (#458 to #464).** All 26 keep their wording. Fifteen are absorbed by a default and asked only when it is off or withheld; 11 stay asked. The report's 2026-12-23 addendum gives the disposition and reason for each.
8. **Form 1040 line 25b `statementLabel` drop (`rule.form1040-line25b.v11.json` / `packages/derivation/presentation/questions/statement.py`, `_StatementQuestions.targets`):** `rule.form1040-line25b.v11.json` evaluates `box4-amounts-ready` before `require_paired` and the runner pins that finding with `origin="assertion"`, causing `_StatementQuestions.targets` to fail closed and drop `statementLabel` on line 25b questions. Guarded by strict `xfail` (`_LINE25B_REGRESSION_XFAIL`, 17 cases) in `tests/test_statement_question_labels_live.py` so fixing it will fail loudly and prompt removing the marker. **Done (#441).** Line 25b questions keep `statementLabel`. The cause was the `origin == "derived"` check in `_StatementQuestions.targets` (the pin is `origin="assertion"`), not the `require_paired` ordering this item named; the rule is unchanged.
9. **Schedule 8812 line 18a reads EIC `no-unsupported-situations` on every return (`rule.ctc-sch8812-line-18a`):** Even a childless return with income far above EIC limits blocks Schedule 8812 (and downstream Form 1040 lines 19, 24, 28–37) until `eic.no-unsupported-situations` is answered, even though EIC itself would not ask it there. Candidate over-asking to settle in the Stage 2B question/defaults pass. **Done (#442).** Line 18a reads that EIC answer only where the additional child tax credit is reachable, following both Part II-A stops. The plan was wrong that Form 1040 lines 19, 24 and 28–37 would release: no Form 1040 line moves, because line 19 reads Schedule 8812 line 14, upstream of 18a.
10. **Example citation-walk HTML renderer skips `explanationGraph` on `presentation-model.v1` (`tools/presentation_harness/examples/pages/citation-walk.v1.html:316`):** `sharedSection()` returns `null` when `FIXTURE.schema === "presentation-model.v1"`, while the engine now emits only `presentation-model.v1` (`PRESENTATION_MODEL_VERSION` in `packages/derivation/presentation/shared.py`). The real product page passes; the example-harness variant is guarded by a strict `xfail` param in `tests/test_citation_walk_page_mechanics.py::test_shared_explanation_disclosure_is_available`. **Done (#443).** The example renderer draws `explanationGraph` on `presentation-model.v1`.
11. **Broken Form 1099-B Track 0 evidence loader (`docs/phases/engine-breadth/milestones/sale-family-audit-evidence/prototype.py`):** Reads removed `package.core-calculations.v81.json` at import time, breaking `tools/recorded_replay.recorded_lists()` and `tools/reference_outputs.py corpus()`. Decide in the post-4–7 pass whether to retire or retarget the corpus helper. **Done (#439).** The oracle no longer calls `recorded_lists()`, `tools/republish_core.py` republishes core v1, and the 2B edit policy is in the instruction files. Left open: dead old-core paths in `tools/recorded_replay.py`; broken `tests/test_f1099b_backup_withholding_v83.py::track0()`; five dormant generators; historical sale-page pins.

---

## 6. Handoff Rules for Incoming Agents

- **Do not expand scope across stages.** Finish, measure, independently review, and merge one stage before starting the next.
- **No synthetic shortcuts on real invariants.** Keep data safety (`envelope_scan`), strict schema rejection on published schemas, and delete-and-rerun reproducibility intact at every commit.
- **Measure before and after.** Every performance-affecting stage (Stages 2A, 4, 4b, 6, 7) records local wall/CPU time and CI worker-seconds (summed test time across workers; the summed shard time is a different number) directly in the PR description and updates this plan's status table.
- **Prefer small, readable modules.** Avoid growing any single Python file past ~600–800 lines when refactoring.
