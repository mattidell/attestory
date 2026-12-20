//! Bakes a SHA-256 over every build input into the module as
//! `ATTESTORY_NATIVE_BUILD_HASH`. `packages/kernel/native.py` recomputes the
//! same hash from the checkout on load and refuses a build whose hash differs,
//! so an edited crate cannot run until it is rebuilt.
//!
//! The scheme (keep it identical to `build_inputs_hash` in `native.py`): the
//! inputs are `Cargo.toml`, `Cargo.lock`, `build.rs`, `pyproject.toml` and
//! every file under `src/`, as crate-relative `/`-separated paths sorted by
//! their UTF-8 bytes. The digest starts with the domain tag, then for each
//! input takes its path, a NUL byte, its length as 8 big-endian bytes and its
//! contents.

use sha2::{Digest, Sha256};
use std::fs;
use std::path::Path;

const DOMAIN: &[u8] = b"attestory-native-build-inputs.v1\0";
const FIXED_INPUTS: [&str; 4] = ["Cargo.toml", "Cargo.lock", "build.rs", "pyproject.toml"];
const SOURCE_DIR: &str = "src";

fn collect(dir: &Path, prefix: &str, out: &mut Vec<String>) {
    let entries = fs::read_dir(dir).unwrap_or_else(|e| panic!("cannot list {}: {e}", dir.display()));
    for entry in entries {
        let entry = entry.expect("directory entry");
        let name = entry
            .file_name()
            .into_string()
            .expect("build input names are UTF-8");
        let relpath = format!("{prefix}/{name}");
        let path = entry.path();
        if path.is_dir() {
            collect(&path, &relpath, out);
        } else if path.is_file() {
            out.push(relpath);
        }
    }
}

fn main() {
    let crate_dir = std::env::var("CARGO_MANIFEST_DIR").expect("CARGO_MANIFEST_DIR");
    let crate_dir = Path::new(&crate_dir);

    let mut inputs: Vec<String> = FIXED_INPUTS.iter().map(|s| s.to_string()).collect();
    collect(&crate_dir.join(SOURCE_DIR), SOURCE_DIR, &mut inputs);
    inputs.sort_by(|a, b| a.as_bytes().cmp(b.as_bytes()));

    let mut digest = Sha256::new();
    digest.update(DOMAIN);
    for relpath in &inputs {
        let data = fs::read(crate_dir.join(relpath))
            .unwrap_or_else(|e| panic!("cannot read build input {relpath}: {e}"));
        digest.update(relpath.as_bytes());
        digest.update([0u8]);
        digest.update((data.len() as u64).to_be_bytes());
        digest.update(&data);
    }
    let hex: String = digest
        .finalize()
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect();

    println!("cargo:rustc-env=ATTESTORY_NATIVE_BUILD_HASH={hex}");
    for input in FIXED_INPUTS {
        println!("cargo:rerun-if-changed={input}");
    }
    println!("cargo:rerun-if-changed={SOURCE_DIR}");
}
