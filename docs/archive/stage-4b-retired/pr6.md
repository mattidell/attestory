# Stage 4b retirement ledger for PR 6 (goldens and recorded replay)

Deliverable 2, PR 3 of `docs/plans/simplification-and-python-plan.md`.

## Inventory

On the pre-change tree, list every file under `packages/sample_data/*/presentation/`
and `packages/sample_data/derivation/explanation_sharing/` (42 presentation-model
files and two other explanation-sharing snapshots) and every file under
`tools/presentation_harness/examples/pages/citation-walk-fixtures/` (13 page
fixtures). For each file, search the whole tree for its file name, then for the
directory constants and generators that build the name. Evidence notes under
`docs/phases/`, `docs/legibility-audits/` and `docs/milestone-retrospectives/`
cite many of these files by name; they are history and read nothing at run
time, so they are not counted as readers. Paths below are relative to
`packages/sample_data/` unless they start with `tests/` or `tools/`.

### Readers before the change

| Files | Reader | How it was used |
| --- | --- | --- |
| `form_1099_withholding/presentation/` (2) | `tests/test_form_1099_withholding_presentation.py` | Whole-model equality with a fresh run |
| `senior_and_dependent_deductions/presentation/` (2) | `tests/test_senior_and_dependent_deductions_presentation.py` | Whole-model equality with a fresh run |
| `dependent_tie_breaker/presentation/` (4), two `other_dependents_credit` models, the two models of each of `child_tax_credit` and `eic_qualifying_children`, and the six exact-pin companions | `tests/test_dtb_presentation.py` | Validated three frozen files; compared the visible sections of eight frozen files with their frozen exact-pin companions |
| `k1_interest_breadth/presentation/malformed-k1-line2b…` | `tests/test_k1_interest_breadth_integration.py` (through `tools/generate_k1_interest_breadth_goldens.py`) | Asserted two values in the frozen file |
| `f1098e_student_loan_interest_track6/presentation/universal-violation…` | `tests/test_blocked_text_with_questions_t1.py` | Asserted the fields of one section of the frozen file |
| `f1098e_student_loan_interest_track6/presentation/` (3) | `tests/test_sli_line21_explanation_data.py` (`GoldensUnchanged`) | Historical flat models run through `project_presentation_v1` |
| `nominee_return_integration_contract/presentation/provenance-groups…` | `tests/derivation/test_attachment_rule_v11.py` | Input to validator mutation tests |
| `derivation/explanation_sharing/presentation-model.v2.json` | `tests/derivation/test_explanation_graph.py` | Historical saved model the validator must refuse |
| `tools/…/citation-walk-fixtures/production-shaped.v1.json` | `tests/test_presentation_l2_integration.py` (through `tools/generate_presentation_l2_golden.py`) | Byte-for-byte equality with a fresh run, strict validation, local-path check |
| `tools/…/citation-walk-fixtures/` (all 13) | Manifests under `tools/presentation_harness/examples/manifests/`: `citation-walk.v1` (baseline and the three `t*` fixtures), `capital-gain-distributions-line7a.v1` (the four `cgd-*`), `schedule-d-covered-ltcg-8a.v1` (the four `sdcl-*`), `citation-walk-production-shaped.v1` (`production-shaped`) | Manual harness runs only. No pytest or `node --test` test loads these manifests (`manifest.test.mjs` loads only `smoke.v1` and `invalid-cases.v1`) |
| `k1_interest_breadth/presentation/malformed-k1-line2b…` | Manifest `k1-interest-breadth.v1` | Manual harness run only |
| `schedule_d_covered_ltcg_8a_t2/presentation/` (5) and four `sdcl-*` page fixtures | `tools/generate_schedule_d_presentation_t3_goldens.py` only | Generator output; no test read them |
| `earned_income_credit`, `refund_or_amount_owed`, `tax_on_taxable_income` (2 each), `form1099div_box7_direct_ftc`, `form1099g_box1_schedule1_line7`, `schedule_b_interest_adjustments` (1 each), `k1_interest_breadth/presentation/mixed-1099int-k1…`, `derivation/explanation_sharing/` `presentation-model.exact-pins.v2.json`, `graph.v1.json`, `npe-walk.v4.json` | None (the `tax_on_taxable_income` test only defined constants) | Unread |

## Changed tests

| Test | Change | What now holds the behavior |
| --- | --- | --- |
| `test_form_1099_withholding_presentation.py::…::test_unemployment_golden_regenerates_and_matches` | Retired | `test_unemployment_lines` now also validates the projected model; it, `test_line_25b_citation_sites_name_each_withholding_pin`, `test_line_25b_form_field_names_each_withholding_form` and `test_line_25b_explanation_reaches_each_withholding_finding` assert the lines, citations, field text and walk the golden froze |
| `test_form_1099_withholding_presentation.py::…::test_social_security_golden_regenerates_and_matches` | Retired | The same, through `test_social_security_lines` |
| `test_senior_and_dependent_deductions_presentation.py::…::test_joint_65_presentation_golden` | Renamed `test_joint_65_presentation`; whole-model equality replaced by validation of the projected model | Its own assertions on lines 12e and 13b and the machine-path check, plus `test_line_13b_explanation_reaches_schedule1a_part_v` |
| `test_senior_and_dependent_deductions_presentation.py::…::test_dependent_66_blind_presentation_golden` | Renamed `test_dependent_66_blind_presentation`; as above | Its own line assertions, plus `test_line_12e_explanation_reaches_dependents_worksheet` |
| `test_dtb_presentation.py::test_committed_goldens_remain_loadable` | Retired | It validated frozen files produced by the current core at Stage 2A-3, not older saved output. Every presentation test in the module validates its fresh run's model; historical saved-model acceptance stays in `test_attachment_rule_v11.py` and `test_sli_line21_explanation_data.py::GoldensUnchanged` |
| `test_dtb_presentation.py::test_exact_pin_companions_preserve_the_goldens_visible_sections` | Retired | None needed: it compared frozen files with other frozen files and ran no product code |
| `test_k1_interest_breadth_integration.py::…::test_k1_n13_non_numeric_k1_section_is_redacted_without_sibling_loss` | Kept; the three lines that read the frozen malformed model removed | The test still builds the malformed model in memory from a fresh run and checks the renderer's containment code |
| `test_blocked_text_with_questions_t1.py::test_saved_blocked_line_without_questions_keeps_its_explanation` | Retired | None needed: it asserted fields of a frozen file and ran no product code. A current run gives every blocked line questions (all 15 blocked lines of the `unanswered` answer fixture have reasons and question references), and `test_live_two_blocked_lines_with_questions_show_field_explain` covers the field explanation on blocked lines |
| `test_presentation_l2_integration.py::GoldenRegeneration` (four tests) | Replaced by `ProductionShapedRun::test_regeneration_is_deterministic_valid_and_has_no_local_path` | Two fresh runs are equal, the model validates strictly, carries no local path and publishes the expected values on lines 1a, 2b, 3a, 3b, 9, 11a, 12e, 15, 16 and 24; the byte-for-byte comparison with a committed file is gone |

