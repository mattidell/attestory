"""Core v115: a broad recorded answer settles the narrower question (broad-answers-prove).

Every case is a real ``live_coordinate_run`` (``tools/recorded_replay.saved_output``)
on the published core v115, from a saved act list after the existing sale
migration. Synthetic ``demo.*`` returns only. For every narrower fact and
every source that proves it (P0 ``probe.narrow_cases``):

- an explicit narrower answer wins, either value, and pins only that answer;
- a proving source gives ``yes`` and pins the proofs read up to it, and the
  proof pins exactly the current source assertion;
- a non-proving value gives no effective answer;
- within one history, a correction away from the proving value stops the
  proof, a correction to it proves, and a retraction leaves nothing pinned;
- with neither answer the narrower question is asked as on v114, by a field
  whose question names the narrow fact itself.

On a Schedule 8812 Part II-B return, a Schedule 2 Part II "no other taxes"
answer settles line 15 for line 22 and the refundable credit lines after it.
Resolving a constructed v115 adoption over a v114 or v113 history keeps the saved page.

The expected provenance is the committed controls (``replay-controls.json``).
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pytest

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from packages.tax.sale_only_adoption import sale_only_migration
from tests.evidence_loader import load
from tools import recorded_replay as rr
from tools import sale_amounts_migration as sale_tool
from tools.sale_amounts_migration import migrate_recorded_acts

# Each narrower fact runs between 7 and 19 full coordinator runs.
pytestmark = pytest.mark.live

CORE = "tax.us.2025.package.core-calculations"
EVIDENCE = Path(__file__).resolve().parents[1] / "docs/phases/engine-breadth/milestones/broad-answers-prove-evidence"
NARROWS = (
    "line24z", "ira", "sch1-line15", "sch2", "sli-claimed", "odc-taxpayer-tin", "odc-spouse-tin",
    "ctc-spouse-tin", "ss-2555", "sli-2555", "odc-2555", "ss-4563", "sli-4563", "sli-puerto-rico",
)


def _probe() -> Any:
    return load(EVIDENCE / "probe.py", "bap_live_probe")


def _asking(saved: dict[str, Any], fact: str, question: str | None = None) -> list[str]:
    """The fields that ask the question of ``fact`` itself, not another member of its sentence.

    A grouped sentence is shared by several narrower facts, so the sentence alone
    cannot say which one asked. The field's question reference names the fact.
    Only the fact's effective answer reads it (the package test), and only the
    fact's consumers read that, so such a field is blocked through its consumer.
    """
    out = []
    for section in saved["model"]["sections"]:
        resolved = section["resolved"]
        reasons = resolved.get("reasons") or []
        for ref in resolved.get("questionRefs") or []:
            if any(scope["id"].split("|")[0] == fact for scope in ref["scopes"]):
                sentences = {reasons[index].get("sentence") for index in ref["reasonIndices"]}
                assert question is None or question in sentences, (section["id"], sentences)
                out.append(section["id"])
    return out


def _question_scopes(saved: dict[str, Any], facts: set[str]) -> dict[str, list[dict[str, Any]]]:
    """Keep the full saved scope for each matching member, keyed by field."""
    return {
        section["id"]: scopes
        for section in saved["model"]["sections"]
        if (scopes := [
            scope
            for ref in section["resolved"].get("questionRefs") or []
            for scope in ref["scopes"]
            if scope["id"].split("|")[0] in facts
        ])
    }


def test_every_applied_narrow_is_covered() -> None:
    assert set(NARROWS) == set(_probe().NARROWS)


@pytest.mark.parametrize("key", NARROWS)
def test_published_successor_reproduces_pinned_provenance(key: str) -> None:
    probe = _probe()
    narrow = probe.NARROWS[key]
    expected = json.loads((EVIDENCE / "replay-controls.json").read_bytes())["provenance"]
    question = probe.narrow_questions().get(narrow.fact)
    cases = probe.narrow_cases(narrow)
    assert len(cases) == 4 + 5 * len(narrow.sources)
    for case, (acts, _expected) in cases.items():
        migrated = migrate_recorded_acts(acts)
        run_id = "demo.bap.live." + case.replace("/", ".")
        saved = rr.saved_output("v115", migrated, run_id, capture_publications=True)
        assert saved["outcome"] == "success", (case, saved.get("error"))
        assert probe.provenance(saved, narrow) == expected[case], case
        if case.endswith(("/neither", "/other", "/corrected-stops", "/retracted")):
            baseline = rr.saved_output("v114", migrated, run_id)
            assert baseline["outcome"] == "success", (case, baseline.get("error"))
            assert _question_scopes(saved, {narrow.fact}) == _question_scopes(baseline, {narrow.fact}), case
            if question is not None and case.endswith("/neither"):
                assert _asking(saved, narrow.fact, question), case
        if case.endswith(("/proved", "/corrected-proves")):
            assert not _asking(saved, narrow.fact), case


def test_grouped_sli_question_keeps_both_unanswered_members() -> None:
    """Live: the saved grouped question drops only the Form 2555 member."""
    probe = _probe()
    form_2555, form_4563, puerto_rico = (
        probe.NARROWS[key].fact for key in ("sli-2555", "sli-4563", "sli-puerto-rico")
    )
    facts = {form_2555, form_4563, puerto_rico}
    acts = probe.answered(probe.template("all"), {
        **dict.fromkeys(facts),
        probe.SOURCES["ss-2555"].fact: "yes",
        probe.SOURCES["ss-4563"].fact: None,
        probe.SOURCES["ss-puerto-rico"].fact: None,
        probe.SOURCES["ctc-exclusion"].fact: None,
    }, "sli.grouped")
    migrated = migrate_recorded_acts(acts)
    baseline, successor = [
        rr.saved_output(core, migrated, "demo.bap.live.sli.grouped") for core in ("v114", "v115")
    ]
    assert baseline["outcome"] == successor["outcome"] == "success"
    before = _question_scopes(baseline, facts)
    assert {scope["id"].split("|")[0] for scopes in before.values() for scope in scopes} == facts
    remaining = {
        field: scopes
        for field, members in before.items()
        if (scopes := [scope for scope in members if scope["id"].split("|")[0] != form_2555])
    }
    assert _question_scopes(successor, facts) == remaining


def test_part_ii_b_line_22_reads_the_settled_line_15() -> None:
    """Review B1: on a Part II-B return, Schedule 8812 line 22 is a line 15 consumer."""
    probe = _probe()
    narrow = probe.NARROWS["sch1-line15"]
    question = probe.narrow_questions()[narrow.fact]
    cases = probe.part_ii_b_cases()
    pages = {}
    for case in ("part-ii-b/neither", "part-ii-b/proved", "part-ii-b/other"):
        saved = rr.saved_output("v115", migrate_recorded_acts(cases[case][0]),
                                "demo.bap.live." + case.replace("/", "."), capture_publications=True)
        assert saved["outcome"] == "success", (case, saved.get("error"))
        pages[case] = (saved, {section["id"]: section["resolved"]["disposition"]
                               for section in saved["model"]["sections"]})
    saved, page = pages["part-ii-b/proved"]
    assert not _asking(saved, narrow.fact)
    assert "blocked" not in page.values()
    saved, page = pages["part-ii-b/neither"]
    assert {"line-28", "line-37"} <= set(_asking(saved, narrow.fact, question))
    assert page["line-28"] == page["line-37"] == "blocked"
    # "Yes, other taxes": nothing proves line 15, and line 22 itself is unsupported.
    saved, page = pages["part-ii-b/other"]
    assert _asking(saved, narrow.fact, question)
    assert page["line-28"] == page["line-37"] == "blocked"


@pytest.mark.parametrize("template", ["ctc", "odc"])
@pytest.mark.parametrize("no_form_2555", ["no", None], ids=["form-2555-present", "form-2555-unresolved"])
def test_territorial_absence_leaves_schedule_8812_magi_unpublished(
    template: str, no_form_2555: str | None,
) -> None:
    """Final review B1: SSA territorial absence alone leaves Schedule 8812 line 2b open."""
    probe = _probe()
    acts = probe.answered(probe.template(template), {
        probe.SOURCES["ctc-exclusion"].fact: None,
        probe.SOURCES["ss-puerto-rico"].fact: "yes",
        probe.SOURCES["ss-2555"].fact: no_form_2555,
        probe.SOURCES["eic-unsupported"].fact: no_form_2555,
        probe.NARROWS["odc-2555"].fact: no_form_2555,
    }, "sch8812.territorial")
    for core in ("v114", "v115"):
        saved = rr.saved_output(core, migrate_recorded_acts(acts), f"demo.bap.territorial.{template}.{core}",
                                capture_publications=True)
        assert saved["outcome"] == "success", (core, saved.get("error"))
        assert {probe.P + "ctc.sch8812." + line
                for line in ("line-2d", "line-3")}.isdisjoint(probe.findings(saved)), (template, core)
        (credit,) = (section for section in saved["model"]["sections"] if section["id"] == "line-19")
        assert credit["resolved"]["disposition"] == "blocked", (template, core)


def _run(acts: list[dict[str, Any]], core: Any, run_id: str) -> dict[str, Any]:
    """A live run of an already adopted act list (no adoption appended)."""
    h = rr._get_harness()
    finished = h._handover(copy.deepcopy(acts), surface=core.surface(), reconfirm=True)
    with h.loader_entries(core), TemporaryDirectory() as tmp:
        outcome = live_coordinate_run(
            WorkspaceCapability(Path(tmp) / "L"), repo_root=rr.REPO, authoritative_acts=finished,
            workspace_revision=len(finished), run_scope={"jurisdiction": "us", "year": h.YEAR},
            scope_user=h.ccr.USER, request={"schema": "run-request.v1"}, run_id=run_id,
            governance_pins=[], surface=core.surface(), output_name="out.json",
        )
        assert outcome.refusal is None and outcome.presentation_path is not None, run_id
        model = json.loads(outcome.presentation_path.read_text(encoding="utf-8"))
    return {section["id"]: {name: section["resolved"].get(name) for name in ("value", "disposition", "reasons")}
            for section in model["sections"]}


@pytest.mark.parametrize("source", ["v114", "v113"])
@pytest.mark.parametrize("name", ["all", "part-ii-b"])
def test_resolving_adopted_v115_history_keeps_saved_results(source: str, name: str) -> None:
    """Resolve a complete history with a constructed v115 adoption.

    Live: two coordinator runs of several seconds each.
    """
    probe = _probe()
    h = rr._get_harness()
    before_core, after_core = rr.resolve_core(source), rr.resolve_core("v115")
    acts = migrate_recorded_acts(list(probe.template(name)))
    seeded = h._finish(acts, package_path=before_core.package_path, package_version=before_core.version,
                       release_path=before_core.release_path, release_version=before_core.release_version,
                       note=f"demo.bap.adopt.{source}")
    prior = seeded[-1]
    adoption, = h._finish([], package_path=after_core.package_path, package_version=after_core.version,
                          release_path=after_core.release_path, release_version=after_core.release_version,
                          note="demo.bap.adopt.v115")
    adoption = {**adoption, "act_id": "demo.bap.adopt.v115", "committed_against": len(seeded),
                "payload": {**adoption["payload"], "revision": prior["payload"]["revision"] + 1,
                            "supersedes": prior["act_id"]}}
    # The product's adoption path (adopt_sale_only_core) appends this migration
    # before the adoption: between sale-only cores it is empty.
    assert sale_only_migration(
        seeded, package=(CORE, "v115"), predecessor=sale_tool.members(source),
        successor=sale_tool.members("v115"), registry=sale_tool.registry(), actor=adoption["actor"],
        at=adoption["at"], act_prefix="demo.bap.adopt.migration") == []
    adopted = [*seeded, adoption]
    assert _run(adopted, after_core, f"demo.bap.adopt.{name}.after") == _run(
        seeded, before_core, f"demo.bap.adopt.{name}.before")


def test_pinned_provenance_holds_the_contracts() -> None:
    """The pins the runs above must equal satisfy C2 and C3 for every narrow and source."""
    probe = _probe()
    probe.check_provenance(json.loads((EVIDENCE / "replay-controls.json").read_bytes()))
