//! Experiment `vm` (7C-3): a Rust interpreter over 7C-2's bytecode. A stub
//! until 7C-3 fills it in.

use pyo3::prelude::*;

/// Adds this experiment's functions to `m` and its name to `experiments`.
/// The stub registers nothing, so the seam treats the experiment as absent.
pub fn register(_m: &Bound<'_, PyModule>, _experiments: &mut Vec<&'static str>) -> PyResult<()> {
    Ok(())
}
