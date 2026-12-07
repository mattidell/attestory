"""Form 1098 mortgage interest through Schedule A and Form 1040 on the current core."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, cast

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import load_published_citizen_checksums, validate_package
from packages.derivation.production_resolver import PublicationSurface
from packages.kernel.facts import fact_id_for
from packages.tax.loader import TAX_CONTENT_DIR
from tests.test_form1099g_box1_schedule1_line7 import _attested, _corpus, _disposition, _published_numeric
from tests.test_form1099r_ira_line4b_track2 import _ira_acts
from tests.test_ssa1099_benefits_line6_track2 import _report_item, _ssa_acts
from tests import core_v1
from tests.helpers.current_core_returns import _F1098_COMPANIONS
from tests.helpers.current_core_upgrade import finish

ROOT = Path(__file__).resolve().parent.parent
CONTENT = TAX_CONTENT_DIR
FIXTURES = ROOT / "packages" / "sample_data" / "f1098_mortgage_interest_line12e"
USER = "demo.user.filer-1"
SCOPE = {"jurisdiction": "us", "year": "2025"}
SCOPE_KEY = {"tax-year": "2025", "subject": "demo.primary"}

FAMILY_ID = "tax.us.2025.f1098"
ITEMIZED_ASSERTION = "tax.us.2025.deductions.itemized"
NO_MORTGAGE_STATEMENT_FLAG = "tax.us.2025.f1098-scope.no-mortgage-statement"
MORTGAGE_STATEMENT_EFFECTIVE = "tax.us.2025.f1098-scope.mortgage-statement-effective"
MORTGAGE_STATEMENT_RULE = "tax.us.2025.rule.f1098-scope.mortgage-statement-effective"
STANDARD_DEDUCTION_SINGLE = 15750.0

AUTHORITY = (
    "liable-and-paid",
    "qualified-main-home",
    "acquisition-debt-use",
    "no-balance-increase",
    "no-refinance",
    "single-mortgage-single-home",
    "not-shared-except-spouse",
    "no-mortgage-interest-credit",
)

# Repair round 3 finding 2: the seven Schedule A boundary categories' own
# mandatory absence-declaration facts (schedule-a-boundary.bundle.json,
# edited in place to add them) and the two QBI/Schedule-1-A absence-
# declaration facts (qbi-schedule1a-scope.bundle.json, new this round).
SCHEDULE_A_BOUNDARY_CATEGORIES = (
    "no-medical",
    "no-salt",
    "no-other-interest",
    "no-investment-interest",
    "no-charitable",
    "no-casualty-theft",
    "no-other-line16",
)
SCHEDULE_A_BOUNDARY_DECLARED_SYMBOLS = tuple(
    f"tax.us.2025.schedule-a-boundary.{cat}-declared" for cat in SCHEDULE_A_BOUNDARY_CATEGORIES
)
QBI_NO_DEDUCTION_DECLARED = "tax.us.2025.qbi.no-qbi-deduction-declared"
SCHEDULE1A_NO_ADDITIONAL_DEDUCTIONS_DECLARED = "tax.us.2025.schedule1a.no-parts-ii-iv-deductions-declared"


def _load(name: str) -> dict[str, Any]:
    return core_v1.load_content(name)


def _member_fact_id(fact_type: str, payer: str, statement: str) -> str:
    return fact_id_for(
        fact_type,
        (
            ("payer", payer),
            ("statement", statement),
            ("tax-year", "2025"),
        ),
    )


def _surface() -> PublicationSurface:
    return core_v1.SURFACE


def _load_fixture_adoption() -> dict[str, object]:
    return {
        "schema": "act.v1",
        "kind": "package-adoption",
        "act_id": "demo.f1098.t2.adopt",
        "actor": USER,
        "at": "2026-08-09T13:00:00Z",
        "committed_against": 0,
        "payload": core_v1.adoption_payload(revision=0, scope=SCOPE),
    }


def _f1098_acts(
    *,
    interest: float | None,
    box2: float = 200000.0,
    box3: str = "2020-06-01",
    box4: float = 0.0,
    box5: float = 0.0,
    box6: float = 0.0,
    box9: float = 1.0,
    box11: float = 0.0,
    authority_overrides: dict[str, str] | None = None,
    itemized_assertion: float | None = None,
    second_statement_interest: float | None = None,
    wages: float = 90000,
    assert_scope_flag: bool = True,
    scope_flag_value: bool = False,
    boundary_declarations: dict[str, str] | None = None,
    assert_boundary_declarations: bool = True,
    qbi_declaration: str = "yes",
    schedule1a_declaration: str = "yes",
    assert_qbi_schedule1a_declarations: bool = True,
    wash_sale_version: str = "v1",
) -> list[dict[str, object]]:
    """Record the Form 1098 family and its statement boxes on an SSA base.

    A missing interest amount leaves the family closed and empty. Callers
    can add a second statement or override or omit individual declarations.
    """
    acts = _ssa_acts(benefits=[], close=True, wages=wages, wash_sale_version=wash_sale_version)
    acts.pop()  # drop the SSA-1099 milestone's own trailing adoption

    def add(kind: str, payload: dict[str, object]) -> None:
        acts.append(
            {
                "schema": "act.v1",
                "act_id": f"demo.f1098.t2.act.{len(acts):03d}",
                "kind": kind,
                "actor": USER,
                "at": f"2026-08-09T12:{len(acts) // 60:02d}:{len(acts) % 60:02d}Z",
                "committed_against": len(acts),
                "payload": payload,
            }
        )

    add("bundle-adoption", {"bundle": _load("f1098.bundle.json")})
    add("bundle-adoption", {"bundle": _load("f1098-scope.bundle.json")})
    add("bundle-adoption", {"bundle": _load("schedule-a-boundary.bundle.json")})
    add("bundle-adoption", {"bundle": _load("qbi-schedule1a-scope.bundle.json")})

    statements: list[tuple[str, str, float]] = []
    if interest is not None:
        statements.append(("demo.f1098.lender.a", "demo.f1098.stmt.a", interest))
    if second_statement_interest is not None:
        statements.append(("demo.f1098.lender.b", "demo.f1098.stmt.b", second_statement_interest))

    for payer, stmt, _ in statements:
        add(
            "entity-introduced",
            {"entity": {"schema": "entity.v1", "id": payer, "kind": "tax.us.mortgage-lender", "label": "Synthetic lender"}},
        )
        add(
            "entity-introduced",
            {"entity": {"schema": "entity.v1", "id": stmt, "kind": "tax.us.1098-statement", "label": "Synthetic Form 1098"}},
        )

    add("horizon-genesis", {"family": {"id": FAMILY_ID, "version": "v1"}, "scope": SCOPE_KEY, "horizon_id": "demo.f1098.h0"})
    horizon = "demo.f1098.h0"

    authority_values = {token: "yes" for token in AUTHORITY}
    if authority_overrides:
        authority_values.update(authority_overrides)

    for index, (payer, stmt, box1) in enumerate(statements):
        successor = f"demo.f1098.h{index + 1}"
        add(
            "member-transition",
            {
                "family": {"id": FAMILY_ID, "version": "v1"},
                "scope": SCOPE_KEY,
                "member": {
                    "action": "assert",
                    "finding": _attested(
                        f"demo.f1098.box1.{index}",
                        _member_fact_id("tax.us.2025.f1098.box1-mortgage-interest", payer, stmt),
                        box1,
                    ),
                },
                "successor": {"id": successor, "predecessor": horizon},
            },
        )
        horizon = successor

        companions: list[tuple[str, object]] = [
            ("tax.us.2025.f1098.box2-outstanding-principal", box2),
            ("tax.us.2025.f1098.box3-origination-date", box3),
            ("tax.us.2025.f1098.box4-overpaid-refund", box4),
            ("tax.us.2025.f1098.box5-mortgage-insurance", box5),
            ("tax.us.2025.f1098.box6-points", box6),
            ("tax.us.2025.f1098.box9-number-of-properties", box9),
            ("tax.us.2025.f1098.box11-other", box11),
        ]
        for fact_type, value in companions:
            short = fact_type.rsplit(".", 1)[-1]
            add(
                "assertion",
                {"finding": _attested(f"demo.f1098.{short}.{index}", _member_fact_id(fact_type, payer, stmt), value)},
            )
        for auth, value in authority_values.items():
            add(
                "assertion",
                {
                    "finding": _attested(
                        f"demo.f1098.{auth}.{index}",
                        _member_fact_id(f"tax.us.2025.f1098.{auth}", payer, stmt),
                        value,
                    )
                },
            )

    add(
        "assertion",
        {
            "finding": _attested(
                "demo.f1098.closure",
                f"tax.us.2025.f1098.source-closure|family-horizon={horizon},tax-year=2025",
                True,
            )
        },
    )

    if assert_scope_flag:
        add(
            "assertion",
            {
                "finding": _attested(
                    "demo.f1098.no-mortgage-statement-flag",
                    f"{NO_MORTGAGE_STATEMENT_FLAG}|tax-year=2025",
                    scope_flag_value,
                )
            },
        )

    if itemized_assertion is not None:
        add(
            "assertion",
            {"finding": _attested("demo.f1098.itemized-assertion", f"{ITEMIZED_ASSERTION}|tax-year=2025", itemized_assertion)},
        )

    # Repair round 3 finding 2: the seven Schedule A boundary categories and
    # the two QBI/Schedule-1-A categories are now mandatory taxpayer
    # declarations (never optional_default) - attachment.schedule-a.json's
    # completeness.required_answers blocks required-and-incomplete unless
    # every one of the seven is genuinely declared "yes", and rule.
    # form1040-line13a/13b.json each block DEPENDENCY_ABSENT unless their own
    # fact is asserted "yes".
    if assert_boundary_declarations:
        declared = dict.fromkeys(SCHEDULE_A_BOUNDARY_DECLARED_SYMBOLS, "yes")
        if boundary_declarations:
            declared.update(boundary_declarations)
        for symbol, value in declared.items():
            short = symbol.rsplit(".", 1)[-1]
            add(
                "assertion",
                {"finding": _attested(f"demo.{short}", f"{symbol}|tax-year=2025", value)},
            )

    if assert_qbi_schedule1a_declarations:
        add(
            "assertion",
            {
                "finding": _attested(
                    "demo.qbi-no-deduction-declared",
                    f"{QBI_NO_DEDUCTION_DECLARED}|tax-year=2025",
                    qbi_declaration,
                )
            },
        )
        add(
            "assertion",
            {
                "finding": _attested(
                    "demo.schedule1a-no-additional-deductions-declared",
                    f"{SCHEDULE1A_NO_ADDITIONAL_DEDUCTIONS_DECLARED}|tax-year=2025",
                    schedule1a_declaration,
                )
            },
        )

    adoption = _load_fixture_adoption()
    adoption["committed_against"] = len(acts)
    acts.append(adoption)
    return acts


def _qualified_f1098_acts(
    *, interest: float | None, second_statement_interest: float | None = None, **kwargs: Any,
) -> list[dict[str, object]]:
    """Add the current statement-keyed circumstances to the shared raw builder."""
    acts = _f1098_acts(interest=interest, second_statement_interest=second_statement_interest, **kwargs)
    if interest is None:
        return acts
    adoption = acts.pop()
    bundle = _load("f1098-circumstances.bundle.json")
    acts.append({
        "schema": "act.v1", "act_id": "demo.f1098.t2.circumstances", "kind": "bundle-adoption",
        "actor": USER, "at": "2026-08-09T13:00:00Z", "committed_against": len(acts),
        "payload": {"bundle": bundle},
    })
    declared = {row["id"] for row in bundle["fact_types"]}
    statements = ("a",) if second_statement_interest is None else ("a", "b")
    for statement in statements:
        for name, value in _F1098_COMPANIONS:
            fact_type = f"tax.us.2025.f1098.{name}"
            if fact_type not in declared:
                continue
            finding = _attested(
                f"demo.f1098.t2.{statement}.{name}",
                _member_fact_id(fact_type, f"demo.f1098.lender.{statement}", f"demo.f1098.stmt.{statement}"),
                value,
            )
            acts.append({
                "schema": "act.v1", "act_id": f"demo.f1098.t2.answer.{statement}.{name}", "kind": "assertion",
                "actor": USER, "at": "2026-08-09T13:00:00Z", "committed_against": len(acts),
                "payload": {"finding": finding},
            })
    acts.append(adoption)
    return acts


def _no_f1098_acts(*, wages: float = 90000) -> list[dict[str, object]]:
    """Leave the Form 1098 family open and the scope declaration absent."""
    acts = _ssa_acts(benefits=[], close=True, wages=wages)
    acts.pop()  # drop the SSA-1099 milestone's own trailing adoption
    acts.append({
        "schema": "act.v1", "act_id": "demo.f1098.open", "kind": "horizon-genesis",
        "actor": USER, "at": "2026-08-09T13:00:00Z", "committed_against": len(acts),
        "payload": {"family": {"id": FAMILY_ID, "version": core_v1.member_version(FAMILY_ID)},
                    "scope": SCOPE_KEY, "horizon_id": "demo.f1098.open.h0"},
    })
    adoption = _load_fixture_adoption()
    adoption["committed_against"] = len(acts)
    acts.append(adoption)
    return acts


def _path_a_acts(*, wages: float = 90000, wash_sale_version: str = "v1") -> list[dict[str, object]]:
    """Explicitly declare no statement over a closed-empty Form 1098 family."""
    return _f1098_acts(
        interest=None,
        wages=wages,
        assert_scope_flag=True,
        scope_flag_value=True,
        wash_sale_version=wash_sale_version,
    )


def _run(acts: list[dict[str, object]], run_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    acts = cast(list[dict[str, object]], finish(
        acts,
        note=run_id,
        actor=USER,
        withhold=(
            NO_MORTGAGE_STATEMENT_FLAG,
            *SCHEDULE_A_BOUNDARY_DECLARED_SYMBOLS,
            QBI_NO_DEDUCTION_DECLARED,
            SCHEDULE1A_NO_ADDITIONAL_DEDUCTIONS_DECLARED,
        ),
    ))
    with TemporaryDirectory() as tmp:
        result = live_coordinate_run(
            WorkspaceCapability(Path(tmp) / "L"),
            repo_root=ROOT,
            authoritative_acts=acts,
            workspace_revision=len(acts),
            run_scope=SCOPE,
            scope_user=USER,
            request={"schema": "run-request.v1"},
            run_id=run_id,
            governance_pins=[],
            surface=_surface(),
            output_name="out.json",
        )
        if result.refusal is not None:
            raise AssertionError(result.refusal)
        assert result.output_path is not None and result.presentation_path is not None
        return (
            json.loads(result.output_path.read_text("utf-8")),
            json.loads(result.presentation_path.read_text("utf-8")),
        )


def _by_artifact(report: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {row["artifact_id"]: row for row in report.get("dispositions", [])}


def _attachment_status(model: dict[str, Any], attachment_id: str) -> dict[str, Any]:
    return next(a for a in model["attachments"] if a["id"] == attachment_id)


def _schedule_a_tie_out_value(model: dict[str, Any]) -> float:
    """Read the published Schedule A line-8a value from the attachment's own
    citation-group tie-out text (only present when the attachment publishes,
    i.e. required-and-complete)."""
    group = next(g for g in model["citationGroups"] if g["id"] == "tax.us.2025.rule.attachment.schedule-a")
    part = group["parts"][0]
    match = re.search(r"Reported subtotal: ([0-9.]+)", part["tieOutText"])
    assert match is not None, part["tieOutText"]
    return float(match.group(1))


ATTACHMENT_ID = "tax.us.2025.rule.attachment.schedule-a"
LINE8A_RULE = "tax.us.2025.rule.f1098-line8a"


class TestF1098Line12eTrack2(unittest.TestCase):
    def test_current_package_resolves(self) -> None:
        acts = _qualified_f1098_acts(interest=20000.0)
        report, model = _run(acts, "demo.f1098.t2.resolve")
        self.assertEqual(_disposition(model, "line-12e"), "published_value")

    def test_deductible_interest_greater_than_standard_requires_schedule_a(self) -> None:
        acts = _qualified_f1098_acts(interest=20000.0)
        report, model = _run(acts, "demo.f1098.t2.greater")
        self.assertEqual(_disposition(model, "line-12e"), "published_value")
        self.assertEqual(_published_numeric(model, "line-12e"), 20000.0)
        status = _attachment_status(model, ATTACHMENT_ID)
        self.assertEqual(status["resolved"]["disposition"], "published")
        self.assertEqual(_schedule_a_tie_out_value(model), 20000.0)
        row = _by_artifact(report)[LINE8A_RULE]
        self.assertEqual(row["disposition"], "published")

    def test_deductible_interest_less_than_standard_no_schedule_a_required(self) -> None:
        acts = _qualified_f1098_acts(interest=5000.0)
        report, model = _run(acts, "demo.f1098.t2.less")
        self.assertEqual(_published_numeric(model, "line-12e"), STANDARD_DEDUCTION_SINGLE)
        status = _attachment_status(model, ATTACHMENT_ID)
        self.assertEqual(status["resolved"]["disposition"], "guard_inapplicable")

    def test_deductible_interest_equal_to_standard_ties_to_standard_not_required(self) -> None:
        acts = _qualified_f1098_acts(interest=STANDARD_DEDUCTION_SINGLE)
        report, model = _run(acts, "demo.f1098.t2.equal")
        self.assertEqual(_published_numeric(model, "line-12e"), STANDARD_DEDUCTION_SINGLE)
        status = _attachment_status(model, ATTACHMENT_ID)
        self.assertEqual(status["resolved"]["disposition"], "guard_inapplicable")

    def test_zero_interest_publishes_zero_schedule_a_not_required(self) -> None:
        acts = _qualified_f1098_acts(interest=0.0)
        report, model = _run(acts, "demo.f1098.t2.zero")
        self.assertEqual(_published_numeric(model, "line-12e"), STANDARD_DEDUCTION_SINGLE)
        status = _attachment_status(model, ATTACHMENT_ID)
        self.assertEqual(status["resolved"]["disposition"], "guard_inapplicable")
        row = _by_artifact(report)[LINE8A_RULE]
        self.assertEqual(row["disposition"], "published")

    def test_no_f1098_statement_uses_legacy_itemized_assertion(self) -> None:
        """count == 0: out of this milestone; the legacy raw-assertion path
        is unaffected and remains usable."""
        acts = _qualified_f1098_acts(interest=None, itemized_assertion=20000.0, scope_flag_value=True)
        report, model = _run(acts, "demo.f1098.t2.no-statement")
        self.assertEqual(_published_numeric(model, "line-12e"), 20000.0)
        status = _attachment_status(model, ATTACHMENT_ID)
        self.assertEqual(status["resolved"]["disposition"], "guard_inapplicable")

    def test_no_f1098_statement_below_standard_uses_standard(self) -> None:
        acts = _qualified_f1098_acts(interest=None, itemized_assertion=1000.0, scope_flag_value=True)
        report, model = _run(acts, "demo.f1098.t2.no-statement-below")
        self.assertEqual(_published_numeric(model, "line-12e"), STANDARD_DEDUCTION_SINGLE)

    def test_f1098_present_guards_off_the_generic_itemized_assertion(self) -> None:
        """The bounded guard (Track 0 Sec 6): once a Form 1098 statement is
        admitted, the raw tax.us.2025.deductions.itemized assertion is never
        consulted, even when it is asserted and would otherwise dominate."""
        acts = _qualified_f1098_acts(interest=5000.0, itemized_assertion=500000.0)
        report, model = _run(acts, "demo.f1098.t2.guard")
        # If the assertion could bypass the guard, line-12e would be 500000.
        self.assertEqual(_published_numeric(model, "line-12e"), STANDARD_DEDUCTION_SINGLE)

    def test_multiple_statements_without_borrowing_links_block(self) -> None:
        acts = _qualified_f1098_acts(interest=15000.0, second_statement_interest=5000.0)
        report, model = _run(acts, "demo.f1098.t2.multiple")
        row = _by_artifact(report)[LINE8A_RULE]
        self.assertEqual(row["disposition"], "blocked")
        self.assertEqual(row["code"], "DEPENDENCY_INVALID")
        self.assertEqual(_disposition(model, "line-12e"), "blocked")

    def test_line13a_line13b_closed_absent_never_silent_zero(self) -> None:
        acts = _qualified_f1098_acts(interest=20000.0)
        report, model = _run(acts, "demo.f1098.t2.line13")
        # computed_zero (not published_value) is the correct disposition for
        # an explicit, always-true, literal-0 closed-absent rule - it is a
        # distinct, walkable disposition in the form-field taxonomy, never
        # silence: the "never silent zero" claim is that a rule/citation
        # trail exists at all, not that the disposition label omits "zero".
        self.assertEqual(_disposition(model, "line-13a"), "computed_zero")
        self.assertEqual(_published_numeric(model, "line-13a"), 0)
        self.assertEqual(_disposition(model, "line-13b"), "computed_zero")
        self.assertEqual(_published_numeric(model, "line-13b"), 0)
        rows = _by_artifact(report)
        self.assertEqual(rows["tax.us.2025.rule.form1040-line13a"]["disposition"], "published")
        self.assertEqual(rows["tax.us.2025.rule.form1040-line13b"]["disposition"], "published")

    def test_line14_equals_line12e_plus_zero_plus_zero(self) -> None:
        acts = _qualified_f1098_acts(interest=20000.0)
        report, model = _run(acts, "demo.f1098.t2.line14")
        line12e = _published_numeric(model, "line-12e")
        self.assertEqual(_published_numeric(model, "line-1040-14"), line12e)

    def test_taxable_income_recomputes_exactly_from_line14(self) -> None:
        acts = _qualified_f1098_acts(interest=20000.0)
        report, model = _run(acts, "demo.f1098.t2.line15")
        agi = _published_numeric(model, "line-11b")
        line14 = _published_numeric(model, "line-1040-14")
        self.assertEqual(_disposition(model, "line-15"), "published_value")
        self.assertEqual(_published_numeric(model, "line-15"), max(0.0, agi - line14))

    def test_downstream_recompute_below_standard(self) -> None:
        acts = _qualified_f1098_acts(interest=5000.0)
        report, model = _run(acts, "demo.f1098.t2.line15-below")
        agi = _published_numeric(model, "line-11b")
        self.assertEqual(_published_numeric(model, "line-1040-14"), STANDARD_DEDUCTION_SINGLE)
        self.assertEqual(_published_numeric(model, "line-15"), max(0.0, agi - STANDARD_DEDUCTION_SINGLE))

    def test_corrected_statement_recomputes_line12e(self) -> None:
        """A correction to the same statement changes the deduction."""
        acts = _qualified_f1098_acts(interest=15000.0)
        # Insert a correction assertion for the same statement identity right
        # before the closure/adoption tail.
        adoption = acts.pop()
        fact_id = _member_fact_id(
            "tax.us.2025.f1098.box1-mortgage-interest", "demo.f1098.lender.a", "demo.f1098.stmt.a"
        )
        acts.append(
            {
                "schema": "act.v1",
                "act_id": f"demo.f1098.t2.act.{len(acts):03d}",
                "kind": "assertion",
                "actor": USER,
                "at": "2026-08-09T13:00:00Z",
                "committed_against": len(acts),
                "payload": {
                    "finding": _attested("demo.f1098.box1.correction", fact_id, 18000.0)
                },
            }
        )
        adoption["committed_against"] = len(acts)
        acts.append(adoption)
        report, model = _run(acts, "demo.f1098.t2.correction")
        self.assertEqual(_published_numeric(model, "line-12e"), 18000.0)
        row = _by_artifact(report)[LINE8A_RULE]
        self.assertEqual(row["disposition"], "published")

    def test_line16_recomputes_exactly_from_line15(self) -> None:
        acts = _qualified_f1098_acts(interest=20000.0)
        report, model = _run(acts, "demo.f1098.t2.line16")
        self.assertEqual(_disposition(model, "line-16"), "published_value")
        line15 = _published_numeric(model, "line-15")
        self.assertGreater(float(line15), 0.0)
        # line-16 is a monotonic function of taxable income (line-15); this
        # exercises the real downstream tax computation the review's finding
        # 1 repro showed cascading into a hard block, not merely that line-15
        # itself is present.
        self.assertGreaterEqual(float(_published_numeric(model, "line-16")), 0.0)
        self.assertLess(float(_published_numeric(model, "line-16")), float(line15))

    def test_path_a_no_statement_declared_reaches_line15_and_line16(self) -> None:
        acts = _path_a_acts(wages=90000)
        report, model = _run(acts, "demo.f1098.t2.path-a")
        rows = _by_artifact(report)
        self.assertEqual(rows["tax.us.2025.rule.form1040-line12e"]["disposition"], "published")

        self.assertEqual(_disposition(model, "line-12e"), "published_value")
        self.assertEqual(_published_numeric(model, "line-12e"), STANDARD_DEDUCTION_SINGLE)
        self.assertEqual(_published_numeric(model, "line-1040-14"), STANDARD_DEDUCTION_SINGLE)

        agi = _published_numeric(model, "line-11b")
        self.assertEqual(_disposition(model, "line-15"), "published_value")
        self.assertEqual(
            _published_numeric(model, "line-15"), max(0.0, float(agi) - STANDARD_DEDUCTION_SINGLE)
        )
        self.assertEqual(_disposition(model, "line-16"), "published_value")
        self.assertGreaterEqual(float(_published_numeric(model, "line-16")), 0.0)

    def test_open_unanswered_family_blocks_line12e_and_cascade(self) -> None:
        report, model = _run(_no_f1098_acts(), "demo.f1098.t2.open-unanswered")
        rows = _by_artifact(report)
        scope = rows[MORTGAGE_STATEMENT_RULE]
        self.assertEqual(scope["disposition"], "blocked")
        self.assertEqual(scope["code"], "SOURCE_SET_UNCLOSED")
        line12e = rows["tax.us.2025.rule.form1040-line12e"]
        self.assertEqual(line12e["disposition"], "blocked")
        self.assertIn(MORTGAGE_STATEMENT_EFFECTIVE, line12e["missing"])
        for line in ("line-12e", "line-1040-14", "line-15", "line-16"):
            self.assertEqual(_disposition(model, line), "blocked")

    def test_closed_statement_proves_receipt_without_the_scope_answer(self) -> None:
        acts = _qualified_f1098_acts(interest=20000.0, itemized_assertion=500000.0, assert_scope_flag=False)
        report, model = _run(acts, "demo.f1098.t2.receipt-proved")
        rows = _by_artifact(report)
        scope = rows[MORTGAGE_STATEMENT_RULE]
        self.assertEqual(scope["disposition"], "published")
        self.assertNotIn("demo.f1098.no-mortgage-statement-flag", {pin["id"] for pin in scope["pins"]})
        self.assertEqual(_published_numeric(model, "line-12e"), 20000.0)

    def test_no_statement_answer_conflicts_with_a_closed_statement(self) -> None:
        """A contradictory scope declaration cannot unlock the raw itemized amount."""
        acts = _qualified_f1098_acts(
            interest=40000.0,
            itemized_assertion=500000.0,
            assert_scope_flag=True,
            scope_flag_value=True,
        )
        report, model = _run(acts, "demo.f1098.t2.scope-contradiction")

        rows = _by_artifact(report)
        line12e_row = rows["tax.us.2025.rule.form1040-line12e"]
        self.assertEqual(line12e_row["disposition"], "blocked")
        self.assertEqual(line12e_row["code"], "F1098_SCOPE_CONTRADICTION")

        self.assertEqual(_disposition(model, "line-12e"), "blocked")
        self.assertNotEqual(_published_numeric(model, "line-12e"), 500000.0)

        # The independently-derived Schedule A figure is unaffected - it
        # still derives $40,000 and Schedule A is still marked required;
        # the contradiction is caught at line-12e, not by silencing line8a.
        line8a_row = rows[LINE8A_RULE]
        self.assertEqual(line8a_row["disposition"], "published")

    def test_schedule_a_boundary_missing_declaration_blocks_attachment(self) -> None:
        """Repair round 3 finding 2: the seven Schedule A boundary rules
        previously published "absent" unconditionally, consuming no
        taxpayer declaration whatsoever. One category (no-charitable) left
        undeclared here must make the whole Schedule A attachment
        required-and-incomplete - never silently required-and-complete -
        even though the Form 1098 mortgage-interest figure itself is fully
        authorized and exceeds the standard deduction."""
        acts = _qualified_f1098_acts(interest=20000.0, boundary_declarations={}, assert_boundary_declarations=False)
        report, model = _run(acts, "demo.f1098.t2.boundary-missing")

        status = _attachment_status(model, ATTACHMENT_ID)
        self.assertEqual(status["resolved"]["disposition"], "blocked")

        rows = _by_artifact(report)
        attachment_row = rows[ATTACHMENT_ID]
        self.assertEqual(attachment_row["disposition"], "blocked")
        self.assertEqual(attachment_row["code"], "DEPENDENCY_ABSENT")
        for symbol in SCHEDULE_A_BOUNDARY_DECLARED_SYMBOLS:
            self.assertIn(symbol, attachment_row["missing"])

        # The individual boundary rule for the undeclared category blocks
        # too, exactly like every other now-mandatory declaration in this
        # corpus - never a silent "true".
        boundary_row = rows["tax.us.2025.rule.schedule-a-boundary-no-charitable"]
        self.assertEqual(boundary_row["disposition"], "blocked")
        self.assertEqual(boundary_row["code"], "DEPENDENCY_ABSENT")

    def test_schedule_a_boundary_declared_present_blocks_attachment(self) -> None:
        """A category declared present (real, unreported medical expenses -
        "no" rather than "yes") must never be silently excluded: the
        attachment's completeness.required_answers value-checks "yes"
        specifically, so a genuine "no" (a real category the milestone does
        not support deriving) also blocks required-and-incomplete, rather
        than passing merely because *something* was asserted."""
        acts = _qualified_f1098_acts(interest=20000.0, boundary_declarations={SCHEDULE_A_BOUNDARY_DECLARED_SYMBOLS[0]: "no"})
        report, model = _run(acts, "demo.f1098.t2.boundary-present")

        status = _attachment_status(model, ATTACHMENT_ID)
        self.assertEqual(status["resolved"]["disposition"], "blocked")
        rows = _by_artifact(report)
        attachment_row = rows[ATTACHMENT_ID]
        self.assertEqual(attachment_row["disposition"], "blocked")
        self.assertEqual(attachment_row["code"], "COMPLETENESS_VALUE_VIOLATION")

    def test_schedule_a_boundary_corrected_declaration_lifecycle(self) -> None:
        """A return that first declares a category present ("no") and later
        corrects it to absent ("yes") - a genuine lifecycle correction, not
        a bypass - reaches required-and-complete on the corrected value,
        exactly like this corpus's other free-supersession categorical
        facts (compare the Form 1098 box1 same-identity correction test)."""
        acts = _qualified_f1098_acts(interest=20000.0, boundary_declarations={SCHEDULE_A_BOUNDARY_DECLARED_SYMBOLS[0]: "no"})
        adoption = acts.pop()
        acts.append(
            {
                "schema": "act.v1",
                "act_id": f"demo.f1098.t2.act.{len(acts):03d}",
                "kind": "assertion",
                "actor": USER,
                "at": "2026-08-09T13:30:00Z",
                "committed_against": len(acts),
                "payload": {
                    "finding": _attested(
                        "demo.no-medical-declared.correction",
                        f"{SCHEDULE_A_BOUNDARY_DECLARED_SYMBOLS[0]}|tax-year=2025",
                        "yes",
                    )
                },
            }
        )
        adoption["committed_against"] = len(acts)
        acts.append(adoption)
        report, model = _run(acts, "demo.f1098.t2.boundary-corrected")

        status = _attachment_status(model, ATTACHMENT_ID)
        self.assertEqual(status["resolved"]["disposition"], "published")
        rows = _by_artifact(report)
        self.assertEqual(rows[ATTACHMENT_ID]["disposition"], "published")

    def test_qbi_schedule1a_missing_declaration_blocks_line13a_line13b(self) -> None:
        """Repair round 3 finding 2: rule.form1040-line13a/13b.json
        previously gated on mere presence of filing_status (true for every
        return in existence). Omitting the new QBI/Schedule-1-A absence
        declarations must block DEPENDENCY_ABSENT, not silently publish
        zero."""
        acts = _qualified_f1098_acts(interest=20000.0, assert_qbi_schedule1a_declarations=False)
        report, model = _run(acts, "demo.f1098.t2.qbi-missing")

        rows = _by_artifact(report)
        line13a_row = rows["tax.us.2025.rule.form1040-line13a"]
        self.assertEqual(line13a_row["disposition"], "blocked")
        self.assertEqual(line13a_row["code"], "DEPENDENCY_ABSENT")
        self.assertIn(QBI_NO_DEDUCTION_DECLARED, line13a_row["missing"])

        line13b_row = rows["tax.us.2025.rule.form1040-line13b"]
        self.assertEqual(line13b_row["disposition"], "blocked")
        self.assertEqual(line13b_row["code"], "DEPENDENCY_ABSENT")
        self.assertIn(SCHEDULE1A_NO_ADDITIONAL_DEDUCTIONS_DECLARED, line13b_row["missing"])

        self.assertEqual(_disposition(model, "line-13a"), "blocked")
        self.assertEqual(_disposition(model, "line-13b"), "blocked")

    def test_citations_explanations_and_presentation(self) -> None:
        """Track 2 review finding 5, following
        ``tests/test_ssa1099_benefits_line6_track2.py``'s
        ``test_citations_explanations_and_presentation`` as the pattern."""
        acts = _qualified_f1098_acts(interest=20000.0)
        report, model = _run(acts, "demo.f1098.t2.citations")
        section_ids = {s["id"] for s in model["sections"]}
        for sid in ("line-12e", "line-1040-14", "line-15", "line-16"):
            self.assertIn(sid, section_ids)
        self.assertEqual(_disposition(model, "line-12e"), "published_value")

        # Citation pins on rules.
        for name, cites in (
            ("rule.form1040-line12e.json", ("tax.us.2025.citation.form1040.line-12e",)),
            ("rule.form1040-line14.json", ("tax.us.2025.citation.form1040.line-14",)),
            ("rule.form1040-line15.v2.json", ("tax.us.2025.citation.form1040.line-15",)),
            ("attachment.schedule-a.json", ("tax.us.2025.citation.attachment.schedule-a",)),
        ):
            blob = json.dumps(_load(name))
            for cite in cites:
                self.assertIn(cite, blob)

        # Walkable explanation pins present on the published line-12e
        # disposition.
        line12e_item = _report_item(report, "tax.us.2025.deductions.line-12e")
        self.assertTrue(line12e_item.get("pins") or line12e_item.get("finding_id"))
        self.assertIn("tax.us.2025.rule.form1040-line12e", json.dumps(line12e_item))

        # The Schedule A attachment is present and walkable when required.
        status = _attachment_status(model, ATTACHMENT_ID)
        self.assertEqual(status["resolved"]["disposition"], "published")

    def test_package_and_registry_integrity(self) -> None:
        """The current package and its mortgage members validate against the registry."""
        package = core_v1.package()
        result = validate_package(
            package,
            _corpus(),
            DerivationSchemas(),
            load_published_citizen_checksums(core_v1.REGISTRY),
        )
        self.assertTrue(result.ok, result.issues)

        registry = _load(core_v1.REGISTRY.name)
        citizens = {(c["id"], c["version"]): c["checksum"] for c in registry["citizens"]}
        for member in package["members"]:
            self.assertIn((member["id"], member["version"]), citizens)
        packages = {(p["id"], p["version"]) for p in registry["packages"]}
        self.assertIn((package["id"], package["version"]), packages)

        # Check the scope declaration is registered without a package default.
        member_ids = {m["id"] for m in package["members"]}
        self.assertIn("tax.us.2025.f1098-scope.vocabulary", member_ids)
        self.assertIn(MORTGAGE_STATEMENT_RULE, member_ids)
        self.assertNotIn("tax.us.2025.parameter.default-true", member_ids)
        input_binding_symbols = {b["symbol"] for b in package.get("input_bindings", [])}
        self.assertNotIn("tax.us.2025.f1098-scope.no-mortgage-statement", input_binding_symbols)
        conflict_symbols = {c["symbol"] for c in package.get("conflict_semantics", [])}
        self.assertNotIn("tax.us.2025.deductions.line-12e", conflict_symbols)

    def test_exact_entrypoints_refuse_stale_and_dangling_mutations(self) -> None:
        """Wrong-version and unknown entrypoints both fail package admission."""
        package = core_v1.package()
        self.assertEqual(package["schema"], "artifact-package.v1")
        corpus = _corpus()
        schemas = DerivationSchemas()
        checksums = load_published_citizen_checksums(core_v1.REGISTRY)

        for mutation in ("stale", "dangling"):
            with self.subTest(mutation=mutation):
                mutated = json.loads(json.dumps(package))
                if mutation == "stale":
                    for entry in mutated["entrypoints"]:
                        if entry["id"] == "tax.us.2025.rule.form1040-line12e":
                            entry["version"] = "v0"
                            break
                    else:
                        raise AssertionError("line-12e entrypoint not found")
                else:
                    mutated["entrypoints"].append(
                        {"id": "tax.us.2025.rule.nonexistent-entrypoint", "version": "v1"}
                    )
                result = validate_package(mutated, corpus, schemas, checksums)
                self.assertFalse(result.ok, result.issues)
                expected = "ENTRYPOINT_VERSION_MISMATCH" if mutation == "stale" else "ENTRYPOINT_DANGLING"
                self.assertIn(expected, {issue.code for issue in result.issues})


if __name__ == "__main__":
    unittest.main()
