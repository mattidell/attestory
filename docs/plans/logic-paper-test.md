# Logic first: paper test and what it changes

Tests the positions in `docs/domain/logic-of-findings.md` against two areas:
interest, which covers documents and completeness, and the child tax credit,
which covers facts about people's lives. Social Security numbers follow, because
they started the discussion.

"Today" was measured by running synthetic returns through the live coordinator
on core v1. "Under the model" is reasoning from the rules; nothing is built.

## Interest: Form 1040 line 2b

**The record.** One Form 1099-INT with $340 in box 1.

**With the two settings off (their default until step 2).** The line is blocked.
It publishes $340 only after eight separate completeness answers: Form 1099-INT
boxes 1, 3 and 10, Form 1099-OID boxes 1 and 5, Schedule K-1 box 5, interest
with no form, and bond premium adjustments.

**With both settings on.** The line publishes $340 with none of them.

**Under the model.** The line is $340. No question is asked.

| Finding | Origin |
| --- | --- |
| Box 1 is $340 | Reported |
| A payer exists and paid it | Implied by the statement |
| The other boxes on this statement are blank | Assumed: only box 1 was entered |
| The interest belongs to the person | Assumed: the statement is in their name |
| No other interest | Not mentioned, so not part of the total |

**What more information would change**

| Further fact | Effect |
| --- | --- |
| Another statement, or interest with no form | Adds dollar for dollar |
| Taxable interest over $1,500 | Schedule B is needed |
| Part of the interest belongs to someone else, or bond premium | Subtracts |
| Tax-exempt interest | Doesn't change this line, but goes on line 2a and can make Social Security benefits taxable |

**What the product can say.** "Taxable interest is $340, from Demo Savings Bank.
No other interest is on record. Any more would add to this line dollar for
dollar."

**Which questions go.** All eight above, and the other completeness questions
like them. There are 45 in the package. 41 ask about statements and amounts, and
29 of those name a single box. The other four ask whether a list of children or
relatives is complete.

**What this shows.** The engine can already do this. The change is mostly which
way the default points, and what the page says about it.

## Child tax credit: Form 1040 line 19

**The record.** A single filer with $62,000 of wages who lists one child.

**Today, with both settings on.** The $2,200 credit needs nine yes-or-no answers
about the child: claimed, relationship, under 17, lived with you, own support,
citizenship, joint return, Social Security number, and whether anyone else could
claim them. It needs six more about the filer and the return: Social Security
number, nonresident alien, whether someone can claim the filer, no other
dependents, over 65, and blind. The list of children also has to be confirmed
complete.

**Under the model.** Listing the child is enough, with birth dates for the child
and the filer.

| Finding | Origin |
| --- | --- |
| The child is claimed as a dependent | Assumed: the person listed them on the return |
| The relationship counts | Stated, by listing them as their child |
| Under 17 at the end of 2025 | Implied by the birth date |
| Young enough for the earned income credit | Implied by the same birth date |
| Lived with the person for more than half the year | Assumed |
| Did not provide over half of their own support | Assumed |
| Filed no joint return | Assumed |
| U.S. citizen, national or resident | Assumed |
| Social Security number is valid for work and was issued in time | Assumed |
| Nobody else is claiming them | Assumed |
| The filer is not over 65 | Implied by the filer's birth date |
| The filer is not blind, is not a nonresident alien, can't be claimed by anyone, and has a valid number | Assumed |

**What the product can say.** "Your child tax credit is $2,200 for one child.
This assumes the child lived with you for more than half of 2025, is a U.S.
citizen or resident, and has a Social Security number that is valid for work."

**What more information would change.** Each assumed finding can be corrected,
and each correction can remove the credit or move the child to the $500 credit
for other dependents. Two corrections open further questions, and only for the
person who makes them: someone else could claim the child, or the Social
Security number has a restriction.

**What already follows from something else**
- One birth date settles two age questions, the credit's and the earned income
  credit's. *Built.*
- Living in the United States with the person for more than half the year, which
  the earned income credit asks, implies the child tax credit's residency test.
  The reverse doesn't hold, because that test has no U.S. requirement.
- Listing no other dependent means none is on record. "Do you claim any other
  dependent?" is a completeness question in another form. *Dropped.*

### Two defects this found

Removing and reversing each input, question 7 of the logic review, turned up two
wrong results on the same record. Neither depended on the new model.

1. **Relationship "no" still gave $2,200.** No child tax credit rule read the
   relationship answer. The credit needs a qualifying child under section
   152(c) (26 USC 24(c)(1)), and that includes the relationship test. *Fixed.*
   The credit for other dependents had the same gap for a child, and is fixed
   too.
2. **Relationship missing gave $0 with no reason.** `rule.ctc-child.counts` ran
   once for each child who had a relationship answer, so a claimed child without
   one was never counted. *Fixed.* It now runs once for each child on the
   credit's own list, and waits for the relationship answer.

A third case was fixed by the single list of children. A child on the earned income
credit's list with no "claimed" answer wasn't on the child tax credit's list, so
that credit was $0. With one list, a listed child is taken to be claimed.

## Social Security numbers

The earlier design split two questions into seven. Under the model it is none.

| Finding | Origin |
| --- | --- |
| The person has a number | Assumed |
| It is valid for work and was issued before the due date | Assumed |

That satisfies the child tax credit, the senior deduction and the earned income
credit. The credits differ only for someone whose number has a restriction or
was issued late:

| Correction | Child tax credit and senior deduction | Earned income credit |
| --- | --- | --- |
| Issued on the due date | No | Yes |
| Issued after the due date | No | No |
| Card says "Not Valid for Employment", issued only for a federal benefit | No | No |
| The same card, issued for another reason | No | Yes |
| Either card, issued in time, and the person became a citizen or permanent resident by the due date | Yes, if before it (provisional) | Yes |

Before step 4 the child tax credit read the earned income credit's answers, so
it accepted a number issued on the due date, and a child's "Not Valid for
Employment" card issued for a reason other than a federal benefit. The earned
income credit's questions about the filer and spouse refused every such card.
Each credit now reads its own test, and the questions match the law.

The product holds these distinctions and asks about them only after a
correction.

## What the model changes

1. **Assumptions work without being turned on.** The two settings were off by
   default. With them off, the Stage 3 returns ask 100 to 108 questions before
   line 37. With them on, they ask 8 to 13.
2. **Facts about people can be assumed.** Package validation refuses a default
   on facts about a child or relative, and on identity attributes such as a
   valid Social Security number. The test becomes whether there is an ordinary
   answer. Amounts, filing status and elections still have none.
3. **An assumption is a finding of its own.** Today the result that used it
   records it. It should be on the record as its own finding, with its origin,
   its reason, and the date and time of the calculation that made it. The act
   that records a calculation already carries that time.
4. **A blocked line says what still follows.** Today it names what is missing.
5. **Birth dates replace age questions.** *Built.*

## Order of work

Each item is its own reviewed change, and each gets a logic review.

1. Fix the two child tax credit defects. *Built.*
2. Turn assumptions on by default, and drop completeness questions. *Built* for
   the 41 questions about statements and amounts. They are asked only when the
   person turns the assumption off. The four about lists of children and
   relatives move to step 4, because the same guard covers both.
3. Record an assumption as its own finding. *Built* for answers: each one is a
   finding about the return or about one person. A list assumed complete is still
   recorded on the result that used it.
4. Assume facts about people. Slices:
   - *Ordinary answers about children, relatives and the filer. Built.* The
     lists of children and relatives are assumed complete too. Whether a relative
     earned too much or was supported is still asked, because that is what the
     claim turns on (provisional).
   - *Social Security numbers. Built.* The child tax credit and the senior
     deduction share one strict test, and the earned income credit has its own
     looser one. All are assumed. "No" to the looser test means no to the strict
     one. "No" to the strict test leaves the looser one open, so it is asked.
     Left open: someone can record yes to the strict test and no to the looser
     one, which can't both be true. The product never asks for that pair, and
     doesn't yet refuse it. The two questions about a spouse's SSN or ITIN are the
     same fact and still have to be merged.
   - *Birth dates. Built.* A date of birth settles over 65, the earned income
     credit's 25 to 64, and a child under 17 or under 19. The app asks for the date
     and not for the ages. The old age answers still work, and one that disagrees
     with the date is a conflict. A child aged 19 or over is still asked about,
     because a student or a disabled child can qualify. A child under 19 is taken to
     be younger than the filer, and the page says so (provisional).
   - *One list of children in place of three. Built.* Nobody sorts the children or
     says whether there are other dependents: which credit each child counts for
     follows. A dependent under 17 with a number valid for work counts for the
     child tax credit, any other dependent child for the $500 credit, and a child
     who isn't a dependent for neither. A listed child is taken to be claimed
     unless a recorded answer rules it out. Each test is read only while the ones
     before it leave the answer open, so nothing about age, home or support is
     asked of a child who isn't claimed. Decided provisionally:
     - A child recorded as claimed who fails a dependent test waits, and the page
       shows the claim and the answer it contradicts. Changing either one settles
       it. A grown child the person supports is listed with relatives instead. A
       parent who claims a child under a Form 8332 release can't finish here yet.
     - A child with no SSN, ITIN or ATIN gets $0, not a question.
