//! Experiment `vm` (7C-3): a Rust interpreter over 7C-2's bytecode
//! (`packages/derivation/rule_ast/bytecode.py`).
//!
//! `packages/derivation/evaluation/vm.py` hands `vm_compile` a deep program.
//! It returns a `Program`, or `None` when the program holds an instruction
//! this VM does not run; the Python VM then runs that rule. A rule therefore
//! runs natively from start to end or not at all.
//!
//! The Rust side replaces the dispatch loop, the value stack and the reads of
//! the environment. Values stay Python objects, and every operation on them is
//! the one the Python VM performs, in the same order: `Decimal` arithmetic and
//! comparison go through the same C implementation under the caller's
//! `Decimal` context, and the helpers the Python VM shares with the tree
//! walker (categorical validation, `_as_decimal` beyond an exact `Decimal` or
//! a machine-sized `int`, the parameter lookups and the leaf operations) are
//! called, not copied. Each `AccessLog` write and each `EvalBlocked` is the
//! Python VM's. Messages are built with `str.format`, which formats as the
//! Python VM's f-strings do.
//!
//! `vm_configure` must run once first: it hands over those helpers.

use pyo3::basic::CompareOp;
use pyo3::call::PyCallArgs;
use pyo3::exceptions::{PyRuntimeError, PyStopIteration};
use pyo3::intern;
use pyo3::prelude::*;
use pyo3::sync::PyOnceLock;
use pyo3::types::{PyBool, PyDict, PyFloat, PyInt, PyList, PySet, PyString, PyTuple};

// The opcodes this VM runs: the constants at the top of `bytecode.py`.
// `tests/test_native_vm.py` checks every one against that module.
const CONST: i64 = 0;
const REF: i64 = 1;
const CATEGORY_LITERAL: i64 = 2;
const JUMP_IF_FALSE: i64 = 3;
const JUMP: i64 = 4;
const CATEGORY_OPERAND_LITERAL: i64 = 5;
const CATEGORY_OPERAND_REF: i64 = 6;
const CATEGORICAL_COMPARE: i64 = 8;
const DECIMAL: i64 = 9;
const COMPARE: i64 = 10;
const ALL_TEST: i64 = 11;
const ALL_TRUE: i64 = 12;
const ANY_RECORDING: i64 = 13;
const ANY_TEST: i64 = 14;
const ANY_FALSE: i64 = 15;
const NOT: i64 = 16;
const ADD: i64 = 17;
const MAX: i64 = 18;
const SUBTRACT: i64 = 19;
const MULTIPLY: i64 = 20;
const ROUND_BEGIN: i64 = 22;
const ROUND_MODE: i64 = 23;
const ROUND_END: i64 = 24;
const PARAMETER_KEYED: i64 = 29;
const PARAMETER_LOOKUP: i64 = 30;
const CDS_TEST: i64 = 33;
const CDS_MEMBERS: i64 = 34;
const PARAMETER: i64 = 38;
const BLOCK: i64 = 47;

const OPCODES: [(&str, i64); 29] = [
    ("CONST", CONST),
    ("REF", REF),
    ("CATEGORY_LITERAL", CATEGORY_LITERAL),
    ("JUMP_IF_FALSE", JUMP_IF_FALSE),
    ("JUMP", JUMP),
    ("CATEGORY_OPERAND_LITERAL", CATEGORY_OPERAND_LITERAL),
    ("CATEGORY_OPERAND_REF", CATEGORY_OPERAND_REF),
    ("CATEGORICAL_COMPARE", CATEGORICAL_COMPARE),
    ("DECIMAL", DECIMAL),
    ("COMPARE", COMPARE),
    ("ALL_TEST", ALL_TEST),
    ("ALL_TRUE", ALL_TRUE),
    ("ANY_RECORDING", ANY_RECORDING),
    ("ANY_TEST", ANY_TEST),
    ("ANY_FALSE", ANY_FALSE),
    ("NOT", NOT),
    ("ADD", ADD),
    ("MAX", MAX),
    ("SUBTRACT", SUBTRACT),
    ("MULTIPLY", MULTIPLY),
    ("ROUND_BEGIN", ROUND_BEGIN),
    ("ROUND_MODE", ROUND_MODE),
    ("ROUND_END", ROUND_END),
    ("PARAMETER_KEYED", PARAMETER_KEYED),
    ("PARAMETER_LOOKUP", PARAMETER_LOOKUP),
    ("CDS_TEST", CDS_TEST),
    ("CDS_MEMBERS", CDS_MEMBERS),
    ("PARAMETER", PARAMETER),
    ("BLOCK", BLOCK),
];

