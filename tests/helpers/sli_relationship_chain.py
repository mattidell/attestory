"""Shared builders for the experimental relationship chain (Tracks 10 to 13).

Track 10 seals three disposable reader rules over synthetic schooling,
financing and statement-membership claims. Track 11 rewrites the membership
declaration, Track 12 adds an account read, and Track 13 records explicit
claims against the same chain. Every in-memory rewrite is admitted again with
``validate_package`` and carries that validation forward, so a reader slice
only ever runs compiled members.

All identities are synthetic ``demo.*``.
"""

from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import dataclass
from functools import cache
from typing import Any, Callable, Sequence, cast

from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import (
    PackageValidation,
    package_instance_checksum,
    validate_package,
)
from packages.kernel.contribution import apply_contribution_batch
from packages.kernel.currency import compute_currency
from packages.kernel.facts import fact_id_for, facts_of
from packages.kernel.findings import project
from tests.helpers.sli_reader_surface import (
    ROOT,
    PreparedCase,
    account_fact_type,
    prototype_relationship_acts,
    snapshot,
    track6b_generator,
)
from tests.helpers.sli_saved_reader import capture_run
from tests.support import act, demo_entity, demo_evidence

SCHOOL = "demo.sli.track10.schooling"
FINANCE = "demo.sli.track10.financing"
MEMBERSHIP = "demo.sli.track10.statement-membership"
FINANCE_RESULT = "demo.sli.track10.financing-observation"
FINANCE_RULE = "demo.rule.sli.track10.financing-observation"
MEMBERSHIP_RESULT = "demo.sli.track10.statement-borrowing-observation"
MEMBERSHIP_RULE = "demo.rule.sli.track10.statement-borrowing-observation"
MEMBERSHIP_COUNT = "demo.sli.track10.statement-membership-count"
MEMBERSHIP_COUNT_RULE = "demo.rule.sli.track10.statement-membership-count"

EXPECTED = "demo.sli.track11.financing-expected"
AVAILABLE = "demo.sli.track11.financing-available"
EXPECTED_RULE = "demo.rule.sli.track11.financing-expected"
AVAILABLE_RULE = "demo.rule.sli.track11.financing-available"
EXPECTED_FAMILY = "demo.family.sli.track11.financing-expected"
AVAILABLE_FAMILY = "demo.family.sli.track11.financing-available"

ACCOUNT = "demo.sli.track12.account"
ACCOUNT_ID = "demo.sli.track12.account.references-present"
ACCOUNT_FINDING = "demo.finding.sli.track12.account.references-present"
ACCOUNT_CONTRIBUTION = "demo.contribution.sli.track12.account.references-present"
ACCOUNT_EVIDENCE = "demo.evidence.sli.track12.account.references-present"
ACCOUNT_REF_RESULT = "demo.sli.track12.account-borrowing-reference"
ACCOUNT_REF_RULE = "demo.rule.sli.track12.account-borrowing-reference"
ACCOUNT_FINANCE_RULE = "demo.rule.sli.track12.account-finance-diagnostic"


@cache
def _generator() -> Any:
    """A generator used only for its pure document builders; never patched."""
    return track6b_generator()


def subject_id() -> str:
    return str(_generator().USER)


def linker() -> str:
    return str(_generator().LINKER)


# --- Track 10 chain ---------------------------------------------------------


def _identity_type(type_id: str, title: str, keys: list[dict[str, Any]], values: list[str]) -> dict[str, Any]:
    return {"schema": "fact-type.v1", "id": type_id, "version": "v1", "title": title,
            "nature": "determinable", "identity_keys": keys,
            "value_schema": {"enum": values}, "supersession": {"policy": "free"}}


def _statement_keys() -> list[dict[str, Any]]:
    return [
        {"name": "lender", "kind": "entity", "entity_kind": "tax.us.student-loan-lender"},
        {"name": "statement", "kind": "entity", "entity_kind": "tax.us.1098e-statement"},
        {"name": "tax-year", "kind": "literal", "values": ["2025"]},
    ]


def _answer_finding(
    finding_id: str, fact_type: str, key_pairs: tuple[tuple[str, str], ...], value: str,
    evidence_id: str, contribution_id: str,
) -> dict[str, Any]:
    return {"schema": "finding.v1", "id": finding_id,
            "fact_id": fact_id_for(fact_type, key_pairs), "value": value,
            "basis": "attested", "evidence_ids": [evidence_id], "contribution_id": contribution_id}


def append_contributed_claim(
    acts: list[dict[str, Any]], registry: Any, finding: dict[str, Any], evidence_id: str,
    contribution_id: str,
) -> None:
    """Admit one synthetic answer through ordinary contribution admission."""
    acts.append(act(len(acts), "evidence-submitted", {"evidence": demo_evidence(
        evidence_id, "Synthetic Track 10 ordinary answer", {"claim": finding["value"]}
    )}))
    contribution_act = act(len(acts), "contribution", {"contribution": {
        "schema": "contribution.v1", "id": contribution_id, "evidence_id": evidence_id,
        "content": {"mode": "manual-entry", "synthetic": True},
    }})
    assertion = act(len(acts) + 1, "assertion", {"finding": finding})
    base = project(tuple(dict(row) for row in acts), registry)
    admitted = apply_contribution_batch(base, contribution_act=contribution_act,
                                        successor_acts=[assertion], registry=registry,
                                        record_id=f"demo.contribution-record.{contribution_id}")
    if admitted.terminal_record["phase"] != "completed":
        raise AssertionError(f"test answer failed contribution admission: {admitted.terminal_record}")
    acts.extend((contribution_act, assertion))


@dataclass(frozen=True)
class Track10Chain:
    case: PreparedCase
    acts: list[dict[str, Any]]
    types: list[dict[str, Any]]
    school: dict[str, Any]