5. Let a blocked line say what still follows. Done as each topic below is reached.
6. Pass over every remaining topic for better representation (owner, 2026-12-24).
   In each: merge facts asked twice, have the app draw the legal conclusions it
   asks for today, split bundled questions, drop questions that can't change
   anything, and check that every answer that should matter does. Topics, in order:
   - *Foreign tax credit. Built.* 24 recorded answers became 7. What went:
     - Foreign tax from anywhere but Form 1099-DIV was four answers and is one.
     - Other credits on Schedule 3, lines 2 through 6, were five and are one. They
       matter to the Schedule 3 total and not to this credit.
     - Whether the income is passive follows from it all being dividends, and
       whether Form 1116 is required follows from the other answers.
     - Nobody is asked whether a tax is creditable, legally owed, or paid to a
       recognized country. The app asks whether any was paid to the four countries
       whose taxes don't qualify (Publication 514).
     - Carryovers can't be used in a year the credit is claimed without Form 1116,
       so they aren't asked about.
     - Deducting the tax on Schedule A is the other side of claiming the credit.
     Claiming the credit is still asked, because it is the person's choice. It is
     asked only when there is foreign tax and tax for it to reduce. Decided
     provisionally:
     - "No" gives a credit of $0. Before, it held up the whole return.
     - Foreign tax above the $300 or $600 limit, or an answer that fails a
       condition, waits and shows the choice beside that answer. Going without the
       credit always settles it.
     - Box 8 already names the country on each statement. Reading it in place of the
       question needs box 8 to be a choice from a list. *Planned.*
   - *Student loan interest. Built.* Whether a loan qualifies was already one
     assumed answer per Form 1098-E. New: when an answer means not all of the
     interest qualifies, or answers about the loan are missing or disagree, the page
     asks how much of box 1 does, and that amount settles the statement whatever the
     other answers say. What makes the deduction $0 is read first, so the loan can't
     hold it up: married filing separately, being claimed as a dependent, not owing
     the interest, no interest, or income past the end of the phase-out. Decided
     provisionally:
     - The entered amount wins over the answers about the loan, because it is the
       more exact statement. An amount above box 1 is asked about again.
     - Left open: a person someone else can claim is asked whether anyone did, even
       when the deduction is $0 anyway.
   - *Mortgage interest. Built.* How much of the interest qualifies was already one
     assumed answer per Form 1098. New:
     - When all of the interest on every Form 1098, with gambling losses, comes to no
       more than the standard deduction, the standard deduction follows and nothing
       about the loans is waited for or asked.
     - When only some of the interest qualifies, or the answers about a statement are
       missing or disagree, the page asks how much can be deducted, and that amount
       settles the statement.
     - Several statements count together when their balances in box 2 add up to no
       more than the debt limit. The app added nothing up before and always waited.
     Decided provisionally:
     - Two statements are taken to report different payments, not a copy or a
       correction of the same ones. The node says so.
     - An itemized total the person entered beside a Form 1098 was asked about. There is no
       such total now: each deduction is listed, and adds to the interest.
     - The app doesn't work out the Publication 936 limit itself. *Planned.*
   - *Form 1099-K. Built.* The entry at the top of Schedule 1 takes payments that were
     included in error or were for personal items sold at a loss. New: the page asks
     how much of box 1a that was. If it is less than box 1a, the page also asks how
     much is already on the return, and the two must add up to box 1a.
     The sixteen answers about a single sale still prove the amount, but aren't
     needed. Decided provisionally:
     - The entered amount wins over the details of the sale. An amount above box 1a is
       asked about again.
     - Neither amount is ever assumed.
     - Every Form 1099-K is recorded, including one for a business.
     - The amount already on the return is taken as given. The app doesn't check that a
       matching sale or other income is there.
     - Amounts that fall short of box 1a wait, because the return would leave income
       out without a word.
     - Left open: business income can't be entered here yet, so a statement with it
       keeps waiting. A personal item sold at a gain is entered as a sale without a
       Form 1099-B.
   - *Investment sales. Built.* Most sales already settled with no questions. New:
     - A loss carried over from 2024 is two amounts, short-term and long-term. Saying
       there is one used to stop the return, because the app worked it out from five
       lines of the 2024 return and asked for none of them. Those lines still work.
     - A sale that can't be used is named, with what is wrong and what to do.
     - An answer that stops Schedule D or Form 8949 is named: another source of gain, a
       gain taxed at a special rate, a digital asset, or a sale that needs another
       adjustment.
     - A personal item sold for more than it cost goes with sales that have no Form
       1099-B.
     Decided provisionally:
     - The carryover amounts win over the 2024 lines and over "I have none".
     - Entering only one of the two amounts asks for the other, or for the 2024 lines
       still missing if some are on record. It isn't assumed to be 0.
     - Box 4 of a Form 1099-B is assumed blank.
     - Left open: market discount, box 7 losses, other Form 8949 adjustments,
       special-rate gains and digital assets aren't worked out. *Planned.*
   - *What everyone is still asked. Built.* A single person with wages and a birth date
     was still asked three more things: about a Social Security election, about
     estimated tax payments, and about applying a refund to next year. Now they are
     asked nothing. New:
     - The lump-sum election isn't asked about. Nothing on record can have one: a Form
       SSA-1099 with an election can't be recorded here.
     - No estimated tax payments, and a refund paid out in full, are assumed $0.
     - A blank withholding box on a Form 1099-INT, 1099-DIV, 1099-R, 1099-G or SSA-1099
       is assumed to mean none.
     - Any answer that stops a line now shows on that line, with its question and a
       sentence saying the answer is what stops it. A test tries every yes/no question.
     Decided provisionally:
     - Estimated payments are the riskiest of these, because forgetting them loses the
       person money. The $0 is on the record like any other assumption.
     - Owing $1,000 or more after withholding is a sign that payments were made, so the
       amount is asked for then. See *Estimated tax payments* below.
     - Applying a refund to next year is a choice the person makes by entering an
       amount. Entering nothing isn't taken to leave it open.
   - *State tax refunds. Built.* Saying there was a refund stopped the return. New: the
     page asks whether the person itemized and deducted state income tax for the year
     the refund is for. "No" makes it $0. "Yes" asks for the taxable part, which goes on
     Schedule 1, line 1. Decided provisionally:
     - The entered amount wins over the answers.
     - Whether they deducted the tax is asked, not assumed. Something on record points
       to it, and a wrong guess would leave income out.
     - Two answers about whether there was a refund at all were still held. Each used to
       stop a different part of Schedule 1, and their question was the same. *Fixed* below.
     - The app doesn't work out the worksheet itself, because it needs six figures from
       the 2024 return.
   - *Filing status. Built.* Choosing head of household or qualifying surviving spouse
     asked a question holding three or five tests. New:
     - Choosing the status says the person meets its tests. That is taken as given when
       someone listed could qualify them: a child for either status, or a dependent
       relative for head of household. It is on the record as an assumption.
     - The question comes back when nobody is listed, when every listed child
       lived somewhere else, or when the person says they shared a home with their spouse
       in the last 6 months of 2025. "No" stops the status and says so.
     - A head of household is assumed to be unmarried, so the earned income credit
       doesn't ask. "I am married" asks whether they lived apart, with a counted child, and makes
       the credit $0 without one. Being treated as
       unmarried for the status doesn't carry over to the credit.
     - A listed relative who fails a dependent test is named with the answer that fails.
     - Married filing separately is no longer asked whether the spouse had no income and
       isn't filing. The ordinary answer is no.
     - Whether they lived apart all year is asked only with Social Security benefits on
       record, the only thing it changes.
     Decided provisionally:
     - A relative who isn't a parent has to live with the person. That isn't checked.
     - A separate return with a spouse 65 or older, or blind, who had no income loses a
       larger standard deduction unless the person says so.
   - *Estimated tax payments. Built.* No payments and no penalty were assumed even when
     a lot was owed. New:
     - The $0 is assumed only while withholding and refundable credits leave less than
       $1,000 owed, or no more than 10% of the tax. Those are the limits for the
       penalty. Past them, the page asks for the amount.
     - When withholding and refundable credits alone leave that little owed, no penalty
       can be due. Line 38 is then worked out as $0, not assumed.
     - The penalty is asked about only when the payments still leave more owed than the
       limits. The question no longer asks whether the person owes $1,000, which the
       app knows. It adds the $75,000 income limit for married filing separately.
     - Something being asked for is no longer also on the list of assumptions.
     Decided provisionally:
     - When payments bring the amount owed within the limits, they are taken to have
       been made on time. The assumption says so.
     - A "yes, I paid less" leaves line 38 blank and says the IRS will figure the
       penalty. The rest of the return is finished.
     - All refundable credits are subtracted from the tax before the 10% is taken. The
       instructions leave some in, so the app can ask when it needn't.
     - Left open: farmers and people who fish have a lower limit than 90%, and the
       question doesn't say so.
     - Left open: a person with a large refund who also made payments isn't asked. The
       $0 is on the list of assumptions.
   - *Adjustments to income. Built.* One question listed twelve adjustments, and a
     "yes" to it stopped the return with nowhere to put the amount. New:
     - Seven are amounts the person enters: educator expenses, the expenses of
       reservists, performing artists and fee-basis officials, a health savings account,
       a move under military orders, an IRA, an Archer MSA, and everything on lines 24a
       through 24k. Each is assumed $0.
     - A penalty for taking savings out early was an eighth. It is on the forms it comes
       from now, as its own topic below.
     - Nine yes/no answers went, one of them about line 24z, which the 2025
       instructions say to leave blank.
     - The amounts lower income on line 10, and also in the student loan phase-out and
       the taxable part of Social Security, which took them to be $0.
     - A deduction for self-employment, or for alimony, still can't be worked out. Each
       has its own question, and a "yes" says why it stops the return.
     Decided provisionally:
     - The amounts are taken as given, except that educator expenses over $300, or $600
       on a joint return, are asked about again. The questions name the form each amount
       comes from, and say to attach that form. The app doesn't produce it.
     - An IRA deduction beside Social Security benefits asked whether the two had to be
       figured together (Publication 590-A). *Fixed* below: the app does it.
     - A health savings account deduction above the most any return can take is asked about again.
       *Fixed* below. Left open: the box on line 20 for a separate return isn't filled in.
     - Left open: the three answers about self-employment are one question and should be
       one answer.
   - *Other taxes. Built.* The app assumed no Additional Medicare Tax and no net
     investment income tax, even on wages or income over the limits. New:
     - Net investment income tax is worked out from the interest, dividends, capital
       gains and income already on record. Nothing is asked while assumptions are on.
     - When box 1 wages are over the Additional Medicare Tax limit, or one Form W-2 has
       more than $200,000 in box 1, the page asks for boxes 5 and 6 of each form. So does
       entering a box 5, or a box 6 over $2,900. Those amounts give the tax, and what was
       already withheld for it on line 25c.
     - The question about other taxes no longer counts these two.
     Decided provisionally:
     - Box 5 can be over the limit while box 1 is not, because pay put into a retirement
       plan at work is only in box 5. It is taken to be within the limit, and the
       assumption about other taxes says so. Entering box 5 settles it.
     - What Form 8960 subtracts, such as investment interest and state income tax, is
       assumed $0. That can only make the tax too high, never too low.
     - The page says to attach Schedule 2 and Form 8959 or 8960. The app doesn't produce
       them.
     - Left open: self-employment, household employees, early withdrawals and the rest
       still stop the return.
   - *Tips, overtime and car loan interest. Built.* One question asked whether any of the
     three applied, and a "yes" stopped the return. New:
     - Each is an amount the person enters, assumed $0. One yes/no answer went.
     - The app applies the most that can be deducted and the reduction for income, and
       gives nothing for tips or overtime to a married person filing separately.
     - Income and filing status are waited for only when an amount is entered.
     Decided provisionally:
     - Whether a tip, an hour of overtime or a loan counts is decided by the person from
       the question. The app doesn't ask about the job or the vehicle separately.
     - Tips and overtime need a Social Security number valid for work. The answer already
       used for other deductions decides it. On a joint return where only one spouse has
       one, the question says to leave the other's amount out.
     - The vehicle identification number isn't recorded. The page says to write it on
       the form.
     - Left open: the old assumption reminded hourly workers to check for tips and
       overtime. An assumed amount can't carry a sentence yet. *Planned.*
     - Left open: income left out on Form 2555, Form 4563 or as Puerto Rico income is
       added back for the income limits. Nothing checks for it here.
   - *Credits that reduce tax. Built.* A "yes" to any other credit on Schedule 3 stopped
     the return. New:
     - Four were amounts the person entered: dependent care, education, retirement savings
       and home improvement. All are worked out now, as their own topics below.
     - The app applies the limit for tax, in the order of the lines, so the person doesn't
       need the tax first.
     - The credits come before the child tax credit, so they lower it and can raise its
       refundable part.
     - The question about other credits covers only what is left, and a "yes" says which
       credits the return works out.
     Decided provisionally:
     - The amount before the limit is taken as given. The app doesn't check income limits,
       ages or a separate return.
     - Solar panels and adoption still stop the return. They come after the child tax
       credit, and their limit depends on it (Schedule 8812, Credit Limit Worksheet B).
   - *Refundable credits and other payments. Built.* A "yes" to any of them stopped the
     refund. New:
     - Three are amounts the person enters, assumed $0: the refundable part of the American
       opportunity credit, the premium tax credit, and a payment made with a request for
       more time.
     - Social Security tax withheld above the limit was a fourth. It is worked out now, as
       its own topic below.
     - Entering only the refundable part of the American opportunity credit asks for the
       other part, because the two always come together.
     - A payment made with a request for more time no longer counts toward enough having
       been paid during the year.
     - A "yes" to what is left still stops the refund: adoption, fuel tax, and line 13.
     Decided provisionally:
     - The amounts are taken as given.
     - The limit is on box 3, which can be more than box 1 when pay goes into a retirement
       plan. Within the limit by box 1, none is assumed.
     - Paying back too much premium tax credit is on Schedule 2, and still stops the
       return through the question about line 17.
   - *What an assumption says. Built.* About eighty assumed answers and amounts were on
     the list by their internal names only. New:
     - Each has a plain sentence, such as "You received no tips you can deduct." Where
       forgetting it would lose the person money, the sentence says who should check it.
     - A test fails when something can be assumed without a sentence.
     - When another answer changes what is assumed, the usual sentence isn't shown.
   - *What a return rests on. Built.* The list of assumptions showed everything that
     could be assumed. A single person with wages saw 127 entries, one of them about a
     spouse. New: an assumption is listed only when a line, a form, or something still
     waiting read it. That person sees 65. Recording interest or a student loan brings in
     the assumptions about those. Decided provisionally:
     - While a line waits, the list has only what was read so far. It can grow once the
       question is answered.
     - Left open: 65 is still long. Many say that a kind of income or form isn't there,
       and could be one sentence that opens. *Planned,* with the page.
   - *Other pay. Built.* Form 1040 line 1 was only the wages on Forms W-2. Whether there
     was other pay was asked only beside Social Security, so other income was left out
     without a word. New:
     - Two amounts are entered, each assumed $0: pay for household work, and other earned
       income such as strike pay. Taxable dependent care benefits were a third, and are
       worked out now, as their own topic below.
     - Line 1z adds them up. Total income, the earned income credit, the child tax credit,
       Social Security and a dependent's standard deduction all read it.
     - The question about the rest is asked of everyone it matters to, and assumed "no" on
       the list: tips not on a Form W-2, Medicaid waiver payments, adoption benefits, and
       pay without Social Security tax withheld. A "yes" stops the return and says why.
     Decided provisionally:
     - Tips not on a Form W-2 stop the return, because they bring Social Security tax
       (Form 4137) that isn't worked out.
     - Pay for household work is left out of the test for Additional Medicare Tax.
   - *REIT dividends. Built.* One question covered every reason for the qualified business
     income deduction, assumed "none", and a "yes" stopped the return. Many ordinary index
     funds pay a few REIT dividends, so the assumption cost money. New:
     - Box 5 is entered on each Form 1099-DIV. A box left blank is assumed to be $0, on
       the list, and only when there is a form. With no form there is nothing to assume.
     - Box 5 can't be more than box 1a of the same form. That was written down and not applied in
       the app. *Fixed* below.
     - Line 13a is 20% of it, limited to 20% of taxable income without capital gain and
       qualified dividends (Form 8995).
     - Business and partnership income still stops the return and says why. The question
       about it has gone, as its own topic below.
     Decided provisionally:
     - Having dividends doesn't make the app ask about box 5. The amounts are usually small,
       and the list says to check.
     - The 45-day holding rule is left to the person, in the question.
   - *Self-employment. Built.* Three yes/no answers covered deductions only a self-employed
     person has: half of self-employment tax, a retirement plan, and health insurance. Five
     more covered income on Schedule 1, lines 2a through 6, but shared one question, so a
     "yes" didn't say to what. Now:
     - The three are gone. The deductions follow from having no self-employment, no farm, and
       no share in a partnership or S corporation, which are already on the list.
     - Schedule 8812, line 22 follows from the answer about other taxes, which covers
       self-employment tax.
     - Alimony received, a business, other gains, rental and Schedule K-1 income, and a farm
       are each their own question, with a sentence saying why a "yes" stops the return.
     Decided provisionally:
     - Owning more than 2% of an S corporation counts as a "yes", because it can bring a
       health insurance deduction with no income on Schedule 1.
     - A minister or church employee paid on a Form W-2 can owe self-employment tax, and
       deduct half of it, without a business. The business question counts that pay, and
       pay as a statutory employee, as self-employment.
     - Self-employment itself still isn't worked out. *Planned.*
   - *Medicare wages and tax on each Form W-2. Built.* Boxes 5 and 6 were entered as two
     totals for Additional Medicare Tax. The child tax credit recorded box 6 again, on each
     form, and never asked for it in words. Now:
     - Each box is recorded once, on its form, and the app adds the forms up.
     - Boxes 4, 5 and 6 each have a question, asked only when a tax or credit needs them.
     - Box 6 over $2,900 on one form means box 5 is over $200,000, even when box 1 is not.
       The app then asks for box 5 instead of assuming it is within the limit.
     Decided provisionally:
     - A form missing its box 5 waits once any other form has one.
     - Box 5 below box 1 still isn't questioned.
   - *Social Security tax withheld over the limit. Built.* The person added up box 4,
     subtracted $10,918.20, did it again for a spouse, and entered the result. Now:
     - The app works it out from box 4 of each Form W-2, counting at most $10,918.20 from
       any one form. The amount that was entered is gone.
     - On a joint return it is worked out for each spouse, so the app asks whose form each
       one is. That is a new answer about each form, asked only when it matters.
     - A couple with one form each has none, and box 4 isn't asked for. Neither is it when
       nobody with two forms has more than $176,100 in box 1.
     - With box 4 of every form on record and no more than $10,918.20 in all, nothing
       else is asked.
     Decided provisionally:
     - The limit is on box 3, which can be more than box 1 when pay goes into a retirement
       plan. Within the limit by box 1, box 3 is assumed to be too. That is its own answer:
       it is on the list only for someone with more than one form, and is asked when
       nothing is assumed.
     - When box 1 adds up to $88,050 or less, half the limit, box 3 is taken to be within
       it for that reason, and isn't asked about. Pay put into a retirement plan has yearly
       limits under the other half. Deferred pay outside those plans has none, so an
       answer about box 3 always comes first.
     - More than $10,918.20 from one employer is for that employer to give back. The app
       checks each form, not each employer. Two forms from one employer count as two.
     - For a railroad job, the question asks for the tier 1 tax from box 14.
   - *Penalty for taking savings out early. Built.* It was entered as one total, though a
     bank prints it in box 2 of Form 1099-INT or box 3 of Form 1099-OID. Now:
     - It is recorded on its form, and line 18 adds the forms up.
     - A box left blank is assumed to be $0, on the list, and only when there is a form.
     - When nothing is assumed, the question names the form that still needs its box.
     Decided provisionally:
     - Only a form with interest in box 1 needs the penalty box. One with only Treasury
       interest or a market discount isn't asked about it, and it can still be entered.
     - The penalty can be more than the interest, so it isn't checked against box 1.
   - *Business deduction. Built.* One question asked about income from a business, a farm, a
     rental, a partnership, an estate or a trust, and about a loss left over from before.
     The Schedule 1 answers already cover the income. Now:
     - The question is gone. Line 13a follows from having no self-employment, no farm, and
       no rental, partnership, S corporation, estate or trust income.
     - A business loss left over from 2024 doesn't lower the part for REIT dividends, so
       nothing asks about it.
     - A loss from REIT dividends or a publicly traded partnership does. It is an amount,
       assumed $0, and is on the list or asked about only beside an amount in box 5.
     Decided provisionally:
     - A business loss left over from 2024 still carries to a later year. With no business
       income the app doesn't keep track of it, or say to. Nor does it keep what is left of
       a REIT or partnership loss larger than the dividends.
     - A business loss this year would still allow the part for REIT dividends. The return
       stops for the business loss anyway, so line 13a stops with it.
     - A publicly traded partnership's loss held back earlier and allowed for 2025 also goes
       on Form 8995, line 7. It is partnership income or loss for 2025 as well, and an
       answer that there is some stops the return.
   - *Retirement savings credit. Built.* The person filled in Form 8880 and entered the
     result, though income and filing status decide most of it. Now:
     - The app works it out from what each person put in. Income is checked first, so over
       the limit nothing is assumed or asked.
     - What was taken out since 2023, and whether someone was a full-time student, come up
       only for a person who put money in.
     - Age comes from the date of birth, and being claimed as a dependent from the answer
       already used for the standard deduction.
     - The record can call an assumption into question. A Form 1099-R from an IRA asks what
       was taken out. An IRA deduction larger than what was entered asked what else was put in,
       until the IRA deduction was worked out from what was put in.
     Decided provisionally:
     - Someone who can be claimed as a dependent is taken to be claimed. Form 8880 rules
       out only a person who is. The dependent answer is one for both spouses, so on a
       joint return a "yes" about either gives neither the credit.
     - On a joint return what both took out counts against each, apart from years they didn't
       file together: see *Money a spouse took out*, below.
     - Pay put into a plan at work is in box 12 of Form W-2. The person added it up at
       first, and now it is recorded on each form, as its own topic below.
     - Income left out on Form 2555, Form 4563 or as Puerto Rico income should be added
       back before the income limit. Nothing checks for it here.
   - *Dependent care. Built.* The person filled in both pages of Form 2441 and entered two
     results, taxed benefits and the credit. Now:
     - The person enters what care cost, and box 10 on each Form W-2. The app works out
       which benefits are taxed and the credit.
     - Who needed care comes from the list of children and their dates of birth. Others who
       couldn't care for themselves are read only below two children.
     - On a joint return the app works out which spouse earned less, and asks whose each
       Form W-2 is only then. Earnings not on a Form W-2 are read only when the rest is
       under $6,000 and under the cost of care.
     - The record can call an assumption into question. Benefits ask what care cost, and
       care with no child listed asks who needed it.
     Decided provisionally:
     - What one Form W-2 has over $5,000 in box 10 is taken to be in box 1 already, as the
       employer must do.
     - On a joint return, household pay and other pay entered for both aren't given to
       either spouse. The question about the lower earner asks for them. When both earned
       the same on Forms W-2, it is about the one with less in box 10.
     - If the lower earner's other earnings make them the higher earner, the limit is the
       other spouse, so the return asks for that spouse's other earnings too. It doesn't ask
       when that spouse's Forms W-2 already cover the care or reach $6,000. For the credit, benefits that
       are taxed count as earnings first. *Planned:* with one child, $3,000 is enough. *Fixed* with
       disability pensions: it used their Forms W-2 alone, which could free expenses for
       too large a credit.
     - A married person filing separately gets no credit, though a few who live apart can.
       Their benefits are limited by their own earnings, not their spouse's.
     - Left open: care given in 2024 and paid for in 2025, benefits from a business of
       one's own, a plan with a lower limit, and the care provider's details on Part I.
     - Left open: months as a full-time student or unable to care for oneself count as
       $250 or $500 of earnings each. The person adds what is
       missing from that to the other earnings; the question says for whom and which months.
     - Benefits carried in from 2024 are read only when box 10 has an amount or care was
       paid for. With neither, they would be taxed, and the app doesn't ask.
     - Taxed benefits count as earnings for the credit, of whoever got them. They are split
       in proportion to what each spouse has in box 10, without what is in box 1 already.
       Benefits carried in from 2024 with
       nothing in box 10 go to the spouse who earned more, because nobody says whose they
       were.
   - *Education credits. Built.* The person filled in Form 8863 and entered two results that
     had to agree. Now:
     - The person lists each student with what was paid for them, and says whether the
       student was still in the first four years of college. The app works out both credits
       and how much is paid back.
     - Income and filing status come first. Over the limit, or on a separate return, nothing
       is read, asked or assumed.
     - The three less common tests (half-time in a program, four earlier years of the
       credit, a drug conviction) are assumed on record for each student, and only for one
       in the first four years.
     - Whether someone claims the person who files is the answer the student loan interest
       deduction already uses. It comes next, and a "yes" ends the matter: nothing more
       about a student is read. Nor is it for a student nothing was paid for.
     - Whether someone under 24 can have part paid back is asked one step at a time. A date
       of birth usually settles it.
     Decided provisionally:
     - The list of students is separate from the lists of children and relatives, because a
       student can be the person who files or a spouse. Nothing checks that a listed student
       is claimed on the return. A claimed child of 18 to 23 with
       nobody on this list now raises the question (*Fixed* below).
     - What was paid is one amount for each student, after scholarships and other tax-free
       help. The person takes those off. *Fixed* below.
     - Whether someone under 24 was a full-time student is asked, not assumed, since they
       may be the student on the list. It is its own answer: this form counts an online
       school and Form 8880 doesn't. The retirement savings credit still assumes they
       weren't a student. *Fixed* below: it asks.
     - Until income is known, both lines wait, even with no student listed.
     - Left open: a tax ID number for the student in time, a ban on claiming the credit
       after an earlier wrong claim, income left out on Form 2555, Form 4563 or as Puerto
       Rico income, and the school's details in Part III.
   - *Home improvement credit. Built.* The person filled in Part II of Form 5695 and entered
     the result. Now:
     - The person lists each improvement with what it was and what it cost. The app takes
       30% and applies the limit for each kind, the $1,200 limit together, and the $2,000
       limit for heat pumps and biomass.
     - Tax left after the credits above comes first. With none, nothing about the home is
       read, asked or assumed, because this credit isn't paid back or carried forward.
     - Whether something meets the energy standard is asked, not assumed. Many products
       don't, and it decides the whole credit.
     - Which home it was for, and that it wasn't part of building a new one, are assumed on
       record.
     - Electrical work counts only when something it could have been put in to run is on the
       list and counts. The list settles this, so it isn't asked.
     Decided provisionally:
     - Being new, meeting the standard and having the maker's product ID number are one
       question, because the maker's certificate answers them together. The number itself
       isn't recorded, and Form 5695 needs it.
     - The question about cost says when to include installation, and to take off what a
       utility paid. Nothing checks either.
     - What something was, and whether it meets the standard, are asked even when another
       answer already rules it out. So is the standard for electrical work with nothing it
       could run. Reading the other answers first would put two assumptions on the record
       for something that fails the standard.
     - Until the tax is known the line waits, even with nothing listed.
     - Left open: a home shared with someone on another return, a home used partly for
       business, a share of a condominium's costs, a couple with two main homes, costs
       covered by a subsidized energy loan, and electrical work put in a year before what it runs.
     - Solar panels, batteries and the rest of Part I still stop the return.
   - *Box 12 of Form W-2, for retirement plans. Built.* What someone puts into a plan at work
     is printed on the form, but the app asked them for one total that mixed it with IRAs.
     Now:
     - Each Form W-2 has its retirement plan amount from box 12. It is read, and a blank one
       assumed to be $0, only when income allows the retirement savings credit.
     - The question about other money put in leaves box 12 out. It is read only when box 12,
       less what was taken out, is under the $2,000 limit.
     - On a joint return the app asks whose form each one is only when box 12 has an amount.
       It is the same answer dependent care and Social Security tax use.
     Decided provisionally:
     - One amount for each form: the codes for retirement plans, added up. The person adds
       them. Under code G they count only a state or local government's plan, and leave out
       what the employer added.
     - After-tax money put into a plan at work isn't in box 12, so the question about other
       money covers it.
     - The other codes aren't recorded: health savings (W), adoption (T), Social Security
       tax not collected (A, B, M, N) and the rest. Each is planned with the topic that
       reads it.
     - With one spouse's form and a small amount, whose it is often can't change the credit.
       The app asks anyway.
     - The amount for other money put in used to include box 12. One saved before this
       change isn't corrected. The committed saved returns only have $0 there.
   - *A box without its form. Built.* A box entered for a form with no main amount, such as
     tax withheld with no wages, still counted, and the income was left out of the return
     without a word. Now:
     - The income line for that form waits and asks for the main amount, so there is no
       refund or tax due until it is entered or the box is removed.
     - The question says a form has another box entered but not this one, and that a form
       entered by mistake can be removed.
     - Line 3a waits too, since qualified dividends are part of ordinary ones. So do a
       taxable amount on Form 1099-R and benefits paid on Form SSA-1099 without the main
       amount.
     - It covers Forms W-2, 1099-INT, 1099-OID, 1099-DIV, 1099-G, 1099-R for an IRA, and
       SSA-1099. Where a form has several main amounts, any one of them will do.
     - Foreign tax paid on Form 1099-DIV, and tax withheld on Form W-2G, were already
       refused without their main amount. Form 1099-B can have tax withheld with no
       sale, which has its own question until the amount is entered.
     Decided provisionally:
     - The question says which kind of form and which box, not whose form it is. *Planned.* Box 12 had its own check
       for this, from the change before, and now uses this one.
     - A main amount of $0 is taken as given, beside any amount in another box.
     - The lines for tax withheld and for an early withdrawal penalty still show what was
       entered. The refund waits.
   - *Qualified dividends. Fixed.* Anyone with qualified dividends got no tax and no refund,
     with no reason given. Now:
     - The tax is worked out from boxes 1a, 1b and 2a of each Form 1099-DIV, and nothing more
       is asked.
     - An answer to "do you have capital gain distributions?" is gone. The line for tax needed
       it, and no question ever asked it. Box 2a already says it: with no sale and no Schedule
       D required, a distribution is the only capital gain there can be.
     - Someone who says they have another capital gain, such as one from a Schedule K-1, is
       stopped and told why. Before, that counted only when a sale was also on record, and
       otherwise the return finished without the gain. The page no longer says Schedule D
       isn't needed, or assumes box 2a is the only gain. With assumptions about capital
       gains turned off, the open questions come first, and this reason only after them.
     - A capital gain distribution that came with no Form 1099-DIV has to be entered as
       if it did. *Provisional.*
   - *Lines that wait and say nothing. Built.* A line can only give its reason when a question
     exists for what it waits on. Some had none, so the return stopped without a word. Now:
     - Rounding is assumed on record. The app has one way to do it, 50 cents and up goes up,
       and without that answer nearly every line was blank.
     - Schedule B asks about a foreign account and a foreign trust, and for the country only
       after a "yes". They are asked, not assumed, because the person signs to them. With
       $1,500 or less of interest and of dividends, and no interest passed on to someone
       else, nothing is asked.
     - An answer that an unusual situation applies says why the earned income credit stops.
     - A check finds any fact a line can wait for that has no question, and keeps the ones
       left on a list. It can't tell whether a question reaches the line that waits.
     Left open:
     - One unanswered Form 1099-K, or a Form 1098 with a blank balance, stopped the refund,
       and only its own card said what was missing. *Fixed* next.
     - Someone who says they have a foreign account or trust needs Schedule B whatever their
       interest. A "yes" below the limit was ignored. *Fixed* below.
     - The other half of line 7a, whether FinCEN Form 114 is required, wasn't recorded.
       *Fixed* below. *Planned:* line 7b takes "another country" without its name.
     - Schedule A needs seven answers that nobody is asked for, such as "no charitable
       gifts". Most people who itemize have some, so they can't be assumed. *Fixed* below.
     - A home loan linked to its Form 1098 is asked about on its own card. When it had no
       yearly balance limit, or no word that it is one continuing loan, the lines that wait
       said nothing. Nor did they when there was other debt on the home. *Fixed* below.
   - *A form that holds the refund is named. Built.* The code that finds a line's reason
     followed a child or a student to what was missing about them, but stopped at a
     statement, which has two names: who sent it, and its own. Now:
     - A line that waits on a Form 1099-K or Form 1098 names the form and asks its next
       question, one step at a time.
     - A Form 1098 with its balance in box 2 needs nothing more: the rest is assumed on
       record, as before. With box 2 blank, the page asks how much interest qualifies, or
       for the balance when the debt limit needs it.
     - Two answers that contradict each other are shown side by side in what the return rests
       on, as decided in Stage 2B. The lines that wait don't repeat it. *Provisional.*
     - *Planned:* two Forms 1098 linked to one loan ask about other debt, and a "no" doesn't
       settle them. The app then asks how much of each form's interest counts.
     - *Planned:* the balance in box 2 is asked for even when the loans are already over the
       limit without it.
     - Student loan statements keep their own sentences.
   - *Itemized deductions (Schedule A). Built.* The app took mortgage interest and gambling
     losses, or one total the person worked out. Schedule A was held back until the person
     declared that they had none of seven other kinds, and no question asked for that. Now:
     - The person lists each deduction with what it is and how much it was. The app applies
       the limits: medical costs above 7.5% of income, state and local taxes up to $40,000
       (less at high incomes, half on a separate return), and gifts up to 60% of income.
     - One assumption on record, that everything is listed, replaces the declarations. It
       names property tax, state tax, gifts and medical bills, because most people have one.
     - If everything listed, all of the mortgage interest and the gambling losses can't beat
       the standard deduction together, it is used. What each deduction is isn't asked then,
       and income isn't read.
     - Listed deductions add to a Form 1098 and to gambling losses. A total entered beside
       either one used to stop the return.
     - Schedule A comes with the return whenever itemizing is larger, and lists the amounts.
     - On a separate return, the standard deduction is $0 if the spouse itemizes. That they
       don't is assumed on record. Before, nothing said so.
     Decided provisionally:
     - The person applies four limits before entering an amount: the lower limits on some
       gifts (Publication 526), investment interest (Form 4952), a disaster loss (Form 4684),
       and mortgage interest with no Form 1098 (Publication 936). The questions say so.
     - The larger deduction is always taken. Someone can choose to itemize for less, which can
       help on a state return. That isn't offered.
     Left open:
     - State tax on Form W-2, box 17, is on a form the person has, and was typed in again.
       *Fixed* next.
     - Taxes deducted here can bring on the alternative minimum tax, which was assumed not to
       apply. *Fixed* below.
     - Foreign tax can be deducted or credited but not both. The question says so, and nothing
       checks it.
     - *Planned:* Form 1040 has a box to check when a spouse who files separately itemizes
       (line 12b). The app doesn't show it. Line 12c is for a dual-status alien, who gets no
       standard deduction either, and the app doesn't ask about that.
     - An answer that the spouse isn't filing a return settles that they don't itemize. Someone
       who says both isn't told that the two disagree.
     - Points in box 6 of Form 1098 were recorded there and not used, so the person listed them
       again. *Fixed* below.
     - *Planned:* lines 4, 5e and 14 aren't shown on the page. Someone whose $45,000 of taxes
       counts as $40,000 can find that only in the explanation.
     - Income left out on Form 2555, Form 4563 or as Puerto Rico income should be added back
       before the limit on state and local taxes. It isn't.
   - *State tax on Form W-2. Built.* State and local income tax is entered with the Form W-2
     it is on, and Schedule A takes it from there. New:
     - Boxes 17 and 19 are one amount, because Schedule A takes them together.
     - A blank box is assumed to be $0, on record, only when it could matter: when everything
       else that could be itemized and 20% of wages come to more than the standard deduction.
       The 20% is an estimate: state and city together normally withhold less, even from a
       bonus, but someone can ask for more. Someone single with $75,000 of wages and nothing else to
       itemize is told nothing about it. A larger amount counts once it is entered.
     - What a state requires for disability, unemployment, paid leave or supplemental
       workers' compensation insurance, in box 14, is added to the same amount, because it counts as income tax.
     - State income tax and sales tax are listed separately, and the larger counts. The person
       had to choose, and nothing checked that they hadn't entered both.
     Left open:
     - Property tax a lender paid may be in box 10 of Form 1098, or only on its yearly
       statement. It is listed like any other, and the question says where to look.
     - Someone who lists tax that is also on a Form W-2 has it counted twice. The question says
       to leave it out, and nothing checks.
     - A blank box is still assumed when property tax is already over the limit. It can't
       matter then.
     - Income tax and sales tax are added together to decide whether itemizing could matter,
       though only one counts. So a deduction's kind is sometimes asked for when it can't.
     - *Planned:* Schedule A has a box on line 5a to check when sales tax is used. The app
       doesn't show it.
     - About 55 other questions asked for forms "you or your spouse received". On a separate
       return the spouse's forms don't belong. *Fixed* next.
     - *Planned:* state tax withheld on Forms 1099 and W-2G is listed, not taken from the form.
   - *A spouse's forms. Built.* Every question that asks for forms, interest or losses now
     asks for the spouse's only on a joint return. Before, someone filing separately who
     answered as asked put their spouse's income and tax on their own return.
     Left open:
     - *Fixed* below: in a community property state, spouses who file separately each report half of some
       income. The app said nothing about it.
     - The IRS disagrees with itself about a spouse who was a nonresident alien when the person
       files separately. The Form 1040 instructions stop the earned income credit, and
       Publication 596 looks only at the person filing. The app follows the instructions.
     - A Form W-2 marked as the spouse's still counted on a separate return, and nothing
       pointed it out. *Fixed* below.
   - *Schedule A when only part of the interest counts. Built.* On a loan over the limit, or
     when someone else paid part, line 12e was right and Schedule A was held back with no
     reason, because the interest on Form 1098 didn't add up to the line. It now shows what
     the form reports, what counts, and what doesn't.
     Left open:
     - Points in box 6 of Form 1098 were still listed by the person. *Fixed* below.
     - *Planned:* Schedule 1 shows all the interest on Form 1098-E beside line 21, and doesn't
       say that a limit makes the line smaller.
     - *Planned:* when a schedule doesn't add up, it is held back with a code and no reason.
       This was the only known way for that to happen.
   - *A spouse's Form W-2 on a separate return. Built.* Someone who enters both spouses' forms
     and then files separately kept the spouse's wages. Now line 1a, line 25a and the lines
     after them wait, name the form, and say to remove it if it is the spouse's. Decided provisionally:
     - The form isn't left out for the person. Which answer is wrong, whose form it is or how
       they file, is theirs to say.
     - It uses only an answer already given. Nobody is asked whose a form is because of it.
     Left open:
     - A Form SSA-1099 marked as the spouse's was refused outright on a separate return, as an
       error and not a reason beside a line. *Fixed* below.
     - Other forms don't record whose they are, so a spouse's Form 1099 isn't noticed.
     - In a community property state, part of a spouse's wages can belong on a separate return.
       The app says to remove the form, which is wrong there. It is the same gap as above.
     - *Planned:* removing a Form W-2 means removing each of its boxes. Form 1099-K has one
       step for it.
     - Boxes on the spouse's form can bring up questions, such as what care cost, that go away
       when the form does.
   - *Linked home loans that waited and said nothing. Built.* A Form 1098 linked to its loan
     waits for the loan, and the loan often couldn't say why. Now, when nothing more specific
     explains the wait, the page asks the question that settles the form: how much of its
     interest can be deducted. This holds for any form, child or student a total waits on, if
     the rule itself names one such question and it isn't answered.
     Left open:
     - *Planned:* what the loan lacks, such as its yearly balance limit or that it is one
       continuing loan, is still asked only on its card. Answering that would settle a single
       form without any arithmetic.
     - With two forms on one loan and one balance blank, the balance is asked for along with
       the amounts, though the amounts settle it.
     - With assumptions about Forms 1099-K off, a form with no answers stopped lines 9 through
       34 with no reason. *Fixed* next.
     - *Planned:* Schedule A gives no reason of its own while line 12e waits. Line 12e does.
   - *One question at a time for a Form 1099-K. Built.* With assumptions about the form off,
     Schedule 1, line 10, asked two questions, one of them already answered or not needed yet.
     The lines after it asked nothing. Every line now asks the same one question, because
     the app follows the form's rule to the branch the return reached.
     Left open:
     - Box 4 of a Form 1099-K was asked for when it was blank. On every other form with tax
       withheld it is assumed to be $0, on record. *Fixed* next.
     - An amount already on the return that is more than box 1a is asked about again only
       after the other amount is given. Both have to be right, so neither question is wasted.
   - *Box 4 of a Form 1099-K. Built.* A blank box is assumed to be $0, on record, as on every
     other form with tax withheld. An older answer about the same box had that assumption,
     and nothing used it. It no longer does. An amount that can't be read, or that matches no
     form, is still asked about.
   - *Foreign accounts and trusts. Built.* Schedule B is needed for a foreign account or trust
     however little interest there is. Now:
     - With $1,500 or less of interest and of dividends, the app assumes there was none, on
       record, with one answer to change. Before, it assumed so without saying.
     - Above that, Schedule B's own two questions are asked as before. Once answered, they are
       used below the limit too, in place of the general answer.
     - After a "yes" to an account, the page asks whether FinCEN Form 114 is required, and for
       the country only if it is. The form asks in that order.
     Left open:
     - The app doesn't work out whether FinCEN Form 114 is required. The question gives the
       $10,000 test and points to the form's instructions.
     - *Planned:* a foreign trust can bring Form 3520, which the app only mentions, and larger
       foreign assets can bring Form 8938, which it doesn't.
     - A general "yes" beside two specific "no" answers doesn't bring Schedule B, and nothing
       says the answers disagree.
     - Interest passed on to someone else brings Schedule B, and the app then asks both
       foreign questions. The form needs them only above the limit or after a "yes".
   - *College costs for a grown child. Built.* With nobody on the list of students, the app
     assumed that nobody was in college. That is a poor assumption when a child of 18 to 23
     is claimed: from 19 on, the claim itself usually says they were a full-time student.
     Now the app asks "Have you listed everyone on your 2025 return who was in college?"
     and the credits wait. The question already existed. The costs themselves still show the
     list as assumed complete; the credits no longer rest on that alone. It is not asked over
     the income limit, on a separate return, when someone else claims the person who files,
     when the child is not claimed, or once a student is listed or the list is confirmed.
     Decided provisionally:
     - A child of 18 counts, although the claim does not need them to be a student. Many
       start college that year.
     - A child of 24 or older does not count: only a disability allows that claim.
     - A claimed child answered as not under 17, with no birth date on record, raises the
       question directly. The claim itself still has to be settled first: a child whose age
       answer is missing too is asked about, as the other lines already do.
     - The age answer does not say whether a child qualifies as a student or because of a
       disability, so a disabled child of 19 to 23 raises the question too.
     - Once one student is listed, a second grown child is not noticed. Nor is a student
       listed as a relative. The list is then assumed complete, on record, as before.
   - *Form 1098-T. Built.* The person worked out each student's costs after tax-free help
     and entered the result. The app could not say what it rested on, and the books rule
     differs between the two credits. Now, for each student:
     - Tuition and required fees come first (box 1), before any help is taken off. Then
       scholarships and grants (box 5). These two are asked, because the credit can be wrong
       by their whole amount and there is no ordinary case.
     - How much of a scholarship is counted as paying for room, board or other costs is a
       choice, when the scholarship allows it. It leaves more of the costs for a credit and is
       income of the student. A choice has no ordinary answer, so it is asked, but only when it
       can matter: less than $4,000 is left without it, course materials included, or
       less than $10,000 for the lifetime learning credit.
     - Two more amounts are assumed to be $0, on record: other tax-free help with tuition and
       fees (a 529 plan, an employer, veterans' benefits), and course materials beyond them.
       Course materials count for the American opportunity credit only, and are read only when
       less than $4,000 is left without them. Other help with materials is taken off there, so
       it never reduces the lifetime learning credit.
     - When help covers all the costs, nothing more is asked about the student, not even
       whether they were in the first four years.
     - Course materials are not read for a student known to be past the first four years.
       Someone else claiming the person who files ends everything, before the list of
       students is read.
     - The question about other income on Schedule 1 now names a scholarship that paid for
       room or board, since that is income of the student.
     Decided provisionally:
     - The app asks for the choice and says what follows from it. It does not work out which
       split costs the least tax, because the student's own tax can be on another return.
     - The $10,000 limit of the lifetime learning credit is shared by all students, and the
       choice is asked for each as if they were the only one.
     - Costs and help are added up for the year. The Form 8863 worksheet does it term by term,
       with nothing below $0. That differs only when help for one term is more than what was
       paid in 2025 for that term, such as a scholarship for a spring term mostly paid for in
       2024. The credit can then be too low, never too high. *Planned*, if it turns out to be
       common.
     - Answers that a student was below half-time, had four earlier years of the credit, or had
       a conviction also rule the larger credit out. They do not yet spare the questions about
       the first four years or course materials. That takes a rule for each, for a rare case.
     - A scholarship spent on books counts against the costs under either credit, although the
       lifetime learning credit does not count the books.
     - Assuming no 529 plan payment can overstate the credit; assuming no other course
       materials can understate it. Both are on record for each student.
     - Box 1 is what the school received. The question says to use it only when it matches
       what was paid, and to take off refunds.
     - When scholarships come to more than the costs, the rest is income of the student.
       *Fixed* next.
     - The school's employer number, and whether a Form 1098-T was received, are not asked.
   - *Taxable scholarships. Built.* A scholarship beyond tuition, fees and required books is
     income. The return had no line for it: a yes to "any other income" stopped the return, and
     the list of students could show such a scholarship without anything noticing. Now:
     - Schedule 1, line 8r is one amount for the person who files and their spouse on a joint
       return. $0 is assumed, on record.
     - It is asked when a listed student has more in scholarships than in tuition, fees and
       course materials, less what other help on record paid for, or when part of a scholarship is counted as paying for other costs.
     - It counts in total income, and as earned income for a dependent's own standard
       deduction. It is not earned income for the earned income credit or child tax credit.
     - The question about other income says not to count it.
     Decided provisionally:
     - The app does not know whether a listed student is the person who files, a spouse or a
       dependent, so it asks the amount and says a dependent's goes on their own return.
       *Planned:* saying who each student is. The amount could then be worked out, and the date
       of birth and dependent answers used for the student.
     - One student is enough to ask, so the list of students need not be complete.
     - An amount of $0 given for a student who is the person who files is not questioned.
     - The tax on a child's unearned income (Form 8615) is not built. A taxable scholarship
       that is not on a Form W-2 counts as unearned there, so it can matter for a student under
       24 who files.
     - Scholarships recorded for a student can include some that came in 2026. More than the
       costs is then a reason to ask, not proof of 2025 income.
   - *Other income. Built.* A yes to "any other income" on Schedule 1, lines 8a to 8z, stopped
     the whole return, for something as common as jury duty pay or a prize. Now:
     - The person lists each one: what it is, and the taxable amount. The kind decides the
       line: gambling without a Form W-2G (8b), canceled debt (8c), an Alaska Permanent Fund
       dividend (8g), jury duty pay (8h), prizes (8i), a hobby (8j), anything else (8z). Line 9
       adds them up.
     - Nothing listed is assumed to mean nothing, on record, like the other lists.
     - Gambling losses count up to all winnings, not only those on a Form W-2G.
     - The yes-or-no question remains for the lines the app does not support, and names them. A
       yes still stops the return, now at line 9, which would otherwise show a partial total.
     Decided provisionally:
     - The person enters the taxable amount of canceled debt. The exclusions (Form 982) are
       not worked out.
     - Jury duty pay given to an employer is a deduction the person enters with the other
       adjustments. *Planned:* asking for it with the pay.
     - "Something else" takes any description the person gives the entry. Nothing checks that it
       isn't pay for work or business income; the question says not to list those.
     - The unsupported lines are one question. Health savings account payments (8f) and
       digital assets (8v) are the most likely to be answered yes. *Planned.*
     - The amount is what puts an entry on the list, here as on every other list. A kind
       recorded with no amount was not counted or asked about. *Fixed* next.
     - The question kept its name when its scope narrowed. A "no other income" recorded before
       is still true. A recorded "yes" still stops the return until it is answered again.
   - *Entries started and not finished. Built.* A prize recorded with no amount was left out of
     the return, and nothing said so. The list was assumed complete although the record showed
     an entry it did not hold. The same was true of deductions, students, energy saving
     improvements, children and relatives. Now:
     - Each of those lists names the facts that describe one entry. An answer to one of them,
       for an entry with nothing in its first place (the amount, or for a person the claim or
       relationship), means that the list is not complete.
     - The lines that read the list wait, and the page asks for what the entry lacks, by the
       entry's name. It does not ask whether the list is complete.
     - A rule that only asks whether the list has anything on it waits too. An unfinished
       student may have a taxable scholarship, and an unfinished child may qualify for care
       costs.
     - A relative the person does not claim is asked nothing more.
     - For scholarships and the education credits, what already settles the line comes first:
       the amount itself, a confirmed list of students, or income over the limit.
     - It makes no difference whether the list was assumed complete or the person said so. The
       record contradicts both.
     - An entry that was removed keeps its description. It is not asked about, because the
       record says that it was removed.
     Decided provisionally:
     - To drop an entry that was started, the person takes back its description, or gives the
       amount and then removes the entry.
     - With a head of household status, an unfinished child brings up the general question about
       that status beside the child's own. Finishing the child settles both.
     - An unfinished entry is asked about before anything missing from the finished ones on the
       same list. The next question follows once it is settled.
     - Care costs can wait for an unfinished child who makes no difference, because another
       person already qualifies and the costs are under the limit for one. The line is late, not
       wrong, and finishing the child settles it.
     - The app does not know that a child and a relative with the same name are one person.
     - Statements (Forms 1098, 1098-E, 1099 and W-2) are not covered. Several lists share one
       statement, so which box is missing is a separate question. *Planned.*
     - A result worked out before an entry was started is not marked out of date by it. The next
       run waits. The app already treats other facts that a rule only counts this way.
   - *Solar and other clean energy. Built.* A yes to a credit for solar panels stopped the
     return. 2025 is the last year for the credit, and it is often the largest on a return. Now:
     - Solar panels, solar water heaters, wind turbines, geothermal heat pumps and batteries are
       kinds on the list of home improvements. The same questions serve, and the kind decides
       the part of Form 5695.
     - The credit is 30% with no limit but the tax. What is left carries to 2026 and is shown
       (line 16). It is worked out even with no tax, because it carries over. An amount carried
       over from 2024 is assumed to be $0, on record.
     - With no child under 17, the credits for children come off the tax first. With one, Credit
       Limit Worksheet B of Schedule 8812 decides: the part of the child tax credit that can be
       paid back gives way, and this credit takes that tax. It is worked out only when there is
       not enough tax for both.
     - Social Security and Medicare tax withheld are asked only for three or more children and
       earned income too low for the simpler amount to reach the most that can be paid back.
     - That amount now counts Additional Medicare Tax, here and on Schedule 8812, line 21, where
       it was missing.
     - Another credit the app does not work out would come off the tax first, so this one waits
       on that answer.
     - Four answers that stop a credit for children gave no reason on the page. They do now: a
       spouse with no Social Security number or ITIN (for a child or for another dependent),
       another tax on Schedule 2, and income the earned income credit does not cover.
     The whole of it matches a separate calculation on 400 random returns.
     Decided provisionally:
     - Whether a spouse has a Social Security number or ITIN was recorded twice, once for each
       credit for children. *Fixed* next.
     - A home fuel cell is not worked out. It has its own limit by size, and few homes have one.
       The question about other credits names it.
     - The person takes off rebates and the part used for business. Nothing checks either.
     - Two people who share a home and don't file together each enter what they paid.
     - The credit lowers the cost of the home for a later sale. Nothing says so yet.
     - The costs of all kinds are rounded together. The form rounds each kind, which can differ
       by $1.
     - A purchase of $0, or one already known not to count, can still bring up its other
       questions. None of them changes the credit.
     - With three or more children and a spouse with no number, the page can list four
       assumptions that make no difference, when the home improvement credit uses all the tax.
   - *One answer about a spouse's number. Built.* The question whether a spouse has a Social
     Security number or ITIN was asked twice in the same words, once for the child tax credit
     and once for the credit for other dependents. A no to one did not reach the other, so a
     couple could be given $500 for a dependent when neither credit is allowed. A yes did not
     always reach it either. Now one answer serves both.
     The review found the same gap on the other side. When only the spouse has a Social Security
     number valid for work, the person who files still needs a number for the child tax credit,
     and nothing checked it. It is checked now. Nor did an answer that someone has no number at
     all reach the assumption that their number is valid for work. It does now.
     Decided provisionally:
     - An answer recorded only under the retired question is not carried over. With ordinary
       answers assumed, a no there becomes an assumed yes, on record. There is no released
       version to upgrade from; one would need the answer moved.
     - A number valid for the earned income credit, one valid for work, and any timely number
       stay separate questions. They are different tests, for different credits.
     - After "no number at all", whether the number is valid for the earned income credit is
       asked where it matters, though the answer can only be no.
     - Answers that contradict each other, such as no number at all and a valid Social Security
       number, stop some lines with no reason on the page. *Fixed* next.
     - Other questions repeat. A state tax refund was asked about by two facts in the same
       words (*fixed* below). Whether a head of household was
       unmarried was asked in two opposite ways (*fixed* below).
       Seven answers about tax-exempt interest shared two questions between them (*fixed* below).
   - *Answers that disagree. Built.* A contradiction is usually caught when an answer is
     recorded: the app shows which earlier answers the new one would replace, and records it
     only once that is confirmed. Answers sent together that contradict each other are refused.
     If some are on record anyway, the page shows them together, but the lines they stopped gave
     no reason. They now say that not everything on record can be right, and where to see it.
     Decided provisionally:
     - A line that reads only some of the answers still shows its amount. The conflict is on the
       page.
     - Where a date of birth disagrees with an answer about age, both questions are shown on the
       line, as before. Where answers about a mortgage disagree, the line still asks how much
       interest can be deducted, because that amount settles it.
     - The check can be missed. Linking a loan to a form can bring two earlier answers into
       conflict, and the check looks only at the answers being recorded. The recorders for
       Forms 1098, home loans and student loans run it only when their caller asks them to.
       Decided provisionally: this stays as it is. An answer can be right and still bring two
       earlier ones into conflict: "we file jointly" makes the questions about a spouse apply.
       Refusing the right answer would be wrong. The page shows the two that conflict.
     - *Planned:* when answers about a student loan disagree or are missing, Schedule 1, line 21,
       says so, and the lines below it give no reason.
   - *One answer about a state tax refund. Built.* Two facts held the same answer, whether a
     refund, credit or offset of state or local income tax was received in 2025. Schedule 1,
     line 1, read both: "no refund" had to be on record twice before the line was $0, and a
     refund on either led to the next question. One is left. No saved return changed.
     Decided provisionally:
     - An answer recorded only under the retired question is not carried over. With ordinary
       answers assumed, a "yes, I had a refund" there becomes an assumed "none", on record.
       There is no released version to upgrade from; one would need the answer moved.
     - Entering a taxable amount settles the line, and "no refund" is no longer among the assumptions.
   - *Tax-exempt interest. Built.* Form 1040, line 2a, waited on seven yes-or-no answers that
     shared two questions. Three were about the amount: interest on a Form 1099-OID, interest on
     no form, and bond premium. A no stopped the line, though it only needed a figure. They are
     now two amounts: other tax-exempt interest, and bond premium. Each is $0 unless entered, as
     an assumption on record.
     The other four asked about Form 6251, Form 8814, and credits and deductions that count this
     interest. None of them changes how much interest there was. The Social Security worksheet and
     the earned income credit's investment limit already read the line, and the premium tax credit
     is an amount the person works out on Form 8962. The rest are now three questions, each read
     where it matters:
     - A child's interest and dividends reported on Form 8814 can add to lines 3a and 3b,
       Schedule D, line 13, and Schedule 1, line 8z. Those lines wait, and everything that reads
       them waits too, including Schedules B and 1. That covers the earned income credit, which
       asked about the form again and no longer does.
     - Other tax added on line 16, such as Form 4972, stops line 16. It used to stop only the
       total tax, and line 16 showed an amount that was too low.
     - The alternative minimum tax and the rest of Schedule 2, Part I, stop the total tax.
     No saved return's amount changed to another. Fifteen returns that turn assumptions off and
     leave answers out now also wait for the child's income. Seven of them used to show an amount
     on a dividend or capital gain line.
     Before, saying "yes, I file Form 6251" stopped line 2a and left the total tax standing.
     Decided provisionally:
     - Premium is one total for the year: bond premium, and acquisition premium on a Form
       1099-OID. That it can't be more than the interest on the same bond is in the question. The
       line only checked that it doesn't go below $0. *Fixed* below: more than all the interest is
       asked about again.
     - Answers recorded under the seven retired facts are not carried over.
     - Form 8814 is a choice, and choices are not assumed. What is assumed is that none was made.
       The person makes it by attaching the form, so with no form the law treats it as not made.
       It is on record and can be changed. Asking every parent would cost more than it finds.
     - Schedule D waits as a whole for the child's income. The foreign tax credit used to be $0
       whenever line 16 was $0. A tax on line 17 can leave something for it, so it waits then,
       unless the person declined the credit. With assumptions off, it asks about line 17 first,
       because the total tax needs that answer anyway.
     Left open:
     - Some credits wait for these answers when they would be $0 either way, such as the foreign
       tax credit with no foreign tax while line 16 is waiting.
     - The alternative minimum tax was assumed not to apply, though most of what Form 6251 needs
       is on record. *Fixed* below.
     - A test now fails if two facts are asked about in the same words. The lists of stock sales
       are the exception: one amount, asked the same way for each kind of sale.
   - *Whether a head of household was married. Built.* The earned income credit asked this in two
     facts with opposite meanings: "are you a married taxpayer" when a child counted, and "were
     you unmarried" when none did. Listing or removing a child changed which one was read, so an
     answer could stop counting. One is left: was the person still married at the end of 2025.
     It is assumed they weren't, on record, as before. When a person said they were married and
     shared a home with their spouse, a return with a child used to ask again. Now it says $0.
     Decided provisionally:
     - Whether the person lived apart from their spouse is still its own question, because the
       law asks it only with a child.
     - "We shared a home", with nothing about being married, asks whether they were married. It
       isn't taken as proof, though that answer only fits a married person.
     - An answer recorded only under the retired question is not carried over. A "no, I was
       married" there becomes an assumed "not married", on record, and the credit with it. There
       is no released version to upgrade from; one would need the answer moved.
     - A fact nobody could answer, left from an old rule format, is gone.
     The question about living apart no longer also asks whether the person was married. Someone
     who was not married can answer it either way, and nothing changes.
     - *Fixed* below: someone married filing separately who says they lived apart all year has
       already answered it. The app asked again, and didn't notice if the second answer disagreed.
   - *Alternative minimum tax. Built.* The app assumed nobody owed it. It is now worked out on
     Form 6251 from what is already on record: income, the standard deduction or the taxes on
     Schedule A, taxable refunds of tax, dividends and gains. It asks nothing new.
     Schedule 2, line 2, and Form 1040, lines 17 and 18, are shown, and the credits that are
     limited by line 18 use it.
     Decided provisionally:
     - Anything else that counts differently for this tax, such as an incentive stock option, is
       one answer, assumed to be none, on record. A no stops this tax and says why.
     - Credits to pay back in Part I of Schedule 2 are now a question of their own.
     - The larger of the standard deduction and Schedule A is still taken for the regular tax.
       Someone who owes this tax can sometimes pay less in all by itemizing for less. The app
       doesn't look for that.
     - The foreign tax credit, taken without Form 1116, comes off both sides of the form and
       changes nothing, because it is never more than the regular tax here. With Form 1116
       the two sides can differ. So with foreign tax on a Form 1099-DIV, this tax waits when
       there is more foreign income or tax that no such form shows, and when the tax on those
       forms needs Form 1116 and could make a difference. Going without the credit settles it. A small credit doesn't have to be decided
       first, because claiming it or not gives the same tax here.
     - When there would be tax to pay, it waits for the amounts on Schedule 2, lines 1a to 1y,
       which lower it. When there would be none, it doesn't ask.
     - A refund of property, sales or foreign tax is now a kind of its own in the list of other
       income, because it comes off here. It still goes on Schedule 1, line 8z.
     - Each printed line of the form is rounded to a dollar, not only the last. The worksheet for
       the regular tax on gains still rounds once at the end.
     Left open:
     - Interest from private activity bonds (box 9 of Form 1099-INT and box 13 of Form 1099-DIV)
       counts for this tax. The app refused a form that showed any. *Fixed* below.
     - Someone who files Form 2555 needs a different worksheet for line 16 as well as for this tax.
       This tax waited, and line 16 still showed an amount. *Fixed* below.
     - A foreign tax credit carried over from another year isn't worked out anywhere.
     - Form 6251 can have to be attached when no tax is due, for example with a foreign tax
       credit. The app asks for it only when there is tax.
   - *Private activity bond interest. Built.* Every Form 1099-INT with tax-exempt interest needed
     an answer that box 9 was blank or $0, and every Form 1099-DIV the same for box 13. A form
     with an amount there was refused, because the app had no alternative minimum tax to put it
     in. Each box is now an amount, $0 unless entered, as an assumption on record. What is
     entered counts on Form 6251, line 2g. No saved return's amount changed.
     Decided provisionally:
     - The amount is part of the tax-exempt interest on the same form. When it is more, the tax
       waits and names the box.
     - Bond premium on these bonds comes off box 9 for this tax too. The app holds one premium total
       for all tax-exempt bonds. With both on record it asks how much belongs to these, and doesn't
       guess: something on record points to it, and a wrong guess would change the tax. It doesn't
       come off box 13, because a fund has already taken its costs off.
     - Saying there is no tax-exempt interest on a Form 1099-INT settles box 9.
     - Interest on these bonds that no form shows is part of the "anything else" answer.
     - The same check was missing for other boxes that are part of another. *Fixed* next.
   - *Parts of ordinary dividends. Built.* Qualified dividends (box 1b) and section 199A dividends
     (box 5) are part of ordinary dividends (box 1a) on each Form 1099-DIV. The check was written
     down, but only the tests applied it. A form with more in box 1b than in box 1a moved income to
     the lower rates that was never there. Now line 3a waits and says the two boxes disagree, and
     line 13a waits for box 5. It is checked form by form, so another form's dividends don't hide
     it. Section 199A dividends are never qualified, so boxes 1b and 5 are checked together. An
     amount in either on a form with no box 1a asks for box 1a, even when another box is filled.
     No saved return changed.
     The first version put "no Form 1099-INT with box 9 left blank has an amount there" among
     everyone's assumptions, with or without such a form, and so had the topic before it. A rule
     that only looks for an entry now assumes nothing when there is none.
     Decided provisionally:
     - The amounts are kept as entered, and the lines wait. They are not refused, because either
       box can be the wrong one.
     - Two boxes that disagree by cents wait too. A payer's own form can't differ there.
   - *Income earned abroad. Built.* Someone who leaves out foreign income on Form 2555 takes it off
     on Schedule 1, line 8d, and works out the tax on the rest with another worksheet. The app does
     neither. It showed their full income, and a tax worked out on it, with no warning. Now, when
     Form 2555 is on record, the page asks whether it has an amount. With one, Schedule 1, line 9,
     waits, and so does everything after it. With none, nothing waits.
     Saved returns with an amount on the form now wait. Those that file it with none no longer do.
     Decided provisionally:
     - The question is the one the child tax credit already asked. It is read where the income
       comes off, and the special case in the alternative minimum tax is gone.
     - The app doesn't work out the amount.
     - The question covers both a left-out amount (line 45) and a housing deduction (line 50), which
       goes on Schedule 1, line 24j. The totals for both places wait on it.
     - Someone who files the form can't take the earned income credit, so that is $0 at once.
     Fixed on the way: taxable Social Security, line 6b, waited for income even with no benefits, or
     with all of them paid back.
     It is $0 at once now. That settled the line on 474 saved returns.
     Left open:
     - *Planned:* some income from American Samoa (Form 4563) and Puerto Rico isn't taxed either.
       Those answers are read only by a few credits and deductions, and nothing asks whether the
       wages entered already leave that income out.
   - *Foreign tax. Built.* The credit without Form 1116 covers foreign tax on interest too, in box 6
     of Form 1099-INT. The app never asked about it. One question also covered two facts: foreign
     income, and foreign tax, that no Form 1099-DIV shows. And with no foreign tax on a form, the
     credit was $0 with nothing on record to say why. Now:
     - Box 6 is an amount, $0 unless entered, and is added to box 7. The $300 limit ($600 on a joint
       return) is on both, to the cent.
     - Paying no other foreign tax is an assumption on record, for everyone. A yes to having paid
       some waits, and going without the credit settles it.
     - Other foreign income is asked about only with foreign tax on the forms, because it decides
       only whether Form 1116 is needed.
     Decided provisionally:
     - Going without the credit, or having no tax for it to reduce, settles it before anything else
       is asked. That settled the line on 836 saved returns that waited.
     - Foreign tax in box 6 needs taxable interest in box 1 of the same form.
     - The questions about the country, the 16 days and refunds cover both kinds of form. The 16 days
       are counted from different dates for a dividend and for interest, and the question says so.
     - The country in box 7 of Form 1099-INT isn't recorded. The page asks about the countries that
       don't count.
     - Cents are added before rounding. Box 7 used to be rounded alone.
     - Schedules K-1 and K-3 aren't recorded, so their foreign tax counts as tax no form shows. Some
       of it could be claimed without Form 1116. The app doesn't do that.
     - *Planned:* the most the credit can be is the tax on line 16 plus premium tax credit to pay
       back (Schedule 2, line 1a), which the app doesn't work out.
     - *Fixed* below: the same foreign tax could be listed on Schedule A and claimed as a credit. The
       question said it can't be both, and nothing checked it.
   - *Lived apart all year. Built.* Someone married filing separately with a child is asked whether
     they lived apart for the last six months of 2025, for the earned income credit. If they already
     said they lived apart all year, that is a yes, so the app no longer asks. If they say yes to the
     first and no to the second, the credit waits and says the answers can't both be right.
     Decided provisionally:
     - "No, not all year" settles nothing. The last six months, or a legal separation and living
       apart at the end of the year, is enough for the credit, so it still asks.
     - Recording an answer that disagrees offers to replace the other one. It offered to remove the
       filing status too, here and when an age answer disagreed with a date of birth. The status
       says which question applies, so now it stays.
     - The all-year answer counts only on a separate return, the only one its question is for. One
       left over from before the filing status changed says nothing.
     - Whether the two answers agree is checked only while the credit asks about living apart. Over
       the income limit, or without a child, they are both kept and nothing is said.
     - *Planned:* with no wages, or no Social Security number that counts, there is no credit
       whatever the answers, and the credit still waits when they disagree.
     - The other direction isn't used: "not the last six months either" means "not all year". That
       would save a question only for someone with Social Security benefits as well.
     Also, foreign tax on the forms that rounds to $0 no longer holds up the alternative minimum tax.
   - *A student on record. Built.* The retirement savings credit isn't for full-time students,
     and the app assumed nobody was one. It did so even for someone who had said, for the education
     credit, that they were a full-time student. Now it asks instead of assuming when:
     - the person has said yes to that question, or
     - a college student is listed and nobody else on record could be that student: no child, and
       no other relative who is or may be a dependent. A listed student is the person who files, a
       spouse or a dependent, so here it is one of the first two.
     Nobody is asked about being a student, or assumed not to be one, when there is no credit either
     way: no tax is left to reduce, or what was taken out covers what was put in.
     Decided provisionally:
     - It asks and doesn't conclude. The education credit counts online schools and this one
       doesn't, and a listed student may not have been full-time.
     - On a joint return with one student listed, once one of the two says they were a student, the
       list says nothing about the other, who is again assumed not to be. Two listed are both.
     - With a child, or a relative who may be a dependent, the assumption stands, on record. A child
       counts even when not claimed. Saying who each student is, planned above, would settle it.
     - A listed student who was below half-time still brings the question up.
     - So does a credit so small that it rounds to $0, with a few dollars left after withdrawals.
     - On a joint return, one spouse's credit can use up the tax that is left. The other is still
       asked, though the answer changes nothing. Few returns are that close to the limit.
     - *Planned:* what else was put into a retirement plan is still asked when no tax is left.
     - *Fixed* below: a taxable scholarship entered with nobody on the list of students suggests
       that someone was in college. The app assumed nobody was.
   - *Nobody listed in college. Built.* With an empty list of students the app assumed nobody was
     in college, unless a grown child was claimed. An answer about the person who files can say
     otherwise: a taxable scholarship, or a yes to being a full-time student for the education
     credit or the retirement savings credit. With one of those and nobody listed, both education
     credits now wait and ask "Have you listed everyone on your 2025 return who was in college?"
     Decided provisionally:
     - It is the question a claimed grown child already raises, under the same conditions: not over
       the income limit, on a separate return, or for someone a parent claims.
     - A spouse's answer counts only on a joint return.
     - Once one student is listed, nothing more is asked, even if it is someone else, while lists
       are assumed complete.
     - The full-time student questions also count farm training, which has no college costs.
     - With such an answer, the education credit that only reduces tax is $0 without the list when
       no tax is left for it. The one that can be paid back still waits. *Planned:* the same when a
       claimed grown child raises the question.
     - The retirement savings credit takes the tax the education credits leave, so it waits for the
       list too, unless there is none.
     - On a joint return the taxable scholarship is one amount for both. It stays when the return
       becomes one person's, and still counts as evidence, since nothing says whose it was.
     - A taxable scholarship also stops that credit's assumption that nobody was a student. Only the
       person's own or their spouse's goes on this return.
       On a joint return, once one of the two says they were a student, the scholarship is taken to
       be theirs, and the other is assumed not to have been one, on record.
     - The list is asked about even when no education credit could be paid back and there is no tax.
       Knowing that takes answers about support and living parents, which are asked only once a
       student is listed. One question about the list is fewer.
     - A scholarship can leave no costs to claim. The app can't tell until the student is listed.
   - *Foreign tax once. Built.* Someone who claims the foreign tax credit can't deduct foreign income
     tax on Schedule A as well. The app allowed both, because "another tax" covered foreign income tax
     and taxes that have nothing to do with the credit. Foreign income tax is now a kind of its own.
     It is deducted only when no foreign tax is claimed as a credit.
     Decided provisionally:
     - The rule covers all foreign income tax for the year that could be credited, not just the tax on
       the forms. Tax that can't be, such as tax withheld on shares held too short a time, could still
       be deducted beside the credit. The app doesn't work that out, and doesn't ask.
     - The person has already chosen the credit, so the deduction is $0 without a further question.
       Choosing not to claim it brings the deduction back.
     - A listed foreign tax waits for that choice only when a form shows foreign tax and the
       deductions, before any limit, come to more than the standard deduction. After limits the choice
       can still turn out not to matter.
     - A listed foreign tax larger than the forms show means tax that no form shows. With the credit
       claimed, or with the standard deduction, the app no longer assumes there is none, and asks.
     - When no form shows any and Schedule A is used, listing foreign tax settles that it is deducted
       and not credited. If the person says there is some that no form shows, they still choose.
     - An explicit "no other foreign tax" is taken as it is, even beside a larger listed amount.
     - The person gives one amount for the deductions on Form 8960. It counted even when Schedule A
       no longer deducted that much, or wasn't used. Now it is limited to what Schedule A deducts that could
       go with investment income, and is $0 with the standard deduction. That is every kind but
       medical costs, sales tax, mortgage interest and points, gifts and casualty losses. The question
       left out property tax, which counts too. The page doesn't say when less than the amount given
       counts.
     - "Real estate tax" says state and local. Foreign real estate tax can't be deducted, unless the
       property is held to make income. Then it goes under another tax.
     - The limit on state and local taxes doesn't apply to tax on property held to make income
       (26 USC 164(b)(6)). The app limits it with the rest, here and on Schedule A. *Kept,* because the
       Schedule A instructions put it on line 5b and don't mention the exception.
     - *Fixed* below: someone who went without the credit and itemized had to list the foreign tax on
       their forms again. The app already had it.
     - *Planned:* the page should say that a listed foreign tax was left out because of the credit.
     - *Fixed* below: the deductions for tips and overtime could be more than the person's pay. The
       questions said what counts, and nothing checked.
   - *Tips and overtime beside pay. Built.* Someone paid $3,000 could deduct $12,000 of tips, or of
     overtime, with nothing said. Tips are part of pay. Only the extra half of time-and-a-half counts
     as overtime here, which is a third of that pay. When tips are more than the wages on Form 1040,
     line 1z, or overtime more than a third of them, the app now asks whether the amount is right.
     Decided provisionally:
     - It asks and doesn't refuse. Pay for health insurance or a retirement plan can leave wages
       below the tips, and overtime from an earlier year can be paid alone.
     - The person confirms by entering the amount again, so what is confirmed is that amount and no
       other. A corrected amount that is still unusual is asked about again. There is no "no" to
       record: the amount is corrected instead.
     - The comparison is for the whole return, not for each job or each spouse.
     - It is asked only when there would be a deduction.
     - Someone who enters all their overtime pay, and not the extra half, is noticed only when it is
       more than a third of their wages.
     - *Planned:* with nothing assumed, a person filing separately is asked for both amounts, and one
       over the income limit about their Social Security number, though neither gets a deduction.
     - *Fixed* below: an IRA deduction could be more than the limit or the person's pay.
     - *Fixed* below: unused dependent care benefits could be more than the benefits.
   - *IRA deduction. Built.* The app asked for the last line of a worksheet, so the person did the
     worksheet. It already had the income, filing status, dates of birth and pay the worksheet uses.
     Now each person says what they put into a traditional IRA, and the app works out the rest: the
     most allowed for the year by age, the limit for income, and the limit for pay.
     - Whether a retirement plan at work covered them, or their spouse, is asked only when it can
       change the deduction. So is a missing date of birth.
     - The retirement savings credit counts the same money. It used to ask for it again, and to
       question an answer that was smaller than the deduction.
     - With Social Security benefits the two amounts seem to depend on each other. Publication 590-A
       gives an order: benefits taxed as if nothing were deducted, then the deduction, then the
       benefits for the return. The app follows it. The old question whether the two had to be
       figured together is gone.
     Decided provisionally:
     - More than the most allowed, or than the pay on the return, waits. The question states both
       limits. Money taken back out by the due date is left out, so an ordinary mistake can be fixed.
       A real excess brings a tax the app doesn't work out.
     - Pay is Form 1040, line 1z, without dependent care benefits and other earned income. When that is
       too little, the app asks about the contributions again, and beside them how much other pay counts,
       such as nontaxable combat pay or a graduate stipend. Deferred pay in box 11 of Form W-2 doesn't
       count, and isn't recorded.
     - Someone no plan covers has no limit for income, so nothing about income is read for them.
     - The retirement savings credit rounds pay put into plans on its own, and an IRA with everything
       else. The question about everything else mixes two lines of Form 8880, so cents can move that
       credit by a dollar.
     - On a joint return pay is compared for both together. A higher earner who put in more than they
       earned themselves isn't noticed.
     - Roth contributions share the yearly limit. The question says so, and nothing checks it.
     - Savings bond interest on Form 8815, adoption benefits and a taxable pension count toward the
       income limit. If the person says there is any, the deduction waits when a plan covers someone,
       because the amounts aren't recorded.
     - The whole amount allowed is deducted. The choice to deduct less isn't offered.
     - *Fixed* below: what isn't deducted goes on Form 8606, which can also change how much of an IRA payment
       is taxed. The app said neither.
     - Box 13 of Form W-2 shows whether a plan at work covered someone. The question points to it, and
       box 12 now settles most of them, below.
     - *Planned:* the savings credit asks whose Form W-2 it is even when both spouses are already at the
       limit.
   - *Entered amounts with a hard limit. Built.* Every amount entered for the whole return was
     compared with what the record or the law allows. Four had a limit that nothing applied:
     - A health savings account deduction above $9,550 for one person, or $10,600 on a joint return.
       One person can have family coverage and $1,000 for being 55 or older. Two spouses can each have
       self-only coverage and the $1,000.
     - Dependent care benefits that went unused above what box 10 of Form W-2 shows, without what is
       already in box 1. What was carried over from 2024 was used, so it can't go unused as well. The
       app took the difference as $0, and that could make the credit too large.
     - Bond premium above the tax-exempt interest it comes off, though the question says not to.
     - Other tax-free help above the tuition and fees it paid, for one student.
     All are asked about again, and the questions state the limit.
     Decided provisionally:
     - The health savings limit isn't split by kind of coverage or age. The question gives the parts.
     - The limits are exact to the cent. Each is applied only when its amount is read: no bond premium
       without tax-exempt interest, no unused benefits without box 10.
     - Until an impossible premium is corrected, the earned income credit waits with line 2a, even when
       income alone rules the credit out. Line 2a needs the correction anyway.
   - *Foreign tax on the forms, deducted. Built.* Someone who itemizes and goes without the foreign
     tax credit can deduct the tax on their Forms 1099-INT and 1099-DIV. They had to list it again on
     Schedule A, and lost the deduction without a word if they didn't. Now it is deducted from the forms.
     Decided provisionally:
     - Listed foreign tax means tax that isn't on those forms, and the question says so. With tax on
       the forms as well, a listed amount counts only when the person says they paid some that no form
       shows. If they say they didn't, it is the same tax and isn't counted twice.
       If they say they did, everything listed counts, so the question tells them to leave out the tax
       on the forms unless some was refunded.
     - Any listed foreign tax is now tax the forms don't show. With the credit claimed, that asks whether
       there is some, where only a larger amount than on the forms used to.
     - If some of the tax was refunded, none of it is deducted from the forms, because the refund isn't
       recorded. The person lists what is left, and the question says so.
     - Tax under half a dollar gives no credit, so it is deducted whatever the person chose.
     - *Planned:* when a listed foreign tax is left out as the same tax, Schedule A should say so.
     - Tax recorded so far decides whether itemizing could be worth more. The lists of forms have to be
       confirmed only when it could. When it could and the credit is declined, they have to be complete
       even if they show no foreign tax so far.
     - That first look adds up everything, exact to the cent, and may count the same tax twice. Close to
       the standard deduction it can ask what a deduction is when the answer won't matter. It never
       leaves one out.
     - Schedule A shows the tax from each kind of form as a part of its own.
     - The credit is still suggested, because it usually lowers tax more. The app doesn't compare.
   - *Points on Form 1098. Built.* Points in box 6 were recorded with the form and then had to be
     listed again on Schedule A, and were lost if they weren't. Now they are deducted from the form,
     and only points on no form are listed. Decided provisionally:
     - Nothing more is asked about them. A lender reports only points that were paid to buy the main
       home and meet the tests for deducting all of them that year. Spreading them over the loan is a
       choice the app doesn't offer.
     - When only part or none of the interest on the form counts, the app asks how much of the points does.
       A share of them would be wrong: the lender already leaves out points on a loan over the limit,
       and interest can be cut for reasons that have nothing to do with points.
     - An answer about the points comes first, and can settle the standard deduction before anything
       is asked about the interest.
     - Box 6 left blank is assumed to be $0, on record, for everyone with a Form 1098. That holds with
       the standard deduction too, because points could make itemizing worth more.
     - Nobody is asked whether every box 6 is recorded. The list of Forms 1098 is the only list, and
       each form's box 6 is entered or assumed to be $0.
     - Points need box 1 of the same form, even at $0, because the answers about the loan go with it.
       Points left behind by a form that was removed ask for either box, so $0 in box 6 settles it.
     - With $0 in box 1, such as a loan closed in December, points count unless something on record
       points away from an ordinary loan to buy the home, or the loans together are over the limit.
       Then the amount is asked for, because the
       answers about interest don't say who paid the points.
     - Someone who had listed the points under the earlier wording would count them twice. No version
       with that wording was released, so nothing is migrated.
   - *A plan at work, from Form W-2. Built.* The IRA deduction asked whether a retirement plan at work
     covered the person, even when box 12 of their Form W-2 showed pay they had put into one. Now that
     is taken to mean the plan covers them. Decided provisionally:
     - It is an assumption on record, not proof. Box 12 also shows pay put into a 457(b) plan, which
       doesn't count, and the app records one amount for all the codes. What the person says comes first.
     - It is made only when it can change the deduction.
     - On a joint return the form has to be marked as one person's. Otherwise the question stays, because
       it settles more than asking whose form it is.
     - $0 or a blank in box 12 says nothing. A pension, or money only the employer put in, isn't there.
   - *Form SSA-1099, checked like any other form. Built.* A spouse's form on a return that isn't joint,
     or boxes that don't agree, stopped the whole return with an error the page never explained. A
     couple who switched to filing separately lost everything. Now only the lines that use the form
     wait, and they name it and say what to do. Decided provisionally:
     - It works as it does for Form W-2: the form isn't left out for the person, who says which answer
       is wrong.
     - Box 5 has to be box 3 minus box 4. The three are entered as the form shows them, so a
       difference is a slip in one of them.
     - Tax withheld waits only for a form that withheld some, and only for whose it is. The other boxes
       don't change it.
     - With box 5 missing, line 6a asks for it and the tax withheld still counts, as for any other form.
       *Planned:* with several forms, line 6a doesn't say which one it means.
     - More repaid than paid in the year is still not worked out. The question says so.
     - The check was Python and is now a rule, so the answer it waits for can be shown.
   - *Nothing sold. Built.* A return with one job and no sales rested on 72 statements, and 13 were about
     sales and capital gains. Most say the same thing. Now one does: no capital gains or losses besides
     what box 2a of Form 1099-DIV shows, and nothing sold that goes on Form 8949 or Schedule D. A plain
     return rests on 63. Decided provisionally:
     - It holds only when no sale is recorded and nothing the person said points to one. With no sale
       recorded, an answer that there was a loss, a wrong basis or a sale on Form 8949 is never covered over.
     - Every amount from a sale is then $0, and no other statement about sales is read, assumed or asked.
     - Boxes 2b, 2c and 2d, and a gain put off through a qualified opportunity fund, can matter without a
       sale. They are read when a fund paid a capital gain in box 2a.
     - A sale list nobody has confirmed doesn't hold a return where nothing was sold.
     - A recorded sale already means Schedule D is needed, so it is no longer worked out from four statements.
     - A sale, gain or loss the person spoke of but hasn't recorded holds the return and names that answer.
       Before, saying something goes on Form 8949 could still give $0.
     - A gain put off through a qualified opportunity fund, or an amount in box 2b, 2c or 2d, now holds a
       return with a recorded sale too. The amount isn't known.
     - With assumptions turned off, a sale list confirmed as empty waits with the rest for the one
       statement. *Kept,* because the return needs that answer anyway, and it settles every list at once.
     - It covers losses as well as gains, and a gain from a Schedule K-1, an installment sale or the like.
     - Kept apart, because selling nothing doesn't settle them: a loss carried over from 2024, digital
       assets and qualified opportunity funds, Form 4797, and tax withheld on a Form 1099-B with no sale.
   - *What the person said against the sales on record. Built.* One recorded gain was taken to answer for
     everything the person said about sales. Decided provisionally:
     - An answer that there was a loss needs a recorded sale that brought in less than its basis, before a
       wash-sale loss is disallowed, or a loss carried over from 2024. A small loss inside a larger gain counts.
     - An answer that something goes on Form 8949 needs a recorded sale of a kind that does. A sale reported
       straight on Schedule D is not one.
     - Otherwise the return holds and names the answer, and so does a gain put off or an amount in box 2b, 2c
       or 2d. Every such answer is named together, and neither Schedule D nor Form 8949 is filled in over one.
     - An answer that some sale isn't of a kind this return handles points to a sale, so it holds a return
       with none recorded. Before, a line could settle over it.
     - One recorded sale of the right kind is enough. The app can't tell whether there was a second.
     - Having no qualified opportunity fund doesn't settle whether a gain was put off. A gain a fund paid in
       2025 can be put off by investing in 2026. *Kept apart.*
   - *Statements that can't change anything on this return. Built.* A plain return rested on 63 statements,
     and some of them could not change it. It rests on 59. Decided provisionally:
     - The income limit on the child tax credit and the credit for other dependents is worked out only when
       there is a credit to limit.
     - Income excluded as from Puerto Rico or American Samoa matters to everyone, but not because of that
       limit. It takes a share of the standard deduction with it, and of itemized ones that belong to no
       particular income (Publication 570). That isn't worked out here, so line 12e now holds and says why.
       Before, only the unneeded limit held the return.
     - Form 2555 still matters to everyone, because income left out on it lowers total income. The statement
       about the less common parts of Schedule 1, line 8, always covered it, and now says so. An amount
       entered for other adjustments could hold its housing deduction (line 50), so that is stated then.
     - Whether to claim the foreign tax on the forms is a choice only when a form shows some.
   - *The earned income credit out of reach. Built.* A parent earning $60,000 rested on answers about a child
     that only this credit reads, though it can't be had at that income. Decided provisionally:
     - The income limit rises with the number of qualifying children, up to three. When adjusted gross income
       is over the limit for as many children as are listed, the credit is $0 and nothing about them is read
       for it (26 USC 32(b); Form 1040 instructions, line 27a, Step 1). Worksheet A, line 2, is a table amount
       for earned income alone, so it can still read them when only other income is over the limit.
     - A listed child who turns out not to count can only lower the limit, so the answer holds either way.
     - Two pairs of questions about a child look alike and are *kept apart:* living with you, and living with
       you in the United States; and a Social Security number for each credit. One answer implies the other
       in one direction only.
   - *No figure over an answer that undercuts it. Built.* Several places showed an amount though something the
     person said, or was never asked, could change it. Decided provisionally:
     - The child tax credit, the credit for other dependents and the American opportunity credit now each
       state that the credit was never reduced or denied for an earlier year, or has been allowed again since
       (26 USC 24(g) and 25A(b)(4)). An answer that it was holds the credit and explains Form 8862 and the
       bans, which run from the year of the claim. It is read only when an amount is left to use, against tax
       or paid back.
     - The education credits and the deductions for tips, overtime, car loan interest and people 65 or over
       shrink with income, and excluded territory income counts in it (26 USC 25A(d)(3), 224(b), 225(b),
       163(h)(4) and 151(d)(5)). They wait when some is excluded and an amount is left.
     - An answer that a sale isn't of a kind this return handles holds line 7a, Schedule D and Form 8949 unless
       a sale it could be about is recorded. Two of the three questions are about every Form 8949 sale.
   - *Income divided with a spouse, and IRA money already taxed. Built.* Two rules of law could change the
     income on a return and the app mentioned neither. Decided provisionally:
     - In a community property state, spouses who file separately each report half of the income that belongs
       to both (Publication 555). A separate return is asked about it and assumes nothing, because so many
       people live in those states that neither answer is the ordinary one. On any other return it is assumed
       and stated, since it can still happen after a divorce during the year (even for someone who then
       married again and files jointly), for a head of household who is still married, or for registered
       domestic partners. An answer that it is divided holds total income and explains Form 8958.
       The lines that repeat the person's forms, such as wages and tax withheld, still show the full
       amounts, and it says so.
     - Money put into an IRA without a deduction isn't taxed again when it comes out (26 USC 408(d), Form
       8606). With a withdrawal, the return states that none of the money was already taxed. It asks when
       money was also put in for 2025. If some of that isn't deducted, an answer that none was taxed can't be
       right unless the money went in during 2026 or its owner took nothing out of their own IRAs. The return
       then asks that. An inherited IRA is looked at by itself, because its basis stays separate (Publication
       590-B). A spouse's contribution counts only on a joint return.
     - Schedule 1, line 20, now says that what isn't deducted goes on Form 8606. It said "The amount you
       entered", which has not been true since the deduction was worked out.
   - *One question about sales that need another adjustment. Built.* Four questions asked whether every Form 8949
     sale is of a kind this return handles, one for each kind as it was added. A "yes" to any of them let
     every line through, so a "no" to another could be passed over. Decided provisionally:
     - One question replaces them: does any sale need an adjustment other than a wash-sale loss or a correction
       of the cost on a Form 1099-B? It is about the whole return, not each sale, because one such sale already
       stops Schedule D. "Yes" always stops it, whatever is recorded.
     - It is assumed no and stated when a sale goes on Form 8949. With nothing on Form 8949 it isn't read.
     - A wash sale goes on Form 8949 too. Schedule D lines 1b and 8b never read any of these answers, so an
       answer that nothing goes on Form 8949 beside a recorded wash sale still gave a tax. Now they stop there.
     - A recorded sale counts even beside an earlier "no" to having sold that kind.
     - Whether a sale was entered twice is no longer part of a question. A sale on two groups of a Form 1099-B
       is still caught. No other form asks whether it was entered twice.
     - The subtotals no longer wait on the answer. They only add recorded sales up, and the lines that take them ask.
     - An old saved answer carried over only when it was about every sale recorded and no broader answer said
       otherwise. No amount on a saved return changed and none lost its tax. Some returns with everything
       answered now fill in lines, and some that contradict themselves or leave the question open hold more.
     - *Planned:* a recorded sale should settle whether anything goes on Form 8949 even when nothing is assumed.
     - *Planned:* codes with no adjustment in dollars: a wrong basis on a Form 1099-B that didn't go to the IRS
       (B), a wrong holding period on the form (T), and a collectible sold at a loss (C). The amounts are right
       and the code in column (f) is missing.
     - *Planned:* a mark on the sale itself, as a sale reported with its basis already has, so that the page can
       name it.
   - *A Form 1099-R for an IRA as payers fill it in. Built.* The app took the form only with box 2b, "Taxable
     amount not determined", unchecked, box 2a equal to box 1 and code 7. The IRS tells payers to check box 2b
     for an ordinary IRA withdrawal, because they don't know what is taxed (2025 Instructions for Forms 1099-R
     and 5498, box 2a). So the usual form was refused, and a person who left it out got a tax without it.
     Decided provisionally:
     - A form is box 1, the code in box 7, and tax withheld. Box 2b and the IRA box are no longer facts: one
       settles nothing and the other is what makes it this form. Box 2a isn't asked for. If it is entered and
       isn't the same as box 1, the line stops and asks.
     - Codes 1, 2, 3, 4, 7 and S are taxed in full unless the person says otherwise. Any other code, or two
       together, stops the line at that form.
     - What the form can't show is assumed and stated: none is left out of 2025 income, by a rollover, a gift
       straight to a charity, a move to a health savings account, money put in above the limit, or a disaster
       distribution spread over three years. "Yes" stops the line and says where it goes. Money moved to a Roth
       IRA is income, so it isn't counted.
     - Code 1 brings the 10% extra tax on Schedule 2, line 8, and code S brings 25% (26 USC 72(t)). Whether
       anything changes that is asked, never assumed, because either guess would move the tax by 10% of the
       withdrawal. A payer uses code 1 without knowing of an exception or a later move to a Roth IRA, and must
       use it after age 59½ for some changed series of payments. "Yes" stops the line.
     - *Planned:* whose form it is, on a joint return. The extra tax, basis and exceptions belong to one spouse.
     - *Planned:* Roth IRAs; codes 5, 8, G, K, N, P and R. Rollovers and gifts to charity are *built* below.
     - *Planned:* the Saver's Credit asks what was taken out of retirement plans, and part of it is on these forms.
   - *Boxes that only refused a form. Built.* Four recorded boxes could hold one value, and no rule read them. They
     kept a form out instead of saying what the return can't do. Decided provisionally:
     - Form SSA-1099 no longer records what kind of form it is, a lump-sum election, or a second withholding box
       that had to be $0. Box 5 is enough: boxes 3 and 4 are optional, and checked against box 5 when both are
       there. Box 5 can't be more than a recorded box 3. Whose form it is matters only when it is the spouse's on a
       return that isn't joint, so a form with nobody named is the filer's, and line 6a says so.
     - Form RRB-1099 is recorded the same way. Its box 5 is the railroad benefits treated as social security and
       goes on line 6a (Form 1040 instructions). The return no longer states that there is none.
     - The lump-sum election is the person's choice and nothing is assumed about it. Line 6b says it may lower the
       taxed part when some benefits were for an earlier year.
     - Form 1098-E no longer records box 2. Checked, it means fees or capitalized interest on a loan from before
       September 2004 were left out of box 1. The form was refused, and its whole deduction lost. Line 21 now says
       there may be more to deduct.
     - *Planned:* a form with more repaid than paid, whose negative box 5 offsets other forms (Publication 915).
     - *Planned:* the box on line 6d for a separate return isn't settled when there are no benefits.
     - *Planned:* Form 1099-G still records an old withholding box that can only be $0.
   - *Pensions, annuities and plans at work. Built.* There was nowhere to enter a Form 1099-R without the IRA box.
     The one question about pensions was read only beside social security benefits. Anyone else who answered that
     they had a taxable pension got a tax without it, and nothing said so. Decided provisionally:
     - A form is box 1, its taxable amount, the code in box 7 and tax withheld. The taxable amount is box 2a. When
       the payer left it blank, the question says how to find it: all of box 1 if no already taxed money went in,
       from the worker or from the person they survive, or else a worksheet. It is never assumed.
     - A form also entered as one for an IRA would count twice, so it stops.
     - Codes 1, 2, 4, 7 and G are worked out. Code 3, disability, is *built* below.
     - Line 5b adds the taxable amounts. Line 5a shows everything paid when some of it isn't taxed or was rolled
       over directly. The form can't tell one payment from a pension, so a blank line 5a says what to do. Line 5b
       counts in total income, the social security worksheet and the income that limits the IRA deduction.
     - The Saver's Credit asks what was taken out when a form shows money paid out, taxed or not, but not for a
       direct rollover (Form 8880, line 4).
     - Code 1 brings the 10% extra tax on the taxed part, like an IRA. Leaving the job in or after the year a
       person turned 55 is one of the reasons the question names.
     - One statement covers what the forms can't show about IRAs and plans together, and "yes" stops both lines.
     - The old question now asks about a pension that came with no Form 1099-R, such as one from abroad. It is
       still assumed none and stated. "Yes" stops total income on every return.
     - *Planned:* the extra tax on line 8 is worked out from amounts with cents, so it can differ by $1 from 10% of
       the whole dollars on lines 4b and 5b.
     - *Planned:* annuities outside a plan (code D with another), Form
       RRB-1099-R, the box for a rollover on line 5c, and the exclusion for retired public safety officers.
   - *Money a spouse took out, for the Saver's Credit. Built.* Money taken out of a retirement plan
     counted against both spouses, even from a year they filed apart or before they married. The
     law counts it against both only when they also filed together for the year it was received
     (26 USC 25B(d)(2)(D)). Someone who had put in $1,000 got $0 instead of $100 because of a
     withdrawal their spouse made before the marriage. Now:
     - One question covers the years the two filed together, and counts against both. One for each
       spouse covers the years they filed apart, and counts only against that spouse.
     - Each spouse's own is read only on a joint return, and only for a spouse who put money in and
       isn't ruled out already, such as by being a student.
     - The first draft asked how much *of the total* each took out apart. Review found that an amount
       entered without the total was ignored, that the three could disagree, and that one could imply
       another. Three separate amounts can't do any of that.
     Decided provisionally:
     - Nobody is asked first. The return assumes $0, says so, and tells couples who married after
       2022 to check it.
     - Money taken out in 2026 goes by how the two will file for 2026, as the law says, though they
       may not know yet.
   - *Answers that changed nothing. Built.* "Yes, I had a taxable pension" once changed nothing on
     most returns. So every question about the whole return, 141 of them, was answered each way in
     a situation it is about, and every list was called unfinished. Three were heard and ignored:
     - "Did you receive a Form 1098?" and "Did you receive tax-exempt interest on a Form 1099-INT?"
       A yes with no form entered kept the standard deduction, or $0 on line 2a, and said nothing.
       Both repeat another question, "have you recorded every one?", so both are gone. An
       unfinished list stops the line and says why.
     - "No, I haven't recorded every amount in box 8 of Form 1099-INT" was passed over by the
       assumption that there was no such interest. It now stops line 2a.
     - A permanent test does the same for 139 of them and 54 of the 55 lists, and names the
       exceptions. It compares figures, not messages. A new question whose answer changes nothing
       on an ordinary return fails until someone says when it matters.
     Still open:
     - *Planned:* an unfinished list of interest that belongs to someone else doesn't stop line 2b.
       It can only make the tax too high.
     - *Planned:* an unfinished list of ordinary sales doesn't stop line 7a while nothing else says
       something was sold. It is asked only once something was.
     - *Planned:* a schedule that waits doesn't say why. The lines on it do.
     - "Have you recorded every amount in box 1 of every Form 1098?" was a true yes for someone whose
       only Form 1098 shows points and no interest, and nothing then asked for the points. *Fixed*
       below.
   - *Plain words on lines. Built.* A line explains why it is $0, blank or waiting, and 42 of those sentences
     used the app's own words, such as "publishes zero through an honest closed-empty source family".
     Line 20 called itself the foreign tax credit when it is every credit from Schedule 3, line 8.
     Each now says what is on the return, and a test keeps the app's words out of any sentence that
     can be shown. Many more such sentences can't be shown on any return; those stay.
     - The question about Forms 1098 asks for every form, even one with only points.
   - *Rollovers and gifts to charity. Built.* Money put back into an IRA or a plan within 60 days, or
     sent from an IRA straight to a charity, isn't taxed. Saying so stopped total income for good. Now:
     - An ordinary withdrawal still rests on one statement, that nothing is left out of income.
     - When something is, each form is asked how much was rolled over and how much an IRA gave to charity. An
       amount on a form, or code Y in box 7, which is new for 2025, says so without the question.
     - Lines 4b and 5b show the rest, and the new line 4a shows everything when some of it is left out or there
       is more than one form. The extra tax on early withdrawals is on the taxed part.
     - Deductions for IRA contributions since 70½ make that much of a gift taxable. That is assumed to be none,
       and asked when someone that old put money into an IRA for 2025. The question is about earlier years, and
       this year comes from the record. It stops when a plan at work covers someone, because the deduction then
       depends on income that includes the gift, or when more was put in than can be deducted. When both spouses are old enough, any amount but $0 stops it.
     - An amount that has to be $0 isn't asked for, such as a gift on a form that was all rolled over.
     - A gift needs an owner who was 70½ by the end of 2025, and a code that isn't for someone younger
       (26 USC 408(d)(8)). What a plan rolls over comes first from its taxable part (26 USC 402(c)(2)).
     Decided provisionally:
     - On a joint return either spouse's age is enough, because the app doesn't know whose IRA it is. For the
       same reason, gifts over $108,000 in all stop the line, even when two people gave them.
     - The limits only the person knows are in the questions: one rollover between IRAs in 12 months, no
       required distributions or inherited IRAs, and a SIMPLE IRA in its first two years only into another one.
     - Four other reasons still stop the line: a transfer to a health savings account, excess contributions
       taken back out, a disaster distribution over three years, and premiums of a retired public safety officer.
     - *Planned:* the boxes on lines 4c and 5c. The text on lines 4a and 5a says which to check.
     - *Planned:* a gift from an IRA that is also on Schedule A's list. Only the question says not to.
   - *Pensions with already taxed money in them. Built.* When the payer leaves box 2a blank, the person had to do
     the Simplified Method Worksheet by hand and enter the result. Now the return does it (26 USC 72(d)):
     - Box 2a, or the already taxed money that hasn't come back yet, settles a form. $0 left means all of it is taxed.
     - A pension from before 2025 keeps last year's method. It asks for the amount that comes back with each
       payment, which is on last year's worksheet, and takes twelve months of payments, on record.
     - One that started in 2025 asks for the age then, whether it pays for two lives, and the months paid.
     - When box 2a shows more than the worksheet gives, the worksheet counts, as the instructions say. Box 2a
       above box 1, or lower than what is left allows, asks again.
     Decided provisionally:
     - Someone with an older pension and no worksheet from last year is pointed to Publication 575 for that one
       amount. Working it out from when the pension started needs old tables, an earlier choice of method and
       what could have come back in every year since.
     - One pension on two forms, such as a retiree's and their survivor's, isn't worked out. The question asks for
       the taxable amounts instead.
     - What the worksheet doesn't cover is in the question: the General Rule, a start before 1987, and a U.S. Civil
       Service pension that began with a lump sum. The person enters the taxable amount for those.
     - *Planned:* the amounts to keep for next year (lines 4 and 11), and more months than a start in 2025 allows. And whether a
       pension pays for two lives is asked even when both tables give the same number for the ages recorded.
   - *Disability pensions. Built.* Code 3 in box 7 stopped the return. The law splits such a pension: payments
     before the plan's minimum retirement age count as wages, on line 1h, and later ones are a pension (Form 1040
     instructions, lines 1h, 5a and 5b). Each form with code 3 asks for one amount, what was paid before that age.
     - The part that is wages counts for the earned income credit and the child tax credit. It isn't pay for an IRA.
     - The question about other earned income no longer covers it, so it can't be counted twice.
     Decided provisionally:
     - Only code 3 asks. A disability pension under another code is a pension, as the form says.
     - When some of it was never taxed and the age was reached during the year, line 5a leaves out only the taxed
       part that is wages, so it can show a little too much or too little. Line 5b and the tax are right.
     - On a joint return with dependent care, the pension makes the return ask for the spouse's other earnings,
       because it doesn't know whose pension it is.
     - *Planned:* already taxed money in a disability pension that became a pension during the year or earlier. Its
       taxable amount is still entered by hand.
   - *The whole return, worked out twice. Built.* `tests/independent_return.py` works out the main lines of Form 1040
     from the law and the form instructions, without reading the app's rules. A permanent test compares the two on 24
     random synthetic returns and a few at an edge, to the dollar, and can be run on more. It covers four filing
     statuses, wages, interest, dividends, sales, benefits, pensions, IRAs, children, itemized and Schedule 1-A
     deductions, six credits and the minimum tax.
     - About 2,000 returns found one defect: line 13b kept the cents of the senior deduction, which carried into
       taxable income and could pick another row of the tax table ($6 in one return). *Fixed.*
     - Both had two wrong, and only a reviewer saw them: the part of student loan interest lost to income is
       rounded, not what is left, and a quarter of a student's costs is rounded before income reduces the credit.
       Five more rules rounded late too, and now round each line as its form does: 7.5% of income for medical costs,
       60% for gifts, 30% for the limit on state taxes, 1.45% of wages on Form 8959, and each kind of improvement on
       Form 5695. It is usually $1 on the line, and $6 or more of tax when that picks another row of the tax table.
       *Fixed.* Two or more outside doors can still be $1 off, because the form has a line for the dearest one.
     - Two small jobs with whole-dollar boxes could give $1 of Medicare tax withheld (line 25c) from rounding alone.
       *Fixed:* with no Form W-2 over $200,000 or with more than $2,900 in box 6, up to $1 for each form isn't
       counted. More than that is, because an employer that took over a business can withhold it on less. So once
       box 5 is entered, box 6 is asked for.
     - The two agreeing shows that they agree, not that they are right.
     - The separate earned income credit matches the amounts in the table in Publication 596, and the income where
       each column ends.
     - *Wider. Built.* The comparison now has surviving spouses, a filer someone else claims, people who filed
       separately and lived apart, foreign tax, gambling, other income and energy credits, and runs 30 returns. Of
       3,000 more, one was $1 off: 20% of a student's costs (Form 8863, line 12) is rounded before income reduces it.
       *Fixed.*
     - *Planned:* retirement money that lowers the saver's credit, deductions against investment income, solar panels
       beside a child under 17, and a claimed filer under 24, whose interest can be taxed at a parent's rate, aren't
       in it yet.
     - *Planned:* someone 72 with no child is asked whether they can be claimed, for an earned income credit their
       age already rules out.
   - The rest, most-asked first.

