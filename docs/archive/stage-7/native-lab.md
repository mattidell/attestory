# Stage 7C native lab (archived)

Stage 7C asked how much of the remaining cost was the interpreter itself. It
tried two seams that are hot, closed and easy to check. Gate C archived both.
Each kept exact parity and passed cost and transparency, and neither came near
the 15% cut in full-suite user CPU needed to keep it.

The code is on branch **`lab/stage-7c-native`**, at `c9fb15ada` (`main` after
#429). That branch has the Rust crate (`lab/native/`), the opt-in seam
`packages/kernel/native.py`, `.github/workflows/native-lab.yml`, 7C-2's
pure-Python bytecode compiler and VM (`rule_ast/bytecode.py`,
`evaluation/vm.py`, `evaluation_switch.py`) and their parity tests. Do not
delete the branch. 7C-Z removed all of this from `main`, along with the
`ATTESTORY_NATIVE` and `ATTESTORY_EVAL` switches. The tree walk is
`evaluate` again.

One piece stayed. `packages/kernel/canonical.py` is now plain Python. It gives
the 14 identical `json.dumps(value, sort_keys=True, separators=(",", ":"))`
calls, and the SHA-256 digests taken from them, one definition.
`tests/test_canonical.py` holds its contract.

## What each PR measured

All numbers are from an Apple M1 Max with CPython 3.14.3. Each workload
comparison and each Gate C measurement ran in one session on the same head.
Full-suite figures are wall / user CPU. The PR bodies give the IQRs.

| PR | Technique | Workload, before → after | Full suite | Lesson |
| :--- | :--- | :--- | :--- | :--- |
| 7C-0 #426 | Crate scaffold, build-input hash guard, dispatch-only Linux workflow | none (no seam) | 445.2 / 3,059.4 s | Scaffold only. `build.rs` hashes every build input and the seam refuses a stale build. The first `--ref main` dispatch was green, and its link is on #426. |
| 7C-1 #427 | Rust strict-JSON check, canonical bytes and SHA-256 | `project` 40.95 → 40.15 ms; `run` 71.4 → 66.6; `reference` 79.7 → 73.8; `live` 482.5 → 448.1 ms; `mortgage-slowest` 8,634 → 7,839 ms (−9.2%) | 439.8 / 3,072.3 → 418.6 / 2,885.3 s (−6.1%); check mode 445.3 / 3,117.3 s with zero differences | JSON recognition and serialization take under a tenth of suite CPU, so even a much faster Rust walk cannot reach 15%. |
| 7C-2 #428 | Flat bytecode and a stack VM in pure Python | evaluator alone 3.88 → 4.54 ms (+17%); `run` 71.2 → 72.5; `reference` 78.8 → 80.3; `live` 479.5 → 486.9 ms; 98.3% of nodes executed as bytecode (2,445 bytecode, 42 fallbacks) | tree 450.7 / 3,061.4 s; bytecode 446.3 / 3,088.0 s; check 463.7 / 3,278.1 s with zero differences | In CPython, `if`/`elif` dispatch plus stack traffic costs more than calling a handler directly, and evaluation is only about 5% of a run. |
| 7C-3 #429 | Rust dispatch loop over 7C-2's bytecode, with values kept as Python objects | tree / bytecode / native: `run` 71.3 / 73.6 / 71.8 ms; `reference` 79.3 / 80.4 / 84.1; `live` 487.3 / 498.7 / 484.0; evaluator alone 3.92 / 4.47 / 4.16 ms; 350 of 400 rules native (87.5%) | pure 442.5 / 3,066.0 s; native 441.6 / 3,071.2 s (+0.2%); native-check 467.1 / 3,302.3 s with zero differences | Moving dispatch to Rust beat the Python VM by 7% but stayed 6% behind the tree walk. Exactness kept every value a Python object and every shared helper a Python call. |

The 50 rules 7C-3 did not run natively were 34 `any` expressions under
`record_later_any_refs`, plus 16 rules that hold a `divide`, a table lookup or
a categorical collect.

## Gate C

| Criterion | 7C-1 `canonical` | 7C-3 `vm` |
| :--- | :--- | :--- |
| Parity | Pass: `ATTESTORY_NATIVE=check` full suite with zero differences; the 929-case corpus under check; 200,000 float bit patterns, a seeded generator and every content citizen | Pass: `ATTESTORY_EVAL=native-check` full suite (5,532 passed) with zero differences; the 929-case corpus under native-check; a seeded generator and every content expression |
| Gain (at least 15% of full-suite user CPU) | Fail: −6.1% | Fail: +0.2% |
| Cost (clean build under 3 min on macOS arm64 and Linux x86_64) | Pass: macOS 14.73 s cargo, 16.65 s `maturin develop`; Linux 10.91 s ([run 50589922925](https://github.com/mattidell/attestory/actions/runs/50589922925)); crates `ryu` and `sha2` | Pass: macOS 12 s; Linux 12 s ([run 50597223768](https://github.com/mattidell/attestory/actions/runs/50597223768)) and 13 s on the final head ([run 50599951984](https://github.com/mattidell/attestory/actions/runs/50599951984)); no new crate |
| Transparency | Pass | Pass: off by default; exact fallback per rule; 1,234 lines of Rust (`vm.rs` 845); README |
| **Verdict** | **Archive** | **Archive** |

## Lessons that carry forward

- **Find the cost before you choose the tool.** Both seams were hot in
  profiles, but neither held enough of the suite's CPU to move it 15%.
  Serialization is under a tenth, and evaluation is about 5% of a run. What a
  native rewrite can save is capped by the share it replaces, and the
  profiler overstates that share.
- **Exact parity with Python leaves little for Rust to win.** 7C-3's first
  high-effort review found native paths drifting from Python's protocols:
  `isinstance` against an exact type, `__class__` and proxies, `list.extend`
  length hints, a generator's `StopIteration` becoming `RuntimeError`,
  attribute lookup before argument evaluation, and Decimal context flags in
  check mode. Fixing each one meant calling back into Python, and the gain
  went with it.
- **A bytecode VM in CPython is slower than a tree walk with direct handler
  dispatch.** The VM only pays off if the values and the helpers move out of
  Python too, and for this evaluator exactness keeps them in Python.
- **Check mode is a good parity instrument and should be reused.** Running
  both implementations side by side and raising on the first difference,
  with replayed callbacks so the caller sees one set of effects, found zero
  differences across the full suite and the corpus. It did that cheaply
  (1.5–8% more suite CPU) and needed no new goldens.
- **The build was never the problem.** Clean builds took 11–17 s on both
  platforms, and the stale-build guard was cheap. If a later native
  experiment targets a seam with a large enough share, the scaffold on
  `lab/stage-7c-native` is ready to reuse.
