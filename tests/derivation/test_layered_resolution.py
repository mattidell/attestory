"""Stage 2B resolution table through validation, real acts and both schedulers."""

from __future__ import annotations

from itertools import permutations
from types import SimpleNamespace
from typing import Any

import pytest

from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import package_instance_checksum, validate_package
from packages.derivation.records import closing_record
from packages.derivation.runner import RunResult, derived_finding_id
from packages.derivation.runner_parts.layered import _unclosed_families
from packages.kernel.facts import fact_id_for
from tests.derivation import test_layered_contracts as demo
from tests.helpers.rule_slice import RuleSlice, SliceSpec, prepare_slice, run_slice, slice_from_validation

ON = {"default": "on", "overrides": []}
OFF = {"default": "off", "overrides": []}
ALL = "demo.layered.node-effective"
ANY = "demo.layered.any-node-effective"
BARE = "demo.layered.childless-node-effective"
SAME = demo.SAME_EFFECTIVE
ALIAS = {name: f"demo.alias.{name}" for name in (demo.NODE, demo.CHILD_A, demo.POSTURE)}


def _prepare(
    rules: list[dict[str, Any]], facts: list[dict[str, Any]], parameter: dict[str, Any] | None = None,
) -> RuleSlice:
    bundle: dict[str, Any] = {"schema": "bundle.v1", "id": "demo.bundle.layers", "version": "v1",
                              "label": "Demo layers", "fact_types": facts}
    members = [(bundle, "fact-type-bundle"), *((r, "computation") for r in rules)]
    if parameter is not None:
        members.append((parameter, "parameter"))
    spec = SliceSpec(
        package_id="demo.package.layers", scope=demo.SCOPE,
        members=tuple((m["id"], "v1", role) for m, role in members),
        roots=tuple((r["id"], "v1") for r in rules),
        input_bindings=tuple({"symbol": ALIAS.get(f["id"], f["id"]), "fact_type": demo._pin(f["id"]),
                              "mode": "optional_default" if "optional_default" in f else "required"} for f in facts),
    )
    return prepare_slice(spec, {(m["id"], "v1"): m for m, _ in members})


def layer_slice() -> RuleSlice:
    rules = list(reversed(demo._rules().values()))
    # The consumer comes first. An absent proof input must not strand it.
    rules.insert(0, demo._rule("demo.rule.consumer", "demo.consumer", requires=[ANY],
                              value={"op": "ref", "name": ANY}))
    return _prepare(rules, demo._fact_types())


@pytest.fixture(scope="module")
def layers() -> RuleSlice:
    return layer_slice()


def act(index: int, kind: str, payload: dict[str, Any]) -> dict[str, Any]:
    return {"schema": "act.v1", "kind": kind, "actor": "demo.user", "act_id": f"demo.act.{index}",
            "at": "2026-01-01T00:00:00Z", "committed_against": index, "payload": payload}


def answer(name: str, value: Any) -> dict[str, Any]:
    return {"finding": {"schema": "finding.v1", "id": f"demo.answer.{name}",
                        "fact_id": fact_id_for(name, (("tax-year", "2025"),)),
                        "basis": "attested", "evidence_ids": [], "value": value}}


def execute(layers: RuleSlice, answers: dict[str, Any]) -> RunResult:
    bundle = next(m for m in layers.members if m["schema"] == "bundle.v1")
    acts = [act(0, "bundle-adoption", {"bundle": bundle})]
    for name, value in answers.items():
        acts.append(act(len(acts), "assertion", answer(name, value)))
    result = run_slice(layers, tuple(acts), "demo.run").forward
    layers.schemas.validate_declared(closing_record(
        record_id="demo.record", run_id=result.run_id, phase="completed", workspace_revision=len(acts),
        governance_pins=[], adoption_pin={"role": "adoption", "id": layers.package["id"], "version": "v1"},
        stop_reason=result.stop_reason, published=[], blocked=result.blocked, dispositions=result.dispositions,
    ))
    return result


@pytest.mark.parametrize("symbol,answers,expected,level", [
    (ALL, {}, "DEPENDENCY_ABSENT", None),
    (ALL, {demo.CHILD_A: "yes"}, "DEPENDENCY_ABSENT", None),
    (ALL, {demo.NODE: "yes"}, "yes", "shortcut"),
    (ALL, {demo.NODE: "no", demo.CHILD_A: "cannot-tell"}, "no", "shortcut"),
    (ALL, {demo.NODE: "no", demo.CHILD_A: "no"}, "no", "shortcut"),
    (ALL, {demo.NODE: "yes", demo.CHILD_A: "no"}, "LAYER_CONFLICT", None),
    (ALL, {demo.NODE: "no", demo.CHILD_A: "yes", demo.LOCAL: "yes"}, "LAYER_CONFLICT", None),
    (ALL, {demo.CHILD_A: "cannot-tell", demo.POSTURE: ON}, "DEPENDENCY_INVALID", None),
    (ALL, {demo.CHILD_A: "cannot-tell", demo.LOCAL: "no"}, "no", "granular"),
    (ALL, {demo.CHILD_A: "yes", demo.LOCAL: "yes"}, "yes", "granular"),
    (ALL, {demo.CHILD_A: "no", demo.POSTURE: ON}, "no", "granular"),
    (ALL, {demo.CHILD_A: "yes", demo.POSTURE: ON}, "yes", "granular"),
    (ALL, {demo.POSTURE: ON}, "yes", "standing_default"),
    (ANY, {demo.SOURCE: "yes"}, "yes", "granular"),
    (ANY, {demo.SOURCE: "no"}, "DEPENDENCY_ABSENT", None),
    (ANY, {demo.SOURCE: "no", demo.POSTURE: ON}, "yes", "granular"),
    (ANY, {demo.SOURCE: "yes", demo.ANY_NODE: "no"}, "LAYER_CONFLICT", None),
    (ANY, {demo.SOURCE: "no", demo.ANY_NODE: "no", demo.POSTURE: ON}, "no", "shortcut"),
    (ANY, {demo.POSTURE: ON}, "yes", "standing_default"),
    (SAME, {demo.LOCAL: "no"}, "no", "granular"),
    (SAME, {demo.LOCAL: "cannot-tell", demo.POSTURE: ON}, "DEPENDENCY_INVALID", None),
    (SAME, {demo.SAME_NODE: "no", demo.LOCAL: "yes"}, "LAYER_CONFLICT", None),
    (SAME, {demo.SAME_NODE: "no", demo.POSTURE: ON}, "no", "shortcut"),
    (SAME, {demo.POSTURE: ON}, "yes", "standing_default"),
    (BARE, {demo.POSTURE: OFF}, "DEPENDENCY_ABSENT", None),
    (BARE, {demo.POSTURE: ON}, "yes", "standing_default"),
    (BARE, {demo.CHILDLESS: "no", demo.POSTURE: ON}, "no", "shortcut"),
])
def test_table(layers: RuleSlice, symbol: str, answers: dict[str, Any], expected: str, level: str | None) -> None:
    result = execute(layers, answers)
    rule = next(r for r in layers.material.rules if r["publishes"] == symbol)
    row = next(r for r in result.dispositions if r["artifact_id"] == rule["id"])
    if level is None:
        assert row["code"] == expected
        assert row["missing"]
        resolution = row["resolution"]
        assert "level" not in resolution
    else:
        finding = next(p.finding for p in result.publications if p.finding["symbol"] == symbol)
        assert finding["id"] == derived_finding_id(finding)
        assert finding["value"] == expected
        resolution = finding["resolution"]
        assert resolution["level"] == level
        if symbol == ANY:
            assert result.symbols["demo.consumer"] == expected
    items = resolution["items"]
    assert [i["source"] for i in items] == sorted([
        resolution["node"], *(c.get("symbol") or c["fact_type"]["id"] for c in rule["layered"]["children"]),
    ])
    pins = {p["id"] for p in row["pins"] if p["role"] == "input"}
    assert pins == {i["finding_id"] for i in items if "finding_id" in i} | (
        {resolution["posture"]["finding_id"]} if "posture" in resolution else set()
    )
    if expected == "LAYER_CONFLICT":
        assert resolution["conflict"]["shortcut"]["finding_id"] == f"demo.answer.{resolution['node']}"
        assert {c["source"] for c in resolution["conflict"]["children"]} == set(row["missing"][1:])


def test_partial_zoom_and_scope_precedence(layers: RuleSlice) -> None:
    def override(default: str, value: str) -> dict[str, Any]:
        return {"default": default, "overrides": [{"scope": "demo-topic", "value": value}]}
    result = execute(layers, {demo.CHILD_A: "yes", demo.POSTURE: override("off", "on")})
    f = next(p.finding for p in result.publications if p.finding["symbol"] == ALL)
    assert f["resolution"]["items"] == [
        {"source": demo.CHILD_A, "provenance": "said", "finding_id": f"demo.answer.{demo.CHILD_A}"},
        {"source": demo.NODE, "provenance": "missing"},
        {"source": SAME, "provenance": "assumed"},
    ]
    assert f["resolution"]["posture"] == {
        "posture": demo.POSTURE, "scope": "demo-topic", "finding_id": f"demo.answer.{demo.POSTURE}",
    }
    result = execute(layers, {demo.POSTURE: override("on", "off"), demo.LOCAL: "yes"})
    assert result.symbols[SAME] == "yes"
    assert ALL not in result.symbols
    assert next(r for r in result.blocked if r["artifact_id"] == demo.RULE_ALL)["missing"] == [demo.NODE, demo.CHILD_A]