### Logic reviews

- **Step 2 (assume by default).** No wrong result. An empty statement list's
  completeness question can't change its zero while the assumption stands, so it
  isn't asked. "Have you listed every child you claim?" can still change line 19
  and is still asked. *Planned:* step 4.
- **Step 4, ordinary answers about people.** Every input was removed and reversed
  on one-child, two-child and one-relative returns.
  - A filer someone can claim lost the credit with no reason shown. *Fixed:* the
    line names the answer that rules it out.
  - Answering a question did not mark results that had assumed the answer as out
    of date. *Fixed* for defaults about the return and about a person.
    *Planned:* defaults about one Form 1099-K or 1098, which are not yet named by
    statement.
  - A child who fails a child tax credit test holds up the line, though what
    follows is known: the $500 credit, or neither. *Fixed* by one list of
    children.
  - A child can be dropped from one credit's list and stay on the other's.
    *Fixed* by one list of children.
- **Step 4, birth dates.**
  - A date that disagrees with an old age answer held up the line with no reason.
    *Fixed:* both questions are shown.
  - A child listed only for the child tax credit can't be asked for a birth date
    until the earned income credit's list is loaded. *Fixed* by one list of
    children.
- **Step 4, one list of children.**
  - A grown child who fails the age test still got the $500 credit, because that
    credit had no age, relationship or residence test of its own. *Fixed.*
  - A child who isn't claimed was asked about age, home and support. *Fixed.*
  - A claim that failed a test showed only the claim again, with no way to see
    what it contradicts. *Fixed:* both questions are shown.
  - One child's age answer could cancel the assumed claim for a brother or sister.
    *Fixed:* an assumption about a person reads only answers about that person.
  - A $0 doesn't say which answer ruled the credit out (not a citizen, no taxpayer
    number, not claimed, lives elsewhere), and a line that rests on the assumed
    claim doesn't say so. *Planned:* step 5.
