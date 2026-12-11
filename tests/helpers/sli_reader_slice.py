"""Run an experimental reader on the compiled rules and fact types it pins.

The slice is cut from a validated sealed package: the disposable ``demo.*``
citizens plus the fact-type bundles those rules subject or join, closed over
every compiled producer they require. The sealed package stays the adoption
pin, because it is the package that was validated. Whole-package rules the
readers do not require (for example the covered wash-sale member-validation
producers) do not run here; the coordinator witnesses in
``tests/test_sli_track10_saved_account_witness.py`` and
``tests/test_sli_track11_declaration_witness.py`` run them.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Sequence

from packages.derivation.package_validation import PackageValidation
from tests.helpers.rule_slice import RuleSlice, SliceRun, run_slice, slice_from_validation

_CACHE: dict[str, RuleSlice] = {}


def _reader_keep(resolved: Sequence[dict[str, Any]]) -> set[tuple[str, str]]:
    """Disposable citizens, plus production bundles their subjects join."""
    demo = [member for member in resolved if str(member.get("id", "")).startswith("demo.")]
    needed: set[str] = set()
    for member in demo:
        for field in ("subject", "joined"):
            pin = member.get(field)
            if isinstance(pin, dict) and isinstance(pin.get("id"), str):
                needed.add(pin["id"])
    chosen = {(str(member["id"]), str(member["version"])) for member in demo}
    for member in resolved:
        schema = member.get("schema")
        if schema == "bundle.v1":
            facts = member.get("fact_types")
            ids = {fact.get("id") for fact in facts if isinstance(fact, dict)} if isinstance(facts, list) else set()
            if ids & needed:
                chosen.add((str(member["id"]), str(member["version"])))
        elif schema == "fact-type.v1" and member.get("id") in needed:
            chosen.add((str(member["id"]), str(member["version"])))
    return chosen


def reader_slice(package: dict[str, Any], validation: PackageValidation) -> RuleSlice:
    """One compiled slice per package checksum and compiled-member bytes.

    A test can rewrite a rule without changing the package document. The
    checksum alone would reuse the slice from before that rewrite, so the key
    also covers every compiled member the slice keeps.
    """
    keep = _reader_keep(validation.resolved_members)
    digest = hashlib.sha256()
    for member in validation.resolved_members:
        if (str(member.get("id")), str(member.get("version"))) in keep:
            digest.update(json.dumps(member, sort_keys=True, separators=(",", ":")).encode())
    key = str(package.get("package_checksum")) + ":" + digest.hexdigest()
    cached = _CACHE.get(key)
    if cached is None:
        cached = slice_from_validation(
            package, validation,
            keep=lambda member: (str(member.get("id")), str(member.get("version"))) in keep,
        )
        _CACHE[key] = cached
    return cached


def run_reader(
    package: dict[str, Any],
    validation: PackageValidation,
    acts: Sequence[dict[str, Any]],
    run_id: str,
    *,
    subject_id: str,
    check_parity: bool = True,
) -> SliceRun:
    """Run both runners over the reader slice. Statement claims are not in play.

    ``check_parity`` stays on for a declaration whose runners agree. A consumer
    that is ordered ahead of its producer is allowed to disagree; that case
    compares the snapshots itself.
    """
    return run_slice(
        reader_slice(package, validation), tuple(acts), run_id,
        subject_id=subject_id, statement_claims=False, check_parity=check_parity,
    )
