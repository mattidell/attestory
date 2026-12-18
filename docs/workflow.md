# Workflow

How work moves from an idea to `main`. The safety and test rules this relies on
are in `AGENTS.md`; this file does not repeat them.

## The loop: Plan, Build, Independent Review, Curate, Merge

### 1. Plan

Work starts from a written plan. Today that is
`docs/plans/simplification-and-python-plan.md`; each stage there names its
goal, decisions, deliverables, checks and stop points. A new piece of work
either fits a stage of the current plan or gets a short plan of its own in
`docs/plans/` before code changes.

A plan is good enough when a fresh agent can read it and know what to build,
what not to touch, and how to tell it is done. Keep it short. Write decisions
down where the next reader will look, not in chat.

When slicing a stage into PRs, size each PR to fit one session (roughly 15–25
files or ≤50 turns) and include a compact 4-line block per PR in the plan:
scope (exact files/globs), out of scope, verify commands, and done check. Tag
each PR `[parallel]` (disjoint file boundaries) or `[serial]` (shared schema,
package release, or helper). Extract shared schema bumps (`published.json`) or
new shared helpers into a small `[serial]` prerequisite PR before fanning out
`[parallel]` PRs on top of it.

When the work turns on a product question the plan does not settle (what the
user should see, what a tax rule means, whether to change a contract), stop and
ask the owner rather than guess.

### 2. Build

- Before starting a PR, check `git fetch origin --prune`, `gh pr list --state open`,
  and `git branch -a`. Skip any PR slot that already has an open draft PR or
  active branch, and pick the next unclaimed `[parallel]` PR (or wait if only a
  `[serial]` prerequisite remains).
- Cut a branch from a fresh `main` (see "Branches" below).
- Work in small, complete steps. Each commit leaves the tree working.
- Iterate with the inner loop
  (`env -u NO_COLOR -u FORCE_COLOR python3 -m pytest tests/test_<module>.py -q --tb=short --maxfail=3`),
  run the fast lane before handing off, and run the full suite when `AGENTS.md`
  says to.
- Commit as you go so work survives an interrupted session or quota limit. An
  uncommitted change is not handed off.
- Open a draft PR right after commit 1 and push as work lands. The open draft
  PR acts as the live claim for that PR slot across parallel threads.
- Keep control-plane files (`docs/plans/simplification-and-python-plan.md`,
  `tools/ci-node-durations.json`) out of parallel feature PRs. Write per-PR
  retirement ledgers to unique files under `docs/archive/`, and update the plan
  table and shard weights once in the wave's single closeout PR.

#### Test layers

Test each behavior at the lowest layer that can show it is wrong. Higher
layers are slower and break for reasons unrelated to the behavior, so they
carry only what lower layers cannot.

| Layer | What it shows | How |
| --- | --- | --- |
| Unit | One function or module | Direct calls |
| Rule slice | Tax logic: which outcome follows from which facts and answers | A package of only the topic's rules, validated and run on both runners (today: `run_inclusion_chain` in `tests/test_sli_track4_support_chain.py`; shared harnesses in `tests/helpers/` arrive with Stage 4b of the plan) |
| View model | What a person sees: which lines, values, reasons and questions are visible | Assert fields of the presentation model, by meaning, not copy or layout; build it from a slice run once Stage 4b's view-model harness exists |
| Live witness | That inputs reach the engine through the real path: recorder, ActLog, resolution, marshalling, coordinator, saved output | One test per input path per topic, not one per case |
| Browser | Interaction mechanics of the page: navigation, focus, keyboard, opening and closing | Few tests, on synthetic view models with no tax content |

- A case grid (many combinations of answers) belongs at the rule slice, with
  one or two of its cases repeated as a live witness.
- Browser tests do not assert tax copy, amounts or layout. The UI will change
  shape and framework; what must stay true is asserted on the view model.
- Do not freeze a whole presentation model or page as a golden. Assert the
  fields the behavior is about.
- A test that drives the live coordinator says which input path it is the
  witness for.

### 3. Independent review

The author never reviews its own work. A reviewer is a fresh agent (or the
owner) that did not write the change and reads it from the branch, not from
the author's summary.

- Point the reviewer at the plan section and the commit range. Ask for
  findings: correctness, data safety, anything the plan required that is
  missing, and anything changed that the plan did not ask for.
- The author, or a builder that stays warm on the change, repairs the
  findings.
- Review again. Repeat until a review is clean. There is no limit on rounds.

### 4. Curate the PR

Before the PR is marked ready, make the branch read as the change it
publishes, not as the record of how it was built. `main` is the curated
history. Keep the PR in draft (return it to draft if it was marked ready),
rewrite the branch, force-push it with `--force-with-lease`, and say so on the
PR, since a reviewer has read it.

Curation changes no behavior. If it uncovers a defect, or a conflict that
needs a product decision, stop: repair it through Build and Review, then
curate again.

- **Keep a safety ref.** Rewrite only with a clean `git status` and no other
  agent working on the branch, and hold the commit lock (see "Commits") for
  the whole rewrite. Before rewriting, put a local branch at the old head
  (`snapshot/<branch>-pre-curation`). After rewriting, diff the new head
  against it: the only differences are the edits you meant. Delete the
  snapshot after the merge.
