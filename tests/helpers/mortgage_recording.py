"""Cached mortgage bases and one-fold fixture acts for slice cases.

A grid case copies a base workspace built once per process, then appends the
answer and claim acts the durable recorders would write. One ``append_batch``
folds that prefix. Tests whose subject is recording, and the borrowing-recording
witness, keep calling the durable recorders.
"""

from __future__ import annotations

import copy
import hashlib
import json
import shutil
import tempfile
from pathlib import Path
from typing import Any, Mapping, Sequence

from packages.kernel.act_log import ActLog
from packages.kernel.facts import fact_id_for
from packages.tax import f1098_statement_recording as f1098_recording
from packages.tax import mortgage_borrowing_recording as borrowing_recording
from packages.tax.loader import load_f1098_circumstances_bundle, load_mortgage_borrowing_bundle, tax_registry

ACTOR = "demo.user.filer-1"
LOCAL_AT = "2026-10-23T16:01:35Z"
CLAIM_AT = "2026-10-23T16:02:00Z"
BOX1 = "tax.us.2025.f1098.box1-mortgage-interest"

_BASES: dict[str, Path] = {}
_BASE_ROOT = tempfile.TemporaryDirectory(prefix="mortgage-bases-")


def cached_mortgage_base(
    acts: Sequence[Mapping[str, Any]], introductions: tuple[tuple[str, str, str], ...],
) -> Path:
    """Return the saved workspace for this base, building it once per process.

    ``introductions`` are ``(reference_id, description, at)`` rows written by
    the durable borrowing introducer. A case copies the directory and records
    from there.
    """
    key = hashlib.sha256(
        json.dumps({"acts": acts, "introductions": introductions}, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    cached = _BASES.get(key)
    if cached is not None:
        return cached
    directory = Path(_BASE_ROOT.name) / f"base-{len(_BASES)}" / "workspace"
    registry = tax_registry()
    log = ActLog(directory, registry)
    log.append_batch([dict(row) for row in acts], expected_revision=0)
    for reference_id, description, at in introductions:
        borrowing_recording.introduce_mortgage_borrowing_reference_durably(
            log, registry, reference_id=reference_id, description=description, actor=ACTOR, at=at)
    _BASES[key] = directory
    return directory


def open_copied_base(
    destination: Path, acts: Sequence[Mapping[str, Any]], introductions: tuple[tuple[str, str, str], ...],
) -> ActLog:
    """Copy one cached base into ``destination`` and open it."""
    shutil.copytree(cached_mortgage_base(acts, introductions), destination)
    return ActLog(destination, tax_registry())


def _box1_ids(acts: Sequence[Mapping[str, Any]]) -> dict[tuple[str, str, str], str]:
    """Current box 1 finding id for each payer, statement, and tax year."""
    found: dict[tuple[str, str, str], str] = {}
    prefix = f"{BOX1}|"
    for row in acts:
        finding: Mapping[str, Any] | None = None
        payload = row.get("payload")
        if not isinstance(payload, Mapping):
            continue
        if row.get("kind") == "assertion":
            candidate = payload.get("finding")
            finding = candidate if isinstance(candidate, Mapping) else None
        elif row.get("kind") == "member-transition":
            member = payload.get("member")
            candidate = member.get("finding") if isinstance(member, Mapping) else None
            finding = candidate if isinstance(candidate, Mapping) else None
        if finding is None:
            continue
        fact_id = finding.get("fact_id")
        if not isinstance(fact_id, str) or not fact_id.startswith(prefix):
            continue
        binding = dict(part.split("=", 1) for part in fact_id[len(prefix):].split(",") if "=" in part)
        found[(binding.get("payer", ""), binding.get("statement", ""), binding.get("tax-year", ""))] = str(finding["id"])
    return found


def _response_meaning(claim: str, value: object) -> str:
    if claim == "no-one-else-owes-it" and value == "yes":
        return "no other obligor beyond the joint-filing spouses"
    if claim == "no-one-else-owes-it" and value == "no":
        return "an additional obligor exists"
    if claim == "annual-ceiling":
        return "upper bound on the borrowing's highest balance during 2025"
    if claim == "other-secured-home-debt" and value == "yes":
        return "other secured debt exists besides this exact borrowing"
    if claim == "other-secured-home-debt" and value == "no":
        return "no other secured debt besides this exact borrowing"
    return str(value)


class FixtureFold:
    """The fixture acts a durable recorder would append, held for one save."""

    def __init__(self, log: ActLog, registry: Any) -> None:
        self.log = log
        self.registry = registry
        self.start = log.read().revision
        self.revision = self.start
        self.pending: list[dict[str, Any]] = []
        self._circumstance_adopted = False
        self._mortgage_adopted = False
        self._mortgage_bundle: dict[str, Any] | None = None
        self._box1 = _box1_ids(log.read().acts)
        self._recognition: dict[str, str] = {}
        self._inclusions: list[dict[str, Any]] = []

    def _emit(self, act: dict[str, Any]) -> None:
        act["committed_against"] = self.revision
        self.pending.append(act)
        self.revision += 1

    def _fact_id(self, fact_type: str, keys: Mapping[str, str]) -> str:
        if self._mortgage_bundle is None:
            self._mortgage_bundle = load_mortgage_borrowing_bundle(self.registry)
        declared = next(row for row in self._mortgage_bundle["fact_types"] if row["id"] == fact_type)
        ordered = tuple((item["name"], keys[item["name"]]) for item in declared["identity_keys"])
        return fact_id_for(fact_type, ordered)

    def local(
        self, keys: Mapping[str, str], question: str, answer: str, submission_id: str, evidence_id: str, *,
        at: str = LOCAL_AT,
    ) -> str:
        """One Form 1098 answer, including the circumstance bundle on the first call."""
        suffix = f1098_recording._token(submission_id)
        if not self._circumstance_adopted:
            bundle = load_f1098_circumstances_bundle(self.registry, version="v2")
            self._emit(f1098_recording._act(
                self.revision, "bundle-adoption", {"bundle": bundle}, ACTOR, at, suffix))
            self._circumstance_adopted = True
        finding_id = f"f1098.answer.finding.{suffix}.{f1098_recording._token(question)}"
        contribution_id = f"f1098.answer.contribution.{suffix}.{f1098_recording._token(question)}"
        fact_id = fact_id_for(f"tax.us.2025.f1098.{question}", tuple(sorted(keys.items())))
        evidence = {
            "schema": "evidence.v1", "id": evidence_id, "kind": f1098_recording.ANSWER_EVIDENCE_KIND,
            "label": f"Recorded answer: {question}",
            "content": {"submission_id": submission_id, "statement": dict(keys), "question": question,
                        "answer": answer, "correction_target": None},
        }
        self._emit(f1098_recording._act(
            self.revision, "evidence-submitted", {"evidence": evidence}, ACTOR, at, suffix))
        contribution = {
            "schema": "contribution.v1", "id": contribution_id, "evidence_id": evidence_id,
            "content": {"mode": "manual-entry", "source": "f1098-statement-answer",
                        "claim_id": submission_id, "question": question},
        }
        self._emit(f1098_recording._act(
            self.revision, "contribution", {"contribution": contribution}, ACTOR, at, suffix))
        finding = {
            "schema": "finding.v1", "id": finding_id, "fact_id": fact_id, "value": answer,
            "basis": "attested", "evidence_ids": [evidence_id], "contribution_id": contribution_id,
        }
        self._emit(f1098_recording._act(
            self.revision, "assertion", {"finding": finding}, ACTOR, at, suffix))
        return finding_id

    def _comparison_support(self, borrowing_ref: str) -> dict[str, Any] | None:
        recognition = self._recognition.get(borrowing_ref)
        if recognition is None:
            return None
        rows = [row for row in self._inclusions if row["borrowing"] == borrowing_ref]
        if len(rows) != 2 or any(row["value"] != "affirmed" for row in rows):
            return None
        if len({row["source_fact_id"] for row in rows}) != 2:
            return None
        rows.sort(key=lambda row: (row["keys"]["payer"], row["keys"]["statement"], row["keys"]["tax-year"]))
        return {
            "borrowing": borrowing_ref, "tax_year": "2025", "recognition_finding_id": recognition,
            "reports": [
                {"keys": dict(row["keys"]), "inclusion_finding_id": row["finding_id"],
                 "box1_finding_id": row["box1_finding_id"], "source_fact_id": row["source_fact_id"]}
                for row in rows
            ],
        }

    def claim(
        self, claim: str, value: str | float | int, *, borrowing_ref: str,
        statement: Mapping[str, str] | None = None, peer_statement: Mapping[str, str] | None = None,
        submission_id: str | None = None, evidence_id: str | None = None, at: str = CLAIM_AT,
    ) -> str:
        """One borrowing claim, including the mortgage bundle on the first call."""
        fact_type, stored_value = borrowing_recording._fact_type_and_value(claim, value)
        if submission_id is None:
            submission_id = f"demo.mortgage.submission.{self.revision}"
        if evidence_id is None:
            evidence_id = f"demo.mortgage.evidence.{self.revision}"
        suffix = hashlib.sha256(f"{submission_id}\0{claim}\0{fact_type}".encode()).hexdigest()[:20]
        if not self._mortgage_adopted:
            bundle = load_mortgage_borrowing_bundle(self.registry)
            self._mortgage_bundle = bundle
            self._emit(borrowing_recording._act(
                self.revision, "bundle-adoption", {"bundle": bundle}, ACTOR, at, f"bundle.{suffix}"))
            self._mortgage_adopted = True
        keys = borrowing_recording._claim_keys(claim, borrowing_ref, None if statement is None else dict(statement))
        statement_source_finding_id = None
        if claim in {"report-inclusion", "payment-comparison"} and value != borrowing_recording.WITHDRAWN:
            if statement is None:
                raise AssertionError("report claim requires statement keys")
            box1_key = (statement["payer"], statement["statement"], statement["tax-year"])
            statement_source_finding_id = self._box1[box1_key]
        payment_context = None
        if claim == "payment-comparison" and value != borrowing_recording.WITHDRAWN:
            payment_context = self._comparison_support(borrowing_ref)
            if payment_context is None:
                raise AssertionError("payment comparison is not bound to two affirmed reports")
        finding_id = f"mortgage.borrowing.finding.{suffix}"
        contribution_id = f"mortgage.borrowing.contribution.{suffix}"
        evidence = {
            "schema": "evidence.v1", "id": evidence_id,
            "kind": "tax.mortgage.payment-comparison-answer" if claim == "payment-comparison"
            else "tax.mortgage.borrowing-answer",
            "label": f"Mortgage borrowing claim: {claim}",
            "content": {
                "submission_id": submission_id, "claim": claim, "value": stored_value,
                "question": borrowing_recording._QUESTIONS[claim],
                "borrowing_ref": borrowing_ref, "tax_year": "2025",
                "statement": copy.deepcopy(None if statement is None else dict(statement)),
                "correction_of_finding_id": None,
                "box1_finding_id": statement_source_finding_id,
                "peer_statement": copy.deepcopy(None if peer_statement is None else dict(peer_statement)),
                "comparison_support": copy.deepcopy(payment_context),
                "response_meaning": _response_meaning(claim, value),
            },
        }
        contribution_content: dict[str, Any] = {
            "mode": "manual-entry", "source": "mortgage-borrowing-claim", "claim": claim,
        }
        if claim == "payment-comparison":
            contribution_content.update({
                "value": stored_value, "borrowing_ref": borrowing_ref,
                "statement": copy.deepcopy(dict(statement or {})),
                "peer_statement": copy.deepcopy(dict(peer_statement or {})),
            })
        elif claim == "report-inclusion" and statement_source_finding_id is not None:
            contribution_content["box1_finding_id"] = statement_source_finding_id
        contribution = {
            "schema": "contribution.v1", "id": contribution_id, "evidence_id": evidence_id,
            "content": contribution_content,
        }
        finding = {
            "schema": "finding.v1", "id": finding_id, "fact_id": self._fact_id(fact_type, keys),
            "value": stored_value, "basis": "attested", "evidence_ids": [evidence_id],
            "contribution_id": contribution_id,
        }
        self._emit(borrowing_recording._act(
            self.revision, "evidence-submitted", {"evidence": evidence}, ACTOR, at, suffix))
        self._emit(borrowing_recording._act(
            self.revision, "contribution", {"contribution": contribution}, ACTOR, at, suffix))
        self._emit(borrowing_recording._act(
            self.revision, "assertion", {"finding": finding}, ACTOR, at, suffix))
        if claim == "continuing-borrowing" and stored_value == "yes":
            self._recognition[borrowing_ref] = finding_id
        elif claim == "report-inclusion" and statement is not None and statement_source_finding_id is not None:
            ordered = {
                "payer": statement["payer"], "statement": statement["statement"],
                "tax-year": statement["tax-year"], "borrowing": borrowing_ref,
            }
            self._inclusions.append({
                "borrowing": borrowing_ref, "keys": ordered, "finding_id": finding_id,
                "box1_finding_id": statement_source_finding_id,
                "source_fact_id": fact_id_for(BOX1, (
                    ("payer", statement["payer"]), ("statement", statement["statement"]),
                    ("tax-year", statement["tax-year"]))),
                "value": stored_value,
            })
        return finding_id

    def append_assertion(self, *, act_id: str, finding_id: str, fact_id: str, value: object, at: str) -> None:
        """One raw assertion the grid writes beside the recorder, inside the same save."""
        self._emit({
            "schema": "act.v1", "act_id": act_id, "kind": "assertion", "actor": ACTOR, "at": at,
            "committed_against": self.revision,
            "payload": {"finding": {
                "schema": "finding.v1", "id": finding_id, "fact_id": fact_id, "value": value,
                "basis": "attested", "evidence_ids": [],
            }},
        })

    def flush(self) -> None:
        """Write the staged fixture acts as one save."""
        if not self.pending:
            return
        self.log.append_batch(self.pending, expected_revision=self.start)
        self.pending = []
        self.start = self.revision
