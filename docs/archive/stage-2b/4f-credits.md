# 2B-4f · Credits, return level

## Questions that take an ordinary default

One posture scope, `child-and-earned-income-credits`, covers the three. Each
question keeps its fact and wording; a new effective rule resolves it.

| Question | Effective symbol | Proof | Default |
| --- | --- | --- | --- |
| `ctc-no-puerto-rico-or-4563-exclusion` | `ctc.no-puerto-rico-or-4563-exclusion-effective` | the Social Security benefits "no Puerto Rico or American Samoa income" answer | "yes" (no exclusion). Schedule 8812 lines 2a and 2c. |
| `sch8812-line2b-no-form-2555-amounts` | `ctc.sch8812.no-form-2555-amounts-effective` | the earned income credit answer | "yes" (no amounts). Schedule 8812 line 2b. |
| `eic-no-unsupported-situations` | `eic.no-unsupported-situations-effective` | none; a recorded Form 2555 filing decides "no" | "yes" (none apply). Line 27a, the child tax credit filer test and Schedule 8812 line 18a. |

The classes come from `docs/plans/question-rationale/rationale.json`: all three
are scope exclusions. The first two are rated strong and the third moderate,
because only correspondence from the IRS tells a person about a Form 8862
requirement. The effective rule leaves that with the person.

## An answer in another topic can withhold a default

The proofs of other topics are 1 for "yes" and 0 for both "no" and silence, so
a default beside them could contradict something the person already said.

- **Form 2555 filed** (Social Security benefits, other dependents, student loan
  interest, or a line 45 or 50 amount) decides the earned income credit answer,
  since Form 2555 is on its list. Four `eic.form-2555-filed.*` rules, one per
  topic, carry it and are inapplicable when that topic does not say so. A
  recorded "none apply" beside one is a `LAYER_CONFLICT` that names only the
  topic that disagrees, so confirming never retracts an answer that agrees.
- **Form 2555 filed** does not say whether line 45 or 50 has an amount, and
  **Puerto Rico, American Samoa or Form 4563** answers do not say whether an
  amount was excluded. `ctc.sch8812.form-2555-indicated` and
  `ctc.puerto-rico-or-4563-indicated` withhold the default, and lines 2a, 2b
  and 2c ask their own question as they did before.

Seven `*-current-no` rules read those answers, on the model of the one the
Social Security topic already had.

## Wrappers folded into `any_proves`, with no default

`ctc.spouse-ssn-or-itin-effective`, `odc.spouse-tin-effective`,
`odc.taxpayer-tin-effective`, `odc.no-form-2555-effective`,
`eic.not-claimable-as-dependent-effective` and `ctc.other-dependent-effective`
keep their ids and symbols. The spouse rules still apply only to a joint
return. `odc.no-form-2555` is not an identity attribute; it has no default for
the reason `sli-scope.no-form-2555` has none. A mark on either roster proves
that there is another dependent, so `ctc.other-dependent-effective` qualifies
on "no".

An answer that contradicts a proof used to win. It is now a `LAYER_CONFLICT`.

## Retired

Nothing retired. Every `*-current-yes` proof the wrappers read still has a
reader.

For 2B-4g: `odc-child-marked-conflict` and `odc-relative-marked-conflict` can no
longer reach their `DEPENDENCY_INVALID` branch, because the effective answer
conflicts first.

## Scheduling

Lines 2a, 2b and 2c, the credit gates and line 18a read an effective answer
through `conditional_dependency_set`, which is not in `requires`. The forward
runner could try such a reader before the answer's rule had run, and the block
was final. Whether it happened depended on member order. The reference runner
demands the member first, but a layered member can settle only at saturation,
so it could block too. Both now wait while a member the rule would block on may
still arrive. No corpus record moves with it.

## Question wording (§5a item 7)

- `sch8812-line2b-no-form-2555-amounts` and
  `ctc-no-puerto-rico-or-4563-exclusion` ask about absence. The default absorbs
  them, so they keep their wording and are asked only when it is withheld or off.
- The citizenship, Social Security number, main-home, joint-return and
  `dtb-child-other-will-claim` questions keep their wording. They restate IRS
  eligibility tests, and rewording one could change which test it answers.

## Recorders

No recorder in `packages/tax/` writes these answers. They are saved through
`record_answers_durably`, which already asks for confirmation.

## Tests

`tests/test_credits_layered_slice.py` holds the grid on both runners and
`tests/test_credits_layered_live.py` the live witnesses. Retargeted tests now
expect the effective symbol where a rule named the raw fact, and two that
recorded a credit answer against line 12a now expect the conflict or give
line 12a the matching answer.
