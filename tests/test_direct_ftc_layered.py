"""Direct credit on both runners: the person's choice, and the conditions assumed for it."""

from pathlib import Path
from typing import Any

import pytest

from packages.derivation.supersession import AdoptedPackage
from packages.kernel.act_log import ActLog
from packages.tax.answer_supersession import Answer, record_answers_durably
from packages.tax.loader import tax_registry
from packages.tax.posture_recording import ORDINARY_DEFAULTS
from tests.helpers.field_slice import _fields, field_model
from tests.test_form1099div_box7_direct_ftc import (
    ELECTION, USER, _act, _attested, _b7_acts, _finding_fact_id, _renumber, _scope_id,
)

LINE = "tax.us.2025.schedule3.line-1"
COUNTRY = _scope_id("country-recognized-non-terrorism")


@pytest.fixture(scope="module", autouse=True)
def _built_rules() -> None:
    """Build the rules every test here shares, so that the first one doesn't pay for them."""
    _fields((LINE,))


def _acts(
    election: str | None = "yes", *, default: str = "on", override: str | None = None,
    answers: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    acts = []
    answers = answers or {}
    for act in _b7_acts(election=election):
        fact = _finding_fact_id(act).partition("|")[0]
        if fact.startswith("tax.us.2025.direct-ftc-scope.") and fact not in answers:
            continue
        if fact == ORDINARY_DEFAULTS or fact in answers:
            payload: Any = act["payload"]
            if fact == ORDINARY_DEFAULTS:
                posture = payload["finding"]["value"]
                posture["default"] = default
                if override:
                    posture["overrides"].insert(0, {"scope": "direct-ftc", "value": override})
            else:
                payload["finding"]["value"] = answers[fact]
        acts.append(act)
    return _renumber(acts)


def _walk(acts: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any]]:
    model = field_model(acts, "demo.run.ftc", LINE, subject_id=USER)
    [line] = [r["resolved"] for r in model["sections"] if r["field"]["id"] == LINE]
    nodes = {r["node"]: r for r in model["assumptionTree"]["nodes"].values()
             if r.get("node", "").startswith("tax.us.2025.direct-ftc")}
    return line, nodes


@pytest.mark.parametrize("election", [None, "no", "yes"])
def test_only_the_person_can_elect(election: str | None) -> None:
    line, nodes = _walk(_acts(election))
    choice = nodes.pop(ELECTION)
    # The credit rests on these conditions only once it is claimed.
    assert len(nodes) == (5 if election == "yes" else 0)
    assert all(n["assumed"][0]["posture"]["scope"] == "direct-ftc" for n in nodes.values())
    assert not choice["assumed"]
    if election is None:
        assert line["disposition"] == "blocked"
        assert choice["missing"][0]["source"] == ELECTION
        assert any("foreign tax as a credit" in text for text in choice["leftWithPerson"])
    else:
        assert choice["value"] == election and choice["said"]
        if election == "yes":
            assert line["value"] == 100
        else:
            assert line["value"] == 0


@pytest.mark.parametrize(("default", "override"), [("off", None), ("on", "off"), ("off", "on")])
def test_topic_precedence(default: str, override: str | None) -> None:
    line, nodes = _walk(_acts(default=default, override=override))
    if override == "on":
        assert line["value"] == 100
    else:
        assert line["disposition"] == "blocked"
        assert nodes[COUNTRY]["code"] == "DEPENDENCY_ABSENT"


@pytest.mark.parametrize("default", ["off", "on"])
def test_an_answer_that_fails_a_condition_waits(default: str) -> None:
    line, nodes = _walk(_acts(default=default, answers={COUNTRY: "no"}))
    assert (nodes[COUNTRY]["value"], nodes[COUNTRY]["level"]) == ("no", "shortcut")
    assert line["disposition"] == "blocked"


@pytest.mark.parametrize(("election", "value"), [("yes", None), ("no", 0)])
@pytest.mark.parametrize("excluded", ["no-form-4563", "no-excluded-puerto-rico-income"])
def test_excluded_income_rules_out_the_credit_without_form_1116(excluded: str, election: str, value: int | None) -> None:
    fact = f"tax.us.2025.income-exclusions.{excluded}"
    acts = [act for act in _acts(election) if _finding_fact_id(act).partition("|")[0] != fact]
    acts.insert(len(acts) - 1, _act(len(acts), "assertion", {
        "finding": _attested("demo.ftc.excluded", f"{fact}|tax-year=2025", "no")}))
    line, _ = _walk(_renumber(acts))
    assert line.get("value") == value


@pytest.mark.live
def test_the_saved_choice_is_elective(tmp_path: Path) -> None:
    log = ActLog(tmp_path / "workspace", tax_registry())
    sl = _fields((LINE,))
    record_answers_durably(
        log, AdoptedPackage(sl.package, sl.members, sl.schemas),
        answers=[Answer(ELECTION, {"tax-year": "2025"}, "yes")],
        submission_id="demo.save." + ELECTION, actor=USER, at="2026-10-03T11:00:00Z", expected_revision=0,
    )
    assert log.read().acts[-1]["payload"]["finding"]["basis"] == "elective"
