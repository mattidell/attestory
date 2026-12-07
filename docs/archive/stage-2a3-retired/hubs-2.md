# Stage 2A-3 retarget ledger: hubs-2

Batch `hubs-2`, continuing `hubs`. Shared test modules other files import.
Builders stay; what they load points at the current core (`tests/core_v1.py`)
and, where a return is recorded the way a removed core asked, through
`tests/helpers/current_core_upgrade.py`. Tax results on v1 are guarded by
the reference outputs (`tests/test_reference_outputs.py`).

## tests/test_sli_relationship_recording.py

Retargeted, none retired. The workspace adopts the current relationship
source bundle and the current Form 1098-E bundle (`core_v1.load_content`;
the unversioned relationship bundle file is gone, the current file is v2).

| Test | Was | Now | Why |
| --- | --- | --- | --- |
| OrdinaryRelationshipRecording::test_known_financing_and_unresolved_inclusion_creates_no_membership | `statement_fact_id` is `""` | the statement reference is omitted | The current bundle records link outcomes. An empty string is a statement id that does not resolve, so the recorder refuses. Omitting the reference is "no statement named": financing is recorded and no statement-inclusion membership is created. |

## tests/test_ssa1099_benefits_line6_track2.py

Retargeted onto the current core through `upgrade` / `finish`. Scope token
names stay (other modules import them). An answer whose fact moved is
asserted under `demo.ssa.scope.current.<token>` so it does not collide with
the reference return's historical finding of the same id. The SSA-1099
family is the current v2. Head of household and qualifying surviving spouse
answer their eligibility questions yes. A separate return answers the spouse
separate-condition, age, and blindness facts the standard deduction now asks.

| Test | Was | Now | Why |
| --- | --- | --- | --- |
| worksheet pins and scope guards | `interest.taxable-total`; raw `ss-benefits-scope` ids | `interest.line-2b`; Schedule 1 answers and the `-effective` pins the worksheet reads | The current worksheet pins those facts. |
| line 6d not-checked field | member version v1 | `core_v1.member_version` (form-field v3) | The field's current version. |
| member present, no closure | line 6a/6b published, or `DEPENDENCY_ABSENT` | blocked `SOURCE_SET_UNCLOSED` | The worksheet `require_closed` is unconditional. |
| late member, step 2 | the original closure still covers the new horizon | a closure on `demo.ssa.h.late` before the published 4000 | A new horizon leaves the prior closure stale. |
| downstream AGI section | `line-11` | `line-11a` | Form 1040 presents AGI on line 11a. |
| production-shaped line 15 / line 16 | 35200 / 3992 | 34450 / 3899 | 2025 single standard deduction is 15,750: 50,200 − 15,750 = 34,450, and the tax table on that income is 3,899. |
| qualified-dividend line 16 | 700 | 588 | Taxable income is 22,000 − 15,750 = 6,250. The qualified-dividend worksheet taxes 400 at 0% and the remaining 5,850 on the tax table (midpoint 5,875 at 10% rounds to 588). |

## tests/test_withholding_closure.py

Retargeted onto the current core. ``PACKAGE_V61``, ``RELEASE_V59`` and
``SURFACE_V61`` name that core; importers still use the names. A family the
dependent-credit base opens twice keeps the later chain, which is the one
the sale-count rules read. Line 25b publishing is the assertion; other rules
may still be blocked.

| Test | Was | Now | Why |
| --- | --- | --- | --- |
| unclosed family | v60 counted the amount; v61 blocked | the current core blocks ``SOURCE_SET_UNCLOSED`` and, once closed, publishes the recorded amount | v60's count-while-open behavior is gone. |
| closed over a 1099-G statement with no box 4 | line 25b is 0 | blocked ``DEPENDENCY_ABSENT`` naming ``tax.us.2025.f1099g.box4-withholding`` | A statement must pair with its box 4. No answer is not zero. |
| complete withholding | the two cores publish the same values and the same blocked rows | line 25b is 4,340 (single and joint) or 0 (closed empty), and the line 25b rule is not blocked | The return can still block on an unrelated rule. The withholding result is line 25b. |

## tests/test_package_membership_wiring.py

The live T2 return adopts the current core (`_surface` is that surface;
importers still pop the last act, which is still a package-adoption) and
runs through `finish`. The pairing consequences still publish: one
association, supportability true, current-year and basis 42.0, subtotal
42.0, taxable interest 458.

