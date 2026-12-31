"""Run mortgage cases on the validated mortgage slice of the core package.

The slice keeps the mortgage borrowing, Form 1098, and Schedule A
mortgage-interest members the calculation tests read, including line 12e, the
Schedule A attachment, and the parameters those members pin. ``slice_from_validation``
then adds the compiled producers those members require. The sealed core
package stays the adoption pin. The named cuts share the fixed validation
in this process. Tests that rewrite rules must build their own slice from
their modified validation.

``return`` also keeps Form 1040 lines 13a through 16, which the Schedule A
tie-out reads. ``student-loan`` adds the Form 1098-E and student-loan members
beside that return. Callers pass the name; the default stays the mortgage cut.
"""

from __future__ import annotations

import copy
import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Sequence

from packages.derivation.loader import DerivationSchemas
from packages.derivation.production_executor import _record_safe_result
from tests import core_v1
from tests.helpers.rule_slice import RuleSlice, SliceRun, run_slice, slice_from_validation

SUBJECT_ID = "demo.user.filer-1"

# Members a mortgage calculation reads besides the rules the closure pulls.
_EXPLICIT_IDS = frozenset({
    "tax.us.2025.f1098",
    "tax.us.2025.f1098.mortgage-interest-limit",
    "tax.us.2025.form1040.line-12e",
    "tax.us.2025.citation.form1040.line-12e",
    "tax.us.2025.workspace-posture.vocabulary",
    # Read for each Form W-2 by the dependent care benefits in line 1e, so no rule requires it.
    "tax.us.2025.rule.w2.box10-in-wages",
    # Read only when tax on a Form W-2 could matter, so no rule requires it.
    "tax.us.2025.rule.w2-box17-total",
    # Read only when something is itemized, for the foreign tax on the forms.
    "tax.us.2025.rule.direct-ftc.declined",
    "tax.us.2025.rule.direct-ftc-scope.some-refunded",
    "tax.us.2025.rule.foreign-tax.on-forms",
    # Read for line 12e, because excluded income takes part of the deduction with it.
    "tax.us.2025.rule.deductions.no-income-excluded",
    "tax.us.2025.rule.ctc.no-puerto-rico-or-4563-exclusion-effective",
    "tax.us.2025.rule.ctc.puerto-rico-income-excluded",
    "tax.us.2025.rule.ctc.form-4563-filed",
    "tax.us.2025.parameter.posture-on",
})

_CACHE: dict[str, RuleSlice] = {}
_VALIDATED: tuple[dict[str, Any], Any] | None = None


def _validated() -> tuple[dict[str, Any], Any]:
    global _VALIDATED
    if _VALIDATED is None:
        package = core_v1.package()
        validation = core_v1.validation()
        _VALIDATED = (package, validation)
    return _VALIDATED


def _topic(text: str) -> bool:
    """Mortgage borrowing, Form 1098, and Schedule A mortgage interest.

    Student-loan Form 1098-E ids contain ``f1098e`` and stay out.
    """
    if "f1098e" in text:
        return False
    if "f1098" in text or "mortgage" in text:
        return True
    if text in {"tax.us.2025.schedule-a.line8a", "tax.us.2025.schedule-a.total"}:
        return True
    # Schedule A reads its own lines only when itemizing could matter, so they aren't required.
    if ".rule.schedule-a." in text:
        return True
    # Line 12e reads the age boxes, which a rule now settles from a birth date or an answer.
    if text.endswith(("-over-65", "-over-65-effective")) and ".rule." in text:
        return True
    if "schedule-a-total" in text or "could-exceed-standard" in text or text.endswith("form1040-line12e"):
        return True
    return text.endswith("attachment.schedule-a")


def _parameter_pins(node: Any) -> set[tuple[str, str]]:
    """Versioned parameter pins a compiled member reads, including structural defaults."""
    found: set[tuple[str, str]] = set()
    if isinstance(node, dict):
        if node.get("role") == "parameter" and isinstance(node.get("id"), str) and isinstance(node.get("version"), str):
            found.add((node["id"], node["version"]))
        for key in ("parameter", "threshold_parameter"):
            parameter = node.get(key)
            if isinstance(parameter, dict) and isinstance(parameter.get("id"), str) and isinstance(parameter.get("version"), str):
                found.add((str(parameter["id"]), str(parameter["version"])))
        for value in node.values():
            found.update(_parameter_pins(value))
    elif isinstance(node, list):
        for value in node:
            found.update(_parameter_pins(value))
    return found


