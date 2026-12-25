"""A result the app works out is never an answer: nothing asks for it, and it can't be recorded."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from packages.derivation.loader import DerivationSchemas
from packages.derivation.supersession import AdoptedPackage
from packages.kernel.act_log import ActLog
from packages.tax.answer_supersession import Answer, record_answers_durably
from packages.tax.loader import tax_registry
from tests import core_v1
from tools.package_successor import load_corpus


def _members() -> list[dict[str, Any]]:
    corpus, _ = load_corpus(core_v1.CONTENT)
    return [corpus[(pin["id"], pin["version"])] for pin in core_v1.package()["members"]]


def _worked_out(members: list[dict[str, Any]]) -> set[str]:
    declared = {fact["id"] for member in members for fact in member.get("fact_types", ())}
    return declared & {member["publishes"] for member in members if "publishes" in member}


def test_nothing_asks_for_assumes_or_lists_a_worked_out_result() -> None:
    members = _members()
    asked = {member["fact_type"]["id"] for member in members if member["schema"] == "input-question.v1"}
    listed = {member["member_predicate"]["fact_type"] for member in members if "member_predicate" in member}
    bound = {binding["fact_type"]["id"] for binding in core_v1.package()["input_bindings"]}
    worked_out = _worked_out(members)
    assert len(worked_out) > 50
    assert worked_out & (asked | listed | bound) == set()


def test_no_worked_out_result_can_be_recorded(tmp_path: Path) -> None:
    members = _members()
    adopted = AdoptedPackage(core_v1.package(), members, DerivationSchemas())
    log = ActLog(tmp_path / "workspace", tax_registry())
    for fact_type in sorted(_worked_out(members)):
        with pytest.raises(ValueError, match="is worked out by a rule"):
            record_answers_durably(
                log, adopted, answers=[Answer(fact_type, {"tax-year": "2025"}, "yes")], submission_id="demo.submission",
                actor="demo.user", at="2026-01-01T00:00:00Z", expected_revision=0,
            )
    assert log.read().revision == 0
