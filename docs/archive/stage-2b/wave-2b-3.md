# Wave 2B-3 ledger

Wave 2B-3 (student loan and mortgage pilot) merged to `main` on 2026-12-21. This closeout records the four PRs. Core v1 now has layered tax rules for those two topics.

| PR | Slot | Merge | Builder | Reviewer | Outcome |
| --- | --- | --- | --- | --- | --- |
| #453 | 2B-3a | `56bfe72` | Codex | Claude Sonnet | Student loan interest on layered rules: one qualification node, four `any_proves` scope wrappers, and the SLI recorders through the supersession guard. |
| #454 | 2B-3c | `99899f5` | Antigravity Gemini Neon | Claude Sonnet | Mortgage on layered rules: five `same` answers, the Form 1098 scope rule, and the mortgage recorders through the supersession guard. Ten count helpers retired. |
| #455 | 2B-3b | `b6ddd80` | Claude Sonnet | Codex | Student-loan explanation from the assumption tree. Topic basis, said and account code retired. |
| #456 | 2B-3d | `9487111` | Codex | Antigravity | Mortgage explanations from the assumption tree. `basis.py` and the line 8a `basis` block retired. Full local suite: 6,079 passed, 28 skipped. |

Shard weights come from the first `main` `verify` after #456: run `50990097137`, attempt 1, head `9487111ed`. Matched 6107 / missing 0 / stale 0.