- **Step 4, Social Security numbers.**
  - Yes to the strict test settles the looser one, but only while assumptions are
    on. With them off, the looser one is still asked. *Planned* with refusing a
    yes to the strict test beside a no to the looser one: both come from linking
    the two answers as a layered rule.
  - After a no that rules the credit out, line 19 shows the question again and
    doesn't say that the answer is the reason. *Planned:* step 5.
  - A card says "Not Valid for Employment", and the person became a citizen or
    permanent resident without updating it. For the earned income credit the
    number counts if that happened by the due date (Publication 596,
    Rule 2). For the child tax credit and the senior deduction the IRS says only to
    ask for a new card. The questions count it there too, if it happened before the
    due date (provisional).
- **Step 6, foreign tax credit.** Every answer was reversed on a return with foreign
  tax and on one without.
  - Excluding income from Puerto Rico, or filing Form 4563, didn't stop the credit,
    though either rules out claiming it without Form 1116. *Fixed.*
  - Declining the credit, going over the limit or failing any condition held up the
    return and gave no reason. *Fixed.*
  - "No" to other Schedule 3 credits, or to tax on line 17, held up later lines with
    no reason. *Fixed:* they name the answer.
  - The first draft stopped reading the answer about Form 4972 and line 17 tax, which
    changes the tax that limits the credit. *Fixed:* the credit waits on it again.
  - A $0 credit lists its three possible reasons and doesn't say which applies.
    *Planned:* step 5.
