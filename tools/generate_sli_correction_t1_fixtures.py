"""Regenerate the synthetic SLI correction-session workspace and surface
fixtures (``account-review-correction`` milestone, Tracks 1 and 2).

Track 1's seed workspace ("base") is two forms, each supported, on different
borrowings: Cedar (lender "Cedar Servicing") carries the "autumn" borrowing,
Birch (lender "Birch Servicing") carries "spring". Track 2 adds four more
named synthetic states (plan, Track 2 item 1) -- "d1", "shared",
"duplicate-labels" and "blocked" -- each its own committed, sequentially
committed seed act log, selected by the runner's ``--state`` option
(``packages.derivation.runners.sli_correction_evaluation``).

Every state is built only through the real recorder and review flow. The
workspace setup lives in this tool and does not import ``tests``. The base
return is a committed reference-output input materialized on the current core
(``tools.reference_outputs``), and the current core is adopted on that
workspace. No new package, release, or registry version is produced here.

The surface publication is its own ADR-0049 container (H4, settled by the
plan's Track 0 review): one manifest entry (the one static page), a no-op
``build_command``, and a ``surface-adoption`` act. It is the same for every
state; only the seed act log differs. All identities are synthetic
``demo.*``.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from pathlib import Path
from collections.abc import Iterable, Mapping
from typing import Any

from packages.derivation.correction_session import CORRECTION_FIXTURE, STATE_SEED_LOGS
from packages.derivation.loader import workspace_registry
from packages.derivation.package_validation import package_instance_checksum
from packages.kernel.act_log import ActLog
from packages.kernel.contribution import apply_contribution_batch
from packages.kernel.facts import fact_id_for
from packages.kernel.findings import project
from packages.tax.loader import install_domain_scoped_supersession, load_sli_relationship_source_bundle
from packages.tax.sli_relationship_recording import introduce_borrowing_reference_durably
from tools.reference_outputs import current_package, current_release, load_inputs, materialize

ROOT = Path(__file__).resolve().parent.parent
BASE_RETURN = "demo/coverage/wages-50000"
BASE_WAGES = 50000.0

USER = "demo.user.filer"
SCOPE = {"jurisdiction": "us", "year": "2025"}

BOX1 = "tax.us.2025.f1098e.box1-student-loan-interest"
BOX2 = "tax.us.2025.f1098e.box2-checked-authority"
SCHOOL = "tax.us.2025.sli.schooling-situation"
QUESTIONS = {"loan": "loan-paid-only-school-costs", "enroll": "enrolled-at-least-half-time"}
ANSWER_TAILS = (
    "no-related-person-interest",
    "no-qualified-employer-plan-interest",
    "no-non-qualified-loan-component",
    "no-employer-educational-assistance-interest",
    "no-qtp-earnings-used",
)
REPLACED = "no-non-qualified-loan-component"
STANDARD = {"cedar": 3000.0, "birch": 1800.0}


def _support_act(index: int, kind: str, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema": "act.v1",
        "act_id": f"demo-act-{index:03d}",
        "kind": kind,
        "actor": "user",
        "at": f"2026-01-01T00:{index // 60:02d}:{index % 60:02d}Z",
        "committed_against": index,
        "payload": payload,
    }


def _demo_entity(entity_id: str, label: str, kind: str) -> dict[str, Any]:
    return {"schema": "entity.v1", "id": entity_id, "kind": kind, "label": label}


def _demo_evidence(evidence_id: str, label: str, content: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema": "evidence.v1",
        "id": evidence_id,
        "kind": "demo.statement",
        "label": label,
        "content": content,
    }


def _append_source(log: ActLog, registry: Any, fact_type: str, keys: tuple[tuple[str, str], ...],
                   value: Any, label: str) -> str:
    before = log.read()
    evidence_id = f"demo.evidence.track14.{label}"
    contribution_id = f"demo.contribution.track14.{label}"
    finding = {"schema": "finding.v1", "id": f"demo.finding.track14.{label}",
               "fact_id": fact_id_for(fact_type, keys), "value": value, "basis": "attested",
               "evidence_ids": [evidence_id], "contribution_id": contribution_id}
    staged = list(before.acts)
    staged.append(_support_act(len(staged), "evidence-submitted", {"evidence": _demo_evidence(
        evidence_id, "Synthetic Track 14 answer", {"label": label})}))
    contribution = _support_act(len(staged), "contribution", {"contribution": {
        "schema": "contribution.v1", "id": contribution_id, "evidence_id": evidence_id,
        "content": {"mode": "manual-entry", "synthetic": True},
    }})
    assertion = _support_act(len(staged) + 1, "assertion", {"finding": finding})
    base = project(tuple(staged), registry)
    admitted = apply_contribution_batch(base, contribution_act=contribution,
                                        successor_acts=[assertion], registry=registry,
                                        record_id=f"demo.contribution-record.track14.{label}")
    if admitted.terminal_record["phase"] != "completed":
        raise AssertionError(admitted.terminal_record)
    for item in (staged[-1], contribution, assertion):
        log.append(item, expected_revision=log.read().revision)
    return str(finding["fact_id"])

def _current_base_rows(wages: float) -> list[dict[str, Any]]:
    """The base return on the current core, without its core adoption.

    A committed reference-output input (version-free, see
    ``tools.reference_outputs``): a complete synthetic return with W-2 wages,
    a closed, empty Form 1098-E family and every student loan interest and
    Schedule 1 scope question answered. ``materialize`` makes it runnable on
    the checked-out tree; its trailing core adoption is dropped so the
    correction workspace adopts the core itself, as the filer's own act.
    """
    if wages != BASE_WAGES:
        raise ValueError("the reference base return carries 50000 of wages")
    acts = materialize(load_inputs()[BASE_RETURN])
    adoption = acts.pop()
    if adoption["kind"] != "package-adoption":
        raise RuntimeError("materialize must end with the core adoption")
    return acts


def _registry() -> Any:
    return install_domain_scoped_supersession(workspace_registry())


def _base_log(wages: float, amounts: tuple[tuple[str, float], ...]) -> Path:
    raw = tempfile.TemporaryDirectory(prefix="sli-correction-base-")
    directory = Path(raw.name) / "workspace"
    registry = _registry()
    log = ActLog(directory, registry)
    rows = _current_base_rows(wages)
    for index, row in enumerate(rows):
        item = dict(row)
        item["committed_against"] = index
        item["act_id"] = f"demo.track5.base.{index:03d}"
        log.append(item, expected_revision=index)

    def append(kind: str, payload: dict[str, Any]) -> None:
        revision = log.read().revision
        log.append(_support_act(revision, kind, payload), expected_revision=revision)

    append("bundle-adoption", {"bundle": load_sli_relationship_source_bundle()})
    for name, reference in Return.BORROWING.items():
        introduce_borrowing_reference_durably(
            log, registry, reference_id=reference, description=f"{name.title()} study loan",
            actor=USER, at="2026-10-03T09:00:00Z")
    for identity, label, kind in Return.ENTITIES:
        append("entity-introduced", {"entity": _demo_entity(identity, label, kind)})
    _append_source(log, registry, SCHOOL, Return.SCHOOL_KEYS["autumn"],
                   "Riverside College, BSc, autumn 2024", "track5-school-autumn")
    _append_source(log, registry, SCHOOL, Return.SCHOOL_KEYS["spring"],
                   "Riverside College, BSc, spring 2025", "track5-school-spring")
    for statement, amount in amounts:
        keys = Return.STATEMENT_KEYS[statement]
        _append_source(log, registry, BOX2, keys, False, f"track5-box2-{statement}")
        _append_source(log, registry, BOX1, keys, amount, f"track5-box1-{statement}")
    _adopt(log)
    # Keep the temporary directory alive for the caller that copies it.
    directory_holder[str(directory)] = raw
    return directory


directory_holder: dict[str, tempfile.TemporaryDirectory[str]] = {}


def _adoption_act(revision: int) -> dict[str, Any]:
    """The filer's adoption of the current core and release."""
    package = current_package()
    release_path = current_release()
    release = json.loads(release_path.read_text(encoding="utf-8"))
    return {
        "package": {"id": package["id"], "version": package["version"], "checksum": package["package_checksum"]},
        "release": {"id": release["id"], "version": release["version"],
                    "checksum": hashlib.sha256(release_path.read_bytes()).hexdigest()},
        "scope": SCOPE, "revision": revision,
    }


