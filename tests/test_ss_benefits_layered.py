"""Social Security benefits scope answers on both runners."""

from pathlib import Path
from typing import Any, cast

import pytest

from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import validate_package
from packages.derivation.supersession import AdoptedPackage
from packages.kernel.act_log import ActLog
from packages.tax.answer_supersession import Answer, SupersessionRequired, record_answers_durably
from packages.tax.loader import tax_registry
from packages.tax.posture_recording import ORDINARY_DEFAULTS
from tests import core_v1
from tests.helpers.rule_slice import RuleSlice, run_slice, slice_from_validation
from tests.test_form1099g_box1_schedule1_line7 import _act, _attested
from tests.test_ssa1099_benefits_line6_track2 import USER, _renumber, _ssa_acts
from tools.package_successor import load_corpus

P = "tax.us.2025."
SCOPE = "social-security-benefits"
LINE_6B = P + "form1040.line-6b"
PLAIN = (
    "no-unsupported-line1-entries",
    "no-pension-annuity-line5b",
    "no-form-8815",
    "no-excluded-adoption-benefits",
    "no-puerto-rico-or-samoa-income",
    "no-rrb-or-foreign-social-benefit",
)
ELECTION = "no-lump-sum-election"
PROVED = (
    "no-traditional-ira-deduction",
    "no-form-2555",
    "no-form-4563",
)
DEFAULTED = PLAIN + PROVED
ALL = DEFAULTED + (ELECTION,)
PROOFS = {
    "no-traditional-ira-deduction": ("schedule1-adjustments-scope.no-line20-ira-deduction",),
    "no-form-2555": ("eic.no-unsupported-situations",),
    "no-form-4563": (
        "ss-benefits-scope.no-puerto-rico-or-samoa-income",
        "sli-scope.no-form-4563",
        "ctc.no-puerto-rico-or-4563-exclusion",
    ),
}


def _fact(token: str) -> str:
    return P + "ss-benefits-scope." + token


def _resolved(token: str) -> str:
    return _fact(token) + "-resolved"


def _acts(
    *, default: str = "on", override: str | None = None,
    answers: dict[str, str] | None = None, drop: tuple[str, ...] = (),
    proofs: dict[str, str] | None = None,
    benefits: list[tuple[float, float, float]] | None = None,
) -> list[dict[str, Any]]:
    answers = answers or {}
    proofs = proofs or {}
    acts = [cast(dict[str, Any], act) for act in _ssa_acts(
        benefits=[(12000.0, 0.0, 12000.0)] if benefits is None else benefits,
        ira_amounts=[], wages=40000,
    )]
    drop_facts = {_fact(token) for token in ALL} | {P + slug for slug in drop}
    drop_facts.update(P + slug for slug in proofs)
    kept: list[dict[str, Any]] = []
    for act in acts:
        finding = act.get("payload", {}).get("finding") if isinstance(act.get("payload"), dict) else None
        fact = str(finding.get("fact_id", "")).partition("|")[0] if isinstance(finding, dict) else ""
        if fact in drop_facts:
            continue
        if fact == ORDINARY_DEFAULTS and isinstance(finding, dict):
            value = finding["value"]
            value["default"] = default
            if override:
                value["overrides"] = [{"scope": SCOPE, "value": override}]
        kept.append(act)
    held = {
        cast(dict[str, Any], cast(dict[str, Any], act.get("payload", {})).get("bundle", {})).get("id")
        for act in kept if act.get("kind") == "bundle-adoption"
    }
    if "tax.us.2025.workspace-posture.vocabulary" not in held:
        kept.insert(-1, cast(dict[str, Any], _act(len(kept), "bundle-adoption", {
            "bundle": core_v1.load_content("workspace-posture.bundle.json"),
        })))
    if not any(
        str(cast(dict[str, Any], cast(dict[str, Any], act.get("payload", {})).get("finding", {})).get("fact_id", ""))
        .startswith(ORDINARY_DEFAULTS + "|")
        for act in kept
    ):
        kept.insert(-1, cast(dict[str, Any], _act(len(kept), "assertion", {"finding": _attested(
            "demo.ssa.posture.ordinary-defaults", f"{ORDINARY_DEFAULTS}|tax-year=2025",
            {"default": default, "overrides": (
                [{"scope": SCOPE, "value": override}] if override else []
            )},
        )})))
    for token, value in answers.items():
        kept.insert(-1, cast(dict[str, Any], _act(len(kept), "assertion", {"finding": _attested(
            f"demo.ssa.answer.{token}", f"{_fact(token)}|tax-year=2025", value)})))
    extra_bundles = []
    if any(slug.startswith("eic.") for slug in proofs):
        extra_bundles.append(("tax.us.2025.eic-questions.vocabulary", "eic-questions.bundle.json"))
    if any(slug.startswith("sli-scope.") for slug in proofs):
        extra_bundles.append(("tax.us.2025.sli-scope.vocabulary", "sli-scope.bundle.v2.json"))
    if any(slug.startswith("ctc.") and not slug.startswith("ctc.sch8812.") for slug in proofs):
        extra_bundles.append(("tax.us.2025.ctc-return-questions.vocabulary", "ctc-return-questions.bundle.json"))
    if any(slug.startswith("ctc.sch8812.") for slug in proofs):
        extra_bundles.append((
            "tax.us.2025.sch8812-line2b-questions.vocabulary",
            "sch8812-line2b-questions.bundle.v1.json",
        ))
    if any(slug.startswith("odc.") for slug in proofs):
        extra_bundles.append(("tax.us.2025.odc-return-questions.vocabulary", "odc-return-questions.bundle.json"))
    if any(slug.startswith("schedule1-adjustments-scope.") for slug in proofs):
        extra_bundles.append((
            "tax.us.2025.schedule1-adjustments-scope.vocabulary",
            "schedule1-adjustments-scope.bundle.json",
        ))
    for bundle_id, filename in extra_bundles:
        if bundle_id not in held:
            kept.insert(-1, cast(dict[str, Any], _act(len(kept), "bundle-adoption", {
                "bundle": core_v1.load_content(filename),
            })))
    for slug, value in proofs.items():
        kept.insert(-1, cast(dict[str, Any], _act(len(kept), "assertion", {"finding": _attested(
            f"demo.ssa.proof.{slug}", f"{P}{slug}|tax-year=2025", value)})))
    return [cast(dict[str, Any], act) for act in _renumber(cast(list[dict[str, object]], kept))]


