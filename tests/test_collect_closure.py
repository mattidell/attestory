"""Collect guards on the current core, on the real coordinator.

Runs go through ``live_coordinate_run``. An open source family blocks its
guarded rule ``SOURCE_SET_UNCLOSED``, and the bound line waits. Answering the
closure publishes the recorded amount.

The four scalar Form 1099-B basis and proceeds families are gone (a sale is one
transaction on ``f1099b.covered-st`` / ``covered-lt``). The nine interest sets
behind line 2b are guarded on their subtotal rules, so an unanswered closure
blocks line 2b. ``PACKAGE_V61`` / ``PACKAGE_V62`` / ``PACKAGE_V63`` and
``CORES`` name the current core; importers still use those names. Synthetic
``demo.*`` data only.
"""

from __future__ import annotations

import copy
import functools
import glob
import json
import re
from pathlib import Path
from typing import Any

import pytest

from packages.kernel.facts import fact_id_for
from tests import core_v1
from tests.test_form_1099_k_income import _handover, _run_finished, _values
from tests.test_form_1099_withholding import (
    CONTENT,
    YEAR,
    _add,
    _base,
    _close,
    _introduce,
    _retirements,
    _social_security,
    _social_security_withholding,
    _unemployment_withholding,
)
from tests.test_refund_or_amount_owed_track1 import _attested, _finish
from tests.test_withholding_closure import (
    _drop_repeat_genesis,
    _horizons,
    _strip_closure,
)

# Stage 2A squashed the core to v1; these names are kept for importers.
PACKAGE_V61 = core_v1.PACKAGE
RELEASE_V59 = core_v1.RELEASE
SURFACE_V61 = core_v1.SURFACE
PACKAGE_V62 = core_v1.PACKAGE
RELEASE_V60 = core_v1.RELEASE
SURFACE_V62 = core_v1.SURFACE
PACKAGE_V63 = core_v1.PACKAGE
RELEASE_V61 = core_v1.RELEASE
SURFACE_V63 = core_v1.SURFACE
P = "tax.us.2025."

_CURRENT = (core_v1.PACKAGE, core_v1.RELEASE, core_v1.RELEASE_VERSION, core_v1.SURFACE)
CORES = {"v1": _CURRENT, "v61": _CURRENT, "v62": _CURRENT, "v63": _CURRENT}


# --- running -------------------------------------------------------------------


def _run_on(acts: list[dict[str, object]], run_id: str, core: str, *, reconfirm: bool = True) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Runs ``acts`` on the current core. ``core`` selects ``CORES`` and is the current core for every name."""
    _package, _release, _rel_version, surface = CORES[core]
    finished = _finish(_drop_repeat_genesis(copy.deepcopy(acts)), note=run_id)
    finished = _handover(finished, surface=surface, reconfirm=reconfirm)
    return _run_finished(finished, run_id, surface)


class Result:
    def __init__(self, pubs: dict[str, Any], blocked: list[dict[str, Any]]) -> None:
        self.pubs, self.blocked = pubs, blocked
        self.values = _values(pubs)

    def has(self, line: str) -> bool:
        return P + line in self.pubs

    def value(self, line: str) -> float:
        return float(self.values[P + line])

    def unclosed(self) -> list[tuple[str, tuple[str, ...]]]:
        return sorted(
            (str(r["artifact_id"]).split("rule.")[-1], tuple(str(m) for m in r["missing"]))
            for r in self.blocked if r["code"] == "SOURCE_SET_UNCLOSED"
        )


# --- the committed package, as the P0 probe read it ----------------------------


@functools.lru_cache(maxsize=1)
def _package_index() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
    pkg = json.loads((PACKAGE_V61 if PACKAGE_V61.is_file() else core_v1.PACKAGE).read_text())
    idx: dict[tuple[str, str], dict[str, Any]] = {}
    for name in glob.glob(str(CONTENT / "*.json")):
        try:
            body = json.loads(Path(name).read_text())
        except ValueError:
            continue
        if isinstance(body, dict) and "id" in body and "version" in body:
            idx[(body["id"], body["version"])] = body
    members = [idx[(m["id"], m["version"])] for m in pkg["members"]]
    families = {m["id"]: m for m in members if str(m.get("schema", "")).startswith("source-family")}
    mappings: dict[str, dict[str, Any]] = {}
    for member in members:
        if not str(member.get("schema", "")).startswith("source-closure-mapping"):
            continue
        if isinstance(member.get("family"), dict):
            named = [member["family"]]
        else:
            named = [
                row["family"] for row in member.get("families") or ()
                if isinstance(row, dict) and isinstance(row.get("family"), dict)
            ]
        for family in named:
            mappings.setdefault(family["id"], member)
    fact_types: dict[str, Any] = {}
    bundles: dict[str, Any] = {}
    for m in pkg["members"]:
        if m["role"] == "fact-type-bundle":
            bundle = idx[(m["id"], m["version"])]
            for ft in bundle["fact_types"]:
                fact_types[ft["id"]] = ft
                bundles[ft["id"]] = bundle
    return families, mappings, fact_types, bundles


def _base_return() -> list[dict[str, object]]:
    acts = _base(wages=50000.0, w2_withheld=4500.0)
    _unemployment_withholding(acts, [])
    _social_security_withholding(acts, [])
    return acts


def _answer(acts: list[dict[str, object]], fact_type: str, value: object, finding_id: str) -> None:
    """Assert a return-level answer so completion does not copy the base return's answer."""
    fact_id = f"{fact_type}|tax-year={YEAR}"
    for act in acts:
        payload = act.get("payload")
        finding = payload.get("finding") if isinstance(payload, dict) else None
        if isinstance(finding, dict) and finding.get("fact_id") == fact_id:
            finding["value"] = value
            return
    _add(acts, "assertion", {"finding": _attested(finding_id, fact_id, value)})


