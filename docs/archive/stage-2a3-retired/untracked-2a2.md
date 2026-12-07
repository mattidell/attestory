# Stage 2A-3 retarget ledger: untracked-2a2

Batch `untracked-2a2`: the five files of `docs/plans/stage-2a3/batches/untracked-2a2.txt`
that do not wait on `hubs-2`. `tests/test_credit_line_explanations.py` waits on
`hubs-2` and is not part of this batch. Live returns run on the current core
(v1) through the sale audit harness's `CURRENT` core. The reference outputs
(`tests/test_reference_outputs.py`) are the oracle for a full return.

No credit amount changed. Every earned income credit that publishes on v1
equals its 2025 hand value (for example 537 with no counted child and 2,389
with one).

## Retired tests

| Test | Why | What covers the invariant now |
| --- | --- | --- |
| tests/test_eic_married_one_path_v105.py (file, seven tests) | It ran every case of the v103 module again on core v105 with the v103 hand and `_matches`: a comparison between two removed cores. On v1 both modules run the same cases on the same core. | `tests/test_eic_separated_married.py` (every case, the decree and question 6 cases, and the stored inert fact refusal). |
| tests/test_eic_no_ssn_child_v102.py::test_credit_matches_the_2025_table for `hoh/ssn/no/more`, `hoh/nossn/no/more`, `uhoh/ssn/no/more`, `uhoh/nossn/no/more` | A head of household with a counted qualifying child who answered no to the separated-spouse question is now asked the married-taxpayer question core v103 added (Step 3 question 3), so the v102 hand no longer decides these returns. On v1 they block on that question. | `tests/test_eic_separated_married.py` (`hoh-married/*/no` and `hoh-unmarried/*/no` against the v103 hand). |

## Retargeted and renamed

| Listed test | Now |
| --- | --- |
| tests/tax/test_track2_workspace.py, tests/tax/test_track4_correction_cascade.py | Pass on the current tree with no change; nothing in them pins a removed version. |
| tests/test_eic_no_ssn_child_v102.py | Renamed `tests/test_eic_no_ssn_child.py`. The cases run on `probe.h.CURRENT`. Six keys (`MARRIED_QUESTION_KEYS`: the four retired above plus the two mixed-roster cases checked separately below) are excluded from the v102 table comparison; the other 87 cases and the SSN-placement test match the hand. Evidence edit: `eic-no-ssn-child-evidence/probe.py` follows an answer rule's pin through an `-effective` finding when it measures whether a recorded answer was read. Later cores read the not-claimable-as-dependent answer that way (the eic-claimable-derived milestone): the answer rule pins the effective finding, which pins the recorded answer. Without the hop, 15 no-qualifying-child cases reported the answer as unread although the credit reads it. |
| tests/test_eic_no_ssn_child_v102.py::test_credit_matches_the_2025_table for `hoh/both/no/lm`, `hoh/both/no/ml` | The same married-taxpayer question decides their credit, but the separated-married matrix has at most one child, so these mixed rosters keep their own check: `test_mixed_roster_counts_its_child_then_asks_the_married_question`. On v1 each counts one qualifying child (`lm` in table column `other-0`, `ml` in `other-1`), then line 27a blocks with `eic-answer.married-taxpayer` waiting on `eic.married-taxpayer`. The probe now records `blocked_missing`, and its command-line default core is the current core (it named removed v101, whose registry the SSA handover could not resolve). |
| tests/test_eic_separated_married_v103.py | Renamed `tests/test_eic_separated_married.py`. The cases run on `probe.h.CURRENT`; every credit and asked flag matches the hand. |

## Expected values and expectations changed

| Test | Was | Now | Why |
| --- | --- | --- | --- |
| tests/test_eic_separated_married.py `_matches` (blocked) | any blocked rule counts as the return blocking | the two spouse-TIN credit rules (`ctc.spouse-ssn-or-itin-effective`, `odc.spouse-tin-effective`) do not count | They came after v103 and read spouse facts these returns never record; they change no credit. The same allowance as the sales and income-a batches. |
