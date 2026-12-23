# 2B-4g · Sweep, posture-on corpus and Stage 3 scenarios

## What retired

- `rule.odc-child-marked-conflict` and `rule.odc-relative-marked-conflict`,
  with their symbols. A mark on either roster against "no other dependent" is
  already a `LAYER_CONFLICT` on `ctc.other-dependent-effective`, so these two
  could only publish 0 or wait. Schedule 8812 line 6 no longer reads them.
  Each also had a second path on `odc.*.inert-path-unwritten`, a placeholder
  that exists because `exclusive_presence` needed two paths. No recorder or
  question writes it. A record that asserted it by hand used to block line 6;
  now line 6 follows the person's answer, and the roster counts, which keep
  their placeholder path, still block when line 6 reads them.
- The `F1098_SCOPE_CONTRADICTION` branch on line 12e. "No statement" beside a
  recorded one is a `LAYER_CONFLICT` on the scope answer, and line 12e waits.
  The block code stays in the record schema and on the page, because schema
  edits in this stage are additive.

No other wrapper or proof lost its last reader. All 25 `*-current-yes` and
`*-current-no` proofs are still read, by a layered rule or by the indicator
that withholds one's default. That includes
`schedule2-partii-scope.no-line21-additional-taxes-current-yes`, which
Schedule 1 line 15 reads.

## What still uses `exclusive_presence`

94 rules, down from 110 at the start of Stage 2B. None is a wrapper that picks
between an answer and a proof.

| Use | Rules | Why it stays |
| --- | --- | --- |
| `*-current-yes` / `*-current-no` | 25 | Turns "answered this way" into 1 or 0 for a layered child. Reads no value when unanswered. |
| Sale and withholding subtotals | 29 | An empty family and a family with members publish different things. |
| Per-sale admission, identity and box 7 checks | 18 | Same, one sale at a time. |
| Earned income credit rosters and status | 5 | Same, for the child roster; two choose the married or separated source. |
| Counts, readiness, evidence and form lines | 17 | Same: a family with members, or none. |

## Posture-on corpus

Seven `demo/posture` lists: the four Stage 3 workspaces, one topic override
(`student-loan-interest` off), one `LAYER_CONFLICT`, and one family closed by
source completeness alone. The corpus is 943 lists.

## Stage 3 workspaces

`packages/sample_data/stage3/README.md` lists them. Scenario (c) has two, since
an exception can either change a figure or withhold it.

## Two defects the scenarios found, fixed here

- **A Form 8949 return would not open with source completeness on.** The
  attachment's finding id commits to its recorded resolution (2B-2c), but the
  explanation graph dropped the resolution, so the page validator could not
  confirm the id and refused the page. A graph node now carries its finding's
  resolution.
- **A noncovered sale waited on an answer no question asks.**
  `schedule-d-boundary.noncovered-in-class` is the one Schedule D boundary fact
  2B-4e did not default. It now takes the same posture-gated default as its two
  siblings: "yes", or "no" beside a corrected-basis or no-1099-B sale.

## Carried to 2B-4Z

- **A plain Form 1098 gets no mortgage defaults.** The four mortgage standing
  defaults resolve per borrowing link. Without one,
  `f1098-residence-interest-reason` reads the statement's own answers, so a
  person with one unlinked statement is asked all five questions. The Stage 3
  mortgage scenarios link the statement to its borrowing.
- **Student loan interest still asks five return-level questions** with defaults
  on: the four proof-backed scope questions (2B-3a gave them no default) and
  `legally-obligated-for-interest`.
- `odc.no-form-2555` is asked on a return with no dependents, though no form
  line waits on it.
- The six Schedule A boundary questions are asked for the Schedule A attachment
  on a return that takes the standard deduction. No form line waits on them.
- An explicit answer that replaces a declared default leaves the assumption
  tree. It is shown only among the line's sources.
- A line blocked by a `LAYER_CONFLICT` upstream still carries no reason sentence
  of its own (2B-4d). The tree shows both answers.
