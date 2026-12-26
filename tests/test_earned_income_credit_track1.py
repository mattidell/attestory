"""Track 1: 2025 earned income credit for a return with no qualifying child.

Proved through the real coordinator on the current core (v1); the track was
built on core-calculations v53. An earned income credit answer a case leaves
out is withheld from the finish, so the base return cannot supply it. The 0-child
columns of the printed-table parameter are checked against the P0 probe for
every band. The qualifying-child count now comes from the child roster
(``tests/test_eic_qualifying_children_track1.py``), so the v53 no-qualifying-child
answer is not asked here. Lines 28-31 read the lines 29-31 answer (line 28 is
the additional child tax credit). A head of household with no qualifying child
is figured on the single amounts since core v99 (``tests/test_hoh_eic_v99.py``),
so the no-child zero cases here are married filing separately.
"""

from __future__ import annotations

import copy
import json
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, cast

import unittest

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.loader import DerivationSchemas
from packages.derivation.projection import compute_derivation_currency
from packages.kernel.currency import compute_currency
from packages.kernel.findings import project
from tests import core_v1, evidence_loader
from tests.test_refund_or_amount_owed_track1 import (
    ROOT,
    USER,
    _act,
    _attested,
    _finish,
    _load,
    _sdd,
    _value,
)
from tests.test_refund_or_amount_owed_track2 import _reopen_interest_with_real_box1

PROBE_PATH = (
    ROOT
    / "docs/phases/engine-breadth/milestones/earned-income-credit-evidence/probe.py"
)

FS = "tax.us.2025.filing-status"
LINE27A = "tax.us.2025.payments.line27a"
LINES2831 = "tax.us.2025.payments.lines28-31"
TOTAL = "tax.us.2025.payments.lines27-31-total"
LINE32 = "tax.us.2025.payments.line32"
INV = "tax.us.2025.eic.investment-income"
L1 = "tax.us.2025.eic.worksheet-a.line-1"
L3 = "tax.us.2025.eic.worksheet-a.line-3"
EARLY = "tax.us.2025.eic.early-stop"
ELIG = "tax.us.2025.eic.eligibility-result"

TP_SSN = "tax.us.2025.eic.taxpayer-valid-ssn"
SP_SSN = "tax.us.2025.eic.spouse-valid-ssn"
NRA = "tax.us.2025.eic.not-nonresident-alien"
AGE = "tax.us.2025.eic.age-25-under-65"
HOME = "tax.us.2025.eic.main-home-in-us"
NOT_QC = "tax.us.2025.eic.not-qualifying-child-of-another"
NOT_DEP = "tax.us.2025.eic.not-claimable-as-dependent"
UNSUP = "tax.us.2025.eic.no-unsupported-situations"
UNSUP_EFFECTIVE = UNSUP + "-effective"
L2831_FACT = "tax.us.2025.lines29-31-scope.no-other-refundable-credits"
LINE12A_FACT = "tax.us.2025.standard-deduction.can-be-claimed-as-dependent"

EIC_FACTS = (UNSUP, TP_SSN, NRA, AGE, HOME, SP_SSN, NOT_QC, NOT_DEP)
EIC_ANSWERS = tuple(
    "tax.us.2025.eic.answer." + fact_id.rsplit(".", 1)[-1] for fact_id in EIC_FACTS
)
PASSING = {fact: "yes" for fact in (*EIC_FACTS, L2831_FACT)}
SINGLE_ASKED = (UNSUP, TP_SSN, NRA, AGE, HOME, NOT_QC)
UNSUP_RULE = "tax.us.2025.rule.eic.no-unsupported-situations-effective"
EIC_RULE_PREFIXES = ("tax.us.2025.rule.eic", "tax.us.2025.rule.form1040-line27a")


def _probe() -> Any:
    return evidence_loader.load(PROBE_PATH, "eic_p0_probe")