## tests/test_collect_closure.py

Retargeted onto the current core. ``PACKAGE_V61``, ``PACKAGE_V62``, ``PACKAGE_V63``, ``CORES`` and the helpers (``_run``, ``_case``, ``_add_member``, ``_package_index``, ``INTEREST_GAPS``) still have the same names; every core name is v1. A closure mapping that names several families (``families``) is indexed for each of them. Recording a Form 1099-DIV box 2a amount answers ``capital-gain-distributions`` yes, because the base return says no and the two contradict.

The four scalar Form 1099-B basis and proceeds families are gone. A sale is one transaction on ``f1099b.covered-st`` / ``covered-lt``. Those gap cases are retired. The three scalar families that remain (box 2a, IRA line 4b, SSA-1099 line 6a) block while open and publish the recorded amount once closed. The nine interest sets block on their subtotal rules, so line 2b waits; a closed member still adds the same amount.

| Test | Was | Now | Why |
| --- | --- | --- | --- |
| unclosed box 2a / IRA / SSA | v61 published a partial sum; v62 blocked | the current core blocks ``SOURCE_SET_UNCLOSED`` and the bound line is absent | Count-while-open is gone. |
| closure answered | v62 values equal v61, and nothing is blocked | the bound line is the recorded amount (box 2a 1,000, line 4b 10,000, line 6a 12,000) | The comparison was two removed cores. Other rules may still block. |
| unclosed interest set | line 2b published the partial sum | the subtotal rule blocks and ``interest.taxable-total`` is absent | The line 2b gap was closed by guarding the subtotals. |
| interest closure answered | not separately asserted | ``interest.taxable-total`` is the base total plus the same delta (1,000, or −1,000 for the nominee and ABP adjustments) | The recorded amount is unchanged. |
| complete return | v61 and v62 publish the same values, including two Schedule D lines | interest 1,000, box 2a 1,000, line 4b 10,000, line 6a 12,000 | The scalar sale families are gone, so the return records no sale. |

## tests/test_other_dependents_credit_track1.py

Retargeted onto the current core. ``PACKAGE_V56``, ``REGISTRY_V54``,
``RELEASE_V54``, ``SURFACE_V56``, ``build`` and ``run_v56`` keep their names
for importers. ``run_v56`` upgrades through ``finish``, keeps the later of two
sale-family chains (``_drop_repeat_genesis``), and answers the dependent
tie-breaker "no one else could claim" for each child the return does not
already answer. ``build`` adds the eligibility a head of household, qualifying
surviving spouse or separate return now answers for the standard deduction.

| Test | Was | Now | Why |
| --- | --- | --- | --- |
| omitted taxpayer TIN, spouse TIN, Form 2555 | the gate's ``missing`` names the question | the gate names ``<question>-effective`` and that rule names the question | The current core settles each question from a broader proving answer (EIC and senior-deduction SSN answers, the Form 2555 scope answers, the CTC spouse answer) when one is recorded. A scenario that omits the question now omits those proving answers too. |
| omitted answer, Puerto Rico | the base's scope answer could stand | the Social Security scope answer is omitted with it | Same proving-answer rule. |
| child-tax-credit-only return, gate control, TP-no CTC return | nothing blocked on the return | the line 19 rule is not blocked and line 19 is 4,400 (or 1,000) | Other rules on the completed return can block; line 19 is the result. |
| child-tax-credit-only return | line 19 equal on v55 and v56 | line 19 is 4,400 and the child count 2 | The comparison was two removed cores. |

## tests/test_f1098e_student_loan_interest_agi_track6.py

Retargeted, none retired, no expected value changed. ``_surface`` is the
current surface and ``_load_fixture_adoption`` adopts the current core (the
v28 fixture surface and v33 adoption are gone). ``execute`` and the box 2
admission test run the return through ``finish``. All ten paths keep their
results: closed-empty 0, below floor 2,500, phaseout band 1,334, at ceiling
0, box 2 checked refused at admission, universal-component violation and
unclosed family blocked, legal zero 0, late member blocked then 1,500, and
both orders of the disagreeing pair blocked. Importers of ``execute``
(``FIXTURES`` and ``_surface`` keep their names) now run on the current core
too.

