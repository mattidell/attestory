# ADR 0089 — A per-statement question names the statement it asks about

- Status: **accepted** (owner, 2026-11-26, before Track 1)
- Tier: 2. A presentation-projection contract that later content is
  written against (sibling of ADR 0087).
- Date: 2026-11-25

## Context

On core v106, the Form 1099-B box 4 amount and box 7 questions are asked
once for each statement. Each one blocks its lines through a
`require_paired` block. That block records only the bare fact type in
`missing`, never the statement. So a return with two statements shows one
unlabelled sentence on each blocked line, and the filer cannot tell which
statement it means. Content cannot name a statement, because a question is
static text and the label is the filer's. The reason shape already admits
`statementLabel` (projection validator; renderer
`citation-walk.v1.html:1459-1465`). Evidence:
`docs/phases/engine-breadth/milestones/statement-question-labels-evidence/p0.md`.

## Decision

1. **Attribution by recomputed pairing.** Suppose a blocked line's question
   walk reaches the input question of a fact type individuated on one
   `statement` entity key plus literal keys, through rows that name that
   type bare. The projection then recomputes each such row's
   `require_paired` from the current facts. The statements it asks about
   are the `key` values of current income rows that no current answer
   covers.
2. **Declared need narrows a gated pairing.** Where content gates a
   pairing and runs it over every statement (line 25b on v106), a
   tax-domain table names the per-subject results that mark the need (the
   per-sale `box4-amount-needed` results). Only statements with a
   published need above zero are named. The table is gated to the cores
   that publish those results.
3. **One reason per statement, labelled.** The one sentence is replaced,
   in place, by one reason per statement. Each carries that statement's
   recorded label as `statementLabel` `{statement, taxYear}`. Identity is
   the fact id, never the label. Two statements with the same label give
   two reasons.
4. **One pairing test, shared with the evaluator.** The projection does
   not keep its own copy of the pairing. It calls the same function the
   evaluator uses for `require_paired` (extracted to a shared helper if
   needed), so the attribution cannot drift from what blocked the line.
5. **Scope: Form 1099-B.** This decision applies to the Form 1099-B
   per-statement questions (box 4 amount and box 7). Other `statement`
   pairings (Forms 1099-INT, -DIV, -R, -G, SSA-1099) join by amendment
   after a probe shows their pages. A single statement is labelled too, as
   ADR 0087 labels a single child.
6. **Fail closed, explanation only.** A row whose pairing yields no
   statement, or a statement with no single current label, leaves today's
   unlabelled sentence. No number, disposition, code, report row, pin,
   schema or content changes. Question groups are unchanged.

## Consequences

Track 1 changes `_closure_question_reasons` and its walk frame in
`packages/derivation/presentation_projection.py`, and passes it the
published values. It adds the need table in `packages/tax`. On the
recorded corpus, 141 of 775 saved pages gain labels on the lines that show
these questions, and nothing else changes. A future per-statement question
is labelled if it blocks through `require_paired`, or through a pairing the
need table covers.

## Alternatives considered

- **The engine records keyed fact ids in `missing`.** Names box 7 exactly,
  but for box 4 it would also name statements the filer answered "no", and
  it changes report rows for every blocked pairing (a derivation
  contract).
- **A question schema successor declaring its own scope.** Works, but adds
  a published schema for what the reason field already carries.
- **Content.** A question is static text; the label is the filer's.

## Amendment (2026-11-27) — Five withholding questions name their statements

Status: **accepted** (owner, 2026-11-27, before Track 1). Milestone:
statement-labels-forms.

On core v109, the Form 1040 line 25b rule already uses `require_paired`
to check whether each covered statement has its own withholding answer.
Its block names the answer type. The saved page can recover the individual
statements from the current findings the blocked row read, using the same
pairing test as the evaluator.

1. Extend Decision 5 to the five adopted line 25b withholding questions:
   box 4 for Forms 1099-INT, 1099-DIV, IRA-family 1099-R and 1099-G, and
   box 6 for Form SSA-1099. Label a single statement as well. Limit the
   extension to these five fact types on core-calculations v109 and later
   cores that retain the same pairing and identity contracts. The Form
   1099-B path keeps its existing eligibility, version gate and need table.
2. For these questions, extend Decision 1 to admit the exact answer
   identity of each form. SSA-1099 uses `statement` and literal `tax-year`.
   The other four also carry a `payer` entity. Use the rule's `statement`
   key for matching and the complete declared answer key for identity.
   Recover that key only when the input findings the row read yield a
   single complete identity per uncovered statement.
3. Apply Decisions 2 through 4 to these five pairings. The existing
   withholding-family and income-family closure gates decide whether a
   pairing runs. Every income row in a pairing that runs needs coverage,
   so these five have no per-statement need-table entry. For an unlinked
   generic reason, use one reason per uncovered answer identity in its
   place. When the reason carries a question link, retain that reason and
   put the display-only reasons immediately after it. Sort those reasons
   by recorded statement label and then full answer fact id.
   Include `statementLabel` with the recorded `statement` and `taxYear`.
   Keep a separate reason for each identity when labels are identical.