def _slice() -> RuleSlice:
    package = core_v1.package()
    corpus, _ = load_corpus(core_v1.CONTENT)
    validation = validate_package(package, corpus, DerivationSchemas())
    keep = {P + "rule.ss-benefits-scope." + token + "-resolved" for token in ALL} | {
        P + "rule.ss-benefits-scope.form-2555-indicated",
        P + "rule.ss-benefits-scope.form-4563-indicated",
        P + "rule.ss-benefits-scope.no-form-2555-current-yes",
        P + "rule.ss-benefits-scope.no-form-2555-current-no",
        P + "rule.ss-benefits-scope.no-form-4563-current-yes",
        P + "rule.ss-benefits-scope.no-form-4563-current-no",
        P + "rule.ss-benefits-scope.no-puerto-rico-or-samoa-income-current-yes",
        P + "rule.ss-benefits-scope.no-puerto-rico-or-samoa-income-current-no",
        P + "rule.eic.no-unsupported-situations-current-yes",
        P + "rule.sli-scope.no-form-4563-current-yes",
        P + "rule.ctc.no-puerto-rico-or-4563-exclusion-current-yes",
        P + "rule.schedule1-adjustments-scope.no-line20-ira-deduction-current-yes",
        P + "rule.schedule1-adjustments-scope.no-line20-ira-deduction-current-no",
        P + "rule.sli-scope.no-form-2555-current-no",
        P + "rule.sli-scope.no-form-4563-current-no",
        P + "rule.sli-scope.no-puerto-rico-or-samoa-income-current-no",
        P + "rule.odc.no-form-2555-current-no",
        P + "rule.ctc.sch8812.no-form-2555-line45-or-line50-amount-current-no",
        P + "rule.ctc.no-puerto-rico-or-4563-exclusion-current-no",
    }
    return slice_from_validation(
        package, validation,
        keep=lambda member: member["id"] in keep
        or member["schema"] not in {"form-field.v1", "rule-artifact.v1", "attachment-rule.v1"},
    )