## tests/helpers/current_core_returns.py and tests/test_current_core_returns.py

Retargeted, none retired, no number changed. ``PACKAGE``, ``PACKAGE_VERSION``,
``RELEASE``, ``RELEASE_VERSION``, ``SURFACE``, ``CONTENT`` and ``RELEASE_DIR``
come from ``tests/core_v1.py``. The previous-core pair (``PACKAGE_V66``,
``RELEASE_V66``, ``SURFACE_V66``) is removed; no other module imported it.
``run_current_core`` and ``finished_acts`` still take ``core`` (and
``package`` / ``version``) for callers and run on the current core;
``finished_acts`` keeps the later chain of a family opened twice
(``_drop_repeat_genesis``). ``add_gambling_losses`` drops the empty gambling
losses family the W-2G recorder now opens by default before it opens its own.
The reference outputs store their inputs, so these builders do not change
them.

| Test | Was | Now | Why |
| --- | --- | --- | --- |
| every case | nothing blocked | nothing blocked but ``odc.spouse-tin-effective`` and ``ctc.spouse-ssn-or-itin-effective`` | A single return gives no spouse answer. The current core still evaluates the spouse's effective answers, which block, but only a joint return's gates read them. Every asserted line is unchanged. |
| box 8, box 12, box 7 adders | box 8 / 12 / 7 member and its companions | the same, plus a box 4 answer of 0 on each statement | The current core pairs every Form 1099-INT and 1099-DIV statement with its box 4 answer; without one, line 25b and the bottom line wait. |

## Retired tests

| Test | Why | What covers the invariant now |
| --- | --- | --- |
| tests/test_ssa1099_benefits_line6_track2.py::TestSsaWorksheetLive::test_package_resolves_v28 | Pins removed core v28. | The live worksheet tests on v1. |
| tests/test_ssa1099_benefits_line6_track2.py::TestSsaWorksheetLive::test_v21_exact_entrypoints_hard_refuse_authenticated_mutations | Authenticated-mutation refusal against removed v21 entrypoints. | Nothing needed. |
| tests/test_ssa1099_benefits_line6_track2.py::TestSsaWorksheetLive::test_package_additive_only | v27 to v28 package diff. | Nothing needed. |
| tests/test_ssa1099_benefits_line6_track2.py::TestSsaWorksheetLive::test_manifest_only_adds | v27 to v28 manifest diff. | Nothing needed. |
| tests/test_ssa1099_benefits_line6_track2.py::TestSsaVerificationRepair::test_package_and_registry_semantic_integrity | Checksums of removed package and registry versions. | Nothing needed. |
| tests/test_withholding_closure.py::RegistryDiff::test_v59_registry_only_adds_entries_to_v58 | Diff of removed registries. | Nothing needed. |
| tests/test_withholding_closure.py::RegistryDiff::test_v61_differs_from_v60_only_in_the_line_25b_member | Diff of removed core packages. | The line 25b closure tests on v1. |
| tests/test_withholding_closure.py::RegistryDiff::test_v61_shares_the_v60_withholding_declaration | Companion declarations of removed cores. | Nothing needed. |
| tests/test_package_membership_wiring.py::PackagePublication::test_generator_matches_committed_bytes | Generator bytes of removed v34 package, v29 registry and v27 release. | Nothing needed. |
| tests/test_package_membership_wiring.py::PackagePublication::test_v34_validates_as_exclusive_graph | Validation of removed core v34. | Nothing needed. |
| tests/test_package_membership_wiring.py::PackagePublication::test_v34_pins_seam_citizens_and_coexists_with_the_legacy_input_surface | v33 / v34 member pin diff. | `LiveT2AccruedTreatment::test_published_package_dispatches_pairing_scoped_consequences` on v1. |
| tests/test_package_membership_wiring.py::PackagePublication::test_v33_still_validates_unchanged | Validation of removed core v33. | Nothing needed. |
| tests/test_package_membership_wiring.py::PackagePublication::test_registry_release_adoption_checksums | Checksums of removed v33 / v34 registry, release and adoption. | Nothing needed. |
| tests/test_collect_closure.py::test_v61_publishes_the_partial_sum | v61 counted a member while its family was open. | ``test_unclosed_family_blocks_and_the_lines_behind_wait`` on v1. |
| tests/test_collect_closure.py::test_v62_blocks_unclosed_and_the_lines_behind_wait | Renamed; the four Form 1099-B basis and proceeds parameters addressed removed families. | ``test_unclosed_family_blocks_and_the_lines_behind_wait`` for box 2a, the IRA subtotal and line 6a. |
| tests/test_collect_closure.py::test_answering_the_closure_gives_v61_values_on_v62 | Equality of two removed cores, including the four removed sale families. | ``test_answering_the_closure_publishes_the_recorded_amount``. |
| tests/test_collect_closure.py::test_known_gap_interest_set_still_publishes_a_partial_sum_on_v62 | Pinned the line 2b gap, which the current core closed. | ``test_unclosed_interest_set_blocks_line_2b`` and ``test_answering_the_interest_closure_adds_the_amount_to_line_2b``. |
| tests/test_collect_closure.py::test_known_gap_schedule_d_attachment_still_publishes_the_partial_amount_on_v62 | The covered long-term proceeds family is gone, and the partial attachment was the gap a later core closed. | Nothing in this file. ``tests/test_attachment_closure.py`` still owns attachment waiting and is not retargeted yet. |
| tests/test_collect_closure.py::test_complete_return_publishes_identically_on_v61_and_v62 | Equality of two removed cores. | ``test_complete_return_publishes_the_recorded_lines``. |
| tests/test_collect_closure.py::test_registry_v60_only_adds_the_five_successors | Diff of removed registries. | Nothing needed. |
| tests/test_collect_closure.py::test_core_v62_differs_from_v61_only_in_the_five_members | Diff of removed core packages. | Nothing needed. |
| tests/test_collect_closure.py::test_v62_shares_the_v61_companion_declaration | Companion declarations of removed cores. | Nothing needed. |
| tests/test_other_dependents_credit_track1.py::PackageChain::test_earlier_registry_and_v55_are_unchanged | Checksums of removed registry v53 and core v55. | Nothing needed. |
| tests/test_other_dependents_credit_track1.py::PackageChain::test_v56_is_listed_with_registry_v54_and_release_v54 | Renamed; the v56 adoption file is gone. | ``test_current_package_is_listed_in_the_registry``. |
| tests/test_other_dependents_credit_track1.py::ChildAndRelativeCases::test_v55_child_tax_credit_only_return_gets_the_v55_result_on_v56 | Renamed; compared removed cores v55 and v56. | ``test_child_tax_credit_only_return_publishes_line_19``. |
| tests/test_other_dependents_credit_track1.py::CreditUnchangedForChildrenOnly::test_child_tax_credit_case_is_unchanged_on_v56 | Renamed; compared removed cores v55 and v56. | ``test_child_tax_credit_case_publishes_line_19``. |

