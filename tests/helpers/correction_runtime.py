"""Correction runtimes over the committed seed logs, calculated on the slice.

``CorrectionRuntime.initialize`` appends a seed log one act at a time, which
takes about five seconds for a committed state, and then runs the live
coordinator. The runtime and model tests here start instead from the bytes
that seeding writes (the committed seed file, copied unchanged), open that
log with ``CorrectionRuntime.open``, and give the runtime its
``coordinate_run`` seam: ``SliceCalculation`` calculates the acts it is given
on the validated worksheet slice and leaves the run's records and
presentation model in the workspace, as the coordinator does. The runtime's own ``calculate`` then reads that
model as the opening result.

The live witnesses keep the real path: ``tests/test_sli_correction_session.py``
(W-session) and ``tests/test_sli_correction_resumption.py`` (W-reopen). The
slice and coordinator line 21 views of these states were compared while this
harness was built; ``docs/archive/stage-4b-retired/pr3.md`` records the cases.
"""

from __future__ import annotations

import json
import re
import shutil
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Mapping, Sequence

from packages.derivation.correction_session import (
    CORE_CONTENT,
    CORE_RELEASE_DIR,
    CorrectionRuntime,
    RUN_SCOPE,
    SCOPE_USER,
    STATE_BASE,
    STATE_SEED_LOGS,
)
from packages.derivation.live import LiveCoordinatorOutcome
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.loader import DerivationSchemas
from packages.derivation.production_resolver import PublicationSurface, Refusal
from packages.derivation.records import RecordStream, closing_record, start_run
from packages.kernel.act_log import ActLog
from packages.kernel.facts import fact_id_for
from packages.tax import sli_relationship_review as review_mod
from packages.tax.loader import install_domain_scoped_supersession
from packages.tax.sli_relationship_recording import introduce_borrowing_reference_durably
from tests import core_v1
from tests.helpers.sli_recording import FIN, _current_source_finding
from tests.helpers.sli_worksheet import run_worksheet, worksheet_slice

REPO = Path(__file__).resolve().parents[2]


def core_calculations_surface() -> PublicationSurface:
    """The canonical core's surface, the one the committed seeds adopt."""
    return PublicationSurface(
        REPO / CORE_RELEASE_DIR, REPO / CORE_CONTENT / core_v1.REGISTRY.name, REPO / CORE_CONTENT)


def session_workspace(directory: Path) -> WorkspaceCapability:
    """A new, empty workspace under ``directory``."""
    return WorkspaceCapability(directory / "L")


def seeded_workspace(directory: Path, state: str = STATE_BASE) -> WorkspaceCapability:
    """A new workspace under ``directory`` whose log is the seed for ``state``.

    These are the bytes ``initialize`` writes: it appends every seed act
    unchanged, in order, after checking each one's ``committed_against``.
    """
    location = directory / "L"
    location.mkdir()
    shutil.copyfile(REPO / STATE_SEED_LOGS[state], location / "acts.jsonl")
    return WorkspaceCapability(location)


class SliceCalculation:
    """A ``coordinate_run`` that calculates the given acts on the worksheet slice.

    It leaves in the workspace what the coordinator leaves: a started and a
    completed record in the record stream (through the same ``records``
    functions ``execute_and_record_marshaled`` uses, pinning the slice's
    package) and the presentation model under ``outputs``, named after the
    output name. Each call is recorded with the revision and run id it was
    given.
    """

    def __init__(self) -> None:
        self.outputs = Path()
        self.calls: list[dict[str, Any]] = []

    def __call__(self, capability: WorkspaceCapability, *, authoritative_acts: Sequence[Mapping[str, Any]],
                 workspace_revision: int, run_id: str, output_name: str, **_kwargs: Any) -> LiveCoordinatorOutcome:
        self.calls.append({"run_id": run_id, "workspace_revision": workspace_revision,
                           "acts": len(authoritative_acts)})
        workspace = capability.location
        schemas = DerivationSchemas()
        stream = RecordStream(workspace / "records", schemas)
        package = worksheet_slice().package
        adoption_pin = {"role": "adoption", "id": package["id"], "version": package["version"]}
        start_run(stream, record_id=f"record:{run_id}:started", run_id=run_id,
                  workspace_revision=workspace_revision, governance_pins=[], adoption_pin=adoption_pin,
                  adopted_packages={package["id"]})
        outcome = run_worksheet(tuple(dict(act) for act in authoritative_acts), run_id, subject_id=SCOPE_USER)
        self.outputs = workspace / "outputs"
        self.outputs.mkdir(parents=True, exist_ok=True)
        path = self.outputs / f"{Path(output_name).stem}.presentation.json"
        path.write_text(json.dumps(outcome.model), encoding="utf-8")
        stream.append(closing_record(
            record_id=f"record:{run_id}:completed", run_id=run_id, phase="completed",
            workspace_revision=workspace_revision, governance_pins=[], adoption_pin=adoption_pin,
            stop_reason=outcome.forward.stop_reason, published=[], blocked=outcome.forward.blocked,
            dispositions=outcome.forward.dispositions))
        return LiveCoordinatorOutcome(refusal=None, output_path=path, run_id=run_id, presentation_path=path)