`tools/generate_presentation_l2_golden.py` moved to
`tests/helpers/production_shaped_run.py` (without the code that wrote the
fixture), since its only remaining callers are
`tests/test_presentation_l2_integration.py` and
`tests/test_presentation_live_session.py`.

## Retired files

- 37 of the 42 presentation-model files: the 36 under `packages/sample_data/*/presentation/`
  other than the four kept below, and
  `packages/sample_data/derivation/explanation_sharing/presentation-model.exact-pins.v2.json`.
- `packages/sample_data/derivation/explanation_sharing/graph.v1.json` and `npe-walk.v4.json`.
- All 13 page fixtures in `tools/presentation_harness/examples/pages/citation-walk-fixtures/`
  and the five manifests that read them.
- `tools/generate_k1_interest_breadth_goldens.py` and
  `tools/generate_schedule_d_presentation_t3_goldens.py`.
- `tests/test_schedule_d_covered_ltcg_8a_t2_coordinator.py` (it held no tests and
  existed for the Schedule D generator) and the rest of
  `packages/sample_data/schedule_d_covered_ltcg_8a_t2/` (adoptions and publication
  surface that only that module read).

`docs/runbooks/presentation-real-session.md` cited the production-shaped manifest
for the page's fixed section set; it now cites the projection.

## Kept files

These are saved models from earlier versions that a test feeds to the current
reader. They are inputs, not whole-model goldens: no test compares a run with
them.

| File | Test | Behavior |
| --- | --- | --- |
| `f1098e_student_loan_interest_track6/presentation/` (3) | `test_sli_line21_explanation_data.py::GoldensUnchanged` | The flat reader accepts old flat models and does not invent a line 21 explanation for them |
| `nominee_return_integration_contract/presentation/provenance-groups…` | `test_attachment_rule_v11.py` | The validator accepts the sample and refuses each provenance mutation |
| `derivation/explanation_sharing/presentation-model.v2.json` | `test_explanation_graph.py::test_historical_mismatched_saved_graph_is_preserved_and_refused` | The validator refuses a historical saved model whose graph no longer matches |

## Recorded replay

Decision: the recorded-replay corpus stays as a reference corpus.

- It is the source of the Stage 2A oracle. The v81 to v85 fixtures under
  `tests/fixtures/` hold the 775 recorded lists `tools/recorded_replay.recorded_lists`
  reads; `tools/reference_outputs.py` turned them (with the demo starts) into the
  929 version-free inputs and invariant records in `tests/fixtures/reference_outputs/`.
  That is the only whole-return check that a change leaves tax behavior alone, and
  Stage 6B rewrites the derivation code it guards (`REFERENCE_OUTPUTS=1` runs the
  whole corpus).
- It is cheap in CI. `test_reference_outputs` runs one list per source (25.7
  worker-s); `test_recorded_replay` and `test_recorded_replay_full_surface` test the
  tool (2.7 and 44.7 worker-s). Together about 73 of 15,155 worker-s (0.5%). The
  modules that own the v81 to v86 fixtures (`test_code_b_sales_v81`,
  `test_sale_family_audit_v82`, `test_f1099b_backup_withholding_v83`,
  `test_f1099b_box7_loss_v84`, `test_f1099b_box4_only_v85`,
  `test_f1099b_selection_keyed_collect_v86`) cost 0 worker-s.
- It is not a golden. The records are normalized invariants of a run, and the
  full-surface comparison compares two runs of the same list; neither compares a
  run with a committed presentation model.
- `tools/recorded_replay.py` is also a shared harness (`_get_harness`,
  `resolve_core`, `saved_output`): 16 test modules call it besides the two that
  test the tool itself. Moving those helpers into `tests/helpers/` would change
  no test's coverage or cost.
- The raw v81 to v83 tables are also read directly by test modules
  (`test_sale_family_audit_v82` reads the v81 and v82 tables;
  `test_f1099b_selection_keyed_collect_v86` loads the v83 table at import), so
  they cannot retire on their own.

## CI worker-seconds

Before, from `tools/ci-node-durations.json` (run 49159659745): the nine changed
modules total 266.5 worker-s; the retired or rewritten tests in them 17.3. The
after numbers are on the PR. The payoff of this PR is test quality and repository
size (about 443,000 lines of frozen models and fixtures), not CI time.