def _unversioned_parameter_ids(node: Any) -> set[str]:
    """``op: parameter`` names an id. The package holds that id's one declaration."""
    found: set[str] = set()
    if isinstance(node, dict):
        if node.get("op") == "parameter" and isinstance(node.get("parameter_id"), str):
            found.add(node["parameter_id"])
        table_id = node.get("table_id")
        if isinstance(table_id, str):
            found.add(table_id)
        for value in node.values():
            found.update(_unversioned_parameter_ids(value))
    elif isinstance(node, list):
        for value in node:
            found.update(_unversioned_parameter_ids(value))
    return found


def _mapping_family_ids(member: dict[str, Any]) -> set[str]:
    """Families one closure mapping admits, including a grouped mapping."""
    found: set[str] = set()
    family = member.get("family")
    if isinstance(family, dict) and isinstance(family.get("id"), str):
        found.add(family["id"])
    rows = member.get("families")
    if isinstance(rows, list):
        for row in rows:
            if not isinstance(row, dict):
                continue
            listed = row.get("family")
            if isinstance(listed, dict) and isinstance(listed.get("id"), str):
                found.add(listed["id"])
    return found


def _named_families(node: Any) -> set[str]:
    """Source families a member closes or itemizes. Scope labels are not families."""
    found: set[str] = set()
    if isinstance(node, dict):
        source_set = node.get("source_set")
        if isinstance(source_set, str):
            found.add(source_set)
        source_family = node.get("source_family")
        if isinstance(source_family, dict) and isinstance(source_family.get("id"), str):
            found.add(str(source_family["id"]))
        for value in node.values():
            found.update(_named_families(value))
    elif isinstance(node, list):
        for value in node:
            found.update(_named_families(value))
    return found


def _citation_pins(node: Any) -> set[tuple[str, str]]:
    found: set[tuple[str, str]] = set()
    if isinstance(node, dict):
        if node.get("role") == "citation" and isinstance(node.get("id"), str) and isinstance(node.get("version"), str):
            found.add((node["id"], node["version"]))
        citation = node.get("citation")
        if isinstance(citation, dict) and isinstance(citation.get("id"), str) and isinstance(citation.get("version"), str):
            found.add((str(citation["id"]), str(citation["version"])))
        for value in node.values():
            found.update(_citation_pins(value))
    elif isinstance(node, list):
        for value in node:
            found.update(_citation_pins(value))
    return found


def _ref_names(node: Any, found: set[str]) -> None:
    """Symbol names a rule's value reads. ``requires`` does not list all of them."""
    if isinstance(node, dict):
        if node.get("op") == "ref" and isinstance(node.get("name"), str):
            found.add(node["name"])
        for value in node.values():
            _ref_names(value, found)
    elif isinstance(node, list):
        for value in node:
            _ref_names(value, found)


def _subtotal_symbols(member: dict[str, Any]) -> set[str]:
    requirement = member.get("requirement")
    if not isinstance(requirement, dict):
        return set()
    subtotals = requirement.get("subtotals")
    if not isinstance(subtotals, list):
        return set()
    return {symbol for symbol in subtotals if isinstance(symbol, str)}


def _closed_indexes(resolved: Sequence[dict[str, Any]], keep: set[tuple[str, str]]) -> set[int]:
    """The producer walk ``slice_from_validation`` applies to ``keep``.

    Parameter declarations do not publish a required symbol, so that walk
    never pulls them. The seed has to name the parameters the closed members
    read, including optional defaults on fact types, or a binding stays absent.
    """
    producers: dict[str, list[int]] = {}
    by_id: dict[str, list[int]] = {}
    pin_at: dict[tuple[str, str], int] = {}
    for index, member in enumerate(resolved):
        symbol = member.get("publishes")
        if isinstance(symbol, str):
            producers.setdefault(symbol, []).append(index)
        by_id.setdefault(str(member.get("id")), []).append(index)
        pin_at[(str(member.get("id")), str(member.get("version")))] = index
    chosen = {pin_at[pin] for pin in keep if pin in pin_at}
    pending = list(chosen)
    while pending:
        member = resolved[pending.pop()]
        wanted = [
            index
            for key in ("requires", "validation_requires")
            for name in member.get(key) or []
            if isinstance(name, str)
            for index in producers.get(name, [])
        ]
        member_id = str(member.get("id"))
        if member_id.endswith(".member-validation.synthesized"):
            wanted.extend(by_id.get(member_id[:-len(".member-validation.synthesized")], []))
        for index in wanted:
            if index not in chosen:
                chosen.add(index)
                pending.append(index)
    return chosen


