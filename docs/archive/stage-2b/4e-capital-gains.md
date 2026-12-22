# 2B-4e · Capital gains

One ordinary-defaults scope, `capital-gains`, covers this topic.

## Questions that take an ordinary default

Each keeps its fact, wording and readers. Its binding is a posture-gated
`optional_default`, the mechanism the Form 1098 and Form 1099-K boxes use.
`when_recorded` on the binding names recorded facts that change the usual
default or withhold it.

| Question | Default | Recorded facts, and what they give instead |
| --- | --- | --- |
| `exception1.only-box2a-capital-gains` | "yes" | any sale, a "yes" to a "did you sell" question, or "no" to the Form 8949 question: "no" |
| `exception1.no-capital-losses` | "yes" | a 2024 Schedule D line 7, 15, 16 or 21, or "no carryover" answered as a carryover: asked |
| `exception1.no-qof-deferral`, `exception1.no-boxes-2b-2c-2d` | "yes" | none |
| `schedule-d-boundary-no-form8949-sources` | "yes" | a wash-sale, unreported-basis, corrected-basis or no-1099-B sale, or a "yes" to a "did you sell" question: "no" |
| `schedule-d-boundary-no-inbound-capital-loss-carryovers` | "yes" (none) | a 2024 Schedule D line 7, 15, 16 or 21: asked |
| `schedule-d-boundary-no-other-form8949-adjustments` | "yes" | an unreported-basis, corrected-basis or no-1099-B sale: "no" |
| `schedule-d-boundary-form8949-in-class` | "yes" | a corrected-basis sale: "no" |
| `schedule-d-boundary-form8949-code-b-in-class` | "yes" | none |
| Schedule D boundary facts with no question: other sources, lines 18 and 19, Form 1099-DA or opportunity fund | "yes" | none |
| `f1099b-noncovered-sold`, `f1099b-code-b-sold`, `f8949-no1099b-sold` | "no" | a sale of that kind: "yes" |
| `f1099b-statement-box7-loss-not-allowed` | "no" (unchecked) | none |

The classes come from `docs/plans/question-rationale/rationale.json`. The three
boundary facts with no question are included because a long-term sale return
blocks on them and the page has no question to ask.

A recorded fact changes only the default. An answer the person gave still wins.
`require_paired` counts a statement whose box 7 is answered by the default, and
only while the posture is on.

## Box 4 presence

`rule.f1099b.no-sale-box4-effective-presence.v1` keeps its id and symbol and is
now a layered rule with a "no" default. Its aggregate evidence is a symbol
child, fed by a new boolean helper over the positive total. The exclusive
presence form is gone. An explicit "no" beside a positive amount is now a
`LAYER_CONFLICT`; the amount used to lose. Line 25b waits for the result.

## Why declared defaults and not layered rules

Layered rules publish a new symbol that every reader must move to. For these
questions that removed the page's answer sentences and question sentences, and
left blocked rows on complete returns that never needed the answer. A declared
default keeps the fact's own symbol, so nothing changes with the posture off.

## Known limits

- "No capital losses" stays "yes" beside a recorded loss sale. The sale already
  makes the only-box-2a answer "no", so no figure depends on it.
- A declared default does not pin what was absent. A first sale or 2024 line
  recorded later does not displace an assumed answer already published; the next
  run resolves it again, and lines that read sales are displaced by their own
  pins. This is how every declared default behaves since 2B-2f.

## Left asked

- `f1099b-statement-box4-withholding-reported` and both box 4 amounts. A
  standing "no" would drop withholding without the person having said anything.
- Sale amounts, box 1g flags and sale recording are outside this lane.

## Question wording (§5a item 7)

The four Exception 1 questions and the Schedule D boundary questions ask about
absence. The default absorbs them, so they keep their wording and are asked
only when it is off or a recorded fact withholds it.

## Tests

`tests/test_capital_gains_layered_slice.py` holds the box 4 grid on both runners
and `tests/test_capital_gains_layered_live.py` the live witnesses. Older tests
that said these facts have no default now say the default is posture-gated.
