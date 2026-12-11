"""Disposable reader surfaces for the experimental relationship tracks.

The Track 6b generator seals disposable ``demo.*`` reader rules into a copy
of the core v1 package. ``prepare_case`` returns that surface with the exact
``PackageValidation`` the generator ran on it, so a reader slice is cut from
compiled members, never from raw documents.

Track 9's synthetic relationship account vocabulary lives here too: Tracks 9,
10 and 12 record it. All identities are synthetic ``demo.*``.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from packages.derivation.package_validation import PackageValidation, validate_package
from tests import core_v1
from tests.helpers.current_core_upgrade import base_return
from tests.support import act, demo_entity, demo_evidence
from tests.test_form_1099_withholding import _assert, _close, _head, _introduce, _transition
from tests.test_refund_or_amount_owed_track1 import _finish

ROOT = Path(__file__).resolve().parents[2]
TRACK6B_GENERATOR = ROOT / "tools/presentation_harness/examples/generate_track6b_saved_presentations.py"
_P = "tax.us.2025."
_F1098E_FAMILY = _P + "f1098e.1"
_F1098E_BOX1 = _P + "f1098e.box1-student-loan-interest"
_F1098E_BOX2 = _P + "f1098e.box2-checked-authority"
_F1098E_CLOSURE = _F1098E_FAMILY + ".source-closure"
_F1098E_WITNESS_TAILS = (
    "no-related-person-interest",
    "no-qualified-employer-plan-interest",
    "no-non-qualified-loan-component",
    "no-employer-educational-assistance-interest",
    "no-qtp-earnings-used",
)


class V1DisposableSurface:
    """Copy of the core v1 content/release surface for disposable package mutations."""

    def __init__(self, root: Path, *, user: str) -> None:
        self.root = root
        self.members = root / "members"
        self.releases = root / "releases"
        shutil.copytree(core_v1.CONTENT, self.members)
        shutil.copytree(core_v1.RELEASE.parent, self.releases)
        self.adoption: dict[str, Any] = {
            "schema": "act.v1",
            "act_id": "demo.track6b.adopt.core.v1",
            "kind": "package-adoption",
            "actor": user,
            "at": "2026-09-27T12:10:00Z",
            "committed_against": 0,
            "payload": core_v1.adoption_payload(
                revision=1,
                scope={"jurisdiction": "us", "year": "2025"},
                note="demo.track6b.adopt.core.v1",
            ),
        }


def _drop_fact_types(acts: list[dict[str, Any]], types: set[str]) -> list[dict[str, Any]]:
    kept: list[dict[str, Any]] = []
    for row in acts:
        payload = row.get("payload") or {}
        candidates = [payload.get("finding")]
        member = payload.get("member")
        if isinstance(member, dict):
            candidates.append(member.get("finding"))
        if any(isinstance(f, dict) and str(f.get("fact_id", "")).split("|", 1)[0] in types for f in candidates):
            continue
        kept.append(row)
    return kept


def _v1_f1098e_acts(
    module: Any,
    *,
    statements: list[Any],
    close: bool = True,
    wages: int = 50000,
    **_extra: Any,
) -> list[dict[str, Any]]:
    del wages  # base_return() already carries single wages = 50,000
    acts = _drop_fact_types(base_return(), {_F1098E_CLOSURE})
    head = _head(acts, _F1098E_FAMILY)
    seen_lenders: set[str] = set()
    for idx, spec in enumerate(statements):
        if spec.lender not in seen_lenders:
            _introduce(acts, spec.lender, "tax.us.student-loan-lender")
            seen_lenders.add(spec.lender)
        acts.append({
            "schema": "act.v1",
            "act_id": f"demo.track6b.stmt.entity.{idx}",
            "actor": module.USER,
            "at": f"2026-09-27T11:0{idx}:00Z",
            "committed_against": len(acts),
            "kind": "entity-introduced",
            "payload": {"entity": {"schema": "entity.v1", "id": spec.stmt,
                                   "kind": "tax.us.1098e-statement", "label": spec.stmt}},
        })
        keys = (("lender", spec.lender), ("statement", spec.stmt))
        box2 = getattr(spec, "box2", False)
        _assert(acts, f"demo.f1098e.box2.{idx}", _F1098E_BOX2, keys, box2)
        head = _transition(
            acts, (_F1098E_FAMILY, "v1"), head, f"demo.f1098e.h{idx + 1}",
            f"demo.f1098e.box1.{idx}", _F1098E_BOX1, keys, spec.box1,
        )
        witnesses = getattr(spec, "witnesses", None) or {}
        for tail in _F1098E_WITNESS_TAILS:
            _assert(acts, f"demo.f1098e.witness.{idx}.{tail}", _P + "f1098e." + tail, keys,
                    witnesses.get(tail, "yes"))
    if close:
        _close(acts, _F1098E_CLOSURE, head, "demo.f1098e.closure")
    return _finish(acts, note="demo.track6b.f1098e")


def track6b_generator() -> Any:
    """A fresh generator module on core v1. Callers may patch its hooks.

    Its package validation is recorded as ``last_validation`` so the caller
    can cut a slice from what the generator actually admitted.
    """
    spec = importlib.util.spec_from_file_location("track6b_sli_reader_surface", TRACK6B_GENERATOR)
    if spec is None or spec.loader is None:
        raise AssertionError(f"cannot load prototype package helper at {TRACK6B_GENERATOR}")
    module = cast(Any, importlib.util.module_from_spec(spec))
    spec.loader.exec_module(module)
    module.PACKAGE_FILE = core_v1.PACKAGE.name
    module.REGISTRY_FILE = core_v1.REGISTRY.name
    module.RELEASE_FILE = core_v1.RELEASE.name
    module.DisposableSurface = lambda root: V1DisposableSurface(root, user=module.USER)
    module._f1098e_acts = lambda **kwargs: _v1_f1098e_acts(module, **kwargs)
    module.last_validation = None

    def recording_validate(*args: Any, **kwargs: Any) -> PackageValidation:
        result = validate_package(*args, **kwargs)
        module.last_validation = result
        return result

    module.validate_package = recording_validate
    return module


@dataclass(frozen=True)
class PreparedCase:
    surface: Any
    package: dict[str, Any]
    validation: PackageValidation
    acts: list[dict[str, Any]]


def package_on_surface(surface: Any) -> dict[str, Any]:
    """The sealed package the disposable surface adopted."""
    return cast(dict[str, Any], json.loads((surface.members / core_v1.PACKAGE.name).read_text("utf-8")))


def prepare_case(generator: Any, name: str, root: Path = ROOT) -> PreparedCase:
    """Seal the generator's disposable package and return its validation."""
    surface, acts, resolved = generator._prepare_case(name, root)
    validation = generator.last_validation
    if validation is None or validation.resolved_members is not resolved:
        raise AssertionError("the generator's admitted members are not its recorded validation")
    return PreparedCase(surface, package_on_surface(surface), validation, acts)


