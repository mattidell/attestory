# Track 1 evidence — a blocked line's own words beside its questions

Charter: `docs/reviews/blocked-text-with-questions/charter-track1.md`.
Plan contracts C1–C3.

Product page: `packages/presentation/pages/citation-walk.v1.html`.
Cases ran through `live_coordinate_run` and the page helper
`docs/phases/engine-breadth/milestones/page-plain-words-evidence/check_page_dom.mjs`
(the same checker the presentation tests use). Synthetic `demo.*` run ids
only. No working commit ids.

## Page code that draws questions and what it then omits

`renderLine` for `disposition === "blocked"` (`citation-walk.v1.html`):

1. `questionGroupRefsForReasons` maps a reason index to question groups
   when `presentation-model.v3` carries `questionRefs`.
2. For each such index the Why list draws only the link
   `See the question and affected lines above`. It does not draw
   `reason.sentence`.
3. When any Why items exist, the banner skips the field's blocked
   `instruction.explain`, the code heading, the code sentence, and the
   remedy. A blocked line with no reasons still draws those.

The questions themselves are drawn once, above the lines, by
`renderQuestionGroups`.

## What the filer sees, and what the page has but does not draw

Each quote is from a sliced product-page render of that one line plus
the question groups it names. Linked `reason.sentence` matched the
question in every case below, so replacing it with the See-the-question
link only avoids saying the question twice. The field's blocked
`explain` did not match any question.

### Synthetic — Exception 1 left unanswered (core v109)

Form 1040 line 16, Tax. Question on the page:

> Is it true that you had no capital gains in 2025 other than capital
> gain distributions in box 2a of Form 1099-DIV, and that you had no
> sale in 2025 of stock, bonds, funds or other property that you must
> report on Form 8949 or Schedule D (even one with no gain or loss)?
> Sales inside an IRA or 401(k) do not count, and neither does a loss
> on a personal item unless you received a Form 1099-S for it or you
> report it on Form 8949.

Filer sees on the line: badge No result; "This line has no result.";
Why: "See the question and affected lines above".

Page has, and does not draw:

> Your tax has no value yet. It is waiting for your taxable income,
> your filing status, your qualified dividends and capital gain, or
> your covered sale proceeds. It also waits for your answers about
> each kind of sale, because whether you recorded any sale decides
> whether your tax is figured with Schedule D.

Also omitted (generic code copy, not the question): "This line is
waiting on missing information."; "Required information is missing.";
"Add or confirm the missing information."

Form 1040 line 7a, Capital gain or (loss), same question. Dropped
field text:

> Line 7a has no value yet. Whether you recorded any sale decides its
> route, so it waits for your answers about each kind of sale. With a
> sale recorded, line 7a is the Schedule D amount and waits for
> Schedule D. With none, it waits for your Exception 1 answers and for
> your box 2a capital gain distributions to be complete.

### Synthetic — two Exception 1 answers recorded as no (core v109)

