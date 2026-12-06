# Capital gains, Schedule D, and Form 8949: a working map

A lightly held map of how the 2025 package handles sales and capital gains.
The JSON content under `packages/content/tax/2025/` is authoritative; this
note exists so a reader can see the shape without reading eleven archived
ADRs (0038, 0050, 0052–0062, 0092). Edit freely.

## What the person supplies

- **Sales** from Form 1099-B, one object per sale, captured once: proceeds,
  basis, dates or holding period, whether the security was covered and whether
  basis was reported to the IRS, and adjustment codes and amounts. Every Form
  8949 column is derived from the sale object in the same run, so correcting a
  sale corrects its columns.
- **Capital gain distributions** (1099-DIV box 2a), in their own family.
- **Prior-year carryover authority**: five 2024 return line facts, keyed by
  tax year 2025 and source tax year 2024 — or a declared "no inbound capital
  loss carryovers".
- **Declared absences** for sources outside the supported classes (other
  Schedule D sources, other 8949 adjustments, lines 18–19 sources, digital
  assets, QOF), each a yes/no the person answers rather than a silent zero.

## How it flows

1. Covered sales sort into short- and long-term gain-or-loss families; wash
   sales (code W) are recognized per sale. Unsupported adjustment codes block
   rather than compute.
2. Form 8949 is an attachment: itemized per sale, with column (h) derived per
   sale, tied out against the subtotals it feeds.
3. Schedule D lines stay signed through line 16. If line 16 is a loss, line 21
   applies the current-year loss limit using the filing-status parameter. The
   Capital Loss Carryover Worksheet runs only when prior-year authority is
   supplied. No 2026 carryover amount is published.
4. Form 1040 line 7a takes line 16 (or line 21 for a loss), or, under
   Exception 1 (no Schedule D required, distributions only), the box 2a
   distributions with line 7b checked. Exception 1 is four separate yes/no
   answers plus a checked conclusion; a contradiction between the answers and
   the sales on file blocks in either order.
5. Line 16 tax uses the Qualified Dividends and Capital Gain Tax Worksheet
   when a preferential base exists. The base comes from one
   `selected-preferential-base` producer that floors at zero; qualified
   dividends of zero reach the worksheet through declared absence, not
   assumption.

## Outside the supported class

Adjustment codes other than W, noncovered-basis edge cases beyond the current
fact types, MFS limits on line 21, collectibles and section 1250 gain, and
2026 carryover publication. A workspace with these blocks with a named reason.
