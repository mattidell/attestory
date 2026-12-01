# Citation labels, Track 1

Every citation button on the saved page names its record in plain words.
The detail and tooltip keep the exact id and version. Only button text
and `pinLabels` moved.

## Census on the plan projector

The product page is `packages/presentation/pages/citation-walk.v1.html`.
`census.mjs` loads that page's script against a model and reads every
visible `.citation` button.

Sixty-one committed synthetic presentation models (harness fixtures and
sample presentation models) drew 32,893 buttons:

| Kind | Buttons | Drawn text |
| --- | --- | --- |
| rule (field citation) | 1,998 | all `Line reference` |
| source-fact | 2,633 | 2,594 `Supporting record`; 39 evidence labels |
| source-or-answer | 28,262 | all `Supporting record` |

No button drew an engine id. Named `pinLabels` covered 39 buttons, all
evidence labels. The milestone does not close on evidence.

Four live re-projections on that same plan projector (canonical synthetic
acts plus the three recorded demo histories) drew 1,312 buttons: 32 named
from evidence labels, 1,167 `Supporting record`, and the field citations
already using `Line reference` or, after the page change documented
below, the line name.

## Where `pinLabels` comes from

`build_presentation_model` starts `pin_labels` empty. `_resolve_field_row`
and `_resolve_attachment` store a label for each cited leaf. On the plan
commit that label was only `_evidence_label`: the finding's current
`evidence.v1` label. A directly attested leaf with no evidence, including
answers such as filing status, got none. `_raw_leaves` walks derived
findings down to input leaves, so citation sites are source facts and
answers, not rules or parameters.

Field citations are a separate button: `renderFieldCitation` pins
`field.citation.id`. Those ids are shared across lines that reuse one
citation record. The model already carries a plain name on
`field.label`. Published `presentation-model.v2` and
`presentation-model.v3` declare `pinLabels` as an unconstrained object,
so filling it needs no new schema version.

Carried names, copied never invented:

- source fact with evidence: the evidence label
- attested leaf without evidence: the fact type's `title`
- unique field citation: the field's `label`
- shared field citation (same id, different line names): omitted from
  `pinLabels`; the page draws `field.label` as the fallback

Fact-type titles are often long engineering text. The projector keeps
the naming sentence, recorded below.

## Shape

The plan recommended filling `pinLabels` for every pin kind and leaving
the page unchanged. Shared citation ids cannot hold two line names in
one map keyed by bare pin id. The projector therefore stores a field
citation label only when every presented section that uses that id
shares one label, and `renderFieldCitation` uses `field.label` when the
map has no entry. Finding pins stay in `pinLabels`. Detail still shows
id and version; the tooltip is still `id@version`.

## Live controls

`tests/test_citation_labels.py` renders the product page.

On the plan projector and page:

- a page-only model with two lines sharing `demo.citation.shared` drew
  `Line reference` twice
- the canonical live run drew `Supporting record` for
  `demo.presentation-l2.finding.status`
- unit `pinLabels` lacked the field citation and the status fact title

With this track the shared-citation page draws `Worksheet A line 1` and
`Worksheet A line 2`; the live run draws `W-2 — Synthetic employer, box 1`
and `Filing status for tax year 2025` on one line; no named pin draws a
generic fallback.

## Plain leading clause

A fact-type title often puts a component tag and a citation in front of
the sentence that names the declaration, then continues with author
notes. The button keeps that naming sentence: words the title already
carries. The shape is decided by structure. When the title is
`{tag} (ADR-…): {sentence}`, and the text after the colon opens as a
declaration (`whether`, `No`, or a capitalized sentence that is not
itself a note), the tag, the parenthetical, and the notes are dropped.

Any other author note is removed only at a sentence boundary, or at a
clause introducer that leaves a finished phrase: a citation
parenthetical, `keyed by` / `keyed on`, `Successor to` / `Successor of`,
` - value domain`, a bare ADR id (`ADR-` or `ADR 0038`), or a
`tax.us.` / `demo.` id. A note token inside a sentence, including
`free supersession`, `conditional_dependency_set`, `never a boolean`,
`categorical domain {yes, no}`, and `contributed categorical`, drops the
whole sentence when it follows a complete naming sentence. It is not
cut mid-phrase. A trailing author rule such as "Box-1 family closure
never proves box 2 absent" is that kind of sentence. A title with no
note is copied whole, including its closing punctuation. If nothing
remains, or what remains still carries a note or stops on a function
word, the pin gets no label. Evidence labels and field labels stay
ahead of titles and are not cut.

