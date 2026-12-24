"""Source completeness closes families nobody has answered for (rule slice, both runners)."""

from __future__ import annotations

import json
from functools import cache
from types import SimpleNamespace
from typing import Any

import pytest

from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import validate_package
from packages.derivation.runner_parts.layered import _uses_assumption
from packages.derivation.runner_parts.publication import make_finding
from packages.derivation.source_authority import (
    SOURCE_COMPLETENESS_POSTURE,
    ClosureAdmission,
    mapping_family_rows,
)
from packages.derivation.validation.passes_layered import posture_scopes
from packages.kernel.facts import fact_id_for
from tests import core_v1
from tests import test_collect_closure as cc
from tests.helpers.return_act_builders import _add, _attested, _introduce
from tests.helpers.rule_slice import RuleSlice, SliceRun, run_slice, slice_from_validation
from tools.package_successor import load_corpus

INT = "tax.us.2025.f1099int.b1"
INT_RULE = "tax.us.2025.rule.f1099int-b1-subtotal"
GROUPED = "tax.us.2025.f1099b.noncovered-st"
GROUPED_RULE = "tax.us.2025.rule.f1099b-noncovered-st-proceeds-subtotal"
COVERED = "tax.us.2025.f1099b.covered-st"
COVERED_RULE = "tax.us.2025.rule.closure-check.f1099b-covered-st"
SCOPE = {"tax-year": "2025", "subject": "demo.primary"}
SALE = {"proceeds": 900, "basis": 400, "basis_reported_to_irs": "no", "long_term": "no", "wash_disallowed": 0}
COVERED_SALE = {
    "proceeds": 900, "basis": 400, "basis_reported_to_irs": "yes", "long_term": "no", "covered_security": "yes",
    **{name: "no" for name in (
        "box_1f_market_discount", "box_1g_wash_sale_adjustment", "ordinary_indicated", "qof_indicated",
        "taxpayer_side_adjustment", "collectibles_or_special_rate",
    )},
}


@cache
def _slice() -> RuleSlice:
    package = core_v1.package()
    corpus, _ = load_corpus(core_v1.CONTENT)
    validation = validate_package(package, corpus, DerivationSchemas())
    return slice_from_validation(
        package, validation,
        keep=lambda member: member["id"] in (INT_RULE, GROUPED_RULE, COVERED_RULE)
        or member["schema"] not in {"form-field.v1", "rule-artifact.v1", "attachment-rule.v1"},
    )


class Workspace:
    """Synthetic acts for one family at a time."""

    def __init__(self) -> None:
        self.acts: list[dict[str, object]] = []
        self.heads: dict[str, str] = {}
        cc._adopt(self.acts, "tax.us.2025.filing-status")
        _add(self.acts, "bundle-adoption", {
            "bundle": json.loads((core_v1.CONTENT / "workspace-posture.bundle.json").read_bytes()),
        })

    def posture(self, default: str, **overrides: str) -> "Workspace":
        names = {"int_b1": INT, "grouped": GROUPED}
        value = {"default": default, "overrides": sorted(
            ({"scope": names[name], "value": setting} for name, setting in overrides.items()),
            key=lambda row: row["scope"],
        )}
        fact_id = fact_id_for(SOURCE_COMPLETENESS_POSTURE, (("tax-year", "2025"),))
        _add(self.acts, "assertion", {"finding": _attested(f"demo.posture.{len(self.acts)}", fact_id, value)})
        return self

    def genesis(self, family: str) -> "Workspace":
        families = cc._package_index()[0]
        head = f"demo.pc.{family}.g0"
        _add(self.acts, "horizon-genesis", {
            "family": {"id": family, "version": families[family]["version"]}, "scope": SCOPE, "horizon_id": head,
        })
        self.heads[family] = head
        return self

    def member(self, family: str, value: object, tag: str = "a") -> "Workspace":
        families, mappings, fact_types, _ = cc._package_index()
        fact_type = fact_types[families[family]["member_predicate"]["fact_type"]]
        cc._adopt(self.acts, fact_type["id"])
        if family not in self.heads:
            self.genesis(family)
        keys = []
        for key in fact_type["identity_keys"]:
            if key["kind"] == "entity":
                entity = f"demo.pc.{tag}.{key['name']}"
                _introduce(self.acts, entity, key["entity_kind"])
                keys.append((key["name"], entity))
            else:
                keys.append((key["name"], key["values"][0]))
        head = f"demo.pc.{family}.{tag}"
        _add(self.acts, "member-transition", {
            "family": {"id": family, "version": families[family]["version"]}, "scope": SCOPE,
            "member": {"action": "assert", "finding": _attested(
                f"demo.pc.{tag}.member", fact_id_for(fact_type["id"], tuple(keys)), value)},
            "successor": {"id": head, "predecessor": self.heads[family]},
        })
        self.heads[family] = head
        return self

    def answer(self, family: str, value: object) -> "Workspace":
        mapping = cc._package_index()[1][family]
        closure = mapping["closure_fact_type"]["id"]
        cc._adopt(self.acts, closure)
        keys: tuple[tuple[str, str], ...] = (("tax-year", "2025"),)
        if "families" not in mapping:
            keys = ((mapping["closure_horizon_key"], self.heads[family]),) + keys
        else:
            keys = (("subject", "demo.primary"),) + keys
        fact_types = cc._package_index()[2]
        keys = tuple(
            (key["name"], dict(keys).get(key["name"], key.get("values", ["demo.primary"])[0]))
            for key in fact_types[closure]["identity_keys"]
        )
        _add(self.acts, "assertion", {"finding": _attested(
            f"demo.pc.answer.{len(self.acts)}", fact_id_for(closure, keys), value)})
        return self

    def run(self) -> SliceRun:
        return run_slice(_slice(), tuple(self.acts), "demo.run.posture-closure")


