"""Synthetic ActLog workspaces for the student-loan recorder and rule tests."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from typing import Any, cast

from packages.derivation.loader import DerivationSchemas, workspace_registry
from packages.kernel.act_log import ActLog
from packages.kernel.contribution import apply_contribution_batch
from packages.kernel.currency import compute_currency
from packages.kernel.facts import fact_id_for, facts_of
from packages.kernel.findings import project
from packages.tax.loader import install_domain_scoped_supersession, load_sli_relationship_source_bundle
from packages.tax.sli_relationship_recording import introduce_borrowing_reference_durably
from tests import core_v1
from tests.helpers.current_core_upgrade import base_return
from tests.support import act, demo_entity, demo_evidence

USER = "demo.user.filer"
SCOPE = {"jurisdiction": "us", "year": "2025"}

BOX1 = "tax.us.2025.f1098e.box1-student-loan-interest"
SCHOOL = "tax.us.2025.sli.schooling-situation"
FIN = "tax.us.2025.sli.financing-relationship"
INCL = "tax.us.2025.sli.statement-inclusion-relationship"
LOAN = "tax.us.2025.sli.loan-paid-only-school-costs"
ENROLL = "tax.us.2025.sli.enrolled-at-least-half-time"
MARKER = "tax.us.2025.sli.statement-inclusion-applicability-unestablished"

BOX2 = "tax.us.2025.f1098e.box2-checked-authority"
QUESTIONS = {"loan": "loan-paid-only-school-costs", "enroll": "enrolled-at-least-half-time"}


ANSWER_TAILS = (
    "no-related-person-interest",
    "no-qualified-employer-plan-interest",
    "no-non-qualified-loan-component",
    "no-employer-educational-assistance-interest",
    "no-qtp-earnings-used",
)
REPLACED = "no-non-qualified-loan-component"
COMMON = tuple(tail for tail in ANSWER_TAILS if tail != REPLACED)




def _source_acts(
    revision: int, fact_type: str, keys: tuple[tuple[str, str], ...], value: Any, label: str,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    evidence_id = f"demo.evidence.track14.{label}"
    contribution_id = f"demo.contribution.track14.{label}"
    finding = {"schema": "finding.v1", "id": f"demo.finding.track14.{label}",
               "fact_id": fact_id_for(fact_type, keys), "value": value, "basis": "attested",
               "evidence_ids": [evidence_id], "contribution_id": contribution_id}
    evidence = act(revision, "evidence-submitted", {"evidence": demo_evidence(
        evidence_id, "Synthetic Track 14 answer", {"label": label})})
    contribution = act(revision + 1, "contribution", {"contribution": {
        "schema": "contribution.v1", "id": contribution_id, "evidence_id": evidence_id,
        "content": {"mode": "manual-entry", "synthetic": True},
    }})
    assertion = act(revision + 2, "assertion", {"finding": finding})
    return evidence, contribution, assertion


def append_source(log: ActLog, registry: Any, fact_type: str, keys: tuple[tuple[str, str], ...],
                  value: Any, label: str) -> str:
    before = log.read()
    evidence, contribution, assertion = _source_acts(before.revision, fact_type, keys, value, label)
    base = project((*before.acts, evidence), registry)
    admitted = apply_contribution_batch(base, contribution_act=contribution,
                                        successor_acts=[assertion], registry=registry,
                                        record_id=f"demo.contribution-record.track14.{label}")
    if admitted.terminal_record["phase"] != "completed":
        raise AssertionError(admitted.terminal_record)
    for item in (evidence, contribution, assertion):
        log.append(item, expected_revision=log.read().revision)
    return cast(str, assertion["payload"]["finding"]["fact_id"])


def _relationship_bundle_without_answers() -> dict[str, Any]:
    """A limited workspace vocabulary that can record links but lacks borrowing answers."""
    bundle = load_sli_relationship_source_bundle()
    bundle["version"] = "v1"
    bundle["fact_types"] = [
        declaration for declaration in bundle["fact_types"] if declaration["id"] not in {LOAN, ENROLL}
    ]
    return bundle


def _current_source_finding(acts: tuple[dict[str, Any], ...], registry: Any, fact_id: str) -> dict[str, Any]:
    state = project(acts, registry)
    current = compute_currency(state).current_finding_ids
    [finding] = [state.findings[fid] for fid in current if state.findings[fid].get("fact_id") == fact_id]
    return finding.to_json()


class Workspace:
    """Two borrowings, two schoolings, two statements, recorded durably."""

    def __init__(self, *, relationship_bundle: dict[str, Any] | None = None) -> None:
        self.raw = tempfile.TemporaryDirectory(prefix="sli-track4-")
        schemas = DerivationSchemas()
        self.registry = install_domain_scoped_supersession(schemas.registry)
        self.log = ActLog(Path(self.raw.name) / "workspace", self.registry)
        bundle = relationship_bundle if relationship_bundle is not None else load_sli_relationship_source_bundle()
        for adopted in (core_v1.load_content("f1098e.bundle.json"), bundle):
            revision = self.log.read().revision
            self.log.append(act(revision, "bundle-adoption", {"bundle": adopted}), expected_revision=revision)
        self.borrowing = {"autumn": "demo.borrowing.autumn", "spring": "demo.borrowing.spring"}
        for name, reference in self.borrowing.items():
            introduce_borrowing_reference_durably(
                self.log, self.registry, reference_id=reference, description=f"{name.title()} study loan",
                actor=USER, at="2026-10-03T09:00:00Z")
        entities = [
            ("demo.period.autumn24", "Autumn 2024", "tax.us.educational-period"),
            ("demo.period.spring25", "Spring 2025", "tax.us.educational-period"),
            ("demo.institution.river", "Riverside College", "tax.us.educational-institution"),
            ("demo.programme.bsc", "BSc", "tax.us.educational-programme"),
            ("demo.lender.cedar", "Cedar Servicing", "tax.us.student-loan-lender"),
            ("demo.lender.birch", "Birch Servicing", "tax.us.student-loan-lender"),
            ("demo.statement.cedar", "2025 Form 1098-E from Cedar", "tax.us.1098e-statement"),
            ("demo.statement.birch", "2025 Form 1098-E from Birch", "tax.us.1098e-statement"),
        ]
        for identity, label, kind in entities:
            revision = self.log.read().revision
            self.log.append(act(revision, "entity-introduced", {"entity": demo_entity(identity, label, kind)}),
                            expected_revision=revision)
        self.school = {
            "autumn": append_source(
                self.log, self.registry, SCHOOL,
                (("period", entities[0][0]), ("institution", entities[2][0]), ("programme", entities[3][0])),
                "Riverside College, BSc, autumn 2024", "track4-school-autumn"),
            "spring": append_source(
                self.log, self.registry, SCHOOL,
                (("period", entities[1][0]), ("institution", entities[2][0]), ("programme", entities[3][0])),
                "Riverside College, BSc, spring 2025", "track4-school-spring"),
        }
        self.statement_keys = {
            "cedar": (("lender", entities[4][0]), ("statement", entities[6][0]), ("tax-year", "2025")),
            "birch": (("lender", entities[5][0]), ("statement", entities[7][0]), ("tax-year", "2025")),
        }
        for name, keys in self.statement_keys.items():
            append_source(
                self.log, self.registry, BOX2,
                keys, False, f"track4-box2-{name}",
            )
        self.statement = {
            "cedar": append_source(self.log, self.registry, BOX1, self.statement_keys["cedar"],
                                            1250.0, "track4-statement-cedar"),
            "birch": append_source(self.log, self.registry, BOX1, self.statement_keys["birch"],
                                            1800.0, "track4-statement-birch"),
        }
        self.claims: dict[tuple[str, str, str], str] = {}
        self._serial = 0

    def _name(self, tag: str) -> str:
        self._serial += 1
        return f"{tag}-{self._serial}"

    def _review(self, name: str) -> dict[str, Any]:
        from packages.tax.sli_relationship_review import prepare_review

        return prepare_review(self.log, self.registry, review_id=f"demo.review.{name}",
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
        """Save one financing or statement-inclusion answer through the review."""
        from packages.tax.sli_relationship_review import save_review

        name = self._name(f"{kind}-{borrowing}-{target}-{response}")
        saved = save_review(self.log, self.registry, self._review(name),
                            **self._clause(kind, borrowing, target, response),
                            actor=USER, at="2026-10-03T10:01:00Z",
                            submission_id=f"demo.submission.{name}",
                            evidence_id=f"demo.evidence.{name}")
        if kind in saved["claims"]:
            self.claims[(kind, borrowing, target)] = saved["claims"][kind]["finding_id"]

    def outcome(self, kind: str, borrowing: str, target: str, outcome: str) -> None:
        """Answer cannot-tell or no on an affirmed link, or withdraw it."""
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
                            submission_id=f"demo.submission.{name}",
                            evidence_id=f"demo.evidence.{name}")

    def answer(self, question: str, borrowing: str, response: str) -> None:
        """Answer one of the two ordinary borrowing questions."""
        from packages.tax.sli_relationship_review import (
            prepare_borrowing_answer_review,
            save_borrowing_answer_review,
        )

        name = self._name(f"{question}-{borrowing}-{response}")
        review = prepare_borrowing_answer_review(
            self.log, self.registry, review_id=f"demo.review.{name}", shown_at="2026-10-03T10:00:00Z",
            borrowing_refs=tuple(self.borrowing.values()))
        save_borrowing_answer_review(
            self.log, self.registry, review, borrowing_ref=self.borrowing[borrowing],
            question=QUESTIONS[question], response=response, actor=USER, at="2026-10-03T10:03:00Z",
            submission_id=f"demo.submission.{name}", evidence_id=f"demo.evidence.{name}")

    def plain(self, borrowing: str = "autumn", school: str = "autumn", statement: str = "cedar") -> None:
        """One loan, one schooling, one statement, both answers yes."""
        self.link("financing", borrowing, school)
        self.link("statement-inclusion", borrowing, statement)
        self.answer("loan", borrowing, "yes")
        self.answer("enroll", borrowing, "yes")

    def retract_source(self, fact_id: str) -> str:
        """End the current finding of a source under ADR 0073; returns its finding id."""
        finding_id = str(_current_source_finding(self.acts(), self.registry, fact_id)["id"])
        revision = self.log.read().revision
        self.log.append(act(revision, "finding-retracted", {"finding_id": finding_id}), expected_revision=revision)
        return finding_id

    def adopt_current(self) -> None:
        revision = self.log.read().revision
        item = act(revision, "package-adoption", core_v1.adoption_payload(revision=revision, scope=SCOPE))
        item["actor"] = USER
        self.log.append(item, expected_revision=revision)

    adopt_v39 = adopt_current  # Compatibility for workspace builders.

    def doubt(self, statement: str) -> None:
        """The person names a statement but cannot tell which loan it covers."""
        from packages.tax.sli_relationship_review import save_review

        name = self._name(f"doubt-{statement}")
        save_review(self.log, self.registry, self._review(name), borrowing_ref=None,
                    schooling_fact_id=None, statement_fact_id=self.statement[statement],
                    financing_response="unanswered", inclusion_response="cannot-tell",
                    actor=USER, at="2026-10-03T10:04:00Z",
                    submission_id=f"demo.submission.{name}", evidence_id=f"demo.evidence.{name}")

    def unscoped_rewrite(self, statement: str, amount: float) -> None:
        """A box 1 rewrite written before the ADR 0077 Part 5 step existed."""
        pre_review_log = ActLog(self.log.path.parent, DerivationSchemas().registry, undeclared_test_log=True)
        append_source(pre_review_log, self.registry, BOX1,
                               self.statement_keys[statement], amount, self._name(f"track4-unscoped-{statement}"))

    def reviewed_amount_only(self, statement: str, amount: float) -> None:
        from packages.tax.sli_relationship_review import apply_statement_correction_review

        name = self._name(f"amount-only-{statement}")
        apply_statement_correction_review(
            self.log, self.registry, review=self._review(name), statement_fact_id=self.statement[statement],
            scope="amount-only", borrowing_ref=None, finding_id=None, actor=USER, at="2026-10-03T10:05:00Z",
            submission_id=f"demo.submission.{name}", evidence_id=f"demo.evidence.{name}",
            corrected_box1_total=amount, source_correction_id=f"demo.correction.{name}")

    def acts(self) -> tuple[dict[str, Any], ...]:
        """A fresh recovery of the saved log."""
        return ActLog(self.log.path.parent, self.registry).read().acts

    def inclusion_fact_id(self, borrowing: str, statement: str) -> str:
        return fact_id_for(INCL, self.statement_keys[statement] + (("borrowing", self.borrowing[borrowing]),))

    def current_finding(self, fact_type: str, keys: tuple[tuple[str, str], ...]) -> str:
        return str(_current_source_finding(self.acts(), self.registry, fact_id_for(fact_type, keys))["id"])


_BASES: dict[tuple[Any, ...], Path] = {}
_BASE_ROOT = tempfile.TemporaryDirectory(prefix="sli-track5-bases-")


def _registry() -> Any:
    return install_domain_scoped_supersession(workspace_registry())


def _worksheet_base_rows(rows: list[dict[str, Any]], *, neighbors: bool) -> list[dict[str, Any]]:
    """Keep the acts that introduce the slice's source vocabulary and findings."""
    from tests.helpers.sli_worksheet import worksheet_slice

    material = worksheet_slice(neighbors=neighbors).material
    fact_ids = {fact["id"] for fact in material.fact_types}
    families = {family["id"] for family in material.families}
    selected: list[dict[str, Any]] = []
    horizons: set[str] = set()
    for row in rows:
        payload = row["payload"]
        kind = row["kind"]
        if kind == "bundle-adoption":
            if not any(fact["id"] in fact_ids for fact in payload["bundle"]["fact_types"]):
                continue
        if kind in {"horizon-genesis", "member-transition"}:
            if payload["family"]["id"] not in families:
                continue
            horizons.add(payload["horizon_id"] if kind == "horizon-genesis" else payload["successor"]["id"])
        if kind == "assertion":
            fact_id = payload["finding"]["fact_id"]
            horizon = fact_id.partition("family-horizon=")[2].partition(",")[0]
            if fact_id.partition("|")[0] not in fact_ids or (horizon and horizon not in horizons):
                continue
        selected.append({**row, "committed_against": len(selected)})
    return selected