def _live_run(acts: list[dict[str, Any]], run_id: str, *, withhold_proofs: bool = False) -> dict[str, Any]:
    """Live coordinator with the ten scope answers left unanswered."""
    import json
    from tempfile import TemporaryDirectory

    from packages.derivation.live import live_coordinate_run
    from packages.derivation.live_workspace import WorkspaceCapability
    from tests.helpers.current_core_upgrade import finish
    from tests.test_ssa1099_benefits_line6_track2 import ROOT, SCOPE as RUN_SCOPE, _surface

    withhold = tuple(_fact(token) for token in ALL)
    if withhold_proofs:
        withhold += tuple(P + slug for slug in ASSUMPTION_DROP)
    finished = finish(acts, note=run_id, actor=USER, withhold=withhold)
    with TemporaryDirectory() as tmp:
        result = live_coordinate_run(
            WorkspaceCapability(Path(tmp) / "L"),
            repo_root=ROOT, authoritative_acts=finished, workspace_revision=len(finished),
            run_scope=RUN_SCOPE, scope_user=USER, request={"schema": "run-request.v1"},
            run_id=run_id, governance_pins=[], surface=_surface(), output_name="out.json",
        )
        assert result.refusal is None and result.presentation_path is not None
        return cast(dict[str, Any], json.loads(result.presentation_path.read_text("utf-8")))


def _resolve(acts: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any]]:
    result = run_slice(_slice(), tuple(acts), "demo.run.ss", subject_id=USER)
    published = {
        p.finding["symbol"].removeprefix(P + "ss-benefits-scope.").removesuffix("-resolved"): p.finding
        for p in result.forward.publications if str(p.finding["symbol"]).endswith("-resolved")
        and str(p.finding["symbol"]).startswith(P + "ss-benefits-scope.")
    }
    blocked = {
        d["artifact_id"].removeprefix(P + "rule.ss-benefits-scope.").removesuffix("-resolved"): d
        for d in result.forward.dispositions
        if d["disposition"] == "blocked" and str(d["artifact_id"]).endswith("-resolved")
    }
    return published, blocked


PROOF_DROP = tuple(slug for slugs in PROOFS.values() for slug in slugs)
ASSUMPTION_DROP = (
    "eic.no-unsupported-situations",
    "sli-scope.no-form-4563",
    "ctc.no-puerto-rico-or-4563-exclusion",
)


def test_posture_on_assumes_every_unanswered_condition() -> None:
    published, blocked = _resolve(_acts(drop=PROOF_DROP))
    assert sorted(blocked) == [ELECTION]
    assert blocked[ELECTION]["code"] == "DEPENDENCY_ABSENT"
    for token in DEFAULTED:
        assert published[token]["value"] == "yes"
        assert published[token]["resolution"]["posture"]["scope"] == SCOPE
    published, blocked = _resolve(_acts(drop=PROOF_DROP, answers={ELECTION: "yes"}))
    assert not blocked
    assert published[ELECTION]["value"] == "yes"
    assert published[ELECTION]["resolution"]["level"] == "shortcut"


def test_posture_off_asks_for_every_condition() -> None:
    published, blocked = _resolve(_acts(default="off", drop=PROOF_DROP))
    assert not published
    assert sorted(blocked) == sorted(ALL)
    assert {d["code"] for d in blocked.values()} == {"DEPENDENCY_ABSENT"}


@pytest.mark.parametrize("override", ["on", "off"])
def test_a_topic_override_beats_the_workspace_default(override: str) -> None:
    published, blocked = _resolve(_acts(
        default="off" if override == "on" else "on", override=override, drop=PROOF_DROP,
    ))
    if override == "on":
        assert sorted(blocked) == [ELECTION]
        assert {published[token]["value"] for token in DEFAULTED} == {"yes"}
    else:
        assert not published
        assert sorted(blocked) == sorted(ALL)


@pytest.mark.parametrize("default", ["off", "on"])
def test_a_shortcut_answer_wins_over_the_default(default: str) -> None:
    published, _ = _resolve(_acts(
        default=default, answers={token: "no" for token in ALL}, drop=PROOF_DROP,
    ))
    assert {published[token]["value"] for token in ALL} == {"no"}
    assert {published[token]["resolution"]["level"] for token in ALL} == {"shortcut"}


@pytest.mark.parametrize(
    ("token", "proof"),
    [(token, proof) for token in PROVED for proof in PROOFS[token]],
)
def test_an_explicit_proof_settles_the_unanswered_node(token: str, proof: str) -> None:
    published, blocked = _resolve(_acts(
        default="off", drop=PROOF_DROP, proofs={proof: "yes"},
    ))
    assert token in published
    assert published[token]["value"] == "yes"
    assert published[token]["resolution"]["level"] == "granular"
    assert token not in blocked