def test_conflict_names_only_deciding_children(layers: RuleSlice) -> None:
    result = execute(layers, {demo.NODE: "yes", demo.LOCAL: "no", demo.CHILD_A: "yes"})
    resolution = next(r["resolution"] for r in result.dispositions if r["artifact_id"] == demo.RULE_ALL)
    helper = next(p.finding for p in result.publications if p.finding["symbol"] == SAME)
    assert resolution["conflict"]["children"] == [{"source": SAME, "finding_id": helper["id"]}]
    assert resolution["items"][-1]["provenance"] == "derived"


@pytest.mark.parametrize("via_copy", [False, True])
def test_layered_subjects_bind_only_their_own_answers(via_copy: bool) -> None:
    subject = "demo.statement"
    facts = demo._fact_types() + [demo._fact_type(subject, demo.ANSWER)]
    for fact in facts:
        if fact["id"] in (subject, demo.NODE, demo.CHILD_A, demo.LOCAL, demo.SAME_NODE):
            fact["identity_keys"] = [
                {"name": "statement", "kind": "entity", "entity_kind": subject}, *demo.YEAR_KEY,
            ]
    bundle: dict[str, Any] = {"schema": "bundle.v1", "id": "demo.bundle.scoped", "version": "v1",
              "label": "Demo statement facts", "fact_types": facts}
    rules = [demo._rules()[key] for key in [demo.RULE_ALL, demo.RULE_SAME]]
    if via_copy:
        rules[0]["layered"]["children"][1]["symbol"] = "demo.copy"
        rules.insert(1, demo._rule("demo.rule.copy", "demo.copy", requires=[SAME],
                                   value={"op": "ref", "name": SAME}))
    for rule in rules:
        rule["subject"] = demo._pin(subject)
    layers = prepare_slice(SliceSpec(
        package_id="demo.package.statements", scope=demo.SCOPE,
        members=((bundle["id"], "v1", "fact-type-bundle"),
                 *((r["id"], "v1", "computation") for r in rules)),
        roots=tuple((r["id"], "v1") for r in rules),
        input_bindings=tuple({"symbol": alias, "fact_type": demo._pin(name), "mode": "required"}
                             for name, alias in ALIAS.items()),
    ), {(c["id"], "v1"): c for c in [bundle, *rules]})
    acts = [act(0, "bundle-adoption", {"bundle": bundle}), act(1, "assertion", answer(demo.POSTURE, ON))]
    for key, answers in [
        ("demo.one", {demo.NODE: "yes", demo.CHILD_A: "no"}),
        ("demo.two", {demo.LOCAL: "no"}),
        ("demo.three", {}),
        ("demo.four", {demo.LOCAL: "cannot-tell"}),
    ]:
        acts.append(act(len(acts), "entity-introduced", {"entity": {
            "schema": "entity.v1", "id": key, "label": key, "kind": subject,
        }}))
        for name, value in {subject: "yes", **answers}.items():
            payload = answer(name, value)
            payload["finding"].update(id=f"{key}.{name}", fact_id=fact_id_for(
                name, (("statement", key), ("tax-year", "2025"))))
            acts.append(act(len(acts), "assertion", payload))
    result = run_slice(layers, tuple(acts), "demo.run.scoped").forward
    rows = [r for r in result.dispositions if r["artifact_id"] == demo.RULE_ALL]
    assert len(rows) == 4
    invalid, = [r for r in rows if r.get("code") == "DEPENDENCY_INVALID"]
    assert "demo.four" in invalid["symbol"]
    conflict, = [r for r in rows if r.get("code") == "LAYER_CONFLICT"]
    assert conflict["code"] == "LAYER_CONFLICT"
    assert conflict["resolution"]["conflict"]["shortcut"]["finding_id"] == f"demo.one.{demo.NODE}"
    findings = [p.finding for p in result.publications if p.finding["symbol"].startswith(ALL + "|")]
    assert {f["resolution"]["level"]: f["value"] for f in findings} == {"granular": "no", "standing_default": "yes"}
    for finding in findings:
        assert all("demo.one" not in p["id"] for p in finding["pins"])


@pytest.mark.parametrize("via_helper", [False, True])
def test_return_child_is_not_scoped_to_a_borrowing_without_a_year_key(via_helper: bool) -> None:
    facts = demo._fact_types()
    subject = demo._fact_type("demo.borrowing", demo.ANSWER)
    subject["identity_keys"] = [{"name": "borrowing", "kind": "entity", "entity_kind": "demo.loan"}]
    rule = demo._rules()[demo.RULE_ALL]
    rule["subject"] = demo._pin(subject["id"])
    rule["layered"]["children"] = rule["layered"]["children"][:1]
    rules = [rule]
    if via_helper:
        rules.append(demo._rule("demo.rule.yearly", "demo.yearly", subject=demo._pin(demo.CHILD_A),
                                value={"op": "ref", "name": demo.CHILD_A}))
        rule["layered"]["children"] = [demo._child("demo.yearly", ["yes"], ["no"], symbol=True)]
    layers = _prepare(rules, [*facts, subject])
    bundle = next(m for m in layers.members if m["schema"] == "bundle.v1")
    borrowing = answer(subject["id"], "yes")
    borrowing["finding"]["fact_id"] = fact_id_for(subject["id"], (("borrowing", "demo.loan.1"),))
    acts = (
        act(0, "bundle-adoption", {"bundle": bundle}),
        act(1, "entity-introduced", {"entity": {
            "schema": "entity.v1", "id": "demo.loan.1", "kind": "demo.loan", "label": "Demo loan",
        }}),
        act(2, "assertion", borrowing),
        act(3, "assertion", answer(demo.POSTURE, ON)),
        act(4, "assertion", answer(demo.CHILD_A, "no")),
    )
    publications = run_slice(layers, acts, "demo.run.borrowing").forward.publications
    publication, = [p for p in publications if p.finding["symbol"].startswith(ALL + "|")]
    evidence = (next(p.finding["id"] for p in publications if p.finding["symbol"].startswith("demo.yearly|"))
                if via_helper else f"demo.answer.{demo.CHILD_A}")
    assert publication.finding["value"] == "no"
    assert publication.finding["resolution"]["level"] == "granular"
    assert {p["id"] for p in publication.finding["pins"] if p["role"] == "input"} == {
        "demo.answer.demo.borrowing", evidence,
    }


@pytest.mark.parametrize("scoped", [False, True])
def test_helper_reading_a_declared_default_keeps_explicit_evidence(scoped: bool) -> None:
    flag = "demo.flag"
    parameter: dict[str, Any] = {"schema": "parameter-declaration.v1", "id": "demo.parameter.flag", "version": "v1",
                 "scope": demo.SCOPE, "values": "yes"}
    facts = [*demo._fact_types(), demo._fact_type(
        flag, demo.ANSWER, optional_default={"parameter": demo._pin(parameter["id"])},
    )]
    helper = demo._rule("demo.rule.helper", "demo.helper", requires=[flag, demo.LOCAL],
                        when={"op": "categorical_compare", "cmp": "eq", "left": {"op": "ref", "name": flag},
                              "right": {"op": "category_literal", "fact_type": demo._pin(flag), "value": "yes"}},
                        value={"op": "ref", "name": demo.LOCAL})
    parent = demo._rules()[demo.RULE_SAME]
    parent["layered"]["children"] = [demo._child("demo.helper", ["yes"], ["no"], symbol=True)]
    if scoped:
        parent["subject"] = helper["subject"] = demo._pin(demo.CHILDLESS)
    layers = _prepare([parent, helper], facts, parameter)
    result = execute(layers, {demo.POSTURE: ON, demo.CHILDLESS: "yes", demo.LOCAL: "no"})
    finding, = [p.finding for p in result.publications if p.finding["symbol"].split("|")[0] == SAME]
    assert finding["value"] == "no"
    assert finding["resolution"]["level"] == "granular"
    assert finding["resolution"]["items"][0]["provenance"] == "derived"


@pytest.mark.parametrize("shortcut", [False, True])
def test_helper_cannot_turn_an_assumption_into_explicit_evidence(shortcut: bool) -> None:
    helper = demo._rule("demo.rule.copy", "demo.copy", requires=[SAME], value={"op": "ref", "name": SAME})
    rules = demo._rules()
    parent = rules[demo.RULE_ALL]
    parent["layered"]["children"] = [demo._child("demo.copy", ["yes"], ["no"], symbol=True)]
    layers = _prepare([parent, helper, rules[demo.RULE_SAME]], demo._fact_types())
    result = execute(layers, {demo.POSTURE: ON, **({demo.NODE: "no"} if shortcut else {})})
    finding = next(p.finding for p in result.publications if p.finding["symbol"] == ALL)
    assert finding["value"] == ("no" if shortcut else "yes")
    assert finding["resolution"]["level"] == ("shortcut" if shortcut else "standing_default")
    assert ("posture" in finding["resolution"]) == (not shortcut)


