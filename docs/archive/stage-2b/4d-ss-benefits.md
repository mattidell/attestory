# 2B-4d · Social Security benefits scope

Nine Social Security scope answers are layered nodes with an ordinary
default. Each publishes a `-resolved` symbol that the worksheet and line 6c
read. With ordinary defaults on for `social-security-benefits`, an unanswered
condition takes `yes`, which for these absence questions means the situation
is absent.

The lump-sum election has its own node with no default. It remains the
person's choice and shows as left with the person.

| Answer | Combine | Proof |
| --- | --- | --- |
| the six answers with no wrapper, other than the lump-sum election | `all` | none |
| `no-traditional-ira-deduction` | `any_proves` | Schedule 1 line 20 "no IRA deduction" |
| `no-form-2555` | `any_proves` | earned income credit "none of these apply" |
| `no-form-4563` | `any_proves` | Puerto Rico or Samoa, student-loan Form 4563, or child-tax-credit exclusion |
| `no-lump-sum-election` | `all` | none; no standing default |

The proofs still read the recorded answers of those other topics, so an
assumed absence elsewhere does not prove a Social Security answer. A recorded
"no" against a still-present proving "yes" is a `LAYER_CONFLICT`. The
dependent line is blocked, and the assumption tree shows both answers and what
each choice would replace.

For 2B-4g: a line blocked by a `LAYER_CONFLICT` carries no reason sentence of
its own, in this topic or any other.

## An answer in another topic can withhold a default

The `*-current-yes` proofs return 0 for both "no" and silence, so a default
beside them could contradict something the person already said.

- Student-loan or other-dependent Form 2555 filed, or a Schedule 8812
  Form 2555 amount, withholds the Social Security Form 2555 default.
- Student-loan Form 4563 filed withholds the Social Security Form 4563
  default.
- Student-loan Puerto Rico or American Samoa income, or Form 4563 filed in
  either topic, withholds the Puerto Rico and American Samoa income default.
- A child-tax-credit answer that excluded Puerto Rico income or a Form 4563
  amount exists withholds both the Form 4563 and Puerto Rico defaults,
  because that answer does not say which one is present.
  `ctc.no-puerto-rico-or-4563-exclusion-current-no` records it.
- A Schedule 1 line 20 IRA deduction withholds the Social Security IRA
  default. `no-line20-ira-deduction-current-no` records that contrary answer.

Only the default is withheld. A proof recorded in another topic still settles
the node beside a contrary answer, as it did before. `form-2555-indicated` and
`form-4563-indicated` carry that, on the model of lane 4f.

A Puerto Rico or American Samoa income answer does not withhold the Form 4563
default. That income is unsupported on line 6b, so the line already waits for
the income question, and "no such income" there proves no Form 4563.

The earned income credit list is not on this list. Its answer covers ten
situations, so "one of these applies" says little about Form 2555 and does not
withhold the default. Lane 4f treats it the same way.

When the default is withheld and the Social Security question is unanswered,
the resolved rule blocks `DEPENDENCY_ABSENT` and names that question.

## Form SSA-1099 box 6

`ssa1099-box6` is a per-statement amount. Its rationale rejects a default:
a missing withholding was treated as absent and published a wrong line 25b.
The amount stays asked, including an explicit $0. Line 6b does not read it.

## What retired

- `rule.ss-benefits-scope.no-form-2555-effective`
- `rule.ss-benefits-scope.no-form-4563-effective`
- `rule.ss-benefits-scope.no-traditional-ira-deduction-effective`

Their `*-current-yes` and `*-current-no` proofs stay. Other topics still
read them.

## §5a item 7

Every defaulted question in this area is absence-phrased or inverted. The
standing default absorbs them, so they keep their wording and are asked only
when the default is withheld or off. The lump-sum question stays asked.
Form 2555 and Form 4563 keep "Are you filing…?" because that is the IRS form
test.

Pension line 5b and unsupported line 1 entries are completeness questions
whose families are not recorded, so their default follows ordinary defaults
rather than source completeness. The tree says what to check.

## Recorders

No recorder in `packages/tax/` writes these answers. They are saved through
`record_answers_durably`, which already asks for confirmation.

## Corpus

`compare --summary` over 936 lists, whose posture keeps new defaults off:

- added: 14 rules, 52,416 paths (ten resolved rules, two `current-no` and two
  `indicated` helpers)
- retired: 3 rules, 11,232 paths
- dependency change: 55 `missing` paths on the worksheet and the two line 6c
  rules
- value change: 2,289 `depends_on` paths on the same three rules

Every `missing` and `depends_on` change swaps a raw or `-effective` name for
the matching `-resolved` name, checked one for one. No amount, disposition,
code, line or attachment changed, and no list holds a shortcut against a
proof.

`refresh` rewrote `tests/fixtures/reference_outputs/records.json.xz` after that
summary was reviewed.