@pytest.mark.parametrize("token", PROVED)
def test_a_shortcut_against_an_explicit_proof_conflicts(token: str) -> None:
    _, blocked = _resolve(_acts(
        default="off", answers={token: "no"}, drop=PROOF_DROP,
        proofs={PROOFS[token][0]: "yes"},
    ))
    assert blocked[token]["code"] == "LAYER_CONFLICT"


@pytest.mark.live
def test_an_ssa1099_return_computes_line_6b_on_assumptions() -> None:
    """Coordinator witness: recorded SSA-1099 benefits reach line 6b on assumptions."""
    unanswered = _live_run(_acts(drop=ASSUMPTION_DROP), "demo.run.ss.line6b.election", withhold_proofs=True)
    [blocked] = [s["resolved"] for s in unanswered["sections"] if s["field"]["id"] == LINE_6B]
    assert blocked["disposition"] == "blocked"
    nodes = {n["node"]: n for n in unanswered["assumptionTree"]["nodes"].values() if "node" in n}
    assert nodes[_fact(ELECTION)]["missing"]
    model = _live_run(
        _acts(drop=ASSUMPTION_DROP, answers={ELECTION: "yes"}), "demo.run.ss.line6b", withhold_proofs=True,
    )
    [line] = [s["resolved"] for s in model["sections"] if s["field"]["id"] == LINE_6B]
    assert line["disposition"] == "published_value"
    assert line["value"] == 10200
    nodes = {n["node"]: n for n in model["assumptionTree"]["nodes"].values() if "node" in n}
    for token in PLAIN + ("no-form-2555", "no-form-4563"):
        assert nodes[_fact(token)]["assumed"]
    assert not nodes[_fact(ELECTION)]["assumed"]
    ira = nodes[_fact("no-traditional-ira-deduction")]
    assert ira["value"] == "yes"


@pytest.mark.live
def test_a_layer_conflict_shows_both_answers() -> None:
    model = _live_run(_acts(
        answers={"no-form-2555": "no", ELECTION: "yes"}, drop=PROOF_DROP,
        proofs={"eic.no-unsupported-situations": "yes"},
    ), "demo.run.ss.conflict")
    [line] = [s["resolved"] for s in model["sections"] if s["field"]["id"] == LINE_6B]
    assert line["disposition"] == "blocked"
    [node] = [
        n for n in model["assumptionTree"]["nodes"].values()
        if n.get("node") == _fact("no-form-2555")
    ]
    assert node["code"] == "LAYER_CONFLICT"
    assert node["conflict"]["shortcut"]["source"] == _fact("no-form-2555")
    assert node["conflict"]["shortcut"]["value"] == "no"
    [proof] = node["conflict"]["supersedes"]["keepingShortcut"]
    assert proof["source"] == P + "eic.no-unsupported-situations"


@pytest.mark.live
def test_a_recorded_answer_replaces_the_default(tmp_path: Path) -> None:
    """Recorder witness: a plain answer saved through the common recorder."""
    log = ActLog(tmp_path / "workspace", tax_registry())
    fields = _slice()
    fact = _fact("no-form-8815")
    record_answers_durably(
        log, AdoptedPackage(fields.package, fields.members, fields.schemas),
        answers=[Answer(fact, {"tax-year": "2025"}, "no")], submission_id="demo.save.ss.8815",
        actor=USER, at="2026-10-03T11:00:00Z", expected_revision=0,
    )
    saved = log.read().acts[-1]
    finding = cast(dict[str, Any], cast(dict[str, Any], saved["payload"])["finding"])
    assert finding["value"] == "no"
    before, _ = _resolve(_acts(drop=PROOF_DROP, answers={ELECTION: "yes"}))
    assert before["no-form-8815"]["resolution"]["level"] == "standing_default"
    acts = _acts(drop=PROOF_DROP, answers={ELECTION: "yes"})
    acts.append(saved)
    published, _ = _resolve([
        cast(dict[str, Any], act) for act in _renumber(cast(list[dict[str, object]], acts))
    ])
    assert published["no-form-8815"]["value"] == "no"
    assert published["no-form-8815"]["resolution"]["level"] == "shortcut"
    assert any(
        item.get("finding_id") == finding["id"]
        for item in published["no-form-8815"]["resolution"]["items"]
    )