@pytest.mark.parametrize("combine", ["all", "any_proves"])
@pytest.mark.parametrize("posture", [OFF, ON])
@pytest.mark.parametrize("via_copy", [False, True])
@pytest.mark.parametrize("scoped", [False, True])
def test_disagreeing_entity_answers_never_authorize_a_default(
    scoped: bool, via_copy: bool, posture: dict[str, Any], combine: str,
) -> None:
    facts = demo._fact_types()
    answer_fact = demo.LOCAL if via_copy and not scoped else demo.CHILD_A
    for fact in facts:
        if fact["id"] in (demo.CHILDLESS, answer_fact):
            key = "borrowing" if fact["id"] == demo.CHILDLESS else "statement"
            fact["identity_keys"] = [{"name": key, "kind": "entity", "entity_kind": f"demo.{key}"}, *demo.YEAR_KEY]
    rules = demo._rules()
    rule_id = demo.RULE_ALL if combine == "all" else demo.RULE_ANY
    rule = rules[rule_id]
    if scoped:
        rule["subject"] = demo._pin(demo.CHILDLESS)
    fails = ["no"] if combine == "all" else []
    slice_rules = [rule]
    if via_copy:
        ref_name = ALIAS.get(answer_fact, answer_fact)
        copy = demo._rule("demo.rule.copy", "demo.copy", requires=[ref_name],
                          value={"op": "ref", "name": ref_name})
        if scoped:
            copy["subject"] = demo._pin(demo.CHILDLESS)
        slice_rules.append(copy)
        rule["layered"]["children"] = [demo._child("demo.copy", ["yes"], fails, symbol=True)]
    else:
        rule["layered"]["children"] = [demo._child(answer_fact, ["yes"], fails)]
    layers = _prepare(slice_rules, facts)
    bundle = next(m for m in layers.members if m["schema"] == "bundle.v1")
    acts = [act(0, "bundle-adoption", {"bundle": bundle}), act(1, "assertion", answer(demo.POSTURE, posture))]
    statements = []
    loan_fact_id = ""
    for name, key, entity, value in [
        (demo.CHILDLESS, "borrowing", "demo.loan", "yes"),
        (answer_fact, "statement", "demo.first", "yes"),
        (answer_fact, "statement", "demo.second", "no"),
    ]:
        acts.append(act(len(acts), "entity-introduced", {"entity": {
            "schema": "entity.v1", "id": entity, "kind": f"demo.{key}", "label": entity,
        }}))
        payload = answer(name, value)
        fact_id = fact_id_for(name, ((key, entity), ("tax-year", "2025")))
        if key == "statement":
            statements.append(fact_id)
        else:
            loan_fact_id = fact_id
        payload["finding"].update(id=f"{entity}.answer", fact_id=fact_id)
        acts.append(act(len(acts), "assertion", payload))
    result = run_slice(layers, tuple(acts), "demo.run.ambiguous").forward
    assert not result.publications
    blocked = next(r for r in result.dispositions if r["artifact_id"] == rule_id)
    assert blocked["code"] == "DEPENDENCY_INVALID"
    expected_missing = (
        ([loan_fact_id] if scoped else ["demo.copy"]) if via_copy else sorted(statements)
    )
    assert blocked["missing"] == expected_missing
    assert "posture" not in blocked["resolution"]


@pytest.mark.parametrize("via_copy", [False, True])
@pytest.mark.parametrize("posture", [OFF, ON])
@pytest.mark.parametrize("first,second,expected", [
    ("yes", "cannot-tell", "DEPENDENCY_INVALID"),
    ("cannot-tell", "no", "DEPENDENCY_INVALID"),
    (None, "cannot-tell", "DEPENDENCY_INVALID"),
    ("cannot-tell", None, "DEPENDENCY_INVALID"),
    ("cannot-tell", "cannot-tell", "DEPENDENCY_INVALID"),
    ("yes", None, "yes"),
    ("no", None, "no"),
    (None, "yes", "yes"),
    (None, "no", "no"),
])
def test_keyed_helper_siblings_are_classified_before_agreement(
    first: str | None, second: str | None, posture: dict[str, Any], expected: str, via_copy: bool,
) -> None:
    subject = "demo.statement"
    facts = demo._fact_types() + [demo._fact_type(subject, demo.ANSWER)]
    for fact in facts:
        if fact["id"] in (subject, demo.SAME_NODE, demo.LOCAL):
            fact["identity_keys"] = [
                {"name": "statement", "kind": "entity", "entity_kind": subject}, *demo.YEAR_KEY,
            ]
    rules = demo._rules()
    helper, parent = rules[demo.RULE_SAME], rules[demo.RULE_ALL]
    helper["subject"] = demo._pin(subject)
    chain = [helper]
    if via_copy:
        chain.insert(0, demo._rule("demo.rule.copy", "demo.copy", subject=demo._pin(subject),
                                  requires=[SAME], value={"op": "ref", "name": SAME}))
    source = chain[0]["publishes"]
    parent["layered"]["children"] = [demo._child(source, ["yes"], ["no"], symbol=True)]
    layers = _prepare([parent, *chain], facts)
    bundle = next(m for m in layers.members if m["schema"] == "bundle.v1")
    acts = [act(0, "bundle-adoption", {"bundle": bundle}), act(1, "assertion", answer(demo.POSTURE, posture))]
    for key, value in [("demo.b0", first), ("demo.b1", second)]:
        acts.append(act(len(acts), "entity-introduced", {"entity": {
            "schema": "entity.v1", "id": key, "label": key, "kind": subject,
        }}))
        for name, item in [(subject, "yes"), (demo.LOCAL, value)]:
            if item is not None:
                payload = answer(name, item)
                payload["finding"].update(id=f"{key}.{name}", fact_id=fact_id_for(
                    name, (("statement", key), ("tax-year", "2025"))))
                acts.append(act(len(acts), "assertion", payload))
    result = run_slice(layers, tuple(acts), "demo.run.siblings").forward
    row = next(r for r in result.dispositions if r["artifact_id"] == demo.RULE_ALL)
    if expected == "DEPENDENCY_INVALID":
        assert row["code"] == expected
        assert row["missing"] == [
            fact_id_for(subject, (("statement", f"demo.b{i}"), ("tax-year", "2025")))
            for i, item in enumerate((first, second)) if item == "cannot-tell"
        ]
    else:
        f = next(p.finding for p in result.publications if p.finding["symbol"] == ALL)
        explicit_id = "demo.b0" if first else "demo.b1"
        explicit = next(p.finding for p in result.publications if p.finding["symbol"].startswith(source + "|")
                        and explicit_id in p.finding["symbol"])
        assert f["value"] == expected
        assert f["resolution"]["level"] == "granular"
        assert {p["id"] for p in f["pins"] if p["role"] == "input"} == {explicit["id"]}


@pytest.mark.parametrize("posture", [OFF, ON])
def test_invalid_return_helper_cannot_be_defaulted_through_a_copy(posture: dict[str, Any]) -> None:
    rules = demo._rules()
    copy = demo._rule("demo.rule.copy", "demo.copy", requires=[SAME], value={"op": "ref", "name": SAME})
    parent = rules[demo.RULE_ALL]
    parent["layered"]["children"] = [demo._child("demo.copy", ["yes"], ["no"], symbol=True)]
    layers = _prepare([parent, copy, rules[demo.RULE_SAME]], demo._fact_types())
    result = execute(layers, {demo.POSTURE: posture, demo.LOCAL: "cannot-tell"})
    row = next(r for r in result.dispositions if r["artifact_id"] == demo.RULE_ALL)
    assert row["code"] == "DEPENDENCY_INVALID"
    assert row["missing"] == ["demo.copy"]


@pytest.mark.parametrize("via_copy", [False, True])
@pytest.mark.parametrize("posture", [OFF, ON])
@pytest.mark.parametrize("combine,extra,expected,level", [
    ("all", {demo.NODE: "yes"}, "yes", "shortcut"),
    ("all", {demo.NODE: "no"}, "no", "shortcut"),
    ("all", {demo.CHILD_A: "no"}, "no", "granular"),
    ("all", {}, "DEPENDENCY_INVALID", None),
    ("any_proves", {demo.ANY_NODE: "yes"}, "yes", "shortcut"),
    ("any_proves", {demo.ANY_NODE: "no"}, "no", "shortcut"),
    ("any_proves", {demo.SOURCE: "yes"}, "yes", "granular"),
    ("any_proves", {demo.SOURCE: "no"}, "DEPENDENCY_INVALID", None),
])
def test_explicit_answers_override_invalid_return_helper(
    combine: str, extra: dict[str, Any], expected: str, level: str | None,
    posture: dict[str, Any], via_copy: bool,
) -> None:
    rules = demo._rules()
    source = "demo.copy" if via_copy else SAME
    chain = [rules[demo.RULE_SAME]]
    if via_copy:
        chain.insert(0, demo._rule("demo.rule.copy", "demo.copy", requires=[SAME], value={"op": "ref", "name": SAME}))
    if combine == "all":
        rule_id, symbol = demo.RULE_ALL, ALL
        parent = rules[rule_id]
        parent["layered"]["children"] = [
            demo._child(demo.CHILD_A, ["yes"], ["no"]),
            demo._child(source, ["yes"], ["no"], symbol=True),
        ]
        slice_rules = [parent, *chain]
    else:
        rule_id, symbol = demo.RULE_ANY, ANY
        parent = rules[rule_id]
        parent["layered"]["children"] = [
            demo._child(demo.PROOF, [1], [], symbol=True),
            demo._child(source, ["yes"], [], symbol=True),
        ]
        slice_rules = [parent, rules[demo.RULE_PROOF], *chain]
    layers = _prepare(slice_rules, demo._fact_types())
    result = execute(layers, {demo.POSTURE: posture, demo.LOCAL: "cannot-tell", **extra})
    row = next(r for r in result.dispositions if r["artifact_id"] == rule_id)
    if level is None:
        assert row["code"] == expected
        assert row["missing"] == [source]
        assert "posture" not in row["resolution"]
    else:
        finding = next(p.finding for p in result.publications if p.finding["symbol"] == symbol)
        assert finding["value"] == expected
        assert finding["resolution"]["level"] == level
        assert "posture" not in finding["resolution"]


