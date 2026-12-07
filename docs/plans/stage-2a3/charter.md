# Stage 2A-3 retarget charter (shared by every builder)

Repo: attestory tax engine. Read AGENTS.md and docs/workflow.md first. Base branch
`stage-2a/retarget` (commit 1d7edc7d3 or later). Stage 2A-2 squashed every
schema, the core-calculations package, its registry and release to `v1`.
Content citizens kept only their newest file, at their own version number
(e.g. `core_calculations.bundle.v4.json`); every older file was deleted.
2,781 tests that pinned removed files are skipped through
`tests/pending_retarget_2a3.json` (read by `tests/conftest.py`).

Your job: for the files assigned to you, make each listed test either pass on
the current tree or be deliberately retired.

## Tools

- `tests/core_v1.py`: `content_path(name)` / `load_content(name)` resolve any
  versioned or unversioned content name to the current file; `PACKAGE`,
  `PACKAGE_VERSION` ("v1"), `REGISTRY`, `RELEASE`, `RELEASE_VERSION`,
  `SURFACE`, `adoption_payload(revision=, scope=)`, `member_version(id)`.
- `tools/reference_outputs.py`: `materialize`, `run_saved`: how the
  reference-output oracle builds and runs a v1 return. The oracle
  (`tests/test_reference_outputs.py`, 929 returns) already guards tax results
  on v1.
- Run listed tests unskipped: `RETARGET_2A3_UNSKIP=1 env -u NO_COLOR -u FORCE_COLOR python3 -m pytest <files> -q`.
- The list of skipped ids per file: `tests/pending_retarget_2a3.json`.

## Policy (owner rulings)

- Preserve invariants, not every established bit of functionality. Old-core
  behaviour does not need to survive.
- Retarget a test when what it checks still holds on v1: a tax result, a
  refusal, a provenance or citation property, a question, a page line. Point it
  at `tests/core_v1.py` instead of a pinned file; drop version strings from
  assertions where the version is incidental (assert `PACKAGE_VERSION`, not
  "v36").
- Retire (delete) a test when it only checks history: a migration between two
  removed cores, coexistence of old and new versions, pre-squash version
  strings or file lists, a capability or rejection only an earlier schema had,
  behaviour the current core no longer has by design. Retire by deleting the
  test function (or the whole file, or a fixture directory it alone used).
- If a retargeted test now gets a different tax number, do not just update the
  expected value. Check whether v1 behaviour is intended (the reference outputs
  record v125 behaviour, which v1 equals). If the new value is what the current
  core intends, update and say why in the ledger. If it looks like a real
  regression, stop on that test and report it.
- Never edit `tests/fixtures/reference_outputs/`, published schemas, or content
  under `packages/content/` unless your assignment says so. Shared test
  modules that other files import must keep their helper names working (others
  import them); change what they load, not their signatures, where you can.
- Never raise FAST_LANE_BUDGET_SECONDS. A test that is slow on v1 becomes an
  honest `live` test or gets faster.
- Do NOT edit `tests/pending_retarget_2a3.json` (other agents work in
  parallel; the orchestrator regenerates it). Do not edit tests/conftest.py.

## Ledger

Write `docs/archive/stage-2a3-retired/<your-batch>.md`: a table of each retired
test (file::name) with one line on why and what now covers the invariant, if
anything (the reference outputs, another named test, nothing needed). Also list
every expected value you changed, with the reason.

## Done means

- Every listed test in your files passes with RETARGET_2A3_UNSKIP=1, or is deleted.
- Unlisted tests in your files still pass.
- `python3 -m mypy` clean for the files you touched (mypy config is in the repo).
- `python3 tools/envelope_scan.py --range 1d7edc7d3..HEAD` clean.
- Committed on your branch in small commits (commit lock and trailer in
  docs/workflow.md; trailer lines:
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` and
  `Claude-Session: https://claude.ai/code/session_01P3DegZjZvaBHb3zeEuQfo8`).
  Stage named paths only. Do not push, do not open a PR.
- Final report: branch name, head commit, counts (retargeted / retired /
  values changed), anything you stopped on.

Data safety (absolute): synthetic `demo.*` data only, no absolute local paths in
committed files.
