"""Sale entry and correction controls on the current core (ADR 0092, core v1).

A sale is recorded once, as its object. These controls write to a real act
log seeded with a finished v1 return and never run the coordinator:

- ``record_sale`` refuses an amount entered on a companion fact type, and
  records a sale as one member transition at its family's current horizon;
- ``record_sale``, ``correct_sale`` and ``correct_sale_field`` check the whole
  sale against its family's member constraints and identity exclusivity before
  anything is appended; the correcting ones also refuse a stale revision.

``record_sale`` runs the same member-constraint and identity-exclusivity
checks as ``correct_sale`` (one shared helper), so it refuses exactly what
``correct_sale`` refuses.

The live refusal of a companion recorded beside a sale
(``RETIRED_SALE_COMPANION``) is in
``tests/test_retired_sale_companion_live.py``. The projector's refusal of
deleted, duplicated, reordered and forged Form 8949 rows needs a computed
return; it is in ``tests/test_f8949_row_codes_live.py``.
Synthetic ``demo.*`` data only.
"""

from __future__ import annotations

from copy import deepcopy
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from packages.kernel.act_log import ActLog, ActLogError
from packages.kernel.currency import compute_currency
from packages.kernel.findings import FindingModelError, project
from packages.kernel.facts import fact_id_for
from packages.kernel.horizons import current_horizon_id
from packages.tax.loader import retired_sale_companions
from packages.tax.loader import _pinned_family
from packages.tax.sale_recording import SALE_FAMILIES, correct_sale, correct_sale_field, record_sale
from tests import core_v1
from tests.test_refund_or_amount_owed_track1 import _finish
from tools import recorded_replay as rr
from tools.sale_amounts_migration import CORE_ID, registry

P = "tax.us.2025."
SALE_TYPE = P + "f8949.no1099b-st-txn"
SALE_FAMILY = P + "f8949.no1099b-st"
AT = "2026-12-06T00:00:00Z"
Json = dict[str, Any]
# What a seed keeps when the sale is to be entered through ``record_sale``.
SEED_KINDS = {"package-adoption", "bundle-adoption", "entity-introduced", "evidence-submitted", "horizon-genesis"}


@cache
def _acts() -> tuple[Json, ...]:
    """A wage return with one no-1099-B short-term loss sale, finished on v1.

    The sale is 1000 proceeds, 2000 basis and a 20 wash-sale adjustment.
    """
    h = rr._get_harness()
    acts = h.opened()
    acts = h.sale(acts, "no1099b", "st", proceeds=1000, basis=2000, wash=20, tag="demo.v1ctl")
    acts = h.answer(acts, **h.honest({"no1099b"}, loss=True))
    return tuple(_finish(acts, note="demo.v1ctl"))


def acts() -> list[Json]:
    return deepcopy(list(_acts()))


@pytest.fixture(scope="module", autouse=True)
def _seed() -> None:
    """Build the shared finished return once per worker, before the first control."""
    _acts()


def _sale(entries: list[Json]) -> Json:
    state = project(tuple(entries), registry())
    current = compute_currency(state).current_finding_ids
    sale, = (state.findings[fid] for fid in current
             if fid in state.findings and state.findings[fid]["fact_id"].startswith(SALE_TYPE + "|"))
    return dict(sale)


def _log(path: Path, *, seed_only: bool = False, entries: list[Json] | None = None) -> ActLog:
    """Save the finished return, or only its seed (no answers and no sale), or the given acts."""
    log = ActLog(path, registry())
    entries = entries if entries is not None else [
        act for act in acts() if not seed_only or act["kind"] in SEED_KINDS]
    adoption, = (act for act in entries if act["kind"] == "package-adoption")
    ordered = [adoption, *(act for act in entries if act is not adoption)]
    for index, act in enumerate(ordered):
        act["committed_against"] = index
    log.append_batch(ordered, expected_revision=0)
    return log


def _identity(sale: Json) -> tuple[tuple[str, str], ...]:
    keys = sale["fact_id"].partition("|")[2]
    return tuple((name, value) for name, _, value in (pair.partition("=") for pair in keys.split(",")))


def test_the_current_core_retires_the_sale_companions() -> None:
    retired = retired_sale_companions(CORE_ID, core_v1.PACKAGE_VERSION)
    assert {SALE_TYPE + "." + kind for kind in ("proceeds", "basis", "adjustment")} <= retired


