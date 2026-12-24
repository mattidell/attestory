# Act Log and Currency

How the workspace is stored, how it changes, and how "current" is computed.
Serves invariants 1–4 and 7. Code: `packages/kernel/`, plus
`packages/derivation/records.py` and `projection.py`.

## The act log

- One append-only JSON Lines file per workspace, `acts.jsonl`
  (`packages/kernel/act_log.py`). Each line is a complete `act.v1` envelope:
  `act_id`, `kind`, `actor`, `at`, `committed_against` (the revision it was
  written against), and a `payload` validated against the kind's own schema.
- A revision is a position in the sequence. `append` refuses a stale expected
  revision, a mismatched `committed_against`, or a duplicate `act_id`; then it
  validates the act against the projection of everything before it, and only
  then writes one newline-terminated line, flushed and fsynced.
- `append_batch` writes a whole save to a `.pending` file and renames it over
  the log, so a save is all of its acts or none.
- A partial trailing line (no newline) is detected and quarantined, never
  repaired; the workspace is simply shorter. A malformed line anywhere else is
  corruption and halts reads.
- Everything else — current state, read models, coverage — is a projection
  (`findings.project`) rebuilt from the log. A stored materialization must
  diff clean against recomputation (`currency.assert_materialization_matches`).

## What acts exist

Kernel kinds (`findings.KERNEL_ACT_KINDS`): `evidence-submitted`,
`evidence-replaced`, `assertion`, `entity-introduced`, `entity-superseded`,
`bundle-adoption`, `horizon-genesis`, `member-transition`, `family-handover`,
`contribution`, `migration-adoption`, `finding-retracted`. Other families
project their own kinds from the same log and ignore the rest:
`derived-publication`, `package-adoption`, `surface-adoption`, and the
calculation-authorization kinds (`workspace-authorization.md`).

- **Assertion** records a `finding.v2`: the answer to one fact, with a basis
  (`documentary`, `attested`, `elective`), optional evidence ids, and optional
  `capture` of presented versus asserted values.
- **Contribution** is a manual-entry batch as its own event
  (`packages/kernel/contribution.py`). Findings it produces carry
  `contribution_id` as provenance only — never a derivation edge.
- **Membership** of a source family changes only through `member-transition`;
  the kernel enforces the horizon chain (one genesis per family and scope,
  successors only from the current predecessor, ids never reused) in
  `packages/kernel/horizons.py`. `family-handover` carries a chain across
  family versions and remembers retirement, refusing genesis on a retired
  chain and reverse handover.
- **Retraction** (`finding-retracted`) ends one finding's current standing
  without naming a replacement value. It is gated by the fact type's
  supersession policy and refused for a finding already corrected away,
  retracted, or displaced. A retracted source-family member may be restored
  only along its recorded removal lineage.
- **Migration adoption** retires named predecessor facts and findings and
  instantiates successors from an adopted `migration-artifact.v1`. A migration
  never silently discards a live nonzero claim: a predecessor whose current or
  last value is nonzero blocks it until resolved by an explicit act.

## Postures are ordinary facts

A workspace posture is an ordinary year-keyed fact
(`tax.us.2025.posture.ordinary-defaults` or
`tax.us.2025.posture.source-completeness`). Recording it is an `assertion`
of that fact, through `packages/tax/posture_recording.py` `set_posture`.
The first use also adopts `workspace-posture.bundle.json` in the same
`append_batch`. The value is the whole setting: `default` plus the sorted
`overrides`. Changing the workspace switch or one override is a correction
of that one fact: a later finding for the same fact displaces the earlier
one, and every derived result that pinned the earlier finding is displaced
with it. There is no special invalidation path.

A posture the person never set is on, and not silently. Both postures bind
`optional_default` to `posture-on`, so a run that finds no assertion publishes a
declared default whose value is on. That publication is a derived finding, not
an assertion. Setting the posture later displaces it, and with it every result
that rested on it (`projection.compute_derivation_currency`, reason `answer`).
So does every declared default about the whole return or about one child or
relative, when the person answers that fact. A default about one Form 1099-K or
1098 is still named by its fact type alone, so a later answer does not displace
it; the next run reads the answer.

## Supersession policy

Each fact type declares `supersession.policy`: `free` (correct any time),
`locked`, or `closed-on-attestation` (closed once a named gate fact is
attested). The policy is state-gated only; there is no actor or role concept.

## Confirmed supersession of a layered answer