def generator_surface(surface: Any) -> Any:
    return track6b_generator()._surface(surface)


def prototype_relationship_acts(
    generator: Any,
) -> tuple[PreparedCase, list[dict[str, Any]], list[dict[str, Any]], str]:
    """Add manually supplied statement-to-borrowing claims to a validated demo surface.

    The added claims are synthetic prototype inputs. There is no ordinary
    schooling/financing recorder behind them. Returns the prepared case, the
    acts before and after the S1 -> borrowing A retraction, and that finding id.
    """
    prepared = prepare_case(generator, "ordinary", ROOT)
    acts = prepared.acts
    adoption = acts.pop()
    relationships = (
        ("s1", "a"), ("s1", "b"), ("s2", "a"),
    )
    finding_ids: dict[tuple[str, str], str] = {}
    introduced_borrowings: set[str] = set()
    for index, (statement, borrowing_suffix) in enumerate(relationships):
        borrowing = f"demo.track8.borrowing.{borrowing_suffix}"
        lender = f"demo.lender.reader.{statement}"
        statement_id = f"demo.statement.reader.{statement}"
        if borrowing not in introduced_borrowings:
            acts.append({
                "schema": "act.v1", "act_id": f"demo.track8.relationship.entity.{index}",
                "actor": generator.USER, "at": f"2026-09-28T12:0{index}:00Z",
                "committed_against": len(acts), "kind": "entity-introduced",
                "payload": {"entity": {"schema": "entity.v1", "id": borrowing,
                                         "kind": "demo.sli-borrowing", "label": "Synthetic borrowing"}},
            })
            introduced_borrowings.add(borrowing)
        finding_id = f"demo.finding.track8.statement-borrowing.{statement}.{borrowing_suffix}"
        finding_ids[(statement, borrowing_suffix)] = finding_id
        fact_id = (
            f"{generator.LINKS}|lender={lender},statement={statement_id},tax-year=2025,"
            f"borrowing={borrowing}"
        )
        acts.append({
            "schema": "act.v1", "act_id": f"demo.track8.relationship.assertion.{index}",
            "actor": generator.USER, "at": f"2026-09-28T12:1{index}:00Z",
            "committed_against": len(acts), "kind": "assertion",
            "payload": {"finding": generator._attested(finding_id, fact_id, {})},
        })
    acts.append(adoption)
    initial = generator._renumber(list(acts))
    # Retraction removes only S1 -> borrowing A. The same borrowing remains
    # connected to S2, and S1 -> borrowing B remains current.
    acts.append({
        "schema": "act.v1", "act_id": "demo.track8.relationship.retract-s1-a",
        "actor": generator.USER, "at": "2026-09-28T12:40:00Z",
        "committed_against": len(acts), "kind": "finding-retracted",
        "payload": {"finding_id": finding_ids[("s1", "a")]},
    })
    return prepared, initial, generator._renumber(acts), finding_ids[("s1", "a")]