## Exact-version authority

The 26 tests in `tests/derivation/test_exact_version_authority.py` already
exercise current schemas with synthetic packages. The two citizen versions
are deliberate inputs to the exact-pin assertions. The module documents this
and keeps its builders available to the other derivation tests.

## Retired tests in the continuation

| Test | Reason and current coverage |
| --- | --- |
| `tests/test_sli_track4_support_chain.py::Publication::test_existing_package_results_are_unchanged` | Compared two removed cores. The statement scenarios resolve the current package and compare both runners on its support-chain rules. `test_current_core_registers_the_support_chain` verifies its registered citizens. |
| `tests/test_sli_track5_worksheet_integration.py::WorksheetSelection::test_the_worksheet_arithmetic_is_v1_byte_for_byte` | Compared old worksheet expression trees. The current worksheet is covered by the capped and phased-out deduction cases, on both older answers and recorded loan links. |
| `tests/test_sli_track5_worksheet_integration.py::Publication::test_v40_is_v39_with_the_worksheet_successor_and_its_inputs` | Compared membership between removed cores. `test_current_worksheet_reads_combined_standing_per_statement` verifies the live worksheet's dependencies. |
| `tests/test_sli_track5_worksheet_integration.py::Publication::test_registry_v38_appends_only_and_the_release_pins_it` | Compared removed registries and release pins. The live worksheet runner resolves the current registry and release. |
| `tests/test_sli_track5_worksheet_integration.py::Publication::test_v41_is_v40_with_the_marker_gate` | Compared member and entrypoint deltas between removed cores. Current applicability and retracted-statement cases exercise the marker gate. |
| `tests/test_sli_track5_worksheet_integration.py::Publication::test_v4_gates_v3_loan_links_on_the_marker_count_and_nothing_else` | Compared two removed worksheet bodies. The current worksheet must read the marker rule, and the cases with a retracted statement show the marker blocks even beside a supported statement. |
| `tests/test_sli_track5_worksheet_integration.py::Publication::test_registry_v39_appends_only_and_the_release_pins_it` | Compared versions of the removed registries and releases. Live worksheet runs resolve the current release. |
| `tests/test_refund_or_amount_owed_track2.py::BottomLine::test_v51_run_is_unaffected` | Asserted pre-bottom-line coverage on a removed core. Current-case tests assert publication and missing-answer behavior on the bottom-line rules. |