When a new answer contradicts an explicit answer at another level of the
same layered node, `packages/tax/answer_supersession.py` refuses the write
with `SupersessionRequired` until the caller confirms the preview
(`rule-language-and-execution.md`). Confirmation requires `revision=` equal
to the preview's workspace revision and `supersede=` equal to exactly the
preview's finding ids. A stale, partial or other-revision confirmation is
refused the same way correction authority refuses a superseded finding id.

On confirmation the recorder stages the new answers as ordinary assertions.
A superseded finding of the **same** fact is displaced by that assertion as
an ordinary correction; no retraction is written for it. A superseded
finding of a **different** fact is ended by one `finding-retracted` act.
Answers and retractions commit together in one `append_batch`. An
interruption before the rename leaves the prior revision intact. An
interruption after it leaves the whole supersession committed. If the
person declines, nothing is written. A standing default is never
superseded this way: a new explicit answer simply overrides it. Postures
are never superseded this way.

## Currency

`compute_currency` (`packages/kernel/currency.py`) is the one projection every
reader uses — kernel admission, read models, the derivation layer, migration,
and the tax readers. It never trusts a stored flag.

1. **Roots** come from the record alone: a later finding for the same fact
   (correction), a member withdrawal, a superseded entity, a migration
   supersession, and a retraction.
2. **Closure** walks exactly two edge kinds from those roots:
   - *derivation*: a derived finding's `input` and `choice` pins
     (`packages/derivation/projection.py` adds these on top of the kernel);
   - *individuation*: a fact keyed on a superseded entity (including a
     superseded horizon) is displaced.
   Parameter, operation-semantics, adoption, and governance pins are
   provenance, never edges.
3. Each displaced id carries its reasons (kind and the act that caused it).

A posture pin on a derived result is an ordinary `input` pin, so correcting
the posture displaces every result that used the old setting: a standing
default, a gated declared default, and a posture-closed family.

One further root is derived from the record, not a third edge. A result
that treated a family as complete under the source-completeness posture
cannot pin a member or a closure answer that did not yet exist, so
`compute_derivation_currency` compares its recorded
`resolution.closure_basis` with the current horizon and current answers.
The result is displaced when either of these holds:

- the basis names a horizon that is no longer the family's current one, or
  names none when the family now has one (adding a member moves the
  horizon);
- an explicit closure answer covering the family is now current on any
  mapping, grouped mappings included, even on the same horizon.

Correcting the posture itself displaces the result through the posture pin,
as above. Invariant 3's two edges stay.

Displacement is immediate in the projection; recomputation is lazy. A
displaced derived value with no replacement is a valid incomplete state until
the next run.

## Derived publications and run records

- A run publishes each derived value as a `derived-finding.vN` (v1, v2 and
  v3 are all in use today) inside a
  `derived-publication` act. It is never an `assertion`; it is attributed to
  the user through the adoption pin. Its pins carry roles and are built from
  what evaluation actually read. Ids are content hashes over canonical
  payloads, so reruns and shuffled order give identical bytes.
- Runs are accounted for in a separate stream, `derivation_records.jsonl`
  (`packages/derivation/records.py`): an immutable `started` record, then a
  separate closing record (`completed`, `interrupted`, or `failed`) with
  published findings, one disposition per rule, blocks, and the stop reason.
  A start with no close is detectable and recovered by appending a close. A
  run may start only against an adopted package.
- Derivation never reads records; records describe runs.
- A run consumes only current projected findings and adopted content. Its
  request (`run-request.v1`) is closed and carries no values; `RunContext` is
  built only by the marshal-only constructor (`packages/derivation/marshal.py`,
  `live.py`). A missing current finding blocks `DEPENDENCY_ABSENT`.

## Tradeoffs & Rationale

- **JSONL over SQLite or a directory of files**: readable diffs for synthetic
  fixtures, a single ordered history, and no second table one `CREATE` away.
  The cost is a full replay per projection; replay cost is a known hot spot
  (plan §3) addressed by incremental lattices, not by storing currency.
- **Two edges only.** Every extra displacement edge is a way for state to
  change that no one can see in the record. Contribution provenance, governance
  pins, and authorization are deliberately not edges. A posture-closed result
  whose horizon later moves is a derived root, not a new edge kind.
- **One currency path.** Before retraction landed, two readers computed
  standing differently and a retracted answer could still drive a filing-status
  computation (archived ADR 0073). One function for every reader is the fix.
- **Content-addressed derived ids** make delete-and-rerun testable as byte
  equality.
- **Governance pins.** Runs still pin a `governance` role taken from run
  input. The documents those pins named are archived; whether to keep the
  role is an open question for Stage 2A.
- **One fact per posture.** Displacement spreads only along pins, and a
  result cannot pin the absence of an override. If an override were a
  separate fact, adding one would leave earlier defaulted results current.