- **History.** Rebuild on the branch's base (`main`, or `main-ui` for UI
  work) with no merge commits. The plan (when the PR
  carries one) is its own commit. Each completed unit of work is one commit,
  with its review repairs, fix-ups, regenerated goldens and test or type fixes
  folded in. Closeout is its own commit. Do not squash the whole PR into one
  commit.
- **Remove working records.** Charters, briefs, handoffs, batch lists,
  interim reviews, repair notes, process logs, raw probe or replay output and
  scratch scripts do not reach `main`. First move what matters to where the
  next reader looks: decisions to the spec or plan, behavior to tests, open
  owner questions to the plan, a reusable lesson to the doc or code it is
  about. Keep anything a test loads (`git grep` under `tests/` before
  deleting) and evidence a durable decision cites. Retirement ledgers and
  similar records that explain removed tests stay, under `docs/archive/`.
- **Messages and documents.** No agent-session URLs, generated-by footers,
  working commit hashes or debugging narration. Commit trailers are
  `Co-Authored-By` only. Documents cite paths and PR numbers, not commits
  that curation rewrites.
- **PR body.** Describe the curated branch: what it changes, what it removes
  or retires, how it was verified, and what is left open. Not the
  intermediate states. No session URLs or generated-by footers here either.

Curation changes the candidate, so an independent review reads the curated
range (`main..HEAD`) before the PR is marked ready. A clean review of content
that curation only regrouped still holds when the files are byte-identical;
tell the reviewer which commits that covers and which it does not.

### 5. Merge

- Mark the PR ready only when the work is complete, curated, and the last
  review of the curated range was clean. Marking ready runs `verify` in full.
- Merge on a green `verify` for the exact PR head, with a merge commit.
- After merge, update the stage status and any measured numbers in the plan
  (for a parallel wave, record those once in the wave's closeout PR rather than
  in each parallel feature PR).

## Branches

- Cut from `main`. Name the branch for what it does. Existing forms:
  `milestone/<key>-<purpose>` for milestone work and `process/<purpose>` for
  process and instruction changes. New conventions from this plan on:
  `stage-<n>/<purpose>` for plan stages and `fix/<purpose>` for small fixes.
- One branch per PR. A stage may be split into several PRs.
- Force-push only your own open branch, and say so on the PR if a reviewer has
  already read it. Never force-push `main`.
- Rebase onto `main` when it moves under you, before the final review.
- Never hand-merge conflicts in generated manifests (`published.json`, checksum
  files, `tools/ci-node-durations.json`). Take `origin/main`'s copy, re-run
  the generator or checksum tool, and verify via `git diff origin/main..HEAD`
  that both PRs' entries are present.
- After any rebase onto updated `origin/main`, inspect
  `git diff --stat origin/main..HEAD` before marking the PR ready to confirm
  no files from recently merged PRs were accidentally reverted or touched.

## Worktrees

- A worktree is for isolation: parallel work, or work that must not disturb
  another agent's tree. Give each parallel top-level foreman its own isolated
  worktree; never run two top-level foremen in the same checkout directory.
  Otherwise stay in the tree you were given; it keeps the prompt cache warm.
- Put a worktree you create under your own hidden directory (for example
  a path containing `/.codex/` or `/.claude/`). Remove it, and its branch,
  when its work is merged or abandoned.
- Never remove, reset, prune or clean a worktree you did not create.
- Several agents may share one worktree. Run `git status` before editing and
  before staging; touch only the paths you were asked to change.

## Commits

When the tree may be shared, take the commit lock so only one agent stages
and commits at a time:

```sh
mkdir "$(git rev-parse --git-dir)/collaboration-commit.lock"
git add <named paths>
git diff --cached --name-only   # only your paths
git commit -F <message file>
rmdir "$(git rev-parse --git-dir)/collaboration-commit.lock"
```

If `mkdir` fails, someone else holds the lock: wait, do not remove it.

Commit messages:

- Subject: `<kind>(<scope>): <what changed>`, under about 72 characters.
  Kinds in use: `plan`, `build`, `close`, `review`, `adr`, `docs`, `process`,
  `test`, `fix`.
- Body: why, and anything a reviewer needs that the diff does not show.
- Keep planning and implementation in separate commits.
- Fold fix-up commits into the commit they repair before the final review,
  so history shows working changes, not debugging (see "Curate the PR").
- Never commit with `--no-verify`.

## Using sub-agents, context, and providers without wasting quota

Subscription quotas are weighted compute budgets dominated by output/reasoning
tokens, quadratic prefix replay ($O(T^2)$ across turns), cold-cache misses, and
mid-run quota cutoffs. Every fresh agent starts cold and re-reads context;
spend that cost only when it buys something.

### Context, effort, and slicing rules

