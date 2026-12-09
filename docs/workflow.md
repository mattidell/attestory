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

When the work turns on a product question the plan does not settle (what the
user should see, what a tax rule means, whether to change a contract), stop and
ask the owner rather than guess.

### 2. Build

- Cut a branch from a fresh `main` (see "Branches" below).
- Work in small, complete steps. Each commit leaves the tree working.
- Iterate with the inner loop, run the fast lane before handing off, and run
  the full suite when `AGENTS.md` says to.
- Commit as you go so work survives an interrupted session. An uncommitted
  change is not handed off.
- Open a draft PR early. Push to it as work lands.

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
- After merge, update the stage status and any measured numbers in the plan.

## Branches

- Cut from `main`. Name the branch for what it does. Existing forms:
  `milestone/<key>-<purpose>` for milestone work and `process/<purpose>` for
  process and instruction changes. New conventions from this plan on:
  `stage-<n>/<purpose>` for plan stages and `fix/<purpose>` for small fixes.
- One branch per PR. A stage may be split into several PRs.
- Force-push only your own open branch, and say so on the PR if a reviewer has
  already read it. Never force-push `main`.
- Rebase onto `main` when it moves under you, before the final review.

## Worktrees

- A worktree is for isolation: parallel work, or work that must not disturb
  another agent's tree. Otherwise stay in the tree you were given; it keeps
  the prompt cache warm.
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

## Using sub-agents without wasting tokens

Every fresh agent starts cold and re-reads context. Spend that cost only when
it buys something.

- **Stay warm for loops.** Edit, test, fix, repeat in one worker. Do not hand
  each fix to a new agent.
- **Start fresh for independence.** A reviewer must not share the author's
  context; that is the point of review.
- **Start fresh for true parallelism.** Independent units with no shared files
  can run in parallel workers, each on its own branch or worktree.
- **Use cheaper, faster models for mechanical work**: inventories, greps,
  file moves, counting, reformatting. Keep the strongest model for design,
  hard debugging and review.
- **Give each agent a self-contained prompt**: the plan section, the branch
  and worktree, what to change, what not to touch, how to verify, and what to
  report. Ask for a short report: commit, files, test results, open questions.
- **Avoid long blocking steps.** A single tool call longer than the cache TTL
  makes the next turn cold. Prefer the fast lane while iterating.
- **Do not re-run what CI already proved.** Reference the green check.

## Asking the owner

Ask when a decision changes what the product does, what a user sees, how
data is handled, or what a plan committed to. Otherwise apply the recommended
choice, record it in the commit or plan, and keep going; the owner adjusts
afterwards.

When you ask, state the question in one or two sentences, the options, your
recommendation and what it costs to change later.
