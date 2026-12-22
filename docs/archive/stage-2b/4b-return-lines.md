# 2B-4b · Line 2a, W-2G, Schedule 1-A, QBI and return-level lines

Fourteen scope answers are layered nodes. Each publishes a `-resolved` symbol
that its readers use. With ordinary defaults on for its scope, an unanswered
condition takes `yes`, which for these absence questions means the situation
is absent. The Form 1099-INT answer is the exception, below.

| Posture scope | Answers |
| --- | --- |
| `tax-exempt-interest` | the seven `line2a-scope.*` conditions other than Form 1099-INT |
| `gambling-winnings` | `w2g-scope.no-sch1-other-income-except-w2g` |
| `additional-deductions` | Schedule 1-A Parts II to IV and QBI |
| `return-level-lines` | Schedule 2 Part II, lines 29 to 31, line 38 |

## Form 1099-INT box 8

The Form 1099-INT answer is `combine: same` over one helper,
`line2a-scope.f1099int-box8-proof`. It publishes "no" only when recorded box 8
interest is above zero, and nothing otherwise, so it never proves an absence.
Its "yes" branch is unreachable behind the guard and declares the node's
domain for the layered reader. `f1099int.b8-recorded-amount` stays as its
input. Its standing default follows source completeness for the box 8 family,
not ordinary defaults, because that answer is about whether the statements
are complete. As with any answered "yes", an explicit "not complete" closure
does not withhold it while that posture is on. Admission already refuses a "yes" answer beside a box 8 member, so
`LAYER_CONFLICT` appears only on a record that skipped admission.

## What retired

- `rule.line2a-scope.f1099int-tax-exempt-effective` gave way to the layered
  node and its box 8 child.

## What stayed

- `schedule2-partii-scope.no-line21-additional-taxes-current-yes` is read only
  by the Schedule 1 line 15 rule, which belongs to the Schedule 1 lane.

## §5a item 7

Every question in this area is absence-phrased or a threshold test. The
absence questions are absorbed by the standing default and keep their wording.
The line 38 question keeps the Form 2210 safe-harbor test, because changing
the amounts changes the answer. The defaults for Schedule 1-A, lines 29 to 31
and QBI rest on weaker evidence than the rest, so the tree says what to check.