def _finding(result: SliceRun, rule_id: str) -> dict[str, Any] | None:
    ids = {row.get("finding_id") for row in result.forward.dispositions
           if row["artifact_id"] == rule_id and row["disposition"] == "published"}
    return next((p.finding for p in result.forward.publications if p.finding["id"] in ids), None)


def _basis(finding: dict[str, Any] | None) -> list[tuple[str, str | None]]:
    assert finding is not None
    return [(row["family"], row.get("horizon_id"))
            for row in finding.get("resolution", {}).get("closure_basis", [])]


def _blocked(result: SliceRun, rule_id: str) -> str:
    assert _finding(result, rule_id) is None
    return str(next(row["code"] for row in result.forward.dispositions if row["artifact_id"] == rule_id))


def test_scope_enum_is_every_mapped_family_but_the_rosters() -> None:
    mappings = [m for m in _slice().members if m["schema"] == "source-closure-mapping.v1"]
    mapped = {row["family"]["id"] for mapping in mappings for row in mapping_family_rows(mapping)}
    posture = cc._package_index()[2][SOURCE_COMPLETENESS_POSTURE]
    assert set(posture_scopes(posture) or ()) == {f for f in mapped if not f.endswith("-roster")}


def test_with_the_posture_off_an_empty_family_still_blocks() -> None:
    assert _blocked(Workspace().posture("off").run(), INT_RULE) == "SOURCE_SET_UNCLOSED"


def test_a_posture_the_person_never_set_assumes_and_says_so() -> None:
    result = Workspace().genesis(INT).run()
    finding = _finding(result, INT_RULE)
    assert finding is not None and finding["value"] == "0"
    assert _basis(finding) == [(INT, f"demo.pc.{INT}.g0")]
    default = next(p.finding for p in result.forward.publications if p.finding["symbol"] == SOURCE_COMPLETENESS_POSTURE)
    assert default["resolved_input"] == {"fact_id": SOURCE_COMPLETENESS_POSTURE, "origin": "declared_default"}
    assert {"role": "input", "id": default["id"], "version": "v1", "origin": "declared_default"} in finding["pins"]


@pytest.mark.parametrize("value,published", [(True, True), (False, False)])
def test_an_explicit_answer_beats_a_posture_the_person_never_set(value: bool, published: bool) -> None:
    result = Workspace().genesis(INT).answer(INT, value).run()
    if published:
        assert _basis(_finding(result, INT_RULE)) == []
    else:
        assert _blocked(result, INT_RULE) == "SOURCE_SET_UNCLOSED"


def test_an_empty_family_with_no_horizon_publishes_zero_and_records_the_basis() -> None:
    finding = _finding(Workspace().posture("on").run(), INT_RULE)
    assert finding is not None and finding["value"] == "0"
    assert _basis(finding) == [(INT, None)]
    assert any(pin["id"].startswith("demo.posture.") for pin in finding["pins"])


def test_an_empty_family_records_the_horizon_it_saw() -> None:
    finding = _finding(Workspace().genesis(INT).posture("on").run(), INT_RULE)
    assert _basis(finding) == [(INT, f"demo.pc.{INT}.g0")]