def test_record_sale_refuses_an_amount_on_a_companion(tmp_path: Path) -> None:
    log = _log(tmp_path / "log", seed_only=True)
    before = log.read()
    sale = _sale(acts())
    with pytest.raises(ValueError, match="enter amounts on the sale object"):
        record_sale(
            log, fact_type=SALE_TYPE + ".basis", identity=_identity(sale), value=sale["value"],
            scope={"tax-year": "2025", "subject": "demo.primary"},
            submission_id="demo.v1ctl.companion-entry", actor="demo.user", at=AT,
            expected_revision=before.revision,
        )
    assert log.read() == before


def test_record_sale_appends_one_member_at_the_current_horizon(tmp_path: Path) -> None:
    log = _log(tmp_path / "log", seed_only=True)
    before = log.read()
    sale = _sale(acts())
    scope = {"tax-year": "2025", "subject": "demo.primary"}
    revision = record_sale(
        log, fact_type=SALE_TYPE, identity=_identity(sale), value=sale["value"], scope=scope,
        submission_id="demo.v1ctl.entry", actor="demo.user", at=AT, expected_revision=before.revision,
    )
    after = log.read()
    assert revision == before.revision + 1 and after.acts[:before.revision] == before.acts
    entry = after.acts[-1]
    assert entry["kind"] == "member-transition"
    payload = entry["payload"]
    assert payload["family"]["id"] == SALE_FAMILY and payload["scope"] == scope
    assert payload["successor"] == {"id": "demo.v1ctl.entry.horizon", "predecessor": "demo.sfa.f8949.no1099b-st.h0"}
    recorded = payload["member"]["finding"]
    assert (recorded["fact_id"], recorded["value"]) == (sale["fact_id"], sale["value"])


@pytest.mark.live  # 1.6-2.8 s per call on CI runners: full ActLog validation on ~300 acts; runs in verify.
@pytest.mark.parametrize(("change", "code"), [
    ({"wash_disallowed": 1300}, "ADJUSTMENT_EXCEEDS_LOSS"),
    ({"proceeds": 3000}, "CODE_W_ON_GAIN"),
])
def test_correct_sale_checks_the_whole_sale_before_append(tmp_path: Path, change: Json, code: str) -> None:
    log = _log(tmp_path / "log")
    before = log.read()
    sale = _sale(list(before.acts))
    with pytest.raises(ActLogError, match=code):
        correct_sale(log, fact_id=sale["fact_id"], value={**sale["value"], **change},
                     submission_id="demo.v1ctl.bad-correction", actor="demo.user", at=AT,
                     expected_revision=before.revision)
    assert log.read() == before


@pytest.mark.live  # Measured 3.3s > 3.0s on 4-core Linux CI runners: full ActLog.append_batch jsonschema validation on ~300 acts.
def test_correct_sale_appends_one_superseding_sale_and_refuses_a_stale_revision(tmp_path: Path) -> None:
    log = _log(tmp_path / "log")
    before = log.read()
    sale = _sale(list(before.acts))
    value = {**sale["value"], "proceeds": 1200}
    revision = correct_sale(log, fact_id=sale["fact_id"], value=value, submission_id="demo.v1ctl.correction",
                            actor="demo.user", at=AT, expected_revision=before.revision)
    after = log.read()
    assert revision == before.revision + 1 and after.acts[:before.revision] == before.acts
    current = _sale(list(after.acts))
    assert (current["fact_id"], current["value"], current["id"]) == (
        sale["fact_id"], value, "demo.v1ctl.correction.sale")
    with pytest.raises(ActLogError, match="different workspace revision"):
        correct_sale(log, fact_id=sale["fact_id"], value=sale["value"], submission_id="demo.v1ctl.stale",
                     actor="demo.user", at=AT, expected_revision=before.revision)
    assert log.read() == after


def _amount_question(sale: Json) -> Json:
    return {
        "answerTarget": {
            "factTypeId": SALE_TYPE, "factTypeVersion": "v1", "factId": sale["fact_id"],
            "identityKeys": [{"name": name, "value": value} for name, value in _identity(sale)],
        },
        "producers": [{"id": P + "input-question.f8949-no1099b-st-sale-amount",
                       "schema": "input-question.v1", "version": "v1"}],
    }