def snapshot(result: Any) -> dict[str, Any]:
    """Dispositions and publications of one run, without order."""
    return {
        "dispositions": sorted(
            [(row.get("artifact_id"), row.get("symbol"), row["disposition"],
              row.get("finding_id"), row.get("code"), row.get("missing"))
             for row in result.dispositions],
            key=lambda row: json.dumps(row, sort_keys=True),
        ),
        "publications": sorted(
            [(item.finding["symbol"], item.finding.get("value"), item.finding.get("pins"))
             for item in result.publications],
            key=lambda row: json.dumps(row, sort_keys=True),
        ),
    }


# --- Track 9's synthetic relationship account -------------------------------

ACCOUNT_TYPE = "demo.sli.relationship-account"
ACCOUNT_ID = "demo.sli.account.unresolved-a"
ACCOUNT_EVIDENCE_ID = "demo.evidence.sli.account-a"
ACCOUNT_CONTRIBUTION_ID = "demo.contribution.sli.account-a"
ACCOUNT_FINDING_ID = "demo.finding.sli.account-a"


def account_fact_type() -> dict[str, Any]:
    return {
        "schema": "fact-type.v1",
        "id": ACCOUNT_TYPE,
        "version": "v1",
        "title": "Synthetic SLI relationship account (prototype only)",
        "nature": "determinable",
        "identity_keys": [
            {"name": "account", "kind": "entity", "entity_kind": "demo.sli-relationship-account"},
            {"name": "tax-year", "kind": "literal", "values": ["2025"]},
        ],
        "value_schema": {
            "type": "object",
            "properties": {
                "borrowing_identity": {"enum": ["unknown", "known"]},
                "schooling_fact": {"enum": ["missing", "supplied"]},
                "statement_scope": {"enum": ["unknown", "known", "not-applicable"]},
                "supplied_claim": {"type": "string"},
                "borrowing_reference": {"type": ["string", "null"]},
                "schooling_reference": {"type": ["string", "null"]},
                "statement_reference": {"type": ["string", "null"]},
            },
            "required": ["borrowing_identity", "schooling_fact", "statement_scope", "supplied_claim",
                         "borrowing_reference", "schooling_reference", "statement_reference"],
            "additionalProperties": False,
        },
        "supersession": {"policy": "free"},
    }


def account_fact_id() -> str:
    return f"{ACCOUNT_TYPE}|account={ACCOUNT_ID},tax-year=2025"


def map_test_answer(answer: dict[str, Any]) -> dict[str, Any]:
    """Minimal test-only ordinary-answer mapping; no product recorder exists."""
    return {
        "borrowing_identity": answer["borrowing_identity"],
        "schooling_fact": answer["schooling_fact"],
        "statement_scope": answer["statement_scope"],
        "supplied_claim": answer["supplied_claim"],
        "borrowing_reference": answer["borrowing_reference"],
        "schooling_reference": answer["schooling_reference"],
        "statement_reference": answer["statement_reference"],
    }


def account_finding(finding_id: str, contribution_id: str, value: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema": "finding.v1",
        "id": finding_id,
        "fact_id": account_fact_id(),
        "value": value,
        "basis": "attested",
        "evidence_ids": [ACCOUNT_EVIDENCE_ID],
        "contribution_id": contribution_id,
    }


def append_account_answer(generator: Any, acts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Append one synthetic unresolved account before the current adoption."""
    package_adoption = acts.pop()
    acts.extend([
        act(len(acts), "bundle-adoption", {"bundle": {
            "schema": "bundle.v1", "id": "demo.sli.track9.account-vocabulary", "version": "v1",
            "label": "Synthetic Track 9 relationship account declaration", "fact_types": [account_fact_type()],
        }}),
        act(len(acts) + 1, "entity-introduced", {"entity": demo_entity(
            ACCOUNT_ID, "Synthetic account address", "demo.sli-relationship-account"
        )}),
        act(len(acts) + 2, "evidence-submitted", {"evidence": demo_evidence(
            ACCOUNT_EVIDENCE_ID, "Synthetic unresolved account answer", {"claim": "unknown connection"}
        )}),
        act(len(acts) + 3, "contribution", {"contribution": {
            "schema": "contribution.v1", "id": ACCOUNT_CONTRIBUTION_ID, "evidence_id": ACCOUNT_EVIDENCE_ID,
            "content": {"mode": "manual-entry", "synthetic": True},
        }}),
    ])
    value = map_test_answer({
        "borrowing_identity": "unknown", "schooling_fact": "missing", "statement_scope": "unknown",
        "supplied_claim": "synthetic answer supplied; connection not identified",
        "borrowing_reference": None, "schooling_reference": None, "statement_reference": None,
    })
    acts.append(act(len(acts), "assertion", {"finding": account_finding(
        ACCOUNT_FINDING_ID, ACCOUNT_CONTRIBUTION_ID, value)}))
    package_adoption["committed_against"] = len(acts)
    acts.append(package_adoption)
    return cast(list[dict[str, Any]], generator._renumber(acts))