def _return_line(text: str) -> bool:
    """Form 1040 lines the Schedule A tie-out publishes through."""
    return any(token in text for token in (
        "form1040-line13a", "form1040-line13b", "form1040-line14",
        "form1040-line15", "form1040-line16", "form1040-standard-deduction",
    ))


def _student_loan(text: str) -> bool:
    return "f1098e" in text or "sli" in text or "student-loan" in text


def _matches(name: str, text: str) -> bool:
    if name not in {"mortgage", "return", "student-loan"}:
        raise AssertionError(f"unknown mortgage slice {name}")
    if name != "mortgage" and _return_line(text):
        return True
    if name == "student-loan" and _student_loan(text):
        return True
    return _topic(text)


def _keep_pins(resolved: Sequence[dict[str, Any]], *, name: str) -> set[tuple[str, str]]:
    """Seed members for one named slice. The cut adds their producers."""
    chosen: set[tuple[str, str]] = set()
    for member in resolved:
        mid = str(member.get("id", ""))
        schema = member.get("schema")
        publishes = member.get("publishes")
        published = publishes if isinstance(publishes, str) else ""
        pin = (mid, str(member.get("version")))
        if schema in {"rule-artifact.v1", "attachment-rule.v1"} and (
            _matches(name, mid) or _matches(name, published)
        ):
            chosen.add(pin)
            continue
        if mid in _EXPLICIT_IDS or (name != "mortgage" and _return_line(mid)):
            chosen.add(pin)
            continue
        if schema == "source-closure-mapping.v1" and _matches(name, mid):
            chosen.add(pin)
            continue
        if schema == "bundle.v1" and _bundle_is_topic(member, name):
            chosen.add(pin)
    # The producer walk does not pull parameters, families, closure mappings,
    # citations, or attachment subtotal rules. Those are what the closed
    # members read. Repeat so a newly kept producer can name more of them.
    publishers: dict[str, set[tuple[str, str]]] = {}
    for member in resolved:
        symbol = member.get("publishes")
        if isinstance(symbol, str):
            publishers.setdefault(symbol, set()).add(
                (str(member.get("id")), str(member.get("version"))),
            )
    ref_names: set[str] = set()
    while True:
        extra: set[tuple[str, str]] = set()
        unversioned: set[str] = set()
        families: set[str] = set()
        subtotals: set[str] = set()
        citations: set[tuple[str, str]] = set()
        published_symbols: set[str] = set()
        for index in _closed_indexes(resolved, chosen):
            member = resolved[index]
            extra.update(_parameter_pins(member))
            unversioned.update(_unversioned_parameter_ids(member))
            families.update(_named_families(member))
            subtotals.update(_subtotal_symbols(member))
            citations.update(_citation_pins(member))
            symbol = member.get("publishes")
            if isinstance(symbol, str):
                published_symbols.add(symbol)
        bound_facts: set[str] = set()
        if name != "mortgage":
            # Form 1040 lines name inputs in the value tree, not in requires.
            # The mortgage cut does not read those lines, so it skips this.
            for index in _closed_indexes(resolved, chosen):
                _ref_names(resolved[index], ref_names)
            for symbol in ref_names:
                extra.update(publishers.get(symbol, ()))
            bound_facts = _bound_fact_ids(published_symbols | ref_names)
        for member in resolved:
            pin = (str(member.get("id")), str(member.get("version")))
            schema = member.get("schema")
            if schema == "parameter-declaration.v1" and pin[0] in unversioned:
                extra.add(pin)
            elif schema == "source-family.v1" and member.get("id") in families:
                extra.add(pin)
            elif schema == "source-closure-mapping.v1" and _mapping_family_ids(member) & families:
                extra.add(pin)
            elif schema == "citation.v1" and pin in citations:
                extra.add(pin)
            elif member.get("publishes") in subtotals:
                extra.add(pin)
            elif (
                name != "mortgage"
                and schema == "form-field.v1"
                and member.get("binds_symbol") in published_symbols
            ):
                extra.add(pin)
            elif (
                name != "mortgage"
                and schema == "bundle.v1"
                and _bundle_fact_ids(member) & bound_facts
            ):
                extra.add(pin)
        compiled = {
            (str(member.get("id")), str(member.get("version")))
            for member in resolved
        }
        added = (extra & compiled) - chosen
        if not added:
            return chosen
        chosen.update(added)


def _bundle_fact_ids(member: dict[str, Any]) -> set[str]:
    facts = member.get("fact_types")
    if not isinstance(facts, list):
        return set()
    return {str(fact["id"]) for fact in facts if isinstance(fact, dict) and isinstance(fact.get("id"), str)}


