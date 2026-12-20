//! Experiment `canonical` (7C-1): the strict-JSON check's fast path, canonical
//! JSON text and its SHA-256. Two contracts, each with a pure Python reference:
//!
//! - `plain_json` is `_plain_json` in `packages/kernel/json_schema.py`: true
//!   only for exact `dict`/`list`/`str`/`int`/`bool`/`None` and finite exact
//!   `float`, with exact `str` keys. False sends the caller to the Python
//!   fault walk, which names the first fault, so a false here can never
//!   change an answer, only who computes it.
//! - `canonical_json` and `canonical_sha256` are `packages/kernel/canonical.py`:
//!   `json.dumps(value, sort_keys=True, separators=(",", ":"))` and the
//!   SHA-256 hex of its UTF-8 bytes. They handle the same plain values and
//!   return `None` ("not handled") for anything else, including a lone
//!   surrogate, an `int` outside `i64`, a non-finite `float`, nesting deeper
//!   than `MAX_DEPTH` or a container inside itself; the Python side then
//!   serializes, so `json.dumps`'s own acceptance and errors stay the only
//!   ones.
//!
//! No Python code runs during a walk: only exact built-in types are read, and
//! keys are compared as Rust strings, so nothing can mutate the value under us.
//! Both walks keep the containers they are inside (`open`), which bounds the
//! depth and declines a cycle the moment it closes, before any repeated work.

use pyo3::ffi;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyFloat, PyInt, PyList, PyString};
use sha2::{Digest, Sha256};
use std::fmt::Write;

/// Containers nested deeper than this are left to Python.
const MAX_DEPTH: usize = 256;

/// The containers a walk is inside, outermost first.
type Open = Vec<*mut ffi::PyObject>;

/// Enters `container`, or refuses when the walk is too deep or already inside it.
fn enter(container: &Bound<'_, PyAny>, open: &mut Open) -> bool {
    let pointer = container.as_ptr();
    if open.len() == MAX_DEPTH || open.contains(&pointer) {
        return false;
    }
    open.push(pointer);
    true
}

#[pyfunction]
fn plain_json(value: &Bound<'_, PyAny>) -> bool {
    plain(value, &mut Open::new())
}

// A false answer abandons the whole walk, so only a finished container is
// popped from `open`.
fn plain(value: &Bound<'_, PyAny>, open: &mut Open) -> bool {
    if value.is_none()
        || value.is_exact_instance_of::<PyString>()
        || value.is_exact_instance_of::<PyInt>()
        || value.is_exact_instance_of::<PyBool>()
    {
        return true;
    }
    if let Ok(number) = value.cast_exact::<PyFloat>() {
        return number.value().is_finite();
    }
    let finished = if let Ok(list) = value.cast_exact::<PyList>() {
        enter(value, open) && list.iter().all(|item| plain(&item, open))
    } else if let Ok(dict) = value.cast_exact::<PyDict>() {
        enter(value, open)
            && dict
                .iter()
                .all(|(key, item)| key.is_exact_instance_of::<PyString>() && plain(&item, open))
    } else {
        return false;
    };
    if finished {
        open.pop();
    }
    finished
}

#[pyfunction]
fn canonical_json(value: &Bound<'_, PyAny>) -> Option<String> {
    let mut out = String::new();
    write_value(value, &mut Open::new(), &mut out).then_some(out)
}

#[pyfunction]
fn canonical_sha256(value: &Bound<'_, PyAny>) -> Option<String> {
    let text = canonical_json(value)?;
    let mut hex = String::with_capacity(64);
    for byte in Sha256::digest(text.as_bytes()).iter() {
        write!(hex, "{byte:02x}").expect("writing to a String");
    }
    Some(hex)
}