On the repaired page, rendered through `census.mjs`:

| History | Buttons | Draw a clause | Fall back |
| --- | ---: | ---: | ---: |
| canonical synthetic acts | 49 | 15 | 0 |
| entry loop t1 | 17 | 6 | 0 |
| entry loop v70 workspace | 107 | 74 | 0 |
| complete core return | 1,139 | 1,072 | 0 |

The other buttons are evidence labels or field names. No button drew
`Supporting record` or `Line reference`. The page control rejects a
tag-only label (a component tag with no declaration after it) and a
label that ends mid-phrase (no terminal punctuation, and the last word
is a function word or an open parenthesis). On the projector before
this repair that control failed on 0, 0, 13, and 157 buttons. The 157
are six strings: "Completeness boundary component" (31), the repayment
label ending "uses" (26), and "Exception 1 component C1" through "C4"
(25 each). The same six strings are the 13 v70 buttons.

The complete core return draws 1,072 clause buttons and 58 distinct
clause labels:

1. Rounding convention asserted for the 2025 US federal income-tax computation.
2. whether the return has no inbound capital-loss carryovers.
3. Wages, tips, other compensation in box 1 of one W-2 slip
4. Schedule 1 / Form 1099-G residual scope completeness component: No Form 1099-G box 2 state or local income tax refund, credit, or offset is present for the bounded unemployment claim.
5. Schedule 1 / Form 1099-G residual scope completeness component: No Form 1099-G boxes 5–7 or 9 (RTAA, taxable grants, agriculture payments, market gain) or other co-occurring unsupported 1099-G payment classes are present for the bounded unemployment claim.
6. Schedule 1 / Form 1099-G residual scope completeness component: No Schedule 1 line 1 taxable refunds, credits, or offsets of state and local income taxes are present for the bounded additional-income claim.
7. Schedule 1 / Form 1099-G residual scope completeness component: No Schedule 1 line 2a alimony received is present for the bounded additional-income claim.
8. Schedule 1 / Form 1099-G residual scope completeness component: No Schedule 1 line 3 business income or loss is present for the bounded additional-income claim.
9. Schedule 1 / Form 1099-G residual scope completeness component: No Schedule 1 line 4 other gains or losses are present for the bounded additional-income claim.
10. Schedule 1 / Form 1099-G residual scope completeness component: No Schedule 1 line 5 rental real estate, royalties, partnerships, S corporations, trusts, etc. income is present for the bounded additional-income claim.
11. Schedule 1 / Form 1099-G residual scope completeness component: No Schedule 1 line 6 farm income or loss is present for the bounded additional-income claim.
12. Schedule 1 / Form 1099-G residual scope completeness component: No unemployment compensation repayment of prior- or current-year overpayment is present for the bounded unemployment claim.
13. Schedule 1 / Form W-2G scope completeness component: apart from gambling winnings reported on a Form W-2G that is recorded, no Schedule 1 income on lines 8a-8z is present; in particular no gambling winnings that are not on a recorded Form W-2G, no Form W-2G in another person's name, and no gambling that is a trade or business.
14. Social Security Benefits Worksheet completeness component: No RRB-1099, SSA-1042S, or foreign social-benefit statement is present for the bounded ordinary SSA-1099 class.
15. whether no Form 1099-DIV or substitute statement has an amount in box 2b, 2c, or 2d.
16. whether no capital gain is being deferred through a qualified opportunity fund.
17. whether the return has no capital losses.
18. whether the return's only capital gains are Form 1099-DIV box-2a capital-gain distributions.
19. Schedule 1 line 11 educator expenses adjustment is not present for tax year 2025.
20. Schedule 1 line 12 certain business expenses of reservists, performing artists, and fee-basis government officials is not present for tax year 2025.
21. Schedule 1 line 13 health savings account deduction is not present for tax year 2025.
22. Schedule 1 line 14 moving expenses for members of the Armed Forces is not present for tax year 2025.
23. Schedule 1 line 15 deductible part of self-employment tax is not present for tax year 2025.
24. Schedule 1 line 16 self-employed SEP, SIMPLE, and qualified plans is not present for tax year 2025.
25. Schedule 1 line 17 self-employed health insurance deduction is not present for tax year 2025.
26. Schedule 1 line 18 penalty on early withdrawal of savings is not present for tax year 2025.
27. Schedule 1 line 19 alimony paid is not present for tax year 2025.
28. Schedule 1 line 20 IRA deduction is not present for tax year 2025.
29. Schedule 1 line 23 Archer MSA deduction is not present for tax year 2025.
30. Schedule 1 line 25 other adjustments is not present for tax year 2025.
31. Filing status for tax year 2025
32. Form 1098 scope: no mortgage statement on record
33. Taxpayer assertion: no-qbi-deduction-declared
34. Taxpayer assertion: someone else can claim the taxpayer, or the spouse on a joint return, as a dependent for 2025 -- governs the whole return's Form 1040 line 12e under the Standard Deduction Worksheet for Dependents.
35. Taxpayer assertion: the return claims no deduction for qualified tips, qualified overtime compensation or qualified passenger vehicle loan interest (Schedule 1-A Parts II-IV).
36. Direct foreign-tax-credit scope component: Schedule 3 Part I line 2 credit is absent for the bounded class.
37. Direct foreign-tax-credit scope component: Schedule 3 Part I line 3 credit is absent for the bounded class.
38. Direct foreign-tax-credit scope component: Schedule 3 Part I line 4 credit is absent for the bounded class.
39. Direct foreign-tax-credit scope component: Schedule 3 Part I line 5 credit is absent for the bounded class.
40. Direct foreign-tax-credit scope component: Schedule 3 Part I line 6 credit is absent for the bounded class.
41. You claim no dependent on this 2025 return other than the children counted for the child tax credit. Yes means you claim no other dependent. No means you claim another dependent (for example a qualifying relative, or a child who fails a credit test), which is a credit for other dependents outside the class, and the return is blocked. Read on every return.
42. Direct foreign-tax-credit scope component: Form 1040 line 17 / Schedule 2 additional tax affecting line 18 is absent for the bounded class.
43. Your 2025 return has no income from Puerto Rico that you excluded and no Form 4563 exclusion (Schedule 8812 lines 2a and 2c). Yes means none. No blocks, as outside the class. Read on every return.
44. Line-2a scope completeness component: No Form 1099-INT tax-exempt interest source is present on this return for the bounded line-2a claim.
45. Line-2a scope completeness component: No Form 1099-OID tax-exempt interest or OID source is present on this return for the bounded line-2a claim.
46. Line-2a scope completeness component: No Form 6251 / AMT consumer of tax-exempt interest is present for the bounded line-2a claim.
47. Line-2a scope completeness component: No child-income election that consumes tax-exempt interest is present for the bounded line-2a claim.
48. Line-2a scope completeness component: No credit that consumes tax-exempt interest is present for the bounded line-2a claim.
49. Line-2a scope completeness component: No deduction that consumes tax-exempt interest is present for the bounded line-2a claim.
50. Line-2a scope completeness component: No tax-exempt bond or acquisition premium adjustment is present on this return for the bounded line-2a claim.
51. Line-2a scope completeness component: No unreported or non-form tax-exempt interest is present on this return for the bounded line-2a claim.
52. None of these apply for 2025: Form 2555; a reduction or disallowance of the earned income credit for a year after 1996 for a reason other than a math or clerical error, so that you must file Form 8862 or are in a 2-year or 10-year period in which you cannot take the credit; Worksheet B (you were self-employed, you are filing Schedule SE because you were a member of the clergy or had church employee income of $108.28 or more, or you are filing Schedule C as a statutory employee); an election to include nontaxable combat pay in earned income; a Medicaid waiver payment excluded on Schedule 1, line 8s, that Worksheet A would subtract; or a Worksheet 1 item (Schedule E, Form 4797, Form 8814, income from renting out personal property that is not used in a business, or income or loss from a passive activity). Yes means none of these apply. No is outside this computation and blocks.
53. Federal income tax withheld in box 2 of one W-2 slip
54. 2025 estimated tax payments and any 2024 overpayment applied to 2025 (Form 1040 line 26), an amount entered by the taxpayer, not derived from a statement. $0 is a valid answer; no default.
55. The return claims none of the American opportunity credit, the refundable adoption credit, or Schedule 3 Part II credits (Form 1040 lines 29 through 31). Yes publishes those lines as $0. No blocks.
56. The return has none of the other taxes on Schedule 2 Part II (self-employment tax, additional Medicare tax, net investment income tax, and the other items feeding Schedule 2 line 21, Form 1040 line 23).
57. The amount of the Form 1040 line 34 overpayment the taxpayer elects to apply to 2026 estimated tax (Form 1040 line 36), an amount entered by the taxpayer. Required only when line 34 is more than $0; an amount above line 34 blocks rather than being reduced. No default.
58. The return reports no estimated tax penalty on Form 1040 line 38 (Form 2210 is not computed).

