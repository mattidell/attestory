# Wave 2B-1 ledger

Wave 2B-1 (clean ground) merged to `main` on 2026-12-21. This closeout records the six lane PRs. Item 7 of §5a stays with the 2B-4 lanes.

| PR | Slot | Merge | Builder | Reviewer | Review rounds | Outcome |
| --- | --- | --- | --- | --- | --- | --- |
| #439 | 2B-1a | `a32a3bd` | Codex | Claude Sonnet | 1 review + 1 re-check | Oracle refresh, `tools/republish_core.py`, and the 2B edit policy. Left open: dead old-core paths in `tools/recorded_replay.py`; broken `tests/test_f1099b_backup_withholding_v83.py::track0()`; five dormant generators; historical sale-page pins. |
| #440 | 2B-1b | `528a4f9` | Grok | Codex | 1 review + 3 re-checks (one by the coordinator's CI repair) | Line 2b overage guard on `rule.form1040-line2b.v8.json`; unused QDCG `schedule-d-required` removed. Left open: on an overage the rounded form line's `blocked` explanation misdescribes the cause. |
| #441 | 2B-1d | `14fc5b4` | Claude Sonnet | Codex | 1 review + 1 re-check | Symmetric sale validation; line 25b `statementLabel` restored. The label's cause was the `origin == "derived"` check in `_StatementQuestions.targets`, not the `require_paired` ordering the plan named. |
| #442 | 2B-1c | `c7b4575` | Antigravity Gemini Neon | Codex | 1 review + 3 re-checks | No spouse IDs on non-joint returns; Schedule 8812 line 18a no longer asks EIC `no-unsupported-situations` on a childless return. No Form 1040 line moves. Also two engine fixes: the reference runner demands `conditional_dependency_set` members, and `_Run.attempt` checks a false guard before `superseded_by`. |
| #443 | 2B-1e | `ec23274` | Grok | Antigravity | Clean first pass | Dead sale-naming code deleted; the example harness draws `explanationGraph`. `tests/test_core_v1_gates.py` was deleted with the removed gate. |
| #444 | 2B-1f | `99bb567` | Codex | Antigravity | Clean first pass | Corpus coverage for qualified dividends and age or blindness "yes". The live corpus is 936 lists (39 `demo/coverage`). |