def _adopt(log: ActLog) -> None:
    revision = log.read().revision
    item = _support_act(revision, "package-adoption", _adoption_act(1))
    item["actor"] = USER
    log.append(item, expected_revision=revision)


class Return:
    """Recorder-built workspace on a full synthetic return."""

    BORROWING = {"autumn": "demo.track5.borrowing.autumn", "spring": "demo.track5.borrowing.spring"}
    ENTITIES = (
        ("demo.track5.period.autumn24", "Autumn 2024", "tax.us.educational-period"),
        ("demo.track5.period.spring25", "Spring 2025", "tax.us.educational-period"),
        ("demo.track5.institution.river", "Riverside College", "tax.us.educational-institution"),
        ("demo.track5.programme.bsc", "BSc", "tax.us.educational-programme"),
        ("demo.track5.lender.cedar", "Cedar Servicing", "tax.us.student-loan-lender"),
        ("demo.track5.lender.birch", "Birch Servicing", "tax.us.student-loan-lender"),
        ("demo.track5.statement.cedar", "2025 Form 1098-E from Cedar", "tax.us.1098e-statement"),
        ("demo.track5.statement.birch", "2025 Form 1098-E from Birch", "tax.us.1098e-statement"),
    )
    SCHOOL_KEYS = {
        "autumn": (("period", ENTITIES[0][0]), ("institution", ENTITIES[2][0]), ("programme", ENTITIES[3][0])),
        "spring": (("period", ENTITIES[1][0]), ("institution", ENTITIES[2][0]), ("programme", ENTITIES[3][0])),
    }
    STATEMENT_KEYS = {
        "cedar": (("lender", ENTITIES[4][0]), ("statement", ENTITIES[6][0]), ("tax-year", "2025")),
        "birch": (("lender", ENTITIES[5][0]), ("statement", ENTITIES[7][0]), ("tax-year", "2025")),
    }

    def __init__(self, *, wages: float = BASE_WAGES, amounts: dict[str, float] | None = None) -> None:
        amounts = {"cedar": 3000.0} if amounts is None else amounts
        base = _base_log(wages, tuple(sorted(amounts.items())))
        self.raw = tempfile.TemporaryDirectory(prefix="sli-correction-return-")
        shutil.copytree(base, Path(self.raw.name) / "workspace")
        held = directory_holder.pop(str(base), None)
        if held is not None:
            held.cleanup()
        self.registry = _registry()
        self.log = ActLog(Path(self.raw.name) / "workspace", self.registry)
        self.borrowing = dict(self.BORROWING)
        self.school = {name: fact_id_for(SCHOOL, keys) for name, keys in self.SCHOOL_KEYS.items()}
        self.statement_keys = {name: self.STATEMENT_KEYS[name] for name in amounts}
        self.statement = {name: fact_id_for(BOX1, keys) for name, keys in self.statement_keys.items()}
        self.claims: dict[tuple[str, str, str], str] = {}
        self._serial = 0
        self._common: set[str] = set()

    def _name(self, tag: str) -> str:
        self._serial += 1
        return f"{tag}-{self._serial}"

    def _review(self, name: str) -> dict[str, Any]:
        from packages.tax.sli_relationship_review import prepare_review

        return prepare_review(self.log, self.registry, review_id=f"demo.track4.review.{name}",
                              shown_at="2026-10-03T10:00:00Z",
                              borrowing_refs=tuple(self.borrowing.values()),
                              schooling_fact_ids=tuple(self.school.values()),
                              statement_fact_ids=tuple(self.statement.values()))

    def _clause(self, kind: str, borrowing: str, target: str, response: str) -> dict[str, Any]:
        financing = kind == "financing"
        return {"borrowing_ref": self.borrowing[borrowing],
                "schooling_fact_id": self.school[target] if financing else None,
                "statement_fact_id": None if financing else self.statement[target],
                "financing_response": response if financing else "unanswered",
                "inclusion_response": "unanswered" if financing else response}

    def link(self, kind: str, borrowing: str, target: str, response: str = "yes") -> None:
        from packages.tax.sli_relationship_review import save_review

        name = self._name(f"{kind}-{borrowing}-{target}-{response}")
        saved = save_review(self.log, self.registry, self._review(name),
                            **self._clause(kind, borrowing, target, response),
                            actor=USER, at="2026-10-03T10:01:00Z",
                            submission_id=f"demo.track4.submission.{name}",
                            evidence_id=f"demo.evidence.track4.{name}")
        if kind in saved["claims"]:
            self.claims[(kind, borrowing, target)] = saved["claims"][kind]["finding_id"]

    def outcome(self, kind: str, borrowing: str, target: str, outcome: str) -> None:
        from packages.tax.sli_relationship_review import answer_review_claim, withdraw_review_claim

        finding_id = self.claims.pop((kind, borrowing, target))
        if outcome == "withdrawn":
            withdraw_review_claim(self.log, self.registry, finding_id=finding_id, actor=USER,
                                  at="2026-10-03T10:02:00Z")
            return
        name = self._name(f"{kind}-{borrowing}-{target}-{outcome}")
        answer_review_claim(self.log, self.registry, finding_id=finding_id, review=self._review(name),
                            **self._clause(kind, borrowing, target, outcome),
                            actor=USER, at="2026-10-03T10:02:00Z",
                            submission_id=f"demo.track4.submission.{name}",
                            evidence_id=f"demo.evidence.track4.{name}")

    def answer(self, question: str, borrowing: str, response: str) -> None:
        from packages.tax.sli_relationship_review import (
            prepare_borrowing_answer_review,
            save_borrowing_answer_review,
        )

        name = self._name(f"{question}-{borrowing}-{response}")
        review = prepare_borrowing_answer_review(
            self.log, self.registry, review_id=f"demo.track4.review.{name}", shown_at="2026-10-03T10:00:00Z",
            borrowing_refs=tuple(self.borrowing.values()))
        save_borrowing_answer_review(
            self.log, self.registry, review, borrowing_ref=self.borrowing[borrowing],
            question=QUESTIONS[question], response=response, actor=USER, at="2026-10-03T10:03:00Z",
            submission_id=f"demo.track4.submission.{name}", evidence_id=f"demo.evidence.track4.{name}")

    def common_answers(self, statement: str = "cedar", *, skip: tuple[str, ...] = (),
                       values: dict[str, str] | None = None) -> None:
        self._common.add(statement)
        self.old_answers(statement, skip=(REPLACED, *skip), values=values)

    def old_answers(self, statement: str = "cedar", *, skip: tuple[str, ...] = (),
                    values: dict[str, str] | None = None) -> None:
        for tail in ANSWER_TAILS:
            if tail in skip:
                continue
            value = (values or {}).get(tail, "yes")
            _append_source(self.log, self.registry, f"tax.us.2025.f1098e.{tail}",
                           self.statement_keys[statement], value,
                           self._name(f"track5-{tail}-{statement}"))

    def acts(self) -> tuple[dict[str, Any], ...]:
        return ActLog(self.log.path.parent, self.registry).read().acts


