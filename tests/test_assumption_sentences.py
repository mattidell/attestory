"""Everything the app assumes about a person is said in a plain sentence.

Synthetic ``demo.*`` returns only.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from tests import core_v1
from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return, _wages

# This default records that a question wasn't asked. It assumes nothing about the person.
NOT_ASKED = "not-asked"


def _defaults() -> dict[str, Any]:
    """The default of every fact the package can assume."""
    package = core_v1.package()
    members = {(member["id"], member["version"]) for member in package["members"]}
    declared = {
        (fact["id"], fact["version"]): fact.get("optional_default")
        for path in core_v1.CONTENT.glob("*bundle*.json")
        if ((body := json.loads(path.read_text()))["id"], body["version"]) in members
        for fact in body["fact_types"]
    }
    values = {
        body["id"]: body["values"] for path in core_v1.CONTENT.glob("parameter.*.json")
        if (body := json.loads(path.read_text()))["schema"] == "parameter-declaration.v1"
    }
    found = {
        binding["fact_type"]["id"].removeprefix(P): declared[binding["fact_type"]["id"], binding["fact_type"]["version"]]
        for binding in package["input_bindings"]
        if binding["mode"] == "optional_default" and "posture" not in binding["fact_type"]["id"]
    }
    return {fact: default for fact, default in found.items() if values[default["parameter"]["id"]] != NOT_ASKED}


def test_every_assumption_has_a_sentence() -> None:
    silent = {fact for fact, default in _defaults().items() if not default.get("description")}
    assert silent == set()


def test_the_sentences_are_plain() -> None:
    said = {fact: default["description"] for fact, default in _defaults().items()}
    assert all(sentence[0].isupper() and sentence.endswith(".") for sentence in said.values())
    assert not [fact for fact, sentence in said.items() if "scope" in sentence or "ADR" in sentence or "_" in sentence]


@pytest.mark.live
def test_the_page_shows_the_sentence_for_what_it_assumes() -> None:
    r = Return()
    _wages(r, 48000, 5000)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", "single")
    r.answer("birth-date.taxpayer", "1985-06-15")
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    nodes = [node for node in saved["model"]["assumptionTree"]["nodes"].values() 
             if node["assumed"] and node["value"] != NOT_ASKED]
    assert not [node["symbol"] for node in nodes if not node.get("description")
                or not all(item.get("description") for item in node["assumed"])]
    [tips] = [node for node in nodes if node["symbol"] == P + "schedule1a.qualified-tips"]
    assert tips["description"] == "You received no tips you can deduct. Check this if tips are part of your job."


@pytest.mark.live
def test_a_default_another_answer_changes_does_not_keep_the_usual_sentence() -> None:
    """Without a number valid for the earned income credit, none is assumed for the other deductions either."""
    r = Return()
    _wages(r, 48000, 5000)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", "single")
    r.answer("birth-date.taxpayer", "1955-06-15")
    r.answer("eic.taxpayer-valid-ssn", "no")
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    [number] = [node for node in saved["model"]["assumptionTree"]["nodes"].values()
                if node["symbol"] == P + "senior-deduction.taxpayer-valid-ssn"]
    assert number["value"] == "no" and "description" not in number