def build_track10_chain(
    *, equal_pair: bool = True,
    extra_types: Sequence[dict[str, Any]] = (),
    extra_rules: Sequence[dict[str, Any]] = (),
    extra_bindings: Sequence[str] = (),
    keep_claim: Callable[[str], bool] | None = None,
) -> Track10Chain:
    """Seal the Track 10 readers on a fresh disk surface and record the claims.

    ``extra_types``, ``extra_rules`` and ``extra_bindings`` extend the sealed
    package (Track 12's account read). ``keep_claim`` receives each claim's
    fact type and drops the claim when it returns false.
    """
    generator = track6b_generator()
    original_members, original_seal, original_f1098e = (
        generator._package_members, generator._seal_disposable_reader_package, generator._f1098e_acts
    )

    def f1098e_with_s3(**kwargs: Any) -> Any:
        statements = list(kwargs.get("statements") or [])
        statements.append(generator.Statement(
            lender="demo.lender.reader.s3", stmt="demo.statement.reader.s3", box1=125.0, box2=False,
        ))
        kwargs["statements"] = statements
        return original_f1098e(**kwargs)

    school_type = _identity_type(SCHOOL, "Synthetic schooling circumstance", [
        {"name": "situation", "kind": "entity", "entity_kind": "demo.sli-schooling-situation"},
        {"name": "period", "kind": "literal", "values": ["2024", "2025"]},
        {"name": "institution", "kind": "entity", "entity_kind": "demo.sli-schooling-institution"},
        {"name": "programme", "kind": "entity", "entity_kind": "demo.sli-schooling-programme"},
    ], ["demo.schooling.same-observation", "demo.schooling.corrected-observation"])
    finance_type = _identity_type(FINANCE, "Synthetic financing claim", [
        {"name": "borrowing", "kind": "entity", "entity_kind": "demo.sli-borrowing"},
        {"name": "situation", "kind": "entity", "entity_kind": "demo.sli-schooling-situation"},
        {"name": "period", "kind": "literal", "values": ["2024", "2025"]},
        {"name": "institution", "kind": "entity", "entity_kind": "demo.sli-schooling-institution"},
        {"name": "programme", "kind": "entity", "entity_kind": "demo.sli-schooling-programme"},
    ], ["demo.financing.observed"])
    membership_type = _identity_type(MEMBERSHIP, "Synthetic statement-to-borrowing membership claim",
        _statement_keys() + [
            {"name": "borrowing", "kind": "entity", "entity_kind": "demo.sli-borrowing"},
        ], ["demo.membership.observed"])
    status_type = _identity_type(FINANCE_RESULT, "Neutral financing observation", finance_type["identity_keys"],
        ["demo.schooling.same-observation", "demo.schooling.corrected-observation"])
    membership_result_type = _identity_type(MEMBERSHIP_RESULT, "Neutral statement-borrowing observation",
        membership_type["identity_keys"], ["false", "true"])
    count_type = _identity_type(MEMBERSHIP_COUNT, "Neutral statement membership count",
        _statement_keys(), ["0", "1", "2", "3"])
    bundle_types = [school_type, finance_type, membership_type, status_type, membership_result_type, count_type]

    finance_rule = generator._reader_rule(
        FINANCE_RULE, FINANCE_RESULT, subject=FINANCE, requires=[SCHOOL],
        joined=SCHOOL, direction="subject_contains_joined",
        value={"op": "ref", "name": SCHOOL},
    )
    membership_rule = generator._reader_rule(
        MEMBERSHIP_RULE, MEMBERSHIP_RESULT, subject=MEMBERSHIP, requires=[FINANCE_RESULT],
        value={"op": "collect_categorical_all_equal", "name": FINANCE_RESULT,
              "value": {"op": "category_literal", "fact_type": {"id": FINANCE_RESULT, "version": "v1"},
                        "value": "demo.schooling.same-observation"}},
    )
    count_rule = generator._reader_rule(
        MEMBERSHIP_COUNT_RULE, MEMBERSHIP_COUNT, subject=generator.BOX1, joined=MEMBERSHIP_RESULT,
        direction="joined_contains_subject", requires=[MEMBERSHIP_RESULT],
        value={"op": "link_count", "links": MEMBERSHIP_RESULT},
    )

    def extended_members() -> tuple[list[tuple[dict[str, Any], str]], list[dict[str, str]]]:
        members, entrypoints = original_members()
        for index, (citizen, _) in enumerate(members):
            if citizen.get("id") == generator.CLAIM_BUNDLE:
                citizen = dict(citizen)
                citizen["fact_types"] = list(citizen["fact_types"]) + list(extra_types) + bundle_types
                members[index] = (citizen, "fact-type-bundle")
                break
        # Extra rules precede the Track 10 readers in the admitted sequence.
        additions = [(rule, "computation") for rule in extra_rules]
        additions.extend(((finance_rule, "computation"), (membership_rule, "computation"),
                          (count_rule, "computation")))
        members.extend(additions)
        entrypoints.extend({"id": citizen["id"], "version": citizen["version"]}
                           for citizen, _ in additions)
        return members, entrypoints

    def seal_with_track10(surface: Any) -> Any:
        path = surface.members / generator.PACKAGE_FILE
        package = json.loads(path.read_text("utf-8"))
        for symbol in (SCHOOL, FINANCE, MEMBERSHIP, *extra_bindings):
            package["input_bindings"].append({
                "symbol": symbol, "fact_type": {"id": symbol, "version": "v1"}, "mode": "required",
            })
        path.write_bytes(generator._bytes(package))
        return original_seal(surface)

    generator._package_members = extended_members
    generator._seal_disposable_reader_package = seal_with_track10
    generator._f1098e_acts = f1098e_with_s3
    try:
        case, _before, acts, _retracted = prototype_relationship_acts(generator)
    finally:
        generator._package_members, generator._seal_disposable_reader_package, generator._f1098e_acts = (
            original_members, original_seal, original_f1098e
        )

    def record(finding: dict[str, Any]) -> None:
        fact_type = str(finding["fact_id"]).split("|", 1)[0]
        if keep_claim is not None and not keep_claim(fact_type):
            return
        append_contributed_claim(acts, registry, finding, finding["evidence_ids"][0], finding["contribution_id"])

    # Add three independently recorded relationship claims: two borrowings
    # share one schooling situation; a third path uses a distinct, equal-valued
    # schooling situation for borrowing A.
    situation_shared, situation_independent = "demo.sli.schooling.shared", "demo.sli.schooling.independent"
    situation_details = {
        situation_shared: ("2024", "demo.sli.schooling.institution.shared", "demo.sli.schooling.programme.shared"),
        situation_independent: ("2025", "demo.sli.schooling.institution.independent", "demo.sli.schooling.programme.independent"),
    }
    for situation, label in ((situation_shared, "Synthetic shared schooling situation"),
                             (situation_independent, "Synthetic independent schooling situation")):
        acts.append(act(len(acts), "entity-introduced", {"entity": demo_entity(
            situation, label, "demo.sli-schooling-situation")}))
        _period, institution, programme = situation_details[situation]
        acts.append(act(len(acts), "entity-introduced", {"entity": demo_entity(
            institution, "Synthetic schooling institution", "demo.sli-schooling-institution")}))
        acts.append(act(len(acts), "entity-introduced", {"entity": demo_entity(
            programme, "Synthetic schooling programme", "demo.sli-schooling-programme")}))
    # The extended answer bundle is already present in the package's ordinary
    # acts. Use an explicitly named fact type from it during real admission.
    registry = DerivationSchemas().registry
    shared_keys = (("situation", situation_shared), ("period", "2024"),
                   ("institution", situation_details[situation_shared][1]),
                   ("programme", situation_details[situation_shared][2]))
    independent_keys = (("situation", situation_independent), ("period", "2025"),
                        ("institution", situation_details[situation_independent][1]),
                        ("programme", situation_details[situation_independent][2]))
    school_shared = _answer_finding("demo.finding.track10.school.shared", SCHOOL, shared_keys,
                                    "demo.schooling.same-observation", "demo.evidence.track10.school.shared",
                                    "demo.contribution.track10.school.shared")
    school_independent = _answer_finding("demo.finding.track10.school.independent", SCHOOL, independent_keys,
                                         "demo.schooling.same-observation", "demo.evidence.track10.school.independent",
                                         "demo.contribution.track10.school.independent")
    for finding in (school_shared, school_independent):
        record(finding)

    statements = {
        "s1": ("demo.lender.reader.s1", "demo.statement.reader.s1"),
        "s2": ("demo.lender.reader.s2", "demo.statement.reader.s2"),
    }
    # An independently addressed third statement and borrowing isolate the
    # comparison path while two statement paths share one schooling claim.
    lender_c, statement_c = "demo.lender.reader.s3", "demo.statement.reader.s3"
    borrowing_c = "demo.track10.borrowing.c"
    acts.append(act(len(acts), "entity-introduced", {"entity": demo_entity(
        borrowing_c, "Synthetic borrowing C", "demo.sli-borrowing")}))
    finance_rows = [
        ("demo.track8.borrowing.a", situation_shared),
        ("demo.track8.borrowing.b", situation_shared),
        (borrowing_c, situation_independent),
    ]
    if equal_pair:
        finance_rows.insert(1, ("demo.track8.borrowing.a", situation_independent))
        finance_rows.append(("demo.track8.borrowing.b", situation_independent))
    for index, (borrowing, situation) in enumerate(finance_rows):
        period, institution, programme = situation_details[situation]
        finance_keys = (("borrowing", borrowing), ("situation", situation), ("period", period),
                        ("institution", institution), ("programme", programme))
        record(_answer_finding(
            f"demo.finding.track10.financing.{index}", FINANCE, finance_keys,
            "demo.financing.observed", f"demo.evidence.track10.financing.{index}",
            f"demo.contribution.track10.financing.{index}",
        ))
    membership_rows = [
        ("s1", "demo.track8.borrowing.a"),
        ("s2", "demo.track8.borrowing.b"),
        ("s3", borrowing_c),
    ]
    for index, (label, borrowing) in enumerate(membership_rows):
        lender, statement = statements.get(label, (lender_c, statement_c))
        membership_keys = (("lender", lender), ("statement", statement), ("tax-year", "2025"),
                           ("borrowing", borrowing))
        record(_answer_finding(
            f"demo.finding.track10.membership.{index}", MEMBERSHIP, membership_keys,
            "demo.membership.observed", f"demo.evidence.track10.membership.{index}",
            f"demo.contribution.track10.membership.{index}",
        ))
    return Track10Chain(case, acts, bundle_types, school_shared)