def _link_complete(
    ws: Return, borrowing: str, school: str, statement: str, *,
    loan: str | None = "yes", enroll: str | None = "yes", financing: bool = True,
) -> None:
    if financing:
        ws.link("financing", borrowing, school)
    ws.link("statement-inclusion", borrowing, statement)
    if loan is not None:
        ws.answer("loan", borrowing, loan)
    if enroll is not None:
        ws.answer("enroll", borrowing, enroll)


def _birch_old(ws: Return) -> None:
    ws.old_answers("birch")


def _d1_populate(ws: Return) -> None:
    ws.old_answers("cedar")
    _link_complete(ws, "autumn", "autumn", "cedar", enroll=None)
    _link_complete(ws, "spring", "spring", "cedar")
    ws.outcome("statement-inclusion", "spring", "cedar", "no")
    _birch_old(ws)


def adopt_current(ws: Return) -> None:
    """Re-adopt the current core once the relationships are recorded.

    The seeds were first built with one core adopted before review and a
    later one after; both are now the canonical core, so the second adoption
    (revision 2) is a plain re-adoption the session reads as current.
    """
    revision = ws.log.read().revision
    item = _support_act(revision, "package-adoption", _adoption_act(2))
    item["actor"] = USER
    item["act_id"] = "demo.track1.adoption.current"
    ws.log.append(item, expected_revision=revision)