4. Apply Decision 6. Keep the existing sentence whenever the walk cannot
   attribute the question to the paired row, an identity is missing or
   ambiguous, or one of the targeted statements lacks a current label.
   Use the labels for display only. Preserve question wording, groups,
   answer targets, and the meaning of existing references, including when
   their reason indices move after a split. Keep the same report rows,
   pins, dispositions, block codes and amounts.

The projection and its tax-domain eligibility can implement the amendment.
The evaluator, kernel, published schemas, and adopted content keep
their existing behavior. The saved page already renders an unlinked
statement label beside the question. The P0 evidence (`docs/phases/engine-breadth/milestones/statement-labels-forms-evidence/p0.md`) gives the
coverage and the limits of the replay.

W-2 box 2 uses `w2-slip` on line 25a and stays outside this amendment.
If a different box does not participate in an existing pairing, this
amendment adds no question for it.

## Amendment (2026-11-27, second) — A repeated statement label names its payer

Status: **accepted** (owner, 2026-11-27, before Track 1). Milestone:
statement-label-payer.

Two statements of the same form can have the same recorded label. The saved
page already keeps separate reasons for their unanswered questions. A
distinct recorded payer or broker label can help identify each statement,
including when its peer's question has already been answered.

1. On core-calculations v109, add the optional display-only string
   `statementPayerLabel` to reasons already attributed under ADR 0089
   for Form 1099-B box 4 amount and box 7 and Forms 1099-INT, 1099-DIV,
   IRA-family 1099-R and 1099-G box 4. Extend eligibility to later cores
   when they retain the same source and attribution contracts.
2. Compare the exact recorded statement labels of distinct current
   statements of the same form and tax year. Include a statement when a
   current income finding records it. For Form 1099-B, a current sale
   or statement anchor records it. A statement with a recorded answer
   still participates. Case and spacing differences in statement labels
   keep them distinct.
3. For the four payer-keyed forms, take the payer from the existing
   attributed answer identity. For Form 1099-B, take the broker from the
   matching current sale findings read by the originating pairing block.
   All contributing rows must identify the same broker for that statement
   and year. Use the current entity's recorded label and require a match
   with the party identified by the cohort's source findings.
4. Add the name only when every statement in the repeated-label group
   identifies one current party of the expected kind with a nonblank
   recorded label, and the party labels are pairwise distinct after
   case folding and collapsing whitespace. Display the recorded spelling
   and spacing. A missing, stale, conflicting, equal or near-equal party
   name leaves the group's existing statement labels. SSA-1099 keeps
   its statement labels because its answer identity has no payer.
5. The page renders the prefix as “statement label, payer or broker
   label” followed by the existing question. The reason stays display-only.
   Preserve the reason order, question wording, question groups and
   references, answer identities, calculations, report rows, dispositions,
   block codes and pins.

The projection, its validator, the page renderer and its text observer can
carry the display field. The published presentation-model schema already
admits reason objects without constraining their fields. The runtime
validator must admit the string only beside a statement label on an
unlinked statement reason.

The cohort can remain indistinguishable when the available names repeat
or a name is missing. Ordinals and other identifying details would require
their own decision.

## Amendment (2026-11-27, third) — A question about a sale with no Form 1099-B names the sale

Status: **accepted** (owner, 2026-11-27, before Track 1; the consistency
route is excluded, as the foreman recommended). Milestone:
sale-question-names. Evidence:
`docs/phases/engine-breadth/milestones/sale-question-names-evidence/p0.md`.

Sales with no Form 1099-B (Form 8949 boxes C and F) have no statement, so
the decisions above do not reach their per-sale questions. The current
sale entity's recorded label can name the sale.

1. On core-calculations v109 and successor cores retaining the declared
   routes and identity contracts, a saved question about a Box C or F sale
   may display the recorded label of that sale when the return contains
   more than one current source-backed no-1099-B sale. Use the complete
   `sale`/tax-year identity. The label is presentation text.
2. Attribute only a question reached by the existing walk. Use the shared
   pairing test over the block's current source/answer pins for missing
   basis or proceeds, and the same-family, same-code member validation
   publications and current source pins for the wash-sale fixing
   questions. Where more than one witnessed leaf reaches a sentence,
   require proof from each leaf. A basis consistency block whose rule
   does not say which amount disagrees is not attributed: its question
   keeps the existing reason.
3. Use the matching current sale entity's nonblank, distinguishable
   recorded label. Compare labels across all current Box C/F sale peers,
   including answered peers, with case and whitespace normalized for
   collision detection. Preserve recorded spelling and spacing in the
   display. Keep the existing reason for a sentence if any of its targets
   cannot be identified and named uniquely. Keep the existing single-sale
   display.