def _run(
    acts: list[dict[str, object]], run_id: str
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    with TemporaryDirectory() as tmp:
        outcome = live_coordinate_run(
            WorkspaceCapability(Path(tmp) / "L"),
            repo_root=ROOT,
            authoritative_acts=acts,
            workspace_revision=len(acts),
            run_scope={"jurisdiction": "us", "year": "2025"},
            scope_user=USER,
            request={"schema": "run-request.v1"},
            run_id=run_id,
            governance_pins=[],
            surface=core_v1.SURFACE,
            output_name="out.json",
        )
        pubs: dict[str, dict[str, Any]] = {}
        for pub in outcome.publications or ():
            pubs[str(pub.finding["symbol"])] = pub.finding
        blocked: list[dict[str, Any]] = []
        if outcome.output_path is not None:
            report = json.loads(outcome.output_path.read_text(encoding="utf-8"))
            for row in report.get("dispositions", []):
                if row.get("disposition") == "blocked":
                    blocked.append(row)
        return pubs, blocked


def _finish_eic(acts: list[dict[str, object]], note: str) -> list[dict[str, object]]:
    """Finish onto the current core.

    An earned income credit answer, or the lines 28-31 answer, that ``acts``
    does not assert is withheld.
    """
    asserted = {
        str(cast(dict[str, Any], cast(dict[str, Any], act.get("payload", {})).get("finding", {})).get("fact_id", "")).split("|")[0]
        for act in acts if act.get("kind") == "assertion"
    }
    withhold = tuple(fact for fact in (*EIC_FACTS, L2831_FACT) if fact not in asserted)
    return _finish(acts, note=note, withhold=withhold)


def _finding_id(acts: list[dict[str, object]], fact_id: str) -> str:
    prefix = fact_id + "|"
    for act in acts:
        if act.get("kind") != "assertion":
            continue
        finding = cast(dict[str, Any], cast(dict[str, Any], act.get("payload", {})).get("finding", {}))
        if str(finding.get("fact_id", "")).startswith(prefix):
            return str(finding["id"])
    raise AssertionError(f"no assertion for {fact_id}")


def _with_answers(
    acts: list[dict[str, object]], answers: dict[str, str]
) -> list[dict[str, object]]:
    acts = list(acts)
    for bundle in ("eic-questions.bundle.json", "ctc-return-questions.bundle.json"):
        acts.append(_act(len(acts), "bundle-adoption", {"bundle": _load(bundle)}))
    for fact_id, value in answers.items():
        suffix = fact_id.rsplit(".", 1)[-1]
        acts.append(
            _act(
                len(acts),
                "assertion",
                {"finding": _attested(f"demo.eic.{suffix}", f"{fact_id}|tax-year=2025", value)},
            )
        )
    return acts


def _acts(
    *,
    wages: float,
    filing_status: str = "single",
    interest: float | None = None,
    loss: bool = False,
    answers: dict[str, str] | None = None,
) -> list[dict[str, object]]:
    acts = cast(
        list[dict[str, object]],
        _sdd()._senior_acts(wages=wages, filing_status=filing_status),
    )
    if interest is not None:
        acts, _payer, _stmt = _reopen_interest_with_real_box1(acts, amount=interest)
    if loss:
        acts = cast(
            list[dict[str, object]],
            _sdd().toti._probe()._splice_schedule_d_transactions(acts, st=[(1, 3001)], lt=[]),
        )
    if answers is not None:
        acts = _with_answers(acts, answers)
    return acts


def _with_line12a(raw: list[dict[str, object]], value: str) -> list[dict[str, object]]:
    """The same acts with the line 12a answer changed to ``value``."""
    changed = copy.deepcopy(raw)
    (finding,) = [
        payload["finding"] for payload in (cast(dict[str, Any], act["payload"]) for act in changed)
        if str(payload.get("finding", {}).get("fact_id", "")).startswith(LINE12A_FACT + "|")
    ]
    finding["value"] = value
    return changed


def _credit(
    label: str,
    *,
    wages: float,
    filing_status: str = "single",
    interest: float | None = None,
    loss: bool = False,
    answers: dict[str, str] | None = None,
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]], list[dict[str, object]]]:
    raw = _acts(
        wages=wages,
        filing_status=filing_status,
        interest=interest,
        loss=loss,
        answers=PASSING if answers is None else answers,
    )
    pubs, blocked = _run(_finish_eic(raw, label), f"demo.eic.t1.{label}")
    return pubs, blocked, raw


def _row(blocked: list[dict[str, Any]], artifact_id: str) -> dict[str, Any]:
    rows = [row for row in blocked if row.get("artifact_id") == artifact_id]
    if len(rows) != 1:
        shown = [
            (row.get("artifact_id"), row.get("code"), row.get("missing"))
            for row in blocked
            if "eic" in str(row.get("artifact_id", "")) or "line27" in str(row.get("artifact_id", "")) or "lines28" in str(row.get("artifact_id", ""))
        ]
        raise AssertionError(f"{artifact_id} blocked rows {len(rows)}; eic blocks {shown}")
    return rows[0]