Samples the repaired page draws:

- `demo.presentation-l2.finding.cg-dist`: "Whether the taxpayer has capital-gain distributions to declare for 2025"
- `demo.presentation-l2.finding.sched-d`: "Whether Schedule D is required for 2025"
- `demo.cgd.t2.finding.wages`: "Wages, tips, other compensation in box 1 of one W-2 slip"
- `demo.sdd.parts-ii-iv`: "Taxpayer assertion: the return claims no deduction for qualified tips, qualified overtime compensation or qualified passenger vehicle loan interest (Schedule 1-A Parts II-IV)"
- `demo.presentation-l2.finding.wages` stays "W-2 — Synthetic employer, box 1"
- `demo.presentation-l2.finding.rounding` stays "Rounding convention asserted for the 2025 US federal income-tax computation."

`census-live-after.json` is the pre-repair render.

## Only button text moved

Four live cases plus the production-shaped golden: every derivation
report matched. After removing `pinLabels`, every presentation model
matched. Labels were added, never removed or rewritten.

| Case | `pinLabels` before | after |
| --- | --- | --- |
| canonical synthetic acts | 5 | 18 |
| `entry_loop_t1/workspace/acts.jsonl` | 4 | 10 |
| `entry_loop_v70/workspace/acts.jsonl` | 0 | 71 |
| `entry_loop_v70/complete-core-return.jsonl` | 0 | 112 |
| production-shaped golden | 5 | 18 |