@pytest.mark.live
def test_confirm_before_replacing_a_proving_answer(tmp_path: Path) -> None:
    log = ActLog(tmp_path / "workspace", tax_registry())
    fields = _slice()
    adopted = AdoptedPackage(fields.package, fields.members, fields.schemas)
    ira = P + "schedule1-adjustments-scope.no-line20-ira-deduction"
    record_answers_durably(
        log, adopted, answers=[Answer(ira, {"tax-year": "2025"}, "yes")],
        submission_id="demo.save.ss.ira", actor=USER, at="2026-10-03T11:00:00Z",
        expected_revision=0,
    )
    with pytest.raises(SupersessionRequired) as exc:
        record_answers_durably(
            log, adopted,
            answers=[Answer(_fact("no-traditional-ira-deduction"), {"tax-year": "2025"}, "no")],
            submission_id="demo.save.ss.ira-conflict", actor=USER, at="2026-10-03T11:00:00Z",
            expected_revision=log.read().revision,
        )
    [prior] = exc.value.preview["supersede"]
    assert prior["fact_type"]["id"] == ira


@pytest.mark.parametrize(
    ("token", "slug", "value"),
    [
        ("no-form-2555", "sli-scope.no-form-2555", "no"),
        ("no-form-4563", "sli-scope.no-form-4563", "no"),
        ("no-puerto-rico-or-samoa-income", "sli-scope.no-puerto-rico-or-samoa-income", "no"),
        ("no-traditional-ira-deduction", "schedule1-adjustments-scope.no-line20-ira-deduction", "no"),
        ("no-form-2555", "odc.no-form-2555", "no"),
        ("no-form-2555", "ctc.sch8812.no-form-2555-line45-or-line50-amount", "no"),
        ("no-form-4563", "ctc.no-puerto-rico-or-4563-exclusion", "no"),
        ("no-puerto-rico-or-samoa-income", "ctc.no-puerto-rico-or-4563-exclusion", "no"),
        ("no-puerto-rico-or-samoa-income", "sli-scope.no-form-4563", "no"),
        ("no-puerto-rico-or-samoa-income", "ss-benefits-scope.no-form-4563", "no"),
    ],
)
def test_a_contrary_answer_elsewhere_withholds_the_default(token: str, slug: str, value: str) -> None:
    acts = _acts(drop=PROOF_DROP, proofs={slug: value})
    published, _ = _resolve(acts)
    assert token not in published
    result = run_slice(_slice(), tuple(acts), "demo.run.ss.contrary", subject_id=USER)
    row = next(
        d for d in result.forward.dispositions
        if d["artifact_id"] == P + "rule.ss-benefits-scope." + token + "-resolved"
    )
    assert row["disposition"] == "blocked"
    assert row["code"] == "DEPENDENCY_ABSENT"
    assert _fact(token) in row["missing"]


@pytest.mark.parametrize("default", ["off", "on"])
@pytest.mark.parametrize(
    ("token", "proof", "contrary"),
    [
        ("no-form-2555", "eic.no-unsupported-situations", "sli-scope.no-form-2555"),
        ("no-form-4563", "sli-scope.no-form-4563", "ctc.no-puerto-rico-or-4563-exclusion"),
    ],
)
def test_a_proof_still_settles_the_node_beside_a_contrary_answer(
    token: str, proof: str, contrary: str, default: str,
) -> None:
    published, _ = _resolve(_acts(
        default=default, drop=PROOF_DROP, proofs={proof: "yes", contrary: "no"},
    ))
    assert published[token]["value"] == "yes"
    assert published[token]["resolution"]["level"] == "granular"


@pytest.mark.live
def test_a_contrary_student_loan_answer_asks_the_social_security_question() -> None:
    model = _live_run(_acts(
        drop=PROOF_DROP, answers={ELECTION: "yes"},
        proofs={"sli-scope.no-form-2555": "no"},
    ), "demo.run.ss.contrary.2555", withhold_proofs=True)
    [line] = [s["resolved"] for s in model["sections"] if s["field"]["id"] == LINE_6B]
    assert line["disposition"] == "blocked"
    sentences = [reason["sentence"] for reason in line.get("reasons") or []]
    assert any("Form 2555" in sentence for sentence in sentences)
    assert line.get("questionRefs")
