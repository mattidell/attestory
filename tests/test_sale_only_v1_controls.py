"""Sale entry and correction controls on the current core (ADR 0092, core v1).

A sale is recorded once, as its object. These controls write to a real act
log seeded with a finished v1 return and never run the coordinator:

- ``record_sale`` refuses an amount entered on a companion fact type, and
  records a sale as one member transition at its family's current horizon;
- ``correct_sale`` and ``correct_sale_field`` check the whole replacement
  sale against its family's member constraints before anything is appended,
  and refuse a stale revision.

``record_sale`` does not evaluate the member constraints itself: a recorded
sale that breaks them is blocked by the run, not at entry.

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
from packages.kernel.findings import project
from packages.tax.loader import retired_sale_companions
from packages.tax.sale_recording import correct_sale, correct_sale_field, record_sale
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


def _log(path: Path, *, seed_only: bool = False) -> ActLog:
    """Save the finished return, or only its seed (no answers and no sale)."""
    log = ActLog(path, registry())
    entries = [act for act in acts() if not seed_only or act["kind"] in SEED_KINDS]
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
