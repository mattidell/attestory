"""Direct credit on both runners, including the person's election and the line 17 proof."""

from pathlib import Path
from typing import Any

import pytest

from packages.derivation.supersession import AdoptedPackage
from packages.kernel.act_log import ActLog
from packages.tax.answer_supersession import Answer, SupersessionRequired, record_answers_durably
from packages.tax.loader import tax_registry
from packages.tax.posture_recording import ORDINARY_DEFAULTS
from tests.helpers.field_slice import _fields, field_model
from tests.test_form1099div_box7_direct_ftc import (
    ELECTION, USER, _b7_acts, _finding_fact_id, _renumber, _scope_id,
)

LINE = "tax.us.2025.schedule3.line-1"
LINE17 = _scope_id("no-line17-schedule2-additional")
REGULAR = _scope_id("no-schedule2-regular-tax-add")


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
    assert len(nodes) == 23
    assert all(n["assumed"][0]["posture"]["scope"] == "direct-ftc" for n in nodes.values())
    assert not choice["assumed"]
    if election is None:
        assert line["disposition"] == "blocked"
        assert choice["missing"][0]["source"] == ELECTION
        assert any("Form 1116" in text for text in choice["leftWithPerson"])
    else:
        assert choice["value"] == election and choice["said"]
        if election == "yes":
            assert line["value"] == 100
        else:
            assert line["disposition"] == "guard_inapplicable"


@pytest.mark.parametrize(("default", "override"), [("off", None), ("on", "off"), ("off", "on")])
def test_topic_precedence(default: str, override: str | None) -> None:
    line, nodes = _walk(_acts(default=default, override=override))
    if override == "on":
        assert line["value"] == 100
    else:
        assert line["disposition"] == "blocked"
        assert nodes[REGULAR]["code"] == "DEPENDENCY_ABSENT"


@pytest.mark.parametrize("default", ["off", "on"])
def test_explicit_proof_and_contrary_shortcut(default: str) -> None:
    _, nodes = _walk(_acts(default=default, answers={LINE17: "yes"}))
    assert nodes[REGULAR]["level"] == "granular"
    assert nodes[REGULAR]["value"] == "yes" and not nodes[REGULAR]["assumed"]
    line, nodes = _walk(_acts(default=default, answers={LINE17: "yes", REGULAR: "no"}))
    assert nodes[REGULAR]["code"] == "LAYER_CONFLICT"
    assert line["disposition"] == "blocked"


def test_assumed_line_17_does_not_contradict_a_shortcut() -> None:
    line, nodes = _walk(_acts(answers={REGULAR: "no"}))
    assert nodes[LINE17]["assumed"]
    assert nodes[REGULAR]["level"] == "shortcut"
    assert line["disposition"] == "guard_inapplicable"


@pytest.mark.live
def test_save_election_and_confirm_replacing_the_line_17_answer(tmp_path: Path) -> None:
    log = ActLog(tmp_path / "workspace", tax_registry())
    revision = 0
    sl = _fields((LINE,))
    adopted = AdoptedPackage(sl.package, sl.members, sl.schemas)

    def save(fact: str, value: str, **confirmation: Any) -> int:
        return record_answers_durably(
            log, adopted, answers=[Answer(fact, {"tax-year": "2025"}, value)],
            submission_id="demo.save." + fact, actor=USER, at="2026-10-03T11:00:00Z",
            expected_revision=revision, **confirmation,
        )

    revision = save(ELECTION, "yes")
    assert log.read().acts[-1]["payload"]["finding"]["basis"] == "elective"
    revision = save(LINE17, "yes")
    with pytest.raises(SupersessionRequired) as exc:
        save(REGULAR, "no")
    assert log.read().revision == revision
    [prior] = exc.value.preview["supersede"]
    assert prior["fact_type"]["id"] == LINE17
    save(REGULAR, "no", revision=revision, supersede=[prior["finding_id"]])
    assert log.read().acts[-1]["kind"] == "finding-retracted"
