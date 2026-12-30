"""Current-core Schedule D arithmetic and admission for Form 8949 boxes C and F."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from typing import Any, Callable, cast

import pytest

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from tests import core_v1, evidence_loader
from tests.test_noncovered_sales_v79 import _finish_sale, _install, _pin

# Each case is one full live_coordinate_run (about 5 s to over a minute), so the
# module is an integration test and runs in the live lane.
pytestmark = pytest.mark.live

REPO = Path(__file__).resolve().parents[1]
EVIDENCE = REPO / "docs/phases/engine-breadth/milestones/f8949-boxes-cf-evidence"
TRACK0_MODULE = "f8949_boxes_cf_track0"
P = "tax.us.2025."
REPAIRS = {
    "q1_unbacked_yes", "old_ic_backed", "sale_needs_8949_no", "f8949_reads_lines_2_9",
    "nc_count_pairing", "amounts_agree",
}
Q2_QUESTION = (
    "Did you sell any stocks or other securities for which you did not receive a Form 1099-B "
    "or substitute statement, or any personal items for more than you paid (leave out a personal "
    "item you sold at a loss, which can't be deducted)?"
)
IN_CLASS_QUESTION = (
    "Is every sale on your Form 8949 either a sale your broker reported with its basis and no "
    "adjustment other than a wash-sale loss, or a sale of stocks, other securities or personal items sold at a gain, entered only "
    "once, with a basis you supply (and net proceeds you supply when you got no Form 1099-B) and no "
    "adjustment other than a wash-sale loss?"
)
OTHER_ADJUSTMENTS_QUESTION = (
    "Is it true that every Form 8949 adjustment code is W, no row has more than one code, "
    "and no Form 8949 sale has basis that was not reported to the IRS?"
)
NONCOVERED_QUESTION = "Did you sell any securities whose basis was not reported to the IRS?"

# These probes require a proceeds, basis, or adjustment fact that only the removed
# scalar families could record independently of their sale object.
RETIRED_SCALAR_CASES = {
    ("new", "d3_b_orphan_basis"),
    ("new", "w_b_scalar_only_on_gain"),
    ("new", "w_c_scalar_only_on_gain"),
    ("new", "w_c_amounts_disagree"),
    ("with_noncovered", "t0_b_w_scalar_only_on_gain"),
}
# Track 0 cases not run here: each has the same act list as the case named
# (review Q5), so its projection is the same.
DUPLICATES = {
    "m_c_no_yes": "c_loss",
    "m_b_yes_no": "d3_b_loss",
    "m_no_no": "wage_q2_no",
    "m_no_unanswered": "wage_q2_unanswered",
}
CARRIED_BOUNDARY_CASES = ("t0_b_loss_8949_yes", "t0_q1_yes_nothing", "t0_8949no_old_ic_yes_q1_no", "t0_b_w_scalar_only_on_gain")
# The publishers that must carry exactly one disposition row in every run.
ONE_ROW = tuple(P + "rule." + name for name in (
    "schedule-d-line2", "schedule-d-line3", "schedule-d-line7", "schedule-d-line9", "schedule-d-line10",
    "schedule-d-line15", "schedule-d-line16", "schedule-d-line21", "form1040-line7a",
    "selected-preferential-base", "attachment.f8949", "attachment.schedule-d",
))
# The rows the projection pins, so a case that blocks for another reason fails.
WHY_ROWS = tuple(P + "rule." + name for name in (
    "schedule-d-line2", "schedule-d-line3", "schedule-d-line9", "schedule-d-line10",
))
# Lines whose form field must carry explain text for the disposition shown.
EXPLAINED = {
    "schedule-d.line-2", "schedule-d.line-3", "schedule-d.line-7", "schedule-d.line-9",
    "schedule-d.line-10", "schedule-d.line-15",
}
Acts = list[dict[str, Any]]


@pytest.fixture(scope="module")
def world() -> SimpleNamespace:
    return build_world()


def build_world() -> SimpleNamespace:
    """Load the original sale scenarios and record them on the adopted core."""
    sys.path.insert(0, str(EVIDENCE))
    # tests/test_noncovered_sales_v79.py imports the noncovered evidence's own
    # ``track0``; this one is loaded under its own name so neither shadows the other.
    track0 = cast(Any, evidence_loader.load(EVIDENCE / "track0.py", TRACK0_MODULE))
    cfp, cp = track0.cfp, track0.cp
    assert cfp.REPAIRS == REPAIRS
    _pin(cp.probe)
    _install(SimpleNamespace(proto=cp.proto, probe=cp.probe))
    # The harness adopts the published vocabularies, not the prototype's copies.
    for key, name in (
        ("st", "f8949.no1099b-st.vocabulary.json"),
        ("lt", "f8949.no1099b-lt.vocabulary.json"),
        ("boundary", "schedule-d-boundary-form8949-in-class.bundle.json"),
    ):
        cfp.BUNDLES[key] = core_v1.load_content(name)
    cfp.BUILT_NC_KEYS[:] = core_v1.load_content("f1099b.noncovered-st.vocabulary.json")["fact_types"][0]["identity_keys"]
    new: dict[str, Callable[[], Acts]] = {**cfp.new_cases(), **track0.track0_cases()}

    def carry(name: str) -> Callable[[], Acts]:
        return lambda: cast(Acts, cfp.with_q2(track0.v79_case(name), "no"))

    carried = {name: carry(name) for name in sorted(cfp.v79_cases()) + list(CARRIED_BOUNDARY_CASES)}
    return SimpleNamespace(track0=track0, cfp=cfp, cp=cp, new=new, carried=carried)


def _summary(world: SimpleNamespace, outcome: Any) -> dict[str, Any]:
    summary = cast(dict[str, Any], world.cp.summarize(outcome))
    if outcome.refusal is not None:
        return summary
    report = json.loads(outcome.output_path.read_text(encoding="utf-8"))
    model = json.loads(outcome.presentation_path.read_text(encoding="utf-8"))
    rows: dict[str, int] = {}
    for row in report.get("dispositions") or []:
        artifact = str(row.get("artifact_id", ""))
        if artifact in ONE_ROW:
            rows[artifact] = rows.get(artifact, 0) + 1
    summary["row_counts"] = rows
    # (disposition, code, missing) of the rows that say why a Schedule D line blocks.
    summary["rows"] = {
        str(row.get("artifact_id", "")).removeprefix(P + "rule."): [
            row.get("disposition"), row.get("code"), [str(m).removeprefix(P) for m in row.get("missing") or []]
        ]
        for row in report.get("dispositions") or []
        if str(row.get("artifact_id", "")) in WHY_ROWS
    }
    no_reason, no_explain, questions = [], [], []
    reasons: dict[str, list[str]] = {}
    for section in model.get("sections") or []:
        field = section.get("field") or {}
        resolved = section.get("resolved") or {}
        field_id = str(field.get("id") or "")
        disposition = str(resolved.get("disposition"))
        explain = str(((field.get("dispositions") or {}).get(disposition) or {}).get("explain") or "").strip()
        sentences = [str(r.get("sentence") or "").strip() for r in resolved.get("reasons") or [] if isinstance(r, dict)]
        questions += [s for s in sentences if s.endswith("?") and s not in questions]
        if disposition == "blocked" and field_id.startswith(P + "schedule-d."):
            reasons[field_id.removeprefix(P)] = [s for s in sentences if s and not s.endswith("?")]
        # A blocked line shows its field's blocked text and any reasons beside it.
        if disposition == "blocked" and not explain and not any(sentences):
            no_reason.append(field_id)
        if field_id.removeprefix(P) in EXPLAINED and not explain:
            no_explain.append(field_id)
    summary["blocked_without_reason"] = no_reason
    summary["missing_explain"] = no_explain
    # Every question in page order, untruncated.
    summary["questions"] = questions
    # The reason sentences of each blocked Schedule D line, questions aside.
    summary["reasons"] = reasons
    return summary


def _run(world: SimpleNamespace, build: Callable[[], Acts], run_id: str) -> dict[str, Any]:
    from tests.helpers import current_core_returns as ccr
    from tests.test_form_1099_k_income import _handover

    probe = world.cp.probe
    try:
        acts = build()
    except Exception as exc:  # noqa: BLE001 — a rejected recording is the expected outcome of two cases
        return {"error": type(exc).__name__, "message": str(exc)[:300]}
    surface = core_v1.SURFACE
    try:
        finished = _handover(
            _finish_sale(
                acts, run_id,
                withhold=(
                    "tax.us.2025.f8949.no1099b-sold.source-closure",
                    "tax.us.2025.f1099b.noncovered-sold.source-closure",
                    "tax.us.2025.schedule-d-boundary.form8949-in-class",
                    "tax.us.2025.schedule-d-boundary.no-other-form8949-adjustments",
                ),
            ),
            surface=surface,
            reconfirm=True,
        )
        with TemporaryDirectory() as tmp:
            outcome = live_coordinate_run(
                WorkspaceCapability(Path(tmp) / "L"),
                repo_root=ccr.ROOT,
                authoritative_acts=finished,
                workspace_revision=len(finished),
                run_scope={"jurisdiction": "us", "year": probe.YEAR},
                scope_user=ccr.USER,
                request={"schema": "run-request.v1"},
                run_id=run_id,
                governance_pins=[],
                surface=surface,
                output_name="out.json",
            )
            return _summary(world, outcome)
    except Exception as exc:  # noqa: BLE001 — a rejected recording is the expected outcome of two cases
        return {"error": type(exc).__name__, "message": str(exc)[:300]}


def _assert_sound(name: str, result: dict[str, Any]) -> None:
    assert result.get("presentation_valid") is True, result.get("presentation_error")
    assert result.get("stop_reason") == "saturated"
    assert result.get("duplicate_field_ids") == []
    assert result.get("missing_lines") == [], result.get("missing_lines")
    assert result.get("blocked_without_reason") == [], (name, result.get("blocked_without_reason"))
    assert result.get("missing_explain") == [], (name, result.get("missing_explain"))
    assert result.get("row_counts") == {artifact: 1 for artifact in ONE_ROW}, result.get("row_counts")


CaseKey = tuple[str, str]
LineValues = dict[str, list[str | int | None]]
CaseOutcomes = tuple[tuple[CaseKey, ...], str | None, LineValues, dict[str, str], tuple[str, ...]]


CASE_EXPECTATIONS: tuple[CaseOutcomes, ...] = (
    (
        (
            ('with_noncovered', 'boundary_no_with_member'),
            ('with_noncovered', 'late_member_unclosed'),
            ('with_noncovered', 'late_yes_stale'),
            ('with_noncovered', 'yes_then_no_with_member'),
        ),
        None,
        {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-10': ['blocked', None],
            'schedule-d.line-15': ['blocked', None],
            'schedule-d.line-16': ['blocked', None],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-21': ['blocked', None],
            'schedule-d.line-3': ['blocked', None],
            'schedule-d.line-7': ['blocked', None],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['blocked', None],
        },
        {'f8949': 'blocked', 'schedule-d': 'blocked'},
        (NONCOVERED_QUESTION,),
    ),
    (
        (
            ('with_noncovered', 't0_q1_yes_nothing'),
            ('new', 'c_and_f_same_sale'),
            ('new', 'f_gain_new_ic_no'),
            ('new', 'm_c_new_ic_no'),
            ('new', 'm_no_yes_nothing'),
            ('new', 'm_yes_nothing_no'),
            ('new', 'm_yes_nothing_no_8949no_old_ic_yes'),
            ('new', 'm_yes_nothing_no_old_ic_yes'),
            ('new', 'm_yes_yes_nothing'),
            ('new', 'q2_yes_nothing_recorded'),
        ),
        None,
        {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-10': ['blocked', None],
            'schedule-d.line-15': ['blocked', None],
            'schedule-d.line-16': ['blocked', None],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-21': ['blocked', None],
            'schedule-d.line-3': ['blocked', None],
            'schedule-d.line-7': ['blocked', None],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['closure_backed_zero', 0],
        },
        {'f8949': 'blocked', 'schedule-d': 'blocked'},
        (),
    ),
    (
        (
            ('with_noncovered', 'boundary_no_without_member'),
            ('with_noncovered', 'probe_c_unrecorded_8949_no'),
            ('with_noncovered', 'probe_c_unrecorded_8949_no_other_no'),
            ('with_noncovered', 'probe_c_unrecorded_all_no'),
            ('with_noncovered', 't0_8949no_old_ic_yes_q1_no'),
            ('new', 'm_no_no_8949no'),
            ('new', 'm_no_no_8949no_new_ic_yes'),
            ('new', 'm_no_no_8949no_old_ic_yes'),
            ('new', 'unrecorded_8949_no_only'),
            ('new', 'unrecorded_out_of_class'),
        ),
        None,
        {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-10': ['blocked', None],
            'schedule-d.line-15': ['blocked', None],
            'schedule-d.line-16': ['blocked', None],
            'schedule-d.line-1a': ['computed_zero', 0],
            'schedule-d.line-2': ['computed_zero', 0],
            'schedule-d.line-21': ['blocked', None],
            'schedule-d.line-3': ['blocked', None],
            'schedule-d.line-7': ['blocked', None],
            'schedule-d.line-8a': ['computed_zero', 0],
            'schedule-d.line-9': ['computed_zero', 0],
        },
        {'f8949': 'blocked', 'schedule-d': 'blocked'},
        (),
    ),
    (
        (
            ('with_noncovered', 'code_w_on_gain'),
        ),
        None,
        {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-10': ['computed_zero', 0],
            'schedule-d.line-15': ['blocked', None],
            'schedule-d.line-16': ['blocked', None],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-21': ['blocked', None],
            'schedule-d.line-3': ['computed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['blocked', None],
        },
        {'f8949': 'blocked', 'schedule-d': 'blocked'},
        (),
    ),
    (
        (
            ('with_noncovered', 'covered_both_boundaries_no'),
        ),
        None,
        {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-10': ['blocked', None],
            'schedule-d.line-15': ['blocked', None],
            'schedule-d.line-16': ['blocked', None],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-21': ['blocked', None],
            'schedule-d.line-3': ['blocked', None],
            'schedule-d.line-7': ['blocked', None],
            'schedule-d.line-8a': ['blocked', None],
            'schedule-d.line-9': ['closure_backed_zero', 0],
        },
        {'f8949': 'blocked', 'schedule-d': 'blocked'},
        (),
    ),
    (
        (
            ('with_noncovered', 'covered_flag_corrected_to_no'),
            ('with_noncovered', 'covered_flag_no_path_a'),
        ),
        None,
        {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-10': ['computed_zero', 0],
            'schedule-d.line-15': ['blocked', None],
            'schedule-d.line-16': ['blocked', None],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-21': ['blocked', None],
            'schedule-d.line-3': ['computed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['blocked', None],
            'schedule-d.line-9': ['closure_backed_zero', 0],
        },
        {'f8949': 'guard_inapplicable', 'schedule-d': 'blocked'},
        (),
    ),
    (
        (
            ('with_noncovered', 'covered_flag_corrected_to_yes'),
            ('with_noncovered', 'covered_flag_yes'),
        ),
        None,
        {
            'form1040.line-15': ['published_value', 38250],
            'form1040.line-16': ['published_value', 3875],
            'form1040.line-7a': ['published_value', 4000],
            'schedule-d.line-10': ['computed_zero', 0],
            'schedule-d.line-15': ['published_value', 4000],
            'schedule-d.line-16': ['published_value', 4000],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-21': ['computed_zero', 0],
            'schedule-d.line-3': ['computed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['published_value', 4000],
            'schedule-d.line-9': ['closure_backed_zero', 0],
        },
        {'f8949': 'guard_inapplicable', 'schedule-d': 'published'},
        (),
    ),
    (
        (
            ('with_noncovered', 'covered_flag_no_st'),
        ),
        None,
        {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-10': ['computed_zero', 0],
            'schedule-d.line-15': ['computed_zero', 0],
            'schedule-d.line-16': ['blocked', None],
            'schedule-d.line-1a': ['blocked', None],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-21': ['blocked', None],
            'schedule-d.line-3': ['computed_zero', 0],
            'schedule-d.line-7': ['blocked', None],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['closure_backed_zero', 0],
        },
        {'f8949': 'guard_inapplicable', 'schedule-d': 'blocked'},
        (),
    ),
    (
        (
            ('with_noncovered', 'covered_flag_no_w_lt'),
        ),
        None,
        {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-10': ['computed_zero', 0],
            'schedule-d.line-15': ['blocked', None],
            'schedule-d.line-16': ['blocked', None],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-21': ['blocked', None],
            'schedule-d.line-3': ['computed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['closure_backed_zero', 0],
        },
        {'f8949': 'blocked', 'schedule-d': 'blocked'},
        (),
    ),
    (
        (
            ('with_noncovered', 'covered_flag_no_w_st'),
        ),
        None,
        {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-10': ['computed_zero', 0],
            'schedule-d.line-15': ['computed_zero', 0],
            'schedule-d.line-16': ['blocked', None],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-21': ['blocked', None],
            'schedule-d.line-3': ['computed_zero', 0],
            'schedule-d.line-7': ['blocked', None],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['closure_backed_zero', 0],
        },
        {'f8949': 'blocked', 'schedule-d': 'blocked'},
        (),
    ),
    (
        (
            ('with_noncovered', 'duplicate_horizon'),
        ),
        'HorizonModelError',
        {},
        {},
        (),
    ),
    (
        (
            ('with_noncovered', 'late_member_reopened'),
            ('with_noncovered', 'late_yes_reanswered'),
            ('with_noncovered', 'lt_gain'),
            ('with_noncovered', 'probe_e_basis_scalar_missing'),
            ('with_noncovered', 'probe_e_proceeds_scalar_missing'),
            ('with_noncovered', 'probe_f_gain_on_e_in_class_yes'),
            ('new', 'd3_e_basis_missing'),
            ('new', 'd3_e_proceeds_missing'),
        ),
        None,
        {
            'form1040.line-15': ['published_value', 38250],
            'form1040.line-16': ['published_value', 3875],
            'form1040.line-7a': ['published_value', 4000],
            'schedule-d.line-10': ['computed_zero', 0],
            'schedule-d.line-15': ['published_value', 4000],
            'schedule-d.line-16': ['published_value', 4000],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-21': ['computed_zero', 0],
            'schedule-d.line-3': ['computed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['published_value', 4000],
        },
        {'f8949': 'published', 'schedule-d': 'published'},
        (),
    ),
    (
        (
            ('with_noncovered', 'one_exempt_dividend'),
            ('with_noncovered', 'one_exempt_interest'),
            ('with_noncovered', 'one_finding'),
            ('with_noncovered', 'one_gambling_loss'),
            ('with_noncovered', 'one_itemized'),
            ('with_noncovered', 'one_mortgage'),
            ('with_noncovered', 'one_wage'),
            ('with_noncovered', 'probe_wage_one_no'),
            ('new', 't1_stage0'),
            ('new', 'wage_q2_no'),
        ),
        None,
        {
            'form1040.line-15': ['published_value', 34250],
            'form1040.line-16': ['published_value', 3875],
            'form1040.line-7a': ['computed_zero', 0],
            'schedule-d.line-10': ['computed_zero', 0],
            'schedule-d.line-15': ['computed_zero', 0],
            'schedule-d.line-16': ['computed_zero', 0],
            'schedule-d.line-1a': ['computed_zero', 0],
            'schedule-d.line-2': ['computed_zero', 0],
            'schedule-d.line-21': ['computed_zero', 0],
            'schedule-d.line-3': ['computed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['computed_zero', 0],
            'schedule-d.line-9': ['computed_zero', 0],
        },
        {'f8949': 'guard_inapplicable', 'schedule-d': 'guard_inapplicable'},
        (),
    ),
    (
        (
            ('new', 'm_no_no_8949no_pathb_yes'),
        ),
        None,
        {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-10': ['computed_zero', 0],
            'schedule-d.line-15': ['computed_zero', 0],
            'schedule-d.line-16': ['computed_zero', 0],
            'schedule-d.line-1a': ['computed_zero', 0],
            'schedule-d.line-2': ['computed_zero', 0],
            'schedule-d.line-21': ['computed_zero', 0],
            'schedule-d.line-3': ['computed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['computed_zero', 0],
            'schedule-d.line-9': ['computed_zero', 0],
        },
        {'f8949': 'guard_inapplicable', 'schedule-d': 'guard_inapplicable'},
        (),
    ),
    (
        (
            ('with_noncovered', 'one_foreign_tax'),
        ),
        None,
        {
            'form1040.line-15': ['published_value', 34350],
            'form1040.line-16': ['published_value', 3887],
            'form1040.line-7a': ['computed_zero', 0],
            'schedule-d.line-10': ['computed_zero', 0],
            'schedule-d.line-15': ['computed_zero', 0],
            'schedule-d.line-16': ['computed_zero', 0],
            'schedule-d.line-1a': ['computed_zero', 0],
            'schedule-d.line-2': ['computed_zero', 0],
            'schedule-d.line-21': ['computed_zero', 0],
            'schedule-d.line-3': ['computed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['computed_zero', 0],
            'schedule-d.line-9': ['computed_zero', 0],
        },
        {'f8949': 'guard_inapplicable', 'schedule-d': 'guard_inapplicable'},
        (),
    ),
    (
        (
            ('with_noncovered', 'one_part_ii_b'),
        ),
        None,
        {
            'form1040.line-15': ['computed_zero', 0],
            'form1040.line-16': ['computed_zero', 0],
            'form1040.line-7a': ['computed_zero', 0],
            'schedule-d.line-10': ['computed_zero', 0],
            'schedule-d.line-15': ['computed_zero', 0],
            'schedule-d.line-16': ['computed_zero', 0],
            'schedule-d.line-1a': ['computed_zero', 0],
            'schedule-d.line-2': ['computed_zero', 0],
            'schedule-d.line-21': ['computed_zero', 0],
            'schedule-d.line-3': ['computed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['computed_zero', 0],
            'schedule-d.line-9': ['computed_zero', 0],
        },
        {'f8949': 'guard_inapplicable', 'schedule-d': 'guard_inapplicable'},
        (),
    ),
    (
        (
            ('with_noncovered', 'one_student_loan'),
        ),
        None,
        {
            'form1040.line-15': ['published_value', 34050],
            'form1040.line-16': ['published_value', 3851],
            'form1040.line-7a': ['computed_zero', 0],
            'schedule-d.line-10': ['computed_zero', 0],
            'schedule-d.line-15': ['computed_zero', 0],
            'schedule-d.line-16': ['computed_zero', 0],
            'schedule-d.line-1a': ['computed_zero', 0],
            'schedule-d.line-2': ['computed_zero', 0],
            'schedule-d.line-21': ['computed_zero', 0],
            'schedule-d.line-3': ['computed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['computed_zero', 0],
            'schedule-d.line-9': ['computed_zero', 0],
        },
        {'f8949': 'guard_inapplicable', 'schedule-d': 'guard_inapplicable'},
        (),
    ),
    (
        (
            ('with_noncovered', 'probe_c_loss_on_b_in_class_no'),
            ('with_noncovered', 'probe_c_wash_on_b_in_class_no'),
            ('new', 'm_b_old_ic_no'),
        ),
        None,
        {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-10': ['blocked', None],
            'schedule-d.line-15': ['blocked', None],
            'schedule-d.line-16': ['blocked', None],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['blocked', None],
            'schedule-d.line-21': ['blocked', None],
            'schedule-d.line-3': ['blocked', None],
            'schedule-d.line-7': ['blocked', None],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['closure_backed_zero', 0],
        },
        {'f8949': 'blocked', 'schedule-d': 'blocked'},
        (),
    ),
    (
        (
            ('with_noncovered', 'probe_c_loss_on_b_in_class_yes'),
            ('with_noncovered', 'st_loss'),
            ('new', 'd3_b_basis_missing'),
            ('new', 'd3_b_loss'),
            ('new', 'd3_b_proceeds_missing'),
        ),
        None,
        {
            'form1040.line-15': ['published_value', 31250],
            'form1040.line-16': ['published_value', 3515],
            'form1040.line-7a': ['published_value', -3000],
            'schedule-d.line-10': ['computed_zero', 0],
            'schedule-d.line-15': ['computed_zero', 0],
            'schedule-d.line-16': ['published_value', -6000],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['published_value', -6000],
            'schedule-d.line-21': ['published_value', 3000],
            'schedule-d.line-3': ['computed_zero', 0],
            'schedule-d.line-7': ['published_value', -6000],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['closure_backed_zero', 0],
        },
        {'f8949': 'published', 'schedule-d': 'published'},
        (),
    ),
    (
        (
            ('with_noncovered', 'probe_c_wash_on_b_in_class_yes'),
        ),
        None,
        {
            'form1040.line-15': ['published_value', 32250],
            'form1040.line-16': ['published_value', 3635],
            'form1040.line-7a': ['published_value', -2000],
            'schedule-d.line-10': ['computed_zero', 0],
            'schedule-d.line-15': ['computed_zero', 0],
            'schedule-d.line-16': ['published_value', -2000],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['published_value', -2000],
            'schedule-d.line-21': ['published_value', 2000],
            'schedule-d.line-3': ['computed_zero', 0],
            'schedule-d.line-7': ['published_value', -2000],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['closure_backed_zero', 0],
        },
        {'f8949': 'published', 'schedule-d': 'published'},
        (),
    ),
    (
        (
            ('with_noncovered', 'probe_e_basis_object_missing'),
            ('new', 'c_basis_object_missing'),
        ),
        'FindingModelError',
        {},
        {},
        (),
    ),
    (
        (
            ('with_noncovered', 'probe_f_gain_on_e_in_class_no'),
        ),
        None,
        {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-10': ['blocked', None],
            'schedule-d.line-15': ['blocked', None],
            'schedule-d.line-16': ['blocked', None],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-21': ['blocked', None],
            'schedule-d.line-3': ['blocked', None],
            'schedule-d.line-7': ['blocked', None],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['blocked', None],
        },
        {'f8949': 'blocked', 'schedule-d': 'blocked'},
        (),
    ),
    (
        (
            ('with_noncovered', 'probe_mixed_abcf_in_class_no'),
        ),
        None,
        {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-10': ['blocked', None],
            'schedule-d.line-15': ['blocked', None],
            'schedule-d.line-16': ['blocked', None],
            'schedule-d.line-1a': ['blocked', None],
            'schedule-d.line-2': ['blocked', None],
            'schedule-d.line-21': ['blocked', None],
            'schedule-d.line-3': ['blocked', None],
            'schedule-d.line-7': ['blocked', None],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['blocked', None],
        },
        {'f8949': 'blocked', 'schedule-d': 'blocked'},
        (),
    ),
    (
        (
            ('with_noncovered', 'probe_mixed_abcf_in_class_yes'),
        ),
        None,
        {
            'form1040.line-15': ['published_value', 40250],
            'form1040.line-16': ['published_value', 4115],
            'form1040.line-7a': ['published_value', 6000],
            'schedule-d.line-10': ['computed_zero', 0],
            'schedule-d.line-15': ['published_value', 4000],
            'schedule-d.line-16': ['published_value', 6000],
            'schedule-d.line-1a': ['published_value', 1000],
            'schedule-d.line-2': ['published_value', 1000],
            'schedule-d.line-21': ['computed_zero', 0],
            'schedule-d.line-3': ['computed_zero', 0],
            'schedule-d.line-7': ['published_value', 2000],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['published_value', 4000],
        },
        {'f8949': 'published', 'schedule-d': 'published'},
        (),
    ),
    (
        (
            ('with_noncovered', 't0_b_loss_8949_yes'),
            ('new', 'd3_b_code_w_on_gain'),
            ('new', 'm_b_8949_yes'),
        ),
        None,
        {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-10': ['computed_zero', 0],
            'schedule-d.line-15': ['computed_zero', 0],
            'schedule-d.line-16': ['blocked', None],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['blocked', None],
            'schedule-d.line-21': ['blocked', None],
            'schedule-d.line-3': ['computed_zero', 0],
            'schedule-d.line-7': ['blocked', None],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['closure_backed_zero', 0],
        },
        {'f8949': 'blocked', 'schedule-d': 'blocked'},
        (),
    ),
    (
        (
            ('with_noncovered', 'wage_unclosed'),
            ('new', 'm_unanswered_no'),
        ),
        None,
        {
            'form1040.line-15': ['published_value', 34250],
            'form1040.line-16': ['published_value', 3875],
            'form1040.line-7a': ['computed_zero', 0],
            'schedule-d.line-10': ['computed_zero', 0],
            'schedule-d.line-15': ['computed_zero', 0],
            'schedule-d.line-16': ['computed_zero', 0],
            'schedule-d.line-1a': ['computed_zero', 0],
            'schedule-d.line-2': ['computed_zero', 0],
            'schedule-d.line-21': ['computed_zero', 0],
            'schedule-d.line-3': ['computed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['computed_zero', 0],
            'schedule-d.line-9': ['computed_zero', 0],
        },
        {'f8949': 'blocked', 'schedule-d': 'blocked'},
        (),
    ),
    (
        (
            ('with_noncovered', 'wash'),
        ),
        None,
        {
            'form1040.line-15': ['published_value', 32250],
            'form1040.line-16': ['published_value', 3635],
            'form1040.line-7a': ['published_value', -2000],
            'schedule-d.line-10': ['computed_zero', 0],
            'schedule-d.line-15': ['published_value', -2000],
            'schedule-d.line-16': ['published_value', -2000],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-21': ['published_value', 2000],
            'schedule-d.line-3': ['computed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['published_value', -2000],
        },
        {'f8949': 'published', 'schedule-d': 'published'},
        (),
    ),
    (
        (
            ('new', 'c_basis_missing'),
            ('new', 'c_loss'),
            ('new', 'c_proceeds_missing'),
        ),
        None,
        {
            'form1040.line-15': ['published_value', 31250],
            'form1040.line-16': ['published_value', 3515],
            'form1040.line-7a': ['published_value', -3000],
            'schedule-d.line-10': ['computed_zero', 0],
            'schedule-d.line-15': ['computed_zero', 0],
            'schedule-d.line-16': ['published_value', -6000],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-21': ['published_value', 3000],
            'schedule-d.line-3': ['published_value', -6000],
            'schedule-d.line-7': ['published_value', -6000],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['closure_backed_zero', 0],
        },
        {'f8949': 'published', 'schedule-d': 'published'},
        (),
    ),
    (
        (
            ('new', 'c_code_w_on_gain'),
            ('new', 'm_c_8949_yes'),
            ('new', 'm_c_8949_yes_pathb_no'),
        ),
        None,
        {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-10': ['computed_zero', 0],
            'schedule-d.line-15': ['computed_zero', 0],
            'schedule-d.line-16': ['blocked', None],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-21': ['blocked', None],
            'schedule-d.line-3': ['blocked', None],
            'schedule-d.line-7': ['blocked', None],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['closure_backed_zero', 0],
        },
        {'f8949': 'blocked', 'schedule-d': 'blocked'},
        (),
    ),
    (
        (
            ('new', 'c_loss_path_b_unanswered'),
        ),
        None,
        {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-10': ['computed_zero', 0],
            'schedule-d.line-15': ['computed_zero', 0],
            'schedule-d.line-16': ['published_value', -6000],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-21': ['published_value', 3000],
            'schedule-d.line-3': ['published_value', -6000],
            'schedule-d.line-7': ['published_value', -6000],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['closure_backed_zero', 0],
        },
        {'f8949': 'blocked', 'schedule-d': 'blocked'},
        (OTHER_ADJUSTMENTS_QUESTION,),
    ),
    (
        (
            ('new', 'c_wash'),
            ('new', 'w_c_object_wash_no_row'),
        ),
        None,
        {
            'form1040.line-15': ['published_value', 32250],
            'form1040.line-16': ['published_value', 3635],
            'form1040.line-7a': ['published_value', -2000],
            'schedule-d.line-10': ['computed_zero', 0],
            'schedule-d.line-15': ['computed_zero', 0],
            'schedule-d.line-16': ['published_value', -2000],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-21': ['published_value', 2000],
            'schedule-d.line-3': ['published_value', -2000],
            'schedule-d.line-7': ['published_value', -2000],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['closure_backed_zero', 0],
        },
        {'f8949': 'published', 'schedule-d': 'published'},
        (),
    ),
    (
        (
            ('new', 'd3_b_shared_transaction'),
        ),
        None,
        {
            'form1040.line-15': ['published_value', 33250],
            'form1040.line-16': ['published_value', 3755],
            'form1040.line-7a': ['published_value', -1000],
            'schedule-d.line-10': ['computed_zero', 0],
            'schedule-d.line-15': ['computed_zero', 0],
            'schedule-d.line-16': ['published_value', -1000],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['published_value', -1000],
            'schedule-d.line-21': ['published_value', 1000],
            'schedule-d.line-3': ['computed_zero', 0],
            'schedule-d.line-7': ['published_value', -1000],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['closure_backed_zero', 0],
        },
        {'f8949': 'published', 'schedule-d': 'published'},
        (),
    ),
    (
        (
            ('new', 'd3_c_two_sales_one_missing'),
        ),
        None,
        {
            'form1040.line-15': ['published_value', 33250],
            'form1040.line-16': ['published_value', 3755],
            'form1040.line-7a': ['published_value', -1000],
            'schedule-d.line-10': ['computed_zero', 0],
            'schedule-d.line-15': ['computed_zero', 0],
            'schedule-d.line-16': ['published_value', -1000],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-21': ['published_value', 1000],
            'schedule-d.line-3': ['published_value', -1000],
            'schedule-d.line-7': ['published_value', -1000],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['closure_backed_zero', 0],
        },
        {'f8949': 'published', 'schedule-d': 'published'},
        (),
    ),
    (
        (
            ('new', 'dup_b_and_c_ic_no'),
        ),
        None,
        {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-10': ['computed_zero', 0],
            'schedule-d.line-15': ['computed_zero', 0],
            'schedule-d.line-16': ['blocked', None],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['published_value', -6000],
            'schedule-d.line-21': ['blocked', None],
            'schedule-d.line-3': ['blocked', None],
            'schedule-d.line-7': ['blocked', None],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['closure_backed_zero', 0],
        },
        {'f8949': 'blocked', 'schedule-d': 'blocked'},
        (),
    ),
    (
        (
            ('new', 'dup_b_and_c_ic_yes'),
        ),
        None,
        {
            'form1040.line-15': ['published_value', 31250],
            'form1040.line-16': ['published_value', 3515],
            'form1040.line-7a': ['published_value', -3000],
            'schedule-d.line-10': ['computed_zero', 0],
            'schedule-d.line-15': ['computed_zero', 0],
            'schedule-d.line-16': ['published_value', -12000],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['published_value', -6000],
            'schedule-d.line-21': ['published_value', 3000],
            'schedule-d.line-3': ['published_value', -6000],
            'schedule-d.line-7': ['published_value', -12000],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['closure_backed_zero', 0],
        },
        {'f8949': 'published', 'schedule-d': 'published'},
        (),
    ),
    (
        (
            ('new', 'f_gain'),
            ('new', 'late_member_reanswered_yes'),
            ('new', 't1_stage4'),
        ),
        None,
        {
            'form1040.line-15': ['published_value', 38250],
            'form1040.line-16': ['published_value', 3875],
            'form1040.line-7a': ['published_value', 4000],
            'schedule-d.line-10': ['published_value', 4000],
            'schedule-d.line-15': ['published_value', 4000],
            'schedule-d.line-16': ['published_value', 4000],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-21': ['computed_zero', 0],
            'schedule-d.line-3': ['computed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['closure_backed_zero', 0],
        },
        {'f8949': 'published', 'schedule-d': 'published'},
        (),
    ),
    (
        (
            ('new', 'f_gain_new_ic_unanswered'),
        ),
        None,
        {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-10': ['blocked', None],
            'schedule-d.line-15': ['blocked', None],
            'schedule-d.line-16': ['blocked', None],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-21': ['blocked', None],
            'schedule-d.line-3': ['blocked', None],
            'schedule-d.line-7': ['blocked', None],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['closure_backed_zero', 0],
        },
        {'f8949': 'blocked', 'schedule-d': 'blocked'},
        (IN_CLASS_QUESTION,),
    ),
    (
        (
            ('new', 'f_gain_path_b_unanswered'),
        ),
        None,
        {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-10': ['published_value', 4000],
            'schedule-d.line-15': ['published_value', 4000],
            'schedule-d.line-16': ['published_value', 4000],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-21': ['computed_zero', 0],
            'schedule-d.line-3': ['computed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['closure_backed_zero', 0],
        },
        {'f8949': 'blocked', 'schedule-d': 'blocked'},
        (OTHER_ADJUSTMENTS_QUESTION,),
    ),
    (
        (
            ('new', 'f_gain_q2_no_with_member'),
            ('new', 'late_member_after_no'),
            ('new', 'm_c_q2_no_with_member'),
            ('new', 'q2_late_yes_stale'),
            ('new', 't1_stage1'),
        ),
        None,
        {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-10': ['blocked', None],
            'schedule-d.line-15': ['blocked', None],
            'schedule-d.line-16': ['blocked', None],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-21': ['blocked', None],
            'schedule-d.line-3': ['blocked', None],
            'schedule-d.line-7': ['blocked', None],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['closure_backed_zero', 0],
        },
        {'f8949': 'blocked', 'schedule-d': 'blocked'},
        (Q2_QUESTION,),
    ),
    (
        (
            ('new', 'wage_q2_unanswered'),
        ),
        None,
        {
            'form1040.line-15': ['published_value', 34250],
            'form1040.line-16': ['published_value', 3875],
            'form1040.line-7a': ['computed_zero', 0],
            'schedule-d.line-10': ['computed_zero', 0],
            'schedule-d.line-15': ['computed_zero', 0],
            'schedule-d.line-16': ['computed_zero', 0],
            'schedule-d.line-1a': ['computed_zero', 0],
            'schedule-d.line-2': ['computed_zero', 0],
            'schedule-d.line-21': ['computed_zero', 0],
            'schedule-d.line-3': ['computed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['computed_zero', 0],
            'schedule-d.line-9': ['computed_zero', 0],
        },
        {'f8949': 'blocked', 'schedule-d': 'blocked'},
        (),
    ),
    (
        (
            ('new', 'f_holding_mismatch'),
            ('new', 't1_stage3'),
        ),
        None,
        {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-10': ['blocked', None],
            'schedule-d.line-15': ['blocked', None],
            'schedule-d.line-16': ['blocked', None],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-21': ['blocked', None],
            'schedule-d.line-3': ['computed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['closure_backed_zero', 0],
        },
        {'f8949': 'blocked', 'schedule-d': 'blocked'},
        (),
    ),
    (
        (
            ('new', 'm_b_q1_no_with_member'),
        ),
        None,
        {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-10': ['blocked', None],
            'schedule-d.line-15': ['blocked', None],
            'schedule-d.line-16': ['blocked', None],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['blocked', None],
            'schedule-d.line-21': ['blocked', None],
            'schedule-d.line-3': ['blocked', None],
            'schedule-d.line-7': ['blocked', None],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['closure_backed_zero', 0],
        },
        {'f8949': 'blocked', 'schedule-d': 'blocked'},
        (NONCOVERED_QUESTION,),
    ),
    (
        (
            ('new', 'm_bf_yes_yes'),
        ),
        None,
        {
            'form1040.line-15': ['published_value', 32250],
            'form1040.line-16': ['published_value', 3635],
            'form1040.line-7a': ['published_value', -2000],
            'schedule-d.line-10': ['published_value', 4000],
            'schedule-d.line-15': ['published_value', 4000],
            'schedule-d.line-16': ['published_value', -2000],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['published_value', -6000],
            'schedule-d.line-21': ['published_value', 2000],
            'schedule-d.line-3': ['computed_zero', 0],
            'schedule-d.line-7': ['published_value', -6000],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['closure_backed_zero', 0],
        },
        {'f8949': 'published', 'schedule-d': 'published'},
        (),
    ),
    (
        (
            ('new', 'm_e_yes_q2_yes_nothing'),
        ),
        None,
        {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-10': ['blocked', None],
            'schedule-d.line-15': ['blocked', None],
            'schedule-d.line-16': ['blocked', None],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-21': ['blocked', None],
            'schedule-d.line-3': ['blocked', None],
            'schedule-d.line-7': ['blocked', None],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['published_value', 4000],
        },
        {'f8949': 'blocked', 'schedule-d': 'blocked'},
        (),
    ),
    (
        (
            ('new', 'm_f_q1_yes_nothing'),
        ),
        None,
        {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-10': ['published_value', 4000],
            'schedule-d.line-15': ['published_value', 4000],
            'schedule-d.line-16': ['blocked', None],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-21': ['blocked', None],
            'schedule-d.line-3': ['blocked', None],
            'schedule-d.line-7': ['blocked', None],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['closure_backed_zero', 0],
        },
        {'f8949': 'blocked', 'schedule-d': 'blocked'},
        (),
    ),
    (
        (
            ('new', 'mixed_abcf'),
            ('new', 'mixed_abcf_old_ic_unanswered'),
        ),
        None,
        {
            'form1040.line-15': ['published_value', 40250],
            'form1040.line-16': ['published_value', 4115],
            'form1040.line-7a': ['published_value', 6000],
            'schedule-d.line-10': ['published_value', 4000],
            'schedule-d.line-15': ['published_value', 4000],
            'schedule-d.line-16': ['published_value', 6000],
            'schedule-d.line-1a': ['published_value', 1000],
            'schedule-d.line-2': ['published_value', -500],
            'schedule-d.line-21': ['computed_zero', 0],
            'schedule-d.line-3': ['published_value', 1500],
            'schedule-d.line-7': ['published_value', 2000],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['closure_backed_zero', 0],
        },
        {'f8949': 'published', 'schedule-d': 'published'},
        (),
    ),
    (
        (
            ('new', 'q2_late_yes_reanswered'),
        ),
        None,
        {
            'form1040.line-15': ['published_value', 32250],
            'form1040.line-16': ['published_value', 3635],
            'form1040.line-7a': ['published_value', -2000],
            'schedule-d.line-10': ['published_value', 4000],
            'schedule-d.line-15': ['published_value', 4000],
            'schedule-d.line-16': ['published_value', -2000],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-21': ['published_value', 2000],
            'schedule-d.line-3': ['published_value', -6000],
            'schedule-d.line-7': ['published_value', -6000],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['closure_backed_zero', 0],
        },
        {'f8949': 'published', 'schedule-d': 'published'},
        (),
    ),
    (
        (
            ('new', 't1_stage2'),
        ),
        None,
        {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-10': ['blocked', None],
            'schedule-d.line-15': ['blocked', None],
            'schedule-d.line-16': ['blocked', None],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-21': ['blocked', None],
            'schedule-d.line-3': ['computed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['closure_backed_zero', 0],
        },
        {'f8949': 'blocked', 'schedule-d': 'blocked'},
        (IN_CLASS_QUESTION,),
    ),
    (
        (
            ('new', 't2_stage0'),
        ),
        None,
        {
            'form1040.line-15': ['published_value', 33750],
            'form1040.line-16': ['published_value', 3815],
            'form1040.line-7a': ['published_value', -500],
            'schedule-d.line-10': ['computed_zero', 0],
            'schedule-d.line-15': ['computed_zero', 0],
            'schedule-d.line-16': ['published_value', -500],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['published_value', -500],
            'schedule-d.line-21': ['published_value', 500],
            'schedule-d.line-3': ['computed_zero', 0],
            'schedule-d.line-7': ['published_value', -500],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['closure_backed_zero', 0],
        },
        {'f8949': 'published', 'schedule-d': 'published'},
        (),
    ),
    (
        (
            ('new', 't2_stage1'),
        ),
        None,
        {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-10': ['blocked', None],
            'schedule-d.line-15': ['blocked', None],
            'schedule-d.line-16': ['blocked', None],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['published_value', -500],
            'schedule-d.line-21': ['blocked', None],
            'schedule-d.line-3': ['blocked', None],
            'schedule-d.line-7': ['blocked', None],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['closure_backed_zero', 0],
        },
        {'f8949': 'blocked', 'schedule-d': 'blocked'},
        (Q2_QUESTION,),
    ),
    (
        (
            ('new', 't2_stage2'),
        ),
        None,
        {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-10': ['blocked', None],
            'schedule-d.line-15': ['blocked', None],
            'schedule-d.line-16': ['blocked', None],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['blocked', None],
            'schedule-d.line-21': ['blocked', None],
            'schedule-d.line-3': ['blocked', None],
            'schedule-d.line-7': ['blocked', None],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['closure_backed_zero', 0],
        },
        {'f8949': 'blocked', 'schedule-d': 'blocked'},
        (IN_CLASS_QUESTION,),
    ),
    (
        (
            ('new', 't2_stage3'),
            ('new', 't2_stage3_old_ic_no'),
        ),
        None,
        {
            'form1040.line-15': ['published_value', 35250],
            'form1040.line-16': ['published_value', 3995],
            'form1040.line-7a': ['published_value', 1000],
            'schedule-d.line-10': ['computed_zero', 0],
            'schedule-d.line-15': ['computed_zero', 0],
            'schedule-d.line-16': ['published_value', 1000],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['published_value', -500],
            'schedule-d.line-21': ['computed_zero', 0],
            'schedule-d.line-3': ['published_value', 1500],
            'schedule-d.line-7': ['published_value', 1000],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['closure_backed_zero', 0],
        },
        {'f8949': 'published', 'schedule-d': 'published'},
        (),
    ),
)

EXPECTED = {
    case: (error, lines, attachments, questions)
    for cases, error, lines, attachments, questions in CASE_EXPECTATIONS
    for case in cases
}


@pytest.mark.parametrize("group, name", sorted(EXPECTED))
def test_current_box_c_and_f_cases(world: SimpleNamespace, group: str, name: str) -> None:
    builders = world.new if group == "new" else world.carried
    result = _run(world, builders[name], f"demo.cf.current.{name}")
    error, lines, attachments, questions = EXPECTED[group, name]
    assert result.get("error") == error, result.get("message")
    if error == "FindingModelError":
        assert '"basis" is a required property' in result["message"]
        return
    if error == "HorizonModelError":
        assert "demo.ns.p0b.shared.h0" in result["message"]
        return
    _assert_sound(name, result)
    assert result["lines"] == lines
    assert result["attachments"] == attachments
    assert set(questions) <= set(result["questions"])
    if group == "new" and name in world.cfp.HAND:
        assert world.cfp.check(name, result) == {}


def test_boundary_no_without_member_names_that_answer(world: SimpleNamespace) -> None:
    case = _run(world, world.carried["boundary_no_without_member"], "demo.cf.boundary-without-member")
    assert case["lines"]["form1040.line-15"] == ["blocked", None]
    assert case["attachments"] == {"f8949": "blocked", "schedule-d": "blocked"}
    assert IN_CLASS_QUESTION not in case["questions"]
    # The answer that stops the return is the one it names.
    assert any(question.startswith("Do all of your sales whose basis was not reported") for question in case["questions"])


def test_the_in_class_question_is_asked_where_it_can_admit_the_return(world: SimpleNamespace) -> None:
    case = _run(world, world.new["f_gain_new_ic_unanswered"], "demo.cf.missing-in-class")
    assert case["lines"]["schedule-d.line-10"] == ["blocked", None]
    assert IN_CLASS_QUESTION in case["questions"]
    assert case["rows"]["schedule-d-line10"][1] == "DEPENDENCY_ABSENT"


@pytest.mark.parametrize("name, line", [
    ("c_code_w_on_gain", "schedule-d.line-10"),
    ("f_holding_mismatch", "schedule-d.line-3"),
])
def test_a_failing_sale_does_not_block_the_other_term_line(world: SimpleNamespace, name: str, line: str) -> None:
    case = _run(world, world.new[name], f"demo.cf.current.other-term.{name}")
    assert case["lines"][line] == ["computed_zero", 0]
    other = "schedule-d.line-3" if line.endswith("-10") else "schedule-d.line-10"
    assert case["lines"][other] == ["blocked", None]
    assert case["reasons"][other]


def test_one_sale_recorded_as_box_c_and_box_f_blocks(world: SimpleNamespace) -> None:
    case = _run(world, world.new["c_and_f_same_sale"], "demo.cf.same-sale")
    assert case["lines"]["schedule-d.line-3"] == case["lines"]["schedule-d.line-10"] == ["blocked", None]
    assert case["lines"]["form1040.line-15"] == ["blocked", None]
    assert case["attachments"] == {"f8949": "blocked", "schedule-d": "blocked"}
    for term, line in (("st", "schedule-d-line3"), ("lt", "schedule-d-line10")):
        assert case["rows"][line] == ["blocked", "DEPENDENCY_ABSENT", [f"f8949.no1099b-{term}-txn.identity-check"]]


def test_a_late_sale_after_yes_requires_a_fresh_answer(world: SimpleNamespace) -> None:
    stale = _run(world, world.new["q2_late_yes_stale"], "demo.cf.late-stale")
    assert stale["lines"]["schedule-d.line-3"] == stale["lines"]["schedule-d.line-10"] == ["blocked", None]
    assert Q2_QUESTION in stale["questions"]
    reanswered = _run(world, world.new["q2_late_yes_reanswered"], "demo.cf.late-reanswered")
    assert reanswered["lines"]["form1040.line-15"][0] == "published_value"
    assert Q2_QUESTION not in reanswered["questions"]


@pytest.mark.parametrize("name, line, value", [
    ("c_loss_path_b_unanswered", "schedule-d.line-3", -6000),
    ("f_gain_path_b_unanswered", "schedule-d.line-10", 4000),
])
def test_path_b_unanswered_blocks_the_return_but_not_lines_3_and_10(
    world: SimpleNamespace, name: str, line: str, value: int,
) -> None:
    case = _run(world, world.new[name], f"demo.cf.current.path-b.{name}")
    assert case["lines"][line] == ["published_value", value]
    assert case["lines"]["schedule-d.line-16"] == ["published_value", value]
    assert case["lines"]["form1040.line-7a"] == case["lines"]["form1040.line-15"] == ["blocked", None]
    assert case["attachments"] == {"f8949": "blocked", "schedule-d": "blocked"}
    assert OTHER_ADJUSTMENTS_QUESTION in case["questions"]


def test_nothing_sold_settles_without_the_sale_list_answer(world: SimpleNamespace) -> None:
    case = _run(world, world.new["wage_q2_unanswered"], "demo.cf.missing-sale-list-answer")
    assert case["lines"]["form1040.line-15"] == ["published_value", 34250]
    assert Q2_QUESTION not in case["questions"]


def test_the_missing_sale_list_answer_is_asked_once_something_was_sold(world: SimpleNamespace) -> None:
    acts = [act for act in world.new["d3_b_loss"]() if "f8949.no1099b-sold.source-closure" not in json.dumps(act)]
    from tests.helpers import current_core_returns as ccr

    case = _run(world, lambda: ccr._renumbered(acts), "demo.cf.missing-sale-list-answer-sold")
    assert case["lines"]["form1040.line-15"] == ["blocked", None]
    assert Q2_QUESTION in case["questions"]


def test_expectation_table_covers_every_track0_case(world: SimpleNamespace) -> None:
    assert set(EXPECTED).isdisjoint(RETIRED_SCALAR_CASES)
    assert {name for group, name in EXPECTED if group == "new"} | DUPLICATES.keys() | {
        name for group, name in RETIRED_SCALAR_CASES if group == "new"
    } == set(world.new)
    assert {name for group, name in EXPECTED if group == "with_noncovered"} | {
        name for group, name in RETIRED_SCALAR_CASES if group == "with_noncovered"
    } == set(world.carried)
