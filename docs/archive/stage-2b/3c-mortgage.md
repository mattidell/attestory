# Stage 2B-3c — Mortgage on Layered Rules Ledger

## Converted to `layered`

1. `tax.us.2025.rule.owes-the-loan-effective-answer` (`v1`, publishes `tax.us.2025.f1098.effective-owes-the-loan`)
   - Shortcut (`node`): `tax.us.2025.mortgage.shared-owes-the-loan` (`v1`)
   - Child (`combine: "same"`): `tax.us.2025.f1098.owes-the-loan` (`v2`)
   - Standing default: `"yes"` under `mortgage-interest` (2025 Pub. 936 / Schedule A line 8a ordinary case: the filer or joint-filing spouse on Form 1098 is legally liable for the loan).
2. `tax.us.2025.rule.no-one-else-owes-it-effective-answer` (`v1`, publishes `tax.us.2025.f1098.effective-no-one-else-owes-it`)
   - Shortcut (`node`): `tax.us.2025.mortgage.shared-no-one-else-owes-it` (`v1`)
   - Child (`combine: "same"`): `tax.us.2025.f1098.no-one-else-owes-it` (`v2`)
   - Standing default: `"yes"` under `mortgage-interest` (2025 Pub. 936 ordinary case: no co-obligor outside the filing unit).
3. `tax.us.2025.rule.this-is-the-original-loan-effective-answer` (`v1`, publishes `tax.us.2025.f1098.effective-original-loan`)
   - Shortcut (`node`): `tax.us.2025.mortgage.shared-original-loan` (`v1`)
   - Child (`combine: "same"`): `tax.us.2025.f1098.this-is-the-original-loan` (`v2`)
   - Standing default: `"yes"` under `mortgage-interest` (2025 Pub. 936 ordinary case: original home acquisition loan rather than a refinance).
4. `tax.us.2025.rule.mortgage-credit-certificate-received-effective-answer` (`v1`, publishes `tax.us.2025.f1098.effective-credit-certificate`)
   - Shortcut (`node`): `tax.us.2025.mortgage.shared-credit-certificate` (`v1`)
   - Child (`combine: "same"`): `tax.us.2025.f1098.mortgage-credit-certificate-received` (`v2`)
   - Standing default: `"not-received"` under `mortgage-interest` (2025 Schedule A line 8a / Form 8396 instructions ordinary case: no mortgage credit certificate received).
5. `tax.us.2025.rule.what-the-money-paid-for-effective-answer` (`v1`, publishes `tax.us.2025.f1098.effective-proceeds-use`)
   - Shortcut (`node`): `tax.us.2025.mortgage.shared-proceeds-use` (`v1`)
   - Child (`combine: "same"`): `tax.us.2025.f1098.what-the-money-paid-for` (`v2`)
   - Standing default: none (proceeds use is a classification).
6. `tax.us.2025.rule.f1098-scope.mortgage-statement-effective` (`v1`, publishes `tax.us.2025.f1098-scope.mortgage-statement-effective`)
   - Shortcut (`node`): `tax.us.2025.f1098-scope.no-mortgage-statement` (`v1`, boolean)
   - Child (`combine: "all"`): symbol `tax.us.2025.f1098-scope.statement-recorded` (new helper `tax.us.2025.rule.f1098-scope.statement-recorded`, `v1`, which publishes `true` when the closed Form 1098 family has at least one box 1 statement and is inapplicable when empty)
   - Standing default: `true` under `mortgage-interest` (no Form 1098 mortgage interest statement received when the closed Form 1098 family is empty).

## Retired Rules (zero remaining readers)

The ten local and shared count helpers previously required only by the five `*-effective-answer` rules, and their result types, are retired because layered `combine: "same"` reads the shared and local fact types directly on the `borrowing-inclusion` subject:

- `tax.us.2025.rule.f1098-local-owes-the-loan-count` (`v1`)
- `tax.us.2025.rule.f1098-local-no-one-else-owes-it-count` (`v1`)
- `tax.us.2025.rule.f1098-local-what-the-money-paid-for-count` (`v1`)
- `tax.us.2025.rule.f1098-local-this-is-the-original-loan-count` (`v1`)
- `tax.us.2025.rule.f1098-local-mortgage-credit-certificate-received-count` (`v1`)
- `tax.us.2025.rule.mortgage-shared-owes-the-loan-count` (`v2`)
- `tax.us.2025.rule.mortgage-shared-no-one-else-owes-it-count` (`v2`)
- `tax.us.2025.rule.mortgage-shared-what-the-money-paid-for-count` (`v2`)
- `tax.us.2025.rule.mortgage-shared-this-is-the-original-loan-count` (`v2`)
- `tax.us.2025.rule.mortgage-shared-mortgage-credit-certificate-received-count` (`v2`)

## Unchanged

- `tax.us.2025.rule.f1098-line8a` (`v6`) keeps its `basis` until 2B-3d.
- The three Form 1098 `optional_default` bindings (`f1098-statement` scope) stay as 2B-2f set them.
- `packages/derivation/presentation/topics/mortgage/` is untouched (2B-3d).

## Behavior notes

- `cannot-tell` is listed with the `fails` values of the five answers, so an answer of "I can't tell" still publishes as it did and line 8a decides what it means. It is not left unresolved.
- An explicit "no statement" beside a recorded statement now blocks `LAYER_CONFLICT` on the scope rule. Line 12e then blocks `DEPENDENCY_ABSENT` on that answer, so its own `F1098_SCOPE_CONTRADICTION` branch no longer fires when the family is closed. The branch stays for the 2B-4g sweep.
- An open Form 1098 family still asks only whether the family is complete. A closed, empty one still asks the scope question.
