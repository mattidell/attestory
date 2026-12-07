"""Track 3 deliverables 2/3/5 authoritative-surface goldens: line 16 with
qualified dividends and the capital-gain-distributions declaration
(ADR-0038), entering
exclusively through ``live_coordinate_run`` from an authoritative act log
(never a ``RunContext`` shortcut) - the charter's mandatory verification
shape, per the Track 0a/Track 2 review-chain discipline.

The package under test is the current core (v1). Each act list is
finished onto it by ``tests/helpers/current_core_upgrade.finish`` for tax
year 2025. The finish completes the return from the reference base return;
a declaration the scenario leaves out is withheld, so the base return never
supplies it.

Every fixture holds wages at 90000 and box1a (ordinary dividends) at 600.
box1b varies per class to select the qualified-positive vs. qualified-zero
path.

On the current core, whether Schedule D is required is the Exception 1
conclusion (``rule.schedule-d-required.conclusion``), not the taxpayer's
``schedule-d-required`` declaration, which line 16 no longer reads; and a
capital-gain-distributions "yes" routes line 16 to the Schedule D worksheet
instead of making it inapplicable. ``QualifiedDividendArithmetic`` checks the
worksheet amount against hand values from the 2025 Tax Table; the reference
outputs have no return with positive qualified dividends.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, cast

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.loader import DerivationSchemas
from packages.derivation.projection import compute_derivation_currency
from packages.kernel.currency import compute_currency
from packages.kernel.findings import project
from tests import core_v1
from tests.helpers.current_core_upgrade import finish

REPO = Path(__file__).resolve().parent.parent
USER = "demo.user.filer-1"
SCOPE = {"jurisdiction": "us", "year": "2025"}

LINE_16_RULE = "tax.us.2025.rule.form1040-line16"
CG_DIST_SYMBOL = "tax.us.2025.capital-gain-distributions"
SCHED_D_SYMBOL = "tax.us.2025.schedule-d-required"
CG_DIST_FACT_ID = f"{CG_DIST_SYMBOL}|tax-year=2025"
SCHED_D_FACT_ID = f"{SCHED_D_SYMBOL}|tax-year=2025"

SCHED_D_CONCLUSION_RULE = "tax.us.2025.rule.schedule-d-required.conclusion"
TOTAL_TAX = "tax.us.2025.tax.total-tax"


def _live_act(index: int, kind: str, payload: dict[str, object]) -> dict[str, object]:
    return {
        "schema": "act.v1",
        "act_id": f"demo.dsbs.t3.act.{index:03d}",
        "kind": kind,
        "actor": USER,
        "at": f"2026-07-20T00:00:{index:02d}Z",
        "committed_against": index,
        "payload": payload,
    }


def _attested_finding(finding_id: str, fact_id: str, value: object) -> dict[str, object]:
    return {"schema": "finding.v1", "id": finding_id, "fact_id": fact_id, "value": value, "basis": "attested", "evidence_ids": []}


def _dsbs_t3_acts(
    *,
    wages: float = 90000,
    box1a: float | None = 600,
    box1b: float | None = None,
    cg_dist: str | None = None,
    sched_d: str | None = None,
    cg_dist_successor: str | None = None,
) -> list[dict[str, object]]:
    """A synthetic live record, finished onto the current core.

    ``box1a``/``box1b`` are the single demo 1099-DIV statement's box
    amounts (``None`` means no member is recorded for that box).
    ``cg_dist``/``sched_d`` are the two declared-absence answers (``None``
    means that declaration is never asserted - the absence golden).
    ``cg_dist_successor``, when given, corrects the capital-gain-
    distributions declaration to a new value after the base facts (the
    supersession golden).
    """
    acts: list[dict[str, object]] = []

    def add(kind: str, payload: dict[str, object]) -> None:
        acts.append(_live_act(len(acts), kind, payload))

    for name in (
        "w2.bundle.json",
        "f1099int.bundle.json",
        "interest_composition.bundle.json",
        "core_calculations.bundle.json",
        "f1099div.bundle.json",
        "qdcg.bundle.json",
    ):
        add("bundle-adoption", {"bundle": core_v1.load_content(name)})

    add("entity-introduced", {"entity": {"schema": "entity.v1", "id": "demo.dsbs.t3.employer", "kind": "tax.us.employer", "label": "Synthetic employer"}})
    add("entity-introduced", {"entity": {"schema": "entity.v1", "id": "demo.dsbs.t3.w2", "kind": "tax.us.w2-slip", "label": "Synthetic W-2 slip"}})
    add("entity-introduced", {"entity": {"schema": "entity.v1", "id": "demo.dsbs.t3.payer", "kind": "tax.us.dividend-payer", "label": "Synthetic dividend payer"}})
    add("entity-introduced", {"entity": {"schema": "entity.v1", "id": "demo.dsbs.t3.stmt", "kind": "tax.us.1099div-statement", "label": "Synthetic 1099-DIV statement"}})

    scope = {"tax-year": "2025", "subject": "demo.primary"}
    families = (
        ("tax.us.2025.w2", "v2", "demo.dsbs.t3.w2.h0"),
        ("tax.us.2025.f1099int.b1", "v1", "demo.dsbs.t3.int-b1.h0"),
        ("tax.us.2025.f1099int.b3", "v1", "demo.dsbs.t3.int-b3.h0"),
        ("tax.us.2025.f1099oid.b1", "v1", "demo.dsbs.t3.oid-b1.h0"),
        ("tax.us.2025.non-form-interest", "v1", "demo.dsbs.t3.nonform.h0"),
        ("tax.us.2025.f1099div.1a", "v1", "demo.dsbs.t3.div1a.h0"),
        ("tax.us.2025.f1099div.1b", "v1", "demo.dsbs.t3.div1b.h0"),
    )
    for family_id, version, horizon_id in families:
        add("horizon-genesis", {"family": {"id": family_id, "version": version}, "scope": scope, "horizon_id": horizon_id})

    w2_horizon = "demo.dsbs.t3.w2.h0"
    if wages:
        add("member-transition", {
            "family": {"id": "tax.us.2025.w2", "version": "v2"},
            "scope": scope,
            "member": {"action": "assert", "finding": {
                "schema": "finding.v1", "id": "demo.dsbs.t3.finding.wages",
                "fact_id": "tax.us.2025.w2.box1-wages|employer=demo.dsbs.t3.employer,w2-slip=demo.dsbs.t3.w2,tax-year=2025",
                "value": wages, "basis": "attested", "evidence_ids": [],
            }},
            "successor": {"id": "demo.dsbs.t3.w2.h1", "predecessor": w2_horizon},
        })
        w2_horizon = "demo.dsbs.t3.w2.h1"

    def _dividend_member(fact_type: str, family_id: str, family_version: str, predecessor: str, successor: str, value: float, finding_id: str) -> None:
        add("member-transition", {
            "family": {"id": family_id, "version": family_version},
            "scope": scope,
            "member": {"action": "assert", "finding": {
                "schema": "finding.v1", "id": finding_id,
                "fact_id": f"{fact_type}|payer=demo.dsbs.t3.payer,statement=demo.dsbs.t3.stmt,tax-year=2025",
                "value": value, "basis": "attested", "evidence_ids": [],
            }},
            "successor": {"id": successor, "predecessor": predecessor},
        })

    div1a_horizon = "demo.dsbs.t3.div1a.h0"
    if box1a is not None:
        _dividend_member(
            "tax.us.2025.f1099div.box1a-ordinary", "tax.us.2025.f1099div.1a", "v1",
            div1a_horizon, "demo.dsbs.t3.div1a.h1", box1a, "demo.dsbs.t3.finding.box1a",
        )
        div1a_horizon = "demo.dsbs.t3.div1a.h1"
    div1b_horizon = "demo.dsbs.t3.div1b.h0"
    if box1b is not None:
        _dividend_member(
            "tax.us.2025.f1099div.box1b-qualified", "tax.us.2025.f1099div.1b", "v1",
            div1b_horizon, "demo.dsbs.t3.div1b.h1", box1b, "demo.dsbs.t3.finding.box1b",
        )
        div1b_horizon = "demo.dsbs.t3.div1b.h1"

    add("assertion", {"finding": _attested_finding("demo.dsbs.t3.finding.rounding", "rounding.convention|tax-year=2025", "half_up")})
    add("assertion", {"finding": _attested_finding("demo.dsbs.t3.finding.status", "tax.us.2025.filing-status|tax-year=2025", "single")})

    if cg_dist is not None:
        add("assertion", {"finding": _attested_finding("demo.dsbs.t3.finding.cg-dist", CG_DIST_FACT_ID, cg_dist)})
    if sched_d is not None:
        add("assertion", {"finding": _attested_finding("demo.dsbs.t3.finding.sched-d", SCHED_D_FACT_ID, sched_d)})
    if cg_dist_successor is not None:
        add("assertion", {"finding": _attested_finding("demo.dsbs.t3.finding.cg-dist.successor", CG_DIST_FACT_ID, cg_dist_successor)})

    closures = [
        ("demo.dsbs.t3.closure.w2", "tax.us.2025.w2.source-closure", w2_horizon),
        ("demo.dsbs.t3.closure.int-b1", "tax.us.2025.f1099int.b1.source-closure", "demo.dsbs.t3.int-b1.h0"),
        ("demo.dsbs.t3.closure.int-b3", "tax.us.2025.f1099int.b3.source-closure", "demo.dsbs.t3.int-b3.h0"),
        ("demo.dsbs.t3.closure.oid-b1", "tax.us.2025.f1099oid.b1.source-closure", "demo.dsbs.t3.oid-b1.h0"),
        ("demo.dsbs.t3.closure.nonform", "tax.us.2025.non-form-interest.source-closure", "demo.dsbs.t3.nonform.h0"),
        ("demo.dsbs.t3.closure.div1a", "tax.us.2025.f1099div.1a.source-closure", div1a_horizon),
        ("demo.dsbs.t3.closure.div1b", "tax.us.2025.f1099div.1b.source-closure", div1b_horizon),
    ]
    for finding_id, fact_type, horizon_id in closures:
        add("assertion", {"finding": _attested_finding(finding_id, f"{fact_type}|family-horizon={horizon_id},tax-year=2025", True)})

    withhold = tuple(
        symbol for symbol, value in ((CG_DIST_SYMBOL, cg_dist), (SCHED_D_SYMBOL, sched_d)) if value is None
    )
    finished = finish(acts, note="demo.dsbs.t3", withhold=withhold, actor=USER)
    for symbol in withhold:
        assert not any(
            str(act["payload"].get("finding", {}).get("fact_id", "")).startswith(symbol + "|")
            for act in finished
        ), symbol
    return finished


def _run(acts: list[dict[str, object]], run_id: str, root: Path) -> dict[str, Any]:
    result = live_coordinate_run(
        WorkspaceCapability(root / "L"), repo_root=REPO, authoritative_acts=acts,
        workspace_revision=len(acts), run_scope=SCOPE, scope_user=USER,
        request={"schema": "run-request.v1"}, run_id=run_id, governance_pins=[],
        surface=core_v1.SURFACE, output_name="out.json",
    )
    assert result.refusal is None, result.refusal
    assert result.output_path is not None
    return cast(dict[str, Any], json.loads(result.output_path.read_text()))


def _run_tmp(acts: list[dict[str, object]], run_id: str) -> dict[str, Any]:
    with TemporaryDirectory() as tmp:
        return _run(acts, run_id, Path(tmp))


def _line16_value(acts: list[dict[str, object]], run_id: str) -> int:
    """The published line 16 tax (``tax.us.2025.tax.total-tax``) of one live run."""
    with TemporaryDirectory() as tmp:
        result = live_coordinate_run(
            WorkspaceCapability(Path(tmp) / "L"), repo_root=REPO, authoritative_acts=acts,
            workspace_revision=len(acts), run_scope=SCOPE, scope_user=USER,
            request={"schema": "run-request.v1"}, run_id=run_id, governance_pins=[],
            surface=core_v1.SURFACE, output_name="out.json",
        )
    assert result.refusal is None, result.refusal
    value, = (p.finding["value"] for p in result.publications or () if p.finding["symbol"] == TOTAL_TAX)
    return int(value)


def _by_artifact(report: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {row["artifact_id"]: row for row in report["dispositions"]}


class QualifiedPositiveDeclaredNo(unittest.TestCase):
    """Golden class 1: qualified-positive, capital-gain distributions "no" -
    line 16 publishes, pinning the declaration, the Schedule D conclusion
    and the qualified-dividends condition."""

    def test_line16_publishes_pinning_the_declaration_and_conclusion(self) -> None:
        report = _run_tmp(
            _dsbs_t3_acts(box1a=600, box1b=600, cg_dist="no", sched_d="no"),
            "demo.dsbs.t3.qpositive-both-no",
        )
        rows = _by_artifact(report)
        row = rows[LINE_16_RULE]
        self.assertEqual(row["disposition"], "published")
        pin_ids = {p["id"] for p in row["pins"]}
        self.assertIn("demo.dsbs.t3.finding.cg-dist", pin_ids)
        self.assertIn(rows[SCHED_D_CONCLUSION_RULE]["finding_id"], pin_ids)
        # The taxpayer schedule-d-required declaration is not read.
        self.assertNotIn("demo.dsbs.t3.finding.sched-d", pin_ids)
        # The qualified-dividends condition is line 3a's own derived
        # finding (Q), pinned as an ordinary input, never the raw box1b
        # source finding directly (line 3a already pins that).
        self.assertIn(rows["tax.us.2025.rule.form1040-line3a"]["finding_id"], pin_ids)

class QualifiedDividendArithmetic(unittest.TestCase):
    """The same taxable income with and without qualified dividends, from facts on record.

    Hand (2025, single): taxable income is 90,000 + 600 - 15,750 = 74,850.
    Without qualified dividends line 16 is the Tax Table amount for 74,850
    (row 74,850-74,900, midpoint 74,875): 1,192.50 + 4,386 + 22% of 26,400
    = 11,386.50, so 11,387. With 600 qualified, the worksheet taxes 74,250
    from the Tax Table (midpoint 74,275: 1,192.50 + 4,386 + 22% of 25,800
    = 11,254.50, so 11,255) and the 600 at 15% (90): 11,345.
    """

    def test_qualified_dividends_lower_line16_by_the_worksheet_amount(self) -> None:
        with_qualified = _line16_value(
            _dsbs_t3_acts(box1a=600, box1b=600, cg_dist="no", sched_d="no"), "demo.dsbs.t3.value-qualified")
        without_qualified = _line16_value(
            _dsbs_t3_acts(box1a=600, box1b=0, cg_dist=None, sched_d=None), "demo.dsbs.t3.value-ordinary")
        self.assertEqual(without_qualified, 11387)
        self.assertEqual(with_qualified, 11345)


class QualifiedZeroReduction(unittest.TestCase):
    """Golden class 2: ordinary-bracket result unchanged, neither
    declaration read, named, or pinned."""

    def test_ordinary_bracket_result_unchanged_and_declarations_untouched(self) -> None:
        report = _run_tmp(
            _dsbs_t3_acts(box1a=600, box1b=0, cg_dist=None, sched_d=None),
            "demo.dsbs.t3.qzero",
        )
        row = _by_artifact(report)[LINE_16_RULE]
        self.assertEqual(row["disposition"], "published")
        pin_ids = {p["id"] for p in row["pins"]}
        self.assertNotIn(CG_DIST_SYMBOL, pin_ids)
        self.assertNotIn(SCHED_D_SYMBOL, pin_ids)
        self.assertNotIn("demo.dsbs.t3.finding.cg-dist", pin_ids)
        self.assertNotIn("demo.dsbs.t3.finding.sched-d", pin_ids)


class QualifiedPositiveBothAbsent(unittest.TestCase):
    """Golden class 3: qualified-positive, both declarations absent - the
    walk names the capital-gain-distributions declaration alone; the
    schedule-d-required declaration is not one line 16 waits for."""

    def test_walk_names_the_missing_capital_gain_declaration_only(self) -> None:
        report = _run_tmp(
            _dsbs_t3_acts(box1a=600, box1b=600, cg_dist=None, sched_d=None),
            "demo.dsbs.t3.qpositive-both-absent",
        )
        row = _by_artifact(report)[LINE_16_RULE]
        self.assertEqual(row["disposition"], "blocked")
        self.assertEqual(row["code"], "DEPENDENCY_ABSENT")
        self.assertEqual(row["missing"], [CG_DIST_SYMBOL])


class QualifiedPositiveExactlyOneAbsent(unittest.TestCase):
    """Golden class 4: qualified-positive, the capital-gain-distributions
    declaration absent - the walk names it only."""

    def test_only_capital_gain_distributions_absent(self) -> None:
        report = _run_tmp(
            _dsbs_t3_acts(box1a=600, box1b=600, cg_dist=None, sched_d="no"),
            "demo.dsbs.t3.qpositive-cg-absent",
        )
        row = _by_artifact(report)[LINE_16_RULE]
        self.assertEqual(row["disposition"], "blocked")
        self.assertEqual(row["missing"], [CG_DIST_SYMBOL])


class PresentYesOutcomes(unittest.TestCase):
    """Golden class 5: capital-gain distributions "yes" never publishes the
    qualified-dividends-only result. Line 16 takes the Schedule D route and
    waits for its boundary answers, pinning the declaration."""

    def test_capital_gain_distributions_yes(self) -> None:
        report = _run_tmp(
            _dsbs_t3_acts(box1a=600, box1b=600, cg_dist="yes", sched_d="no"),
            "demo.dsbs.t3.cg-yes",
        )
        row = _by_artifact(report)[LINE_16_RULE]
        self.assertEqual(row["disposition"], "blocked")
        self.assertEqual(row["code"], "DEPENDENCY_ABSENT")
        self.assertTrue(row["missing"])
        self.assertTrue(all(
            name.startswith(("tax.us.2025.schedule-d-boundary.", "tax.us.2025.f1099b.", "tax.us.2025.f8949."))
            for name in row["missing"]
        ), row["missing"])
        self.assertIn("demo.dsbs.t3.finding.cg-dist", {p["id"] for p in row["pins"]})

class DeclarationSupersessionDisplacement(unittest.TestCase):
    """Golden class 6: a published line-16 result is displaced to
    non-current when a pinned declaration is superseded - the existing
    two-edge model, no third edge kind."""

    def test_superseding_a_pinned_declaration_displaces_the_published_result(self) -> None:
        base_acts = _dsbs_t3_acts(box1a=600, box1b=600, cg_dist="no", sched_d="no")
        original_report = _run_tmp(base_acts, "demo.dsbs.t3.displacement-original")
        original_row = _by_artifact(original_report)[LINE_16_RULE]
        self.assertEqual(original_row["disposition"], "published")
        original_cg_finding_id = "demo.dsbs.t3.finding.cg-dist"
        original_pin_ids = {p["id"] for p in original_row["pins"]}
        self.assertIn(original_cg_finding_id, original_pin_ids)

        superseded_acts = _dsbs_t3_acts(
            box1a=600, box1b=600, cg_dist="no", sched_d="no", cg_dist_successor="yes",
        )
        superseded_report = _run_tmp(superseded_acts, "demo.dsbs.t3.displacement-superseded")
        superseded_row = _by_artifact(superseded_report)[LINE_16_RULE]
        # A current "yes" declaration takes the Schedule D route - the
        # successor run itself no longer publishes line 16.
        self.assertEqual(superseded_row["disposition"], "blocked")

        # The original published result's declaration pin is displaced
        # through the existing kernel/derivation two-edge currency model -
        # no new machinery, the same check ADR-0037's own coordinator
        # goldens establish (tests/derivation/test_conditional_multi_
        # dependency.py, ConditionalDependencyLiveCoordinator).
        schemas = DerivationSchemas()
        kernel_currency = compute_currency(project(tuple(dict(a) for a in superseded_acts), schemas.registry))
        self.assertIn(original_cg_finding_id, kernel_currency.displaced_finding_ids)
        derived = {original_row["finding_id"]: {"id": original_row["finding_id"], "pins": original_row["pins"]}}
        view = compute_derivation_currency(kernel_currency, derived)
        self.assertIn(original_row["finding_id"], view.displaced_derived_ids)


class NoReachAroundStructural(unittest.TestCase):
    """Deliverable 5: the worksheet's declared bindings do not and cannot
    include box 2a, its signal, or any recorded-non-composable content -
    the line-16 successor's content names none of those symbols anywhere
    (Track 2 AttachmentCannotPropagateToALine precedent)."""

    def test_line16_content_names_no_box2a_signal_or_recorded_non_composable_symbol(self) -> None:
        text = core_v1.content_path("rule.form1040-line16.json").read_text()
        universe = core_v1.load_content("dividend-universe.json")
        # Box numbers ("2a", "3", "5", "7", "12") are not checked as bare
        # substrings - they are common short tokens (version numbers, scope
        # years) that would produce false positives unrelated to this
        # guarantee. The two symbols that actually name "box 2a, its
        # signal, or recorded-non-composable content" per ADR-0035 decision
        # 3 are the return-level signal name and the single fact type that
        # carries every excluded box's value - both checked precisely.
        forbidden = {
            universe["capital_gain_signal"]["signal"],
            universe["recorded_boxes_fact_type"]["id"],
        }
        for symbol in forbidden:
            with self.subTest(symbol=symbol):
                self.assertNotIn(symbol, text)


if __name__ == "__main__":
    unittest.main()
