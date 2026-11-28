# ADR 0092 — Form 8949 columns are derived from the sale

- Status: **accepted** (owner, 2026-11-28, before Track 1)
- Date: 2026-11-28
- Tier: 2. This is a fact-shape, attachment-rule and presentation contract
  that successor sale stacks are written against.
- Evidence: `docs/phases/engine-breadth/milestones/sale-amounts-once-evidence/`
  (`p0.md`, `collection_probe.py`).
- Supersedes in part: the twin and triple scalar representation provisions
  of ADR 0054 and ADR 0061, for successor sale stacks only.

## Context

A sale with its amounts is recorded once as an object-valued fact. Form
8949 and the direct Schedule D lines also read separately asserted column
amounts (proceeds, basis and the column (g) adjustment) at the same sale
identity, and amounts-agree checks compare the two. ADR 0054 added those
companions because collection then summed only scalar members. Field reads
(ADR 0067) and same-run subject results (ADR 0077) now let a rule publish a
per-sale amount and a subtotal over those results with correct pins.

P0 on core v109 inventoried 28 companion fact types across ten sale types
and 20 questions that target them. A scratch successor derived the per-sale
proceeds and their subtotal from the sale objects alone. The remaining gap
is the attachment: its positive row sets admit only asserted members, the
runner pins itemized rows as assertions, and the saved-page projector
requires each row to be a recorded assertion.

The owner directed on 2026-11-27 that amounts be captured once, and that a
second representation cross a named boundary with a known flow. On
2026-11-28 the owner chose derivation from the sale (route A) over an
entry-time contribution that keeps both stored shapes, chose to migrate
saved returns, and chose that a disagreeing sale object wins silently.

## Decision

1. **Capture once on the sale.** The sale object is the only recorded
   source of its amounts. A successor core publishes one derived numeric
   result per current sale for each applicable column, from the sale's
   fields (and the code B expression). Zero and missing stay distinct.
2. **The second representation is a same-run derivation.** Each derived
   column names its rule, adopted package and exact sale finding. Its
   provenance leads to the sale. A changed or withdrawn sale yields a new
   result in the next run; no derived column outlives its sale.
3. **Attachments itemize derived results.** A new attachment-rule schema
   version admits a positive row set declared over a per-subject derived
   result, with the same exact subject coverage the subtotal uses. The
   runner pins those rows as derived findings and blocks on a missing,
   ambiguous or blocked subject before tie-out. The projector resolves each
   row through its publication act and on to the sale. One shared function
   performs any row-to-publication comparison that more than one layer
   needs. Existing assertion-only row sets keep their meaning.
4. **Retire the duplicates on the successor.** The successor retires the
   companion fact types, their families and closures, the amounts-agree
   checks and the questions that target them. A wrong amount is corrected
   by editing the sale record, which supersedes it; the derived columns
   follow in the next run. A question about a sale's amount links to that
   sale's field.
5. **Saved returns migrate.** Every published citizen, pin and older-core
   read is unchanged, and recorded returns move to the successor by a
   migration proven against every recorded list. Where a saved return's
   sale object and companion amounts disagree, the sale object's amount is
   used, with no note on the page. The migration replay names every
   return whose numbers, dispositions or codes change.
6. **Preserved.** ADR 0066's constraints, cross-family identity protections
   and consumer closure; existing arithmetic and attachment tie-outs.

## Trusted inputs

The checksum-verified package and release and their exact declarations; the
current sale finding with its identity, horizon and closure authority; the
same run's subject results and dispositions, joined by declared identity,
whose ids and pin versions match their publication acts. Display labels are
presentation data and carry no identity.

## Acceptance conditions

A valid saved attachment on the successor with only the sale objects'
amounts; pinned cases for mixed terms, every sale class, a closed-empty
source, a real zero, an unclosed source, blocked and ambiguous subjects,
correction, removal and replacement, valid and invalid wash adjustments,
code B with reported and corrected basis, and older cores. Controls fail
when a row is deleted, duplicated, reordered, misattributed or replaced,
when both representations are admitted, or when the source, member
validation or tie-out is lost. The migration preserves the recorded
outcome census and error set except the named returns whose copies
disagreed, and each of those changes only by the sale object's amount.
