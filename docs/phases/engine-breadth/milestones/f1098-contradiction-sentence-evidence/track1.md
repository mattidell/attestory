# Track 1 evidence: the Form 1098 contradiction sentence

Source: `milestone/f1098-contradiction-sentence-2025` at the plan commit.
Core under test: published core v116 (registry v114, release v114), through
`live_coordinate_run`. Page under test: `packages/presentation/pages/citation-walk.v1.html`.
Synthetic `demo.*` returns only. Stopped after this evidence: the sentence
already draws, and every route that would change it needs a new ADR.

## The block

One rule records the code. `tax.us.2025.rule.form1040-line12e` v5
(`rule-artifact.v4`, adopted by core v116) blocks with
`F1098_SCOPE_CONTRADICTION` when both of these hold:

- `tax.us.2025.f1098-scope.mortgage-statement-effective` is true.
- The current Form 1098 box 1 count is not 0.

True on that effective answer means the filer said there is no Form 1098.
The effective answer is `tax.us.2025.rule.f1098-scope.mortgage-statement-effective`
v1 (`rule-artifact.v17`). When the filer's answer is current, that rule
publishes the answer. It does not block. The disposition row for line 12e
on the contradicting return is blocked, code `F1098_SCOPE_CONTRADICTION`,
`missing` empty.

The reverse does not take this arm. An answer of false (a statement was
received) with no Form 1098 publishes line 12e at the standard deduction
(15750 on the synthetic return) and blocks nothing. The same answer beside
a recorded Form 1098 publishes 40000 and blocks nothing.

## Lines, and the text the product page draws

The contradicting return (a recorded Form 1098, answer true) blocks 19
lines. Section errors on the rendered page: 0.

Line 12e is the only line whose code is `F1098_SCOPE_CONTRADICTION`. It
has no `reasons`. The product page draws, in order:

- This line has no result.
- The mortgage statement answers disagree.
- Line 12e has no value yet. It is waiting for your standard deduction and your itemized deductions.
- A saved answer says there is no mortgage statement, but a mortgage statement is recorded.
- What to do: Correct the no-statement answer, or remove the recorded mortgage statement.

The middle sentence is the form field's blocked `explain`
(`form1040.line-12e.form-field.v2`). The heading, the statement sentence,
and the remedy come from `BLOCKED_CODE_COPY` for
`F1098_SCOPE_CONTRADICTION` in the product page. That copy has been on the
page since page-plain-words. The field's own `codes` list does not name
`F1098_SCOPE_CONTRADICTION`; the product page reads the code from the
model and maps it in `BLOCKED_CODE_COPY`.

The other 18 lines are `DEPENDENCY_ABSENT` with no reasons, so each draws
the missing-information heading, its own field explain, and "Required
information is missing." They are lines 8812-14, 8812-17, 8812-wa-5,
1040-14, 15, 16, 19, 20, 22, 24, 28, 32, 33, 34, 35a, 37, Sch3-1, and
Sch3-8. Their block is the absence of a published line 12e, and the page
says that.

## Which mechanism fits

Contract C1 asks for a sentence that says the recorded statement and the
answer disagree and names what to change, in the page's plain-words
register. Line 12e already draws that sentence and that remedy.

1. **Rule wording and selection reasons.** A selection rule's `wording`
   becomes a reason when that rule's own row is blocked. Line 12e is
   `rule-artifact.v4`. That schema has no `wording` field. The blocked
   row is the line 12e rule. The effective-answer selection publishes the
   answer on this return, so its wording path does not run.
2. **ADR 0091 answer explanations.** An `answer-explanation.v1` citizen
   maps one string value in a fact type's enum to a sentence. The
   projection adds it when the question walk records a missing input
   question and the current answer has that value. This fact type's
   value schema is boolean, and this row's `missing` list is empty, so
   the walk records no question and no explanation. A boolean sentence
   would be a new explanation schema.
3. **Family block explanations (ADR 0088).** A
   `family-block-explanation.v1` citizen is keyed by a source family and
   a `block_code` declared in that family's `member_constraints`, and the
   projection reads it on that family's member-validation row. This row
   is the line 12e rule.
4. **Projection-side page text.** `BLOCKED_CODE_COPY` already carries
   the sentence, heading, and remedy for this code, and the live page
   draws them. With no `reasons`, the page also draws the field's
   blocked explain. That pairing is how every mapped code on this page
   draws: the code's own words, and the field explain, together.

A content successor would not be read. The three content and reason
routes above do not attach a sentence to an empty-missing line-12e row.
Emitting a new reason for that row, or giving the block op its own
sentence field, would be a new contract. The charter stops there.

No versions published. No derivation change. The reverse does not block,
so it has no sentence to show.
