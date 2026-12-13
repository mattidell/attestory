# Stage 4b retirement ledger for PR 3

The correction session, its resumption, and the remaining student-loan
browser modules now assert tax behaviour on the runtime and the slice model.
Two live witnesses keep the real path:

- **W-session**: tests/test_sli_correction_session.py::CorrectionSessionWitness::test_outcome_routes.
  The runner's own opening (`CorrectionRuntime.initialize` on the base seed,
  live coordinator), choose and confirm over HTTP with the exact token, one
  durable successor answer, one live recalculation under the successor's
  name, and the outcome recovered by that token. The recalculation's own
  line 21 is asserted: no value, blocked, Cedar's row `loan-cost-no` and
  named by the loan-cost reason, Birch's row unchanged.
- **W-reopen**: tests/test_sli_correction_resumption.py::SavedAccountResumption::test_completed_correction_survives_process_kill.
  Confirm once, SIGKILL the runner, reopen in a new process, and read back
  the recovered answer, its predecessor and the saved result, with nothing
  written by opening.

The two real-crash cases in the resumption module stay live too: a save
whose recalculation never returned, and a recalculation killed after its
started record.

## How the slice stands in for the coordinator

`tests/helpers/correction_runtime.py` opens the committed seed bytes (the
same bytes `initialize` writes when it appends the seed) with
`CorrectionRuntime.open`, and gives the runtime its `coordinate_run` seam.
`SliceCalculation` calculates the acts it is given on the validated
worksheet slice, leaves a started and a completed record through the
`records` functions the production executor uses, and writes the
presentation model under `outputs`. `RefusedCalculation` refuses as the
coordinator refuses. No test patches the runtime; the seam is assigned.

## Which lane

The runtime, view, transport and reopen modules do not drive the
coordinator, but every class that opens a committed seed calculates it on
the worksheet slice (both runners and the presentation model) at 2 to 4.5
seconds a call under xdist. Those classes are marked `live` explicitly, with
that reason in each module. The pure units (choices, resolver, cancel,
surface, neighbour, relationship wording on short logs, redaction, named
states, admission, the served page, opening refusals) stay in the fast lane.

## Live and slice comparison

Basis column, as in PR 2: "builder comparison" rows were compared once, by
hand, while this PR was built; "live witness" rows are asserted by the
named coordinator test on every full run; "slice only" rows were never run
through the coordinator in this PR; "unit" rows never needed a calculation.

One committed test now runs both on every full run:
tests/test_sli_correction_session.py::SliceStandInMatchesTheCoordinator::test_the_stand_in_line21_view_equals_the_coordinators
gives the runtime a `coordinate_run` that calls the live coordinator and
`SliceCalculation` on the same acts, for the base and D1 states, at the
opening and after one correction (Autumn's loan cost yes to no), and
requires the two line 21 views to be equal after the normalization below.

For the builder comparison, each committed state was opened with
`CorrectionRuntime.open` on its seed bytes and calculated by a
`coordinate_run` that ran both the live coordinator (with the core
calculations surface) and `SliceCalculation` on the same acts, then
corrected once through the runtime. The runtime's line 21 view (rows,
value, disposition) of the two models was compared after generated derived
finding ids were set aside and rows were ordered by lender; row order
differs between the two, and no test relies on it.

| State and step | Line 21 value | Disposition | Rows | Line 21 view |
| --- | --- | --- | ---: | --- |
| base, opening | 2300 | published_value | 2 | same |
| base, Cedar loan cost yes to no | none | blocked | 2 | same |
| shared, opening | 2150 | published_value | 2 | same |
| shared, the shared answer yes to no | none | blocked | 2 | same |
| blocked, opening | none | blocked | 2 | same |
| blocked, Cedar loan cost no to yes | 2300 | published_value | 2 | same |
| d1, opening | 2500 | published_value | 2 | same |
| d1, Autumn loan cost yes to no | none | blocked | 2 | same |
| duplicate-labels, opening | 2000 | published_value | 2 | same |

## Browser tests that remain

All are tax-free: synthetic replies or a synthetic model, and assertions on
controls, classes and request counts, never page text.

- tests/test_correction_page_mechanics.py, the real correction page against
  a scripted session: a refused choice offers nothing further and a
  confirmed one shows its outcome, also after a reload; a lost confirm reply
  is recovered after reload with one confirmation sent, and a foreign stored
  token is dropped; one "Calculate again" sends one retry; an opened
  account's calculation states an explicit refusal ("This session did not
  calculate.", the one fixed note checked) and recovers a lost reply. Every
  flag a journey reports is read from the page.
- tests/test_citation_walk_page_mechanics.py, the citation-walk page on a
  synthetic flat model: supplied reasons replace a field's generic blocked
  sentence and remedy; technical details are a focusable disclosure absent
  from the collapsed view; a section that cannot be drawn is contained.
- tests/test_chrome_test_resources.py runs two of the correction journeys
  on one shared browser.

## Retired or moved tests

Paths are relative to the repository root.