/// `_compare`'s comparisons, in the order it evaluates them.
const COMPARISONS: [(&str, CompareOp); 6] = [
    ("eq", CompareOp::Eq),
    ("ne", CompareOp::Ne),
    ("gt", CompareOp::Gt),
    ("gte", CompareOp::Ge),
    ("lt", CompareOp::Lt),
    ("lte", CompareOp::Le),
];

/// The Python objects the VM calls, handed over once by `vm_configure`.
struct Support {
    eval_blocked: Py<PyAny>,
    absent: Py<PyAny>,
    invalid: Py<PyAny>,
    lookup_miss: Py<PyAny>,
    mismatch: Py<PyAny>,
    decimal: Py<PyAny>,
    as_decimal: Py<PyAny>,
    compare: Py<PyAny>,
    flatten: Py<PyAny>,
    validate_categorical: Py<PyAny>,
    validate_ref_categorical: Py<PyAny>,
    categorical_ref_operand: Py<PyAny>,
    categorical_domain_key: Py<PyAny>,
    parameter_unversioned: Py<PyAny>,
    parameter_version_count: Py<PyAny>,
    round_modes: Py<PyAny>,
    max: Py<PyAny>,
    /// The leaf handlers, indexed by `opcode - PARAMETER`.
    leaves: Vec<Py<PyAny>>,
}

static SUPPORT: PyOnceLock<Support> = PyOnceLock::new();

#[pyfunction]
fn vm_configure(support: &Bound<'_, PyDict>) -> PyResult<()> {
    let py = support.py();
    let item = |key: &str| -> PyResult<Py<PyAny>> {
        support
            .get_item(key)?
            .map(Bound::unbind)
            .ok_or_else(|| PyRuntimeError::new_err(format!("vm_configure: no {key:?}")))
    };
    let leaves = item("leaves")?
        .bind(py)
        .try_iter()?
        .map(|leaf| leaf.map(Bound::unbind))
        .collect::<PyResult<Vec<_>>>()?;
    if leaves.len() != (BLOCK - PARAMETER + 1) as usize {
        return Err(PyRuntimeError::new_err("vm_configure: one leaf handler per leaf opcode"));
    }
    let built = Support {
        eval_blocked: item("EvalBlocked")?,
        absent: item("BLOCK_ABSENT")?,
        invalid: item("BLOCK_INVALID")?,
        lookup_miss: item("BLOCK_LOOKUP_MISS")?,
        mismatch: item("BLOCK_CATEGORICAL_DOMAIN_MISMATCH")?,
        decimal: item("Decimal")?,
        as_decimal: item("_as_decimal")?,
        compare: item("_compare")?,
        flatten: item("_flatten")?,
        validate_categorical: item("_validate_categorical_value")?,
        validate_ref_categorical: item("_validate_ref_categorical_value")?,
        categorical_ref_operand: item("_categorical_ref_operand")?,
        categorical_domain_key: item("categorical_domain_key")?,
        parameter_unversioned: item("parameter_unversioned")?,
        parameter_version_count: item("parameter_version_count")?,
        round_modes: item("_ROUND_MODES")?,
        max: item("max")?,
        leaves,
    };
    // The helpers are module-level functions, so a second call hands over the
    // same objects; the first configuration stands.
    let _ = SUPPORT.set(py, built);
    Ok(())
}

// -- programs ----------------------------------------------------------------

/// A `ref` node's declared fields.
struct RefSpec {
    name: Py<PyAny>,
    field: Option<Py<PyAny>>,
}

enum Instr {
    Const(Py<PyAny>),
    Ref(RefSpec),
    CategoryLiteral { id: Py<PyAny>, version: Py<PyAny>, value: Py<PyAny>, result_type: Py<PyAny> },
    JumpIfFalse(usize),
    Jump(usize),
    CategoryOperandLiteral { id: Py<PyAny>, version: Py<PyAny>, value: Py<PyAny> },
    CategoryOperandRef(Py<PyAny>),
    CategoricalCompare { eq: bool },
    Decimal,
    Compare { index: usize, cmp: Py<PyAny> },
    AllTest(usize),
    AllTrue,
    AnyRecording,
    AnyTest(usize),
    AnyFalse,
    Not,
    Add(usize),
    Max(usize),
    Subtract,
    Multiply,
    CdsTest(usize),
    CdsMembers(Vec<RefSpec>),
    RoundBegin,
    RoundMode,
    RoundEnd,
    ParameterKeyed(Py<PyAny>),
    ParameterLookup(Py<PyAny>),
    Leaf(usize, Py<PyAny>),
}

/// A compiled program. `has_any` says it holds an `any`, which the Python VM
/// must run when the environment records later `any` refs.
#[pyclass(frozen, module = "attestory_native")]
struct Program {
    code: Vec<Instr>,
    #[pyo3(get)]
    has_any: bool,
}