class RefusedCalculation:
    """A ``coordinate_run`` that refuses, as the coordinator refuses a run.

    ``then`` takes over after ``times`` refusals. With no ``then`` it always
    refuses. Every call is counted.
    """

    REASON = "ADOPTION_NONE_CURRENT"
    DETAIL = "no current user adoption in scope"

    def __init__(self, then: SliceCalculation | None = None, *, times: int | None = None) -> None:
        self.then = then
        self.times = times
        self.refused = 0
        self.calls = 0

    def __call__(self, capability: WorkspaceCapability, **kwargs: Any) -> LiveCoordinatorOutcome:
        self.calls += 1
        if self.then is not None and self.times is not None and self.refused >= self.times:
            return self.then(capability, **kwargs)
        self.refused += 1
        return LiveCoordinatorOutcome(
            refusal=Refusal(reason=self.REASON, detail=self.DETAIL), output_path=None,
            run_id=kwargs.get("run_id"), presentation_path=None)


def opened_runtime(directory: Path, state: str = STATE_BASE) -> tuple[CorrectionRuntime, SliceCalculation]:
    """Open the seed for ``state`` and calculate its opening result on the slice."""
    runtime = CorrectionRuntime.open(seeded_workspace(directory, state), repo_root=REPO)
    calculation = SliceCalculation()
    runtime.coordinate_run = calculation
    calculated = runtime.calculate()
    if calculated != {"calculated": True}:
        raise AssertionError(f"the opening calculation did not finish: {calculated}")
    return runtime, calculation


def small_runtime(directory: Path, seed_acts: Sequence[Mapping[str, Any]], *,
                  is_historical: bool = False) -> CorrectionRuntime:
    """A runtime seeded through the constructor with a short act list.

    The saved result has no rows; the checks that use this never read them.
    Any calculation after a save is refused (``RefusedCalculation``).
    """
    presentation = directory / "presentation.json"
    presentation.write_text(json.dumps({"line21Explanation": {"rows": []}}), encoding="utf-8")
    runtime = CorrectionRuntime(
        session_workspace(directory), repo_root=REPO, surface=core_calculations_surface(),
        run_scope=RUN_SCOPE, scope_user=SCOPE_USER, saved_presentation_path=presentation,
        saved_run_id="demo.correction.test.small", seed_acts=seed_acts, is_historical=is_historical,
    )
    runtime.coordinate_run = RefusedCalculation()
    return runtime


def twin_runtime(directory: Path, label_a: str, label_b: str) -> tuple[CorrectionRuntime, str]:
    """The base seed plus two borrowings with no relationships of their own.

    The first, labelled ``label_a``, has a saved loan-cost answer; the
    second, labelled ``label_b``, is only introduced. Returns the opened
    runtime and the first borrowing's answer id.
    """
    capability = seeded_workspace(directory)
    registry = install_domain_scoped_supersession(DerivationSchemas().registry)
    log = ActLog(capability.location, registry)
    introduce_borrowing_reference_durably(
        log, registry, reference_id="demo.correction.test.sprout-a",
        description=label_a, actor=SCOPE_USER, at="2026-10-09T00:00:00Z")
    review = review_mod.prepare_borrowing_answer_review(
        log, registry, review_id="demo.correction.test.sprout-a.review",
        shown_at="2026-10-09T00:00:01Z", borrowing_refs=("demo.correction.test.sprout-a",))
    saved = review_mod.save_borrowing_answer_review(
        log, registry, review, borrowing_ref="demo.correction.test.sprout-a",
        question="loan-paid-only-school-costs", response="yes", actor=SCOPE_USER,
        at="2026-10-09T00:00:02Z", submission_id="demo.correction.test.sprout-a.submission",
        evidence_id="demo.evidence.correction.test.sprout-a")
    introduce_borrowing_reference_durably(
        log, registry, reference_id="demo.correction.test.sprout-b",
        description=label_b, actor=SCOPE_USER, at="2026-10-09T00:00:03Z")
    runtime = CorrectionRuntime.open(capability, repo_root=REPO)
    runtime.coordinate_run = SliceCalculation()
    if runtime.calculate() != {"calculated": True}:
        raise AssertionError("the opening calculation did not finish")
    return runtime, str(saved["finding_id"])


