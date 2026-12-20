# Performance

What stays true about speed after Stage 7: which paths are hot, the rules that
keep their fast versions correct, how an accelerator is built and guarded, and
how a speed claim is measured. The Stage 7 record, with every measured lesson
row, is in `docs/plans/simplification-and-python-plan.md` ("Stage 7"); the
archived native experiments are in `docs/archive/stage-7/native-lab.md`.

Plain CPython stays authoritative (invariant 13 in
`docs/design-invariants.md`). Nothing here may change an
emitted byte: no golden, reference output, fixture or published finding moves
because something got faster.

## Hot paths and what keeps them sound

- **Admission** (`packages/kernel/findings.py`, `_AdmissionView`). The currency
  view an enforcer reads is computed lazily from the same prospective state,
  at most once per admission, the first time an enforcer needs it. An enforcer
  may skip a declared pair only when the registry's declared pairs show the act
  cannot reach it. The kernel defers work; it never skips it on a guess.
  Refusal messages and their order do not change.
- **Strict JSON** (`packages/kernel/json_schema.py`). A path-free walk accepts
  valid JSON; only when it finds a fault does the path-building walk run, so
  the reported fault, path and message are the ones the full walk reports.
- **Canonical bytes** (`packages/kernel/canonical.py`). One definition of
  `json.dumps(value, sort_keys=True, separators=(",", ":"))` and its SHA-256.
  `tests/test_canonical.py` holds the contract.
- **Tax helper projection** (`packages/tax/_projection.py`). A helper that
  appends acts steps its existing state through `findings.fold_session` only
  when the old log is an exact prefix and `companion_registry_in_force` agrees
  for both logs, because a package adoption can change earlier admissions.
  Otherwise it projects cold. Reuse lasts one operation; there is no
  module-level cache.
- **Forward runner** (`packages/derivation/runner_parts/`, `subject_dispatch.py`,
  `evaluation/categories.py`). Per-run indexes are pure functions of the run's
  fixed inputs (`ctx.rules`, `ctx.input_bindings`, the fact types). A shared
  helper such as `is_eligible` may read them, because they change how fast it
  answers, not what it answers.
- **Reference runner** (`packages/derivation/reference_runner.py`). It keeps
  its own backward, demand-driven traversal. Its memos (`explored`,
  `ineligible_at`) are local to one `run_reference` call and keyed on the
  attempt epoch, and state that records traversal (which rules were attempted,
  found ineligible or demanded) is never shared with the forward runner. The
  sequence of rule attempts is the one the unmemoized runner made, and a test
  proves it. Portability (`rule-language-and-execution.md`) depends on this.
- **Parsed citizens** (`packages/derivation/rule_ast/cache.py`). A pinned
  citizen of plain JSON types is parsed once per process while its entry
  stays in the bounded cache (4,096 entries, least recently used evicted
  first); anything else is parsed directly. The key is the exact pin plus the SHA-256 of the
  citizen's marshal bytes, never which dict holds it. Entries hold only frozen nodes
  and symbol sets; a hit re-attaches the caller's own raw dicts.
- **Presentation text** (`packages/derivation/presentation/labels.py`).
  Sentence splitting is one index-based pass that checks a boundary only where
  one can occur. Its results are cached with `functools.lru_cache` because
  they are pure functions of a string.
- **The lattice oracle** (`tests/test_incremental_lattice.py`). Every prefix
  is still checked and full bytes are still compared, oracle against
  candidate, through one serializer. A faster serializer is tested against a
  frozen copy of the old one, and the registry fingerprint changes whenever
  the canonical bytes would, including an in-place nested mutation.

## Caches

A cache lives inside one run, call or fold session, or is keyed by content
(an exact pin or a checksum), never by `id()` of a mutable object.
`functools.lru_cache` goes only on pure functions of immutable arguments that
return immutable values. Every cache has a test showing that a changed input
misses.

## Accelerators

An accelerator is off by default or falls back exactly, the pure path runs in
CI on every PR, and compiled or native code is never the only thing that
proves a behavior.

- **mypyc** stays available for local use and is not in CI: typed-compiled
  beat typed-pure by only 1.08× on full-suite user CPU, under the 1.3× bar.
  `python3 tools/build_mypyc.py build | clean | status` compiles the
  allowlist in place and writes `generated/mypyc/manifest.json`.
  `packages/accel_guard.py` holds `ALLOWLIST` and runs from
  `packages/__init__.py` before any allowlisted module loads. It refuses a
  stale, unrecorded or wrong-interpreter build (SHA-256, never mtime).
  `ATTESTORY_ACCEL` is `off`, `auto` (the default, so a checkout with no build
  runs pure) or `require`.