fn exact_str(value: &Bound<'_, PyAny>) -> Option<Py<PyAny>> {
    value.is_exact_instance_of::<PyString>().then(|| value.clone().unbind())
}

fn ref_spec(node: &Bound<'_, PyAny>) -> PyResult<Option<RefSpec>> {
    let py = node.py();
    let Some(name) = exact_str(&node.getattr(intern!(py, "name"))?) else {
        return Ok(None);
    };
    let field = node.getattr(intern!(py, "field"))?;
    if field.is_none() {
        return Ok(Some(RefSpec { name, field: None }));
    }
    Ok(exact_str(&field).map(|field| RefSpec { name, field: Some(field) }))
}

/// One instruction, or `None` when this VM does not run it.
fn compile_one(op: i64, a: &Bound<'_, PyAny>, index: usize, end: usize) -> PyResult<Option<Instr>> {
    let py = a.py();
    // `bytecode.py` jumps only forward, at most to the end.
    let target = || a.extract::<usize>().ok().filter(|target| index < *target && *target <= end);
    let pin = |node: &Bound<'_, PyAny>| -> PyResult<(Py<PyAny>, Py<PyAny>, Py<PyAny>)> {
        let pin = node.getattr(intern!(py, "fact_type"))?;
        Ok((
            pin.getattr(intern!(py, "id"))?.unbind(),
            pin.getattr(intern!(py, "version"))?.unbind(),
            node.getattr(intern!(py, "value"))?.unbind(),
        ))
    };
    Ok(match op {
        CONST => Some(Instr::Const(a.clone().unbind())),
        REF => ref_spec(a)?.map(Instr::Ref),
        CATEGORY_LITERAL => {
            let (id, version, value) = pin(a)?;
            let result_type = PyTuple::new(py, [id.bind(py), version.bind(py)])?.into_any().unbind();
            Some(Instr::CategoryLiteral { id, version, value, result_type })
        }
        JUMP_IF_FALSE => target().map(Instr::JumpIfFalse),
        JUMP => target().map(Instr::Jump),
        CATEGORY_OPERAND_LITERAL => {
            let (id, version, value) = pin(a)?;
            Some(Instr::CategoryOperandLiteral { id, version, value })
        }
        CATEGORY_OPERAND_REF => Some(Instr::CategoryOperandRef(a.clone().unbind())),
        CATEGORICAL_COMPARE => a
            .cast_exact::<PyString>()
            .ok()
            .map(|cmp| Instr::CategoricalCompare { eq: cmp.to_str().is_ok_and(|cmp| cmp == "eq") }),
        DECIMAL => Some(Instr::Decimal),
        COMPARE => {
            let index = a.cast_exact::<PyString>().ok().and_then(|cmp| {
                let cmp = cmp.to_str().ok()?;
                COMPARISONS.iter().position(|(name, _)| *name == cmp)
            });
            index.map(|index| Instr::Compare { index, cmp: a.clone().unbind() })
        }
        ALL_TEST => target().map(Instr::AllTest),
        ALL_TRUE => Some(Instr::AllTrue),
        ANY_RECORDING => Some(Instr::AnyRecording),
        ANY_TEST => target().map(Instr::AnyTest),
        ANY_FALSE => Some(Instr::AnyFalse),
        NOT => Some(Instr::Not),
        ADD => a.extract::<usize>().ok().map(Instr::Add),
        MAX => a.extract::<usize>().ok().map(Instr::Max),
        SUBTRACT => Some(Instr::Subtract),
        MULTIPLY => Some(Instr::Multiply),
        CDS_TEST => target().map(Instr::CdsTest),
        CDS_MEMBERS => {
            let mut members = Vec::new();
            for member in a.getattr(intern!(py, "members"))?.try_iter()? {
                match ref_spec(&member?)? {
                    Some(spec) => members.push(spec),
                    None => return Ok(None),
                }
            }
            Some(Instr::CdsMembers(members))
        }
        ROUND_BEGIN => Some(Instr::RoundBegin),
        ROUND_MODE => Some(Instr::RoundMode),
        ROUND_END => Some(Instr::RoundEnd),
        PARAMETER_KEYED => exact_str(&a.getattr(intern!(py, "parameter_id"))?).map(Instr::ParameterKeyed),
        PARAMETER_LOOKUP => exact_str(&a.getattr(intern!(py, "parameter_id"))?).map(Instr::ParameterLookup),
        PARAMETER..=BLOCK => Some(Instr::Leaf((op - PARAMETER) as usize, a.clone().unbind())),
        _ => None,
    })
}