def corrected_school(school: dict[str, Any], prefix: str) -> dict[str, Any]:
    """The shared schooling claim corrected to a different observation."""
    correction = dict(school)
    correction.update({
        "id": f"demo.finding.{prefix}.school.shared.corrected",
        "value": "demo.schooling.corrected-observation",
        "evidence_ids": [f"demo.evidence.{prefix}.school.shared.corrected"],
        "contribution_id": f"demo.contribution.{prefix}.school.shared.corrected",
    })
    return correction


# --- Admitted declarations held in memory ------------------------------------


@dataclass(frozen=True)
class Declaration:
    """A sealed package, its raw citizens, its registry and its validation.

    ``members`` are the raw documents in package order. They are the corpus a
    further rewrite is admitted against; a slice reads ``validation``.
    """

    package: dict[str, Any]
    members: tuple[dict[str, Any], ...]
    registry: dict[str, Any]
    validation: PackageValidation

    @property
    def rule_sequence(self) -> tuple[str, ...]:
        return tuple(member["id"] for member in self.validation.resolved_members
                     if str(member.get("schema", "")).startswith("rule-artifact"))


def _surface_documents(surface: Any) -> tuple[tuple[dict[str, Any], ...], dict[str, Any]]:
    """Citizens in sealed package order, and the package registry beside them."""
    generator = _generator()
    package = cast(dict[str, Any], json.loads((surface.members / generator.PACKAGE_FILE).read_text("utf-8")))
    registry = cast(dict[str, Any], json.loads((surface.members / generator.REGISTRY_FILE).read_text("utf-8")))
    by_id: dict[tuple[str, str], dict[str, Any]] = {}
    for path in surface.members.glob("*.json"):
        row = json.loads(path.read_text("utf-8"))
        if not isinstance(row, dict) or row.get("schema") == "artifact-package.v1":
            continue
        if isinstance(row.get("id"), str) and isinstance(row.get("version"), str):
            by_id[(row["id"], row["version"])] = row
    members = tuple(by_id[(str(entry["id"]), str(entry["version"]))] for entry in package["members"])
    return members, registry


def surface_declaration(surface: Any) -> Declaration:
    """Admit the package sealed on a disk surface, as the coordinator will read it."""
    generator = _generator()
    package = cast(dict[str, Any], json.loads((surface.members / generator.PACKAGE_FILE).read_text("utf-8")))
    members, registry = _surface_documents(surface)
    corpus = {(str(member["id"]), str(member["version"])): member for member in members}
    result = validate_package(package, corpus, DerivationSchemas())
    if not result.ok:
        raise AssertionError("sealed package admission failed: " + "; ".join(
            f"{issue.code}: {issue.detail}" for issue in result.issues))
    return Declaration(package, members, registry, result)


def reader_rows(snapshot_: dict[str, Any]) -> dict[str, list[Any]]:
    """The rows of a run snapshot that the disposable ``demo.*`` readers wrote."""
    return {
        "publications": [row for row in snapshot_["publications"]
                         if any(pin.get("role") == "computation" and str(pin.get("id", "")).startswith("demo.")
                                for pin in row[2] or [])],
        "dispositions": [row for row in snapshot_["dispositions"] if str(row[0] or "").startswith("demo.")],
    }