@pytest.mark.parametrize("via_copy", [False, True])
@pytest.mark.parametrize("posture", [OFF, ON])
@pytest.mark.parametrize("extra,expected,level", [
    ({demo.NODE: "yes"}, "yes", "shortcut"),
    ({demo.NODE: "no"}, "no", "shortcut"),
    ({demo.CHILD_A: "no"}, "no", "granular"),
])
def test_explicit_answers_override_invalid_keyed_helper(
    extra: dict[str, Any], expected: str, level: str, posture: dict[str, Any], via_copy: bool,
) -> None:
    subject = "demo.statement"
    facts = demo._fact_types() + [demo._fact_type(subject, demo.ANSWER)]
    for fact in facts:
        if fact["id"] in (subject, demo.SAME_NODE, demo.LOCAL):
            fact["identity_keys"] = [
                {"name": "statement", "kind": "entity", "entity_kind": subject}, *demo.YEAR_KEY,
            ]
    rules = demo._rules()
    helper, parent = rules[demo.RULE_SAME], rules[demo.RULE_ALL]
    helper["subject"] = demo._pin(subject)
    chain = [helper]
    if via_copy:
        chain.insert(0, demo._rule("demo.rule.copy", "demo.copy", subject=demo._pin(subject),
                                  requires=[SAME], value={"op": "ref", "name": SAME}))
    source = chain[0]["publishes"]
    parent["layered"]["children"] = [
        demo._child(demo.CHILD_A, ["yes"], ["no"]),
        demo._child(source, ["yes"], ["no"], symbol=True),
    ]
    layers = _prepare([parent, *chain], facts)
    bundle = next(m for m in layers.members if m["schema"] == "bundle.v1")
    acts = [act(0, "bundle-adoption", {"bundle": bundle}), act(1, "assertion", answer(demo.POSTURE, posture))]
    acts.append(act(len(acts), "entity-introduced", {"entity": {
        "schema": "entity.v1", "id": "demo.b0", "label": "demo.b0", "kind": subject,
    }}))
    for name, item in [(subject, "yes"), (demo.LOCAL, "cannot-tell")]:
        payload = answer(name, item)
        payload["finding"].update(id=f"demo.b0.{name}", fact_id=fact_id_for(
            name, (("statement", "demo.b0"), ("tax-year", "2025"))))
        acts.append(act(len(acts), "assertion", payload))
    for name, value in extra.items():
        acts.append(act(len(acts), "assertion", answer(name, value)))
    result = run_slice(layers, tuple(acts), "demo.run.override-keyed").forward
    finding = next(p.finding for p in result.publications if p.finding["symbol"] == ALL)
    assert finding["value"] == expected
    assert finding["resolution"]["level"] == level
    assert "posture" not in finding["resolution"]


def test_assumed_keyed_child_stays_absent_through_defaultless_parent() -> None:
    subject = "demo.statement"
    facts = demo._fact_types() + [demo._fact_type(subject, demo.ANSWER)]
    for fact in facts:
        if fact["id"] in (subject, demo.SAME_NODE, demo.LOCAL):
            fact["identity_keys"] = [
                {"name": "statement", "kind": "entity", "entity_kind": subject}, *demo.YEAR_KEY,
            ]
    rules = demo._rules()
    leaf, middle, top = rules[demo.RULE_SAME], rules[demo.RULE_ALL], rules[demo.RULE_CHILDLESS]
    leaf["subject"] = demo._pin(subject)
    del middle["layered"]["standing_default"]
    middle["layered"]["children"] = [demo._child(SAME, ["yes"], ["no"], symbol=True)]
    top["layered"]["children"] = [demo._child(ALL, ["yes"], ["no"], symbol=True)]
    layers = _prepare([top, middle, leaf], facts)
    bundle = next(m for m in layers.members if m["schema"] == "bundle.v1")
    stmt = answer(subject, "yes")
    stmt["finding"].update(id="demo.s1.stmt", fact_id=fact_id_for(
        subject, (("statement", "demo.s1"), ("tax-year", "2025"))))
    acts = (
        act(0, "bundle-adoption", {"bundle": bundle}),
        act(1, "entity-introduced", {"entity": {
            "schema": "entity.v1", "id": "demo.s1", "label": "demo.s1", "kind": subject,
        }}),
        act(2, "assertion", stmt),
        act(3, "assertion", answer(demo.POSTURE, ON)),
    )
    result = run_slice(layers, acts, "demo.run.three-level").forward
    mid_row = next(r for r in result.dispositions if r["artifact_id"] == demo.RULE_ALL)
    assert mid_row["code"] == "DEPENDENCY_ABSENT"
    finding = next(p.finding for p in result.publications if p.finding["symbol"] == BARE)
    assert finding["value"] == "yes"
    assert finding["resolution"]["level"] == "standing_default"


@pytest.mark.parametrize("posture", [OFF, ON])
def test_disagreeing_optional_default_cannot_become_explicit_through_helper(posture: dict[str, Any]) -> None:
    flag = "demo.flag"
    parameter: dict[str, Any] = {"schema": "parameter-declaration.v1", "id": "demo.parameter.flag", "version": "v1",
                                 "scope": demo.SCOPE, "values": "yes"}
    flag_fact = demo._fact_type(flag, demo.ANSWER, optional_default={"parameter": demo._pin(parameter["id"])})
    flag_fact["identity_keys"] = [{"name": "statement", "kind": "entity", "entity_kind": "demo.statement"}, *demo.YEAR_KEY]
    copy = demo._rule("demo.rule.copy", "demo.copy", requires=[flag], value={"op": "ref", "name": flag})
    parent = demo._rules()[demo.RULE_ALL]
    parent["layered"]["children"] = [demo._child("demo.copy", ["yes"], ["no"], symbol=True)]
    layers = _prepare([parent, copy], [*demo._fact_types(), flag_fact], parameter)
    bundle = next(m for m in layers.members if m["schema"] == "bundle.v1")
    acts = [act(0, "bundle-adoption", {"bundle": bundle}), act(1, "assertion", answer(demo.POSTURE, posture))]
    for entity, value in [("demo.first", "yes"), ("demo.second", "no")]:
        acts.append(act(len(acts), "entity-introduced", {"entity": {
            "schema": "entity.v1", "id": entity, "kind": "demo.statement", "label": entity,
        }}))
        payload = answer(flag, value)
        payload["finding"].update(id=f"{entity}.flag", fact_id=fact_id_for(
            flag, (("statement", entity), ("tax-year", "2025"))))
        acts.append(act(len(acts), "assertion", payload))
    result = run_slice(layers, tuple(acts), "demo.run.disagreed-default").forward
    row = next(r for r in result.dispositions if r["artifact_id"] == demo.RULE_ALL)
    assert row["code"] == "DEPENDENCY_INVALID"
    assert row["missing"] == ["demo.copy"]
    assert "posture" not in row["resolution"]


def test_subject_scoped_helper_reads_aliased_per_subject_fact() -> None:
    subject = "demo.statement"
    facts = demo._fact_types() + [demo._fact_type(subject, demo.ANSWER)]
    for fact in facts:
        if fact["id"] in (subject, demo.NODE, demo.CHILD_A):
            fact["identity_keys"] = [
                {"name": "statement", "kind": "entity", "entity_kind": subject}, *demo.YEAR_KEY,
            ]
    copy = demo._rule("demo.rule.copy", "demo.copy", subject=demo._pin(subject),
                      requires=[ALIAS[demo.CHILD_A]], value={"op": "ref", "name": ALIAS[demo.CHILD_A]})
    parent = demo._rules()[demo.RULE_ALL]
    parent["subject"] = demo._pin(subject)
    parent["layered"]["children"] = [demo._child("demo.copy", ["yes"], ["no"], symbol=True)]
    layers = _prepare([parent, copy], facts)
    bundle = next(m for m in layers.members if m["schema"] == "bundle.v1")
    acts = [act(0, "bundle-adoption", {"bundle": bundle}), act(1, "assertion", answer(demo.POSTURE, ON))]
    for entity, value in [("demo.s1", "yes"), ("demo.s2", "no"), ("demo.s3", None)]:
        acts.append(act(len(acts), "entity-introduced", {"entity": {
            "schema": "entity.v1", "id": entity, "kind": subject, "label": entity,
        }}))
        for name, item in [(subject, "yes"), (demo.CHILD_A, value)]:
            if item is not None:
                payload = answer(name, item)
                payload["finding"].update(id=f"{entity}.{name}", fact_id=fact_id_for(
                    name, (("statement", entity), ("tax-year", "2025"))))
                acts.append(act(len(acts), "assertion", payload))
    result = run_slice(layers, tuple(acts), "demo.run.aliased-subject").forward
    by_entity = {
        p.finding["symbol"].split("statement=")[1].split(",")[0]: (p.finding["value"], p.finding["resolution"]["level"])
        for p in result.publications if p.finding["symbol"].startswith(ALL + "|")
    }
    assert by_entity == {
        "demo.s1": ("yes", "granular"),
        "demo.s2": ("no", "granular"),
        "demo.s3": ("yes", "standing_default"),
    }