OUT = ROOT / "packages" / "sample_data" / "sli_correction_t1"
CONTENT = OUT / "surface" / "content" / "app"

MANIFEST_ID = "demo.surface.sli-correction"
MANIFEST_VERSION = "v1"
RELEASE_ID = "demo.surface-release.sli-correction.2025"
RELEASE_VERSION = "v1"
ACT_ID = "demo.act.adopt.surface.sli-correction.v1"


def _document(value: Any) -> bytes:
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _jsonable(acts: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Round-trip through JSON so every seed act is a plain, serializable
    mapping, the same normalization every existing state already applied."""
    return [json.loads(json.dumps(act)) for act in acts]


def _validated(acts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    for revision, act in enumerate(acts):
        if act.get("committed_against") != revision:
            raise RuntimeError("seed acts are not sequentially committed from zero")
    return acts


def seed_acts_base() -> list[dict[str, Any]]:
    """Two supported forms, on different borrowings, on the current core."""

    ws = Return(amounts={"cedar": 1500.0, "birch": 800.0})
    with ws.raw:
        ws.link("financing", "autumn", "autumn")
        ws.link("statement-inclusion", "autumn", "cedar")
        ws.answer("loan", "autumn", "yes")
        ws.answer("enroll", "autumn", "yes")
        ws.common_answers("cedar")
        ws.link("financing", "spring", "spring")
        ws.link("statement-inclusion", "spring", "birch")
        ws.answer("loan", "spring", "yes")
        ws.answer("enroll", "spring", "yes")
        ws.common_answers("birch")
        adopt_current(ws)
        acts = _jsonable(ws.acts())
    return _validated(acts)


def seed_acts_d1() -> list[dict[str, Any]]:
    """Cedar carries two borrowings: Autumn (affirmed, with financing and a
    yes loan-cost/enrollment answer) and Spring, whose inclusion on Cedar is
    denied; Cedar's own standing rests on an older yes. Birch is
    older-method only, with no borrowing of its own (plan, Track 2 item 1,
    state "d1")."""

    ws = Return(wages=50000, amounts=STANDARD)
    with ws.raw:
        _d1_populate(ws)
        adopt_current(ws)
        acts = _jsonable(ws.acts())
    return _validated(acts)


def seed_acts_shared() -> list[dict[str, Any]]:
    """One borrowing ("Autumn study loan") included on both Cedar and Birch
    (plan, Track 2 item 1, state "shared")."""

    ws = Return(amounts={"cedar": 1200.0, "birch": 950.0})
    with ws.raw:
        ws.link("financing", "autumn", "autumn")
        ws.link("statement-inclusion", "autumn", "cedar")
        ws.link("statement-inclusion", "autumn", "birch")
        ws.answer("loan", "autumn", "yes")
        ws.answer("enroll", "autumn", "yes")
        ws.common_answers("cedar")
        ws.common_answers("birch")
        adopt_current(ws)
        acts = _jsonable(ws.acts())
    return _validated(acts)


def seed_acts_blocked() -> list[dict[str, Any]]:
    """Cedar's borrowing ("Autumn study loan") starts with a recorded "no"
    loan-cost answer, so Cedar starts blocked; Birch ("Spring study loan")
    is unaffected and stays plain-case (plan, Track 2 item 1, state
    "blocked" -- the no -> yes correction case; the mirror image of
    ``tests.test_sli_correction_session.FirstWorkingExample``'s
    post-correction state, seeded as the starting state instead)."""

    ws = Return(amounts={"cedar": 1500.0, "birch": 800.0})
    with ws.raw:
        ws.link("financing", "autumn", "autumn")
        ws.link("statement-inclusion", "autumn", "cedar")
        ws.answer("loan", "autumn", "no")
        ws.answer("enroll", "autumn", "yes")
        ws.common_answers("cedar")
        ws.link("financing", "spring", "spring")
        ws.link("statement-inclusion", "spring", "birch")
        ws.answer("loan", "spring", "yes")
        ws.answer("enroll", "spring", "yes")
        ws.common_answers("birch")
        adopt_current(ws)
        acts = _jsonable(ws.acts())
    return _validated(acts)


def _save_relationship(
    ws: Any, *, borrowing_ref: str, kind: str, response: str, actor: str, at: str, serial: int,
    schooling_fact_id: str | None = None, statement_fact_id: str | None = None,
) -> None:
    """Save one financing or statement-inclusion answer for an arbitrary
    borrowing reference -- the same shape as ``tests.test_sli_track4_support_chain
    .Workspace.link``, generalized past that helper's fixed ``self.borrowing``
    dict so a custom-labelled borrowing can be linked too."""
    from packages.tax.sli_relationship_review import prepare_review, save_review

    financing = kind == "financing"
    review = prepare_review(
        ws.log, ws.registry, review_id=f"demo.correction.review.dup.{serial}", shown_at=at,
        borrowing_refs=(borrowing_ref,),
        schooling_fact_ids=(schooling_fact_id,) if financing and schooling_fact_id is not None else (),
        statement_fact_ids=(statement_fact_id,) if not financing and statement_fact_id is not None else ())
    save_review(
        ws.log, ws.registry, review, borrowing_ref=borrowing_ref,
        schooling_fact_id=schooling_fact_id if financing else None,
        statement_fact_id=None if financing else statement_fact_id,
        financing_response=response if financing else "unanswered",
        inclusion_response=response if not financing else "unanswered",
        actor=actor, at=at, submission_id=f"demo.correction.submission.dup.{serial}",
        evidence_id=f"demo.evidence.correction.dup.{serial}")


def _save_borrowing_answer(
    ws: Any, *, borrowing_ref: str, question: str, response: str, actor: str, at: str, serial: int,
) -> None:
    """Save one ordinary-question answer for an arbitrary borrowing
    reference, generalized past ``Workspace.answer``'s fixed dict the same
    way ``_save_relationship`` generalizes ``Workspace.link``."""
    from packages.tax.sli_relationship_review import (
        prepare_borrowing_answer_review,
        save_borrowing_answer_review,
    )

    review = prepare_borrowing_answer_review(
        ws.log, ws.registry, review_id=f"demo.correction.review.dup.answer.{serial}", shown_at=at,
        borrowing_refs=(borrowing_ref,))
    save_borrowing_answer_review(
        ws.log, ws.registry, review, borrowing_ref=borrowing_ref, question=question, response=response,
        actor=actor, at=at, submission_id=f"demo.correction.submission.dup.answer.{serial}",
        evidence_id=f"demo.evidence.correction.dup.answer.{serial}")


def seed_acts_duplicate_labels() -> list[dict[str, Any]]:
    """Two borrowings both labelled "Starlight study loan" -- the sole,
    plain-case borrowing on Cedar, and the sole, plain-case borrowing on
    Birch -- distinguishable only by which form each is included on. A
    further, unlinked pair labelled "Twin study loan" is introduced with no
    relationships of its own and is truly identical (plan, Track 2 item 1,
    state "duplicate-labels"; item 5).

    The truly-identical pair is introduced in the same order
    ``tests.test_sli_correction_session._twin_borrowing_seed_acts`` already
    establishes is required: the first borrowing's answer is saved while it
    is still the only current borrowing with that label, and the second,
    relationship-free twin is introduced only afterward. Preparing a review
    against an *already*-indistinguishable pair is refused by
    ``_require_card_distinguishable_in_workspace``, which checks every
    current borrowing in the workspace, not merely the ones a caller
    selects.
    """

    ws = Return(amounts={"cedar": 1100.0, "birch": 900.0})
    with ws.raw:
        actor = USER
        starlight_cedar = "demo.correction.borrowing.starlight-cedar"
        starlight_birch = "demo.correction.borrowing.starlight-birch"
        twin_a = "demo.correction.borrowing.twin-a"
        twin_b = "demo.correction.borrowing.twin-b"

        introduce_borrowing_reference_durably(
            ws.log, ws.registry, reference_id=starlight_cedar, description="Starlight study loan",
            actor=actor, at="2026-10-09T00:00:00Z")
        _save_relationship(
            ws, borrowing_ref=starlight_cedar, kind="financing", schooling_fact_id=ws.school["autumn"],
            response="yes", actor=actor, at="2026-10-09T00:00:01Z", serial=1)
        _save_relationship(
            ws, borrowing_ref=starlight_cedar, kind="statement-inclusion",
            statement_fact_id=ws.statement["cedar"], response="yes", actor=actor,
            at="2026-10-09T00:00:02Z", serial=2)
        _save_borrowing_answer(
            ws, borrowing_ref=starlight_cedar, question="loan-paid-only-school-costs", response="yes",
            actor=actor, at="2026-10-09T00:00:03Z", serial=3)
        _save_borrowing_answer(
            ws, borrowing_ref=starlight_cedar, question="enrolled-at-least-half-time", response="yes",
            actor=actor, at="2026-10-09T00:00:04Z", serial=4)
        ws.common_answers("cedar")

        introduce_borrowing_reference_durably(
            ws.log, ws.registry, reference_id=starlight_birch, description="Starlight study loan",
            actor=actor, at="2026-10-09T00:00:05Z")
        _save_relationship(
            ws, borrowing_ref=starlight_birch, kind="financing", schooling_fact_id=ws.school["spring"],
            response="yes", actor=actor, at="2026-10-09T00:00:06Z", serial=5)
        _save_relationship(
            ws, borrowing_ref=starlight_birch, kind="statement-inclusion",
            statement_fact_id=ws.statement["birch"], response="yes", actor=actor,
            at="2026-10-09T00:00:07Z", serial=6)
        _save_borrowing_answer(
            ws, borrowing_ref=starlight_birch, question="loan-paid-only-school-costs", response="yes",
            actor=actor, at="2026-10-09T00:00:08Z", serial=7)
        _save_borrowing_answer(
            ws, borrowing_ref=starlight_birch, question="enrolled-at-least-half-time", response="yes",
            actor=actor, at="2026-10-09T00:00:09Z", serial=8)
        ws.common_answers("birch")

        introduce_borrowing_reference_durably(
            ws.log, ws.registry, reference_id=twin_a, description="Twin study loan", actor=actor,
            at="2026-10-09T00:00:10Z")
        _save_borrowing_answer(
            ws, borrowing_ref=twin_a, question="loan-paid-only-school-costs", response="yes",
            actor=actor, at="2026-10-09T00:00:11Z", serial=9)
        introduce_borrowing_reference_durably(
            ws.log, ws.registry, reference_id=twin_b, description="Twin study loan", actor=actor,
            at="2026-10-09T00:00:12Z")

        adopt_current(ws)
        acts = _jsonable(ws.acts())
    return _validated(acts)


STATE_BUILDERS = {
    "base": seed_acts_base,
    "d1": seed_acts_d1,
    "shared": seed_acts_shared,
    "duplicate-labels": seed_acts_duplicate_labels,
    "blocked": seed_acts_blocked,
}


def _seed_log(state: str) -> bytes:
    return b"".join(
        json.dumps(act, sort_keys=True, separators=(",", ":")).encode("utf-8") + b"\n"
        for act in STATE_BUILDERS[state]()
    )


def _content_entries() -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for path in sorted(CONTENT.rglob("*")):
        if not path.is_file():
            continue
        data = path.read_bytes()
        entries.append({
            "path": path.relative_to(CONTENT).as_posix(),
            "sha256": _sha256(data),
            "bytes": len(data),
        })
    return entries


def render_fixture_files() -> dict[str, bytes]:
    entries = _content_entries()
    manifest_body = {
        "schema": "surface-artifact.v1",
        "id": MANIFEST_ID,
        "version": MANIFEST_VERSION,
        # H4 (plan, Track 0 — readiness for implementation): resolution and
        # build never require Node; the one entry is already a built page.
        "build_command": "true",
        "entrypoint_html": "index.html",
        "entries": entries,
    }
    manifest_checksum = package_instance_checksum(manifest_body)
    manifest = dict(manifest_body, package_checksum=manifest_checksum)

    registry = {"packages": [
        {"id": MANIFEST_ID, "version": MANIFEST_VERSION, "checksum": manifest_checksum},
    ]}
    registry_bytes = _document(registry)
    release = {
        "schema": "release-registry.v1", "id": RELEASE_ID, "version": RELEASE_VERSION,
        "package_registry_sha256": _sha256(registry_bytes),
    }
    release_bytes = _document(release)
    adoption = {
        "schema": "act.v1", "act_id": ACT_ID, "kind": "surface-adoption",
        # Must match ``correction_session.SCOPE_USER``, since
        # ``select_current_adoption`` selects only that user's own adoption acts.
        "actor": "demo.user.filer", "at": "2026-10-08T00:00:00Z", "committed_against": 1,
        "payload": {
            "package": {"id": MANIFEST_ID, "version": MANIFEST_VERSION, "checksum": manifest_checksum},
            "release": {"id": RELEASE_ID, "version": RELEASE_VERSION,
                       "checksum": _sha256(release_bytes)},
            "scope": {"jurisdiction": "us", "year": "2025"}, "revision": 1,
            "audit": {"note": "synthetic SLI correction-session surface; non-authoritative"},
        },
    }

    files: dict[str, bytes] = {
        "surface/manifest/surface-artifact.sli-correction.v1.json": _document(manifest),
        "surface/registry/published-surface-artifacts.json": registry_bytes,
        f"surface/publication_surface/releases/{RELEASE_ID}.{RELEASE_VERSION}.json": release_bytes,
        "surface/adoptions/adopt-sli-correction-v1.json": _document(adoption),
    }
    # One seed act log per named state (plan, Track 2 item 1). Filenames are
    # ``correction_session.STATE_SEED_LOGS``'s own, so the runtime and this
    # generator can never drift apart on where a state's fixture lives.
    for state, path in STATE_SEED_LOGS.items():
        files[path.relative_to(CORRECTION_FIXTURE).as_posix()] = _seed_log(state)
    return files


def content_stats() -> tuple[int, int]:
    entries = _content_entries()
    return len(entries), sum(int(entry["bytes"]) for entry in entries)


def main() -> None:
    for relative, contents in render_fixture_files().items():
        target = OUT / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(contents)
    count, total = content_stats()
    print(f"sli_correction_t1 content: {count} entries, {total} bytes")
    print(f"sli_correction_t1 states seeded: {', '.join(sorted(STATE_SEED_LOGS))}")


if __name__ == "__main__":
    main()