def choice_on(choices: Mapping[str, Any], statement_prefix: str) -> dict[str, Any]:
    """The one choice shown for the statement whose title starts with ``statement_prefix``."""
    [choice] = [c for c in choices.values()
                if any(str(form.get("statement", "")).startswith(statement_prefix) for form in c["forms"])]
    found: dict[str, Any] = choice
    return found


def row_for(rows: Sequence[Mapping[str, Any]], lender: str) -> Mapping[str, Any]:
    [row] = [r for r in rows if r["statementLabel"]["lender"] == lender]
    return row


def correction_evidence(acts: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """Evidence acts that record a correction of an earlier answer."""
    return [
        act for act in acts
        if act.get("kind") == "evidence-submitted"
        and (act.get("payload") or {}).get("evidence", {}).get("content", {}).get(
            "correction_of_finding_id") is not None
    ]


def api(root: str, route: str, body: Mapping[str, Any] | None = None, *, timeout: float = 600) -> Any:
    """One session request. ``body`` None is a GET. The deadline is not a retry."""
    url = f"{root}/api/{route}"
    if body is None:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return json.loads(response.read())
    request = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read())


def api_status(root: str, route: str, body: Mapping[str, Any], *, timeout: float = 600) -> tuple[int, Any]:
    """One POST that may be refused; the status and the JSON body either way."""
    try:
        return 200, api(root, route, body, timeout=timeout)
    except urllib.error.HTTPError as refused:
        with refused:
            return refused.code, json.loads(refused.read())


# None of these may appear in a refusal: an act, record, finding or demo
# identifier, an ``sli.``/``tax.us.`` token, or dict-like text.
_FORBIDDEN_REFUSAL_PATTERNS = (
    re.compile(r"\bsli\."), re.compile(r"\btax\.us\."), re.compile(r"\bdemo\."),
    re.compile(r"[{}]"), re.compile(r"'[a-zA-Z_]+':"),
)


def assert_redacted(testcase: unittest.TestCase, reason: Any) -> None:
    testcase.assertIsInstance(reason, str)
    for pattern in _FORBIDDEN_REFUSAL_PATTERNS:
        testcase.assertIsNone(pattern.search(reason), f"{pattern.pattern!r} matched {reason!r}")


def assert_refusal_text_absent(testcase: unittest.TestCase, response: object) -> None:
    for text in (RefusedCalculation.REASON, RefusedCalculation.DETAIL):
        testcase.assertNotIn(text, repr(response))


def withdraw_financing(runtime: CorrectionRuntime, borrowing_ref: str, period: str) -> None:
    """Withdraw the financing claim between ``borrowing_ref`` and its schooling."""
    financing_fact_id = fact_id_for(FIN, (
        ("borrowing", borrowing_ref),
        ("period", period),
        ("institution", "demo.track5.institution.river"),
        ("programme", "demo.track5.programme.bsc"),
    ))
    financing_finding_id = str(_current_source_finding(
        tuple(runtime._log.read().acts), runtime.registry, financing_fact_id)["id"])
    review_mod.withdraw_review_claim(
        runtime._log, runtime.registry, finding_id=financing_finding_id,
        actor=SCOPE_USER, at="2026-10-09T00:51:00Z")


AUTUMN_PERIOD = "demo.track5.period.autumn24"
SPRING_PERIOD = "demo.track5.period.spring25"


CEDAR = "2025 Form 1098-E from Cedar"
BIRCH = "2025 Form 1098-E from Birch"
