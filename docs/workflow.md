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
- Cut a branch from a fresh `main` (see "Branches" below), except for a
  pipelined single-parent successor cut from a ready parent branch while that
  parent's CI runs (see "Autonomous multi-PR chaining").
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

#### The logic review

Every milestone (a stage or a wave of the plan, or a topic with a plan of its
own) also gets one review pass that looks only at logic: what
follows from what, what each question buys, and what can still be said when
something is missing. The questions to ask are in
`docs/domain/logic-of-findings.md`, "The logic review".

- It covers the whole milestone, before its last PR is curated. If the
  milestone adds rules or questions, run it on the plan as well, while the
  design is still cheap to change.
- It is not pass or fail, and it doesn't hold up a merge. Every finding is
  fixed, added to the plan, or declined with a reason. A wrong result is a
  defect, and ordinary review and repair apply.
- The reviewer isn't the author, and the pass is separate from the correctness
  review, so neither crowds out the other.
- It reads rules and their sources, and may run the engine. It doesn't need the
  interface.
- Record in the plan what it found and what was done about each finding. A pass
  that found nothing says so.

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
  review of the curated range was clean. Marking ready runs `verify` (full
  sharded pytest for code, test, and evidence changes, or the fail-closed
  docs-only fast path for allowlisted prose Markdown PRs).
- Merge on a green `verify` for the exact PR head, with a merge commit.
- After merge, update the stage status and any measured numbers in the plan
  (for a parallel wave, record those once in the wave's closeout PR rather than
  in each parallel feature PR).

## Branches

- Cut from `main` (except for a pipelined single-parent successor cut from a
  ready parent branch while its CI runs; see "Autonomous multi-PR chaining" —
  if the parent has already merged to `origin/main` before the successor
  starts, cut directly from `origin/main`, and if `origin/main` has advanced
  with conflicting changes while the parent is still unmerged, wait for the
  parent to merge first). Name the branch for what it does. Existing forms:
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
- **Avoid long blocking steps and test-wait cache loss.** A single tool call
  longer than a provider's cache TTL makes the next turn cold:
  - Never run full local `pytest` inside a sub-agent; sub-agents run targeted
    inner-loop tests, fast lane (`-m "not live"`), `mypy`, and `envelope_scan`.
  - On PRs touching `packages/kernel/` or `packages/derivation/` (where
    `AGENTS.md` requires full local `pytest` before marking ready), iterate on
    the inner loop and fast lane, run `mypy` and `envelope_scan` first so
    trivial errors never waste a long run, and run full `pytest` once at the
    end (ideally from a longer-TTL main thread).
  - When a multi-minute local run is unavoidable, launch it in the background
    and overlap it with productive work (retirement ledger, PR body, lint) so
    active turns keep the cache warm.
  - Enable GitHub auto-merge once a PR is curated, reviewed clean, and marked
    ready rather than waking an aged coordinator 25 minutes later just to click
    merge (except when CI duration artifacts must be recorded on the PR first).
  - Pure prose Markdown PRs (strictly allowlisted in `tools/ci_gate.py`:
    `AGENTS.md`, `OWNER_MODEL.md`, `docs/design-invariants.md`,
    `docs/glossary.md`, `docs/workflow.md`, and Markdown under `docs/plans/`,
    `docs/specs/`, and `docs/archive/` — excluding `docs/runner-economy.md`,
    `README.md`, `docs/phases/`, and `docs/domain/`) use CI's fail-closed
    docs-only fast path (`precheck` + green required `verify` without the four
    pytest shards); local verification still runs `git diff --check` and
    `envelope_scan.py`.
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
| **Planner** *(deep repo context + interactive Q&A)* | **Claude main thread** (Opus, `medium`) | **Codex** (`medium`) | Observed longer main-thread cache retention tolerates interactive owner reading/thinking pauses; reserve Opus for planning and hard architecture, commit small `[parallel]`/`[serial]` PR slices to the plan, then settle. |
| **Foreman — Slot A** | **Claude main thread** (Sonnet, `medium`) | **Codex** (`medium`; `low` re-check) | Default routine builds to Sonnet (`medium`) rather than Opus; builds and repairs stay inside the longer-lived main-thread cache while Codex reviews autonomously and wakes the coordinator warm. |
| **Foreman — Slot B** | **Gemini / Antigravity main thread** (`medium`) | **Codex** (`medium`; `low` re-check) | Deep native Gemini pool suits high-turn builds; observed cache retention drops after long idle gaps, so finish active PRs cleanly and start fresh for the next PR. Always use the unmodified Antigravity runtime via official interfaces (ACP/CLI/sub-agent delegation); never extract credentials or proxy raw model calls. |
| **Foreman — Slot C** | **Codex main thread** (`medium`) | **Claude Sonnet via T3 `delegate_task`** (`medium`; `low` re-check) or **Antigravity Gemini** (`medium`; `low` re-check) | Codex's cache typically survives CI and review pauses well. Both T3 `delegate_task` on Claude and the unmodified Antigravity Gemini harness work well for autonomous reviews. Observed cache behavior differs between harnesses: T3-spawned Claude sessions (`t3_thread_launch` and `delegate_task`) run as standalone sessions with longer cache retention, whereas Claude Code's own native `Agent` sub-agent tool uses a much shorter idle TTL—keep native Claude `Agent` calls short and uninterrupted. |
| **Small bounded PRs** *(optional)* | **Grok** (≤30–40 turns, commit early) | **Codex** or **Antigravity Gemini** | Fits tightly bounded closeout, doc, or mechanical cleanup PRs without hitting turn limits mid-task. |

