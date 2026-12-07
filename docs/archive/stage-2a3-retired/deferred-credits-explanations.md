# Stage 2A-3 retarget ledger: deferred-credits-explanations

Slice B of the deferred files: the child tax credit, other dependents
credit, earned income credit and tie-breaker files, and the explanation,
question and closure files. Tests run on the current core (v1) through
`tests/core_v1.py` and `tests/helpers/current_core_upgrade.py`. The
reference outputs (`tests/test_reference_outputs.py`) are the oracle for a
full return.

## Retired tests

| Test | Why | What covers the invariant now |
| --- | --- | --- |
| tests/test_input_questions.py::CasesOnV72::test_e9_a_scope_answer_has_no_question_yet_and_keeps_the_generic_text | A v72-only gap: core v73 gave scope answers a question, so the line no longer keeps the generic text. | `tests/test_scope_answer_questions.py`. |
| tests/test_input_questions.py::EarlierCoresAreUnchanged (four tests) | Compared presentations of removed cores v68 to v72 with each other and with the pre-v72 projection. | `CasesOnV72` on v1. |
| tests/test_input_questions.py::Declaration::test_v72_validates_and_v71_still_does, ::test_v38_refuses_an_input_question_and_v39_differs_only_by_it, ::test_registry_v70_only_adds_to_v69_and_release_v70_pins_it, ::test_v72_changes_only_what_it_adds_and_shares_v71s_companion_declaration | Validation and diffs of removed packages v71/v72, registries v69/v70 and schemas artifact-package v38/v39. | Every live run validates the current core; the remaining `Declaration` tests read it. |
| tests/test_scope_answer_questions.py::EarlierCoresAreUnchanged (three tests) | Compared presentations of removed cores v68 to v73 with and without the binding map. | `OneCasePerGroup` and the other classes on v1. |
| tests/test_scope_answer_questions.py::Declaration::test_v73_validates_and_v72_still_does, ::test_v73_adds_only_the_80_citizens_and_keeps_every_binding, ::test_registry_v71_only_adds_to_v70_and_release_v71_pins_it | Validation and diffs of removed packages v72/v73 and registries v70/v71. | Every live run validates the current core; the remaining `Declaration` tests read it. |

## Retargeted and renamed

| Listed test | Now |
| --- | --- |
| tests/derivation/test_ambiguous_parameter_admission.py | Passes on the current tree with no change. |
| tests/test_input_questions.py | Every case runs on v1 (`run_model` ignores the core name). `drop` returns a `Dropped` list that remembers the answers it left out, and `run_model` withholds them from the finish, which would otherwise copy return-level answers back from the base return. `test_eight_citizens_carry_the_decided_wording_verbatim` reads the eight decided questions from `core_v1.package()` (it pins many more now). The role and fact-type admission checks run on the current core cut down to the W-2 box 2 question and the bundles (fast), with a positive control. `test_authorization_closure_gives_an_input_question_an_edge_to_its_fact_type` reads `core_v1.package()`. `test_a_line_held_only_by_an_unconfirmed_family_is_as_on_v71` is `test_a_line_held_only_by_an_unconfirmed_family_names_its_closure_question`. |
| tests/test_scope_answer_questions.py | Runs on v1 through `test_input_questions.run_model`; the answers a case withholds are kept out of the finish. The citizen, binding and polarity checks read `core_v1.package()`. Later cores settle some answers from another current answer (derived answers), so a case also withholds those proofs (`PROOFS`) and may show their questions, or a later question the withheld answer settles (`ALSO_ASKED`), beside the group's. |

## Expected values and expectations changed

| Test | Was | Now | Why |
| --- | --- | --- | --- |
| tests/derivation/test_derived_category_types.py::test_selected_branch_types_follow_value_and_preserve_guard_pins | a derived input pin had version `v2` | `v1` | The pin version of a derived input is the derived-finding schema version; the squash made that schema `derived-finding.v1`. The selected branch is still pinned and the unselected one is not. |
| tests/test_input_questions.py `div-b4` builder | the 1099-INT box 4 amount was left unrecorded (`[None]`), and v72 named only the 1099-DIV closure | the amount is recorded (50) | On v1 the unrecorded amount is named too, which is right for that return. The test is about a line held only by an unconfirmed family, so the builder now records the amount and the only cause is the 1099-DIV closure. |
| tests/test_scope_answer_questions.py GROUPS wording | S1B, DEP2, CG1 and the Puerto Rico member of EXC1 as of v73 | the current wording: S1B adds the Form 1099-B box 13 bartering sentence; DEP2 adds "(or your spouse, on a joint return)"; CG1 is four "Is it true that ...?" questions (CG1 to CG1D, polarity pos); the Puerto Rico fact has its own question (EXC2, pos). 45 groups, 80 facts | Later cores reworded these on purpose. The four "Is it true that" questions and EXC2 skip the "asks whether the thing is present" check (`IS_IT_TRUE`); whether that framing stays is the owner's open question on question polarity. |
| tests/test_scope_answer_questions.py EIC4 return | the base return | the Part II-B return (children) | The current core asks the earned income credit's unsupported-situations question only where the credit is figured; the childless base return never reads it. |
| tests/test_scope_answer_questions.py::test_a_missing_filing_status_names_its_question_on_every_line_it_blocks | 35 lines | 39 lines, each naming the filing status question | The current core has more lines that read filing status. |
| tests/test_scope_answer_questions.py polarity | the rules compared the Exception 1 criteria and the lump-sum answer only with yes | they also compare no | Line 16 names the Exception 1 criteria answered no, and line 6c is checked when the lump-sum election is made. |
| tests/test_scope_answer_questions.py::test_the_boolean_fact_is_true_exactly_when_no_statement_is_recorded | line 12e read `f1098-scope.no-mortgage-statement` | line 12e reads `f1098-scope.mortgage-statement-effective`, which reads the fact | Derived answers. |