/// The native program for a deep bytecode program, or `None` when any of
/// its instructions is one this VM does not run.
#[pyfunction]
fn vm_compile(code: &Bound<'_, PyTuple>) -> PyResult<Option<Program>> {
    let end = code.len();
    let mut out = Vec::with_capacity(end);
    let mut has_any = false;
    for (index, instruction) in code.iter().enumerate() {
        let (op, a, _b): (i64, Bound<'_, PyAny>, Bound<'_, PyAny>) = instruction.extract()?;
        has_any |= op == ANY_RECORDING;
        match compile_one(op, &a, index, end)? {
            Some(compiled) => out.push(compiled),
            None => return Ok(None),
        }
    }
    Ok(balanced(&out).then_some(Program { code: out, has_any }))
}

/// How an instruction moves the stack: what it pops, what it pushes when it
/// falls through, and, for one that branches, its target and what it pushes
/// there instead. A `Jump` never falls through.
fn stack_effect(instr: &Instr) -> (usize, usize, Option<(usize, usize)>) {
    match instr {
        Instr::Const(_)
        | Instr::Ref(_)
        | Instr::CategoryLiteral { .. }
        | Instr::CategoryOperandLiteral { .. }
        | Instr::AllTrue
        | Instr::AnyFalse
        | Instr::CdsMembers(_)
        | Instr::RoundBegin
        | Instr::ParameterKeyed(_)
        | Instr::Leaf(..) => (0, 1, None),
        Instr::JumpIfFalse(target) => (1, 0, Some((*target, 0))),
        Instr::Jump(target) => (0, 0, Some((*target, 0))),
        Instr::AllTest(target) | Instr::AnyTest(target) | Instr::CdsTest(target) => (1, 0, Some((*target, 1))),
        Instr::CategoryOperandRef(_) | Instr::Decimal | Instr::Not => (1, 1, None),
        Instr::CategoricalCompare { .. }
        | Instr::Compare { .. }
        | Instr::Subtract
        | Instr::Multiply
        | Instr::ParameterLookup(_) => (2, 1, None),
        Instr::Add(count) | Instr::Max(count) => (*count, 1, None),
        Instr::AnyRecording => (0, 0, None),
        // Reads the mode and the spec beneath it, and leaves both.
        Instr::RoundMode => (2, 2, None),
        Instr::RoundEnd => (3, 1, None),
    }
}

/// True when every path reaches each instruction at one stack depth, never
/// pops an empty stack and ends with exactly one value: the shape
/// `bytecode.py` emits.
/// Jumps go forward, so one pass sees every path into an instruction first.
fn balanced(code: &[Instr]) -> bool {
    let mut depth_at: Vec<Option<usize>> = vec![None; code.len() + 1];
    depth_at[0] = Some(0);
    fn arrive(depth_at: &mut [Option<usize>], at: usize, depth: usize) -> bool {
        match depth_at[at] {
            None => {
                depth_at[at] = Some(depth);
                true
            }
            Some(seen) => seen == depth,
        }
    }
    for (index, instr) in code.iter().enumerate() {
        let Some(depth) = depth_at[index] else { continue };
        let (pops, pushes, branch) = stack_effect(instr);
        let Some(after) = depth.checked_sub(pops) else { return false };
        if let Some((target, pushed)) = branch {
            if !arrive(&mut depth_at, target, after + pushed) {
                return false;
            }
        }
        if !matches!(instr, Instr::Jump(_)) && !arrive(&mut depth_at, index + 1, after + pushes) {
            return false;
        }
    }
    depth_at[code.len()] == Some(1)
}

// -- the machine -------------------------------------------------------------

/// The environment's fields a `ref` reads. `Environment` is frozen, so they
/// are read once per run.
struct Lookups<'py> {
    symbols: Bound<'py, PyAny>,
    fact_types: Bound<'py, PyAny>,
    result_types: Bound<'py, PyAny>,
    versions: Bound<'py, PyAny>,
    domains: Bound<'py, PyAny>,
}

struct Machine<'a, 'py> {
    py: Python<'py>,
    s: &'a Support,
    env: &'a Bound<'py, PyAny>,
    access: &'a Bound<'py, PyAny>,
    lookups: Option<Lookups<'py>>,
}

/// `mapping.get(key)`, with a stored `None` read as absent, as every caller
/// of `.get` in the Python VM reads it.
fn get<'py>(mapping: &Bound<'py, PyAny>, key: &Bound<'py, PyAny>) -> PyResult<Option<Bound<'py, PyAny>>> {
    let found = match mapping.cast_exact::<PyDict>() {
        Ok(dict) => dict.get_item(key)?,
        Err(_) => Some(mapping.call_method1(intern!(key.py(), "get"), (key,))?),
    };
    Ok(found.filter(|value| !value.is_none()))
}