## Updated assertions in the continuation

| Case | Previous expectation | Current expectation and evidence |
| --- | --- | --- |
| Form 1098 single standard deduction and equality boundary | $15,000 | $15,750 under the 2025 standard deduction parameter, confirmed by `demo/coverage/mortgage-8400`. |
| Form 1098 received over a closed family, with the receipt answer omitted | Blocked on the scope answer | $20,000 on line 12e. The recorded statement establishes receipt and the qualified acquisition-debt interest exceeds $15,750. The reference `demo/coverage/mortgage-24000` corroborates the itemized mortgage route, and the test leaves the scope answer absent. |
| Form 1099-K two supported statements | Blocked as outside the single-statement route | $1,280 on Schedule 1 from $880 plus $400 gross. `demo/coverage/f1099k-two-statements` confirms the sum of supported box 1a amounts for a pair of $880 statements. |
| Form 1099-K loss with box 4 withholding | Blocked as unsupported | $880 of gross payments at the top of Schedule 1 and $50 withholding on Form 1040 line 25b. Both values match `demo/coverage/f1099k-box4-50`. |
| Student-loan worksheet, affirmative older answer alongside a supported loan link | Blocked as competing paths | $2,500, the 2025 cap on $3,000 of eligible interest at $50,000 of wages. The current combined standing accepts the two affirmative findings. `demo/coverage/student-loan-2500` confirms the cap route. |
| Student-loan worksheet, affirmative older answer with a denied link | Blocked as competing paths | $2,500 on the same amount and wages. The combined worksheet treats that link as unlinked and reads the affirmative statement answer. The fixture keeps the denial and verifies both standings. |
| Student-loan worksheet after retracting the only statement in a closed family | Blocked with an applicability reason | Closure-backed zero. The current worksheet declares a zero on its default path when the closed family has no current box 1. The case checks that replay still pins the stale inclusion in the marker refusal, and the sibling-statement case still requires the marker to block line 21. |

Form 1098 cases record the current statement-level circumstances explicitly.
The completion helper withholds the receipt answer, the Schedule A boundaries
and the QBI and Schedule 1-A declarations when the case leaves them out.
The Schedule 1-A test names the Parts II–IV declaration. Schedule A's
completeness check names the current line 16 absence declaration. Two unlinked
mortgage statements stop with `DEPENDENCY_INVALID` on the current line 8a rule.

The Form 1099-K two-statement cases check one reason per statement. The
mixed case withholds the Schedule 1 subtotal. The late-member case tests
stale closure on the live family. The refund suite withholds each missing
answer after switching to the current lines 29–31 declaration and reads the
current payment chain. Its existing numeric expectations match
`demo/coverage/wages-50000` and the scenario arithmetic. Capital-gain
distribution tests now read the blocked preferential base, which names
the rejected Exception 1 criterion, and line 7b
still declines to publish. The correction test verifies the later C4 finding
in the conclusion's direct pins.

The constrained student-loan workspace supplies its own limited vocabulary.
The support-chain case records one live financing link so the missing
borrowing answer determines the result. The mixed-scope cases cover
withdrawals and independent statements. The worksheet names the missing
borrowing answer in the statement's reason.
An unlinked statement with neither route uses the combined standing's
missing-input wording, and an explicit denial keeps the no-link reason.
When stale schooling blocks the support chain, line 21 shows the combined
standing rule's declared wording for the affected statement.
The refund dependent case records the current EIC age, residence, and
claimability answers so the dependent's zero reaches lines 34 and 37.
