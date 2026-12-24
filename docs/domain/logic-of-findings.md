# The logic of findings

How the product knows things, what it may fill in for itself, and what it can
say when it doesn't know something. This is a working model. It states the
owner's direction of 2026-12-24. It describes how the product should work, not
how it works today: the principle, the origins, the positions and the sentences
below are the target. `docs/plans/logic-paper-test.md` says where the code
differs.

## What the product is

The product is an economical logic engine. It holds facts and applies rules of
the form "if P then Q". Economical means it needs few facts, asks few
questions, and gets as much as it can out of what it already holds.

It doesn't assert what a person owes. It says what follows from the facts on
record, and what those facts are.

## The principle

**The product may make any ordinary assumption, provided the assumption is on
the record and can be found, reversed or clarified.**

The person does not have to attest every finding, or even be shown it while
entering information. That is different from hiding it. The finding exists,
says the product filled it in, says when, and says why.

## Where a finding comes from

| Origin | Example | What changes it |
| --- | --- | --- |
| **Reported** by a document | A Form 1099-INT shows $400 in box 1 | A corrected document, or the person disputing it |
| **Stated** by the person | "My child lived with their other parent this year" | The person changing the answer |
| **Implied** by other findings | A child born in 2015 was under 17 at the end of 2025 | A change to a finding it follows from |
| **Assumed** by the product | The child lived with the person, who listed them as their child | Any reported, stated or implied finding that settles it |

All four are findings, and all four are part of the record.

- **Implied is not assumed.** An implied finding is as certain as what it rests
  on. A person who disagrees with one is disagreeing with something underneath
  it, and the product can name what.
- **An assumed finding gives way.** Better information replaces it. That is not
  a conflict and needs no warning.
- **Assumptions carry through.** A result that rests on an assumed finding is
  conditional on it, however many steps away it is.

## Positions

1. **Every result is conditional.** "Interest is $400, from the one statement
   on record" is true whether or not another statement exists. Missing
   information qualifies a conclusion. It does not prevent one. This never
   means guessing: an amount with no ordinary answer stays open (position 7).

2. **Completeness describes the record, not the world.** Asking for a
   calculation means "use what is here". The product doesn't ask whether a list
   is complete, box by box or at all. It asks about a gap only when something
   on record points to one, such as withholding with no matching income.

3. **Who could know the answer decides how the product gets it.**

   | Kind of fact | What the product does |
   | --- | --- |
   | What a document reports | Accepts it, and what it ordinarily implies |
   | The person's own life | Assumes the ordinary case, or asks if there isn't one |
   | What the law makes of the facts | Works it out |
   | Something the person can't check, such as whether a bank is genuine | Never asks |

4. **A question has to earn its place.** Ask only when the answer could change
   a result, nothing on record settles it, and there is no ordinary answer to
   assume. One question should not become fifteen.

5. **Knowing a distinction is not a reason to ask about it.** Three rules may
   treat a Social Security number three ways. The product holds that
   distinction for everyone and raises it only with someone it affects.

6. **"Some loan" is enough until a rule needs to know which loan.** A Form
   1098-E implies that a loan and a lender exist. A record of a specific loan is
   needed only when a rule must match two facts about the same one, or apply a
   limit to it.

7. **Some things have no ordinary answer.** A wage amount is one. A choice the
   law gives the person is another, because it is a decision and not a fact.
   The product leaves these open, and says what would follow from each
   possibility where it can.

## Saying what isn't known

"Unknown" covers several situations. The product should be able to say which
one applies, in a sentence.

| Situation | Example |
| --- | --- |
| **Not mentioned** | "No other interest is on record." |
| **Assumed** | "We assumed your child lived with you for more than half of 2025." |
| **Makes no difference** | "Your filing status doesn't affect this line." |
| **Would change the result** | "Any other taxable interest would add to this line dollar for dollar." |
| **No ordinary answer** | "Filing status is open. The standard deduction depends on it." |
| **Outside the product** | "We don't work out this credit for income earned abroad." |

A line can lack an amount while much can still be said about it. Reporting only
that it is blocked throws that away.

## The logic review

Every milestone gets one review pass that looks only at logic. It is not a
pass or fail decision, and it doesn't replace the review for correctness. It
needs no running interface. `docs/workflow.md` says when it happens.

Take each rule the milestone adds or changes, and ask:

1. **What already follows?** Which of its inputs are implied by something on
   record, or by another rule's inputs?
2. **What does each question buy?** Who could know the answer? Could any answer
   change a result? Is there an ordinary answer?
3. **What is the least the rule needs?** Start from the smallest record that
   gives a useful result. Then say what each further fact would change.
4. **What can be said without each input?** Write the sentence.
5. **Does it need to know which one?** If the rule names a loan, an account or
   an institution, say what matching or limit requires it.
6. **Is this fact already held?** Is it the same fact as one another rule reads,
   or one that differs in some case? Name the case.
7. **Does every input matter in the right direction?** Start from a synthetic
   record with every input the rule needs, so that it publishes a result. Remove
   each input one at a time, then reverse each one. A result that doesn't move
   when it should, or moves without saying why, is a finding.

Rules, questions and facts are in `packages/content/tax/2025/`. Question 7 can be
run against the engine: `tools/generate_stage3_scenarios.py` builds synthetic
returns and `tools/reference_outputs.py` runs them. The others need only the rule
and its source.

The reviewer reports statements of the form "this follows from that", "this
question can't change anything", or "this result ignores that fact". Each one is
fixed, added to the plan, or declined with a reason. A wrong result is a defect
and goes through ordinary review and repair.