@pytest.mark.live  # Measured 3.8–4.0s > 3.0s on 4-core Linux CI runners: full ActLog.append_batch jsonschema validation on ~300 acts.
def test_correct_sale_field_checks_the_answer_in_the_whole_sale(tmp_path: Path) -> None:
    log = _log(tmp_path / "log")
    before = log.read()
    sale = _sale(list(before.acts))
    group = _amount_question(sale)
    with pytest.raises(ActLogError, match="ADJUSTMENT_EXCEEDS_LOSS"):
        correct_sale_field(log, question_group=group, value=1300, submission_id="demo.v1ctl.bad-field",
                           actor="demo.user", at=AT, expected_revision=before.revision)
    assert log.read() == before
    revision = correct_sale_field(log, question_group=group, value=30, submission_id="demo.v1ctl.field",
                                  actor="demo.user", at=AT, expected_revision=before.revision)
    assert revision == before.revision + 1
    assert _sale(list(log.read().acts))["value"] == {**sale["value"], "wash_disallowed": 30}


SCOPE = {"tax-year": "2025", "subject": "demo.primary"}
FAMILY_KINDS = [  # (harness sale kind, term) for each family that declares member constraints
    (kind, term) for kind in ("noncovered", "no1099b", "codeb", "w") for term in ("st", "lt")
]


def _violation(code: str, kind: str, term: str, value: Json) -> Json:
    """The value changed so that it breaks the member constraint ``code``."""
    wash = "box_1g_wash_sale_disallowed_amount" if kind == "w" else "wash_disallowed"
    changes: dict[str, Json] = {
        "ADJUSTMENT_EXCEEDS_LOSS": {wash: 1300},
        "CODE_W_ON_GAIN": {"proceeds": 3000},
        "HOLDING_PERIOD_MISMATCH": {"long_term": "no" if term == "lt" else "yes"},
        "BASIS_WAS_REPORTED": {"basis_reported_to_irs": "yes"},
        "CODE_B_WITHOUT_CORRECTION": {"corrected_basis": value.get("basis")},
        "BOX_1G_FLAG_WITHOUT_AMOUNT": {"box_1g_wash_sale_adjustment": "yes", wash: None},
        "BOX_1G_AMOUNT_WITHOUT_FLAG": {"box_1g_wash_sale_adjustment": "no"},
    }
    return {key: item for key, item in {**value, **changes[code]}.items() if item is not None}


def _sale_logs(path: Path, kind: str, term: str) -> tuple[ActLog, ActLog, Json]:
    """Two seeded logs and the sale (a loss, so code W is possible): one holding it as current, for
    ``correct_sale``, and one with only its entities introduced, for ``record_sale``."""
    h = rr._get_harness()
    seed = [act for act in acts() if act["kind"] in SEED_KINDS]
    full = [dict(act) for act in h.sale(list(seed), kind, term, proceeds=1000, basis=2000, wash=20,
                                         tag="demo.v1ctl.matrix")]
    entities = [act for act in full[len(seed):] if act["kind"] == "entity-introduced"]
    corrected = _log(path / "corrected", entries=full)
    recorded = _log(path / "recorded", entries=[*seed, *entities])
    state = project(corrected.read().acts, registry())
    sale, = (state.findings[fid] for fid in compute_currency(state).current_finding_ids
             if fid in state.findings and state.findings[fid]["fact_id"].partition("|")[0] in SALE_FAMILIES)
    return corrected, recorded, dict(sale)


def _declared_codes(fact_type: str) -> set[str]:
    family = SALE_FAMILIES[fact_type]
    declaration = _pinned_family({}, family["id"], family["version"], registry())
    assert declaration is not None
    return {constraint["block_code"] for constraint in declaration.get("member_constraints", [])}


@pytest.mark.live  # One seeded ActLog (~300 acts) per family.
@pytest.mark.parametrize(("kind", "term"), FAMILY_KINDS)
def test_record_sale_refuses_what_correct_sale_refuses(tmp_path: Path, kind: str, term: str) -> None:
    corrected, recorded, sale = _sale_logs(tmp_path, kind, term)
    fact_type = sale["fact_id"].partition("|")[0]
    before, seeded = corrected.read(), recorded.read()
    codes = _declared_codes(fact_type)
    # A new declared constraint fails here until ``_violation`` covers it.
    assert codes and codes <= set(_VIOLATION_CODES), (fact_type, codes)
    for code in sorted(codes):
        value = _violation(code, kind, term, sale["value"])
        with pytest.raises(ActLogError, match=code):
            correct_sale(corrected, fact_id=sale["fact_id"], value=value, submission_id=f"demo.v1ctl.bad-correction.{code}",
                         actor="demo.user", at=AT, expected_revision=before.revision)
        with pytest.raises(ActLogError, match=code):
            record_sale(recorded, fact_type=fact_type, identity=_identity(sale), value=value, scope=SCOPE,
                        submission_id=f"demo.v1ctl.bad-entry.{code}", actor="demo.user", at=AT,
                        expected_revision=seeded.revision)
    assert corrected.read() == before and recorded.read() == seeded


