"""Synthetic charter cases shared by the standing and explanation grids."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Callable

from packages.kernel.facts import fact_id_for
from packages.kernel.findings import project
from packages.kernel.horizons import current_horizon_id
from tests import core_v1
from tests.helpers.sli_recording import BOX1, BOX2, QUESTIONS, REPLACED, SCOPE, USER, Return, append_source
from tests.support import act, demo_finding

FAMILY = {"id": "tax.us.2025.f1098e.1", "version": "v1"}
CLOSURE = "tax.us.2025.f1098e.1.source-closure"
SCOPE_KEY = {"tax-year": "2025", "subject": "demo.primary"}
V40_RELEASE = core_v1.RELEASE


STANDARD = {"cedar": 3000.0, "birch": 1800.0}
Populate = Callable[[Return], None]


@dataclass(frozen=True)
class Spec:
    """One charter case: how to record it, and what v42 must publish."""

    wages: float
    amounts: dict[str, float]
    populate: Populate
    disposition: str
    value: int | None
    code: str | None
    combined: dict[str, str | None]
    missing: str | None = None
    neighbors: bool = False
    line1: int | None = None
    older: dict[str, str] | None = None


def _link_complete(
    ws: Return,
    borrowing: str,
    school: str,
    statement: str,
    *,
    loan: str | None = "yes",
    enroll: str | None = "yes",
    financing: bool = True,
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


def _k0a(ws: Return) -> None:
    ws.old_answers("cedar")
    ws.old_answers("birch")


def _k0b(ws: Return) -> None:
    _link_complete(ws, "autumn", "autumn", "cedar")
    ws.common_answers("cedar")
    _link_complete(ws, "spring", "spring", "birch")
    ws.common_answers("birch")


def _k1(ws: Return) -> None:
    ws.old_answers("cedar")
    _link_complete(ws, "autumn", "autumn", "cedar")
    _birch_old(ws)


def _k7(ws: Return) -> None:
    _link_complete(ws, "autumn", "autumn", "cedar")
    ws.common_answers("cedar")
    _link_complete(ws, "spring", "spring", "birch")
    ws.common_answers("birch")


def _k8_before(ws: Return) -> None:
    ws.link("financing", "autumn", "autumn")
    ws.link("statement-inclusion", "autumn", "cedar")
    ws.link("statement-inclusion", "autumn", "birch")
    ws.answer("loan", "autumn", "yes")
    ws.answer("enroll", "autumn", "yes")
    ws.common_answers("cedar")
    ws.common_answers("birch")


def _correct_enrollment(ws: Return) -> None:
    """The product review corrects the shared enrollment answer to no."""
    from packages.tax import sli_relationship_review as review_mod

    finding_id = ws.current_finding(
        "tax.us.2025.sli.enrolled-at-least-half-time",
        (("borrowing", ws.borrowing["autumn"]),),
    )
    name = ws._name("track1-correct-enroll")
    review = review_mod.prepare_borrowing_answer_review(
        ws.log, ws.registry, review_id=f"demo.track1.review.{name}",
        shown_at="2026-10-08T09:00:00Z", borrowing_refs=tuple(ws.borrowing.values()),
    )
    review_mod.correct_borrowing_answer_review(
        ws.log, ws.registry, review, finding_id=finding_id, borrowing_ref=ws.borrowing["autumn"],
        question=QUESTIONS["enroll"], response="no", actor=USER, at="2026-10-08T09:00:00Z",
        submission_id=f"demo.track1.submission.{name}", evidence_id=f"demo.evidence.track1.{name}",
    )


def _k8_after(ws: Return) -> None:
    _k8_before(ws)
    _correct_enrollment(ws)


def _append(ws: Return, kind: str, payload: dict[str, Any]) -> None:
    revision = ws.log.read().revision
    item = act(revision, kind, payload)
    item["actor"] = USER
    item["act_id"] = f"demo.track1.{kind}.{ws._name('act')}"
    ws.log.append(item, expected_revision=revision)


def add_cedar_member(ws: Return, *, reclose: bool) -> None:
    """Admit Cedar's box 1 on the next horizon, through the source-append helper.

    Box 2 is attested first. The box 1 member advances the Form 1098-E
    horizon. ``reclose`` writes a closure on that new horizon; leaving it
    false is the late-unclosed case.
    """
    keys = Return.STATEMENT_KEYS["cedar"]
    append_source(ws.log, ws.registry, BOX2, keys, False, ws._name("track1-cedar-box2"))
    box1 = fact_id_for(BOX1, keys)
    state = project(ws.acts(), ws.registry)
    predecessor = current_horizon_id(state.horizon_state, FAMILY, SCOPE_KEY)
    if not isinstance(predecessor, str) or not predecessor:
        raise AssertionError("Form 1098-E has no current horizon to succeed")
    _append(ws, "member-transition", {
        "family": FAMILY,
        "scope": SCOPE_KEY,
        "member": {
            "action": "assert",
            "finding": demo_finding("demo.track1.finding.cedar-box1", box1, 3000.0, [], "attested"),
        },
        "successor": {"id": "demo.track1.horizon.1", "predecessor": predecessor},
    })
    ws.statement_keys["cedar"] = keys
    ws.statement["cedar"] = box1
    ws.old_answers("cedar")
    if reclose:
        _append(ws, "assertion", {
            "finding": demo_finding(
                "demo.track1.finding.closure",
                f"{CLOSURE}|family-horizon=demo.track1.horizon.1,tax-year=2025",
                True, [], "attested",
            ),
        })


def _mfs(ws: Return) -> None:
    _k0a(ws)
    append_source(
        ws.log, ws.registry, "tax.us.2025.filing-status", (("tax-year", "2025"),),
        "married_filing_separately", ws._name("track1-mfs"),
    )


def _late_unclosed(ws: Return) -> None:
    ws.old_answers("birch")
    add_cedar_member(ws, reclose=False)


def _two_form(ws: Return) -> None:
    """Cedar's loan-cost no stays on Cedar. Birch's own inclusion answered yes."""
    ws.link("statement-inclusion", "autumn", "cedar")
    ws.answer("loan", "autumn", "no")
    ws.answer("enroll", "autumn", "yes")
    _link_complete(ws, "spring", "spring", "birch")


def _k2(ws: Return) -> None:
    ws.old_answers("cedar", values={REPLACED: "no"})
    _link_complete(ws, "autumn", "autumn", "cedar")
    _birch_old(ws)


def _k3(ws: Return) -> None:
    ws.old_answers("cedar", skip=(REPLACED,))
    _link_complete(ws, "autumn", "autumn", "cedar")
    _birch_old(ws)


def _k5(ws: Return) -> None:
    ws.old_answers("cedar")
    ws.link("statement-inclusion", "autumn", "cedar")
    ws.outcome("statement-inclusion", "autumn", "cedar", "no")
    _birch_old(ws)


def _k6(ws: Return) -> None:
    ws.old_answers("cedar", values={"no-related-person-interest": "no"})
    _link_complete(ws, "autumn", "autumn", "cedar")
    _birch_old(ws)


def _k9_after(ws: Return) -> None:
    _k1(ws)
    ws.outcome("statement-inclusion", "autumn", "cedar", "withdrawn")


def _k10(ws: Return) -> None:
    ws.old_answers("cedar")
    _link_complete(ws, "autumn", "autumn", "cedar", loan="no")
    _birch_old(ws)


def _k11(ws: Return) -> None:
    _link_complete(ws, "spring", "spring", "birch")
    ws.common_answers("birch")


def _k12(ws: Return) -> None:
    ws.plain("autumn", "autumn", "cedar")
    ws.plain("spring", "spring", "birch")
    ws.retract_source(ws.statement["cedar"])


def _k13(ws: Return) -> None:
    _link_complete(ws, "autumn", "autumn", "cedar")
    ws.common_answers("cedar")
    ws.old_answers("birch")
    _link_complete(ws, "spring", "spring", "birch")
    ws.unscoped_rewrite("birch", 1800.0)


def _m1(ws: Return) -> None:
    ws.old_answers("cedar")
    _link_complete(ws, "autumn", "autumn", "cedar", loan="no", financing=False)
    _birch_old(ws)


def _m2(ws: Return) -> None:
    ws.old_answers("cedar")
    _link_complete(ws, "autumn", "autumn", "cedar", loan="cannot-tell", enroll="no")
    _birch_old(ws)


def _m3(ws: Return) -> None:
    ws.old_answers("cedar")
    _link_complete(ws, "autumn", "autumn", "cedar", loan="no", enroll="no")
    ws.outcome("financing", "autumn", "autumn", "cannot-tell")
    _birch_old(ws)


def _m5(ws: Return) -> None:
    ws.old_answers("cedar")
    _link_complete(ws, "autumn", "autumn", "cedar")
    _link_complete(ws, "spring", "spring", "cedar", enroll="no")
    _birch_old(ws)


def _shared(ws: Return) -> None:
    ws.old_answers("cedar")
    ws.old_answers("birch")
    ws.link("financing", "autumn", "autumn")
    ws.link("statement-inclusion", "autumn", "cedar")
    ws.link("statement-inclusion", "autumn", "birch")
    ws.answer("loan", "autumn", "no")
    ws.answer("enroll", "autumn", "yes")


def _open_loan(ws: Return) -> None:
    ws.old_answers("cedar")
    _link_complete(ws, "autumn", "autumn", "cedar", loan="no")
    ws.outcome("statement-inclusion", "autumn", "cedar", "cannot-tell")
    _birch_old(ws)


def _open_enroll(ws: Return) -> None:
    ws.old_answers("cedar")
    _link_complete(ws, "autumn", "autumn", "cedar", enroll="no")
    ws.outcome("statement-inclusion", "autumn", "cedar", "cannot-tell")
    _birch_old(ws)


def _withdrawn_loan(ws: Return) -> None:
    ws.old_answers("cedar")
    _link_complete(ws, "autumn", "autumn", "cedar", loan="no")
    ws.outcome("statement-inclusion", "autumn", "cedar", "withdrawn")
    _birch_old(ws)


def _withdrawn_enroll(ws: Return) -> None:
    ws.old_answers("cedar")
    _link_complete(ws, "autumn", "autumn", "cedar", enroll="no")
    ws.outcome("statement-inclusion", "autumn", "cedar", "withdrawn")
    _birch_old(ws)


def _both_contrary(ws: Return) -> None:
    ws.old_answers("cedar")
    _link_complete(ws, "autumn", "autumn", "cedar", loan="no")
    ws.outcome("statement-inclusion", "autumn", "cedar", "withdrawn")
    _link_complete(ws, "spring", "spring", "cedar", enroll="no")
    ws.outcome("statement-inclusion", "spring", "cedar", "cannot-tell")
    _birch_old(ws)


def _u3(ws: Return) -> None:
    ws.old_answers("cedar")
    ws.doubt("cedar")
    _birch_old(ws)


def _u4(ws: Return) -> None:
    ws.old_answers("cedar")
    _link_complete(ws, "autumn", "autumn", "cedar")
    ws.outcome("statement-inclusion", "autumn", "cedar", "cannot-tell")
    _birch_old(ws)


def _u8a(ws: Return) -> None:
    ws.old_answers("cedar")
    _link_complete(ws, "autumn", "autumn", "cedar")
    ws.outcome("financing", "autumn", "autumn", "cannot-tell")
    _birch_old(ws)


def _u9b(ws: Return) -> None:
    ws.old_answers("cedar")
    _link_complete(ws, "autumn", "autumn", "cedar", loan="cannot-tell")
    _birch_old(ws)


def _u10b(ws: Return) -> None:
    ws.old_answers("cedar")
    _link_complete(ws, "autumn", "autumn", "cedar", enroll="cannot-tell")
    _birch_old(ws)


def _l7(ws: Return) -> None:
    ws.old_answers("cedar")
    _link_complete(ws, "autumn", "autumn", "cedar")
    _link_complete(ws, "spring", "spring", "cedar")
    _birch_old(ws)


def _l8b(ws: Return) -> None:
    ws.old_answers("cedar")
    _link_complete(ws, "autumn", "autumn", "cedar")
    ws.outcome("financing", "autumn", "autumn", "withdrawn")
    _birch_old(ws)


def _l8c(ws: Return) -> None:
    ws.old_answers("cedar")
    _link_complete(ws, "autumn", "autumn", "cedar", financing=False)
    _birch_old(ws)


def _l8d(ws: Return) -> None:
    ws.old_answers("cedar")
    ws.link("financing", "autumn", "autumn")
    ws.link("financing", "autumn", "spring")
    ws.link("statement-inclusion", "autumn", "cedar")
    ws.answer("loan", "autumn", "yes")
    ws.answer("enroll", "autumn", "yes")
    _birch_old(ws)


def _l9a(ws: Return) -> None:
    ws.old_answers("cedar")
    _link_complete(ws, "autumn", "autumn", "cedar", loan=None)
    _birch_old(ws)


def _l10a(ws: Return) -> None:
    ws.old_answers("cedar")
    _link_complete(ws, "autumn", "autumn", "cedar", enroll=None)
    _birch_old(ws)


def _u8e(ws: Return) -> None:
    ws.old_answers("cedar")
    _link_complete(ws, "autumn", "autumn", "cedar")
    ws.outcome("financing", "autumn", "autumn", "no")
    _birch_old(ws)


def _mix(ws: Return) -> None:
    ws.old_answers("cedar")
    _link_complete(ws, "autumn", "autumn", "cedar", loan=None, enroll="cannot-tell")
    _birch_old(ws)


def _denied_loan_no(ws: Return) -> None:
    ws.old_answers("cedar")
    _link_complete(ws, "autumn", "autumn", "cedar", loan="no")
    ws.outcome("statement-inclusion", "autumn", "cedar", "no")
    _birch_old(ws)


def _empty(ws: Return) -> None:
    del ws


def _form(value: str, *, birch: str | None = "none") -> dict[str, str | None]:
    return {"cedar": value, "birch": birch}


def _specs() -> dict[str, Spec]:
    both_none: dict[str, str | None] = {"cedar": "none", "birch": "none"}
    published = "published_value"
    blocked = "blocked"
    invalid = "DEPENDENCY_INVALID"

    def spec(
        wages: float,
        amounts: dict[str, float],
        populate: Populate,
        disposition: str,
        value: int | None,
        code: str | None,
        combined: dict[str, str | None],
        **rest: Any,
    ) -> Spec:
        return Spec(wages, amounts, populate, disposition, value, code, combined, **rest)

    rows: dict[str, Spec] = {
        "K0a": spec(50000, STANDARD, _k0a, published, 2500, None, both_none, neighbors=True, line1=4800),
        "K0b": spec(50000, STANDARD, _k0b, published, 2500, None, both_none),
        "K1": spec(50000, STANDARD, _k1, published, 2500, None, both_none, neighbors=True, line1=4800),
        "K2": spec(50000, STANDARD, _k2, blocked, None, invalid, _form("older-no"), neighbors=True, line1=4800),
        "K3": spec(50000, STANDARD, _k3, published, 2500, None, both_none),
        "K5": spec(50000, STANDARD, _k5, published, 2500, None, both_none),
        "K6": spec(50000, STANDARD, _k6, blocked, None, "SLI_UNIVERSAL_COMPONENT_VIOLATION", both_none),
        "K7-below": spec(50000, {"cedar": 2000.0, "birch": 1000.0}, _k7, published, 2500, None, both_none),
        "K7-phaseout": spec(90000, {"cedar": 2000.0, "birch": 1000.0}, _k7, published, 1668, None, both_none),
        "K8-before": spec(50000, {"cedar": 1500.0, "birch": 800.0}, _k8_before, published, 2300, None, both_none),
        "K8-after": spec(50000, {"cedar": 1500.0, "birch": 800.0}, _k8_after, blocked, None, invalid,
                         {"cedar": "enrollment-no", "birch": "enrollment-no"}),
        "K9-after": spec(50000, STANDARD, _k9_after, published, 2500, None, both_none,
                         older={"cedar": "yes", "birch": "yes"}),
        "K10": spec(50000, STANDARD, _k10, blocked, None, invalid, _form("contradicts-loan-cost-no")),
        "K11": spec(50000, STANDARD, _k11, blocked, None, invalid, {"cedar": None, "birch": "none"},
                    missing="cedar-box1"),
        "K12": spec(50000, {"cedar": 1500.0, "birch": 800.0}, _k12, blocked, None, invalid, {"cedar": None, "birch": "none"},
                    missing="cedar-marker-autumn"),
        "K13": spec(50000, STANDARD, _k13, blocked, None, invalid,
                    {"cedar": "none", "birch": "applicability-unestablished"}, missing="birch-marker-spring"),
        "M1": spec(50000, STANDARD, _m1, blocked, None, invalid, _form("contradicts-loan-cost-no")),
        "M2": spec(50000, STANDARD, _m2, blocked, None, invalid, _form("contradicts-enrollment-no")),
        "M3": spec(50000, STANDARD, _m3, blocked, None, invalid, _form("contradicts-loan-cost-no")),
        "M5": spec(50000, STANDARD, _m5, blocked, None, invalid, _form("contradicts-enrollment-no")),
        "shared-borrowing": spec(50000, STANDARD, _shared, blocked, None, invalid,
                                 {"cedar": "contradicts-loan-cost-no", "birch": "contradicts-loan-cost-no"}),
        "open-loan-no": spec(50000, STANDARD, _open_loan, blocked, None, invalid, _form("open-inclusion-loan-cost-no")),
        "open-enroll-no": spec(50000, STANDARD, _open_enroll, blocked, None, invalid,
                               _form("open-inclusion-enrollment-no")),
        "withdrawn-loan-no": spec(50000, STANDARD, _withdrawn_loan, blocked, None, invalid,
                                  _form("withdrawn-inclusion-loan-cost-no")),
        "withdrawn-enroll-no": spec(50000, STANDARD, _withdrawn_enroll, blocked, None, invalid,
                                    _form("withdrawn-inclusion-enrollment-no")),
        "both-contrary": spec(50000, STANDARD, _both_contrary, blocked, None, invalid,
                              _form("contrary-on-unsettled-inclusion")),
        "U3": spec(50000, STANDARD, _u3, blocked, None, invalid, _form("statement-loan-cannot-tell")),
        "U4": spec(50000, STANDARD, _u4, blocked, None, invalid, _form("inclusion-cannot-tell")),
        "U8a": spec(50000, STANDARD, _u8a, blocked, None, invalid, _form("mixed-unresolved-and-lacks")),
        "U9b": spec(50000, STANDARD, _u9b, blocked, None, invalid, _form("loan-cost-cannot-tell")),
        "U10b": spec(50000, STANDARD, _u10b, blocked, None, invalid, _form("enrollment-cannot-tell")),
        "L7": spec(50000, STANDARD, _l7, published, 2500, None, both_none),
        "L8b": spec(50000, STANDARD, _l8b, published, 2500, None, both_none),
        "L8c": spec(50000, STANDARD, _l8c, published, 2500, None, both_none),
        "L8d": spec(50000, STANDARD, _l8d, published, 2500, None, both_none),
        "L9a": spec(50000, STANDARD, _l9a, published, 2500, None, both_none),
        "L10a": spec(50000, STANDARD, _l10a, published, 2500, None, both_none),
        "U8e": spec(50000, STANDARD, _u8e, blocked, None, invalid, _form("financing-denied-unsettled")),
        "mix-loan-missing-enroll-cannot-tell": spec(50000, STANDARD, _mix, blocked, None, invalid,
                                                     _form("mixed-unresolved-and-lacks")),
        "denied-loan-no": spec(50000, STANDARD, _denied_loan_no, published, 2500, None, both_none),
        "two-form": spec(50000, STANDARD, _two_form, blocked, None, invalid, _form("no-schooling-link")),
        "empty": spec(50000, {}, _empty, "closure_backed_zero", 0, None, {}, neighbors=True),
        "mfs": spec(50000, STANDARD, _mfs, blocked, None, "SLI_MFS_INELIGIBLE", both_none,
                    neighbors=True, line1=4800),
        "late-unclosed": spec(50000, {"birch": 1800.0}, _late_unclosed, blocked, None, "SOURCE_SET_UNCLOSED",
                              both_none, neighbors=True, line1=4800),
    }
    return rows


SPECS = _specs()


def adopt_v42(ws: Return) -> None:
    """Compatibility hook: ``Return`` already adopts core v1 (which carries combined standing)."""
    if any(
        row.get("kind") == "package-adoption"
        and (row.get("payload") or {}).get("package", {}).get("version") == core_v1.PACKAGE_VERSION
        for row in ws.log.read().acts
    ):
        return
    package = json.loads(core_v1.PACKAGE.read_text("utf-8"))
    release = json.loads(V40_RELEASE.read_text("utf-8"))
    revision = ws.log.read().revision
    item = act(revision, "package-adoption", {
        "package": {"id": package["id"], "version": package["version"], "checksum": package["package_checksum"]},
        "release": {
            "id": release["id"], "version": release["version"],
            "checksum": hashlib.sha256(V40_RELEASE.read_bytes()).hexdigest(),
        },
        "scope": SCOPE, "revision": 2,
    })
    item["actor"] = USER
    item["act_id"] = "demo.track1.adoption.core-v1"
    ws.log.append(item, expected_revision=revision)