- **Native (Rust)** was tried for canonical JSON and for the evaluator and
  archived. Neither reached the 15% suite gain its gate asked for, because
  exact parity with Python's object protocols kept most of the work in Python
  calls. Any new native experiment starts from
  `docs/archive/stage-7/native-lab.md` and the `lab/stage-7c-native` branch.

## Test execution

- `pytest.ini` runs `-n auto --dist worksteal`. `load` leaves workers idle
  behind a few long tests (+42% wall), and other worker counts were no better
  on wall time.
- `tests/conftest.py` sets `gc.set_threshold(50_000, 20, 20)` in the xdist
  controller and every worker, which cut about 7–8% of full-suite CPU on
  CPython 3.14. `gc.freeze()` made it slower.
- CI runs CPython 3.14, which alone was about a fifth faster than 3.13.
- A test that loops over independent live runs is parametrized per case so
  worksteal can spread it. A loop whose steps depend on each other (the
  lattice prefix fold) stays one test.
- `FAST_LANE_BUDGET_SECONDS` is never raised. A slow test moves to a lower
  layer (`docs/workflow.md`, "Test layers") or becomes an honest `live` test.

## CI

`verify` is the required check. `tools/ci_gate.py` packs the full suite onto
`SHARD_COUNT` standard runners (4) by longest-first greedy packing over
`tools/ci-node-durations.json`, and its coverage step proves each collected
test ran exactly once. The weights are JUnit testcase wall seconds imported
with `python3 -m tools.ci_gate import-durations` from a `main` run's shard
artifacts; a test with no weight takes the median. Re-import them after a
change that moves suite time noticeably. Larger or paid runners are not used.
The count is chosen for the shortest wait, not the fewest runners: the
repository is public, so standard runners cost nothing, and setup is under a
minute per shard. In Stage 7D, two runners raised the median wait by about
4–8 min against one four-runner sample. The GitHub runner fleet mixes CPU
models that differ by about 1.4×, so the wait varies by minutes on identical
code.

## Measuring

`tools/perf_probe.py` measures the same way every time:

- `run` prints median, IQR, min and max as JSON for the named workloads:
  `project`, `currency`, `run`, `reference`, `live` (on the Track 5 return
  from `tests/helpers/sli_recording.py`) and `node:<pytest id>` with presets
  `lattice-blocked-current`, `mortgage-slowest` and `age-blindness`.
- `profile` prints a cProfile top-N by own time. Profiles inflate shares;
  claims use unprofiled numbers.
- `ab --base <ref>` runs base and head alternately on the same machine in one
  session and prints a markdown delta table. An identity A/B varies by up to
  about 1.2%.
- `ci-summary <dirs>` reads `gh run download` shard artifacts and prints
  worker-s, summed shard session, user CPU and each runner's CPU model.

The protocol:

- A technique's gain is an `ab` of its PR against its base, at least 7
  repeats, reported as median with spread. The full suite runs once per PR to
  catch regressions, not to attribute gains.
- One heavy run at a time per machine: full `pytest`, the 929-case corpus and
  `perf_probe` take `mkdir "$(git rev-parse --git-common-dir)/stage7-heavy-run.lock"`
  and remove only a lock they created. Check for foreign `pytest` processes
  first; an overlapping run is discarded, not averaged in.
- A single CI run is not evidence of a speedup or a slowdown. A CI number is
  read at a wave boundary, as the median of 3 full (not docs-only) runs of
  one revision, the closeout's base on `main`, each from "Re-run all jobs"
  (never "Re-run failed jobs", which leaves `verify` reading the first
  attempt). Download each attempt's artifacts before the next re-run, because
  a re-run replaces them.
- A slowdown on the targeted workload, or more than 2% on the full suite
  (wall or user CPU), is reported, not hidden, and stops the change for an
  owner decision before it merges. A stepping stone that a later change is
  planned to recover is recorded instead (owner directive, 2026-12-19).

## Lessons that generalize

- Fix the algorithm before compiling it. Plain-Python algorithm and cache work
  in 7A cut full-suite CPU 46%. On top of that, mypyc saved 7.5% and the best
  native experiment 6.1%, and neither earned a place in CI.
- Typing for a compiler helps CPython too. Removing generators, reflection and
  repeated attribute reads gained about as much on the interpreter as under
  mypyc, which shrank mypyc's margin.
- Native code that must match Python exactly pays for it. Each parity fix in
  the Rust evaluator called back into Python, and the gain disappeared.
- Measure the share before choosing the tool. JSON work was under a tenth of
  suite CPU, so no Rust speedup on it could reach 15%.
- The interpreter version and the collector are cheap levers: CPython 3.14
  and a larger young-generation threshold together cut about a quarter of
  suite time with no code change.
- Fewer CI runners do not save much. From 4 to 2, job-minutes stayed about
  flat (about 35 against 31) and the wait grew from about 11 to 15–19 min,
  because setup was a small share of each job. CI went back to four runners.