- **Step 6, student loan interest.** Every answer was reversed on one statement and
  beside a second one.
  - One statement that didn't fully qualify stopped the whole return, and nothing on
    the page could settle it. *Fixed:* the page asks for the amount that qualifies.
  - Married filing separately stopped the return with no reason, though it means the
    deduction is $0. *Fixed.*
  - Filing Form 2555, or excluding territory income, stopped it with no reason.
    *Fixed:* the answer is named.
- **Step 6, mortgage interest.** Every answer was reversed on one and two statements,
  below and above the standard deduction.
  - "Some of it qualifies", a debt over the limit, a shared loan, a refinance and
    five other answers stopped the return for good. *Fixed:* an amount settles each.
  - All of them stopped the return even when the standard deduction was larger
    whatever the answer. *Fixed.*
  - A per-statement rule that read a whole-return result conditionally treated it as
    missing. *Fixed* in the engine.
  - Saying no Form 1098 was received beside a recorded one still shows only the
    general sentence. *Planned:* step 5.
- **Step 6, Form 1099-K.** Every answer about the sale was reversed on one statement
  and beside a second one.
  - Two items on one form, a gift or a repayment, a sale at cost or at a gain, and an
    unknown cost each stopped the return for good. *Fixed:* the amount settles each.
  - One personal item sold at a loss needed sixteen answers. *Fixed:* one.
  - Line 10 stopped without naming the statement it waited for. *Fixed.*
  - The first draft could work with the amount but not save it, and removing a
    statement would have left its amount behind. *Fixed.*
  - The second draft asked "is the rest already on the return?" The "yes" stayed after
    the amount changed, though it was about a different rest. *Fixed:* it is an
    amount, and the two must always add up to box 1a.
  - Details that show a gain, beside an entered amount that says all of it was a loss
    or an error, aren't questioned: the amount wins. *Provisional.*
