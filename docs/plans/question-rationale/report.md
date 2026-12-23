# Question rationale: what the 163 questions are for

Source: github/main a7c321694, core v125 (163 input-question members; 20 more ids on main are the per-column sale questions retired on v110). Per-question detail: rationale.json.

## Default source classes (one per question)

| Class | n | Why reasonable |
|---|---|---|
| Scope exclusion ("none of these unusual situations") | 59 | rare for wage-and-investment filers; strong (Archer MSA, Form 4972) to weak (IRA deduction, HSA, state refund, education credits, tips/overtime) |
| Document box value | 27 | printed on a document already entered; blank means $0 / no |
| Source-family closure / completeness | 17 | entered documents are the complete set |
| No default | 20 | personal facts where the favorable value overstates a credit or changes status (tie-breaker, marital, filing status, HOH/QSS, relative income/support, 1099-K review) |
| Per-person eligibility | 14 | true for most people, not on a document |
| Identity attribute | 10 | follows from date of birth or SSN card legend (not recorded today) |
| Election | 4 | not electing is the instructions' default |
| Prior-return continuity | 2 | a prior return would prove it |
| Other | 10 | |

## Defaults already built (not called defaults)
1. The record proves presence, never absence (recorded 1098; 1099-DIV box 7 thresholds; marked other-dependent row; positive no-sale box 4 total).
2. A broader answer proves a narrower fact one way (25 questions via -effective / -current-yes / -current-no).
3. A closed empty family settles without asking (45 source-closure-mapping citizens carry closure_question).
4. A default written into the question (dtb-child-other-will-claim: "answer yes if you do not know").

## Defaults removed because they failed
- Age/blindness defaulted to false until v88: lost standard and senior deductions.
- Blank withholding = $0 until v77: eleven wrong line 25b results.

## Framing classes
Presence polarity (74 questions invert their fact); group by meaning (13 shared sentences, 56 questions; 120 distinct); "Is it true...?" absence forms; quoted instruction text with Answer yes/no; deliberately narrower than instructions; ask what the filer can check; labelled per member/statement; amount questions with "$0 if blank"; preambles stating the trigger. 116 return-level, 47 per entity.

## Candidates to reword or drop
1. Polarity mapping lives only in evidence/tests (74 questions).
2. Grouped absence sentences can't record a per-fact yes (S1A 12 facts, S1B, S1C, FTC2, FTC6, FTC9, FTC10, L2A2, L2A3).
3. f1099k.box4-review-statement: yes/no wording bound to a numeric fact.
4. One wash-sale sentence for six sale facts; no "$0 if none".
5. eic-no-unsupported-situations broader than its CTC use.
6. eic-married-taxpayer carries worksheet navigation text.
7. schedule1-part1 taxable-refunds asks about any refund.
8. Questions about the return's own lines (FTC9, FTC10/12, M5, Form 8949 in-class).
9. Questions needing computed numbers (line 38 $1,000 test; filer AGI higher).
10. Same concept asked several ways (Form 2555 / territorial exclusions four ways).
11. Title/rule disagreements (ctc.no-other-dependent, eic.age-25-under-65, qbi).
12. Derivable but still asked (line 2a box 8, no-sale box 4, Exception 1 boxes, Schedule D no-8949, ages from DOB).
13. No reason found for some separate questions (16-day holding period vs FTC4; two SSBW scope facts).

## Dead questions
None in v125.

## Entity facts shared across contexts
- ctc-child-under-17: yes helps CTC, no lets the child count for ODC; a default would favor one credit. Honest provenance is the date of birth.
- SSN facts: EIC/CTC need SSN valid for employment, ODC accepts SSN/ITIN/ATIN; one-way proof.
- Parallel facts on one attribute (under-17 vs EIC age; CTC lived-with-you vs EIC residency) are not shared today.
- No divergence: joint return, citizenship, support.
- Return-level facts acting like entity facts: can-be-claimed-as-dependent (line 12e, CTC/ODC, EIC, SLI); filing status feeds 13 contexts.

Conclusion: a default for an entity fact is safe only when it comes from the same attribute (date of birth, card legend, document box), not from which answer helps a given credit.