- **Default effort by phase.** Use `medium` effort for implementation builds,
  repairs, and first-pass reviews. Use `low` effort for surgical re-reviews
  (`git diff <prev>..HEAD`) and read-only inventories. Reserve `high` effort
  and top-tier frontier models for hard design decisions and complex first-pass
  reviews.
- **Stay warm for short loops; reset at slice or PR boundaries.** Edit, test,
  fix, and repeat in one worker up to ~25–50 turns. For wider PRs, split work
  into commit-checkpointed slices (~25–45 turns each) so context does not bloat
  to 200K+ tokens and a rolling quota limit never wipes out uncommitted work.
  Start a fresh top-level thread per PR (or compact around ~80–100K tokens)
  rather than carrying an aged thread across multi-hour waits.
- **Use ephemeral pointer briefs, not committed handoffs.** When a task spans
  more than ~6 files, run one short read-only inventory pass (or a quick Python
  script in one shell turn) to collect exact file paths, symbol names, line
  numbers, and importer counts. Paste those pointers directly into the builder
  or reviewer prompt and discard them after merge; never commit prose handoffs
  or capsules.
- **Keep tool outputs lean and batched.** Batch independent reads/checks into
  one turn, pass `-q --tb=short --maxfail=3` on targeted inner-loop runs
  (`env -u NO_COLOR -u FORCE_COLOR python3 -m pytest tests/test_<module>.py -q --tb=short --maxfail=3`),
  and check `git diff --stat` before reading targeted hunks so huge logs are
  not replayed across the next 50 turns.
- **Start fresh for independence and true parallelism.** A reviewer must not
  share the author's context; every review or re-check is a fresh task, never a
  follow-up message to an earlier reviewer. Independent `[parallel]` PRs run in
  separate worktrees.
- **Fix tiny review nits locally, then re-review.** Apply small review findings
  directly in the coordinator rather than delegating a separate repair agent,
  then run a fresh `low`-effort independent re-review scoped strictly to
  `git diff <prev>..HEAD` until a review comes back clean.
- **Give each agent a self-contained prompt**: the plan section, the branch
  and worktree, pointer list, what to change, what not to touch, how to verify,
  and what to report (commit, files, test results, open questions).
- **Avoid long blocking steps.** A single tool call longer than the provider's
  cache TTL makes the next turn cold. Prefer targeted tests while iterating.
- **Do not re-run what CI already proved.** Reference the green check.

### Roles, provider cache rules, and autonomous PR rotation

Every PR runs autonomously from branch cut to merge inside one top-level
thread, with an autonomous cross-family sub-agent reviewer. Avoid manual
human-in-the-loop handoffs between builder and reviewer: waiting on manual
shuttling expires prompt caches and adds thread-management drag. When starting a
fresh top-level thread, saying "resume as foreman" is enough; the agent reads
`AGENTS.md`, this file, and the active plan to claim the next unclaimed PR.

The pairings below reflect observed current provider cache, quota, and usage
constraints and should be adjusted if provider behavior or terms change:

| Role | Top-level thread (1 per stage/PR) | Autonomous reviewer | Observed cache, usage, and quota fit |
| --- | --- | --- | --- |
| **Planner** *(deep repo context + interactive Q&A)* | **Claude main thread** | **Codex** (`medium`) | Observed longer main-thread cache retention tolerates interactive owner reading/thinking pauses; commits small `[parallel]`/`[serial]` PR slices to the plan, then closes. |
| **Foreman — Slot A** | **Claude main thread** (`medium`) | **Codex** (`medium`; `low` re-check) | Builds and repairs inside the longer-lived main-thread cache while Codex reviews autonomously and wakes the coordinator warm. |
| **Foreman — Slot B** | **Gemini / Antigravity main thread** (`medium`) | **Codex** (`medium`; `low` re-check) | Keeps Gemini strictly top-level (avoiding cross-provider invocation of Gemini as a sub-agent). Deep native pool suits high-turn builds; observed cache retention drops after long idle gaps, so finish active PRs cleanly and start fresh for the next PR. |
| **Foreman — Slot C** | **Codex main thread** (`medium`) | **One-shot Claude Sonnet sub-agent** (`medium`; `low` re-check) or **Grok** | Codex's cache typically survives CI and review pauses well. Observed Claude sub-agent caches expire quickly on idle gaps, so use a Claude sub-agent only for uninterrupted one-shot reviews with fast targeted checks (never run long blocking commands inside it, and never resume it after a multi-minute wait). |
| **Small bounded PRs** *(optional)* | **Grok** (≤30–40 turns, commit early) | **Codex** or **Claude main** | Fits tightly bounded closeout, doc, or mechanical cleanup PRs without hitting turn limits mid-task. |

Rotating top-level foremen across providers between PRs (or running 2–3
`[parallel]` PRs concurrently in isolated worktrees) lets each provider's
short-window quota recover while keeping every role inside its best cache and
quota regime.

## Asking the owner

Ask when a decision changes what the product does, what a user sees, how
data is handled, or what a plan committed to. Otherwise apply the recommended
choice, record it in the commit or plan, and keep going; the owner adjusts
afterwards.

When you ask, state the question in one or two sentences, the options, your
recommendation and what it costs to change later.
