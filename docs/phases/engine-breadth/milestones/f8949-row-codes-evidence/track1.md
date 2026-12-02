# Track 1 evidence for Form 8949 column (f)

## Changes

Core v119 republishes core v118’s calculation and attachment members with
registry and release v117. For a published Form 8949 attachment, the saved
presentation adds sale rows to the proceeds parts. Each row uses the source
finding already checked against the same subject’s proceeds publication.
Each row shows its existing sale or statement label in (a), proceeds in (d),
basis in (e), code letters in (f), and adjustment in (g). The same pinned
sale supplies the amounts and the basis and wash components that determine
the letters. Column (g) is empty when there is no adjustment and shows zero
when the components cancel. Boxes B/E and C/F use the recorded wash amount.
Code B for boxes B/E remains parked because their sale facts lack the broker
basis discrepancy. The existing amount parts and subtotals still draw
separately.

The production page includes the successor script when the saved model
carries sale rows. The demonstration harness follows the same rendering path.
Both paths use the existing citation site so the original buttons and
backlinks keep their identities. For v119, the saved explanation graph
includes the published attachment and its proceeds pins. Validation
follows those pins to match the row's subject, citation, label, letters,
and amounts to the same sale.

## Live controls

The real coordinator produced the saved model and Chromium rendered the
production page. The controls matched the rendered description, proceeds,
basis, letters, and adjustment to each sale subject. The two box B rows
share a label. The row with proceeds of 1,200 shows `W` and an adjustment
of 100. The row with proceeds of 1,000 has empty (f) and (g) cells.

| Demo sale | Box | Column (f) |
| --- | --- | --- |
| `demo.rowcodes.a.b` | A | `B` |
| `demo.rowcodes.a.w` | A | `W` |
| `demo.rowcodes.a.bw` | A | `BW` |
| `demo.rowcodes.a.bw-zero-net` | A | `BW` at zero (g) |
| `demo.rowcodes.b.w` | B | `W` |
| `demo.rowcodes.b.none` | B | Empty |
| `demo.rowcodes.c.w` | C | `W` |
| `demo.rowcodes.d.b` | D | `B` |
| `demo.rowcodes.d.w` | D | `W` |
| `demo.rowcodes.d.bw` | D | `BW` |
| `demo.rowcodes.e.w` | E | `W` |
| `demo.rowcodes.f.w` | F | `W` |

All 323 publication values matched across the two demo runs, including
Form 8949 amounts and subtotals and the published Schedule D and Form 1040
lines. The v118 saved model and served HTML matched the byte digests
captured before the build. The saved model validator rejected malformed
codes, mismatched citations, and duplicate subjects. Swapping the two
valid box B citations, codes, proceeds, or adjustments was also refused
before the page was served.

## Recorded replay after sale migration

[The Track 1 replay](track1_replay.py) uses the P0 census’s deduplicated
lists and existing sale migration. It runs each migrated list through the
live coordinator on v118 and v119, compares same-symbol publications
including itemized values, and checks each displayed label, amount, and
code against the v118 sale pins and column publications. The comparison pairs generated finding IDs by
publication identity before comparing references within a value.

In the replay after the repair, 764 of 775 lists saved on both cores.
Eleven failed at the migration step.
All 207,235 publication values and all displayed line values matched.
The same 310 lists published Form 8949. Their 371 proceeds rows gained a
column (f) cell. Of those, 187 show letters and 184 show an empty cell.

| Box | B | W | BW | Empty |
| --- | ---: | ---: | ---: | ---: |
| A | 80 | 27 | 11 | 14 |
| B | 0 | 3 | 0 | 55 |
| C | 0 | 5 | 0 | 35 |
| D | 37 | 20 | 2 | 9 |
| E | 0 | 2 | 0 | 61 |
| F | 0 | 0 | 0 | 10 |
| **Total** | **117** | **57** | **13** | **184** |

Reproduce the aggregate with
`env -u FORCE_COLOR -u NO_COLOR python3 docs/phases/engine-breadth/milestones/f8949-row-codes-evidence/track1_replay.py`.

## Second repair

A published v119 Form 8949 now requires its attachment root even if the
saved rows have been removed. Validation checks the attachment publication's
content ID and reconstructs each part in declaration order. Its heading,
subtotal, citations, and full row set must match the pinned itemization.

Five new cases reproduced acceptance on the curated base and were refused
after the repair. They remove the root and rows, remove a sale from the
display and its itemization, swap two row sets and their citations, swap
headings, or swap subtotals. The original v118 saved model and HTML still
match byte-for-byte.

The replay accepted all 371 expected sale rows, with all 207,235 publication
values matching across the 764 migrated saves.