- **Step 6, investment sales.** Every flag on a sale and every answer about Schedule D
  was reversed, with one sale and with the same sale recorded twice.
  - Six flags on a covered sale, and a sale recorded as both long-term and short-term,
    stopped the return with no reason. *Fixed.*
  - Two uncovered copies of one sale asked for its wash-sale loss, which was already on
    record. *Fixed:* the page says the sale is recorded twice.
  - A carryover, or any of seven answers about Schedule D and Form 8949, stopped it with
    no reason or nothing to answer. *Fixed.*
  - The first draft checked the box saying Schedule D isn't needed beside a loss carried
    over. *Fixed.*
  - A second source of gain still let Schedule D be attached without it, and 2024
    taxable income alone was ignored. *Fixed.*
  - A personal item sold at a loss could be recorded as a sale with no Form 1099-B, and
    the loss would count. The question says to leave it out; nothing checks it.
    *Provisional.*
  - A collectible sold without a Form 1099-B is taxed at ordinary long-term rates unless
    the person says it is one. *Planned:* a gain at a special rate.
- **Step 6, what everyone is still asked.** Every yes/no question about the whole
  return was answered both ways, on a return with wages only and on one with interest,
  sales, a student loan, Social Security, unemployment and gambling winnings.
  - Social Security, unemployment and gambling answers stopped the return with no
    reason, and so did claiming another refundable credit. *Fixed* for every question.
  - "I chose the lump-sum election" checked its box and stopped the return in silence.
    *Fixed.*
  - An answer that a list of sales is complete still needs a sale list to be open, or
    it asks the same question again. To be checked through the way answers are saved.
    *Planned.*
  - Applying more than the refund to next year stopped the refund with no reason.
    *Fixed.* Line 26 said the person had entered the assumed $0. *Fixed.*
  - An amount to apply to next year is dropped without a word when there is no
    overpayment to apply. The result is right. *Planned:* step 5.
  - Head of household, qualifying surviving spouse and married filing separately are
    still asked whether the status fits. *To be looked at next.*
