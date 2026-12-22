# Specs

Short, editable descriptions of how each subsystem behaves today. They replace
the archived ADRs (`docs/archive/adr/`) as the place to learn current
behavior. Edit a spec in the same change that alters the behavior it
describes; git history is the change log.

Read `docs/design-invariants.md` for the commitments these keep and
`docs/glossary.md` for terms.

| Spec | Covers |
| --- | --- |
| [data-boundary-and-trust.md](data-boundary-and-trust.md) | Real data stays out of the repo; live workspace residency; envelope scan; trust domains; entry surfaces. |
| [act-log-and-currency.md](act-log-and-currency.md) | The act log, act kinds, postures as ordinary facts, supersession policy, confirmed layered supersession, currency and its two edges, derived publications, run records. |
| [schemas-and-packages.md](schemas-and-packages.md) | JSON Schema citizens, published manifests, the pre-1.0 squash, packages, validation, production resolution, UI surface adoption. |
| [rule-language-and-execution.md](rule-language-and-execution.md) | Rules, the expression vocabulary, blocking, postures, layered rules and the resolution table, the tier guard, closure under posture, the supersession preview, source families, scheduling, attachments, portability. |
| [presentation-and-explanations.md](presentation-and-explanations.md) | The presentation model, page rules, explanation walks, the assumption tree, the supersession preview, question walks, wording rules. |
| [performance.md](performance.md) | Hot paths and the rules that keep them sound, caches, accelerators and their guard, test execution, CI packing, the measurement protocol and `perf_probe.py`, lessons from Stage 7. |
| [workspace-authorization.md](workspace-authorization.md) | Standing authorization of a workspace as the record for one taxpayer and year. |

Tax-form specifics live in the JSON content (`packages/content/tax/2025/`)
and, where a reader needs a map, in `docs/domain/`.

How the archived ADRs were carried into these specs, decision by decision, is
recorded (non-binding) in `docs/archive/adr-critique.md`.