def test_disagreeing_shortcut_answers_block_invalid_even_with_deciding_child() -> None:
    facts = demo._fact_types()
    for fact in facts:
        if fact["id"] == demo.NODE:
            fact["identity_keys"] = [{"name": "statement", "kind": "entity", "entity_kind": "demo.statement"}, *demo.YEAR_KEY]
    rule = demo._rules()[demo.RULE_ALL]
    rule["layered"]["children"] = rule["layered"]["children"][:1]
    layers = _prepare([rule], facts)
    bundle = next(m for m in layers.members if m["schema"] == "bundle.v1")
    acts = [
        act(0, "bundle-adoption", {"bundle": bundle}),
        act(1, "assertion", answer(demo.POSTURE, ON)),
        act(2, "assertion", answer(demo.CHILD_A, "no")),
    ]
    statements = []
    for entity, value in [("demo.first", "yes"), ("demo.second", "no")]:
        acts.append(act(len(acts), "entity-introduced", {"entity": {
            "schema": "entity.v1", "id": entity, "kind": "demo.statement", "label": entity,
        }}))
        payload = answer(demo.NODE, value)
        fact_id = fact_id_for(demo.NODE, (("statement", entity), ("tax-year", "2025")))
        statements.append(fact_id)
        payload["finding"].update(id=f"{entity}.node", fact_id=fact_id)
        acts.append(act(len(acts), "assertion", payload))
    result = run_slice(layers, tuple(acts), "demo.run.bad-shortcut").forward
    assert not result.publications
    blocked, = result.dispositions
    assert blocked["code"] == "DEPENDENCY_INVALID"
    assert blocked["missing"] == sorted(statements)
    assert "posture" not in blocked["resolution"]


def test_explicit_keyed_row_through_return_helper_blocks_invalid() -> None:
    subject = "demo.statement"
    facts = demo._fact_types() + [demo._fact_type(subject, demo.ANSWER)]
    for fact in facts:
        if fact["id"] in (subject, demo.SAME_NODE, demo.LOCAL):
            fact["identity_keys"] = [
                {"name": "statement", "kind": "entity", "entity_kind": subject}, *demo.YEAR_KEY,
            ]
    rules = demo._rules()
    leaf, top = rules[demo.RULE_SAME], rules[demo.RULE_CHILDLESS]
    leaf["subject"] = demo._pin(subject)
    mid = demo._rule("demo.rule.mid", "demo.mid", requires=[SAME], value={"op": "ref", "name": SAME})
    top["layered"]["children"] = [demo._child("demo.mid", ["yes"], ["no"], symbol=True)]
    layers = _prepare([top, mid, leaf], facts)
    bundle = next(m for m in layers.members if m["schema"] == "bundle.v1")
    acts = [
        act(0, "bundle-adoption", {"bundle": bundle}),
        act(1, "entity-introduced", {"entity": {
            "schema": "entity.v1", "id": "demo.s1", "label": "demo.s1", "kind": subject,
        }}),
        act(2, "assertion", answer(demo.POSTURE, ON)),
    ]
    for name, value in [(subject, "yes"), (demo.LOCAL, "no")]:
        payload = answer(name, value)
        payload["finding"].update(id=f"demo.s1.{name}", fact_id=fact_id_for(
            name, (("statement", "demo.s1"), ("tax-year", "2025"))))
        acts.append(act(len(acts), "assertion", payload))
    result = run_slice(layers, tuple(acts), "demo.run.explicit-keyed-mid").forward
    row = next(r for r in result.dispositions if r["artifact_id"] == demo.RULE_CHILDLESS)
    assert row["code"] == "DEPENDENCY_INVALID"
    assert row["missing"] == ["demo.mid"]
    assert "posture" not in row["resolution"]


@pytest.mark.parametrize("posture", [OFF, ON])
def test_disagreeing_optional_default_in_helper_guard_blocks_invalid(posture: dict[str, Any]) -> None:
    flag = "demo.flag"
    parameter: dict[str, Any] = {"schema": "parameter-declaration.v1", "id": "demo.parameter.flag", "version": "v1",
                                 "scope": demo.SCOPE, "values": "no"}
    flag_fact = demo._fact_type(flag, demo.ANSWER, optional_default={"parameter": demo._pin(parameter["id"])})
    flag_fact["identity_keys"] = [{"name": "statement", "kind": "entity", "entity_kind": "demo.statement"}, *demo.YEAR_KEY]
    copy = demo._rule(
        "demo.rule.copy", "demo.copy", requires=[flag],
        when={"op": "categorical_compare", "cmp": "eq", "left": {"op": "ref", "name": flag},
              "right": {"op": "category_literal", "fact_type": demo._pin(flag), "value": "yes"}},
        value={"op": "ref", "name": flag},
    )
    parent = demo._rules()[demo.RULE_ALL]
    parent["layered"]["children"] = [demo._child("demo.copy", ["yes"], ["no"], symbol=True)]
    layers = _prepare([parent, copy], [*demo._fact_types(), flag_fact], parameter)
    bundle = next(m for m in layers.members if m["schema"] == "bundle.v1")
    acts = [act(0, "bundle-adoption", {"bundle": bundle}), act(1, "assertion", answer(demo.POSTURE, posture))]
    for entity, value in [("demo.first", "yes"), ("demo.second", "no")]:
        acts.append(act(len(acts), "entity-introduced", {"entity": {
            "schema": "entity.v1", "id": entity, "kind": "demo.statement", "label": entity,
        }}))
        payload = answer(flag, value)
        payload["finding"].update(id=f"{entity}.flag", fact_id=fact_id_for(
            flag, (("statement", entity), ("tax-year", "2025"))))
        acts.append(act(len(acts), "assertion", payload))
    result = run_slice(layers, tuple(acts), "demo.run.disagreed-guard").forward
    row = next(r for r in result.dispositions if r["artifact_id"] == demo.RULE_ALL)
    assert row["code"] == "DEPENDENCY_INVALID"
    assert row["missing"] == ["demo.copy"]
    assert "posture" not in row["resolution"]


def test_inapplicable_guard_with_disagreed_default_yields_to_applied_sibling_producer() -> None:
    flag = "demo.flag"
    parameter: dict[str, Any] = {"schema": "parameter-declaration.v1", "id": "demo.parameter.flag", "version": "v1",
                                 "scope": demo.SCOPE, "values": "no"}
    flag_fact = demo._fact_type(flag, demo.ANSWER, optional_default={"parameter": demo._pin(parameter["id"])})
    flag_fact["identity_keys"] = [{"name": "statement", "kind": "entity", "entity_kind": "demo.statement"}, *demo.YEAR_KEY]
    copy_a = demo._rule(
        "demo.rule.copy-a", "demo.copy", requires=[flag],
        when={"op": "categorical_compare", "cmp": "eq", "left": {"op": "ref", "name": flag},
              "right": {"op": "category_literal", "fact_type": demo._pin(flag), "value": "yes"}},
        value={"op": "ref", "name": flag},
    )
    copy_b = demo._rule(
        "demo.rule.copy-b", "demo.copy", requires=[demo.SOURCE],
        when={"op": "categorical_compare", "cmp": "eq", "left": {"op": "ref", "name": demo.SOURCE},
              "right": {"op": "category_literal", "fact_type": demo._pin(demo.SOURCE), "value": "yes"}},
        value={"op": "category_literal", "fact_type": demo._pin(demo.LOCAL), "value": "no"},
    )
    parent = demo._rules()[demo.RULE_ALL]
    parent["layered"]["children"] = [demo._child("demo.copy", ["yes"], ["no"], symbol=True)]
    facts = [*demo._fact_types(), flag_fact]
    bundle: dict[str, Any] = {"schema": "bundle.v1", "id": "demo.bundle.layers", "version": "v1",
                              "label": "Demo layers", "fact_types": facts}
    members = [(bundle, "fact-type-bundle"), (parameter, "parameter"),
               *((r, "computation") for r in (parent, copy_a, copy_b))]
    package: dict[str, Any] = {
        "schema": "artifact-package.v1", "id": "demo.package.layers", "version": "v1",
        "scope": demo.SCOPE,
        "members": [{"id": m["id"], "version": "v1", "role": role, "schema": m["schema"]} for m, role in members],
        "admitted_schemas": sorted({m["schema"] for m, _ in members}),
        "entrypoints": [{"id": r["id"], "version": "v1"} for r in (parent, copy_a, copy_b)],
        "input_bindings": [{"symbol": ALIAS.get(f["id"], f["id"]), "fact_type": demo._pin(f["id"]),
                            "mode": "optional_default" if "optional_default" in f else "required"} for f in facts],
        "composition_obligations": [],
        "conflict_semantics": [{"symbol": "demo.copy", "selected_producer": {"id": "demo.rule.copy-a", "version": "v1"}}],
    }
    package["package_checksum"] = package_instance_checksum(package)
    schemas = DerivationSchemas()
    validation = validate_package(package, {(m["id"], "v1"): m for m, _ in members}, schemas)
    layers = slice_from_validation(package, validation)
    acts = [
        act(0, "bundle-adoption", {"bundle": bundle}),
        act(1, "assertion", answer(demo.POSTURE, ON)),
        act(2, "assertion", answer(demo.SOURCE, "yes")),
    ]
    for entity, value in [("demo.first", "yes"), ("demo.second", "no")]:
        acts.append(act(len(acts), "entity-introduced", {"entity": {
            "schema": "entity.v1", "id": entity, "kind": "demo.statement", "label": entity,
        }}))
        payload = answer(flag, value)
        payload["finding"].update(id=f"{entity}.flag", fact_id=fact_id_for(
            flag, (("statement", entity), ("tax-year", "2025"))))
        acts.append(act(len(acts), "assertion", payload))
    result = run_slice(layers, tuple(acts), "demo.run.sibling-applied").forward
    finding = next(p.finding for p in result.publications if p.finding["symbol"] == ALL)
    assert finding["value"] == "no"
    assert finding["resolution"]["level"] == "granular"
    assert "posture" not in finding["resolution"]