@cache
def _track10_cached(equal_pair: bool) -> tuple[Declaration, list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    chain = build_track10_chain(equal_pair=equal_pair)
    members, registry = _surface_documents(chain.case.surface)
    declaration = Declaration(chain.case.package, members, registry, chain.case.validation)
    return declaration, chain.acts, chain.types, chain.school


def track10_documents(
    equal_pair: bool = True,
) -> tuple[Declaration, list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """The sealed Track 10 declaration and private copies of its acts.

    Built once per process for each ``equal_pair`` value, the only build
    input. The package, registry and acts are copied for every caller; the
    citizens and validation are shared and never written (a rewrite copies a
    citizen first).
    """
    declaration, acts, types, school = _track10_cached(equal_pair)
    private = Declaration(copy.deepcopy(declaration.package), declaration.members,
                          copy.deepcopy(declaration.registry), declaration.validation)
    return private, copy.deepcopy(acts), copy.deepcopy(types), copy.deepcopy(school)


def _order_members(package: dict[str, Any], members: Sequence[dict[str, Any]]) -> tuple[dict[str, Any], ...]:
    by_id = {(str(member["id"]), str(member["version"])): member for member in members}
    return tuple(by_id[(str(entry["id"]), str(entry["version"]))] for entry in package["members"])


def copied_members(members: Sequence[dict[str, Any]], ids: set[str]) -> list[dict[str, Any]]:
    return [copy.deepcopy(member) if member.get("id") in ids else member for member in members]


def finish_declaration(
    package: dict[str, Any], members: Sequence[dict[str, Any]], acts: list[dict[str, Any]],
    registry: dict[str, Any],
) -> Declaration:
    """Checksum the rewritten package and admit it. Member order follows the package."""
    package.pop("package_checksum", None)
    package["package_checksum"] = package_instance_checksum(package)
    package_entry = next(
        row for row in registry["packages"]
        if row["id"] == package["id"] and row["version"] == package["version"]
    )
    package_entry["checksum"] = package["package_checksum"]
    for act_row in acts:
        if act_row.get("kind") == "package-adoption":
            act_row["payload"]["package"]["checksum"] = package["package_checksum"]
    ordered = _order_members(package, members)
    corpus = {(str(member["id"]), str(member["version"])): member for member in ordered}
    corpus[(str(package["id"]), str(package["version"]))] = package
    if isinstance(registry.get("id"), str) and isinstance(registry.get("version"), str):
        corpus[(str(registry["id"]), str(registry["version"]))] = registry
    result = validate_package(package, corpus, DerivationSchemas())
    if not result.ok:
        raise AssertionError("candidate package admission failed: " + "; ".join(
            f"{issue.code}: {issue.detail}" for issue in result.issues))
    return Declaration(package, ordered, registry, result)


def _readiness_rules() -> tuple[dict[str, Any], dict[str, Any]]:
    generator = _generator()
    expected_rule = generator._reader_rule(EXPECTED_RULE, EXPECTED, subject=FINANCE, value=1)
    available_rule = generator._reader_rule(
        AVAILABLE_RULE, AVAILABLE, subject=FINANCE, requires=[FINANCE_RESULT],
        joined=FINANCE_RESULT, direction="subject_contains_joined",
        value={
            "op": "choose",
            "when": {"op": "categorical_compare", "cmp": "eq",
                     "left": {"op": "ref", "name": FINANCE_RESULT},
                     "right": {"op": "ref", "name": FINANCE_RESULT}},
            "then": 1,
            "else": {"op": "block", "code": "DEPENDENCY_INVALID"},
        },
    )
    return expected_rule, available_rule


def _readiness_witness_types(source_types: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    witnesses: list[dict[str, Any]] = []
    for type_id, source_id, title in (
        (EXPECTED, FINANCE, "Expected synthetic financing member"),
        (AVAILABLE, FINANCE_RESULT, "Available synthetic financing result"),
    ):
        source_type = source_types[source_id]
        witnesses.append({
            "schema": "fact-type.v1", "id": type_id, "version": "v1", "title": title,
            "nature": "determinable", "identity_keys": copy.deepcopy(source_type["identity_keys"]),
            "value_schema": {"type": "number"}, "supersession": {"policy": "free"},
        })
    return witnesses


def _readiness_consumer_value() -> dict[str, Any]:
    return {
        "op": "choose",
        "when": {"op": "compare", "cmp": "eq",
                 "left": {"op": "add", "args": [{"op": "collect", "name": EXPECTED,
                                                       "source_set": EXPECTED_FAMILY}]},
                 "right": {"op": "add", "args": [{"op": "collect", "name": AVAILABLE,
                                                        "source_set": AVAILABLE_FAMILY}]}},
        "then": {"op": "collect_categorical_all_equal", "name": FINANCE_RESULT,
                 "value": {"op": "category_literal", "fact_type": {"id": SCHOOL, "version": "v1"},
                           "value": "demo.schooling.same-observation"}},
        "else": {"op": "block", "code": "DEPENDENCY_INVALID"},
    }


def _readiness_families(expected_rule: dict[str, Any], available_rule: dict[str, Any]) -> tuple[dict[str, Any], ...]:
    return (
        {"schema": "source-family.v1", "id": EXPECTED_FAMILY, "version": "v1",
         "title": "Synthetic expected financing witness family", "scope": copy.deepcopy(expected_rule["scope"]),
         "closure_claim": "Contains the expected-witness rows emitted for current financing source claims in this fixture.",
         "member_predicate": {"fact_type": EXPECTED}, "authorizes_subtotal": EXPECTED},
        {"schema": "source-family.v1", "id": AVAILABLE_FAMILY, "version": "v1",
         "title": "Synthetic available financing witness family", "scope": copy.deepcopy(available_rule["scope"]),
         "closure_claim": "Contains the available-witness rows emitted for financing results in this fixture.",
         "member_predicate": {"fact_type": AVAILABLE}, "authorizes_subtotal": AVAILABLE},
    )


def _readiness_order(package: dict[str, Any]) -> None:
    """Put both readiness producers before the consumer in the admitted sequence."""
    producer_ids = {EXPECTED_RULE, AVAILABLE_RULE}
    for key in ("members", "entrypoints"):
        package[key].sort(key=lambda row: (
            0 if row["id"] in producer_ids else 2 if row["id"] == MEMBERSHIP_RULE else 1,
        ))


def reseal_readiness_documents(
    declaration: Declaration, acts: list[dict[str, Any]], *, consumer_first: bool,
) -> Declaration:
    """Add the expected and available witnesses without rewriting a sealed tree."""
    generator = _generator()
    package = copy.deepcopy(declaration.package)
    registry = copy.deepcopy(declaration.registry)
    copied = copied_members(declaration.members, {MEMBERSHIP_RULE, generator.CLAIM_BUNDLE})
    bundle = next(member for member in copied if member.get("id") == generator.CLAIM_BUNDLE)
    bundle["fact_types"] = list(bundle["fact_types"]) + _readiness_witness_types(
        {row["id"]: row for row in bundle["fact_types"]})
    expected_rule, available_rule = _readiness_rules()
    consumer = next(member for member in copied if member.get("id") == MEMBERSHIP_RULE)
    consumer["requires"] = [EXPECTED, AVAILABLE]
    consumer["value"] = _readiness_consumer_value()
    families = _readiness_families(expected_rule, available_rule)
    copied.extend((expected_rule, available_rule, *families))
    for rule in (expected_rule, available_rule):
        package["members"].append({"id": rule["id"], "role": "computation",
                                   "schema": rule["schema"], "version": rule["version"]})
        package["entrypoints"].append({"id": rule["id"], "version": rule["version"]})
        registry["citizens"].append({
            "id": rule["id"], "version": rule["version"], "checksum": generator._citizen_checksum(rule),
        })
    for family in families:
        package["members"].append({"id": family["id"], "role": "source-family",
                                   "schema": family["schema"], "version": family["version"]})
        package["entrypoints"].append({"id": family["id"], "version": family["version"]})
        registry["citizens"].append({
            "id": family["id"], "version": family["version"], "checksum": generator._citizen_checksum(family),
        })
    package["admitted_schemas"] = sorted(set(package["admitted_schemas"]) | {"rule-artifact.v1", "source-family.v1"})
    if not consumer_first:
        _readiness_order(package)
    bundle_row = next(
        row for row in registry["citizens"]
        if row["id"] == generator.CLAIM_BUNDLE and row["version"] == "v1"
    )
    bundle_row["checksum"] = generator._citizen_checksum(bundle)
    consumer_row = next(
        row for row in registry["citizens"] if row["id"] == MEMBERSHIP_RULE and row["version"] == "v1"
    )
    consumer_row["checksum"] = generator._citizen_checksum(consumer)
    return finish_declaration(package, copied, acts, registry)


def reseal_documents(declaration: Declaration, acts: list[dict[str, Any]], *, reverse: bool) -> Declaration:
    """Drop the finance requirement in memory and optionally run the consumer first."""
    generator = _generator()
    package = copy.deepcopy(declaration.package)
    registry = copy.deepcopy(declaration.registry)
    copied = copied_members(declaration.members, {MEMBERSHIP_RULE})
    consumer = next(member for member in copied if member.get("id") == MEMBERSHIP_RULE)
    if consumer.get("requires") != [FINANCE_RESULT]:
        raise AssertionError(f"unexpected Track 10 control declaration: {consumer.get('requires')!r}")
    consumer["requires"] = []
    consumer["value"]["value"]["fact_type"] = {"id": SCHOOL, "version": "v1"}
    citizen = next(
        row for row in registry["citizens"] if row["id"] == MEMBERSHIP_RULE and row["version"] == "v1"
    )
    citizen["checksum"] = generator._citizen_checksum(consumer)
    if reverse:
        package["members"].sort(key=lambda row: 0 if row["id"] == MEMBERSHIP_RULE else 1)
        package["entrypoints"].sort(key=lambda row: 0 if row["id"] == MEMBERSHIP_RULE else 1)
    return finish_declaration(package, copied, acts, registry)


# --- The same rewrites on a sealed disk surface, for coordinator witnesses ---


def _reseal_surface(
    surface: Any, acts: list[dict[str, Any]], package: dict[str, Any], registry: dict[str, Any],
) -> tuple[str, ...]:
    """Write the package and registry, reseal the release, and admit the package."""
    generator = _generator()
    package.pop("package_checksum", None)
    package["package_checksum"] = package_instance_checksum(package)
    package_entry = next(row for row in registry["packages"]
                         if row["id"] == package["id"] and row["version"] == package["version"])
    package_entry["checksum"] = package["package_checksum"]
    registry_bytes = generator._bytes(registry)
    (surface.members / generator.REGISTRY_FILE).write_bytes(registry_bytes)
    (surface.members / generator.PACKAGE_FILE).write_bytes(generator._bytes(package))
    release_path = surface.releases / generator.RELEASE_FILE
    release = json.loads(release_path.read_text("utf-8"))
    release["package_registry_sha256"] = hashlib.sha256(registry_bytes).hexdigest()
    release_bytes = generator._bytes(release)
    release_path.write_bytes(release_bytes)
    release_checksum = hashlib.sha256(release_bytes).hexdigest()
    surface.adoption["payload"]["package"]["checksum"] = package["package_checksum"]
    surface.adoption["payload"]["release"]["checksum"] = release_checksum
    for act_row in acts:
        if act_row.get("kind") == "package-adoption":
            act_row["payload"]["package"]["checksum"] = package["package_checksum"]
            act_row["payload"]["release"]["checksum"] = release_checksum
    corpus: dict[tuple[str, str], dict[str, Any]] = {}
    for path in surface.members.glob("*.json"):
        row = json.loads(path.read_text("utf-8"))
        if isinstance(row, dict) and isinstance(row.get("id"), str) and isinstance(row.get("version"), str):
            corpus[(row["id"], row["version"])] = row
    result = validate_package(package, corpus, DerivationSchemas())
    if not result.ok:
        raise AssertionError("candidate package admission failed: " + "; ".join(
            f"{issue.code}: {issue.detail}" for issue in result.issues))
    return tuple(member["id"] for member in result.resolved_members
                 if member.get("schema", "").startswith("rule-artifact"))


def reseal_surface(surface: Any, acts: list[dict[str, Any]], *, reverse: bool) -> tuple[str, ...]:
    """``reseal_documents`` on a disk surface the coordinator reads."""
    generator = _generator()
    package = json.loads((surface.members / generator.PACKAGE_FILE).read_text("utf-8"))
    registry = json.loads((surface.members / generator.REGISTRY_FILE).read_text("utf-8"))
    consumer_path = surface.members / f"{MEMBERSHIP_RULE}.json"
    consumer = json.loads(consumer_path.read_text("utf-8"))
    if consumer.get("requires") != [FINANCE_RESULT]:
        raise AssertionError(f"unexpected Track 10 control declaration: {consumer.get('requires')!r}")
    consumer["requires"] = []
    consumer["value"]["value"]["fact_type"] = {"id": SCHOOL, "version": "v1"}
    consumer_path.write_bytes(generator._bytes(consumer))
    citizen = next(row for row in registry["citizens"]
                   if row["id"] == MEMBERSHIP_RULE and row["version"] == "v1")
    citizen["checksum"] = generator._citizen_checksum(consumer)
    if reverse:
        package["members"].sort(key=lambda row: 0 if row["id"] == MEMBERSHIP_RULE else 1)
        package["entrypoints"].sort(key=lambda row: 0 if row["id"] == MEMBERSHIP_RULE else 1)
    return _reseal_surface(surface, acts, package, registry)


def reseal_readiness_surface(surface: Any, acts: list[dict[str, Any]], *, consumer_first: bool) -> tuple[str, ...]:
    """``reseal_readiness_documents`` on a disk surface the coordinator reads."""
    generator = _generator()
    package = json.loads((surface.members / generator.PACKAGE_FILE).read_text("utf-8"))
    registry = json.loads((surface.members / generator.REGISTRY_FILE).read_text("utf-8"))
    bundle_path = surface.members / f"{generator.CLAIM_BUNDLE}.json"
    bundle = json.loads(bundle_path.read_text("utf-8"))
    bundle["fact_types"] = list(bundle["fact_types"]) + _readiness_witness_types(
        {row["id"]: row for row in bundle["fact_types"]})
    bundle_path.write_bytes(generator._bytes(bundle))
    expected_rule, available_rule = _readiness_rules()
    consumer_path = surface.members / f"{MEMBERSHIP_RULE}.json"
    consumer = json.loads(consumer_path.read_text("utf-8"))
    consumer["requires"] = [EXPECTED, AVAILABLE]
    consumer["value"] = _readiness_consumer_value()
    consumer_path.write_bytes(generator._bytes(consumer))
    existing_ids = {(row["id"], row["version"]) for row in package["members"]}
    for rule in (expected_rule, available_rule):
        if (rule["id"], rule["version"]) in existing_ids:
            raise AssertionError(f"readiness candidate member collision: {rule['id']}")
        (surface.members / f"{rule['id']}.json").write_bytes(generator._bytes(rule))
        package["members"].append({"id": rule["id"], "role": "computation",
                                   "schema": rule["schema"], "version": rule["version"]})
        package["entrypoints"].append({"id": rule["id"], "version": rule["version"]})
        registry["citizens"].append({"id": rule["id"], "version": rule["version"],
                                     "checksum": generator._citizen_checksum(rule)})
    for family in _readiness_families(expected_rule, available_rule):
        (surface.members / f"{family['id']}.json").write_bytes(generator._bytes(family))
        package["members"].append({"id": family["id"], "role": "source-family",
                                   "schema": family["schema"], "version": family["version"]})
        package["entrypoints"].append({"id": family["id"], "version": family["version"]})
        registry["citizens"].append({"id": family["id"], "version": family["version"],
                                     "checksum": generator._citizen_checksum(family)})
    package["admitted_schemas"] = sorted(set(package["admitted_schemas"]) |
                                         {"rule-artifact.v1", "source-family.v1"})
    if not consumer_first:
        _readiness_order(package)
    bundle_row = next(row for row in registry["citizens"]
                      if row["id"] == generator.CLAIM_BUNDLE and row["version"] == "v1")
    bundle_row["checksum"] = generator._citizen_checksum(bundle)
    consumer_row = next(row for row in registry["citizens"]
                        if row["id"] == MEMBERSHIP_RULE and row["version"] == "v1")
    consumer_row["checksum"] = generator._citizen_checksum(consumer)
    return _reseal_surface(surface, acts, package, registry)


# --- Source views and saved-account closure -----------------------------------


def finance_views(state: Any, currency: Any) -> tuple[set[str], dict[str, dict[str, str]]]:
    """Current financing claims, and each one's fact id and keys."""
    lattice = facts_of(state.fact_state)
    ids: set[str] = set()
    mapping: dict[str, dict[str, str]] = {}
    for finding_id, finding in state.findings.items():
        if finding_id not in currency.current_finding_ids:
            continue
        fact_id = finding.get("fact_id")
        fact = lattice.get(fact_id) if isinstance(fact_id, str) else None
        if fact is None or fact.fact_type_id != FINANCE:
            continue
        ids.add(finding_id)
        mapping[finding_id] = {"fact_id": str(fact_id), **dict(fact.keys)}
    return ids, mapping


def current_source_members(acts: list[dict[str, Any]]) -> set[str]:
    state = project(tuple(copy.deepcopy(row) for row in acts), DerivationSchemas().registry)
    return finance_views(state, compute_currency(state))[0]


def source_finance_map(acts: list[dict[str, Any]]) -> dict[str, dict[str, str]]:
    state = project(tuple(copy.deepcopy(row) for row in acts), DerivationSchemas().registry)
    return finance_views(state, compute_currency(state))[1]


def saved_input_closure(saved: dict[str, Any], pins: list[dict[str, Any]]) -> set[str]:
    """Source findings an input pin list rests on, through saved publications."""
    publications = {row["finding"]["id"]: row["finding"] for row in saved["publications"]}
    support = {row["finding"]["id"] for row in saved["evaluated_support"]}
    pending = [pin["id"] for pin in pins if pin.get("role") == "input"]
    visited: set[str] = set()
    leaves: set[str] = set()
    while pending:
        current = pending.pop()
        if current in visited:
            continue
        visited.add(current)
        if current not in publications:
            if current in support:
                leaves.add(current)
            else:
                raise AssertionError(f"saved input pin has no publication or evaluated support: {current}")
            continue
        finding = publications[current]
        for pin in finding.get("pins", []):
            if pin.get("role") != "input":
                continue
            target = pin["id"]
            if target in publications:
                pending.append(target)
            elif target in support:
                leaves.add(target)
            else:
                raise AssertionError(f"saved nested input pin has no publication or evaluated support: {target}")
    return leaves


def saved_source_closure(saved: dict[str, Any], finding_id: str) -> set[str]:
    finding = next(row["finding"] for row in saved["publications"]
                   if row["finding"]["id"] == finding_id)
    return saved_input_closure(saved, finding.get("pins", []))


def execute_track11(
    name: str, acts: list[dict[str, Any]], declaration: Declaration, *,
    round_trip: bool = True, check_parity: bool = False,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Read one declaration on the reader slice and save the account.

    The runners are compared by the caller: consumer-first is where they
    disagree. ``tests/test_sli_track11_declaration_witness.py`` compares the
    coordinator with the forward runner on that case.
    """
    scratch = ROOT / "temp" / "track11"
    scratch.mkdir(parents=True, exist_ok=True)
    saved, outcome = capture_run(
        acts, declaration.package, declaration.validation, run_id=f"demo.track11.{name}",
        subject_id=subject_id(), save_path=scratch / f"{name}.saved-account.json",
        selected_producers=(FINANCE_RULE, MEMBERSHIP_RULE, EXPECTED_RULE, AVAILABLE_RULE),
        experiment_metadata={"declaration_order": name, "status": "unadopted"},
        check_parity=check_parity, round_trip=round_trip,
    )
    forward, reference = snapshot(outcome.forward), snapshot(outcome.reference)
    source_finance_ids, source_finance = finance_views(outcome.state, outcome.currency)
    record = {
        "forward": forward, "reference": reference,
        "resolved_rule_sequence": list(declaration.rule_sequence),
        "source_finance_ids": sorted(source_finance_ids),
        "source_finance_map": source_finance,
        "saved": saved,
    }
    return record, forward, reference


# --- Track 12's account read --------------------------------------------------


def track12_account_type() -> dict[str, Any]:
    return account_fact_type() | {"id": ACCOUNT}


def _account_ref_type(account_type: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema": "fact-type.v1", "id": ACCOUNT_REF_RESULT, "version": "v1",
        "title": "Synthetic supplied borrowing reference read", "nature": "determinable",
        "identity_keys": copy.deepcopy(account_type["identity_keys"]),
        "value_schema": {"type": "string"}, "supersession": {"policy": "free"},
    }


def _account_rules() -> tuple[dict[str, Any], dict[str, Any]]:
    generator = _generator()
    account_ref_rule = generator._reader_rule(
        ACCOUNT_REF_RULE, ACCOUNT_REF_RESULT, subject=ACCOUNT,
        value={"op": "ref", "name": ACCOUNT, "field": "borrowing_reference"},
    )
    reference_guards = {"op": "all", "args": [
        {"op": "ref", "name": ACCOUNT, "field": "borrowing_reference"},
        {"op": "ref", "name": ACCOUNT, "field": "schooling_reference"},
        {"op": "ref", "name": ACCOUNT, "field": "statement_reference"},
    ]}
    account_finance_rule = generator._reader_rule(
        ACCOUNT_FINANCE_RULE, FINANCE, subject=ACCOUNT, when=reference_guards,
        value={"op": "category_literal", "fact_type": {"id": FINANCE, "version": "v1"},
               "value": "demo.financing.observed"},
    )
    return account_ref_rule, account_finance_rule


def account_value(*, borrowing: str | None, schooling: str | None, statement: str | None,
                  unresolved: bool = False) -> dict[str, Any]:
    return {
        "borrowing_identity": "unknown" if unresolved else "known",
        "schooling_fact": "missing" if unresolved else "supplied",
        "statement_scope": "unknown" if unresolved else "known",
        "supplied_claim": ("synthetic answer supplied; connection not identified" if unresolved
                           else "synthetic supplied references; relationship not asserted"),
        "borrowing_reference": borrowing,
        "schooling_reference": schooling,
        "statement_reference": statement,
    }


def _append_account(acts: list[dict[str, Any]], registry: Any, value: dict[str, Any]) -> None:
    acts.append(act(len(acts), "entity-introduced", {"entity": demo_entity(
        ACCOUNT_ID, "Synthetic relationship account", "demo.sli-relationship-account")}))
    acts.append(act(len(acts), "evidence-submitted", {"evidence": demo_evidence(
        ACCOUNT_EVIDENCE, "Synthetic supplied account references", {"claim": value["supplied_claim"]})}))
    contribution = act(len(acts), "contribution", {"contribution": {
        "schema": "contribution.v1", "id": ACCOUNT_CONTRIBUTION,
        "evidence_id": ACCOUNT_EVIDENCE,
        "content": {"mode": "manual-entry", "synthetic": True},
    }})
    finding = {
        "schema": "finding.v1", "id": ACCOUNT_FINDING,
        "fact_id": fact_id_for(ACCOUNT, (("account", ACCOUNT_ID), ("tax-year", "2025"))),
        "value": value, "basis": "attested", "evidence_ids": [ACCOUNT_EVIDENCE],
        "contribution_id": ACCOUNT_CONTRIBUTION,
    }
    assertion = act(len(acts) + 1, "assertion", {"finding": finding})
    base = project(tuple(copy.deepcopy(row) for row in acts), registry)
    admitted = apply_contribution_batch(base, contribution_act=contribution,
                                        successor_acts=[assertion], registry=registry,
                                        record_id="demo.contribution-record.sli.track12.account")
    if admitted.terminal_record["phase"] != "completed":
        raise AssertionError(f"account contribution admission failed: {admitted.terminal_record}")
    acts.extend((contribution, assertion))


def correct_account(acts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Correct the account to borrowing B, before the current adoption."""
    updated = copy.deepcopy(acts)
    adoption = updated.pop()
    evidence_id = "demo.evidence.sli.track12.account.corrected"
    contribution_id = "demo.contribution.sli.track12.account.corrected"
    finding_id = "demo.finding.sli.track12.account.corrected"
    updated.append(act(len(updated), "evidence-submitted", {"evidence": demo_evidence(
        evidence_id, "Synthetic corrected account reference", {"claim": "corrected synthetic borrowing reference"})}))
    contribution = act(len(updated), "contribution", {"contribution": {
        "schema": "contribution.v1", "id": contribution_id, "evidence_id": evidence_id,
        "content": {"mode": "manual-entry", "synthetic": True},
    }})
    finding = {
        "schema": "finding.v1", "id": finding_id,
        "fact_id": fact_id_for(ACCOUNT, (("account", ACCOUNT_ID), ("tax-year", "2025"))),
        "value": account_value(
            borrowing="demo.track8.borrowing.b",
            schooling="demo.sli.track10.schooling|situation=demo.sli.schooling.shared,period=2024,"
            "institution=demo.sli.schooling.institution.shared,programme=demo.sli.schooling.programme.shared",
            statement="tax.us.2025.f1098e.box1-student-loan-interest|lender=demo.lender.reader.s1,"
            "statement=demo.statement.reader.s1,tax-year=2025",
        ),
        "basis": "attested", "evidence_ids": [evidence_id], "contribution_id": contribution_id,
    }
    assertion = act(len(updated) + 1, "assertion", {"finding": finding})
    registry = DerivationSchemas().registry
    base = project(tuple(copy.deepcopy(row) for row in updated), registry)
    admitted = apply_contribution_batch(base, contribution_act=contribution,
                                        successor_acts=[assertion], registry=registry,
                                        record_id="demo.contribution-record.sli.track12.account.corrected")
    if admitted.terminal_record["phase"] != "completed":
        raise AssertionError(f"account correction admission failed: {admitted.terminal_record}")
    updated.extend((contribution, assertion))
    adoption["committed_against"] = len(updated)
    updated.append(adoption)
    return updated


def _supplied_account_value(unresolved_account: bool) -> dict[str, Any]:
    school_fact_id = fact_id_for(SCHOOL, (
        ("situation", "demo.sli.schooling.shared"), ("period", "2024"),
        ("institution", "demo.sli.schooling.institution.shared"),
        ("programme", "demo.sli.schooling.programme.shared"),
    ))
    statement_fact_id = (
        "tax.us.2025.f1098e.box1-student-loan-interest|lender=demo.lender.reader.s1,"
        "statement=demo.statement.reader.s1,tax-year=2025"
    )
    return account_value(
        borrowing=None if unresolved_account else "demo.track8.borrowing.a",
        schooling=None if unresolved_account else school_fact_id,
        statement=None if unresolved_account else statement_fact_id,
        unresolved=unresolved_account,
    )


def assemble_reference_only_case(*, include_relationship_claims: bool = False,
                                 unresolved_account: bool = False,
                                 equal_pair: bool = False,
                                 include_diagnostic: bool | None = None) -> tuple[Any, list[dict[str, Any]]]:
    """A fresh disk surface with the account read, for the coordinator witness.

    FINANCE and MEMBERSHIP claims are omitted before admission unless asked
    for, and the schooling claims too when the account is unresolved.
    """
    account_type = track12_account_type()
    account_ref_rule, account_finance_rule = _account_rules()
    diagnostic = include_diagnostic if include_diagnostic is not None else not include_relationship_claims
    omitted: set[str] = set()
    if not include_relationship_claims:
        omitted.update((FINANCE, MEMBERSHIP))
    if unresolved_account:
        omitted.add(SCHOOL)
    chain = build_track10_chain(
        equal_pair=equal_pair,
        extra_types=(account_type, _account_ref_type(account_type)),
        extra_rules=(account_ref_rule, *((account_finance_rule,) if diagnostic else ())),
        extra_bindings=(ACCOUNT,),
        keep_claim=lambda fact_type: fact_type not in omitted,
    )
    acts = chain.acts
    adoption = acts.pop()
    _append_account(acts, DerivationSchemas().registry, _supplied_account_value(unresolved_account))
    adoption["committed_against"] = len(acts)
    acts.append(adoption)
    return chain.case.surface, cast(list[dict[str, Any]], _generator()._renumber(acts))


def without_claims(acts: list[dict[str, Any]], fact_types: set[str]) -> list[dict[str, Any]]:
    """Drop admitted claims of these fact types. Entities and the adoption stay."""
    dropped_findings: set[str] = set()
    dropped_evidence: set[str] = set()
    dropped_contributions: set[str] = set()
    for row in acts:
        finding = (row.get("payload") or {}).get("finding")
        if not isinstance(finding, dict):
            continue
        if str(finding.get("fact_id", "")).split("|", 1)[0] not in fact_types:
            continue
        dropped_findings.add(str(finding.get("id")))
        dropped_evidence.update(str(item) for item in finding.get("evidence_ids", []))
        contribution_id = finding.get("contribution_id")
        if isinstance(contribution_id, str):
            dropped_contributions.add(contribution_id)
    kept: list[dict[str, Any]] = []
    for row in acts:
        payload = row.get("payload") or {}
        kind = row.get("kind")
        if kind == "assertion" and str((payload.get("finding") or {}).get("id")) in dropped_findings:
            continue
        if kind == "contribution" and str((payload.get("contribution") or {}).get("id")) in dropped_contributions:
            continue
        if kind == "evidence-submitted" and str((payload.get("evidence") or {}).get("id")) in dropped_evidence:
            continue
        kept.append(row)
    return kept


def assemble_account_documents(
    *, include_relationship_claims: bool = False, unresolved_account: bool = False,
    equal_pair: bool = False, include_diagnostic: bool | None = None,
) -> tuple[Declaration, list[dict[str, Any]]]:
    """Extend the cached Track 10 declaration with the account read. No sealed tree is rewritten."""
    declaration, acts, _types, _school = track10_documents(equal_pair=equal_pair)
    drop: set[str] = set()
    if not include_relationship_claims:
        drop.update((FINANCE, MEMBERSHIP))
    if unresolved_account:
        drop.add(SCHOOL)
    if drop:
        acts = without_claims(acts, drop)
    generator = _generator()
    registry = copy.deepcopy(declaration.registry)
    package = copy.deepcopy(declaration.package)
    copied = copied_members(declaration.members, {generator.CLAIM_BUNDLE})
    bundle = next(member for member in copied if member.get("id") == generator.CLAIM_BUNDLE)
    account_type = track12_account_type()
    account_ref_type = _account_ref_type(account_type)
    account_ref_rule, account_finance_rule = _account_rules()
    diagnostic = (not include_relationship_claims) if include_diagnostic is None else include_diagnostic
    additions = [account_ref_rule]
    if diagnostic:
        additions.append(account_finance_rule)
    bundle["fact_types"] = list(bundle["fact_types"]) + [account_type, account_ref_type]
    copied.extend(additions)
    # The one-pass runner has to see the diagnostic before the financing rule,
    # or it never blocks the account subject the reference runner blocks.
    member_index = next((index for index, row in enumerate(package["members"]) if row.get("id") == FINANCE_RULE),
                        len(package["members"]))
    entry_index = next((index for index, row in enumerate(package["entrypoints"]) if row.get("id") == FINANCE_RULE),
                       len(package["entrypoints"]))
    for offset, rule in enumerate(additions):
        package["members"].insert(member_index + offset, {
            "id": rule["id"], "role": "computation", "schema": rule["schema"], "version": rule["version"],
        })
        package["entrypoints"].insert(entry_index + offset, {"id": rule["id"], "version": rule["version"]})
        registry["citizens"].append({
            "id": rule["id"], "version": rule["version"], "checksum": generator._citizen_checksum(rule),
        })
    package["input_bindings"].append({
        "symbol": ACCOUNT, "fact_type": {"id": ACCOUNT, "version": "v1"}, "mode": "required",
    })
    package["admitted_schemas"] = sorted(set(package.get("admitted_schemas") or []) | {"rule-artifact.v1"})
    bundle_row = next(
        row for row in registry["citizens"]
        if row["id"] == generator.CLAIM_BUNDLE and row["version"] == "v1"
    )
    bundle_row["checksum"] = generator._citizen_checksum(bundle)
    admitted = finish_declaration(package, copied, acts, registry)

    adoption = acts.pop()
    # The sealed package adoption does not carry this test type. A log bundle
    # adoption is what lets contribution admission see the account fact.
    acts.append(act(len(acts), "bundle-adoption", {"bundle": {
        "schema": "bundle.v1", "id": "demo.sli.track12.account-vocabulary", "version": "v1",
        "label": "Synthetic Track 12 relationship account declaration",
        "fact_types": [account_type, account_ref_type],
    }}))
    _append_account(acts, DerivationSchemas().registry, _supplied_account_value(unresolved_account))
    adoption["committed_against"] = len(acts)
    acts.append(adoption)
    return admitted, cast(list[dict[str, Any]], generator._renumber(acts))