impl<'py> Machine<'_, 'py> {
    fn obj(&self, value: &Py<PyAny>) -> Bound<'py, PyAny> {
        value.bind(self.py).clone()
    }

    fn set_result(&self, value: &Bound<'py, PyAny>) -> PyResult<()> {
        self.access.setattr(intern!(self.py, "result_fact_type"), value)
    }

    fn clear_result(&self) -> PyResult<()> {
        self.set_result(&self.py.None().into_bound(self.py))
    }

    /// `access.<field>.add(item)`.
    fn note(&self, field: &Bound<'py, PyString>, item: &Bound<'py, PyAny>) -> PyResult<()> {
        self.note_with(field, || Ok(item.clone()))
    }

    /// `access.<field>.add(<item>)`, resolving the set and its `add` before
    /// the item, in Python's order.
    fn note_with(
        &self, field: &Bound<'py, PyString>, item: impl FnOnce() -> PyResult<Bound<'py, PyAny>>,
    ) -> PyResult<()> {
        let set = self.access.getattr(field)?;
        match set.cast_exact::<PySet>() {
            Ok(set) => set.add(item()?),
            Err(_) => set.getattr(intern!(self.py, "add"))?.call1((item()?,)).map(drop),
        }
    }

    fn is_dict(&self, value: &Bound<'py, PyAny>) -> PyResult<bool> {
        value.is_instance(self.py.get_type::<PyDict>().as_any())
    }

    /// `EvalBlocked(category, [names])`, as the error to raise.
    fn blocked(&self, category: &Py<PyAny>, names: Vec<Bound<'py, PyAny>>) -> PyErr {
        let made = PyList::new(self.py, names).and_then(|names| self.s.eval_blocked.bind(self.py).call1((category, names)));
        match made {
            Ok(error) => PyErr::from_value(error),
            Err(error) => error,
        }
    }

    fn format(&self, template: &str, args: impl PyCallArgs<'py>) -> PyResult<Bound<'py, PyAny>> {
        PyString::new(self.py, template).call_method1(intern!(self.py, "format"), args)
    }

    fn lookups(&mut self) -> PyResult<&Lookups<'py>> {
        if self.lookups.is_none() {
            let py = self.py;
            self.lookups = Some(Lookups {
                symbols: self.env.getattr(intern!(py, "symbols"))?,
                fact_types: self.env.getattr(intern!(py, "symbol_fact_types"))?,
                result_types: self.env.getattr(intern!(py, "symbol_result_fact_types"))?,
                versions: self.env.getattr(intern!(py, "symbol_fact_versions"))?,
                domains: self.env.getattr(intern!(py, "categorical_domains"))?,
            });
        }
        Ok(self.lookups.as_ref().expect("filled above"))
    }

    /// `vm._ref`: `core._ref` followed by `evaluate`'s result-type step.
    fn reference(&mut self, spec: &RefSpec) -> PyResult<Bound<'py, PyAny>> {
        let py = self.py;
        let name = self.obj(&spec.name);
        self.note(intern!(py, "refs"), &name)?;
        let symbols = self.lookups()?.symbols.clone();
        if !symbols.contains(&name)? {
            return Err(self.blocked(&self.s.absent, vec![name]));
        }
        let val = symbols.get_item(&name)?;
        if let Some(field) = &spec.field {
            let field = self.obj(field);
            if !(self.is_dict(&val)? && val.contains(&field)?) {
                let dotted = self.format("{}.{}", (&name, &field))?;
                return Err(self.blocked(&self.s.invalid, vec![dotted]));
            }
            self.clear_result()?;
            return val.get_item(&field);
        }
        let lookups = self.lookups()?;
        let (fact_types, result_types, versions, domains) = (
            lookups.fact_types.clone(),
            lookups.result_types.clone(),
            lookups.versions.clone(),
            lookups.domains.clone(),
        );
        if let Some(mut fact_type_id) = get(&fact_types, &name)? {
            let version = match get(&result_types, &name)? {
                Some(produced) => {
                    fact_type_id = produced.get_item(0)?;
                    produced.get_item(1)?
                }
                None => get(&versions, &name)?.unwrap_or_else(|| py.None().into_bound(py)),
            };
            let shown = val.str()?;
            self.s.validate_ref_categorical.bind(py).call1((fact_type_id, shown, self.env, version))?;
        }
        let result_type = match get(&result_types, &name)? {
            Some(produced) => produced,
            None => match (get(&fact_types, &name)?, get(&versions, &name)?) {
                (Some(type_id), Some(version)) => {
                    let key = if type_id.is_exact_instance_of::<PyString>() && version.is_exact_instance_of::<PyString>() {
                        type_id.add("\x1f")?.add(&version)?
                    } else {
                        self.s.categorical_domain_key.bind(py).call1((&type_id, &version))?
                    };
                    if domains.contains(key)? {
                        PyTuple::new(py, [type_id, version])?.into_any()
                    } else {
                        py.None().into_bound(py)
                    }
                }
                _ => py.None().into_bound(py),
            },
        };
        self.set_result(&result_type)?;
        Ok(val)
    }

    /// `_as_decimal`. An exact `Decimal` is itself; a machine-sized exact
    /// `int` converts exactly, as `Decimal(str(value))` does; anything else
    /// goes to the Python helper.
    fn decimal(&self, value: Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
        let decimal = self.s.decimal.bind(self.py);
        if value.get_type().is(decimal) {
            return Ok(value);
        }
        if value.is_exact_instance_of::<PyInt>() && value.extract::<i64>().is_ok() {
            return decimal.call1((value,));
        }
        self.s.as_decimal.bind(self.py).call1((value,))
    }

    /// `_flatten`: one level of list operands spread in place. Over exact
    /// built-in types and `Decimal` it runs here; any other value goes to the
    /// Python helper, whose `isinstance` and `extend` may run that value's code.
    fn flatten(&self, values: Vec<Bound<'py, PyAny>>) -> PyResult<Vec<Bound<'py, PyAny>>> {
        let decimal = self.s.decimal.bind(self.py);
        let plain = |value: &Bound<'py, PyAny>| {
            value.is_none()
                || value.get_type().is(decimal)
                || value.is_exact_instance_of::<PyList>()
                || value.is_exact_instance_of::<PyString>()
                || value.is_exact_instance_of::<PyInt>()
                || value.is_exact_instance_of::<PyBool>()
                || value.is_exact_instance_of::<PyFloat>()
        };
        if !values.iter().all(plain) {
            let flat = self.s.flatten.bind(self.py).call1((PyList::new(self.py, values)?,))?;
            return flat.try_iter()?.collect();
        }
        let mut flat = Vec::with_capacity(values.len());
        for value in values {
            match value.cast_exact::<PyList>() {
                Ok(list) => flat.extend(list.iter()),
                Err(_) => flat.push(value),
            }
        }
        Ok(flat)
    }

    /// `_as_decimal` inside `sum`'s or `max`'s generator expression, where a
    /// `StopIteration` becomes a `RuntimeError`.
    fn generated_decimal(&self, value: Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
        self.decimal(value).map_err(|error| {
            if !error.is_instance_of::<PyStopIteration>(self.py) {
                return error;
            }
            let wrapped = PyRuntimeError::new_err("generator raised StopIteration");
            wrapped.set_cause(self.py, Some(error));
            wrapped
        })
    }

    fn run(&mut self, code: &[Instr]) -> PyResult<Bound<'py, PyAny>> {
        let py = self.py;
        let malformed = || PyRuntimeError::new_err("native VM: malformed program");
        let mut stack: Vec<Bound<'py, PyAny>> = Vec::with_capacity(8);
        let mut pc = 0;
        while pc < code.len() {
            let instr = &code[pc];
            pc += 1;
            match instr {
                Instr::Const(value) => {
                    stack.push(self.obj(value));
                    self.clear_result()?;
                }
                Instr::Ref(spec) => {
                    let value = self.reference(spec)?;
                    stack.push(value);
                }
                Instr::CategoryLiteral { id, version, value, result_type } => {
                    self.s.validate_categorical.bind(py).call1((id, value, self.env, version))?;
                    self.set_result(&self.obj(result_type))?;
                    stack.push(self.obj(value));
                }
                Instr::JumpIfFalse(target) => {
                    if !stack.pop().ok_or_else(malformed)?.is_truthy()? {
                        pc = *target;
                    }
                }
                Instr::Jump(target) => pc = *target,
                Instr::CategoryOperandLiteral { id, version, value } => {
                    let domain = self.s.validate_categorical.bind(py).call1((id, value, self.env, version))?;
                    stack.push(PyTuple::new(py, [domain, self.obj(value)])?.into_any());
                }
                Instr::CategoryOperandRef(node) => {
                    let value = stack.pop().ok_or_else(malformed)?;
                    stack.push(self.s.categorical_ref_operand.bind(py).call1((node, value, self.env))?);
                }
                Instr::CategoricalCompare { eq } => {
                    let (right_domain, right_val): (Bound<'py, PyAny>, Bound<'py, PyAny>) =
                        stack.pop().ok_or_else(malformed)?.extract()?;
                    let (left_domain, left_val): (Bound<'py, PyAny>, Bound<'py, PyAny>) =
                        stack.pop().ok_or_else(malformed)?.extract()?;
                    if left_domain.rich_compare(&right_domain, CompareOp::Ne)?.is_truthy()? {
                        let message = self.format("{} != {}", (&left_domain, &right_domain))?;
                        return Err(self.blocked(&self.s.mismatch, vec![message]));
                    }
                    let op = if *eq { CompareOp::Eq } else { CompareOp::Ne };
                    stack.push(left_val.rich_compare(&right_val, op)?);
                    self.clear_result()?;
                }
                Instr::Decimal => {
                    let value = stack.pop().ok_or_else(malformed)?;
                    stack.push(self.decimal(value)?);
                }
                Instr::Compare { index, cmp } => {
                    let right = stack.pop().ok_or_else(malformed)?;
                    let left = stack.pop().ok_or_else(malformed)?;
                    let decimal = self.s.decimal.bind(py);
                    let result = if left.get_type().is(decimal) && right.get_type().is(decimal) {
                        // `_compare` evaluates all six before it picks one.
                        let mut chosen = None;
                        for (position, (_name, op)) in COMPARISONS.iter().enumerate() {
                            let outcome = left.rich_compare(&right, *op)?;
                            if position == *index {
                                chosen = Some(outcome);
                            }
                        }
                        chosen.expect("index is one of the six")
                    } else {
                        self.s.compare.bind(py).call1((left, right, cmp))?
                    };
                    stack.push(result);
                    self.clear_result()?;
                }
                Instr::AllTest(target) | Instr::AnyTest(target) | Instr::CdsTest(target) => {
                    let truth = stack.pop().ok_or_else(malformed)?.is_truthy()?;
                    let (stops, value) = match instr {
                        Instr::AllTest(_) => (!truth, false),
                        Instr::AnyTest(_) => (truth, true),
                        _ => (!truth, true),
                    };
                    if stops {
                        stack.push(PyBool::new(py, value).to_owned().into_any());
                        self.clear_result()?;
                        pc = *target;
                    }
                }
                Instr::AllTrue | Instr::AnyFalse => {
                    stack.push(PyBool::new(py, matches!(instr, Instr::AllTrue)).to_owned().into_any());
                    self.clear_result()?;
                }
                Instr::AnyRecording => {
                    if self.env.getattr(intern!(py, "record_later_any_refs"))?.is_truthy()? {
                        return Err(PyRuntimeError::new_err(
                            "native VM: an `any` that records later refs belongs to the Python VM",
                        ));
                    }
                }
                Instr::Not => {
                    let value = stack.pop().ok_or_else(malformed)?;
                    stack.push(PyBool::new(py, !value.is_truthy()?).to_owned().into_any());
                    self.clear_result()?;
                }
                Instr::Add(count) | Instr::Max(count) => {
                    let start = stack.len().checked_sub(*count).ok_or_else(malformed)?;
                    let flat = self.flatten(stack.split_off(start))?;
                    let result = if let Instr::Add(_) = instr {
                        // `sum(..., Decimal(0))` adds onto the start value in order.
                        let mut total = self.s.decimal.bind(py).call1((0,))?;
                        for value in flat {
                            total = total.add(self.generated_decimal(value)?)?;
                        }
                        total
                    } else {
                        // `max` keeps the first item no later item exceeds.
                        let mut items = flat.into_iter();
                        match items.next() {
                            None => self.s.max.bind(py).call1((PyTuple::empty(py),))?,
                            Some(first) => {
                                let mut best = self.generated_decimal(first)?;
                                for value in items {
                                    let value = self.generated_decimal(value)?;
                                    if value.rich_compare(&best, CompareOp::Gt)?.is_truthy()? {
                                        best = value;
                                    }
                                }
                                best
                            }
                        }
                    };
                    stack.push(result);
                    self.clear_result()?;
                }
                Instr::Subtract | Instr::Multiply => {
                    let right = stack.pop().ok_or_else(malformed)?;
                    let left = stack.pop().ok_or_else(malformed)?;
                    let result = if let Instr::Subtract = instr { left.sub(right)? } else { left.mul(right)? };
                    stack.push(result);
                    self.clear_result()?;
                }
                Instr::CdsMembers(members) => {
                    let mut absent: Vec<Bound<'py, PyAny>> = Vec::new();
                    for member in members {
                        if let Err(error) = self.reference(member) {
                            let blocked = self.s.eval_blocked.bind(py);
                            if !error.is_instance(py, blocked) {
                                return Err(error);
                            }
                            let raised = error.value(py);
                            let category = raised.getattr(intern!(py, "category"))?;
                            if category.rich_compare(self.s.absent.bind(py), CompareOp::Ne)?.is_truthy()? {
                                return Err(error);
                            }
                            for name in raised.getattr(intern!(py, "missing"))?.try_iter()? {
                                absent.push(name?);
                            }
                        }
                    }
                    if !absent.is_empty() {
                        return Err(self.blocked(&self.s.absent, absent));
                    }
                    stack.push(PyBool::new(py, true).to_owned().into_any());
                    self.clear_result()?;
                }
                Instr::RoundBegin => {
                    self.note(intern!(py, "operations"), PyString::new(py, "round").as_any())?;
                    let canon = self.env.getattr(intern!(py, "canon"))?;
                    stack.push(canon.get_item("round")?.get_item("spec")?);
                }
                Instr::RoundMode => {
                    let mode = stack.last().ok_or_else(malformed)?;
                    let spec = stack.len().checked_sub(2).map(|i| &stack[i]).ok_or_else(malformed)?;
                    let known = self.s.round_modes.bind(py).contains(mode)?
                        && spec.get_item("modes")?.contains(mode)?;
                    if !known {
                        let message = self.format("unknown rounding mode: {!r}", (mode,))?;
                        return Err(self.blocked(&self.s.invalid, vec![message]));
                    }
                }
                Instr::RoundEnd => {
                    let value = stack.pop().ok_or_else(malformed)?;
                    let mode = stack.pop().ok_or_else(malformed)?;
                    let canon = stack.pop().ok_or_else(malformed)?;
                    let decimal = self.s.decimal.bind(py);
                    let unit = decimal.call1((canon.get_item("unit")?,))?;
                    // `.quantize` is looked up before its arguments are built.
                    let quantize = value.div(&unit)?.getattr(intern!(py, "quantize"))?;
                    let one = decimal.call1((1,))?;
                    let options = PyDict::new(py);
                    options.set_item("rounding", self.s.round_modes.bind(py).get_item(mode)?)?;
                    let rounded = quantize.call((one,), Some(&options))?;
                    stack.push(rounded.mul(unit)?);
                    self.clear_result()?;
                }
                Instr::ParameterKeyed(param_id) => {
                    let param_id = self.obj(param_id);
                    self.note(intern!(py, "parameters"), &param_id)?;
                    let parameters = self.env.getattr(intern!(py, "parameters"))?;
                    let index = self.env.getattr(intern!(py, "parameter_index"))?;
                    let param = self.s.parameter_unversioned.bind(py).call1((&parameters, &param_id, &index))?;
                    if param.is_none() {
                        let count = self.s.parameter_version_count.bind(py).call1((&parameters, &param_id, &index))?;
                        let category = if count.gt(1)? { &self.s.invalid } else { &self.s.absent };
                        return Err(self.blocked(category, vec![param_id]));
                    }
                    self.note_with(intern!(py, "parameter_versions"), || {
                        let version = param.get_item("version")?.str()?;
                        Ok(PyTuple::new(py, [param_id, version.into_any()])?.into_any())
                    })?;
                    stack.push(param.get_item("values")?);
                }
                Instr::ParameterLookup(param_id) => {
                    let key = stack.pop().ok_or_else(malformed)?;
                    let values = stack.pop().ok_or_else(malformed)?;
                    if !(self.is_dict(&values)? && values.contains(&key)?) {
                        let message = self.format("{}[{!r}]", (self.obj(param_id), &key))?;
                        return Err(self.blocked(&self.s.lookup_miss, vec![message]));
                    }
                    stack.push(self.decimal(values.get_item(&key)?)?);
                    self.clear_result()?;
                }
                Instr::Leaf(index, node) => {
                    let handler = self.s.leaves[*index].bind(py);
                    stack.push(handler.call1((node, self.env, self.access, py.None()))?);
                    self.clear_result()?;
                }
            }
        }
        stack.pop().ok_or_else(malformed)
    }
}

#[pymethods]
impl Program {
    /// Evaluates the program against `env`, writing `access` as the Python VM does.
    fn run<'py>(&self, env: &Bound<'py, PyAny>, access: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
        let py = env.py();
        let s = SUPPORT
            .get(py)
            .ok_or_else(|| PyRuntimeError::new_err("native VM: vm_configure was not called"))?;
        Machine { py, s, env, access, lookups: None }.run(&self.code)
    }
}

/// Adds this experiment's functions to `m` and its name to `experiments`.
pub fn register(m: &Bound<'_, PyModule>, experiments: &mut Vec<&'static str>) -> PyResult<()> {
    m.add_class::<Program>()?;
    m.add_function(wrap_pyfunction!(vm_configure, m)?)?;
    m.add_function(wrap_pyfunction!(vm_compile, m)?)?;
    m.add("VM_OPCODES", PyDict::from_sequence(&PyList::new(m.py(), OPCODES)?.into_any())?)?;
    experiments.push("vm");
    Ok(())
}