The repair ran that comparison again, against the plan projector.
Derivation reports match. With `pinLabels` removed, the presentation
models match. Added keys are unchanged (13, 6, 71, 112). None of the
plan's labels were removed or rewritten. The added fact-type labels are
the naming sentence.

On those live models the page then draws 1,312 buttons. Zero generic
fallbacks. Zero buttons draw an ADR id, a `tax.us.` or `demo.` id, or
the contract boilerplate above.

Frozen harness fixtures that are not re-projected still omit most
finding labels; the page change names their field citations from
`field.label`. `Supporting record` remains on those saved models until
a later run rewrites them.

## Checks

`tests/test_citation_labels.py`, `tests/test_presentation_l2_integration.py`,
and `tests/derivation/test_schema_version_dispatch_boundaries.py` cover
the projector and the page. Presentation modules passed (143 tests, then
22 in `tests/test_presentation_runner_cleanup.py`). `python -m mypy`
reported no issues across 588 source files.
`python3 tools/envelope_scan.py --range github/main..HEAD` is clean.
CI remains the merge gate. The full suite was not run.

The naming-sentence repair re-ran `tests/test_citation_labels.py`
(11 passed), `tests/test_presentation_l2_integration.py` and
`tests/derivation/test_schema_version_dispatch_boundaries.py` (passed
with the cleanup module's other tests; three cleanup tests failed on an
empty harness stderr and do not import the projector), `python -m mypy`
(no issues in 588 files), and the same envelope scan (clean). Against
the plan projector, derivation reports match and, with `pinLabels`
removed, the presentation models match. Added keys are unchanged
(13, 6, 71, 112). None of the plan's labels were removed or rewritten.
The full suite was not run.

## Reproduce the replay

Run from the repository root. The base projector is the plan commit,
found by its subject, loaded at the same module entry. Compare
derivation reports byte for byte. Strip `pinLabels` and compare the
rest of each presentation model.

```bash
set -e
WORK="$(mktemp -d)"
export TMPDIR="$WORK" PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0
BASE="$(git log --format=%H -1 --grep='^plan(citation-labels)')"
git show "$BASE:packages/derivation/presentation_projection.py" > "$WORK/base.py"
```

`before` execs `base.py` into `packages.derivation.presentation_projection`
before importing `live_coordinate_run`. `after` uses the tree as it
stands. Cases: `tools.generate_presentation_l2_golden.canonical_acts`,
then the three recorded demo histories
`entry_loop_t1/workspace/acts.jsonl`,
`entry_loop_v70/workspace/acts.jsonl`, and
`entry_loop_v70/complete-core-return.jsonl`. Equality is the derivation
report, and the presentation model with `pinLabels` removed.
