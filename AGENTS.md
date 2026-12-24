# Agent Guide

Read this file and `OWNER_MODEL.md` on boot. How work moves (plan, build,
review, curate, merge) is in `docs/workflow.md`. Everything else, read when
the work needs it. Any document in the repository may be read or edited when
the work calls for it.

## Data safety

This rule is absolute.

- Real personal data never enters the repo, a branch, a test, a fixture, a
  log, a review or a chat. That covers real tax documents, real amounts, names,
  identifiers, personal answers, prior returns, credentials, tokens, workspace
  locations and anything generated from them.
- Committed data is synthetic. Use demo labels and obviously synthetic ids
  (`demo.*`, `demo-*`).
- No absolute local machine paths in committed files.
- Personal or scratch work stays under ignored paths: `local-data/`, `temp/`,
  `private-archive/`, `uploads/`, `generated/user/`.
- Every clone runs `python3 tools/install_envelope_hooks.py` once. Never bypass
  the hooks.
- Before handing off or pushing, run
  `python3 tools/envelope_scan.py --range <base>..HEAD`. It is mandatory.

Golden fixture changes must be intentional: regenerate only when the expected
behavior changed, then read the diff.

## Test lanes

| Lane | Command | Use |
| --- | --- | --- |
| Inner loop | `pytest tests/test_<module>.py` | while iterating on one module |
| Fast lane | `pytest -m "not live"` | before handing work off |
| Full | `pytest` | before marking a PR ready; required for any change under `packages/kernel/` or `packages/derivation/` |

- On this machine run pytest as `env -u NO_COLOR -u FORCE_COLOR python3 -m pytest ...`.
- `-n auto` is already in `pytest.ini`; do not strip it.
- Never raise `FAST_LANE_BUDGET_SECONDS` in `tests/conftest.py` to make a slow
  test pass. Make the test fast, usually by testing at a lower layer, or make
  it an honest `live` test.
- Choose the layer a test runs at by "Test layers" in `docs/workflow.md`. Most
  tax behavior is tested below the live coordinator and the browser.
- Types: `python3 -m mypy` (configuration is in the repo).

## CI is the merge gate

The required `verify` check (mypy, envelope scan, and full pytest — or mypy and
envelope scan via the fail-closed docs-only fast path in `tools/ci_gate.py` for
allowlisted prose Markdown PRs) gates every merge to `main`. A green `verify`
on the exact PR head is the record; do not re-run the suite to "confirm" it, and
do not substitute a self-reported test count. On a draft PR, `verify` fails by
design at its first step and the `quick` job runs the fast lane; marking the PR
ready runs `verify`.

## Independent review

Every change is reviewed by someone other than its author: a fresh agent or the
owner, never the agent that wrote it. Review and repair until a review comes
back clean. Reviews report findings; the author repairs.

Every milestone also gets a separate logic review ("The logic review" in
`docs/workflow.md`). It informs the plan; it is not pass or fail.

## Git and worktree hygiene

- Fetch first and check you are not stale:
  `git fetch github --prune` (or `origin`), then
  `git rev-list --left-right --count github/main...HEAD` (behind, ahead). If
  behind, rebase or re-cut before building. If ahead is 0 and the branch's PR
  is merged, the work already landed; stop and say so.
- `main-ui` (the UI line) is dormant. Compare UI work against `github/main-ui`,
  not `main`.
- Run `git status` before editing and before staging. Another agent may share
  the tree. Stage named paths only, never `git add -A` or `git add .`.
- Never force-push `main`. Never use `--no-verify`.
- Never use bare `git stash` or `git stash pop`: the stash is shared across all
  worktrees. Prefer a temporary WIP commit.
- The Bash cwd persists. Never `cd` to the repo root, and never `cd` into
  another checkout's root; use absolute paths.
- Never clean up, reset or remove another agent's worktree or branch, even if
  it looks stale.

Branch names, the commit lock and commit conventions are in `docs/workflow.md`.

## Schemas

Until 1.0, edit pre-1.0 `v1` schemas in place without a `v2` file
or version dispatch. Keep changes additive (optional properties, enum values
or `$defs`) unless the PR explains why. Replace only the edited file's line
in `published.json` with its new `shasum -a 256` digest. Never delete entries.
Publish new schemas with `write_manifest`. Edit content citizens in place
with the same `(id, version)` and run `python3 tools/republish_core.py` to
refresh dependent checksums. Strict additive immutability returns at 1.0.

## Archives

`archive/` (the pre-governance engine) and `docs/archive/` (retired process,
superseded plans, old evidence) are history. Never treat them as current
contracts or instructions.

## Where things live

| Document | What it holds |
| --- | --- |
| `OWNER_MODEL.md` | The owner's current model of the product and of agent judgment |
| `docs/plans/simplification-and-python-plan.md` | The current plan and stage status |
| `docs/workflow.md` | Plan, build, review, merge; branches; commits; sub-agent use |
| `docs/design-invariants.md` | Product and engineering invariants |
| `docs/domain/logic-of-findings.md` | What the product may assume, what it asks, and what it can say when it doesn't know |
| `docs/glossary.md` | Load-bearing terms |
| `docs/specs/` | Living subsystem specs |
| `README.md` | Usage and runner commands |
