# Wave 2B-2 ledger

Wave 2B-2 (the primitive and the projector) merged to `main` on 2026-12-21. This closeout records the six serial PRs. Core v1 still has no layered tax rule.

| PR | Slot | Merge | Builder | Reviewer | Outcome |
| --- | --- | --- | --- | --- | --- |
| #446 | 2B-2a | `7a63379` | Claude Opus | Codex | Contracts: `layered`, `resolution`, `LAYER_CONFLICT`, `assumptionTree`, `supersession-preview.v1`, and the tier guard. No runner read `layered` yet. |
| #447 | 2B-2b | `dcef747` | Antigravity Gemini Neon | Claude Opus | Layered resolution on both runners; posture facts and `set_posture`. Corpus gained only the two posture publications (class c). |
| #448 | 2B-2c | `113615c` | Claude Sonnet | Antigravity | Source completeness in closure admission. Posture off left the corpus unchanged. The posture also closes non-empty families that `require_closed` and `count` ask about. |
| #449 | 2B-2d | `34b52d5` | Antigravity Gemini Neon | Claude Sonnet | One generic assumption projector; line 2b overage explanation carry-through; page rendering of `assumptionTree`. |
| #450 | 2B-2e | `7b54e4e` | Claude Sonnet | Antigravity | Supersession preview by re-running the forward runner, and the confirmation guard. Topic recorders other than Form 1098 wait for later waves. |
| #451 | 2B-2f | `d11ea13` | Antigravity Gemini Neon | Claude Sonnet | The 20 declared defaults gated by ordinary-defaults. Seven Form 1099-K `"not-asked"` defaults exempted by exact id from the numeric check only. Full local suite: 6,022 passed, 28 skipped. |

Shard weights come from the first `main` `verify` after #451: run `50941487708`, attempt 1, head `d11ea1321`. Matched 6050 / missing 0 / stale 0.