def test_assumed_and_disagreed_keyed_row_blocks_through_return_helper() -> None:
    subject = "demo.statement"
    flag = "demo.flag"
    parameter: dict[str, Any] = {"schema": "parameter-declaration.v1", "id": "demo.parameter.flag", "version": "v1",
                                 "scope": demo.SCOPE, "values": "yes"}
    flag_fact = demo._fact_type(flag, demo.ANSWER, optional_default={"parameter": demo._pin(parameter["id"])})
    flag_fact["identity_keys"] = [{"name": "statement", "kind": "entity", "entity_kind": subject}, *demo.YEAR_KEY]
    facts = demo._fact_types() + [demo._fact_type(subject, demo.ANSWER), flag_fact]
    for fact in facts:
        if fact["id"] in (subject, demo.SAME_NODE, demo.LOCAL):
            fact["identity_keys"] = [
                {"name": "statement", "kind": "entity", "entity_kind": subject}, *demo.YEAR_KEY,
            ]
    rules = demo._rules()
    leaf, top = rules[demo.RULE_SAME], rules[demo.RULE_CHILDLESS]
    leaf["subject"] = demo._pin(subject)
    helper = demo._rule("demo.rule.h", "demo.h", requires=[flag], value={"op": "ref", "name": flag})
    copy = demo._rule(
        "demo.rule.copy", "demo.copy", subject=demo._pin(subject), requires=["demo.h", SAME],
        when={"op": "categorical_compare", "cmp": "eq", "left": {"op": "ref", "name": "demo.h"},
              "right": {"op": "category_literal", "fact_type": demo._pin(flag), "value": "yes"}},
        value={"op": "ref", "name": SAME},
    )
    mid = demo._rule("demo.rule.mid", "demo.mid", requires=["demo.copy"], value={"op": "ref", "name": "demo.copy"})
    top["layered"]["children"] = [demo._child("demo.mid", ["yes"], ["no"], symbol=True)]
    layers = _prepare([top, mid, copy, helper, leaf], facts, parameter)
    bundle = next(m for m in layers.members if m["schema"] == "bundle.v1")
    acts = [act(0, "bundle-adoption", {"bundle": bundle}), act(1, "assertion", answer(demo.POSTURE, ON))]
    for entity, value in [("demo.first", "yes"), ("demo.second", "no")]:
        acts.append(act(len(acts), "entity-introduced", {"entity": {
            "schema": "entity.v1", "id": entity, "kind": subject, "label": entity,
        }}))
        for name, item in [(subject, "yes"), (flag, value)]:
            payload = answer(name, item)
            payload["finding"].update(id=f"{entity}.{name}", fact_id=fact_id_for(
                name, (("statement", entity), ("tax-year", "2025"))))
            acts.append(act(len(acts), "assertion", payload))
    result = run_slice(layers, tuple(acts), "demo.run.assumed-disagreed").forward
    row = next(r for r in result.dispositions if r["artifact_id"] == demo.RULE_CHILDLESS)
    assert row["code"] == "DEPENDENCY_INVALID"
    assert row["missing"] == ["demo.mid"]
    assert "posture" not in row["resolution"]


@pytest.mark.parametrize("posture", [OFF, ON])
@pytest.mark.parametrize("via_mid", [False, True])
@pytest.mark.parametrize("scoped", [False, True])
def test_inapplicable_guard_with_disagreed_default_does_not_yield_to_assumed_sibling(
    scoped: bool, via_mid: bool, posture: dict[str, Any],
) -> None:
    flag = "demo.flag"
    parameter: dict[str, Any] = {"schema": "parameter-declaration.v1", "id": "demo.parameter.flag", "version": "v1",
                                 "scope": demo.SCOPE, "values": "no"}
    flag_fact = demo._fact_type(flag, demo.ANSWER, optional_default={"parameter": demo._pin(parameter["id"])})
    flag_fact["identity_keys"] = [{"name": "statement", "kind": "entity", "entity_kind": "demo.statement"}, *demo.YEAR_KEY]
    facts = [*demo._fact_types(), flag_fact]
    if scoped:
        for fact in facts:
            if fact["id"] == demo.CHILDLESS:
                fact["identity_keys"] = [{"name": "borrowing", "kind": "entity", "entity_kind": "demo.borrowing"}, *demo.YEAR_KEY]
    rules = demo._rules()
    copy_a = demo._rule(
        "demo.rule.copy-a", "demo.copy", requires=[flag],
        when={"op": "categorical_compare", "cmp": "eq", "left": {"op": "ref", "name": flag},
              "right": {"op": "category_literal", "fact_type": demo._pin(flag), "value": "yes"}},
        value={"op": "ref", "name": flag},
    )
    copy_b = demo._rule("demo.rule.copy-b", "demo.copy", requires=[SAME], value={"op": "ref", "name": SAME})
    parent = rules[demo.RULE_ALL]
    rule_list = [parent, copy_a, copy_b, rules[demo.RULE_SAME]]
    child_symbol = "demo.copy"
    if via_mid:
        mid = demo._rule("demo.rule.mid", "demo.mid", requires=["demo.copy"], value={"op": "ref", "name": "demo.copy"})
        if scoped:
            mid["subject"] = demo._pin(demo.CHILDLESS)
        rule_list.insert(1, mid)
        child_symbol = "demo.mid"
    if scoped:
        copy_a["subject"] = copy_b["subject"] = parent["subject"] = demo._pin(demo.CHILDLESS)
    parent["layered"]["children"] = [demo._child(child_symbol, ["yes"], ["no"], symbol=True)]
    bundle: dict[str, Any] = {"schema": "bundle.v1", "id": "demo.bundle.layers", "version": "v1",
                              "label": "Demo layers", "fact_types": facts}
    members = [(bundle, "fact-type-bundle"), (parameter, "parameter"), *((r, "computation") for r in rule_list)]
    package: dict[str, Any] = {
        "schema": "artifact-package.v1", "id": "demo.package.layers", "version": "v1",
        "scope": demo.SCOPE,
        "members": [{"id": m["id"], "version": "v1", "role": role, "schema": m["schema"]} for m, role in members],
        "admitted_schemas": sorted({m["schema"] for m, _ in members}),
        "entrypoints": [{"id": r["id"], "version": "v1"} for r in rule_list],
        "input_bindings": [{"symbol": ALIAS.get(f["id"], f["id"]), "fact_type": demo._pin(f["id"]),
                            "mode": "optional_default" if "optional_default" in f else "required"} for f in facts],
        "composition_obligations": [],
        "conflict_semantics": [{"symbol": "demo.copy", "selected_producer": {"id": "demo.rule.copy-a", "version": "v1"}}],
    }
    package["package_checksum"] = package_instance_checksum(package)
    schemas = DerivationSchemas()
    validation = validate_package(package, {(m["id"], "v1"): m for m, _ in members}, schemas)
    layers = slice_from_validation(package, validation)
    acts = [act(0, "bundle-adoption", {"bundle": bundle}), act(1, "assertion", answer(demo.POSTURE, posture))]
    loan_fact_id = ""
    if scoped:
        acts.append(act(len(acts), "entity-introduced", {"entity": {
            "schema": "entity.v1", "id": "demo.loan", "kind": "demo.borrowing", "label": "demo.loan",
        }}))
        loan_payload = answer(demo.CHILDLESS, "yes")
        loan_fact_id = fact_id_for(demo.CHILDLESS, (("borrowing", "demo.loan"), ("tax-year", "2025")))
        loan_payload["finding"].update(id="demo.loan.answer", fact_id=loan_fact_id)
        acts.append(act(len(acts), "assertion", loan_payload))
    for entity, value in [("demo.first", "yes"), ("demo.second", "no")]:
        acts.append(act(len(acts), "entity-introduced", {"entity": {
            "schema": "entity.v1", "id": entity, "kind": "demo.statement", "label": entity,
        }}))
        payload = answer(flag, value)
        payload["finding"].update(id=f"{entity}.flag", fact_id=fact_id_for(
            flag, (("statement", entity), ("tax-year", "2025"))))
        acts.append(act(len(acts), "assertion", payload))
    result = run_slice(layers, tuple(acts), "demo.run.sibling-assumed").forward
    row = next(r for r in result.dispositions if r["artifact_id"] == demo.RULE_ALL)
    assert row["code"] == "DEPENDENCY_INVALID"
    assert row["missing"] == ([loan_fact_id] if scoped else [child_symbol])
    assert "posture" not in row["resolution"]


