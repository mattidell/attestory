"""Witness confirmed supersession: recorder, guard, ActLog and the coordinator.

Covers the plain-answer recorder on a resolved published package, and the Form
1098 batch recorder. Interrupted saves commit the whole supersession or none.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any

import pytest

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.loader import DerivationSchemas
from packages.derivation.production_resolver import PublicationSurface, Refusal, resolve_production_package
from packages.derivation.projection import workspace_currency
from packages.derivation.supersession import AdoptedPackage
from packages.kernel.act_log import ActLog
from packages.tax.answer_supersession import (
    Answer,
    SupersessionRequired,
    record_answers_durably,
    supersession_step,
)
from packages.tax.f1098_statement_recording import record_f1098_statement_answers_durably
from packages.tax.loader import load_f1098_circumstances_bundle, tax_registry
from packages.tax.posture_recording import ORDINARY_DEFAULTS
from tests.derivation import test_layered_contracts as demo
from tests.derivation.test_layered_resolution import act, answer
from tests.helpers.act_log_faults import Interrupted, interrupt_after_commit, interrupt_before_commit
from tests.helpers.mortgage_seed import append_minimal_f1098_seed
from tests.helpers.rule_slice import SliceSpec, prepare_slice
from tests.test_f1098_statement_review import BASE_ANSWERS, _evidence_ids
from tests.test_posture_recording_live import AT, SCOPE, USER, _publish

pytestmark = pytest.mark.live

YEAR = {"tax-year": "2025"}
STATEMENT = {"payer": "demo.f1098.lender.a", "statement": "demo.f1098.stmt.a", "tax-year": "2025"}
F1098_QUESTIONS = ("filing-unit-owns-home", "shared-main-home")
Interrupt = Callable[[], AbstractContextManager[None]]
INTERRUPTIONS = [
    pytest.param(interrupt_before_commit, False, id="before-commit"),
    pytest.param(interrupt_after_commit, True, id="after-commit"),
]
Save = Callable[..., Any]


def _published(root: Path, *extra: tuple[str, str]) -> tuple[ActLog, PublicationSurface, AdoptedPackage]:
    log = ActLog(root / "workspace", tax_registry())
    surface = _publish(root, log, bound=(demo.NODE, demo.CHILD_A, demo.LOCAL, demo.SAME_NODE, ORDINARY_DEFAULTS))
    for name, value in extra:
        revision = log.read().revision
        log.append(act(revision, "assertion", answer(name, value)), expected_revision=revision)
    schemas = DerivationSchemas()
    resolved = resolve_production_package(
        log.read().acts, run_scope=SCOPE, scope_user=USER, workspace_revision=log.read().revision,
        surface=surface, schemas=schemas,
    )
    assert not isinstance(resolved, Refusal), resolved
    return log, surface, AdoptedPackage(resolved.package, resolved.resolved_members, schemas)


def _plain(log: ActLog, adopted: AdoptedPackage, name: str, value: str) -> Save:
    """A plain-answer save at the revision it was prepared on."""
    revision = log.read().revision

    def save(**confirmation: Any) -> Any:
        return record_answers_durably(
            log, adopted, answers=[Answer(name, YEAR, value)], submission_id="demo.submission",
            actor=USER, at=AT, expected_revision=revision, **confirmation,
        )

    return save


def _f1098(root: Path) -> tuple[ActLog, Save]:
    """A recorded shortcut "no" that the Form 1098 answer batch contradicts."""
    registry = tax_registry()
    log = ActLog(root / "workspace", registry)
    append_minimal_f1098_seed(log)
    f1098 = load_f1098_circumstances_bundle(registry, version="v2")
    facts = [fact for fact in demo._fact_types() if fact["id"] == demo.NODE]
    local: dict[str, Any] = {"schema": "bundle.v1", "id": "demo.bundle.f1098-node", "version": "v1",
             "label": "Demo node", "fact_types": facts}
    children: list[dict[str, Any]] = [{
        "fact_type": {"id": f"tax.us.2025.f1098.{question}", "version": "v2"},
        "qualifies": ["yes"], "fails": ["no"], "description": f"Demo child {question}.",
    } for question in F1098_QUESTIONS]
    rule = demo._rule("demo.rule.f1098-node", "demo.f1098-node-effective", layered={
        "node": demo._node(demo.NODE, ["yes"], ["no"]), "children": children,
        "combine": "all", "left_with_person": [],
    })
    bound = [demo.NODE, *(child["fact_type"]["id"] for child in children)]
    spec = SliceSpec(
        package_id="demo.package.f1098-node", scope=demo.SCOPE,
        members=((local["id"], "v1", "fact-type-bundle"), (f1098["id"], "v2", "fact-type-bundle"),
                 (rule["id"], "v1", "computation")),
        roots=((rule["id"], "v1"),),
        input_bindings=tuple({
            "symbol": "demo.alias." + name, "mode": "required",
            "fact_type": {"id": name, "version": "v1" if name == demo.NODE else "v2"},
        } for name in bound),
    )
    citizens: list[dict[str, Any]] = [local, f1098, rule]
    slice_ = prepare_slice(spec, {(str(c["id"]), str(c["version"])): c for c in citizens})
    adopted = AdoptedPackage(slice_.package, slice_.members, slice_.schemas)
    revision = log.read().revision
    log.append_batch([
        act(revision, "bundle-adoption", {"bundle": local}),
        act(revision + 1, "assertion", answer(demo.NODE, "no")),
    ], expected_revision=revision)
    revision += 2

    def save(**confirmation: Any) -> Any:
        return record_f1098_statement_answers_durably(
            log, registry, statement_keys=STATEMENT, answers=BASE_ANSWERS, submission_id="demo.f1098.nine",
            evidence_ids=_evidence_ids(BASE_ANSWERS), actor=USER, at=AT, expected_revision=revision,
            supersede=supersession_step(
                adopted, submission_id="demo.f1098.nine", actor=USER, at=AT, **confirmation,
            ),
        )

    return log, save


def _confirmation(save: Save) -> dict[str, Any]:
    """The unconfirmed save is refused; return what confirming it takes."""
    with pytest.raises(SupersessionRequired) as refused:
        save()
    preview = refused.value.preview
    return {
        "revision": preview["workspace_revision"],
        "supersede": [row["finding_id"] for row in preview["supersede"]],
    }


def _displaced(log: ActLog, finding_ids: list[str]) -> bool:
    current = workspace_currency(log.read().acts, log.registry)[0].current_finding_ids
    assert set(finding_ids) <= current or not set(finding_ids) & current, "a partial supersession"
    return not set(finding_ids) & current


def test_only_the_exact_confirmation_records_and_the_run_is_clean(tmp_path: Path) -> None:
    log, surface, adopted = _published(tmp_path)
    before = log.read().acts
    save = _plain(log, adopted, demo.LOCAL, "no")
    confirmation = _confirmation(save)
    assert confirmation["supersede"] == [f"demo.answer.{demo.NODE}"]
    for wrong in (
        {"revision": confirmation["revision"] - 1, "supersede": confirmation["supersede"]},
        {"revision": confirmation["revision"], "supersede": []},
        {"revision": confirmation["revision"], "supersede": ["demo.answer.stale"]},
        {"revision": confirmation["revision"], "supersede": [*confirmation["supersede"], "demo.answer.extra"]},
        {"supersede": confirmation["supersede"]},
    ):
        with pytest.raises(SupersessionRequired):
            save(**wrong)
    assert log.read().acts == before

    revision = save(**confirmation)
    assert revision == log.read().revision
    assert _displaced(log, confirmation["supersede"])
    outcome = live_coordinate_run(
        WorkspaceCapability(tmp_path / "live"), repo_root=demo.REPO, authoritative_acts=log.read().acts,
        workspace_revision=revision, run_scope=SCOPE, scope_user=USER, request={"schema": "run-request.v1"},
        run_id="demo.run.superseded", governance_pins=[], surface=surface, output_name="out.json",
    )
    assert outcome.refusal is None and outcome.output_path
    assert "LAYER_CONFLICT" not in outcome.output_path.read_text()
    published = {p.finding["symbol"]: p.finding["value"] for p in outcome.publications or ()}
    assert published["demo.layered.node-effective"] == "no"


def test_an_answer_with_nothing_to_supersede_needs_no_confirmation(tmp_path: Path) -> None:
    log, _, adopted = _published(tmp_path)
    before = log.read().revision
    assert _plain(log, adopted, demo.LOCAL, "yes")() == before + 1


def _single(root: Path) -> tuple[ActLog, Save]:
    log, _, adopted = _published(root)
    return log, _plain(log, adopted, demo.LOCAL, "no")


def _several(root: Path) -> tuple[ActLog, Save]:
    # Retracting either child alone would already end this conflict.
    log, _, adopted = _published(root, (demo.LOCAL, "yes"))
    return log, _plain(log, adopted, demo.NODE, "no")


@pytest.mark.parametrize("interrupt,committed", INTERRUPTIONS)
@pytest.mark.parametrize("build,retractions", [(_single, 1), (_several, 2), (_f1098, 1)],
                         ids=["single", "several-retractions", "f1098-batch"])
def test_an_interrupted_save_is_whole_or_absent(
    tmp_path: Path, build: Callable[[Path], tuple[ActLog, Save]], retractions: int,
    interrupt: Interrupt, committed: bool,
) -> None:
    log, save = build(tmp_path)
    before = log.read().acts
    confirmation = _confirmation(save)
    assert len(confirmation["supersede"]) == retractions
    assert log.read().acts == before
    with interrupt(), pytest.raises(Interrupted):
        save(**confirmation)
    after = log.read().acts
    if not committed:
        assert after == before
        assert not _displaced(log, confirmation["supersede"])
        return
    assert sum(row["kind"] == "finding-retracted" for row in after[len(before):]) == retractions
    assert _displaced(log, confirmation["supersede"])
