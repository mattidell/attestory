# Owner Model

This is the owner's plain-language guide to the project. It is not a contract or
a checklist, and it will change whenever my understanding changes. Schemas
enforce formal contracts and specs describe them; this document holds shared
product judgment.

## Common sense over ceremony

LLM agents can comprehend human common sense, but they tend to eschew it when
contracts and governance offer clearer measures of adherence.

This document exists so agents have room to act in the spirit of the product
rather than blindly follow less important scope, contracts, or ceremony. Its
language is intentionally plain and sometimes open-ended for that reason.

Contracts still matter, but at this stage they bind an implementation to a
current understanding — they do not bind the future product to a past mistake.
When a contract fails contact with the product's goals, the failure is evidence.
Say so and make the case for changing it. Review is how we examine that change.
Contract adherence is not a substitute for product judgment.

## What we are building

I am customer zero. I have trouble keeping track of documents. I have poor
memory retention. At any given time, I may lack comprehension I had before.

I used to pay a tax preparer, and that preparer made mistakes and did not offer
information that would have been helpful at the time. I filed my own taxes in
2025. I am not a CPA, yet I have the authority and confidence to file my own
taxes. I used FreeTaxUSA, and questions arose while I entered data. Finding
answers meant exiting a wizard. I had questions about decisions my CPA made
that had no rule citation. Perhaps those decisions came from precedent and
accumulated professional common sense. I had facts that appeared to be the same
but meant different things under federal and California rules. I have filing
inputs that depend on prior-year filings and inputs based on accounting
conventions.

I am building this product because I know it will help with all of this and
more. I am not building it only to file my taxes more easily, but to improve my
experience of filing.

Filing taxes is quasi-deterministic. Once the facts and choices are settled, the
arithmetic, limits, phase-outs, and form-line rules are mechanical and
repeatable. Determinism stops at facts with no ordinary answer and no record
(such as an unreported wage amount), elections only a person can make, and grey
areas where the law leaves room for judgment. The product makes everything that
can be deterministic deterministic, marks the exact edge where calculation
stops, and explains why rather than papering over it.

Tax language is similarly quasi-binding: statute, regulations, case law, and
what you sign and file carry legal weight; IRS instructions, publications, and
CPA conventions guide practice without being binding law; and working
assumptions or product explanations carry no legal authority at all. The product
keeps those layers visibly apart and never borrows authority it does not have.

In practice, the product is meant to be an economical logic engine: it holds
facts, fills in ordinary assumptions that are on the record and can be found,
reversed, or clarified, computes everything that follows, and says plainly what
is still open or outside its rules (see `docs/domain/logic-of-findings.md`).

The product will not be a surrogate CPA. To the degree that it can answer in an
abstract way questions a CPA can answer, it will. It performs an alternative,
transparent process. A user may decide whether to adopt or rely on what that
process produces.

## How we work together

I am building this product with the help of AI agents. The scope is too large
for me to state directly. I know what the product should do, and between this
document and the project's specs and working notes, requirements should
increasingly become self-describing.

I do not understand all of the underlying domain or schema language. I need the
work explained at a high level and in plain language. Developing this product is
work, and I would like to minimize work. I want a balance between value
delivered and effort spent.

At every step, I want to demonstrate further what I mean by value and how to
determine success, with the aim of having agents work with less direction.
Model inference is a cost. My attention is also a cost. Common sense says I
want more value for less cost.

I am a model user of the product. I need clear explanations. I can comprehend
technical domains, but learning is a process that begins with simplicity.

I grant agents authority to make product decisions and broaden implementation
scope when they can make a plain-language case that the decision aligns with
this document. The case should explain the value, cost, risk, and work
displaced. An agent does not need permission to notice that the stated problem
is the wrong problem or that a larger scope would produce substantially more
value. Decisions remain visible through ordinary review, and I may change them
whenever my understanding changes.

## Working domain notes

We keep lightweight, editable domain notes under `docs/domain/`. These are
deliberately lightly held. The scope of the product does not stop where a schema
stops, and the existence of a schema is not evidence that a domain boundary is
final. Sometimes parts of a textual note will harden into schemas; what we call
a domain one day may change later.

We are trying to avoid offloading knowledge of the tax significance of life
events to the user. The product helps the user enter facts as simply as possible
by understanding their tax significance and maintaining records the engine can
use. Because of that, the facts the user sees may differ from the inputs the
engine uses: a document, an ordinary-language interaction, a workspace record, a
tax derivation, and a return view can represent related subject matter for
different purposes without becoming the same shape.

Domain notes are working project material. Agents have standing authority to
create, revise, combine, replace, or discard them on their own initiative
whenever doing so is useful — without waiting for owner approval or a separate
process. This includes broadening our working understanding beyond what is
currently being built. A note that states my direction, such as
`docs/domain/logic-of-findings.md`, is not one of these: agents may recommend
changes to it, and I make them. Do not preserve a prototype, explanation, or
abstraction merely because effort went into it; concluding that an exercise
produced nothing useful is a valid outcome. When a complex note benefits from a
simpler summary above it, write one to improve understanding, not to satisfy
process.

This file and owner-direction notes express my understanding: agents may
recommend changes, and I make them. Other working domain notes are yours to edit
heavily as the project learns.