4. Show one `saleLabel` display reason per identified sale and sentence,
   sorted by recorded label and canonical identity. Retain an existing
   linked reason before the new reasons and shift references to their
   original targets. Keep question text and groups, answer scopes and
   targets, numbers, dispositions, block codes, report rows, pins and
   existing statement and roster labels. The saved page supplies display
   only.

## Amendment (2026-12-03, fourth) — A box 7 loss names its statement on line 16

Status: **accepted** (owner, 2026-12-03, before merge). Milestone:
box7-loss-reason. Evidence:
`docs/phases/engine-breadth/milestones/box7-loss-reason-evidence/p0.md`.

A loss on a Form 1099-B statement whose box 7 is checked blocks its
family's box 7 loss check with an empty `missing`, and Schedule D line
16 then shows only its field sentence. No question is unanswered, so the
decisions above do not reach it, and no mechanism carries the cause and
the statement to the page.

1. On core-calculations v123 and successor cores retaining the same
   check and identity contracts, a blocked selection rule that declares
   a rule-level `wording`, blocks with `DEPENDENCY_ABSENT` and an empty
   `missing`, explains its own block on the saved page. The explanation
   holds only when the selected path's declared per-subject read is keyed
   by (broker, statement, tax year) and has at least one current subject
   whose published value is not the path's expected value; a rule whose
   subjects carry no statement identity stays unexplained.
2. The walk adds the `wording` once per (broker, statement, tax year) of
   those subjects, as a display reason with the statement's
   `statementLabel`, and `statementPayerLabel` under the second
   amendment's collision rule. Reasons sort by label and identity.
3. A row the walk cannot recompute or label stays unexplained; the line
   keeps its existing sentence. The page still attaches reasons only when
   every root is explained, so a line also waiting on a cause without a
   sentence keeps its field sentence. Dependents of the line show the
   same reasons wherever their walk is fully explained, as closure
   questions already do. Once a walk is fully explained, the other
   declared question sentences on it are shown as reasons too, without
   new question links; question groups are unchanged.
4. The reason is display-only. Preserve every rule result, code,
   disposition, `missing` list, pin, report row, question and question
   group; v122 and earlier render byte-identically.

## Amendment (2026-12-04, fifth) — One box 7 loss sentence per line, and a labelled box 7 question

Status: **accepted** (owner, 2026-12-05). Milestone:
box7-reason-polish. Evidence:
`docs/phases/engine-breadth/milestones/box7-reason-polish-evidence/p0.md`.

The fourth amendment records the box 7 loss wording once per statement.
On a line that reaches several such statements, the page repeats the
sentence. An unanswered box 7 question on the same walk stays unlabelled,
because a paired row that cannot name statements hides a row that can.
The question still has no link. That link stays parked with the
owner-held reason-question-links hold.

1. From core-calculations v125, where a line's walk records the same box 7
   loss wording for more than one statement, the saved page draws that
   sentence once. The statements' recorded names are shown together, in
   workspace entry order: two names join with "and", and more join with
   commas and a final "and". Each name is the statement label, plus the
   payer or broker name when the second amendment supplies one. The walk
   still records one reason per statement identity. Each of those reasons
   carries `box7LossGroup`. The key is the declared box 7 loss check ids
   joined, one key shared by every check, and the projection sets it only
   when this core polishes those reasons. The page joins consecutive
   reasons that carry the same key and the same recorded sentence. It
   does not search the sentence. A saved model whose reasons carry no key
   is served the previous page bytes. The projection orders those reasons
   by the statement entity's place in the workspace. A single statement
   stays one reason and one list item. Reasons whose tax years differ, or
   whose statement name is empty, stay separate items. The joined text is
   display only and is not written into `statementLabel`.
2. From v125, an unanswered box 7 question on these walks carries its
   statement's label, whether or not a loss reason is beside it. A paired
   row that cannot name statements is skipped when another row of this
   fact type can. If none can, the sentence stays unlabelled. Identity,
   the label-then-identity sort of question reasons, and
   `statementPayerLabel` stay as amended above. The question still has
   no link.
3. Both behaviors are display-only. Preserve every rule result, number,
   disposition, code, refusal, `missing` list, pin, report row, question
   group, and schema. v124 and earlier render byte-identically.

## Parked

Other statement pairings; per-statement question wording; naming the sale
beside a basis consistency question whose rule does not say which amount
disagrees.

## Links

- Plan: `docs/phases/engine-breadth/milestones/statement-question-labels.md`
- Amendment plan: `docs/phases/engine-breadth/milestones/statement-labels-forms.md`
- Second amendment plan: `docs/phases/engine-breadth/milestones/statement-label-payer.md`
- Third amendment plan: `docs/phases/engine-breadth/milestones/sale-question-names.md`
- Fourth amendment plan: `docs/phases/engine-breadth/milestones/box7-loss-reason.md`
- Fifth amendment plan: `docs/phases/engine-breadth/milestones/box7-reason-polish.md`
- ADR 0087 (roster member labels), ADR 0046 (presentation surface contract)
