# Interest, dividends, and Schedule 1 Part II: a working map

A lightly held map of the 2025 package's interest, dividend, and adjustment
lines. The JSON content under `packages/content/tax/2025/` is authoritative;
accrued interest on purchased bonds is mapped in
`taxable-interest-translation.md`. Replaces the tax specifics of archived ADRs
0026, 0035, and 0065. Edit freely.

## Interest (Schedule B, Form 1040 line 2b)

- Each 1099-INT is a statement keyed by payer, tax year, and the payer's
  reference. Box amounts form source families; each box closes independently.
- Line 2b is a declared composition of the interest subtotals it covers, not a
  sum of whatever is present. Subtractive adjustments (accrued interest,
  nominee interest) enter as their own declared terms. K-1 interest and market
  discount are named as outside the class.
- Schedule B is an attachment; statements with cents itemize as entered and the
  line rounds once at its total.

## Dividends (lines 3a and 3b)

- Ordinary dividends (1099-DIV box 1a → line 3b) and qualified dividends (box
  1b → line 3a) are two per-box families over the same statements.
- A `dividend-universe.v1` citizen names which boxes the package composes;
  boxes it does not compose are recorded as such, not dropped.
- A statement whose qualified amount exceeds its ordinary amount is rejected at
  admission. Capital gain distributions (box 2a) go to line 7a (see
  `capital-gains-and-schedule-d.md`).

## Schedule 1 Part II and line 26

Line 26's universe is declared: twelve Schedule 1 lines the package does not
compute (lines 11–20, 23, 25), each answered as absent and contributing $0;
line 21 (student loan interest), computed; and line 22, a structural $0 with no
entry box. If any absence answer is "no", line 26 blocks as out of scope
(`SLI_SCHEDULE1_PART_II_OUT_OF_SCOPE`) rather than understating the
adjustments. Later core versions may compute more of these lines; the content
is authoritative.