| Test | Why | What covers the invariant now | Basis |
| --- | --- | --- | --- |
| tests/test_sli_correction_session.py::ChoicesEnumeration::test_shared_borrowing_two_forms_is_one_choice | Moved unchanged out of the live module. | tests/test_sli_correction_runtime.py::ChoicesEnumeration::test_shared_borrowing_two_forms_is_one_choice | unit |
| tests/test_sli_correction_session.py::ChoicesEnumeration::test_two_distinct_borrowings_stay_two_choices | Moved unchanged. | tests/test_sli_correction_runtime.py::ChoicesEnumeration::test_two_distinct_borrowings_stay_two_choices | unit |
| tests/test_sli_correction_session.py::ChoicesEnumeration::test_empty_presentation_yields_no_choices | Moved unchanged. | tests/test_sli_correction_runtime.py::ChoicesEnumeration::test_empty_presentation_yields_no_choices | unit |
| tests/test_sli_correction_session.py::ResolveOutcomes::test_current | Moved unchanged. | tests/test_sli_correction_runtime.py::ResolveOutcomes::test_current | unit |
| tests/test_sli_correction_session.py::ResolveOutcomes::test_superseded_names_the_current_one | Moved unchanged. | tests/test_sli_correction_runtime.py::ResolveOutcomes::test_superseded_names_the_current_one | unit |
| tests/test_sli_correction_session.py::ResolveOutcomes::test_no_target_after_withdrawal | Moved unchanged. | tests/test_sli_correction_runtime.py::ResolveOutcomes::test_no_target_after_withdrawal | unit |
| tests/test_sli_correction_session.py::ResolveOutcomes::test_box_witness_is_not_a_target | Moved unchanged. | tests/test_sli_correction_runtime.py::ResolveOutcomes::test_box_witness_is_not_a_target | unit |
| tests/test_sli_correction_session.py::Cancel::test_cancel_leaves_log_revision_unchanged | Moved unchanged. | tests/test_sli_correction_runtime.py::Cancel::test_cancel_leaves_log_revision_unchanged | unit |
| tests/test_sli_correction_session.py::SurfaceArtifact::test_resolves_and_serves_bytes_equal_to_manifest_entry | Moved unchanged. | tests/test_sli_correction_runtime.py::SurfaceArtifact::test_resolves_and_serves_bytes_equal_to_manifest_entry | unit |
| tests/test_sli_correction_session.py::Neighbor::test_prepare_review_cards_still_carry_no_clues | Moved unchanged. | tests/test_sli_correction_runtime.py::Neighbor::test_prepare_review_cards_still_carry_no_clues | unit |
| tests/test_sli_correction_session.py::Admission::test_malformed_and_unknown_token_refused_without_echo | Moved to the transport module with its stub runtime. | tests/test_sli_correction_transport.py::Admission::test_malformed_and_unknown_token_refused_without_echo | unit (loopback) |
| tests/test_sli_correction_session.py::Repair1Distinguishability::test_choose_then_confirm_refuses_an_indistinguishable_pair | Merged with the redacted indistinguishable case. The twin borrowings are appended to the committed base seed's bytes instead of a reseeded log. | tests/test_sli_correction_runtime.py::Distinguishability::test_an_identical_unrelated_twin_refuses_redacted_and_writes_nothing | unit |
| tests/test_sli_correction_session.py::Correction1RedactedRefusal::test_indistinguishable_choice_is_redacted | Merged with Repair1. | tests/test_sli_correction_runtime.py::Distinguishability::test_an_identical_unrelated_twin_refuses_redacted_and_writes_nothing | unit |
| tests/test_sli_correction_session.py::Correction1LabelsAsDisplayed::test_whitespace_only_label_difference_refuses | Moved to the opened base seed. | tests/test_sli_correction_runtime.py::Distinguishability::test_whitespace_only_label_difference_refuses | unit |
| tests/test_sli_correction_session.py::Correction1LabelsAsDisplayed::test_case_difference_alone_stays_distinguishable | Moved to the opened base seed. | tests/test_sli_correction_runtime.py::Distinguishability::test_case_difference_alone_stays_distinguishable | unit |
| tests/test_sli_correction_session.py::Correction2FreshDisplay::test_every_outcome_shows_its_own_plain_word_phrase | Moved; its runtime already used a short synthetic log. | tests/test_sli_correction_runtime.py::RelationshipMeaning::test_every_outcome_shows_its_own_plain_word_phrase | unit |
| tests/test_sli_correction_session.py::Correction2StaleConfirmation::test_outcome_change_after_prepare_refuses_without_writing | Moved. | tests/test_sli_correction_runtime.py::RelationshipMeaning::test_outcome_change_after_prepare_refuses_without_writing | unit |
| tests/test_sli_correction_session.py::Correction2SavedEvidenceCarriesOutcome::test_saved_choices_shown_carries_the_outcome_phrase | Moved. The recalculation after the save is refused through coordinate_run, so the old incidental live refusal no longer runs; the saved evidence is the subject. | tests/test_sli_correction_runtime.py::RelationshipMeaning::test_saved_choices_shown_carries_the_outcome_phrase | unit |
| tests/test_sli_correction_session.py::Repair2RelationshipMeaning::test_financing_withdrawal_after_prepare_is_not_saved | Merged with the redacted stale case on the opened base seed. | tests/test_sli_correction_runtime.py::RelationshipMeaning::test_financing_withdrawn_after_the_review_is_shown_is_not_saved | unit |
| tests/test_sli_correction_session.py::Correction1RedactedRefusal::test_stale_confirmation_refusal_is_redacted | Merged with Repair2; also asserts no log write and no correction evidence. | tests/test_sli_correction_runtime.py::RelationshipMeaning::test_financing_withdrawn_after_the_review_is_shown_is_not_saved | unit |
| tests/test_sli_correction_session.py::Correction1RedactedRefusal::test_forced_admission_refusal_is_redacted | Its mock.patch on the tax recorder's apply_contribution_batch is gone. The redaction is checked on the classifier the confirm path calls, with a refusal carrying record, contribution and demo identifiers. The confirm path's catch is exercised by the stale case. | tests/test_sli_correction_runtime.py::RedactedRefusal::test_an_unclassified_recorder_refusal_reports_only_the_fixed_sentence; tests/test_sli_correction_runtime.py::RelationshipMeaning::test_financing_withdrawn_after_the_review_is_shown_is_not_saved | unit |
| tests/test_sli_correction_session.py::Repair3HonestOutcomes::test_calculation_refusal_reports_saved_not_calculated | Moved; the refusal is supplied through the coordinate_run seam (assigned, not patched). Also asserts one correction act and no refusal text. | tests/test_sli_correction_runtime.py::HonestOutcomes::test_calculation_refusal_reports_saved_not_calculated | unit |
| tests/test_sli_correction_session.py::Repair3HonestOutcomes::test_exception_in_live_coordinate_run_reports_saved_not_calculated | Moved; the exception comes through coordinate_run. | tests/test_sli_correction_runtime.py::HonestOutcomes::test_exception_while_calculating_reports_saved_not_calculated | unit |
| tests/test_sli_correction_session.py::Repair3HonestOutcomes::test_presentation_read_failure_reports_saved_not_calculated | Moved; the unreadable result comes through coordinate_run. | tests/test_sli_correction_runtime.py::HonestOutcomes::test_unreadable_result_reports_saved_not_calculated | unit |
| tests/test_sli_correction_session.py::Repair3HonestOutcomes::test_second_confirm_on_same_token_returns_recorded_outcome | Moved; the first confirm recalculates on the slice. | tests/test_sli_correction_runtime.py::HonestOutcomes::test_second_confirm_on_same_token_returns_recorded_outcome | unit + slice |
| tests/test_sli_correction_session.py::RetryAfterSavedNotCalculated::test_retry_writes_no_act_and_recovers_the_saved_correction | The first recalculation used to be a real coordinator refusal of a stale revision, forced by a test subclass that patched coordinate_run. It is now a refusal through the seam, then the slice. The second retry is refused, which still shows a retry writes no act. | tests/test_sli_correction_runtime.py::Retry::test_retry_writes_no_act_and_recovers_the_saved_correction | unit + slice |
| tests/test_sli_correction_session.py::RetryAfterSavedNotCalculated::test_retry_before_any_correction_refuses | Moved to a short synthetic log. | tests/test_sli_correction_runtime.py::Retry::test_retry_before_any_correction_refuses | unit |
| tests/test_sli_correction_session.py::RetryTransport::test_retry_route_recovers_saved_not_calculated | Over loopback on the opened runtime. | tests/test_sli_correction_transport.py::RetryRoute::test_retry_route_recovers_saved_not_calculated | unit (loopback) + slice |
| tests/test_sli_correction_session.py::RecoveryRuntime::test_calculated_outcome_is_recovered_by_its_own_token | Split in two: the calculated outcome, and a second token refused before saving. | tests/test_sli_correction_runtime.py::Recovery::test_calculated_outcome_is_recovered_by_its_own_token; tests/test_sli_correction_runtime.py::Recovery::test_a_second_token_refused_before_saving_keeps_its_own_outcome | unit + slice |
| tests/test_sli_correction_session.py::RecoveryRuntime::test_saved_not_calculated_outcome_is_recovered | Moved; refusal through the seam. | tests/test_sli_correction_runtime.py::Recovery::test_saved_not_calculated_outcome_is_recovered | unit |
| tests/test_sli_correction_session.py::RecoveryRuntime::test_pre_save_not_saved_is_recovered | Moved. | tests/test_sli_correction_runtime.py::Recovery::test_pre_save_not_saved_is_recovered | unit |
| tests/test_sli_correction_session.py::RecoveryRuntime::test_unconfirmed_token_is_not_saved_and_later_confirm_is_refused | Moved. | tests/test_sli_correction_runtime.py::Recovery::test_unconfirmed_token_is_not_saved_and_later_confirm_is_refused | unit |
| tests/test_sli_correction_session.py::RecoveryRuntime::test_unknown_cancelled_and_foreign_tokens | Moved; adds a token with this session's prefix that was never issued. | tests/test_sli_correction_runtime.py::Recovery::test_unknown_cancelled_and_foreign_tokens | unit |
| tests/test_sli_correction_session.py::RecoveryRuntime::test_retry_is_token_bound_and_a_superseded_correction_is_refused | Moved. 'Nothing ran' is the refusing calculation's own call count, not a mock. | tests/test_sli_correction_runtime.py::Retry::test_retry_is_token_bound_and_a_superseded_correction_is_refused | unit + slice |
| tests/test_sli_correction_session.py::RecoveryTransport::test_retry_route_refuses_a_superseded_correction | Over loopback on the opened runtime. | tests/test_sli_correction_transport.py::RetryRoute::test_retry_route_refuses_a_superseded_correction | unit (loopback) |
| tests/test_sli_correction_session.py::RecoveryTransport::test_outcome_routes | Kept as W-session, reduced to one correction: the runner's own opening (initialize), choose and confirm over HTTP with the exact token, one durable successor, one live recalculation, and the outcome recovered by token. The refused, pending and foreign tokens moved to the transport module. | tests/test_sli_correction_session.py::CorrectionSessionWitness::test_outcome_routes; tests/test_sli_correction_transport.py::OutcomeRoutes::test_a_calculated_outcome_is_recovered_by_its_own_token; tests/test_sli_correction_transport.py::OutcomeRoutes::test_a_token_refused_before_saving_keeps_its_own_outcome; tests/test_sli_correction_transport.py::OutcomeRoutes::test_an_unconfirmed_token_is_closed_by_reading_its_outcome | live witness |
| tests/test_sli_correction_session.py::HistoricalResult::test_open_on_earlier_result_after_a_later_correction | The later correction is made in the same runtime rather than by a second seeding, so the displayed answer is superseded the same way. The is_historical flag is a caller statement, checked separately. | tests/test_sli_correction_runtime.py::Historical::test_a_changed_answer_is_shown_as_such_and_the_save_targets_the_current_one; tests/test_sli_correction_runtime.py::Historical::test_historical_is_what_the_caller_states | unit |
| tests/test_sli_correction_session.py::HistoricalResult::test_withdrawn_answer_shows_nothing_to_correct_and_writes_nothing | Moved; also asserts no calculation ran. | tests/test_sli_correction_runtime.py::Historical::test_withdrawn_answer_shows_nothing_to_correct_and_writes_nothing | unit |
| tests/test_sli_correction_session.py::HistoricalResult::test_runtime_not_marked_historical_by_default | Moved. | tests/test_sli_correction_runtime.py::Historical::test_historical_is_what_the_caller_states | unit |
| tests/test_sli_correction_session.py::HistoricalTransport::test_choose_and_confirm_target_the_current_answer | Duplicate of the runtime case over HTTP. The route shapes are covered once in the transport module and the witness. | tests/test_sli_correction_runtime.py::Historical::test_a_changed_answer_is_shown_as_such_and_the_save_targets_the_current_one; tests/test_sli_correction_session.py::CorrectionSessionWitness::test_outcome_routes | unit |
| tests/test_sli_correction_session.py::HistoricalTransport::test_withdrawn_choose_writes_nothing | Duplicate of the runtime case over HTTP. | tests/test_sli_correction_runtime.py::Historical::test_withdrawn_answer_shows_nothing_to_correct_and_writes_nothing | unit |
| tests/test_sli_correction_session.py::NamedStates::test_every_committed_state_seeds_and_runs | Each state's seed is checked to be committed in order (what seeding enforces), and each state opens on the slice in the view module. Every state was opened through the coordinator without refusal in this PR's builder comparison. | tests/test_sli_correction_runtime.py::NamedStates::test_every_committed_seed_is_committed_in_order; the opening tests in tests/test_sli_correction_view.py | builder comparison |
| tests/test_sli_correction_session.py::NamedStates::test_every_state_including_historical_has_a_description | Moved unchanged. | tests/test_sli_correction_runtime.py::NamedStates::test_every_state_including_historical_has_a_description | unit |
| tests/test_sli_correction_session.py::NamedStates::test_readme_names_each_state_command | Moved unchanged. | tests/test_sli_correction_runtime.py::NamedStates::test_readme_names_each_state_command | unit |
| tests/test_sli_correction_session.py::NamedStatesTransport::test_each_committed_state_serves_its_opening | Each state's opening (labels, shared choice, clues, blocked value, D1 denial) is asserted on the slice model per state. The state route's shape is in the transport module and the witness. | tests/test_sli_correction_view.py::BaseCorrection::test_the_opening_offers_both_borrowings; tests/test_sli_correction_view.py::SharedBorrowing::test_one_correction_reaches_both_forms; tests/test_sli_correction_view.py::DuplicateLabels::test_the_same_label_is_offered_twice_with_different_clues; tests/test_sli_correction_view.py::BlockedNoToYes::test_correcting_no_to_yes_unblocks_the_form; tests/test_sli_correction_view.py::D1Attribution::test_each_answer_and_relationship_carries_its_own_borrowing | builder comparison |
| tests/test_sli_correction_session.py::FirstWorkingExample::test_choose_cedar_confirm_yes_to_no | Split: the live path is W-session, which also asserts the recalculated line 21 (no value, blocked, Cedar named by the loan-cost reason, Birch unchanged); the rows after the correction (standing, support, the reason sentence, which names the loan not paying only for school costs and matches the line 21 reason naming Cedar, current and history answers, Birch unchanged, the resolver after the save) are on the slice model; the served page bytes are in the transport module. | tests/test_sli_correction_session.py::CorrectionSessionWitness::test_outcome_routes; tests/test_sli_correction_view.py::BaseCorrection::test_correcting_cedar_blocks_its_row_by_its_own_reason_and_leaves_birch; tests/test_sli_correction_transport.py::ServedPage::test_the_page_served_is_the_adopted_surface_artifact | builder comparison + live witness |
| tests/test_sli_correction_session.py::SharedBorrowingCase::test_one_correction_reaches_both_forms | Moved to the slice model. | tests/test_sli_correction_view.py::SharedBorrowing::test_one_correction_reaches_both_forms | builder comparison |
| tests/test_sli_correction_session.py::SharedBorrowingTransport::test_confirm_route_changes_both_rows | Duplicate of the case over HTTP. | tests/test_sli_correction_view.py::SharedBorrowing::test_one_correction_reaches_both_forms | builder comparison |
| tests/test_sli_correction_session.py::DuplicateLabelsCase::test_distinguishable_pair_shows_different_clues_per_choice | Moved to the slice model. | tests/test_sli_correction_view.py::DuplicateLabels::test_the_same_label_is_offered_twice_with_different_clues | builder comparison |
| tests/test_sli_correction_session.py::DuplicateLabelsCase::test_truly_identical_pair_is_refused_without_writing | Moved to the slice model. | tests/test_sli_correction_view.py::DuplicateLabels::test_the_identical_pair_is_not_offered_and_is_refused_without_writing | unit |
| tests/test_sli_correction_session.py::DuplicateLabelsTransport::test_identical_pair_route_refuses_and_writes_nothing | Duplicate of the case over HTTP. | tests/test_sli_correction_view.py::DuplicateLabels::test_the_identical_pair_is_not_offered_and_is_refused_without_writing | unit |
| tests/test_sli_correction_session.py::BlockedNoToYesCase::test_correcting_no_to_yes_unblocks_the_form | Moved to the slice model. | tests/test_sli_correction_view.py::BlockedNoToYes::test_correcting_no_to_yes_unblocks_the_form | builder comparison |
| tests/test_sli_correction_session.py::BlockedNoToYesTransport::test_confirm_route_unblocks | Duplicate of the case over HTTP. | tests/test_sli_correction_view.py::BlockedNoToYes::test_correcting_no_to_yes_unblocks_the_form | builder comparison |
| tests/test_sli_correction_session.py::Correction4AttributionByIdentity::test_d1_each_answer_carries_its_own_borrowing_before_and_after_correcting_autumn | Moved to the slice model. The recorded-not-used checks are by finding id (Spring's answers before; the older-yes finding after) instead of by sentence text. | tests/test_sli_correction_view.py::D1Attribution::test_each_answer_and_relationship_carries_its_own_borrowing; tests/test_sli_correction_view.py::D1Attribution::test_correcting_autumn_keeps_every_answer_on_its_own_borrowing | builder comparison |
| tests/test_sli_correction_session.py::Correction2RelationshipAttribution::test_d1_financing_and_inclusion_items_carry_their_borrowing_label | Moved to the slice model. | tests/test_sli_correction_view.py::D1Attribution::test_each_answer_and_relationship_carries_its_own_borrowing | builder comparison |
| tests/test_sli_correction_session.py::Correction2RelationshipAttribution::test_shared_borrowing_across_two_forms_carries_its_label_on_both | Moved unchanged. | tests/test_sli_correction_view.py::SharedBorrowing::test_an_inclusion_on_two_forms_carries_its_borrowing_on_both | unit |
| tests/test_sli_correction_session.py::BrowserIntegration::test_choose_confirm_calculated_shows_before_and_after_explanation | Retired: it read tax text from the page. The rows before and after are on the model; choose then confirm is a tax-free journey. | tests/test_sli_correction_view.py::BaseCorrection::test_correcting_cedar_blocks_its_row_by_its_own_reason_and_leaves_birch; tests/test_correction_page_mechanics.py::CorrectionPageMechanics::test_choose_then_confirm_and_a_refusal_offers_nothing_further | builder comparison |
| tests/test_sli_correction_session.py::BrowserIntegration::test_indistinguishable_choice_is_refused_with_nothing_saved | Retired. The refusal and no write are runtime facts; that a refused choice shows an error and no confirmation or outcome is a journey. | tests/test_sli_correction_runtime.py::Distinguishability::test_an_identical_unrelated_twin_refuses_redacted_and_writes_nothing; tests/test_correction_page_mechanics.py::CorrectionPageMechanics::test_choose_then_confirm_and_a_refusal_offers_nothing_further | unit |
| tests/test_sli_correction_session.py::BrowserIntegration::test_financing_change_after_confirmation_shown_is_not_saved | Retired. Not saved with nothing written is a runtime fact; the page shows any outcome it receives (journeys). | tests/test_sli_correction_runtime.py::RelationshipMeaning::test_financing_withdrawn_after_the_review_is_shown_is_not_saved; tests/test_sli_correction_transport.py::RetryRoute::test_a_pre_save_refusal_is_reported_over_the_route | unit |
| tests/test_sli_correction_session.py::BrowserIntegration::test_dropped_confirm_recovers_the_calculated_outcome | Retired. A lost confirm reply is recovered by its token with one confirmation sent, at transport and in the page. | tests/test_sli_correction_transport.py::OutcomeRoutes::test_a_lost_confirm_reply_is_recovered_without_a_second_save; tests/test_correction_page_mechanics.py::CorrectionPageMechanics::test_a_lost_confirm_reply_is_recovered_after_reload_without_a_second_confirm | unit (loopback) |
| tests/test_sli_correction_session.py::Track2Browser::test_retry_page_recovers_the_one_saved_correction | Retired. | tests/test_sli_correction_runtime.py::Retry::test_retry_writes_no_act_and_recovers_the_saved_correction; tests/test_correction_page_mechanics.py::CorrectionPageMechanics::test_calculate_again_starts_one_request | unit + slice |
| tests/test_sli_correction_session.py::Track2Browser::test_historical_page_shows_the_superseded_answer | Retired. The superseded displayed and current answers are runtime fields; the page wording is not asserted. | tests/test_sli_correction_runtime.py::Historical::test_a_changed_answer_is_shown_as_such_and_the_save_targets_the_current_one | unit |
| tests/test_sli_correction_session.py::Track2Browser::test_withdrawn_page_shows_nothing_to_correct | Retired. | tests/test_sli_correction_runtime.py::Historical::test_withdrawn_answer_shows_nothing_to_correct_and_writes_nothing | unit |
| tests/test_sli_correction_session.py::Track2Browser::test_shared_page_lists_both_forms_and_both_rows_change | Retired. | tests/test_sli_correction_view.py::SharedBorrowing::test_one_correction_reaches_both_forms | builder comparison |
| tests/test_sli_correction_session.py::Track2Browser::test_duplicate_label_page_shows_clues_before_choosing | Retired. Clues per choice are on the model; that the chooser shows a clue before choosing is a journey. | tests/test_sli_correction_view.py::DuplicateLabels::test_the_same_label_is_offered_twice_with_different_clues; tests/test_correction_page_mechanics.py::CorrectionPageMechanics::test_choose_then_confirm_and_a_refusal_offers_nothing_further | builder comparison |
| tests/test_sli_correction_session.py::Track2Browser::test_blocked_page_yes_unblocks_and_shows_history | Retired. | tests/test_sli_correction_view.py::BlockedNoToYes::test_correcting_no_to_yes_unblocks_the_form | builder comparison |
| tests/test_sli_correction_session.py::Track2Browser::test_d1_page_shows_the_denied_borrowing_without_internal_codes | Retired. Attribution is on the model by identity. The leaked-code scan of page text is not kept: the journeys run on synthetic replies, and the redaction of refusals is asserted on the runtime. | tests/test_sli_correction_view.py::D1Attribution::test_each_answer_and_relationship_carries_its_own_borrowing | builder comparison |
| tests/test_sli_correction_session.py::RecoveryPage::test_dropped_saved_not_calculated_can_be_calculated_again | Retired. | tests/test_sli_correction_runtime.py::Recovery::test_saved_not_calculated_outcome_is_recovered; tests/test_correction_page_mechanics.py::CorrectionPageMechanics::test_calculate_again_starts_one_request | unit |
| tests/test_sli_correction_session.py::RecoveryPage::test_unknown_stored_token_states_the_outcome_is_unknown | Retired. | tests/test_sli_correction_runtime.py::Recovery::test_unknown_cancelled_and_foreign_tokens; tests/test_correction_page_mechanics.py::CorrectionPageMechanics::test_a_lost_confirm_reply_is_recovered_after_reload_without_a_second_confirm | unit |
| tests/test_sli_correction_session.py::RecoveryPage::test_refresh_after_a_calculated_outcome_shows_it_again | Retired. | tests/test_sli_correction_runtime.py::Recovery::test_calculated_outcome_is_recovered_by_its_own_token; tests/test_correction_page_mechanics.py::CorrectionPageMechanics::test_choose_then_confirm_and_a_refusal_offers_nothing_further | unit + slice |
| tests/test_sli_correction_resumption.py::SavedAccountResumption::test_completed_correction_survives_process_kill | Kept as W-reopen, reduced to: confirm once, SIGKILL, reopen in a new process, read back the answer, its predecessor and the saved result, nothing written by opening. Calculating and correcting again after reopening moved below the process boundary. | tests/test_sli_correction_resumption.py::SavedAccountResumption::test_completed_correction_survives_process_kill; tests/test_sli_correction_reopen.py::ReopenedAccount::test_successive_runtimes_calculate_under_their_own_run_ids; tests/test_sli_correction_reopen.py::ReopenedAccount::test_correcting_again_after_reopening_names_the_saved_correction_as_predecessor | live witness |
| tests/test_sli_correction_resumption.py::SavedAccountResumption::test_unfinished_save_reopens_on_the_opening_result | Kept live (a real crash after the save). Its calculate-after-reopen step moved. | The same test; tests/test_sli_correction_reopen.py::ReopenedAccount::test_successive_runtimes_calculate_under_their_own_run_ids | live |
| tests/test_sli_correction_resumption.py::SavedAccountResumption::test_open_run_with_no_close_is_did_not_finish | Kept live (a real kill after the started record). Its calculate-after-reopen step moved. | The same test; tests/test_sli_correction_reopen.py::ReopenedAccount::test_successive_runtimes_calculate_under_their_own_run_ids | live |
| tests/test_sli_correction_resumption.py::SavedAccountResumption::test_init_on_an_existing_log_and_open_on_a_missing_log_write_nothing | Moved; it never started a process. | tests/test_sli_correction_reopen.py::OpeningRefusals::test_init_on_an_existing_log_and_open_on_a_missing_log_write_nothing | unit |
| tests/test_sli_correction_resumption.py::SavedAccountResumption::test_calculating_in_successive_runtimes_never_reuses_a_run_id | Moved; the calculations are on the slice. | tests/test_sli_correction_reopen.py::ReopenedAccount::test_successive_runtimes_calculate_under_their_own_run_ids | unit + slice |
| tests/test_sli_correction_resumption.py::SavedAccountResumption::test_old_token_is_refused_by_the_next_process | A token names the runtime that issued it; a second runtime in the same process refuses it the same way. W-reopen covers the process boundary. | tests/test_sli_correction_reopen.py::ReopenedAccount::test_a_token_from_an_earlier_runtime_is_refused_and_writes_nothing | unit |
| tests/test_sli_correction_resumption.py::SavedAccountResumption::test_missing_result_file_is_unavailable_not_lost | Moved below the process boundary. | tests/test_sli_correction_reopen.py::DamagedFiles::test_a_missing_result_file_is_unavailable_not_lost | unit + slice |
| tests/test_sli_correction_resumption.py::SavedAccountResumption::test_duplicate_presentation_is_not_established | Moved. | tests/test_sli_correction_reopen.py::DamagedFiles::test_a_duplicate_result_file_is_not_established | unit + slice |
| tests/test_sli_correction_resumption.py::SavedAccountResumption::test_damaged_file_beside_a_match_is_its_own_status | Moved. | tests/test_sli_correction_reopen.py::DamagedFiles::test_a_damaged_file_beside_the_match_is_its_own_status | unit + slice |
| tests/test_sli_correction_resumption.py::SavedAccountResumption::test_unreadable_record_stream_leaves_answers_visible | Moved. | tests/test_sli_correction_reopen.py::DamagedFiles::test_an_unreadable_record_stream_leaves_the_answers_visible | unit + slice |
| tests/test_sli_correction_resumption.py::SavedAccountResumption::test_later_change_keeps_the_older_result_historical | Moved. The first correction's recalculation is refused, so the earlier result must be the later change's run and not the opening run before it. | tests/test_sli_correction_reopen.py::ReopenedAccount::test_a_later_change_is_the_earlier_result_not_the_one_before_it | unit + slice |
| tests/test_sli_correction_resumption.py::SavedAccountResumption::test_workspace_with_no_completed_calculation_offers_calculate | Moved; the seed log with no record stream is that workspace. Its worker is removed. | tests/test_sli_correction_reopen.py::ReopenedAccount::test_a_log_with_no_completed_calculation_offers_calculate | unit + slice |
| tests/test_sli_correction_resumption.py::SavedAccountResumption::test_reopen_twice_without_editing_appends_nothing | Moved; the runner's per-opening page build is checked with two opening ids. | tests/test_sli_correction_reopen.py::ReopenedAccount::test_opening_twice_writes_nothing_and_each_page_build_is_new | unit |
| tests/test_sli_correction_resumption.py::SavedAccountResumption::test_uninterpretable_earlier_explanation_keeps_the_account | Moved; its Chrome branch is retired (the page shows whatever status it receives). | tests/test_sli_correction_reopen.py::DamagedFiles::test_an_uninterpretable_explanation_keeps_the_account_and_shows_none_of_it | unit + slice |
| tests/test_sli_correction_resumption.py::SavedAccountResumption::test_page_recovers_a_calculation_whose_response_was_lost | Retired for a tax-free journey. | tests/test_correction_page_mechanics.py::CorrectionPageMechanics::test_calculating_an_opened_account_after_a_refusal_and_a_lost_reply | unit |
| tests/test_sli_correction_resumption.py::SavedAccountResumption::test_page_states_an_explicit_calculation_refusal | Retired for the same journey; its mock.patch.object on coordinate_run is gone. | tests/test_correction_page_mechanics.py::CorrectionPageMechanics::test_calculating_an_opened_account_after_a_refusal_and_a_lost_reply | unit |
| tests/test_sli_correction_resumption.py::SavedAccountResumption::test_reopened_page_shows_the_correction_and_drops_an_old_token | Retired. The reopened account is W-reopen and the reopen module; a foreign stored token being dropped is a journey. | tests/test_sli_correction_resumption.py::SavedAccountResumption::test_completed_correction_survives_process_kill; tests/test_correction_page_mechanics.py::CorrectionPageMechanics::test_a_lost_confirm_reply_is_recovered_after_reload_without_a_second_confirm | live witness |
| tests/test_sli_line21_explanation_page.py::SavedLine21ExplanationPage::test_c1_shows_separate_answers_assumptions_working_and_run | Retired: page text, parameter ids, group order and screenshots of a live return. Said, used, assumed, left-with-person, amounts and working are on the slice model; the collapsed/expanded disclosure is generic. | tests/test_sli_line21_explanation_data.py::C1PlainSupported::test_one_statement_shows_amount_basis_and_working; tests/test_citation_walk_page_mechanics.py::CitationWalkPageMechanics::test_supplied_reasons_replace_the_generic_explanation_and_disclosures_open | slice only (PR 2 builder comparison for C1) |
| tests/test_sli_line21_explanation_page.py::SavedLine21ExplanationPage::test_c3_answers_stay_with_their_own_statement | Retired. | tests/test_sli_line21_explanation_data.py::C3TwoSupportedStatements::test_each_statement_has_its_own_amount_and_answers; tests/test_sli_line21_explanation_data.py::R4IdenticalLabelsStayDistinct::test_distinct_statements_sharing_a_label_are_not_merged | slice only |
| tests/test_sli_line21_explanation_page.py::SavedLine21ExplanationPage::test_c8_reason_row_and_supported_row_remain_distinct | Retired, with its screenshots and overflow checks. | tests/test_sli_line21_explanation_data.py::C8RemovedStatementBesideSupported::test_removed_statement_is_named_with_no_amount | slice only (PR 2 builder comparison for C8) |
| tests/test_sli_line21_explanation_page.py::SavedLine21ExplanationPage::test_c10_working_has_no_statement_basis_details | Retired. | tests/test_sli_line21_explanation_data.py::C10OldPathOnly::test_old_only_workspace_has_no_basis_but_shows_working | slice only |
| tests/test_sli_line21_explanation_page.py::SavedLine21ExplanationPage::test_missing_wording_message_is_visible_for_only_that_saved_answer | Retired. | tests/test_sli_line21_explanation_data.py::MissingQuestionWording::test_recorder_context_gap_stays_local_to_one_statement | slice only |
| tests/test_sli_line21_explanation_page.py::SavedLine21ExplanationPage::test_z1_r1_and_v33_boundary | Retired. | tests/test_sli_line21_explanation_data.py::Z1ClaimedAsDependent::test_computed_zero_shows_line_one_and_zero_with_no_parameters; tests/test_sli_line21_explanation_data.py::R1RetainedAnswerMissing::test_supported_but_blocked_shows_no_basis; tests/test_sli_line21_explanation_data.py::GoldensUnchanged::test_v33_track8_goldens_carry_no_block | slice only |
| tests/test_sli_line21_explanation_page.py::SavedLine21ExplanationPage::test_malformed_block_is_contained_to_line21 | Retired for generic error isolation on a synthetic model: a section whose saved block cannot be drawn shows its own error and its neighbour draws. | tests/test_citation_walk_page_mechanics.py::CitationWalkPageMechanics::test_a_section_that_cannot_be_drawn_is_contained | unit (renderer) |
| tests/test_sli_line21_page_reasons.py::BlockedLineExplanation::test_a_blocked_line_with_reasons_shows_only_its_reasons | Retired for the same rule on a synthetic model, without the line 21 wording. | tests/test_citation_walk_page_mechanics.py::CitationWalkPageMechanics::test_supplied_reasons_replace_the_generic_explanation_and_disclosures_open | unit (renderer) |
| tests/test_sli_line21_page_reasons.py::BlockedLineExplanation::test_a_blocked_line_without_reasons_keeps_the_generic_explanation | Retired for the same rule on a synthetic model. | tests/test_citation_walk_page_mechanics.py::CitationWalkPageMechanics::test_supplied_reasons_replace_the_generic_explanation_and_disclosures_open | unit (renderer) |

## Also changed

- tests/helpers/browsers.py holds the Node and Chrome lookups. The modules
  that imported the Chrome path from the retired line 21 page modules
  (question groups, page alerts, closure questions, the Form 1099-K and
  Form 8949 live pages, line 12d, saved explanation) read it from there.
- tests/test_presentation_live_session.py no longer patches
  `live_session.PAGE_RELATIVE_PATH` or `live_viewing._wait_for_devtools`.
  The provenance refusal renders a synthetic repository whose page is the
  synthetic-provenance fixture at the normal path; the interrupted launch
  uses a `process_factory` fake whose first poll after the port is read
  raises `KeyboardInterrupt`.
- tests/helpers/sli_resumption_refused_opening_worker.py is removed.

## Open items

- tests/test_presentation_question_groups_v3.py::test_grouped_line21_reason_keeps_one_anchor_for_multiple_group_links
  still renders a model taken from a live saved page. It asserts only anchor
  and link counts, with no tax copy or layout, so it was left in place; it
  could move to the synthetic model in
  tests/test_citation_walk_page_mechanics.py.
- tests/helpers/sli_resumption_open_run_worker.py keeps its `setattr` on
  `production_executor.execute_marshaled`, assigned to Stage 6B.