/// Appends `value`'s canonical text to `out`; false when it is not handled,
/// which abandons the whole walk (so, as in `plain`, only a finished
/// container is popped from `open`).
fn write_value(value: &Bound<'_, PyAny>, open: &mut Open, out: &mut String) -> bool {
    if value.is_none() {
        out.push_str("null");
        return true;
    }
    if let Ok(flag) = value.cast_exact::<PyBool>() {
        out.push_str(if flag.is_true() { "true" } else { "false" });
        return true;
    }
    if value.is_exact_instance_of::<PyInt>() {
        return match value.extract::<i64>() {
            Ok(number) => {
                write!(out, "{number}").expect("writing to a String");
                true
            }
            Err(_) => false,
        };
    }
    if let Ok(number) = value.cast_exact::<PyFloat>() {
        let number = number.value();
        if !number.is_finite() {
            return false;
        }
        write_float(number, out);
        return true;
    }
    if let Ok(text) = value.cast_exact::<PyString>() {
        return match text.to_str() {
            Ok(text) => {
                write_string(text, out);
                true
            }
            Err(_) => false,
        };
    }
    if let Ok(list) = value.cast_exact::<PyList>() {
        if !enter(value, open) {
            return false;
        }
        out.push('[');
        for (index, item) in list.iter().enumerate() {
            if index > 0 {
                out.push(',');
            }
            if !write_value(&item, open, out) {
                return false;
            }
        }
        out.push(']');
        open.pop();
        return true;
    }
    if let Ok(dict) = value.cast_exact::<PyDict>() {
        if !enter(value, open) {
            return false;
        }
        let items: Vec<(Bound<'_, PyAny>, Bound<'_, PyAny>)> = dict.iter().collect();
        let mut keyed: Vec<(&str, &Bound<'_, PyAny>)> = Vec::with_capacity(items.len());
        for (key, item) in &items {
            let Ok(key) = key.cast_exact::<PyString>() else {
                return false;
            };
            let Ok(key) = key.to_str() else {
                return false;
            };
            keyed.push((key, item));
        }
        // Keys are distinct, and UTF-8 byte order is code-point order, which
        // is how Python sorts `str`.
        keyed.sort_unstable_by(|a, b| a.0.cmp(b.0));
        out.push('{');
        for (index, (key, item)) in keyed.into_iter().enumerate() {
            if index > 0 {
                out.push(',');
            }
            write_string(key, out);
            out.push(':');
            if !write_value(item, open, out) {
                return false;
            }
        }
        out.push('}');
        open.pop();
        return true;
    }
    false
}

/// `json.dumps`'s `ensure_ascii` string: printable ASCII but `"` and `\`
/// as is, the short escapes, and everything else as lowercase `\uXXXX`, with
/// a surrogate pair above the Basic Multilingual Plane.
fn write_string(text: &str, out: &mut String) {
    out.push('"');
    let mut start = 0;
    for (index, ch) in text.char_indices() {
        if (' '..='~').contains(&ch) && ch != '"' && ch != '\\' {
            continue;
        }
        out.push_str(&text[start..index]);
        start = index + ch.len_utf8();
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            '\u{8}' => out.push_str("\\b"),
            '\u{c}' => out.push_str("\\f"),
            _ => {
                let mut units = [0u16; 2];
                for unit in ch.encode_utf16(&mut units) {
                    write!(out, "\\u{unit:04x}").expect("writing to a String");
                }
            }
        }
    }
    out.push_str(&text[start..]);
    out.push('"');
}

/// Python's `float.__repr__` for a finite value: the shortest digits that
/// round-trip, nearest the exact value when several do (Ryu's choice and
/// CPython's; Rust's own `{:e}` can pick another), in fixed notation when the
/// decimal point falls in `-4 < decpt <= 16` (with `.0` when there is no
/// fraction), otherwise in exponent notation with a signed exponent of at
/// least two digits.
fn write_float(number: f64, out: &mut String) {
    let mut buffer = ryu::Buffer::new();
    let text = buffer.format_finite(number);
    let text = match text.strip_prefix('-') {
        Some(rest) => {
            out.push('-');
            rest
        }
        None => text,
    };
    // Read Ryu's layout back into digits and a decimal-point position.
    let (significand, exponent) = match text.split_once('e') {
        Some((significand, exponent)) => (significand, exponent.parse::<i32>().expect("Ryu exponent")),
        None => (text, 0),
    };
    let (whole, fraction) = significand.split_once('.').unwrap_or((significand, ""));
    let mut decpt = whole.len() as i32 + exponent;
    let all = format!("{whole}{fraction}");
    let leading = all.len() - all.trim_start_matches('0').len();
    let digits = all.trim_matches('0');
    let digits = if digits.is_empty() {
        decpt = 1;
        "0"
    } else {
        decpt -= leading as i32;
        digits
    };
    if decpt <= -4 || decpt > 16 {
        out.push_str(&digits[..1]);
        if digits.len() > 1 {
            out.push('.');
            out.push_str(&digits[1..]);
        }
        let exponent = decpt - 1;
        let sign = if exponent < 0 { '-' } else { '+' };
        write!(out, "e{sign}{:02}", exponent.unsigned_abs()).expect("writing to a String");
    } else if decpt <= 0 {
        out.push_str("0.");
        out.extend(std::iter::repeat_n('0', decpt.unsigned_abs() as usize));
        out.push_str(digits);
    } else {
        let point = decpt as usize;
        if point >= digits.len() {
            out.push_str(digits);
            out.extend(std::iter::repeat_n('0', point - digits.len()));
            out.push_str(".0");
        } else {
            out.push_str(&digits[..point]);
            out.push('.');
            out.push_str(&digits[point..]);
        }
    }
}

/// Adds this experiment's functions to `m` and its name to `experiments`.
pub fn register(m: &Bound<'_, PyModule>, experiments: &mut Vec<&'static str>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(plain_json, m)?)?;
    m.add_function(wrap_pyfunction!(canonical_json, m)?)?;
    m.add_function(wrap_pyfunction!(canonical_sha256, m)?)?;
    experiments.push("canonical");
    Ok(())
}