@pytest.mark.parametrize("posture", [OFF, ON])
def test_unsettled_blocked_sibling_on_disagreeing_input_blocks_through_assumed_mid(posture: dict[str, Any]) -> None:
    flag = "demo.flag"
    flag_fact = demo._fact_type(flag, demo.ANSWER)
    flag_fact["identity_keys"] = [{"name": "statement", "kind": "entity", "entity_kind": "demo.statement"}, *demo.YEAR_KEY]
    rules = demo._rules()
    copy_a = demo._rule("demo.rule.copy-a", "demo.copy", requires=[flag], value={"op": "ref", "name": flag})
    copy_b = demo._rule("demo.rule.copy-b", "demo.copy", requires=[SAME], value={"op": "ref", "name": SAME})
    mid = demo._rule("demo.rule.mid", "demo.mid", requires=["demo.copy"], value={"op": "ref", "name": "demo.copy"})
    parent = rules[demo.RULE_ALL]
    parent["layered"]["children"] = [demo._child("demo.mid", ["yes"], ["no"], symbol=True)]
    facts = [*demo._fact_types(), flag_fact]
    bundle: dict[str, Any] = {"schema": "bundle.v1", "id": "demo.bundle.layers", "version": "v1",
                              "label": "Demo layers", "fact_types": facts}
    rule_list = [parent, mid, copy_a, copy_b, rules[demo.RULE_SAME]]
    members = [(bundle, "fact-type-bundle"), *((r, "computation") for r in rule_list)]
    package: dict[str, Any] = {
        "schema": "artifact-package.v1", "id": "demo.package.layers", "version": "v1",
        "scope": demo.SCOPE,
        "members": [{"id": m["id"], "version": "v1", "role": role, "schema": m["schema"]} for m, role in members],
        "admitted_schemas": sorted({m["schema"] for m, _ in members}),
        "entrypoints": [{"id": r["id"], "version": "v1"} for r in rule_list],
        "input_bindings": [{"symbol": ALIAS.get(f["id"], f["id"]), "fact_type": demo._pin(f["id"]),
                            "mode": "required"} for f in facts],
        "composition_obligations": [],
        "conflict_semantics": [{"symbol": "demo.copy", "selected_producer": {"id": "demo.rule.copy-a", "version": "v1"}}],
    }
    package["package_checksum"] = package_instance_checksum(package)
    schemas = DerivationSchemas()
    validation = validate_package(package, {(m["id"], "v1"): m for m, _ in members}, schemas)
    layers = slice_from_validation(package, validation)
    acts = [act(0, "bundle-adoption", {"bundle": bundle}), act(1, "assertion", answer(demo.POSTURE, posture))]
    for entity, value in [("demo.first", "yes"), ("demo.second", "no")]:
        acts.append(act(len(acts), "entity-introduced", {"entity": {
            "schema": "entity.v1", "id": entity, "kind": "demo.statement", "label": entity,
        }}))
        payload = answer(flag, value)
        payload["finding"].update(id=f"{entity}.flag", fact_id=fact_id_for(
            flag, (("statement", entity), ("tax-year", "2025"))))
        acts.append(act(len(acts), "assertion", payload))
    result = run_slice(layers, tuple(acts), "demo.run.unsettled-sibling").forward
    row = next(r for r in result.dispositions if r["artifact_id"] == demo.RULE_ALL)
    assert row["code"] == "DEPENDENCY_INVALID"
    assert row["missing"] == ["demo.mid"]
    assert "posture" not in row["resolution"]


@pytest.mark.parametrize("reverse_order", [False, True])
def test_blocked_alternative_does_not_taint_explicit_sibling_regardless_of_order(reverse_order: bool) -> None:
    rules = demo._rules()
    copy_a = rules[demo.RULE_SAME]
    copy_a["publishes"] = "demo.copy"
    copy_b = demo._rule(
        "demo.rule.copy-b", "demo.copy", requires=[demo.SOURCE],
        when={"op": "categorical_compare", "cmp": "eq", "left": {"op": "ref", "name": demo.SOURCE},
              "right": {"op": "category_literal", "fact_type": demo._pin(demo.SOURCE), "value": "yes"}},
        value={"op": "category_literal", "fact_type": demo._pin(demo.LOCAL), "value": "yes"},
    )
    assumed_leaf = demo._rules()[demo.RULE_CHILDLESS]
    mid = demo._rule(
        "demo.rule.mid", "demo.mid", requires=["demo.copy", BARE],
        when={"op": "categorical_compare", "cmp": "eq", "left": {"op": "ref", "name": "demo.copy"},
              "right": {"op": "category_literal", "fact_type": demo._pin(demo.LOCAL), "value": "yes"}},
        value={"op": "ref", "name": BARE},
    )
    parent = rules[demo.RULE_ALL]
    parent["layered"]["children"] = [demo._child("demo.mid", ["yes"], ["no"], symbol=True)]
    siblings = [copy_b, copy_a] if reverse_order else [copy_a, copy_b]
    rule_list = [parent, mid, *siblings, assumed_leaf]
    facts = demo._fact_types()
    bundle: dict[str, Any] = {"schema": "bundle.v1", "id": "demo.bundle.layers", "version": "v1",
                              "label": "Demo layers", "fact_types": facts}
    members = [(bundle, "fact-type-bundle"), *((r, "computation") for r in rule_list)]
    package: dict[str, Any] = {
        "schema": "artifact-package.v1", "id": "demo.package.layers", "version": "v1",
        "scope": demo.SCOPE,
        "members": [{"id": m["id"], "version": "v1", "role": role, "schema": m["schema"]} for m, role in members],
        "admitted_schemas": sorted({m["schema"] for m, _ in members}),
        "entrypoints": [{"id": r["id"], "version": "v1"} for r in rule_list],
        "input_bindings": [{"symbol": ALIAS.get(f["id"], f["id"]), "fact_type": demo._pin(f["id"]),
                            "mode": "required"} for f in facts],
        "composition_obligations": [],
        "conflict_semantics": [{"symbol": "demo.copy", "selected_producer": {"id": copy_a["id"], "version": "v1"}}],
    }
    package["package_checksum"] = package_instance_checksum(package)
    schemas = DerivationSchemas()
    validation = validate_package(package, {(m["id"], "v1"): m for m, _ in members}, schemas)
    layers = slice_from_validation(package, validation)
    result = execute(layers, {demo.POSTURE: ON, demo.LOCAL: "cannot-tell", demo.SOURCE: "yes"})
    finding = next(p.finding for p in result.publications if p.finding["symbol"] == ALL)
    assert finding["value"] == "yes"
    assert finding["resolution"]["level"] == "standing_default"


@pytest.mark.parametrize("has_subject", [False, True])
@pytest.mark.parametrize("reverse_order", [False, True])
def test_subject_scoped_alternative_with_explicit_requirement_does_not_false_block(
    reverse_order: bool, has_subject: bool,
) -> None:
    flag = "demo.flag"
    flag_fact = demo._fact_type(flag, demo.ANSWER)
    flag_fact["identity_keys"] = [{"name": "statement", "kind": "entity", "entity_kind": "demo.statement"}, *demo.YEAR_KEY]
    facts = [*demo._fact_types(), flag_fact]
    for fact in facts:
        if fact["id"] == demo.CHILDLESS:
            fact["identity_keys"] = [{"name": "borrowing", "kind": "entity", "entity_kind": "demo.borrowing"}, *demo.YEAR_KEY]
    rules = demo._rules()
    x1 = demo._rule("demo.rule.x1", "demo.x", requires=[flag], value={"op": "ref", "name": flag})
    x2 = demo._rule("demo.rule.x2", "demo.x", requires=[demo.SOURCE], value={"op": "ref", "name": demo.SOURCE})
    copy_a = demo._rule("demo.rule.copy-a", "demo.copy", subject=demo._pin(demo.CHILDLESS),
                        requires=["demo.x"], value={"op": "ref", "name": "demo.x"})
    copy_b = demo._rule("demo.rule.copy-b", "demo.copy", requires=[SAME], value={"op": "ref", "name": SAME})
    mid = demo._rule("demo.rule.mid", "demo.mid", requires=["demo.copy"], value={"op": "ref", "name": "demo.copy"})
    parent = rules[demo.RULE_ALL]
    parent["layered"]["children"] = [demo._child("demo.mid", ["yes"], ["no"], symbol=True)]
    rule_list = [parent, mid, copy_a, copy_b, x1, x2, rules[demo.RULE_SAME]]
    if reverse_order:
        rule_list = list(reversed(rule_list))
    bundle: dict[str, Any] = {"schema": "bundle.v1", "id": "demo.bundle.layers", "version": "v1",
                              "label": "Demo layers", "fact_types": facts}
    members = [(bundle, "fact-type-bundle"), *((r, "computation") for r in rule_list)]
    package: dict[str, Any] = {
        "schema": "artifact-package.v1", "id": "demo.package.layers", "version": "v1",
        "scope": demo.SCOPE,
        "members": [{"id": m["id"], "version": "v1", "role": role, "schema": m["schema"]} for m, role in members],
        "admitted_schemas": sorted({m["schema"] for m, _ in members}),
        "entrypoints": [{"id": r["id"], "version": "v1"} for r in rule_list],
        "input_bindings": [{"symbol": ALIAS.get(f["id"], f["id"]), "fact_type": demo._pin(f["id"]),
                            "mode": "required"} for f in facts],
        "composition_obligations": [],
        "conflict_semantics": [
            {"symbol": "demo.x", "selected_producer": {"id": "demo.rule.x1", "version": "v1"}},
            {"symbol": "demo.copy", "selected_producer": {"id": "demo.rule.copy-a", "version": "v1"}},
        ],
    }
    package["package_checksum"] = package_instance_checksum(package)
    schemas = DerivationSchemas()
    validation = validate_package(package, {(m["id"], "v1"): m for m, _ in members}, schemas)
    layers = slice_from_validation(package, validation)
    acts = [
        act(0, "bundle-adoption", {"bundle": bundle}),
        act(1, "assertion", answer(demo.POSTURE, ON)),
        act(2, "assertion", answer(demo.SOURCE, "yes")),
    ]
    if has_subject:
        acts.append(act(len(acts), "entity-introduced", {"entity": {
            "schema": "entity.v1", "id": "demo.loan", "kind": "demo.borrowing", "label": "demo.loan",
        }}))
        loan_payload = answer(demo.CHILDLESS, "yes")
        loan_payload["finding"].update(
            id="demo.loan.answer",
            fact_id=fact_id_for(demo.CHILDLESS, (("borrowing", "demo.loan"), ("tax-year", "2025"))),
        )
        acts.append(act(len(acts), "assertion", loan_payload))
    for entity, value in [("demo.first", "yes"), ("demo.second", "no")]:
        acts.append(act(len(acts), "entity-introduced", {"entity": {
            "schema": "entity.v1", "id": entity, "kind": "demo.statement", "label": entity,
        }}))
        payload = answer(flag, value)
        payload["finding"].update(id=f"{entity}.flag", fact_id=fact_id_for(
            flag, (("statement", entity), ("tax-year", "2025"))))
        acts.append(act(len(acts), "assertion", payload))
    result = run_slice(layers, tuple(acts), "demo.run.explicit-x2").forward
    finding = next(p.finding for p in result.publications if p.finding["symbol"] == ALL)
    assert finding["value"] == "yes"
    assert finding["resolution"]["level"] == "standing_default"