Rotating top-level foremen across providers between PRs (or running 2–3
`[parallel]` PRs concurrently in isolated worktrees) lets each provider's
short-window quota recover while keeping every role inside its best cache and
quota regime.

### Autonomous multi-PR chaining (Baton Envelope)

When the owner explicitly asks a top-level foreman to chain across multiple PRs
(for example, *"resume as foreman and chain through Stage X"*), each finishing
foreman launches the next fresh top-level thread instead of continuing inside
an aged context:

- **Carry a short Baton Envelope in each `t3_thread_launch` message** (repo
  state stays in `origin/main` and the plan; the envelope carries only
  orchestration state):
  - **Chain scope & stop condition:** which stage/wave to run and when to stop
    (stage end, any unresolvable owner product question, or a blocked check).
  - **Assigned PR:** one exact PR name/slot from the plan (eliminates races
    between parallel threads).
  - **Provider rotation:** ordered provider list and next slot (e.g.,
    `Claude main -> Antigravity Gemini main -> Codex main`).
  - **Chaining authorization:** note that the owner authorized autonomous
    multi-PR chaining at step 1, and instruct the launched thread to forward
    the updated envelope when handing off (at Ready for pipelined single-parent
    successors, or after merge at merge-gates).
- **Prevent serial overlap and checkout drift by construction (with
  Pipeline-at-Ready):**
  - Start step 1 itself in a fresh isolated worktree off `origin/main` so the
    shared checkout is never left on an old feature branch.
  - **Pipeline single-parent `[serial]` successors at Ready:** Once a PR is
    curated, reviewed clean, locally verified (including full `pytest` when
    required), and marked ready with GitHub auto-merge enabled, launch its
    single-parent successor immediately in a fresh isolated worktree branched
    from the ready branch (`baseRef` set to the ready branch,
    `startFromOrigin: false`; if the parent has already merged to `origin/main`
    before the successor starts, cut directly from `origin/main`, and if
    `origin/main` has advanced with conflicting changes while the parent is
    still unmerged, wait for the parent to merge first), passing
    `<parent-head-sha>` and `<parent-pr>` in the Baton Envelope. The
    predecessor thread stays alive to watch its own PR merge (repairing any
    rare CI failure), completes any post-merge plan update for standalone PRs
    (wave PRs defer plan updates to the wave closeout per §5), and then
    settles.
  - **Draft, rebase, and re-review rules on stacked successors:** While stacked
    on `<parent-head-sha>`, the successor still commits as it goes, runs
    `python3 tools/envelope_scan.py --range <parent-head-sha>..HEAD` before
    each push, opens a draft PR targeting the parent branch right after commit
    1, and runs inner-loop/fast-lane tests plus independent cross-family review
    scoped to `<parent-head-sha>..HEAD` while the parent's CI runs. Before
    running `origin/main`-relative benchmarks or marking its own PR ready, it
    confirms `<parent-pr>` merged to `main`, runs
    `git fetch origin && git rebase --onto origin/main <parent-head-sha>`,
    retargets the draft PR base to `main`, runs
    `python3 tools/envelope_scan.py --range origin/main..HEAD`, inspects
    `git diff --stat origin/main..HEAD`, and updates the branch with
    `--force-with-lease`. Consistent with §4 Curation and §Branches, an earlier
    clean review carries over only when the rebased tree ID matches the
    reviewed tree ID (`git rev-parse <reviewed-sha>^{tree}` equals
    `git rev-parse HEAD^{tree}`); on any tree mismatch — including from a
    post-ready parent CI fix, conflict resolution, or a concurrent `main`
    merge — run a fresh independent review of `origin/main..HEAD` before
    marking ready.
  - **Keep merge-gates where multi-parent or `main` artifacts are required:**
    Do not stack past wave closeouts (which import `tools/ci-node-durations.json`
    from `main` and re-profile the merged wave), multi-parent parallel joins,
    or PRs whose successor depends on a post-merge `main` workflow dispatch;
    cut those successors from `origin/main` after their parent PR(s) merge.
  - When a `[parallel]` wave becomes unblocked, launch one fresh top-level
    thread per PR (each in its own isolated worktree with its explicit
    `Assigned PR`). At a parallel join, either designate one closeout
    coordinator in the Baton Envelope or allow whichever lane merges last to
    claim launch rights via an atomic local lock
    (`mkdir "$(git rev-parse --git-common-dir)/<wave>-closeout.lock"`). In
    either mode, before launching the closeout or join step, verify via
    `gh pr list --state merged`, `gh pr list --state open`, and
    `git ls-remote --heads origin` that every assigned PR in the wave merged to
    `main` and no closeout branch or PR already exists; if any PR is still
    open, unstarted, or closed unmerged, if a closeout branch or PR already
    exists, or if launching fails, release the lock (when held) and stop
    without launching.
- **Settle finished threads cleanly:** Settle a thread (`t3_thread_organize`
  with `settle`) as soon as it has no active PR watch or remaining post-merge
  duty — either in the same turn after its PR merges and the baton is handed
  off, or immediately upon reaching a terminal stop condition (including stops
  before PR creation or after an abandoned PR) — so the sidebar stays clean and
  later status questions are not sent into a cold, high-context thread.

## Asking the owner

Ask when a decision changes what the product does, what a user sees, how
data is handled, or what a plan committed to. Otherwise apply the recommended
choice, record it in the commit or plan, and keep going; the owner adjusts
afterwards.

When you ask, state the question in one or two sentences, the options, your
recommendation and what it costs to change later.