## Addendum 2026-12-06: the affirmative-material rule

Owner: yes/no questions are framed so that "yes" is the answer that changes the result. This explains the 74 inverted questions; they are deliberate, not a defect. Classified by which answer is the default (the non-material one):

- 76 questions: "no" is the default, so "yes" is material. They follow the rule.
- 26 questions: "yes" is the default, so "no" is material. Two kinds:
  - Absence sentences that break the rule and are the real reword candidates: the four Exception 1 "Is it true that..." questions, the four Schedule D boundary questions, sch8812-line2b Form 2555 "absent", ctc Puerto Rico/4563 "absent".
  - Eligibility tests phrased as the instructions phrase them (citizen or resident, SSN valid for work, main home in the US, joint return test, foreign tax creditable, 16-day holding, legally obligated for interest, dtb-child-other-will-claim). A "no" disqualifies. Inverting them ("Was this child NOT a citizen?") would read worse; the owner should decide whether they are an accepted exception.
- 40 questions have no default (personal facts such as age, residency, tie-breaker, filing status tests). The rule chooses nothing for them.

Changes to the candidate list above:
- Candidate 1 is not a rewording. It means the inversion should be written into each question's rationale (it lives only in evidence and tests today).
- Candidate 2 (grouped absence sentences) and candidate 12 (Exception 1 boxes) now have a second reason: they also break the affirmative-material rule.
- Candidates 3 to 11 and 13 are unaffected; check each against the rule before rewording.

Owner follow-up: the rule states intent; builders often found the form awkward and departed from it, so exceptions exist and may be justified. The 26 questions above are candidates to look at, each needing its own reason, not violations to fix.

## Addendum 2026-12-23: disposition of the 26 (§5a item 7)

Every one of the 26 keeps its wording. No question was reworded or dropped. "Default" below means the standing default an unanswered question takes while ordinary defaults are on for its topic.

| Questions | n | Disposition |
|---|---|---|
| Exception 1: `only-box2a-capital-gains`, `no-capital-losses`, `no-qof-deferral`, `no-boxes-2b-2c-2d` | 4 | Absence sentence, absorbed by a default. Asked only with the default off, or when a recorded fact withholds it. A recorded sale changes the first to "no". |
| Schedule D boundary: `no-form8949-sources`, `no-other-form8949-adjustments`, `form8949-in-class`, `form8949-code-b-in-class` | 4 | Same. A recorded sale of the kind the first three exclude changes them to "no". `form8949-code-b-in-class` covers every kind of sale the return records, so its default is always "yes". |
| `sch8812-line2b-no-form-2555-amounts`, `ctc-no-puerto-rico-or-4563-exclusion` | 2 | Same. Another topic's answer that Form 2555 or Form 4563 is filed withholds the default, and the question is asked. |
| Direct foreign tax credit: `tax-type-creditable`, `legal-liability-and-paid`, `country-recognized-non-terrorism`, `holding-period-16-day-met`, `all-foreign-income-passive` | 5 | IRS eligibility tests, wording kept: a shorter form would change which test is answered. They take a default and the assumption tree states each test. |
| Child and dependent tests: `ctc-child-citizen-or-resident`, `eic-child-joint-return`, `eic-child-ssn`, `odc-child-tin`, `odc-dependent-citizen-or-resident`, `odc-dependent-tin` | 6 | IRS eligibility tests, wording kept. No default: they are facts about one person on a roster. |
| `eic-main-home-in-us`, `eic-taxpayer-valid-ssn`, `eic-spouse-valid-ssn` | 3 | IRS eligibility tests, wording kept. No default: residence and identity are the person's to state. |
| `dtb-child-other-will-claim` | 1 | Wording kept. No default: it is a tie-breaker, and the sentence already says what to answer when unsure. |
| `sli-scope-legally-obligated-for-interest` | 1 | Wording kept. No default: the obligation is what makes the interest the filer's to deduct. |

So 15 of the 26 are no longer asked on an ordinary return with defaults on, and 11 stay asked where their topic applies. The affirmative-material rule still holds for new questions. These are its recorded exceptions.