- **Step 6, state tax refunds.** The three answers and the amount were reversed alone
  and together, with and without unemployment.
  - Schedule 1 was blocked by a refund that isn't taxable, beside unemployment that is.
    *Fixed.*
  - Volunteering "I deducted it" with nothing said about a refund changed nothing.
    *Fixed:* it asks for the amount.
  - An entered amount doesn't remove the assumption that there was no refund, so the
    assumptions list still shows it. *Planned,* with merging the two answers.
  - An amount entered beside "I didn't deduct it" isn't questioned: the amount wins.
    *Provisional.*
- **Step 6, filing status.** Each status was run with nobody listed, a child, a relative
  and a child who lived elsewhere, and each answer was reversed.
  - "No" to a status's tests left only the question. *Fixed:* it says the status can't be
    used.
  - The first draft took head of household as proof that a married person lived apart
    from their spouse. It isn't: a spouse who is a nonresident alien can live in the home.
    *Fixed:* being unmarried is an assumption, and any answer about it replaces it.
  - The first draft counted anyone on a list, even when the answers said they don't
    qualify. *Fixed.*
  - One relative with a question still open held up the status when another already
    qualified. *Fixed.*
  - A relative who already fails one test still has the status wait for the other
    question about them, which the credit asks anyway. *Provisional.*
  - Results the app works out for itself could be recorded as if they were answers.
    *Fixed:* recording an answer refuses anything a rule publishes. A test checks that
    no question, assumption or list is about one either. A log written by hand can still
    hold one, except where its schema refuses every value.
  - A relative who failed a dependent test stopped the return with no reason. *Fixed.*
  - The age and claim of a listed child aren't checked for the status, nor that a
    surviving spouse's child is a child or stepchild and not a foster child. *Provisional.*
- **Step 6, estimated tax payments.** Owing was varied across both limits, with the
  amount and the penalty answer each missing, $0, enough, and reversed.
  - The penalty answer could contradict what the app knew, such as "I owe less than
    $1,000" beside $1,635 owed. *Fixed:* the question no longer asks it.
  - Someone married filing separately could pass the test for last year's tax at the
    wrong income limit. *Fixed.*
  - The assumed $0 stayed on the list of assumptions while the page asked for the
    amount. *Fixed* for every question.
  - The first draft made line 38 wait for the whole tax even after the person had said
    no penalty applies. *Fixed:* the answer settles it.
  - Line 26 now waits for the tax when no payments are entered. The total it goes into
    needs the tax to mean anything, so nothing useful is lost.
  - A penalty can be due even with a refund, if withholding was small and payments were
    late. Only an answer the person gives without being asked can say so. *Provisional.*
- **Step 6, adjustments to income.** Each amount was entered alone and all together, at
  $0 and above its limit, and beside a student loan and Social Security benefits.
  - A "yes" to any of the twelve stopped the return, and nothing could settle it.
    *Fixed* for eight. The other four say why.
  - The student loan and Social Security worksheets each asked again whether any of the
    twelve applied. *Fixed:* they read the same total as line 26.
  - Someone could pay in to a health savings account through work and enter it again
    here. The question says not to; nothing checks box 12 of the Form W-2.
    *Provisional.*
  - A joint return can enter $600 of educator expenses when only one spouse is an
    educator. The question gives each spouse's limit; nothing checks it. *Provisional.*
  - An IRA deduction can be entered with no wages to support it. *Fixed:* it is worked out.
- **Step 6, other taxes.** Wages, investment income and filing status were varied across
  each limit, with boxes 5 and 6 missing, entered, and entered below the limit.
  - High wages or investment income gave a total tax that was too low, on an assumption
    the record contradicted. *Fixed.*
  - Tax an employer withheld for a couple who don't owe it wasn't given back. *Fixed.*
  - The first draft made line 25c wait for the filing status on every return. *Fixed:*
    it is read only when wages are over the lowest limit.
  - Box 5 entered below box 1 isn't questioned. Some public employees have none.
    *Provisional.*
  - Income left out on Form 2555 is added back for the net investment income tax. The app
    doesn't know that amount, so the tax can be too low. *Provisional.*
  - What Form 8960 subtracts was asked for by its line number. *Fixed:* the question asks
    about amounts deducted on Schedule A. With the standard deduction it is always $0.
    *Fixed:* the app works that out.
- **Step 6, tips, overtime and car loan interest.** Each amount was entered below and
  above its limit, and with income on both sides of its threshold, across the five filing
  statuses.
  - The first draft gave the deduction for tips to someone who had said they have no
    Social Security number valid for work. *Fixed.*
  - A "yes" to any of the three stopped the return. *Fixed.*
  - An hourly worker who doesn't look at the assumptions loses the deduction, and Form W-2
    has no box that would show it for 2025. *Provisional.*
  - Overtime entered as the whole overtime pay, and not the extra half, isn't noticed.
    The question says which part counts. *Fixed in part:* above a third of wages it asks.
  - Tips can be entered above the wages on record. *Fixed:* it asks.
- **Step 6, credits that reduce tax.** Each credit was entered alone, together, and above
  the tax left for it, with and without a child.
  - A "yes" stopped the return, and also the child tax credit. *Fixed* for four.
  - Asking for a credit after its limit would need the tax the app is working out.
    *Fixed:* it is asked for before the limit.
  - The first draft limited each credit to the tax on line 16. The forms use line 18.
    *Fixed:* a credit waits when there is line 17 tax the app doesn't work out.
  - The part of a credit above the limit is lost, and the line only says the limit is the
    tax left. It doesn't show the amount entered beside it. *Provisional.*
  - Someone could enter one part of the American opportunity credit and miss the other.
    *Fixed* with line 29 when the refundable part is entered. The other way round can't be
    told from a lifetime learning credit.
- **Step 6, refundable credits and other payments.** Each amount was entered alone and
  together, with one job and two, below and above the Social Security limit.
  - Two jobs over the limit were assumed to have no excess tax, against what the wages
    showed. *Fixed.*
  - A payment made after the year ended would have hidden the questions about estimated
    payments and the penalty. *Fixed* for both; the first draft missed the second.
  - A couple with one job each is asked about excess Social Security tax when together
    they pass the limit, though neither may. The app doesn't know whose each Form W-2 is.
    *Provisional.*
  - Someone with a Marketplace plan and advance payments, but no net credit, isn't told
    they still have to file Form 8962. *Provisional.*
- **Step 6, what an assumption says.** The list was read for a single person with only
  wages.
  - An assumed $0 for tips, child care or college said nothing a person would recognize.
    *Fixed.*
  - Four of the first sentences said something other than what was assumed, one of them the
    opposite. *Fixed* in review. No test can compare a sentence with its meaning, so a new
    one needs reading. *Provisional.*
  - The list had entries that can't matter to the return. *Fixed* for what nothing read.
    An assumption that was read stays, even if its opposite would give the same result.
  - A blank withholding box is assumed to mean none, and the line that relied on that
    didn't record it, nor did a rule that took "nothing was entered" as its reason.
    *Fixed.* Every assumption left off the list for a wage earner is now reversed in a
    test, and none changes a line unless a listed one says the same thing.
  - Other pay on line 1, such as from household work, was assumed away without a word on
    the list. *Fixed* as its own topic.
- **Step 6, other pay.** Each amount was entered alone beside a child, all were entered
  together, household pay was entered with no Form W-2, and the question about the rest was
  reversed.
  - Income could be left out, and nothing on the page said so. *Fixed.*
  - The earned income credit and the child tax credit counted only Forms W-2. *Fixed.*
  - Someone paid for work in homes as their own business belongs on Schedule C. The
    question says not to count it here; nothing checks it. *Provisional.*
- **Step 6, REIT dividends.** An amount was entered with taxable income below, near and
  above the limit, with qualified dividends and capital gain distributions, and with
  business income.
  - The assumed "none" hid a deduction from people with index funds. *Fixed.* It is now an
    amount with its own sentence.
  - It was first built as one total, beside an older record of box 5 on each form that no
    line read, so the same box had two places. *Fixed.* It is recorded once, on the form.
  - An amount larger than all ordinary dividends can't be right, and nothing said so.
    *Fixed* later: the line waits.
  - Boxes 1b and 5 are separate parts of box 1a, so together they can't be more than it.
    *Fixed* later: they are checked together.
- **Step 6, self-employment.** Each remaining answer was reversed, and the retired ones
  were checked against it.
  - Three answers could only repeat, or contradict, the answers about self-employment, a
    farm and a partnership. *Fixed.* They are implied now.
  - A minister with no business would have lost a deduction without a word, because the
    business question didn't count that pay. *Fixed* in the question.
  - One question set five answers at once, so a farmer and someone with alimony said the
    same thing. *Fixed.*
  - The business deduction question also asked about a business, a partnership and a
    rental. *Fixed* as its own topic.
- **Step 6, Medicare wages and tax on each Form W-2.** One and two forms were tried with
  each box entered, missing and mixed, for one person and a couple.
  - Box 6 had two places, so the two could disagree. *Fixed.*
  - The refundable child tax credit could wait for box 4 or box 6 without a question to
    show. *Fixed.*
  - A box 6 larger than box 1 explains was ignored without box 5. *Fixed* for one form over
    $200,000. Two forms that pass the limit only together still aren't noticed.
    *Provisional.*
  - Box 6 isn't checked against 1.45% of box 5 on the same form, so the two can disagree.
    *Planned.*
- **Step 6, Social Security tax withheld over the limit.** One person and a couple were
  tried with one to four forms, wages on each side of the limit, and box 4 entered, missing
  and mixed.
  - The person did the app's arithmetic, and could count one couple as one person. *Fixed.*
  - The first draft took box 3 to be within the limit in a sentence that nothing could turn
    off, and showed it to people with one form. *Fixed:* it is an assumed answer.
  - The app asks whose form each one is only for this. Other rules could use it: the
    educator and tip limits for each spouse, and which spouse has a valid number. *Planned.*
  - Two forms from one employer can each be within the limit and together over it. That
    excess is the employer's to return, and is counted here. *Provisional.*
- **Step 6, penalty for taking savings out early.** Forms of each kind were tried with the
  box entered, blank and mixed, and with a penalty larger than the interest.
  - Everyone saw an assumption about closing a CD early, even with no bank interest at
    all. *Fixed.* With no form there is nothing to assume.
  - Interest from a bank that sent no form can come with a penalty, and there is no form to
    record it on. The person can add the form. *Provisional.*
- **Step 6, business deduction.** Each Schedule 1 answer was reversed, and a loss left over
  was tried below, at and above the REIT dividends.
  - The same income was asked about twice, and the two answers could disagree. *Fixed.*
  - Everyone saw an assumption that matters only to someone with REIT dividends. *Fixed.*
  - Any "yes" about a loss stopped the return, even when the loss changed nothing. *Fixed.*
- **Step 6, retirement savings credit.** Income was tried on each side of every step for
  each filing status, with money in and out for one person and two.
  - The person did the form's arithmetic with an income the app already had. *Fixed.*
  - The assumption that there is no credit was shown at any income. *Fixed:* it is on the
    list only when income allows one.
  - The first draft showed a single person an assumption about a spouse. *Fixed.*
  - Assuming nothing was taken out, or that someone wasn't a student, can make the credit
    too large. Both are on the list, and say so. *Provisional.*
- **Step 6, dependent care.** Cost, benefits, earnings and the number and age of children
  were tried on each side of every limit, for one person, a couple and a separate return.
  - The person did two pages of arithmetic with wages, income and children the app already
    had. *Fixed.*
  - The two results came from one form and could disagree. *Fixed.*
  - A child's 13th birthday during the year ends the care that counts. The question says
    so, and nothing checks the cost against the date. *Provisional.*
- **Step 6, education credits.** Cost, year, income and age were tried on each side of every
  limit, for one to three students. 480 returns made up at random matched a separate
  version of the form.
  - The person did two pages of arithmetic with an income the app already had, and the two
    results could disagree. *Fixed.*
  - The assumption that there is no credit was shown at any income. *Fixed:* over the limit
    the list of students isn't read.
  - Assuming a student was at least half-time can make the credit too large. It is on the
    list for that student. *Provisional.*
  - Someone claimed by another person was still asked about each student, and so was a
    student nothing was paid for. *Fixed.*
  - With several students, a missing answer didn't say whose it was. The same was true of a
    child's date of birth in dependent care. *Fixed* in both.
  - A $0 line lists every reason it could be $0, not the one that applies. This is so on
    many lines. *Planned,* with the page.
- **Step 6, home improvement credit.** Each kind was tried below and above its limit, alone
  and together, with tax left and with none. 480 returns made up at random matched a
  separate version of the form.
  - The person did four pages of arithmetic, with limits that depend on each other. *Fixed.*
  - The assumption that there is no credit was shown with no tax to reduce. *Fixed.*
  - The first draft assumed that everything listed meets the energy standard, while saying
    most products don't. *Fixed:* it is asked.
  - Someone renting could have counted insulation, a door, a window or a skylight. The
    assumption said "main home" even for a heat pump, which can go in any home they lived
    in. *Fixed* in both.
  - Electrical work is taken to be for whatever it could run on the list. The person can't
    say otherwise except by taking it off. *Provisional.*
- **Step 6, box 12 of Form W-2.** Plan pay was tried at $0, below and above the limit, on one
  to three forms, for one person and a couple, with other money put in and taken out. 480
  returns made up at random matched a separate version of Form 8880.
  - An amount printed on a form was asked for from memory, inside a total. *Fixed.*
  - Someone at the $2,000 limit from work alone was still asked about IRAs. *Fixed.*
  - Someone could count box 12 again in the other total. The question says to leave it out,
    and nothing checks it. *Provisional.*
  - Box 12 on a slip with no wages on record still counted. *Fixed:* it asks for box 1. Tax
    withheld in box 2 of such a slip still counted. *Fixed* next, for every box.
  - Someone who can be claimed as a dependent was asked whose each form is, and someone too
    young for the credit was asked about IRAs and assumed not to be a student. None of it
    could matter. *Fixed:* both are settled first.
  - On a joint return with an IRA deduction, what a spouse too young for the credit put in is
    still read, and assumed to be $0. It can explain the deduction, so the other spouse
    isn't asked. *Kept,* because leaving it out would assume $0 without saying so.
- **Step 6, a box without its form.** Each box was entered alone and then with the main
  amount of its form.
  - Tax withheld with no income raised the refund and said nothing. *Fixed.*
  - The first draft stopped a Form 1099-DIV with only capital gains and $0 in box 1b. *Fixed.*
  - Qualified dividends stop the tax with no reason given, on a form with nothing wrong. The
    line needed an answer about capital gain distributions that was never asked for. It was
    so before this change. *Fixed* next.
- **Step 6, qualified dividends.** Qualified dividends and capital gain distributions were
  tried alone, together and on two forms, at each of the 0%, 15% and 20% rates. The tax
  matched a separate version of the worksheet.
  - A line can wait for an answer that no question asks, and say nothing. The two saved
    returns with qualified dividends had the answer recorded, so nothing showed it. *Fixed*
    here.
  - An answer that there is another capital gain was ignored with no sale on record, and the
    refund came out without it. *Fixed.*
  - A check that every answer a line can wait for has a question. *Built* next.
- **Step 6, lines that wait and say nothing.** A reviewer changed one fact at a time on 25
  kinds of return and looked for a refund that stopped with no reason on the page.
  - The most ordinary was a missing rounding answer. *Fixed.*
  - Some recorded answers stop a line and don't say why: other debt on a home, a ceiling
    below the balance, and interest that is both a nominee's and split. *Planned.*
  - Someone who says they file Form 2555, and also that no unusual situation applies, has the
    earned income credit stopped without being told the two disagree. *Planned.*
- **Step 6, itemized deductions.** Each kind was tried below and above its limit, at incomes
  around each threshold and with each filing status. 600 returns made up at random matched a
  separate version of the form, written in Python and not kept.
  - Someone with a mortgage and property tax had to add the two up, and the return then
    stopped, because the total disagreed with the form. *Fixed.*
  - Saying "no" to "no charitable gifts" stopped Schedule A with nowhere to enter the gift.
    *Fixed.*
  - Gambling losses with cents put cents on line 12e. *Fixed.*
  - The question about what a deduction is would have been asked of everyone who lists one.
    It is asked only when the total could beat the standard deduction. *Fixed.*
  - A spouse who itemizes takes away the other's standard deduction, and nothing asked or
    assumed it. *Fixed.*
  - Income below zero raised the medical deduction above what was paid. *Fixed.*
  - Points on a Form 1098 had nowhere to go: the first draft took only points that weren't on
    one. *Fixed:* they are listed.
  - With assumptions off, someone whose spouse itemizes is still asked about blindness and
    being claimed as a dependent, though the standard deduction is $0 either way. *Kept,*
    because separate returns with every assumption off are rare.
  - A $0 deduction with no kind is asked about once the rest could beat the standard
    deduction, though it can't matter. *Kept,* because nobody needs to list one.
  - The assumption that nothing else could be itemized is wrong for most people, and costs
    them money only when the total beats the standard deduction. *Kept,* on record.
- **Step 6, state tax on Form W-2.** The tax was tried alone, with a listed deduction, beside
  sales tax, and left blank. 600 returns made up at random matched a separate version of the
  form.
  - Saying "count only one of them" left it to the person to work out which was larger.
    *Fixed.*
  - The first draft assumed the box was blank on every return with a Form W-2, though it
    can't matter to most. *Fixed.*
  - A small amount on one Form W-2 made a blank on another matter. With "lists are complete"
    off, someone with no Form W-2 was asked whether box 17 was recorded for all of them.
    *Fixed* in both. With a Form W-2, that is still asked, because only a complete list shows that
    no large amount was left out.
  - Schedule A listed withheld tax even when sales tax was used instead. *Fixed:* it is shown
    only when it counts.
- **Step 6, a spouse's forms.** Every question that names a spouse was read as someone
  filing separately would.
  - About 55 asked for the spouse's forms whatever the filing status. *Fixed.*
  - The note about work in a school did too. *Fixed.*
  - The question about being a child's parent asked about a spouse only on a joint return,
    then said to answer yes for any spouse. *Fixed.*
- **Step 6, mortgage interest that partly counts.** The amount that counts was set to all,
  part and none of box 1, with and without other deductions.
  - Schedule A was missing whenever part counted, though the return itemized. No saved return
    had such a loan, so nothing showed it. *Fixed.*
- **Step 6, a spouse's Form W-2.** Whose a form is was answered yes, no and not at all, with
  each filing status and with none.
  - An answer on record, that the form is the spouse's, made no difference to a separate
    return. *Fixed.*
  - Reasons couldn't name a Form W-2, because it goes by its employer and by itself. *Fixed.*
- **Step 6, linked home loans.** One and two forms were linked to a loan, and each answer about
  the loan was left out or changed in turn.
  - Eleven of the eighteen returns stopped with no reason. *Fixed.* The amount that
    counts, once given, settled every return tried.
  - The first draft asked every question a rule could name, even for a branch the return
    didn't reach. *Fixed:* it asks only when the rule names one.