@pytest.mark.parametrize("variant", ["guard_disagreed_default", "subject_scoped_disagreed", "layered_invalid"])
@pytest.mark.parametrize("copy_a_last", [False, True])
def test_transitive_unsettled_siblings_settle_before_parent_in_any_order(
    variant: str, copy_a_last: bool,
) -> None:
    flag = "demo.flag"
    parameter: dict[str, Any] | None = None
    flag_extra: dict[str, Any] = {}
    if variant == "guard_disagreed_default":
        parameter = {"schema": "parameter-declaration.v1", "id": "demo.parameter.flag", "version": "v1",
                     "scope": demo.SCOPE, "values": "no"}
        flag_extra = {"optional_default": {"parameter": demo._pin(parameter["id"])}}
    flag_fact = demo._fact_type(flag, demo.ANSWER, **flag_extra)
    flag_fact["identity_keys"] = [{"name": "statement", "kind": "entity", "entity_kind": "demo.statement"}, *demo.YEAR_KEY]
    facts = [*demo._fact_types(), flag_fact]
    if variant == "subject_scoped_disagreed":
        for fact in facts:
            if fact["id"] == demo.CHILDLESS:
                fact["identity_keys"] = [{"name": "borrowing", "kind": "entity", "entity_kind": "demo.borrowing"}, *demo.YEAR_KEY]
    rules = demo._rules()
    same_rule = rules[demo.RULE_SAME]
    if variant == "guard_disagreed_default":
        copy_a = demo._rule(
            "demo.rule.copy-a", "demo.copy", requires=[flag],
            when={"op": "categorical_compare", "cmp": "eq", "left": {"op": "ref", "name": flag},
                  "right": {"op": "category_literal", "fact_type": demo._pin(flag), "value": "yes"}},
            value={"op": "ref", "name": flag},
        )
    elif variant == "subject_scoped_disagreed":
        copy_a = demo._rule("demo.rule.copy-a", "demo.copy", subject=demo._pin(demo.CHILDLESS),
                            requires=[flag], value={"op": "ref", "name": flag})
    else:
        copy_a = demo._rule("demo.rule.copy-a", "demo.copy", layered={
            "node": demo._node(demo.CHILDLESS, ["yes"], ["no"]),
            "children": [demo._child(demo.CHILD_A, ["yes"], ["no"])],
            "combine": "all",
            "standing_default": demo._default(),
            "left_with_person": [],
        })
    copy_b = demo._rule("demo.rule.copy-b", "demo.copy", requires=[SAME], value={"op": "ref", "name": SAME})
    mid = demo._rule("demo.rule.mid", "demo.mid", requires=["demo.copy"], value={"op": "ref", "name": "demo.copy"})
    parent = rules[demo.RULE_ALL]
    parent["layered"]["children"] = [demo._child("demo.mid", ["yes"], ["no"], symbol=True)]
    rule_list = (
        [same_rule, copy_b, mid, parent, copy_a]
        if copy_a_last
        else [copy_a, same_rule, copy_b, mid, parent]
    )
    bundle: dict[str, Any] = {"schema": "bundle.v1", "id": "demo.bundle.layers", "version": "v1",
                              "label": "Demo layers", "fact_types": facts}
    members = [(bundle, "fact-type-bundle"), *((r, "computation") for r in rule_list)]
    if parameter is not None:
        members.append((parameter, "parameter"))
    package: dict[str, Any] = {
        "schema": "artifact-package.v1", "id": "demo.package.layers", "version": "v1",
        "scope": demo.SCOPE,
        "members": [{"id": m["id"], "version": "v1", "role": role, "schema": m["schema"]} for m, role in members],
        "admitted_schemas": sorted({m["schema"] for m, _ in members}),
        "entrypoints": [{"id": r["id"], "version": "v1"} for r in rule_list],
        "input_bindings": [{"symbol": ALIAS.get(f["id"], f["id"]), "fact_type": demo._pin(f["id"]),
                            "mode": "optional_default" if "optional_default" in f else "required"} for f in facts],
        "composition_obligations": [],
        "conflict_semantics": [{"symbol": "demo.copy", "selected_producer": {"id": "demo.rule.copy-a", "version": "v1"}}],
    }
    package["package_checksum"] = package_instance_checksum(package)
    schemas = DerivationSchemas()
    validation = validate_package(package, {(m["id"], "v1"): m for m, _ in members}, schemas)
    layers = slice_from_validation(package, validation)
    acts = [act(0, "bundle-adoption", {"bundle": bundle}), act(1, "assertion", answer(demo.POSTURE, ON))]
    if variant == "subject_scoped_disagreed":
        acts.append(act(len(acts), "entity-introduced", {"entity": {
            "schema": "entity.v1", "id": "demo.loan", "kind": "demo.borrowing", "label": "demo.loan",
        }}))
        loan_payload = answer(demo.CHILDLESS, "yes")
        loan_payload["finding"].update(
            id="demo.loan.answer",
            fact_id=fact_id_for(demo.CHILDLESS, (("borrowing", "demo.loan"), ("tax-year", "2025"))),
        )
        acts.append(act(len(acts), "assertion", loan_payload))
    if variant == "layered_invalid":
        acts.append(act(len(acts), "assertion", answer(demo.CHILD_A, "cannot-tell")))
    else:
        for entity, value in [("demo.first", "yes"), ("demo.second", "no")]:
            acts.append(act(len(acts), "entity-introduced", {"entity": {
                "schema": "entity.v1", "id": entity, "kind": "demo.statement", "label": entity,
            }}))
            payload = answer(flag, value)
            payload["finding"].update(id=f"{entity}.flag", fact_id=fact_id_for(
                flag, (("statement", entity), ("tax-year", "2025"))))
            acts.append(act(len(acts), "assertion", payload))
    result = run_slice(layers, tuple(acts), f"demo.run.{variant}").forward
    row = next(r for r in result.dispositions if r["artifact_id"] == demo.RULE_ALL)
    assert row["code"] == "DEPENDENCY_INVALID"
    assert row["missing"] == ["demo.mid"]
    assert "posture" not in row["resolution"]


def test_open_families_are_named_only_when_nothing_else_blocks_the_children() -> None:
    def blocked(rule: str, code: str, missing: str) -> dict[str, Any]:
        return {"artifact_id": rule, "disposition": "blocked", "code": code, "missing": [missing]}

    run: Any = SimpleNamespace(
        producers_by_symbol={"demo.open": ("demo.r1",), "demo.bad": ("demo.r2",), "demo.unset": ("demo.r3",)},
        dispositions=[
            blocked("demo.r1", "SOURCE_SET_UNCLOSED", "demo.family"),
            blocked("demo.r2", "DEPENDENCY_INVALID", "demo.answer"),
        ],
    )
    assert _unclosed_families(run, ["demo.open", "demo.open"]) == ["demo.family"]
    for children in (["demo.open", "demo.bad"], ["demo.open", "demo.unset"], ["demo.bad"], []):
        assert _unclosed_families(run, children) == []


@pytest.mark.parametrize("order", list(permutations(range(3))))
def test_a_conditional_member_still_to_come_does_not_strand_its_reader(order: tuple[int, ...]) -> None:
    """The reader becomes eligible with the gate, before the member's producer has run."""
    ready = {"op": "compare", "cmp": "eq", "left": {"op": "ref", "name": "demo.gate"}, "right": 1}
    member = {"op": "ref", "name": "demo.member"}
    rules = [
        demo._rule("demo.rule.reader", "demo.reader", requires=["demo.gate"], value={
            "op": "choose",
            "when": {"op": "all", "args": [
                {"op": "conditional_dependency_set", "condition": ready, "members": [member]},
                {"op": "compare", "cmp": "eq", "left": member, "right": 1},
            ]},
            "then": 1, "else": 0,
        }),
        demo._rule("demo.rule.member", "demo.member", requires=["demo.gate"], value=1),
        demo._rule("demo.rule.gate", "demo.gate", value=1),
    ]
    result = execute(_prepare([*(rules[i] for i in order), *demo._rules().values()], demo._fact_types()), {})
    assert {"demo.gate", "demo.member", "demo.reader"} <= {p.finding["symbol"] for p in result.publications}


@pytest.mark.parametrize("reader_first", [True, False])
def test_a_layered_conditional_member_that_settles_late_reaches_its_reader(reader_first: bool) -> None:
    """The proof's input is absent, so the layered member settles only at saturation."""
    member = {"op": "ref", "name": ANY}
    reader = demo._rule("demo.rule.reader", "demo.reader", value={
        "op": "choose",
        "when": {"op": "all", "args": [
            {"op": "conditional_dependency_set", "condition": True, "members": [member]},
            {"op": "categorical_compare", "cmp": "eq", "left": member, "right": {
                "op": "category_literal", "fact_type": demo._pin(demo.ANY_NODE), "value": "yes"}},
        ]},
        "then": 1, "else": 0,
    })
    rules = list(demo._rules().values())
    layers = _prepare([reader, *rules] if reader_first else [*rules, reader], demo._fact_types())
    result = execute(layers, {demo.ANY_NODE: "yes"})
    assert {p.finding["symbol"] for p in result.publications} >= {ANY, "demo.reader"}
