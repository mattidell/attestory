//! Experiment `canonical` (7C-1): strict-JSON check, canonical bytes and
//! SHA-256. A stub until 7C-1 fills it in.

use pyo3::prelude::*;

/// Adds this experiment's functions to `m` and its name to `experiments`.
/// The stub registers nothing, so the seam treats the experiment as absent.
pub fn register(_m: &Bound<'_, PyModule>, _experiments: &mut Vec<&'static str>) -> PyResult<()> {
    Ok(())
}
