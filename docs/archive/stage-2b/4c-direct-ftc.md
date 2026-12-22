# 2B-4c · Direct foreign tax credit

The 23 current scope questions each have a layered answer. With ordinary
defaults on for `direct-ftc`, each unanswered condition takes the supported
value (`yes`). For an absence question that means the situation is absent,
even when the natural answer to the displayed question is “no”. This covers
the five other Schedule 3 credits and line 17 wherever they are read, including
Credit Limit Worksheet A. The former line 19 condition has no current question
and stays outside this set.

The credit election has its own node with no default. It remains the person's
choice. The Schedule A check is a separate determinable condition that the
same taxes are not also being deducted. It makes no election. The box 7
subtotal and filing status still determine whether the direct route is within
the limit before the rule reads the remaining Form 1116 condition.

## What retired

- `rule.direct-ftc-scope.no-schedule2-regular-tax-add-effective.v1` gave way
  to `no-schedule2-regular-tax-add-resolved`. Its `any_proves` child reads the
  resolved line 17 answer. An explicit absence proves the narrower absence.
  An assumed absence cannot contradict a recorded answer.
- `rule.direct-ftc-scope.no-line17-schedule2-additional-current-yes.v1`
  lost its only reader. The categorical line 17 answer supplies the proof
  directly. Opposing recorded answers now block with `LAYER_CONFLICT`.

## Questions and saves

The creditability and 16-day holding-period questions keep the IRS tests
because changing the tax type or shortening the holding period changes
eligibility. The tree describes each assumption. No question text changed.
Plain answers use the common supersession recorder. It uses the adopted
fact's nature to record an election with elective basis and asks before
retracting a line 17 answer that proves the opposite of a new shortcut.

Pin tests now follow line 1 through the resolved answers to the original
findings. Above the cap, the answered record has one additional published
scope answer. All other publications must still match the unanswered case.