def _closure(pubs: dict[str, dict[str, Any]], symbol: str) -> set[str]:
    by_id = {finding["id"]: finding for finding in pubs.values()}
    seen: set[str] = set()
    stack = [pubs[symbol]["id"]]
    found: set[str] = set()
    while stack:
        fid = stack.pop()
        if fid in seen:
            continue
        seen.add(fid)
        found.add(fid)
        finding = by_id.get(fid)
        if finding is None:
            continue
        for pin in finding.get("pins", []):
            pin_id = pin.get("id")
            if isinstance(pin_id, str):
                stack.append(pin_id)
    return found


def _assert_zero_names(test: unittest.TestCase, pubs: dict[str, dict[str, Any]], finding_id: str) -> None:
    test.assertEqual(_value(pubs, LINE27A), Decimal("0"))
    test.assertIn(finding_id, _closure(pubs, LINE27A))


def _eic_missing(blocked: list[dict[str, Any]]) -> list[str]:
    """The earned income credit facts the credit's own rules wait on.

    The rule that resolves the unsupported-situations answer blocks on every
    return without one. It is left out: what matters is whether a rule reads it.

    Schedule 8812 line 18a also reads the unsupported-situations answer, on
    every return; that is the child tax credit's question, not this credit's.
    """
    names: list[str] = []
    for row in blocked:
        artifact = str(row.get("artifact_id", ""))
        if not artifact.startswith(EIC_RULE_PREFIXES) or artifact == UNSUP_RULE:
            continue
        for name in row.get("missing", []):
            if str(name).startswith("tax.us.2025.eic."):
                names.append(str(name))
    return names


