//! Stage 7C native ceiling lab. Every experiment is opt-in behind
//! `ATTESTORY_NATIVE` and reached only through `packages/kernel/native.py`,
//! which checks `BUILD_HASH` against the checkout before handing the module
//! out. Plain Python stays the reference semantics.
//!
//! Each experiment is its own Rust module with one registration function. A
//! registered experiment adds its functions to the module and its name to
//! `EXPERIMENTS`; the seam refuses to dispatch an experiment the build does
//! not register.

use pyo3::prelude::*;
use pyo3::types::PyTuple;

mod canonical;
mod vm;

/// SHA-256 over every build input, computed by `build.rs`.
const BUILD_HASH: &str = env!("ATTESTORY_NATIVE_BUILD_HASH");

/// Smoke test for the toolchain and the import path.
#[pyfunction]
fn ping() -> &'static str {
    "pong"
}

#[pymodule]
fn attestory_native(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("BUILD_HASH", BUILD_HASH)?;
    m.add_function(wrap_pyfunction!(ping, m)?)?;

    let mut experiments: Vec<&'static str> = Vec::new();
    canonical::register(m, &mut experiments)?;
    vm::register(m, &mut experiments)?;
    m.add("EXPERIMENTS", PyTuple::new(m.py(), experiments)?)?;
    Ok(())
}
