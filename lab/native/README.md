# Native lab (`lab/native/`)

Stage 7C of `docs/plans/simplification-and-python-plan.md` asks how much of
the remaining cost is the interpreter itself. This crate holds the Rust side
of that question. Nothing in the default path depends on it: plain CPython is
the reference semantics, and every experiment is off unless `ATTESTORY_NATIVE`
turns it on.

## Layout

| File | Role |
| --- | --- |
| `src/lib.rs` | The `attestory_native` module: `BUILD_HASH`, `EXPERIMENTS`, `ping()`, and one registration call per experiment |
| `src/canonical.rs` | Experiment `canonical` (7C-1): the strict-JSON check's fast path, canonical JSON text and its SHA-256 |
| `src/vm.rs` | Experiment `vm` (7C-3): a Rust interpreter over 7C-2's bytecode |
| `build.rs` | Bakes a SHA-256 over every build input into `BUILD_HASH` |
| `pyproject.toml` | `maturin` build configuration |

The Python seam is `packages/kernel/native.py`. It is the only way code
reaches the module.

## Build

Build into a lab virtualenv under the ignored `temp/`, never into the shared
interpreter. From the repository root:

```sh
python3 -m venv temp/native-venv
temp/native-venv/bin/pip install -r requirements.txt maturin==1.16.0
VIRTUAL_ENV="$PWD/temp/native-venv" temp/native-venv/bin/maturin develop --release -m lab/native/Cargo.toml
```

A clean release build took about 12 s on Apple Silicon with rustc 1.93.0.
Cargo's build tree is `lab/native/target/` (ignored); the module itself is
installed into the virtualenv's `site-packages`.

Then run the lab tests with that interpreter:

```sh
env -u NO_COLOR -u FORCE_COLOR temp/native-venv/bin/python -m pytest tests/test_native_guard.py -q
```

`tests/test_native_*.py` is the lab's test set; `native-lab.yml` runs it.

## Freshness

`build.rs` hashes `Cargo.toml`, `Cargo.lock`, `build.rs`, `pyproject.toml`
and every file under `src/` (domain tag, then each path in byte order with a
NUL, its length as 8 big-endian bytes and its contents). `native.py`
recomputes the same hash from the checkout when it loads the module and
refuses a build whose hash differs. After any edit to the crate, rebuild
before turning the switch on. The two implementations of the scheme must stay
identical; `tests/test_native_guard.py` pins it and checks the real build
against the checkout.

## Switch

`ATTESTORY_NATIVE` takes one value:

| Value | Effect |
| --- | --- |
| unset, empty, `0`, `off` | Nothing native runs and the module is never imported |
| `1` | Every experiment the build registers runs natively |
| `check` | Every registered experiment runs native and pure side by side, returns the pure outcome, and raises `NativeParityError` with the call site on the first difference |
| `canonical`, `vm` | Only that experiment, natively |
| `canonical-check`, `vm-check` | Only that experiment, side by side |

Any value but off fails loudly (`NativeGuardError`) when the module is not
built or is stale. Naming an experiment the build does not register is also
an error. An experiment reaches its Rust code through
`native.dispatch(name, where, pure, native)`.

## Adding an experiment

Fill in its module's `register`: add its functions to the module and push its
name onto `experiments`. Route a call site through `native.dispatch`, add its
parity tests as `tests/test_native_<experiment>.py`, and dispatch
`native-lab.yml` on the branch (`gh workflow run native-lab.yml --ref <branch>`)
to record the Linux build time and result. Keep the crate under about 1,500
lines of Rust (the Gate C transparency criterion).

## Experiment `canonical`

Two contracts, each with a pure Python reference that stays authoritative:

- **Strict check.** `plain_json(value)` is `_plain_json` in
  `packages/kernel/json_schema.py`. A false answer sends `_not_json` to the
  Python fault walk, so the first fault, its path and its message always come
  from Python.
- **Canonical serialization.** `canonical_json(value)` and
  `canonical_sha256(value)` are `packages/kernel/canonical.py`:
  `json.dumps(value, sort_keys=True, separators=(",", ":"))` and the SHA-256
  hex of its bytes. They serialize only exact `dict`, `list`, `str`, `int`
  (within `i64`), finite `float`, `bool` and `None`, with exact `str` keys,
  and return `None` ("not handled") for anything else: a tuple, a subclass, a
  non-string key, NaN or an infinity, a lone surrogate, a larger `int`, or
  nesting deeper than 256 containers. The Python side then calls `json.dumps`,
  so every acceptance rule and error stays `json.dumps`'s own.

Floats use Ryu's shortest round-trip digits, laid out as `float.__repr__`
does. Rust's own `{:e}` was tried first and picks a different 17-digit string
than CPython for some values (`1059438285926254.2`); Ryu and CPython both pick
the digits nearest the exact value. `tests/test_native_canonical.py` checks
200,000 random bit patterns on every run.

`canonical.py` and `json_schema.py` read the switch once, when they are
imported. With it off they call no native code and never import the module.
Native runs first and runs none of the value's own code; when it declines,
the Python walk runs once, alone, and `check` compares only native answers.

One difference is accepted by design: the Rust walks use no Python stack, so
under `canonical` a value that failed only because the caller's stack was
nearly exhausted (`RecursionError`) now passes. That failure was a resource
limit, not an acceptance rule. `check` runs the pure walk too and keeps the
original outcome.

## Experiment `vm`

A Rust interpreter over the bytecode of
`packages/derivation/rule_ast/bytecode.py`, reached through
`native_evaluate` in `packages/derivation/evaluation/vm.py`. It is on under
`ATTESTORY_EVAL=native` (or `ATTESTORY_NATIVE=1` / `vm`), and
`ATTESTORY_EVAL=native-check` (or `ATTESTORY_NATIVE=check` / `vm-check`)
runs it beside the tree walker and raises `EvalParityError` on the first
difference, exactly as 7C-2's `check` does for the Python VM. Set both
variables and they must agree.

- **Per rule.** `vm_compile` turns a deep program into a `Program`, or
  returns `None` when any instruction is one it does not run (`DIVIDE`, the
  table lookups, `DATE_COMPARE`, the categorical collect, `READ`,
  `FALLBACK`). A rule then runs on the Rust VM from start to end or on the
  Python VM from start to end. A shallow program (a caller's `read`
  callback) and an `any` under `record_later_any_refs` also stay on the
  Python VM. `vm.native_coverage()` counts both kinds of rule; a bare
  literal is neither.
- **Values stay Python objects.** The Rust side replaces the dispatch loop,
  the value stack and the environment reads. `Decimal` arithmetic and
  comparison are the same C calls the Python VM makes, under the caller's
  `Decimal` context, and the helpers the Python VM shares with the walker
  (categorical validation, `_as_decimal` beyond an exact `Decimal` or a
  machine-sized `int`, parameter lookups, the ten leaf operations) are
  called, not copied. Each `AccessLog` write and `EvalBlocked` happens in
  the Python VM's order.
- **Opcodes.** `vm.rs` repeats the opcode numbers it runs;
  `tests/test_native_vm.py` checks them against `bytecode.py` from source,
  so a renumbering fails even where nothing is built.

## Linux evidence

`.github/workflows/native-lab.yml` runs only on `workflow_dispatch`. It builds
the crate from clean on `ubuntu-latest` with a cached toolchain and registry,
reports the build time in the job summary, and runs `tests/test_native_*.py`
with `NATIVE_LAB_EXPECT_BUILT=1`, so a missing build fails instead of
skipping. It is not a required check.