def test_a_family_with_a_member_is_complete_without_a_closure_answer() -> None:
    finding = _finding(Workspace().member(INT, 250).posture("on").run(), INT_RULE)
    assert finding is not None and finding["value"] == "250"
    assert _basis(finding) == [(INT, f"demo.pc.{INT}.a")]


@pytest.mark.parametrize("value,published", [(True, True), (False, False)])
def test_an_explicit_answer_keeps_its_own_meaning(value: bool, published: bool) -> None:
    result = Workspace().genesis(INT).answer(INT, value).posture("on").run()
    if published:
        assert _basis(_finding(result, INT_RULE)) == []
    else:
        assert _blocked(result, INT_RULE) == "SOURCE_SET_UNCLOSED"


def test_an_answer_on_a_superseded_horizon_is_no_answer() -> None:
    workspace = Workspace().genesis(INT).answer(INT, False).member(INT, 250).posture("on")
    assert _basis(_finding(workspace.run(), INT_RULE)) == [(INT, f"demo.pc.{INT}.a")]


def test_a_grouped_answer_is_never_overridden() -> None:
    unanswered = Workspace().genesis(GROUPED).posture("on")
    assert _basis(_finding(unanswered.run(), GROUPED_RULE)) == [(GROUPED, f"demo.pc.{GROUPED}.g0")]
    said_no = Workspace().genesis(GROUPED).answer(GROUPED, "no").posture("on")
    assert _basis(_finding(said_no.run(), GROUPED_RULE)) == []
    # "no" admits only an empty family, and the posture does not repair that.
    contradicted = Workspace().member(GROUPED, SALE).answer(GROUPED, "no").posture("on")
    assert _finding(contradicted.run(), GROUPED_RULE) is None
    # "yes" goes stale on a later member; it is still the person's answer.
    stale = Workspace().genesis(GROUPED).answer(GROUPED, "yes").member(GROUPED, SALE).posture("on")
    assert _finding(stale.run(), GROUPED_RULE) is None


def test_overrides_decide_per_family() -> None:
    assert _blocked(Workspace().posture("on", int_b1="off").run(), INT_RULE) == "SOURCE_SET_UNCLOSED"
    only = Workspace().posture("off", int_b1="on").run()
    assert _basis(_finding(only, INT_RULE)) == [(INT, None)]
    assert _finding(only, GROUPED_RULE) is None


def test_a_refused_covered_sale_is_still_refused() -> None:
    reported = Workspace().member(COVERED, COVERED_SALE).posture("on").run()
    assert _basis(_finding(reported, COVERED_RULE)) == [(COVERED, f"demo.pc.{COVERED}.a")]
    unreported = dict(COVERED_SALE, basis_reported_to_irs="no")
    result = Workspace().member(COVERED, unreported).posture("on").run()
    assert _finding(result, COVERED_RULE) is None


def test_a_layered_result_that_read_a_closure_keeps_the_basis() -> None:
    admission = ClosureAdmission(
        family_id=INT, mapping_id="demo.mapping", mapping_version="v1", declaration_id=INT,
        declaration_version="v1", horizon_id=None, closure_finding_id="demo.posture",
        closure_fact_type="demo.closure",
    )
    state: Any = SimpleNamespace(posture_admissions={INT: admission}, schemas=DerivationSchemas())
    pins = [
        {"role": "input", "id": "demo.posture", "version": "v1", "origin": "assertion"},
        {"role": "package", "id": INT, "version": "v1"},
    ]
    layered = {"node": "demo.node", "level": "shortcut",
               "items": [{"source": "demo.node", "provenance": "said", "finding_id": "demo.answer"}]}
    finding = make_finding(state, "demo.symbol", "yes", pins, layered)
    assert finding["resolution"]["node"] == "demo.node"
    assert _basis(finding) == [(INT, None)]


def test_only_an_empty_family_makes_its_result_assumed_evidence() -> None:
    def assumed(empty: frozenset[str]) -> bool:
        run: Any = SimpleNamespace(
            publications=[SimpleNamespace(finding={
                "id": "demo.finding", "symbol": "demo.count", "pins": [],
                "resolution": {"closure_basis": [{"family": INT}]},
            })],
            checked_publications=0, assumed_findings=set(), assumed_closures=empty,
            disagreed_default_symbols={}, disagreed_default_findings=set(),
            disagreed_default_posture=None, ctx=SimpleNamespace(unbound_inputs=frozenset()),
        )
        return _uses_assumption(run, "demo.finding")

    assert assumed(frozenset({INT}))
    assert not assumed(frozenset())