def _bound_fact_ids(symbols: set[str]) -> set[str]:
    """Fact types an input binding assigns to a symbol the cut already reads."""
    package, _validation = _validated()
    found: set[str] = set()
    for binding in package.get("input_bindings") or []:
        if binding.get("symbol") not in symbols:
            continue
        fact_type = binding.get("fact_type")
        if isinstance(fact_type, dict) and isinstance(fact_type.get("id"), str):
            found.add(fact_type["id"])
    return found


def _bundle_is_topic(member: dict[str, Any], name: str = "mortgage") -> bool:
    facts = member.get("fact_types")
    if not isinstance(facts, list):
        return False
    for fact in facts:
        if isinstance(fact, dict) and _matches(name, str(fact.get("id", ""))):
            return True
    return False


def mortgage_slice(name: str = "mortgage") -> RuleSlice:
    """Compile each named cut of the fixed core package once per worker."""
    if name not in _CACHE:
        package, validation = _validated()
        keep = _keep_pins(validation.resolved_members, name=name)

        def _kept(member: dict[str, Any]) -> bool:
            return (str(member.get("id")), str(member.get("version"))) in keep

        _CACHE[name] = slice_from_validation(package, validation, keep=_kept)
    return _CACHE[name]


def run_mortgage_slice(
    acts: Sequence[dict[str, Any]], run_id: str, *, name: str = "mortgage",
) -> SliceRun:
    return run_slice(mortgage_slice(name), tuple(acts), run_id, subject_id=SUBJECT_ID)


def run_mortgage_case(
    acts: Sequence[dict[str, Any]], run_id: str, *, name: str = "mortgage",
    directory: Path | None = None, output_name: str = "out.json",
    records_dir: Path | None = None, workspace_revision: int | None = None,
) -> SimpleNamespace:
    """Run ``acts`` on the named slice and return the report, model, and publications.

    When ``directory`` is set, the report and presentation are written there.
    When ``records_dir`` is set, a started record and a completed record are
    written so a saved presentation can associate at ``workspace_revision``.
    """
    from packages.derivation.loader import DerivationSchemas
    from packages.derivation.records import RecordStream, closing_record, start_run
    from tests.helpers.view_model import build_view_model

    result = run_mortgage_slice(list(acts), run_id, name=name)
    model = build_view_model(result)
    authorization = result.authorization
    if authorization is None:
        raise AssertionError("mortgage slice run did not resolve authorization")
    revision = len(acts) if workspace_revision is None else workspace_revision
    # The production normalizer mutates rows. Preserve the raw slice for callers.
    dispositions = _record_safe_result(
        replace(result.forward, dispositions=copy.deepcopy(result.forward.dispositions))
    ).dispositions
    report = {
        "run_id": result.forward.run_id,
        "stop_reason": result.forward.stop_reason,
        "dispositions": dispositions,
        "current": authorization.admitted,
        "authorization_status": authorization.status,
        "authorization_grant_id": authorization.grant_id,
    }
    output_path = None
    presentation_path = None
    if directory is not None:
        directory.mkdir(parents=True, exist_ok=True)
        output_path = directory / output_name
        presentation_path = directory / f"{Path(output_name).stem}.presentation.json"
        output_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        presentation_path.write_text(json.dumps(model, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if records_dir is not None:
        package = result.slice.package
        adoption = {"role": "adoption", "id": package["id"], "version": package["version"]}
        published = [
            {"symbol": pub.finding["symbol"], "finding_id": pub.finding["id"],
             "act_id": pub.act.get("act_id", pub.finding["id"])}
            for pub in result.forward.publications
        ]
        stream = RecordStream(records_dir, DerivationSchemas())
        start_run(
            stream, record_id=f"{run_id}.started", run_id=run_id,
            workspace_revision=revision, governance_pins=[], adoption_pin=adoption,
            adopted_packages={str(package["id"])},
        )
        stream.append(closing_record(
            record_id=f"{run_id}.completed", run_id=run_id, phase="completed",
            workspace_revision=revision, governance_pins=[], adoption_pin=adoption,
            stop_reason=str(result.forward.stop_reason), published=published,
            blocked=list(result.forward.blocked),
            dispositions=dispositions,
        ))
    return SimpleNamespace(
        refusal=None, output_path=output_path, presentation_path=presentation_path,
        publications=tuple(result.forward.publications), report=report, model=model,
        slice_run=result,
    )