def _base_log(
    wages: float, bundle_version: str, amounts: tuple[tuple[str, float], ...], neighbors: bool | None,
) -> Path:
    """Build (once per process) the saved return every case starts from.

    A synthetic return whose total income is the wages; the Form 1098-E
    family closed on its genesis horizon; the relationship bundle; two
    borrowings, two schoolings and the named statements, each box 1 with its
    box 2 companion first. Cases copy the saved log and record from there.
    """
    key = (wages, bundle_version, amounts, neighbors)
    if key in _BASES:
        return _BASES[key]
    directory = Path(_BASE_ROOT.name) / f"base-{len(_BASES)}" / "workspace"
    registry = _registry()
    log = ActLog(directory, registry)
    base_acts = base_return()
    [wage_finding] = [
        row["payload"]["member"]["finding"]
        for row in base_acts
        if row["kind"] == "member-transition" and row["payload"]["family"]["id"] == "tax.us.2025.w2"
    ]
    wage_finding["value"] = wages
    if neighbors is not None:
        base_acts = _worksheet_base_rows(base_acts, neighbors=neighbors)
    for index, row in enumerate(base_acts):
        row["act_id"] = f"demo.track5.base.{index:03d}"
    log.append_batch(base_acts, expected_revision=0)

    def append(kind: str, payload: dict[str, Any]) -> None:
        revision = log.read().revision
        log.append(act(revision, kind, payload), expected_revision=revision)

    bundle = load_sli_relationship_source_bundle() if bundle_version == "v2" else _relationship_bundle_without_answers()
    append("bundle-adoption", {"bundle": bundle})
    for name, reference in Return.BORROWING.items():
        introduce_borrowing_reference_durably(log, registry, reference_id=reference,
                                              description=f"{name.title()} study loan", actor=USER,
                                              at="2026-10-03T09:00:00Z")
    sources: list[tuple[str, tuple[tuple[str, str], ...], str | bool | float, str]] = [
        (SCHOOL, Return.SCHOOL_KEYS["autumn"], "Riverside College, BSc, autumn 2024", "track5-school-autumn"),
        (SCHOOL, Return.SCHOOL_KEYS["spring"], "Riverside College, BSc, spring 2025", "track5-school-spring"),
    ]
    for statement, amount in amounts:
        statement_keys = Return.STATEMENT_KEYS[statement]
        sources.extend([
            (BOX2, statement_keys, False, f"track5-box2-{statement}"),
            (BOX1, statement_keys, amount, f"track5-box1-{statement}"),
        ])

    if neighbors is None:
        for identity, label, kind in Return.ENTITIES:
            append("entity-introduced", {"entity": demo_entity(identity, label, kind)})
        for fact_type, keys, value, label in sources:
            append_source(log, registry, fact_type, keys, value, label)
    else:
        # Each slice worker builds its own cold seed. Admit the fixture
        # entities and source records in one fold, in their original order.
        revision = log.read().revision
        seed = [
            act(revision + index, "entity-introduced", {"entity": demo_entity(identity, label, kind)})
            for index, (identity, label, kind) in enumerate(Return.ENTITIES)
        ]
        for fact_type, keys, value, label in sources:
            seed.extend(_source_acts(revision + len(seed), fact_type, keys, value, label))
        log.append_batch(seed, expected_revision=revision)
    _adopt(log)
    _BASES[key] = directory
    return directory