def _adopt(acts: list[dict[str, object]], type_id: str) -> None:
    _, _, _, bundles = _package_index()
    adopted = {t["id"] for a in acts if a["kind"] == "bundle-adoption" for t in a["payload"]["bundle"]["fact_types"]}  # type: ignore[index]
    if type_id not in adopted and type_id in bundles:
        _add(acts, "bundle-adoption", {"bundle": bundles[type_id]})


def _add_member(acts: list[dict[str, object]], family: str, value: float, *, close: bool, tag: str,
                form: str | None = None) -> list[dict[str, object]]:
    """One member of ``family`` by member-transition; the family closure attested true at the
    resulting horizon when ``close``, otherwise left unanswered. ``form`` is the tag of an
    earlier member whose form this one is also on."""
    families, mappings, fact_types, _ = _package_index()
    fam, mapping = families[family], mappings[family]
    ftype = fact_types[fam["member_predicate"]["fact_type"]]
    out = _strip_closure(acts, mapping["closure_fact_type"]["id"])
    _adopt(out, ftype["id"])
    _adopt(out, mapping["closure_fact_type"]["id"])
    horizons = _horizons(out, family)
    if not horizons:
        genesis = f"demo.cc.{tag}.g0"
        _add(out, "horizon-genesis", {"family": {"id": family, "version": fam["version"]},
                                      "scope": {"tax-year": YEAR, "subject": "demo.primary"}, "horizon_id": genesis})
        horizons = [genesis]
    declared: list[tuple[str, str]] = []
    for key in ftype["identity_keys"]:
        if key["kind"] == "entity":
            eid = f"demo.cc.{form or tag}.{key['name']}"
            if form is None:
                _introduce(out, eid, key["entity_kind"])
            declared.append((key["name"], eid))
        else:
            declared.append((key["name"], key["values"][0]))
    new = f"demo.cc.{tag}.h1"
    _add(out, "member-transition", {
        "family": {"id": family, "version": fam["version"]},
        "scope": {"tax-year": YEAR, "subject": "demo.primary"},
        "member": {"action": "assert", "finding": _attested(f"demo.cc.{tag}.member", fact_id_for(ftype["id"], tuple(declared)), value)},
        "successor": {"id": new, "predecessor": horizons[-1]},
    })
    if close:
        _close(out, mapping["closure_fact_type"]["id"], new, f"demo.cc.{tag}.closure")
    return out


def _gap_return(family: str, *, close: bool) -> list[dict[str, object]]:
    """The withholding-closure base return plus one 1,000 member of ``family`` (10,000 for the
    1099-R line 4b family and 12,000 for the SSA-1099 benefits family)."""
    _, mappings, _, _ = _package_index()
    acts = _base_return()
    if family == P + "f1099r.ira-fully-taxable":
        acts = _strip_closure(_strip_closure(acts, mappings[family]["closure_fact_type"]["id"]),
                              mappings[P + "f1099r.box4"]["closure_fact_type"]["id"])
        _retirements(acts, [(10000.0, None)])
    elif family == P + "ssa1099.benefits":
        _social_security(acts, [12000.0], witness=None)
    else:
        out = _add_member(acts, family, 1000.0, close=close, tag=family.split(".")[-1])
        if family == P + "f1099div.2a":
            # The base return says there are no capital-gain distributions. A recorded
            # box 2a amount contradicts that, so the return answers yes.
            _answer(out, P + "capital-gain-distributions", "yes", "demo.cc.cg-dist")
        return out
    return acts if close else _strip_closure(acts, mappings[family]["closure_fact_type"]["id"])


