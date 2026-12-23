# Wave 2B-4 ledger

Wave 2B-4 (whole-return rollout) merged to `main` on 2026-12-22 and 2026-12-23. This closeout records the seven PRs and ends Stage 2B. Each PR has its own ledger, `4a-schedule1.md` to `4g-sweep.md`.

| PR | Slot | Merge | Builder | Reviewer | Outcome |
| --- | --- | --- | --- | --- | --- |
| #458 | 2B-4c | `d400bcb` | Codex | Claude Sonnet | Direct foreign tax credit: 23 conditions defaulted, the election left with the person. Two rules retired. |
| #459 | 2B-4a | `a732f83` | Grok | Codex | Schedule 1 Parts I and II: 22 scope answers defaulted. One proof retired. |
| #460 | 2B-4f | `96ab853` | Claude Opus | Codex | Return-level credits: three defaults, six wrappers folded into `any_proves`. Fixed a scheduling race in both runners. |
| #461 | 2B-4b | `0a0eb2d` | Claude Sonnet | Codex | Line 2a, W-2G, Schedule 1-A, QBI and return-level lines: 14 answers defaulted, one of them by source completeness. One wrapper retired. |
| #462 | 2B-4e | `f04aaa9` | Claude Sonnet | Codex | Capital gains: posture-gated declared defaults with `when_recorded`; the box 4 presence is layered. |
| #463 | 2B-4d | `3ca5cbc` | Grok, finished by Claude Opus | Claude Sonnet, then Codex | Social Security benefits: nine defaults, the lump-sum election left with the person. Three wrappers retired. |
| #464 | 2B-4g | `8c0d99e` | Claude Opus | Codex | Sweep, seven posture-on corpus lists, four Stage 3 workspaces. Two rules retired. Fixed two defects whole returns exposed. |

## Rules retired in Stage 2B

24, against 99 added. The counts compare the core package's members at `e6e3afa98` and `8c0d99e7f`.

| Wave | Rules |
| --- | --- |
| 2B-3a | five `sli-answer-status-*` |
| 2B-3c | five `f1098-local-*-count` and five `mortgage-shared-*-count` |
| 2B-4a | `schedule1-adjustments-scope.no-line25-other-adjustments-current-yes` |
| 2B-4b | `line2a-scope.f1099int-tax-exempt-effective` |
| 2B-4c | `direct-ftc-scope.no-line17-schedule2-additional-current-yes`, `direct-ftc-scope.no-schedule2-regular-tax-add-effective` |
| 2B-4d | `ss-benefits-scope.no-form-2555-effective`, `…no-form-4563-effective`, `…no-traditional-ira-deduction-effective` |
| 2B-4g | `odc-child-marked-conflict`, `odc-relative-marked-conflict` |

Shard weights come from the first `main` `verify` after #464: run `51386679659`, attempt 1, head `8c0d99e7f`. Matched 6279 / missing 0 / stale 0.