Line 16 still drops the same field explain. The Why list already draws
the unlinked answer-explanation sentences ("You answered no to the
question about capital gains…", "You answered no to the question about
capital losses…") beside two See-the-question links. Those unlinked
sentences are not the dropped field explain: they say why Schedule D
is required; the field explain says why tax itself has no value yet.

### Synthetic — wash-sale loss on a gain (core v106, CODE_W_ON_GAIN)

Schedule D line 1b and Form 1040 line 7a already draw the family-block
plain sentences in Why. They still drop each line's field explain
(waiting for Form 8949 columns / waiting for Schedule D). The fixing
question ("What is the nondeductible wash-sale loss in box 1g…") is
not that field text.

### Synthetic — line 6b, Form 2555 question unanswered (core v93)

Question: "Are you filing Form 2555 for 2025?"

Filer sees on Taxable Social Security benefits (line 6b): "This line
has no result."; Why: "See the question and affected lines above".

Dropped field text: "line 6b is blocked because a worksheet or source
dependency is incomplete".

Line 9 on the same page, same question, dropped:

> Your total income has no value yet. It is waiting for whichever of
> lines 1a, 2b, 3b, 4b, 6b, 7, and 8 is still open.

### Recorded — `v83/track0/s0/b4_two_statements` on core v108

Line 16 questions are the age and blindness questions, not tax. Filer
sees two See-the-question links. Dropped field text is the same line 16
waiting-for-taxable-income sentence quoted above. That sentence does
not repeat either question.

### Blocked line without questions

On the product page, a blocked line with reasons and no `questionRefs`
still draws those reasons and still omits the field explain (existing
behavior, `test_sli_line21_page_reasons`). A blocked line with no
reasons still draws heading, field explain, code sentence, and remedy.

## Verdict

The dropped field explain is the line's own account of why it has no
value. It is not a repeat of the questions. Stop-on-evidence does not
apply. Build the plan's recommendation: draw that short field explain
with the questions when it is not already a question or an unlinked
reason on the same line; leave unblocked lines, and blocked lines
without questions, as they are. Draw it only when the sentence names
what the line is waiting for. The decision for every distinct sentence
in the probe set is under "Which explains are drawn".

## Which explains are drawn

On a blocked line that has question links, the page draws the line's
own blocked explain only when that sentence names what the line is
waiting for. A sentence qualifies when it names a line, a form, or an
amount, or when it is the filer's own "has no value yet", "is waiting",
or "waits for" sentence. The page skips a sentence that only restates
an unnamed input, a worksheet or source dependency, any authority
wording (even beside a named line), or a missing age or blindness
answer the question already asks. One stored sentence, line 7b, mixes a useful clause with
unpublished-authority jargon; the page skips that whole sentence and
does not rewrite it. No model, pin, content, or published file changes.

The quotes below are every distinct explain on a blocked line with
question links in the probe set. The set is core v109 (every
answer-explanation case), five core v106 sale variants (short-term
box A wash sale on a gain, short-term box A adjustment over the loss,
long-term sale with no Form 1099-B and a wash-sale code on a gain,
short-term code B wash sale on a gain, and long-term noncovered
adjustment over the loss), three core v93 line 6b cases (Form 2555
unanswered, the married-filing-separately lived-apart question, and
Form 2555 plus the line 5b pension question), the v108 statement case
`two.amount-and-box7.s2`, and the recorded return
`s0/b4_two_statements` on core v108. Each sentence was rendered on
the product page, on the line that carries it, beside that line's
question links.

### SKIP — unnamed input

The sentence only says an input is missing or invalid. It does not name the line, form, or amount the line is waiting for.

> Credit Limit Worksheet A line 5 is blocked because an input it needs is missing or invalid.

> Earned income credit is blocked because an input it needs is missing or invalid.

> Form 1040 line 19 is blocked because an input it needs is missing or invalid.

> Form 1040 line 24 is blocked because an input it needs is missing or invalid.

> Form 1040 line 28 is blocked because an input it needs is missing or invalid.

> Form 1040 line 33 is blocked because an input it needs is missing or invalid.

> Form 1040 line 34 is blocked because an input it needs is missing or invalid.

> Schedule 8812 line 14 is blocked because an input it needs is missing or invalid.

> Schedule 8812 line 17 is blocked because an input it needs is missing or invalid.

> Total other payments and refundable credits is blocked because an input it needs is missing or invalid.

> Worksheet A line 3 is blocked because an input it needs is missing or invalid.

> Worksheet A line 5 is blocked because an input it needs is missing or invalid.

> Worksheet A line 6 is blocked because an input it needs is missing or invalid.

> Form 1040 line 25d is blocked because an input it needs is missing or not yet closed.

### SKIP — worksheet or source dependency

The sentence only says a worksheet or source dependency is incomplete.

> line 6b is blocked because a worksheet or source dependency is incomplete

> line 6d is blocked because a worksheet or source dependency is incomplete

### SKIP — incomplete authority

The sentence says authority is incomplete. Naming a line beside that
wording does not make it plain, so any authority wording is skipped
(final review).

> Schedule 3 line 8 is blocked because line 1 is blocked or another Part I credit absence authority is incomplete.

> Tax after credits is blocked because line 16, line 20, or line 17/19 absence authority is incomplete.

> line 6d not-checked is blocked because MFS living-arrangement authority is incomplete

> Schedule 3 line 1 is blocked because election, creditability, associated-income, threshold, closure, or regular-tax scope authority is incomplete or failed.

### SKIP — age or blindness answer

The sentence only says an age or blindness answer is missing, which is the fact the linked question already asks.

> line 12d is blocked because an age or blindness answer is missing

### SKIP — line 7b stored sentence

The sentence mixes a useful clause with unpublished-authority jargon. The page skips the whole stored sentence and does not rewrite it.

> Line 7b is blocked because the checked Schedule-D-required conclusion is unpublished (missing Exception-1 component authority), or because a kind of sale is not yet answered: whether you recorded any sale decides whether Schedule D is required.

### KEEP — filer voice

The sentence is the filer's own account: it has no value yet, it is waiting, or it waits for something named in the sentence.

> Line 12e has no value yet. It is waiting for your standard deduction, or an answer about something you could itemize.

> Line 14 has no value yet. It is waiting for lines 12e, 13a, and 13b.

> Line 13b waits for your additional deductions on Schedule 1-A.

> Schedule 1-A line 38 waits for the deductions above it.

> Form 1040 line 32 waits for one of lines 27a through 31, or for whether you claim another refundable credit.

> Schedule 2 line 2 waits for your income and deductions, the regular tax, or an answer about something that counts differently for this tax.

> Line 17 waits for your income and deductions, the regular tax, or an answer about something that counts differently for this tax.

> Line 18 waits for line 16 or line 17.

> Tax after credits is waiting for the tax on line 18 or the credits on lines 19 and 20.

> Schedule 2 line 12 waits for your income.

> Schedule 3 line 4 waits for your income, your tax, or an answer about money put into or taken out of retirement plans.

> Form 1040, line 29 waits for your income, or an answer about someone in college.

> Schedule 3 line 3 waits for your income, your tax, or an answer about someone in college.

> Schedule 3 line 5a waits for your tax, a credit that comes first, or an answer about a home improvement.

> Form 5695, line 16 waits for your tax, a credit that comes first, or an answer about a home improvement.

> Schedule 3 line 5b waits for your tax, a credit above it, or an answer about a home improvement.

> Schedule 3 line 8 waits for a credit above it, your tax, or whether you claim another credit.

> Schedule 2 line 21 waits for the two taxes above it.

> Line 7a has no value yet. Whether you recorded any sale decides its route, so it waits for your answers about each kind of sale. With a sale recorded, line 7a is the Schedule D amount and waits for Schedule D. With none, it waits for your Exception 1 answers and for your box 2a capital gain distributions to be complete.

> Schedule D line 10, column (h), has no value yet. It waits for your answers about sales you received no Form 1099-B for, sales whose basis was not reported, and Form 8949 to agree with the sales you recorded, or for each recorded long-term sale of that kind to have its proceeds and basis and pass its checks.

> Schedule D line 15 has no value yet. It is waiting for whichever of lines 8a, 8b, 9, 10, 13, and 14 is still open.

> Schedule D line 16 has no value yet because one of these is true: line 7 or line 15 is not ready, a sale count this line requires is not ready, a recorded Form 1099-B statement has no box 7 answer, or box 7 is checked and a sale on that statement is at a loss. This return does not compute a disallowed loss. Where that loss is the cause, the result changes if the broker reports the loss on a separate statement, or if box 7 is not checked.

> Schedule D line 1b, column (h), has no value yet. It is waiting for your Form 8949 box A proceeds, basis, and adjustments, including the column (g) correction of any sale whose reported basis is wrong, and your answers about those sales, or for each sale recorded there to pass its checks (the column (g) of a sale whose reported basis is wrong must equal the basis shown minus the correct basis, plus any wash-sale loss disallowed). A sale your answers place outside this return, a sale flagged as ordinary income, market discount, a qualified opportunity fund investment, or a collectibles or other special-rate gain, and a sale also recorded as a long-term sale are outside what this return computes. So is a sale with an adjustment you make yourself, unless the adjustment corrects a wrong basis the Form 1099-B reported; record that sale as a sale whose reported basis is wrong. A sale whose own proceeds, basis or wash-sale row is missing or differs from the sale, and a sale that says it is of the other term, are also outside what this return computes.

> Schedule D line 21 has no value yet. It is waiting for your total gain or loss on line 16.

> Schedule D line 3, column (h), has no value yet. It waits for your answers about sales you received no Form 1099-B for, sales whose basis was not reported, and Form 8949 to agree with the sales you recorded, or for each recorded short-term sale of that kind to have its proceeds and basis and pass its checks.

> Schedule D line 7 has no value yet. It is waiting for whichever of lines 1a, 1b, 2, 3, and 6 is still open.

> Schedule D line 9, column (h), has no value yet. It waits for your answers about sales whose basis was not reported to the IRS, or for a recorded long-term sale of that kind to pass its checks.

> Tax after credits is waiting for the tax on line 16, the credits on lines 19 and 20, or your answer about tax on line 17. Tax from Form 4972 or on line 17 isn't worked out here.

> Your tax has no value yet. It is waiting for your taxable income, your filing status, your qualified dividends and capital gain, or your covered sale proceeds. It also waits for your answers about each kind of sale, because whether you recorded any sale decides whether your tax is figured with Schedule D.

> Your taxable income has no value yet. It is waiting for your adjusted gross income and your line 14 deductions.

> Your total income has no value yet. It is waiting for whichever of lines 1a, 2b, 3b, 4b, 6b, 7, and 8 is still open.

> Your total nonrefundable credits on Schedule 3 are waiting for line 1 or confirmation that no other Part I credits apply.

> Schedule D line 1a, column (h), has no value yet. It is waiting for your short-term proceeds and basis, or for each sale recorded there to pass its checks. A sale your answers place outside this return, a sale flagged as ordinary income, market discount, a qualified opportunity fund investment, or a collectibles or other special-rate gain, and a sale also recorded as a long-term sale are outside what this return computes. So is a sale with an adjustment you make yourself, unless the adjustment corrects a wrong basis the Form 1099-B reported; record that sale as a sale whose reported basis is wrong. A sale whose own proceeds or basis row is missing or differs from the sale, a sale that says it is of the other term, and a sale with a wash-sale loss disallowed in box 1g (record it as a code W sale) are also outside what this return computes.

> Schedule D line 2, column (h), has no value yet. It waits for your answers about sales whose basis was not reported to the IRS, or for a recorded short-term sale of that kind to pass its checks.

> Schedule D line 8a, column (h), has no value yet. It is waiting for your long-term proceeds and basis, or for each sale recorded there to pass its checks. A sale your answers place outside this return, a sale flagged as ordinary income, market discount, a qualified opportunity fund investment, or a collectibles or other special-rate gain, and a sale also recorded as a short-term sale are outside what this return computes. So is a sale with an adjustment you make yourself, unless the adjustment corrects a wrong basis the Form 1099-B reported; record that sale as a sale whose reported basis is wrong. A sale whose own proceeds or basis row is missing or differs from the sale, a sale that says it is of the other term, and a sale with a wash-sale loss disallowed in box 1g (record it as a code W sale) are also outside what this return computes.

> Schedule D line 8b, column (h), has no value yet. It is waiting for your Form 8949 box D proceeds, basis, and adjustments, including the column (g) correction of any sale whose reported basis is wrong, and your answers about those sales, or for each sale recorded there to pass its checks (the column (g) of a sale whose reported basis is wrong must equal the basis shown minus the correct basis, plus any wash-sale loss disallowed). A sale your answers place outside this return, a sale flagged as ordinary income, market discount, a qualified opportunity fund investment, or a collectibles or other special-rate gain, and a sale also recorded as a short-term sale are outside what this return computes. So is a sale with an adjustment you make yourself, unless the adjustment corrects a wrong basis the Form 1099-B reported; record that sale as a sale whose reported basis is wrong. A sale whose own proceeds, basis or wash-sale row is missing or differs from the sale, and a sale that says it is of the other term, are also outside what this return computes.

### KEEP — names a line or form

After the line names itself, the sentence names another line or form it is waiting for.

> Form 1040 line 11a is blocked because total income or Schedule 1 line 26 is incomplete or unavailable.

> Form 1040 line 11b is blocked because line 11a's adjusted gross income is incomplete or unavailable.

> Form 1040 line 20 is blocked because Schedule 3 line 8 is blocked.

> Form 1040 line 35a is blocked because an input it needs is missing, invalid, or (line 36) exceeds line 34.

> Form 1040 line 37 is blocked because an input it needs is missing, invalid, or (line 36) exceeds line 34.

> Form 1040 line 25b is blocked because an input it needs is missing or not yet closed. It is also blocked while a recorded sale's statement has no box 4 amount, and while it is unanswered whether a Form 1099-B shows box 4 withholding and no closed sale, other than a statement whose box 4 you already entered, with or without a sale. Check box 4 on every Form 1099-K and review any amount that lacks a matching statement.

### KEEP — records, amounts, or taxes

The sentence names the records, amounts, or taxes the calculation is waiting on.

> The taxable part of your Social Security benefits cannot be calculated because the Social Security benefit records, required income amounts, or worksheet answers are incomplete.

### KEEP — v117 blocked sentences

Core v117 replaces the blocked sentences that v116 still stored in the words the page skips. Each new sentence says the line has no value yet and names what it waits for. The older sentences stay classified above: the v93, v106, v108, and v109 probes still emit them.

> Credit Limit Worksheet A line 5 has no value yet. It is waiting for lines 3 and 4 of Credit Limit Worksheet A.

> The earned income credit has no value yet. It is waiting for your answers about whether you can claim the earned income credit, for line 6 of Worksheet A, for your investment income, for lines 1 and 3 of Worksheet A, for whether a qualifying child is present, and for the Earned Income Credit Table column to be completed.

> Form 1040 line 19 has no value yet. It is waiting for Schedule 8812 line 14, your child tax credit and credit for other dependents.

> Form 1040 line 24 has no value yet. It is waiting for line 22 and for your other taxes on line 23, including self-employment tax from Schedule 2, line 21.

> The additional child tax credit has no value yet. It is waiting for Schedule 8812 lines 17 and 20 and for whether Part II-B applies because you have three or more qualifying children and line 20 is less than line 17. When Part II-B applies, it is also waiting for line 26.

> Form 1040 line 33 has no value yet. It is waiting for line 25d (federal income tax withheld), line 26 (estimated tax payments), and line 32.

> Form 1040 line 34 has no value yet. It is waiting for line 33 and line 24.

> Schedule 8812 line 14 has no value yet. It is waiting for lines 12 and 13, for your filing status, for whether you can claim the child tax credit and the credit for other dependents, and for whether you have a Social Security number valid for employment, issued before the due date of your 2025 return (including extensions). On a joint return, if you do not have that number, it is waiting for whether your spouse has one that passes the same test (an ITIN does not). If you do have that number, it is waiting for whether, on a joint return, your spouse has a social security number, or an individual taxpayer identification number, issued on or before the due date of your 2025 return (including extensions).

> Schedule 8812 line 17 has no value yet. It is waiting for lines 16a and 16b.

> Form 1040 line 32 has no value yet. It is waiting for line 27a, for line 28 (the additional child tax credit), and for whether you claim the American opportunity credit, the refundable adoption credit, or any Schedule 3 Part II credit (Form 1040 lines 29 through 31).

> Worksheet A line 3 has no value yet. It is waiting for your adjusted gross income on Form 1040 line 11b.

> Worksheet A line 5 has no value yet. It is waiting for Worksheet A line 3, for the amount where the Earned Income Credit Table starts to phase out, and for the table column for your filing status and number of qualifying children.

> Worksheet A line 6 has no value yet. It is waiting for Worksheet A lines 2 and 3, for the amount where the Earned Income Credit Table starts to phase out, and for the table column for your filing status and number of qualifying children.

> Line 6d has no value yet. It is waiting for your filing status and for whether you lived apart from your spouse for all of 2025.

> The box 'You were born before January 2, 1961' has no value yet. It is waiting for whether you were born before January 2, 1961.

> The box 'You are blind' has no value yet. It is waiting for whether you are blind.

> The box 'Spouse was born before January 2, 1961' has no value yet. It is waiting for your filing status, for whether your spouse was born before January 2, 1961, and, if you file a separate return, for whether your spouse had no income, is not filing a return, and cannot be claimed as a dependent.

> The box 'Spouse is blind' has no value yet. It is waiting for your filing status, for whether your spouse is blind, and, if you file a separate return, for whether your spouse had no income, is not filing a return, and cannot be claimed as a dependent.

> Line 7b has no value yet. Whether you recorded any sale decides whether this box applies, so it waits for your answers about each kind of sale: short-term and long-term sales whose basis was reported to the IRS, and the proceeds of those sales; sales with a wash-sale loss; sales whose basis was not reported; short-term and long-term sales where the basis the broker reported is wrong (Form 8949 code B, box A or box D); and sales you received no Form 1099-B for. It also waits for your Exception 1 answers about whether Schedule D is required.