- **Step 6, Form 1099-K.** A form was given no amounts, either one, and both, with
  assumptions about it on and off.
  - A recorded amount was asked for again, beside the one that was missing. *Fixed.*
  - With assumptions off, most lines waited and said nothing. *Fixed.*
- **Step 6, box 4 of a Form 1099-K.** The box was filled in, left blank, and mixed over two
  forms, with assumptions about the form on and off.
  - The assumption shown was about an answer nothing used, while the page asked for the real
    one. *Fixed.*
  - The first draft made line 25b wait for the list of Forms 1099-K to be confirmed again
    after one was removed. *Fixed.*
  - Two payers sharing one statement hid a blank box on one of them. *Fixed:* it is asked for.
  - An amount that couldn't be read on one form brought up the blank box on another. *Fixed.*
- **Step 6, foreign accounts and trusts.** Each answer was given alone and together, with
  interest of $0, at the limit and above it.
  - A "yes" on record changed nothing below the limit, though the law requires the form.
    *Fixed.*
  - The country was asked for even when the form doesn't want it. *Fixed.*
  - The first draft let the assumption answer Schedule B's own questions above the limit.
    *Fixed* with a separate general answer.
  - An answer about FinCEN Form 114, left over after the account answer became "no", still
    named that duty and asked for a country. *Fixed.*
  - With assumptions off, the schedule waited for the general answer and didn't ask it.
    *Fixed:* a schedule now asks what the rules it waits on lack.
- **Step 6, college costs for a grown child.** An assumption is only as good as what the
  return already says. "Nobody was in college" is the ordinary case until the return claims
  a child who is nearly always a student; then the same silence means something was missed.
  The assumption gives way to the question already written for it, so no fact is added. The
  condition uses only the claim and the date of birth, and is read last, after everything
  that makes the credit $0 anyway.
- **Step 6, Form 1098-T.** One amount that the person had to work out hid five facts, and the
  two credits needed it worked out differently. Splitting it adds questions for what a form
  shows and for one real choice; the rest is assumed on record and read only when it can change
  a credit. The review caught the choice being assumed at first, against the rule that a
  decision is left open. The
  split also shows something the single amount hid: scholarships above the costs are somebody's
  income. The app now holds the evidence for that, and does not yet act on it.
- **Step 6, taxable scholarships.** What is recorded for a credit is also evidence about income.
  The two were kept apart, so the return could rest on an assumption ("no taxable scholarship")
  that its own list of students contradicted. The assumption now gives way when they conflict.
  The evidence says that somebody may have income, but not whose it is or for which year, so the
  app asks and does not conclude.
- **Step 6, other income.** One question covered twenty-odd lines, and one yes stopped the
  return although most of those lines only need an amount. The question asked whether the app
  could cope, not what the person had. A list asks for the fact, and the kind settles the rest.
  It also mended a limit: losses were held to the winnings on Forms W-2G because those were the
  only winnings the return could know about.
- **Step 6, entries started and not finished.** "The list is complete" is a claim about the
  record as well as about the world, and the record can refute it. The app checked the claim
  only against what the person said, never against what else they had recorded. One rule now
  covers every list of entries. It adds no fact: the evidence was there and unread.
- **Step 6, solar and other clean energy.** The order in which credits use up the tax is a fact
  about the return, not about any one credit, and it matters only when the tax runs out. The
  worksheet for it is read only then. The child tax credit had been written as if nothing could
  come before it, and said so in a note; the note was the place to start. Two totals of tax
  withheld waited on the schedule that used them, which would have made a circle. They now wait
  on what both users share: enough children, and earnings low enough for the totals to matter.
- **Step 6, one answer about a spouse's number.** The two copies had been joined by a rule that
  carried a yes across, which hid that they were one fact. A rule that keeps two answers alike is
  a sign that one of them should go. It carried only the harmless direction, and the direction
  it left out was the one that gave money away.
- **Step 6, answers that disagree.** The review showed a refund resting on answers that can't
  all be right. It came from a record built by hand; recording either answer in the app offers
  to replace the other. That check is the right place, because the person is present and knows
  which is true. It has a gap: it asks whether the new answer conflicts, not whether the record
  now does. The lines need only say what they are waiting for.
- **Step 6, one answer about a state tax refund.** The two facts were made for two places on
  the form: one for the line and one for the box that feeds it. Where a fact is named after a
  place on a form, the same event can be held once for each place it touches. The event should
  carry the name. The kept fact's id still names the box; its title and its question say what
  happened.
- **Step 6, tax-exempt interest.** A line should wait only for what changes it. Four of the
  seven answers were about what reads the line, not what it holds. The check sat at the
  wrong end, so it stopped an amount that was right and let through a total that was not.
  The first repair moved all four into one question about other tax. The review showed that was
  the same mistake again: one answer stood for three effects, so a yes couldn't say which line
  was wrong. Line 16 and the earned income credit still showed amounts. The second repair
  put the child's income where income is totalled, after the schedules had shown it as missing.
  Read a fact where what it changes enters the return, not where it adds up. The other three asked whether something existed when the
  line needed how much. Zero answers both.
- **Step 6, whether a head of household was married.** Two facts that are each other's opposite
  are one fact. The form asks the same thing at two steps, in the same words. The app had turned
  one of them around. The question about living apart had the same trouble inside it: its yes
  included "not married", so "I was not married" and "no" to living apart could both be on
  record and disagree. It now asks only about living apart, which means nothing for someone
  who was not married.
  The assumption showed it: each had its own default and the same sentence for it. Where two
  assumptions read alike, look for one fact.
- **Step 6, alternative minimum tax.** "You owe none" was held as an assumption about the person,
  and it is a result. Everything that decides it for most people was already on record, so the
  assumption could be false while the record showed it. Only what the record can't show is left to
  assume. Ask of each assumption whether something already held could contradict it.
- **Step 6, private activity bond interest.** The app asked people to say a box was blank, and a
  blank is not a fact about the person. The question existed because the app couldn't use the
  answer. Look for other places that ask only so that the app can refuse.
- **Step 6, parts of ordinary dividends.** The rule for line 3a said the check happened
  earlier, and it did not. A rule that leaves something to another place should be tested through
  the app, not beside that place. Look for other notes that say "checked at admission".
- **Step 6, income earned abroad.** Five credits and deductions each read the answer about
  Form 2555 and handled it, and the income it changes did not. When several places guard against
  the same answer, look for the one place upstream that should.
- **Step 6, foreign tax.** A line that shows $0 because nothing was entered rests on an assumption,
  and this one didn't say so. For each $0, ask what would have to be true, and whether the record
  says it. The question that held two facts was found the same way: each half changed a different
  thing.
- **Step 6, lived apart all year.** Two questions about the same thing, one stricter than the other,
  are still two facts, but a yes to the stricter one answers both. Look for pairs like this: all
  year and part of it, everyone and one person, none at all and none of one kind. Test data was
  wrong the same way: 11 older test returns said "apart all year" and "not apart", and nothing
  objected. The first draft let the all-year answer settle the credit under any filing status. An
  answer used in a second place still has to meet the conditions its question was asked under.
- **Step 6, a student on record.** This assumption was once left standing on purpose, because the
  two forms define a student differently. That is a reason not to conclude, and not a reason to
  keep assuming. An answer that nearly settles a question is enough to stop an assumption. Read
  each assumption again beside every answer that makes it unlikely, not only those that disprove it.
  The review found that the first draft let a former spouse's answer explain the student on a
  return for one person, and asked when no tax was left. Stopping an assumption adds a question, so
  it needs the same care as any question: is it about someone on this return, and can it matter?
- **Step 6, nobody listed in college.** Evidence runs both ways. The topic before used the list of
  students against an assumption about the person who files. This one uses the answers about the
  person against an assumption about the list. When one fact makes an assumption unlikely, check
  the pair the other way round too.
- **Step 6, foreign tax once.** A question can state a rule that nothing applies. This one said "you
  can't do both", and both were counted. Look for other questions that say what isn't allowed, and
  check that a rule says it too. The kind called "another tax" is why it could not: a catch-all
  that holds something with its own rule hides it. The review found the same on Form 8960, whose
  question says to enter $0 with the standard deduction. A test of the first draft also took a
  contradiction between two answers as the expected result. Read a test's inputs as a person's
  record, and ask whether they could all be true.
- **Step 6, tips and overtime beside pay.** An amount only the person knows can be compared with
  what the record knows. For each entered amount, ask what it is part of, and whether that is on
  record. The first draft refused an amount above the comparison. The review found people it would
  stop for good, such as someone paid only back overtime. A comparison that is nearly always right
  should ask, and leave a way to say it is right. The second draft took a yes or a no, which
  outlived the amount it was about: a rejected amount counted once more wages were added. An answer
  about an answer should hold the one it is about.
- **Step 6, IRA deduction.** This began as a check on an entered amount and became a calculation. When
  a question asks for the result of a worksheet, list what the worksheet reads before adding a check
  to its answer. Nearly all of it was on record. Returns made up at random, with and without
  benefits, matched a separate version of the worksheets.
  The first draft handed the case with Social Security benefits back to the person, because the two
  amounts read each other. A circle in the app isn't proof of a circle in the law. The publication
  had an order. Before asking a person to work something out, read how they would do it.
- **Step 6, entered amounts with a hard limit.** A calculation that stops at $0 can hide an answer that
  can't be right. Look at each place a result is held at $0 or at a limit, and ask whether going past
  it is ordinary, unlikely or impossible. Ordinary needs nothing, unlikely asks for confirmation, and
  impossible asks again. The review found the first draft had two of its limits wrong. A limit in a
  form belongs to one line and one person, so read what that line may hold before adding lines or
  people together.
- **Step 6, foreign tax on the forms, deducted.** An amount used for one purpose can have a second use
  that opens when the first is declined. When a choice turns something down, follow the amount and ask
  where else the law lets it go. Asking for it again looks harmless, but people who don't know to list
  it lose it. The first draft counted the amount and showed it nowhere, and one return could not be
  shown at all. An amount the app adds on its own has to be on the page that uses it.
- **Step 6, points on Form 1098.** A box the app records and doesn't use is a question asked twice.
  - What the form means settles most of the conditions, because the lender may only report points
    that meet them. The app uses that and asks nothing.
  - The first draft scaled the points with the interest and applied the loan limit twice. *Fixed:* a
    number already worked out by someone else has to be read by their rules before it is adjusted.
  - With $0 in box 1 the app still asked how much of the interest counts. *Fixed.*
  - An answer the app was still waiting for was read as "nothing limits this". *Fixed:* what isn't
    known yet and what is known to be fine are different, and only the second can add a deduction.
  - The question whether everything is listed still named points on a home loan. *Fixed.*
  - Property tax in box 10 is different. The app doesn't record that box, so it is entered once.
- **Step 6, a plan at work.** An amount recorded for one purpose can answer a question asked for another.
  - It answers in one direction only. Pay put into a plan points to coverage, and none doesn't point
    away from it.
  - *Planned:* someone who says no plan covered them, with pay put into one on their form, isn't asked
    about it. Only a 457(b) plan explains both.
- **Step 6, Form SSA-1099.** An answer that contradicts another one is not a reason to refuse the return.
  - Two answers that disagree make one line unknown, not every line.
  - *Planned:* a Form SSA-1099 with a box left out is still refused when it is entered.
- **Step 6, nothing sold.** Counting what an ordinary return rests on shows repeats that reading one rule
  at a time doesn't.
  - A broad statement that settles narrower ones should be the only one listed. The narrower ones come
    back when something makes them matter.
  - A helper that only looks for what the person said was listed as if it assumed the opposite. *Fixed*
    for two of them.
  - A fact on record can settle a question by itself. A recorded sale still brought four questions about
    whether there was a sale. *Fixed* above.
  - The reason a line waits should come from what the person said. Reading the broad statements to find it
    listed "you had no losses" beside an answer that there was one. *Fixed* above.
  - A line should wait only for what can change it. Line 25b chose between two identical sums by whether
    anything was sold. *Fixed*: it reads the lists of sales only when a sale is recorded.
  - What the person said was not compared with the sales on record. *Fixed* below.
  - *Planned:* an answer that there is another Schedule D gain settles whether there was one, but the return
    still asks. Letting it settle that brought back three questions about lists of sales instead of one.
  - *Planned:* someone who turns off "my lists are complete" and sold nothing is still asked to confirm
    two lists of wash sales, and Form 8949 and Schedule D still show as waiting for the other lists.
- **Step 6, said and recorded.** An answer and a record can each be complete and still not be about the same
  thing.
  - That a sale is on record shows some sale happened. It doesn't show that the loss the person spoke of is
    the one recorded. Each answer is now judged once, by what would have to be on record for it to be true.
  - An answer is judged only when the person gave it. An assumed answer is never held against the record.
  - *Planned:* beside an answer that a gain was put off, the return still lists that the person has no
    qualified opportunity fund. An assumption an answer makes unlikely should be asked, not kept.
  - *Planned:* the other direction. A recorded loss beside "no capital losses", or a Form 8949 sale beside
    "nothing on Form 8949", should correct the answer or ask, and only the second does now.
- **Step 6, statements that matter.** A statement belongs on the list only if its opposite would change a line.
  - The test that reverses each unlisted statement is the check. It caught that Form 2555, gone from the
    list, still changed income, and that the statement covering it didn't mention it.
  - That test can only see what the app works out. A statement can matter because of something the app
    leaves out, as excluded income did for the deduction. Before a statement is dropped, the law it stands
    for is checked too, not only the rules that read it.
  - A choice nobody has to make was listed as open on every return. *Fixed* above.
  - *Planned:* the choice to claim the foreign tax is still listed when there is no tax to reduce.
  - *Planned:* the same check on returns with children, a joint return and itemized deductions.
- **Step 6, out of reach.** A limit that moves in one direction can be tested at its most generous before
  anything that would only tighten it is asked.
  - *Planned:* let the stronger answer of each pair settle the weaker one: in the United States settles with
    you, and a number valid for work settles the earned income credit's.
  - *Planned:* the child tax credit reads the earned income credit's list of unsupported situations, most of
    which can't change it. Whether the credit was denied before is now asked. *Built* above.
- **Step 6, answers that undercut a figure.** An assumption can only be reversed if it is stated. The denied
  credits were neither asked nor assumed, so nothing on the page could have led the person to them.
  - Gaps that could put a wrong amount in the tax come before statements that are only unneeded.
  - A guard belongs where the amount is finally used, after every limit and every credit taken before it. The
    test is whether the figure would be different without the part in doubt. Placed earlier, it held credits
    worth $0 and missed one taken against the alternative minimum tax.
  - Three overlapping questions about all the sales could be answered truthfully and look contradictory.
    *Fixed* above: one question.
- **Step 6, one question about sales.** Questions added one kind at a time drift into asking the same thing.
  - When each new kind brings its own "is everything covered?", older rules accept any of the answers. A
    reassuring answer about one kind then vouches for another. One question can't do that.
  - A check repeated at every step hides where it matters. It belongs where the amount goes on a line.
- **Step 6, the ordinary form.** A fact that can hold only one value isn't a fact. Three boxes of Form 1099-R were
  "recorded" that way, to keep unusual forms out, and they kept the usual one out.
  - Refusing a form at entry is worse than stopping a line. The person can leave a refused form out, and then a
    tax shows without it and nothing says so.
  - A code says what the payer knew, not what the tax is. The question beside it has to be open enough to catch
    what the payer couldn't know, or a true "no" gives a wrong tax.
  - Working out one tax takes it off the list of taxes nobody has worked out. What comes off has to be exactly
    what is worked out. Stopping a series of equal payments brings back tax with no withdrawal this year.
  - *Planned:* a Form 1099-R for a Roth IRA. Nothing says yet where it goes.
  - The other forms with boxes that accept one value were Form SSA-1099 and Form 1098-E. *Fixed* above.
- **Step 6, an answer nothing reads.** A question is a promise that the answer matters. The pension question was
  written for one worksheet, and its words covered the whole return.
  - Reversing each statement is the check, and it has to be run with the answer given, not only assumed.
    *Fixed* above: a test now does it for every question.

- **Step 6, money a spouse took out.** An independent reviewer compared 24 returns with their own
  Form 8880, and a second check by the author compared 120. Found, and fixed unless marked:
  - Amounts that are part of a total have to be checked against it, in every order they can be
    entered. Amounts that don't overlap need no check. Where facts can be split so that they don't
    overlap, they should be.
  - The two new questions left out when the time ends, so money taken out after the return was due
    could be counted. All three now say the same.
  - *Planned:* money taken out while filing apart that covers what was put in settles the credit at
    $0, and being a student is still asked. So it is for less than 50 cents put in.

- **Step 6, answers that changed nothing.** A question can be ignored because a second question
  asks the same thing and the rules listen to that one. Checking the two against each other would
  add a rule. Dropping one removes the chance to disagree.
  - About 30 more questions looked ignored until the return had the situation they are about. So
    the test names that situation, which is also the best short account of when each one matters.
  - Review found three questions about age that passed only because the answer clashed with the date
    of birth. An answer has to be tested where it is the only one.

- **Step 6, plain words on lines.** A plain sentence can be false where a vague one was only
  unhelpful. The first draft said Schedule 8812, line 20, is $0 because of low earned income, which
  was untrue for anyone with no children. *Fixed.*
  - A line can be $0 for more than one reason, so its sentence has to be true for each. Where the
    record is empty it says that nothing is recorded, not that the person has none.
  - The first word list passed 13 sentences that said a line "is blocked because an input it needs is
    missing". *Fixed.*

- **Step 6, rollovers and gifts to charity.** A reviewer found three ways to show a wrong taxable amount, and a
  second check compared 150 returns made up at random. Found and fixed:
  - A question asked only after another one can be answered first. "Another reason applies" was ignored until
    the person had also said that something is left out.
  - One question held two amounts, the gift and the part of it that isn't taxed. Money put into an IRA the
    same year changed the second without touching the first. They are two facts now.
  - An amount that isn't needed was not checked, so one larger than its form passed.
  - An answer given before the record changed still stood: $0 deducted, and then money put in. Checking it
    against the record caught only some of these. The question had asked for something the return already held,
    so now it doesn't.
  - *Planned:* someone who turned 70½ in 2025 and put nothing in has no such deductions, and is still told that
    this is assumed. And a part of a gift that stays taxed can be deducted on Schedule A, which only the
    question says.

- **Step 6, the Simplified Method.** The first draft worked a pension out again from its start date, the ages then
  and the tables since 1986. A reviewer found eight cases it got wrong, such as an older choice of method, a survivor
  who began a new pension, and money that could have come back earlier.
  - A figure the law carries forward should be read from last year, not worked out again. Doing so took the questions
    about an older pension from six to three, and none of the eight cases comes up.
  - One age question asked for one person's age or for two added together, by another answer. Correcting that answer
    changed what the age meant. They are two ages now, and the return adds them.
- **Step 6, disability pensions.** Moving an amount to another line has to move what stops it: the statement
  that some of the money is left out of income was no longer read once all of a pension counted as wages. One
  amount that covered two kinds of pay couldn't say whose each was, and working it out from the total gave
  too large a credit. Asking for the other spouse's amount, only when it sets the limit, fixed that and an
  older gap with self-employment and household pay.
  Who earned less can change between the two parts of the form, because taxed benefits count as earnings only
  for the credit. Comparing 100 random couples with the form worked out separately found that; cases picked by hand didn't.
- **Step 6, the whole return.** Checking one topic at a time leaves the places where topics meet. Two
  calculations made separately find what nobody thought to try: each difference is an error in one of them, and the
  statute says which. They can't find what both got wrong, so each amount in the second one was reviewed against its source. Three gaps first listed as next (an unfinished list of someone else's interest, one of
  ordinary sales, and schedules that don't say why they wait) can't make the tax too low, so they wait.

The Stage 3 walkthrough waits until this is done. It would otherwise measure
questions that are going away.