class Table(unittest.TestCase):
    def test_table_matches_probe_for_every_0_child_band(self) -> None:
        probe = _probe()
        table = _load("parameter.eic-table-2025.json")
        self.assertEqual(table["id"], "tax.us.2025.parameter.eic-table-2025")
        self.assertLessEqual({"other-0", "joint-0"}, set(table["values"]))
        for column, probe_status in (("other-0", "other"), ("joint-0", "mfj")):
            completed = int(probe.LIMITS[probe_status][0][3])
            rows = table["values"][column]
            self.assertIsNone(rows[-1]["upper"])
            self.assertEqual(int(rows[-1]["lower"]), completed)
            self.assertEqual(int(rows[-1]["value"]), 0)
            self.assertEqual(probe.table_credit(completed, 0, probe_status), 0)
            cursor = 1
            self.assertEqual(int(rows[0]["lower"]), 1)
            for row in rows[:-1]:
                lower = int(row["lower"])
                upper = int(row["upper"])
                value = int(row["value"])
                self.assertEqual(lower, cursor, column)
                self.assertLess(lower, upper, column)
                self.assertEqual(probe.table_credit(lower, 0, probe_status), value, column)
                self.assertEqual(probe.table_credit(upper - 1, 0, probe_status), value, column)
                cursor = upper
            self.assertEqual(cursor, completed, column)
            starred = rows[-2]
            self.assertEqual(int(starred["lower"]), (completed // 50) * 50, column)
            self.assertEqual(int(starred["upper"]), completed, column)
            self.assertEqual(int(starred["value"]), probe.FOOTNOTES[(probe_status, 0)], column)


class Credit(unittest.TestCase):
    def test_case_rows(self) -> None:
        rows: tuple[tuple[str, dict[str, Any], str], ...] = (
            ("single-5000", {"wages": 5000}, "384"),
            ("single-9000", {"wages": 9000}, "649"),
            ("single-15000", {"wages": 15000}, "312"),
            ("single-19050", {"wages": 19050}, "2"),
            ("single-19100", {"wages": 19100}, "0"),
            ("single-19103", {"wages": 19103}, "0"),
            ("single-5000-interest-2000", {"wages": 5000, "interest": 2000}, "384"),
            ("single-5000-interest-11950", {"wages": 5000, "interest": 11950}, "163"),
            ("single-9000-interest-6000", {"wages": 9000, "interest": 6000}, "312"),
            ("single-9000-loss", {"wages": 9000, "loss": True}, "649"),
            ("joint-8000", {"wages": 8000, "filing_status": "married_filing_jointly"}, "614"),
            ("joint-20000", {"wages": 20000, "filing_status": "married_filing_jointly"}, "473"),
            ("joint-26200", {"wages": 26200, "filing_status": "married_filing_jointly"}, "1"),
            ("joint-26213", {"wages": 26213, "filing_status": "married_filing_jointly"}, "1"),
            ("qss-5000", {"wages": 5000, "filing_status": "qualifying_surviving_spouse"}, "384"),
        )
        for label, kwargs, expected in rows:
            with self.subTest(label=label):
                pubs, blocked, _raw = _credit(label, **kwargs)
                self.assertEqual(_value(pubs, LINE27A), Decimal(expected), _eic_missing(blocked))
                self.assertEqual(_value(pubs, LINES2831), Decimal("0"))
                self.assertEqual(_value(pubs, TOTAL), Decimal(expected))
                self.assertEqual(_value(pubs, LINE32), Decimal(expected))

    def test_credit_path_pins_every_eic_answer(self) -> None:
        pubs, blocked, _raw = _credit("pins", wages=9000)
        self.assertEqual(_value(pubs, LINE27A), Decimal("649"), _eic_missing(blocked))
        closure = _closure(pubs, LINE27A)
        for symbol in EIC_ANSWERS:
            self.assertIn(pubs[symbol]["id"], closure, symbol)

    def test_unsupported_yes_to_no_displaces_line_27a(self) -> None:
        pubs, blocked, raw = _credit("unsupported-before", wages=9000)
        self.assertEqual(_value(pubs, LINE27A), Decimal("649"), _eic_missing(blocked))
        before_id = pubs[LINE27A]["id"]
        answer = "tax.us.2025.eic.answer.no-unsupported-situations"
        self.assertIn(pubs[answer]["id"], _closure(pubs, LINE27A))
        corrected = list(raw)
        corrected.append(
            _act(
                len(corrected),
                "assertion",
                {
                    "finding": _attested(
                        "demo.eic.no-unsupported-situations.correction",
                        f"{UNSUP}|tax-year=2025",
                        "no",
                    )
                },
            )
        )
        after_acts = _finish_eic(corrected, "unsupported yes corrected to no")
        pubs_after, blocked_after = _run(after_acts, "demo.eic.t1.unsupported-after")
        self.assertNotIn(LINE27A, pubs_after)
        row = _row(blocked_after, "tax.us.2025.rule.eic-answer.no-unsupported-situations")
        self.assertEqual(row["code"], "DEPENDENCY_INVALID")
        self.assertEqual(row["missing"], ["tax.us.2025.eic.no-unsupported-situations"])
        schemas = DerivationSchemas()
        kernel = compute_currency(
            project(tuple(dict(act) for act in after_acts), schemas.registry)
        )
        self.assertIn("demo.eic.no-unsupported-situations", kernel.displaced_finding_ids)
        self.assertIn(
            "demo.eic.no-unsupported-situations.correction",
            kernel.current_finding_ids,
        )
        derived = {finding["id"]: finding for finding in pubs.values()}
        view = compute_derivation_currency(kernel, derived)
        self.assertIn(before_id, view.displaced_derived_ids)

    def test_completed_amount_asks_no_eic_question(self) -> None:
        for label, kwargs in (
            ("single-19104", {"wages": 19104}),
            ("single-20000", {"wages": 20000}),
            ("joint-26214", {"wages": 26214, "filing_status": "married_filing_jointly"}),
        ):
            with self.subTest(label=label):
                pubs, blocked, _raw = _credit(label, answers={L2831_FACT: "yes"}, **kwargs)
                self.assertEqual(_value(pubs, LINE27A), Decimal("0"), _eic_missing(blocked))
                self.assertEqual(_eic_missing(blocked), [])
                self.assertEqual(_value(pubs, "tax.us.2025.eic.answer.taxpayer-valid-ssn"), Decimal("1"))

    def test_high_income_asks_no_eic_question(self) -> None:
        pubs, blocked, _raw = _credit(
            "wages-70000", wages=70000, answers={L2831_FACT: "yes"}
        )
        _assert_zero_names(self, pubs, pubs[L3]["id"])
        self.assertNotIn(pubs[L1]["id"], _closure(pubs, LINE27A))
        answer = "tax.us.2025.eic.answer.no-unsupported-situations"
        self.assertNotIn(pubs[answer]["id"], _closure(pubs, LINE27A))
        self.assertEqual(_eic_missing(blocked), [])

    def test_box1_ceiling_with_agi_below_requires_the_unsupported_answer(self) -> None:
        answer = "tax.us.2025.eic.answer.no-unsupported-situations"
        # A $3,000 Schedule D loss leaves box 1 at the ceiling and AGI under it.
        pubs, blocked, _raw = _credit(
            "box1-70000-loss-missing",
            wages=70000,
            loss=True,
            answers={L2831_FACT: "yes"},
        )
        self.assertGreaterEqual(_value(pubs, L1), Decimal("68675"))
        self.assertLess(_value(pubs, L3), Decimal("68675"))
        self.assertNotIn(LINE27A, pubs)
        row = _row(blocked, "tax.us.2025.rule.eic-answer.no-unsupported-situations")
        self.assertEqual(row["code"], "DEPENDENCY_ABSENT")
        self.assertEqual(row["missing"], [UNSUP_EFFECTIVE])

        pubs, blocked, raw = _credit(
            "box1-70000-loss-no",
            wages=70000,
            loss=True,
            answers={UNSUP: "no", L2831_FACT: "yes"},
        )
        self.assertNotIn(LINE27A, pubs)
        row = _row(blocked, "tax.us.2025.rule.eic-answer.no-unsupported-situations")
        self.assertEqual(row["code"], "DEPENDENCY_INVALID")
        self.assertEqual(row["missing"], ["tax.us.2025.eic.no-unsupported-situations"])
        self.assertIn(pubs[UNSUP_EFFECTIVE]["id"], {pin["id"] for pin in row["pins"]})
        self.assertIn(_finding_id(raw, UNSUP), _closure(pubs, UNSUP_EFFECTIVE))

        pubs, blocked, _raw = _credit(
            "box1-70000-loss-yes",
            wages=70000,
            loss=True,
            answers={UNSUP: "yes", L2831_FACT: "yes"},
        )
        self.assertGreaterEqual(_value(pubs, L1), Decimal("68675"))
        self.assertLess(_value(pubs, L3), Decimal("68675"))
        _assert_zero_names(self, pubs, pubs[answer]["id"])
        self.assertIn(pubs[L1]["id"], _closure(pubs, LINE27A))
        self.assertEqual(_value(pubs, "tax.us.2025.eic.answer.taxpayer-valid-ssn"), Decimal("1"))
        self.assertEqual(_eic_missing(blocked), [])

        pubs, blocked, _raw = _credit(
            "box1-20000-loss-missing",
            wages=20000,
            loss=True,
            answers={L2831_FACT: "yes"},
        )
        self.assertGreaterEqual(_value(pubs, L1), Decimal("19104"))
        self.assertLess(_value(pubs, L1), Decimal("68675"))
        self.assertLess(_value(pubs, L3), Decimal("19104"))
        self.assertNotIn(LINE27A, pubs)
        row = _row(blocked, "tax.us.2025.rule.eic-answer.no-unsupported-situations")
        self.assertEqual(row["code"], "DEPENDENCY_ABSENT")
        self.assertEqual(row["missing"], [UNSUP_EFFECTIVE])

        pubs, blocked, _raw = _credit(
            "box1-20000-loss-yes",
            wages=20000,
            loss=True,
            answers={UNSUP: "yes", L2831_FACT: "yes"},
        )
        self.assertLess(_value(pubs, L3), Decimal("19104"))
        _assert_zero_names(self, pubs, pubs[answer]["id"])
        self.assertEqual(_value(pubs, "tax.us.2025.eic.answer.taxpayer-valid-ssn"), Decimal("1"))
        self.assertEqual(_eic_missing(blocked), [])

    def test_mfs_box1_column_ceiling_ignores_the_unsupported_answer(self) -> None:
        answer = "tax.us.2025.eic.answer.no-unsupported-situations"
        for status in ("married_filing_separately",):
            with self.subTest(status=status, unsupported="absent"):
                pubs, blocked, raw = _credit(
                    f"box1-20000-loss-{status}-absent",
                    wages=20000,
                    loss=True,
                    filing_status=status,
                    answers={L2831_FACT: "yes"},
                )
                self.assertGreaterEqual(_value(pubs, L1), Decimal("19104"))
                self.assertLess(_value(pubs, L3), Decimal("19104"))
                _assert_zero_names(self, pubs, _finding_id(raw, FS))
                self.assertNotIn(pubs[answer]["id"], _closure(pubs, LINE27A))
                self.assertEqual(_eic_missing(blocked), [])
            with self.subTest(status=status, unsupported="no"):
                pubs, blocked, raw = _credit(
                    f"box1-20000-loss-{status}-no",
                    wages=20000,
                    loss=True,
                    filing_status=status,
                    answers={UNSUP: "no", L2831_FACT: "yes"},
                )
                self.assertEqual(_value(pubs, LINE27A), Decimal("0"), _eic_missing(blocked))
                self.assertNotIn(_finding_id(raw, UNSUP), _closure(pubs, LINE27A))
                self.assertEqual(_eic_missing(blocked), [])

    def test_investment_income_over_the_limit_requires_the_unsupported_answer(self) -> None:
        pubs, blocked, _raw = _credit(
            "interest-11951-yes",
            wages=5000,
            interest=11951,
            answers={UNSUP: "yes", L2831_FACT: "yes"},
        )
        self.assertEqual(_value(pubs, INV), Decimal("11951"))
        _assert_zero_names(self, pubs, pubs[INV]["id"])
        answer = "tax.us.2025.eic.answer.no-unsupported-situations"
        self.assertIn(pubs[answer]["id"], _closure(pubs, LINE27A))
        self.assertEqual(_value(pubs, "tax.us.2025.eic.answer.taxpayer-valid-ssn"), Decimal("1"))
        self.assertEqual(_eic_missing(blocked), [])

        pubs, blocked, raw = _credit(
            "interest-11951-no",
            wages=5000,
            interest=11951,
            answers={UNSUP: "no", L2831_FACT: "yes"},
        )
        self.assertNotIn(LINE27A, pubs)
        row = _row(blocked, "tax.us.2025.rule.eic-answer.no-unsupported-situations")
        self.assertEqual(row["code"], "DEPENDENCY_INVALID")
        self.assertEqual(row["missing"], ["tax.us.2025.eic.no-unsupported-situations"])
        self.assertIn(pubs[UNSUP_EFFECTIVE]["id"], {pin["id"] for pin in row["pins"]})
        self.assertIn(_finding_id(raw, UNSUP), _closure(pubs, UNSUP_EFFECTIVE))

        pubs, blocked, _raw = _credit(
            "interest-11951-missing",
            wages=5000,
            interest=11951,
            answers={L2831_FACT: "yes"},
        )
        self.assertNotIn(LINE27A, pubs)
        row = _row(blocked, "tax.us.2025.rule.eic-answer.no-unsupported-situations")
        self.assertEqual(row["code"], "DEPENDENCY_ABSENT")
        self.assertEqual(row["missing"], [UNSUP_EFFECTIVE])

    def test_agi_at_the_completed_amount_names_line_3(self) -> None:
        pubs, blocked, _raw = _credit(
            "agi-completed",
            wages=9000,
            interest=11950,
            answers={L2831_FACT: "yes"},
        )
        _assert_zero_names(self, pubs, pubs[L3]["id"])
        self.assertEqual(_eic_missing(blocked), [])

    def test_mfs_without_a_qualifying_child_is_zero(self) -> None:
        status = "married_filing_separately"
        raw = _acts(wages=9000, filing_status=status, answers={L2831_FACT: "yes"})
        pubs, blocked = _run(_finish_eic(raw, status), f"demo.eic.t1.{status}")
        _assert_zero_names(self, pubs, _finding_id(raw, FS))
        self.assertEqual(_eic_missing(blocked), [])

    def test_failing_answer_publishes_zero_and_names_the_fact(self) -> None:
        cases = (
            ("tp-ssn", "single", 9000, TP_SSN),
            ("nra", "single", 9000, NRA),
            ("age", "single", 9000, AGE),
            ("home", "single", 9000, HOME),
            ("not-qc", "single", 9000, NOT_QC),
            ("not-dep", "single", 9000, NOT_DEP),
            ("spouse-ssn", "married_filing_jointly", 8000, SP_SSN),
        )
        for label, status, wages, fact_id in cases:
            with self.subTest(fact=fact_id):
                answers = dict(PASSING)
                answers[fact_id] = "no"
                raw = _acts(wages=wages, filing_status=status, answers=answers)
                if fact_id == NOT_DEP:
                    # A line 12a "no" would contradict this answer.
                    raw = _with_line12a(raw, "yes")
                pubs, _blocked = _run(_finish_eic(raw, label), f"demo.eic.t1.fail.{label}")
                gate = "tax.us.2025.eic.answer." + fact_id.rsplit(".", 1)[-1]
                self.assertEqual(_value(pubs, gate), Decimal("0"))
                self.assertIn(_finding_id(raw, fact_id), _closure(pubs, gate))
                self.assertIn(pubs[gate]["id"], _closure(pubs, LINE27A))
                self.assertEqual(_value(pubs, LINE27A), Decimal("0"))

    def test_unsupported_no_blocks(self) -> None:
        answers = dict(PASSING)
        answers[UNSUP] = "no"
        raw = _acts(wages=9000, answers=answers)
        pubs, blocked = _run(_finish_eic(raw, "unsupported"), "demo.eic.t1.block.unsupported")
        self.assertNotIn(LINE27A, pubs)
        row = _row(blocked, "tax.us.2025.rule.eic-answer.no-unsupported-situations")
        self.assertEqual(row["code"], "DEPENDENCY_INVALID")
        self.assertEqual(row["missing"], ["tax.us.2025.eic.no-unsupported-situations"])
        self.assertIn(pubs[UNSUP_EFFECTIVE]["id"], {pin["id"] for pin in row["pins"]})
        self.assertIn(_finding_id(raw, UNSUP), _closure(pubs, UNSUP_EFFECTIVE))

    def test_each_required_single_answer_missing_names_that_fact(self) -> None:
        answers = {SP_SSN: "yes", L2831_FACT: "yes"}
        pubs, blocked, raw = _credit("single-missing", wages=9000, answers=answers)
        self.assertNotIn(LINE27A, pubs)
        # The return's line 12a "no" proves the not-claimable answer, so its
        # question is not asked (``tests/test_eic_claimable_derived_v113_live.py``).
        not_dep = "tax.us.2025.eic.answer.not-claimable-as-dependent"
        self.assertEqual(_value(pubs, not_dep), Decimal("1"))
        self.assertIn(_finding_id(raw, LINE12A_FACT), _closure(pubs, not_dep))
        for fact_id in SINGLE_ASKED:
            rule = "tax.us.2025.rule.eic-answer." + fact_id.rsplit(".", 1)[-1]
            row = _row(blocked, rule)
            self.assertEqual(row["code"], "DEPENDENCY_ABSENT")
            read = {UNSUP: UNSUP_EFFECTIVE, AGE: AGE + "-effective"}.get(fact_id, fact_id)
            self.assertEqual(row["missing"], [read])
        self.assertEqual(_value(pubs, "tax.us.2025.eic.answer.spouse-valid-ssn"), Decimal("1"))

    def test_joint_requires_the_spouse_ssn_and_not_the_nonjoint_facts(self) -> None:
        answers = dict(PASSING)
        del answers[SP_SSN]
        pubs, blocked, _raw = _credit(
            "joint-missing-spouse",
            wages=8000,
            filing_status="married_filing_jointly",
            answers=answers,
        )
        self.assertNotIn(LINE27A, pubs)
        row = _row(blocked, "tax.us.2025.rule.eic-answer.spouse-valid-ssn")
        self.assertEqual(row["missing"], [SP_SSN])

        answers = dict(PASSING)
        del answers[NOT_QC]
        del answers[NOT_DEP]
        pubs, blocked, _raw = _credit(
            "joint-omits-nonjoint",
            wages=8000,
            filing_status="married_filing_jointly",
            answers=answers,
        )
        self.assertEqual(_value(pubs, LINE27A), Decimal("614"), _eic_missing(blocked))
        self.assertEqual(_value(pubs, "tax.us.2025.eic.answer.not-qualifying-child-of-another"), Decimal("1"))
        self.assertEqual(_value(pubs, "tax.us.2025.eic.answer.not-claimable-as-dependent"), Decimal("1"))

    def test_lines_28_through_31_missing_blocks_on_a_credit_return(self) -> None:
        answers = {fact: "yes" for fact in EIC_FACTS}
        pubs, blocked, _raw = _credit("missing-lines-28-31", wages=5000, answers=answers)
        self.assertEqual(_value(pubs, LINE27A), Decimal("384"))
        row = _row(blocked, "tax.us.2025.rule.schedule3-line15")
        self.assertEqual(row["code"], "DEPENDENCY_ABSENT")
        self.assertIn(L2831_FACT + "-resolved", row["missing"])