_VIOLATION_CODES = (
    "ADJUSTMENT_EXCEEDS_LOSS", "CODE_W_ON_GAIN", "HOLDING_PERIOD_MISMATCH", "BASIS_WAS_REPORTED",
    "CODE_B_WITHOUT_CORRECTION", "BOX_1G_FLAG_WITHOUT_AMOUNT", "BOX_1G_AMOUNT_WITHOUT_FLAG",
)


@pytest.mark.live  # One seeded ActLog (~300 acts).
@pytest.mark.parametrize("change", [{"wash_disallowed": True}, {"basis": "demo-not-a-number"}], ids=["boolean", "nonnumeric"])
def test_record_sale_refuses_a_malformed_sale_as_correct_sale_does(tmp_path: Path, change: Json) -> None:
    corrected_log, recorded_log, sale = _sale_logs(tmp_path, "no1099b", "st")
    before, seeded = corrected_log.read(), recorded_log.read()
    value = {**sale["value"], **change}
    with pytest.raises(FindingModelError) as corrected:
        correct_sale(corrected_log, fact_id=sale["fact_id"], value=value, submission_id="demo.v1ctl.malformed-correction",
                     actor="demo.user", at=AT, expected_revision=before.revision)
    with pytest.raises(FindingModelError) as recorded:
        record_sale(recorded_log, fact_type=SALE_TYPE, identity=_identity(sale), value=value, scope=SCOPE,
                    submission_id="demo.v1ctl.malformed-entry", actor="demo.user", at=AT,
                    expected_revision=seeded.revision)
    assert type(recorded.value) is type(corrected.value)
    assert corrected_log.read() == before and recorded_log.read() == seeded


@pytest.mark.live  # Full ActLog validation on the seeded return.
def test_record_sale_refuses_an_identity_collision_as_correct_sale_does(tmp_path: Path) -> None:
    noncovered = P + "f1099b.noncovered-st-txn"
    family = {"id": P + "f1099b.noncovered-st", "version": "v1"}
    h = rr._get_harness()
    seed = [act for act in acts() if act["kind"] in SEED_KINDS]
    entries = [dict(act) for act in h.sale(seed, "covered", "st", proceeds=1000, basis=900, tag="demo.v1ctl.col")]
    covered_sale = next(act["payload"]["member"]["finding"] for act in reversed(entries)
                        if act["kind"] == "member-transition" and "member" in act["payload"]
                        and act["payload"]["family"]["id"] == P + "f1099b.covered-st")
    identity = _identity(covered_sale)
    value = {"proceeds": 1000, "basis": 900, "wash_disallowed": 0,
             "basis_reported_to_irs": "no", "long_term": "no"}
    log = _log(tmp_path / "log", entries=entries)
    before = log.read()
    with pytest.raises(ActLogError, match="IDENTITY_EXCLUSIVITY_COLLISION"):
        record_sale(log, fact_type=noncovered, identity=identity, value=value, scope=SCOPE,
                    submission_id="demo.v1ctl.collides", actor="demo.user", at=AT,
                    expected_revision=before.revision)
    assert log.read() == before
    # Put the colliding sale in the log without the check, then correct it.
    fact_id = fact_id_for(noncovered, identity)
    state = project(before.acts, log.registry)
    log.append({
        "schema": "act.v1", "act_id": "demo.v1ctl.forced", "kind": "member-transition",
        "actor": "demo.user", "at": AT, "committed_against": before.revision,
        "payload": {
            "family": family, "scope": SCOPE,
            "member": {"action": "assert", "finding": {
                "schema": "finding.v1", "id": "demo.v1ctl.forced.sale", "fact_id": fact_id,
                "value": value, "basis": "attested", "evidence_ids": []}},
            "successor": {"id": "demo.v1ctl.forced.horizon",
                          "predecessor": current_horizon_id(state.horizon_state, family, SCOPE)},
        },
    }, expected_revision=before.revision)
    forced = log.read()
    with pytest.raises(ActLogError, match="IDENTITY_EXCLUSIVITY_COLLISION"):
        correct_sale(log, fact_id=fact_id, value=value, submission_id="demo.v1ctl.correct-collision",
                     actor="demo.user", at=AT, expected_revision=forced.revision)
    assert log.read() == forced