def _run(acts: list[dict[str, object]], run_id: str, core: str, *, reconfirm: bool = True) -> Result:
    """A member refused for contradicting a base "none" declaration has that declaration
    removed and is rerun (both cores alike)."""
    for _ in range(5):
        try:
            return Result(*_run_on(acts, run_id, core, reconfirm=reconfirm))
        except Exception as exc:
            match = re.search(r"contradiction: (\S+) is currently", str(exc))
            if not match:
                raise
            acts = _strip_closure(acts, match.group(1))
    raise AssertionError("too many declaration removals")


@functools.lru_cache(maxsize=None)
def _case(family: str, answered: bool, core: str) -> Result:
    # Only the SSA-1099 benefits family's unanswered closure needs the harness's automatic
    # reconfirmation after the handover switched off.
    reconfirm = answered or family != P + "ssa1099.benefits"
    tag = family.replace(P, "").replace(".", "-")
    return _run(_gap_return(family, close=answered), f"demo.cc.{tag}.{'a' if answered else 'u'}.{core}", core, reconfirm=reconfirm)


@functools.lru_cache(maxsize=None)
def _base_result(core: str) -> Result:
    return _run(_base_return(), f"demo.cc.base.{core}", core)


# --- families the current core still guards with a scalar member ----------------

# family -> (rule that blocks while the closure is open, {bound line: recorded amount once closed})
GAPS: dict[str, tuple[str, dict[str, float]]] = {
    P + "f1099div.2a": ("f1099div-2a-subtotal", {"dividends.2a-subtotal": 1000.0}),
    P + "f1099r.ira-fully-taxable": ("f1099r-ira-fully-taxable-subtotal", {"ira.distributions.line4b": 10000.0}),
    P + "ssa1099.benefits": ("form1040-line6a", {"social-security.line6a": 12000.0}),
}


@pytest.mark.parametrize("family", sorted(GAPS))
def test_unclosed_family_blocks_and_the_lines_behind_wait(family: str) -> None:
    rule, lines = GAPS[family]
    result = _case(family, False, "v1")
    assert any(r == rule and family in missing for r, missing in result.unclosed()), result.unclosed()
    for line in lines:
        assert not result.has(line), (family, line)


# The synthetic 1099-DIV, 1099-R and SSA-1099 statements in _case record only
# the target income box and leave federal tax withheld unstated, so line 25b
# and its downstream payment lines stay blocked on those three cases.
_WITHHOLDING_DOWNSTREAM_BLOCKED = {
    ("rule.form1040-line25b", "DEPENDENCY_ABSENT"),
    ("rule.form1040-line25d", "DEPENDENCY_ABSENT"),
    ("rule.form1040-line33", "DEPENDENCY_ABSENT"),
    ("rule.form1040-line34", "DEPENDENCY_ABSENT"),
    ("rule.form1040-line35a", "DEPENDENCY_ABSENT"),
    ("rule.form1040-line36", "DEPENDENCY_ABSENT"),
    ("rule.form1040-line37", "DEPENDENCY_ABSENT"),
    ("rule.form1040-line38", "DEPENDENCY_ABSENT"),
    ("rule.payments.estimated-tax-expected", "DEPENDENCY_ABSENT"),
    ("rule.payments.estimated-tax-short", "DEPENDENCY_ABSENT"),
    ("rule.line38-scope.no-estimated-tax-penalty-resolved", "DEPENDENCY_ABSENT"),
}
_WITHHOLDING_UNSTATED_FAMILIES = {
    P + "f1099div.2a",
    P + "f1099r.ira-fully-taxable",
    P + "ssa1099.benefits",
}


def _unexpected_blocked(result: Result, family: str) -> set[tuple[str, str]]:
    allowed: set[tuple[str, str]] = set()
    if family in _WITHHOLDING_UNSTATED_FAMILIES:
        allowed |= _WITHHOLDING_DOWNSTREAM_BLOCKED
    return {
        (str(row["artifact_id"]).removeprefix(P), str(row["code"]))
        for row in result.blocked
    } - allowed