def _adopt(log: ActLog) -> None:
    """Record the current core adoption in the saved workspace."""
    revision = log.read().revision
    item = act(revision, "package-adoption", core_v1.adoption_payload(revision=revision, scope=SCOPE))
    item["actor"] = USER
    log.append(item, expected_revision=revision)


class Return(Workspace):
    """Recorder-built workspace on either a full return or the slice's base acts.

    By default callers get the full prefix for live resolution. A worksheet
    grid selects the bounded or neighboring-line slice with ``neighbors``.
    """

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

    def __init__(self, *, wages: float = 50000, amounts: dict[str, float] | None = None,
                 bundle_version: str = "v2", neighbors: bool | None = None) -> None:
        amounts = {"cedar": 3000.0} if amounts is None else amounts
        base = _base_log(wages, bundle_version, tuple(sorted(amounts.items())), neighbors)
        self.raw = tempfile.TemporaryDirectory(prefix="sli-track5-")
        shutil.copytree(base, Path(self.raw.name) / "workspace")
        self.registry = _registry()
        self.log = ActLog(Path(self.raw.name) / "workspace", self.registry)
        self.borrowing = dict(self.BORROWING)
        self.school = {name: fact_id_for(SCHOOL, keys) for name, keys in self.SCHOOL_KEYS.items()}
        self.statement_keys = {name: self.STATEMENT_KEYS[name] for name in amounts}
        self.statement = {name: fact_id_for(BOX1, keys) for name, keys in self.statement_keys.items()}
        self.claims: dict[tuple[str, str, str], str] = {}
        self._serial = 0
        self._common: set[str] = set()
        self._slice_prefix = neighbors is not None

    def plain(self, borrowing: str = "autumn", school: str = "autumn", statement: str = "cedar") -> None:
        """Track 4's plain case, plus the four retained answers the statement still needs."""
        super().plain(borrowing, school, statement)
        if statement not in self._common:
            self.common_answers(statement)

    def common_answers(self, statement: str = "cedar", *, skip: tuple[str, ...] = (),
                       values: dict[str, str] | None = None) -> None:
        """Record the four statement answers the worksheet always reads."""
        self._common.add(statement)
        self.old_answers(statement, skip=(REPLACED, *skip), values=values)

    def old_answers(self, statement: str = "cedar", *, skip: tuple[str, ...] = (),
                    values: dict[str, str] | None = None) -> None:
        """The five older yes/no answers on one statement."""
        answers = [
            (f"tax.us.2025.f1098e.{tail}", (values or {}).get(tail, "yes"), self._name(f"track5-{tail}-{statement}"))
            for tail in ANSWER_TAILS if tail not in skip
        ]
        keys = self.statement_keys[statement]
        if self._slice_prefix and answers:
            # Fixture answers retain the same evidence and contribution acts.
            # One save admits the whole prefix before the grid runs either rule engine.
            revision = self.log.read().revision
            acts = [item for index, (fact_type, value, label) in enumerate(answers)
                    for item in _source_acts(revision + 3 * index, fact_type, keys, value, label)]
            self.log.append_batch(acts, expected_revision=revision)
        else:
            for fact_type, value, label in answers:
                append_source(self.log, self.registry, fact_type, keys, value, label)