@pytest.mark.parametrize("family", sorted(GAPS))
def test_answering_the_closure_publishes_the_recorded_amount(family: str) -> None:
    _, lines = GAPS[family]
    result = _case(family, True, "v1")
    base = _base_result("v1")
    assert result.unclosed() == [], result.unclosed()
    assert _unexpected_blocked(result, family) == set(), _unexpected_blocked(result, family)
    for line, expected in lines.items():
        assert result.has(line), (family, line)
        assert result.value(line) == expected, (family, line, result.value(line))
        assert result.value(line) != float(base.values.get(P + line, 0)), (family, line)


# --- the nine interest sets: the subtotal guard blocks line 2b -------------------

# Amount a closed member adds to taxable interest. Importers still read this map.
# The subtotal rule is what ``SOURCE_SET_UNCLOSED`` names while the closure is open.
INTEREST_GAPS = {
    "f1099int.b1": 1000.0, "f1099int.b3": 1000.0, "f1099oid.b1": 1000.0, "non-form-interest": 1000.0,
    "form1065-k1.box5": 1000.0, "f1099int.b10": 1000.0, "f1099oid.b5": 1000.0,
    "scheduleb.adjustment.nominee": -1000.0, "scheduleb.adjustment.abp-adjustment": -1000.0,
}
INTEREST_RULES = {
    "f1099int.b1": "f1099int-b1-subtotal",
    "f1099int.b3": "f1099int-b3-subtotal",
    "f1099oid.b1": "f1099oid-subtotal",
    "non-form-interest": "non-form-interest-subtotal",
    "form1065-k1.box5": "form1065-k1-box5-subtotal",
    "f1099int.b10": "f1099int-b10-subtotal",
    "f1099oid.b5": "f1099oid-b5-subtotal",
    "scheduleb.adjustment.nominee": "scheduleb-adjustment.nominee-subtotal",
    "scheduleb.adjustment.abp-adjustment": "scheduleb-adjustment.abp-adjustment-subtotal",
}


@pytest.mark.parametrize("suffix", sorted(INTEREST_GAPS))
def test_unclosed_interest_set_blocks_line_2b(suffix: str) -> None:
    family = P + suffix
    result = _case(family, False, "v1")
    assert any(r == INTEREST_RULES[suffix] and family in missing for r, missing in result.unclosed()), result.unclosed()
    assert not result.has("interest.taxable-total"), suffix


@pytest.mark.parametrize("suffix", sorted(INTEREST_GAPS))
def test_answering_the_interest_closure_adds_the_amount_to_line_2b(suffix: str) -> None:
    result = _case(P + suffix, True, "v1")
    base = _base_result("v1")
    assert not any(P + suffix in missing for _, missing in result.unclosed()), suffix
    if float(base.values[P + "interest.taxable-total"]) + INTEREST_GAPS[suffix] < 0:
        # An adjustment larger than the interest is an overage: line 2b's guard publishes nothing.
        assert not result.has("interest.taxable-total"), suffix
        assert not any(str(r["artifact_id"]).endswith("rule.form1040-line2b") for r in result.blocked), suffix
        return
    assert result.has("interest.taxable-total"), suffix
    assert result.value("interest.taxable-total") == float(base.values[P + "interest.taxable-total"]) + INTEREST_GAPS[suffix], suffix


# --- a complete return ------------------------------------------------------------


def _complete_return() -> list[dict[str, object]]:
    """Interest, a capital-gain distribution, a 1099-R and an SSA-1099, every family closed.

    The scalar Form 1099-B basis and proceeds families are gone, so this return
    does not record a sale.
    """
    _, mappings, _, _ = _package_index()
    acts = _base_return()
    acts = _strip_closure(acts, mappings[P + "f1099r.ira-fully-taxable"]["closure_fact_type"]["id"])
    acts = _strip_closure(acts, mappings[P + "f1099r.box4"]["closure_fact_type"]["id"])
    _retirements(acts, [(10000.0, None)])
    _social_security(acts, [12000.0], witness=None)
    for suffix in ("f1099int.b1", "f1099div.2a"):
        acts = _add_member(acts, P + suffix, 1000.0, close=True, tag="cr" + suffix.replace(".", "-"))
    _answer(acts, P + "capital-gain-distributions", "yes", "demo.cc.complete.cg-dist")
    return acts


def test_complete_return_publishes_the_recorded_lines() -> None:
    result = _run(_complete_return(), "demo.cc.complete.v1", "v1")
    for line, expected in (
        ("interest.taxable-total", 1000.0),
        ("dividends.2a-subtotal", 1000.0),
        ("ira.distributions.line4b", 10000.0),
        ("social-security.line6a", 12000.0),
    ):
        assert result.has(line), (line, result.unclosed())
        assert result.value(line) == expected, (line, result.value(line))
