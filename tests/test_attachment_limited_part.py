"""Schedule A shows gambling losses (attachment-limited-part; core v70 added the limited part).

Every run goes through ``live_coordinate_run`` on the current core (v1). The hand values are P0's
(``attachment-limited-part-evidence/p0-design.md``, section 4), which in turn are #245's. The guards
that cannot be reached by a consistent return (an omitted part whose line is nonzero; a limited line
that is not the lesser of the rows and the limit; an unreadable condition) run the current Schedule A
citizen through ``_Run.attempt_attachment`` on a hand-built run. Synthetic ``demo.*`` data only.
"""

from __future__ import annotations

import copy
import functools
import json
import re
import unittest
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from typing import Any, cast

from packages.derivation.live import live_coordinate_run
from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import validate_package
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.runner import ITEMIZATION_TIE_OUT_VIOLATION, _Run
from packages.derivation.runner_parts.parsed import ParsedExprs
from packages.kernel.findings import FindingModelError
from tests import core_v1
from tests import test_w2g_gambling as w2g
from tests.helpers import current_core_returns as c
from tests.test_form_1099_k_income import _handover
from tests.test_refund_or_amount_owed_track1 import _finish
from tests.test_withholding_closure import _strip_closure
from tools.package_successor import load_corpus

ROOT = Path(__file__).resolve().parents[1]
P = c.P
SCHEDULE_A_RULE = P + "rule.attachment.schedule-a"

SCHEDULE_A = P + "scheduleA.disposition"
LINE8A, LINE16, TOTAL, LINE12E = (P + "schedule-a.line8a", P + "schedule-a.line16", P + "schedule-a.total", P + "deductions.line-12e")
WINNINGS = P + "gambling.all-winnings"
LOSSES = P + "gambling.losses-subtotal"
PART_8A, PART_16 = "line-8a-home-mortgage-interest", "line-16-gambling-losses"
NO_POINTS = {"part_id": "line-8a-points", "reason": "line_is_zero"}
NONE_LISTED = (
    *({"part_id": part, "reason": "line_is_zero"} for part in ("withheld-state-tax", "line-6-foreign-tax-box-6", "line-6-foreign-tax-box-7")),
    {"part_id": "listed-deductions", "reason": "family_empty"},
)
WITHHELD = P + "schedule-a.withheld-tax-used"
OTHER_LINES = (P + "schedule-a.points-on-forms", P + "schedule-a.foreign-tax-box6", P + "schedule-a.foreign-tax-box7")


class Run:
    def __init__(self, pubs: dict[str, dict[str, Any]], dispositions: list[dict[str, Any]], model: dict[str, Any]) -> None:
        self.pubs, self.dispositions, self.model = pubs, dispositions, model

    def value(self, symbol: str) -> Decimal:
        return Decimal(str(self.pubs[symbol]["value"]))

    def blocked(self) -> set[tuple[str, str]]:
        """Blocked rows on the run."""
        return {(str(r["artifact_id"]).replace(P, ""), str(r.get("code"))) for r in self.dispositions if r.get("disposition") == "blocked"}

    def disposition(self, rule_id: str) -> dict[str, Any]:
        return next(r for r in self.dispositions if r.get("artifact_id") == P + rule_id)

    def parts(self) -> dict[str, dict[str, Any]]:
        return {p["part_id"]: p for p in self.pubs[SCHEDULE_A]["value"]["itemizations"]}

    def page_parts(self) -> list[dict[str, Any]]:
        group = next((g for g in self.model["citationGroups"] if g["id"] == P + "rule.attachment.schedule-a"), None)
        return [] if group is None else list(group["parts"])


def run(acts: list[dict[str, object]], name: str) -> Run:
    surface = core_v1.SURFACE
    for _ in range(5):
        try:
            finished = _handover(_finish(copy.deepcopy(acts), note=name), surface=surface, reconfirm=True)
            with TemporaryDirectory() as tmp:
                outcome = live_coordinate_run(
                    WorkspaceCapability(Path(tmp) / "L"), repo_root=ROOT, authoritative_acts=finished,
                    workspace_revision=len(finished), run_scope={"jurisdiction": "us", "year": "2025"},
                    scope_user=c.USER, request={"schema": "run-request.v1"}, run_id=name, governance_pins=[],
                    surface=surface, output_name="out.json")
                if outcome.refusal is not None:
                    raise AssertionError(f"{name} refused: {outcome.refusal.reason} {outcome.refusal.detail}")
                pubs = {str(p.finding["symbol"]): p.finding for p in outcome.publications or ()}
                assert outcome.output_path is not None and outcome.presentation_path is not None
                report = json.loads(outcome.output_path.read_text(encoding="utf-8"))
                model = json.loads(outcome.presentation_path.read_text(encoding="utf-8"))
            return Run(pubs, list(report.get("dispositions", [])), model)
        except FindingModelError as exc:
            found = re.search(r"contradiction: (\S+) is currently", str(exc))
            if not found:
                raise
            acts = _strip_closure(acts, found.group(1))
    raise AssertionError("too many declaration withdrawals")


def w2g_return(winnings: float = 6000.0, withheld: float = 1440.0) -> list[dict[str, object]]:
    return w2g._w2g_return([(winnings, withheld)])


def itemizer(losses: list[float], *, mortgage: float | None = 20000.0, winnings: float = 6000.0,
             withheld: float = 1440.0) -> list[dict[str, object]]:
    acts = w2g_return(winnings, withheld)
    if mortgage is not None:
        acts = c.add_mortgage_itemizer(acts, mortgage)
    return c.add_gambling_losses(acts, losses)


def dec(text: Any) -> Decimal:
    return Decimal(str(text))


class HandValues(unittest.TestCase):
    """P0 section 4, on the current core."""

    def test_case_1_mortgage_and_losses_show_both_parts(self) -> None:
        new = run(itemizer([2000.0]), "demo.alp.c1")
        self.assertEqual(new.blocked(), set())
        self.assertEqual(list(new.parts()), [PART_8A, PART_16])
        value = new.pubs[SCHEDULE_A]["value"]
        self.assertEqual(value["omitted_parts"], [NO_POINTS, *NONE_LISTED])
        self.assertEqual(dec(new.parts()[PART_8A]["tie_out"]["line_value"]), 20000)
        sixteen = new.parts()[PART_16]
        self.assertEqual((dec(sixteen["part_sum"]), dec(sixteen["limited_to"]["value"]), dec(sixteen["tie_out"]["line_value"]), dec(sixteen["not_counted"])),
                         (2000, 6000, 2000, 0))
        self.assertEqual(sixteen["limited_to"]["symbol"], WINNINGS)
        self.assertEqual(sum(dec(p["tie_out"]["line_value"]) for p in new.parts().values()), 22000)
        self.assertEqual((new.value(TOTAL), new.value(LINE12E)), (22000, 22000))

    def test_case_2_losses_only_publishes(self) -> None:
        acts = itemizer([20000.0], mortgage=None, winnings=20000.0, withheld=4800.0)
        new = run(acts, "demo.alp.c2")
        self.assertEqual(new.blocked(), set())
        self.assertEqual(list(new.parts()), [PART_16])
        self.assertEqual(new.pubs[SCHEDULE_A]["value"]["omitted_parts"], [{"part_id": PART_8A, "reason": "family_empty"}, NO_POINTS, *NONE_LISTED])
        sixteen = new.parts()[PART_16]
        self.assertEqual((dec(sixteen["part_sum"]), dec(sixteen["limited_to"]["value"]), dec(sixteen["tie_out"]["line_value"]), dec(sixteen["not_counted"])),
                         (20000, 20000, 20000, 0))
        self.assertEqual((new.value(TOTAL), new.value(LINE12E), new.value(LINE16)), (20000, 20000, 20000))

    def test_case_3_no_losses_itemizes_only_line_8a(self) -> None:
        new = run(itemizer([]), "demo.alp.c3")
        self.assertEqual(list(new.parts()), [PART_8A])
        self.assertEqual(new.pubs[SCHEDULE_A]["value"]["omitted_parts"], [NO_POINTS, {"part_id": PART_16, "reason": "line_is_zero"}, *NONE_LISTED])
        self.assertEqual(dec(new.parts()[PART_8A]["tie_out"]["line_value"]), 20000)
        self.assertEqual(new.value(LINE12E), 20000)

    def test_case_4_losses_above_winnings_are_limited(self) -> None:
        for losses in ([9000.0], [4000.0, 5000.0]):
            with self.subTest(losses=losses):
                new = run(itemizer(losses), f"demo.alp.c4.{len(losses)}")
                self.assertEqual(new.blocked(), set())
                sixteen = new.parts()[PART_16]
                self.assertEqual(dec(sixteen["row_sets"][0]["row_sum"]), 9000)
                self.assertEqual(len(sixteen["row_sets"][0]["rows"]), len(losses))
                self.assertEqual((dec(sixteen["part_sum"]), dec(sixteen["limited_to"]["value"]), dec(sixteen["tie_out"]["line_value"]), dec(sixteen["not_counted"])),
                                 (9000, 6000, 6000, 3000))
                self.assertEqual(sum(dec(p["tie_out"]["line_value"]) for p in new.parts().values()), 26000)
                self.assertEqual((new.value(TOTAL), new.value(LINE12E), new.value(LINE16)), (26000, 26000, 6000))

    def test_case_4b_losses_equal_to_winnings(self) -> None:
        new = run(itemizer([6000.0]), "demo.alp.c4b")
        sixteen = new.parts()[PART_16]
        self.assertEqual((dec(sixteen["tie_out"]["line_value"]), dec(sixteen["not_counted"])), (6000, 0))

    def test_case_5_standard_deduction_has_no_schedule_a(self) -> None:
        new = run(c.add_gambling_losses(w2g_return(), [2000.0]), "demo.alp.c5")
        self.assertNotIn(SCHEDULE_A, new.pubs)
        self.assertEqual(new.disposition("rule.attachment.schedule-a")["disposition"], "inapplicable")
        self.assertEqual(new.value(LINE12E), 15750)
        self.assertEqual(new.disposition("rule.attachment.schedule-a")["guard_result"], False)

    def test_losses_with_no_winnings_leave_the_line_16_part_out(self) -> None:
        acts = c.add_gambling_losses(c.add_mortgage_itemizer(c.base_return(), 20000.0), [2000.0])
        new = run(acts, "demo.alp.nowin")
        self.assertEqual(list(new.parts()), [PART_8A])
        self.assertEqual(new.pubs[SCHEDULE_A]["value"]["omitted_parts"], [NO_POINTS, {"part_id": PART_16, "reason": "line_is_zero"}, *NONE_LISTED])
        self.assertEqual(new.value(LINE16), 0)

    def test_the_limited_part_pins_the_winnings(self) -> None:
        new = run(itemizer([9000.0]), "demo.alp.pin")
        pin_ids = {pin["id"] for pin in new.pubs[SCHEDULE_A]["pins"]}
        self.assertIn(new.pubs[WINNINGS]["id"], pin_ids)
        self.assertIn(new.pubs[LINE16]["id"], pin_ids)


class ThePage(unittest.TestCase):
    def test_the_limited_part_reads_as_one_sentence_and_an_omitted_part_is_absent(self) -> None:
        both = run(itemizer([9000.0]), "demo.alp.page1")
        parts = {p["heading"]: p for p in both.page_parts()}
        sixteen = next(p for h, p in parts.items() if h.startswith("Line 16"))
        self.assertEqual(sixteen["tieOutText"], "Recorded: 9000. Limited to gambling winnings of 6000. On this line: 6000. Not counted: 3000.")
        self.assertEqual(len(sixteen["citationSites"]), 1)
        eight = next(p for h, p in parts.items() if h.startswith("Line 8a"))
        self.assertEqual(eight["tieOutText"], "Reported subtotal: 20000")

        only_16 = run(itemizer([20000.0], mortgage=None, winnings=20000.0, withheld=4800.0), "demo.alp.page2")
        self.assertEqual([p["heading"][:7] for p in only_16.page_parts()], ["Line 16"])
        no_losses = run(itemizer([]), "demo.alp.page3")
        self.assertEqual([p["heading"][:7] for p in no_losses.page_parts()], ["Line 8a"])
        self.assertEqual(no_losses.page_parts()[0]["tieOutText"], "Reported subtotal: 20000")


# --- the guards, on the current Schedule A citizen --------------------------------------------


class _Schemas:
    def validate_declared(self, _finding: dict[str, Any]) -> None:
        return None


FAMILY_8A, FAMILY_16, FAMILY_LISTED = P + "f1098", P + "gambling.losses", P + "schedule-a.items"
BOX1_TOTAL, QUALIFIED = P + "f1098.box1-total", P + "f1098.qualified-interest-total"
BOX1, LOSS, LISTED = P + "f1098.box1-mortgage-interest", P + "gambling.loss", P + "schedule-a.item.amount"


def _rule() -> dict[str, Any]:
    return core_v1.load_content("attachment.schedule-a.json")


def _fake_run(*, line8a: str | None, line16: str | None, mortgage: list[str], losses: list[str], losses_subtotal: str = "0",
              winnings: str | None = "6000", admitted: tuple[str, ...] = (FAMILY_8A, FAMILY_16, FAMILY_LISTED)) -> _Run:
    run_: Any = object.__new__(_Run)
    run_.ctx = SimpleNamespace(
        run_id="demo.run.alp", adoption_pin={"role": "adoption", "id": "demo.package", "version": "v1"}, governance_pins=[],
        parameters={P + "parameter.default-zero": {"values": "0"}},
        family_declarations=[{"id": FAMILY_8A, "member_predicate": {"fact_type": BOX1}}, {"id": FAMILY_16, "member_predicate": {"fact_type": LOSS}},
                             {"id": FAMILY_LISTED, "member_predicate": {"fact_type": LISTED}}],
    )
    run_.schemas = _Schemas()
    symbols = {P + "schedule-a.excess-over-standard": "100", WITHHELD: "0", **dict.fromkeys(OTHER_LINES, "0")}
    for name, value in ((LINE8A, line8a), (BOX1_TOTAL, line8a), (QUALIFIED, line8a), (LINE16, line16), (LOSSES, losses_subtotal if losses else None), (WINNINGS, winnings)):
        if value is not None:
            symbols[name] = value
    if losses or line16 is not None:
        symbols.setdefault(LOSSES, losses_subtotal)
    run_.symbols = symbols
    run_.symbol_pin = {name: (f"finding:{name}", "v1", "input", "assertion") for name in symbols}
    run_.sources = {BOX1: list(mortgage), LOSS: list(losses), LISTED: []}
    run_.source_fids = {BOX1: [f"demo.m.{i}" for i in range(len(mortgage))], LOSS: [f"demo.l.{i}" for i in range(len(losses))], LISTED: []}
    run_.source_finding_versions = {fid: "v1" for ids in run_.source_fids.values() for fid in ids}
    run_.admissions = {family: SimpleNamespace() for family in admitted}
    run_.publications, run_.dispositions, run_.blocked, run_.resolved = [], [], [], set()
    run_.symbol_publisher, run_.live_sources = {}, []
    run_.parsed = ParsedExprs(())
    return cast(_Run, run_)


def _published(run_: _Run) -> dict[str, Any]:
    return cast(dict[str, Any], next(p for p in run_.publications if p.finding["symbol"] == SCHEDULE_A).finding["value"])


class Guards(unittest.TestCase):
    def test_consistent_inputs_publish(self) -> None:
        r = _fake_run(line8a="500", line16="6000", mortgage=["500"], losses=["9000"], losses_subtotal="9000")
        self.assertEqual(r.attempt_attachment(_rule()), "published")
        value = _published(r)
        self.assertEqual([p["part_id"] for p in value["itemizations"]], [PART_8A, PART_16])
        self.assertEqual(dec(value["itemizations"][1]["not_counted"]), 3000)

    def test_an_omitted_part_whose_line_is_nonzero_is_a_tie_out_violation(self) -> None:
        # No Form 1098 statement is recorded, yet line 8a is published nonzero: omission would lose a figure.
        r = _fake_run(line8a="500", line16="0", mortgage=[], losses=[])
        self.assertEqual(r.attempt_attachment(_rule()), "blocked")
        row = r.dispositions[-1]
        self.assertEqual(row["code"], ITEMIZATION_TIE_OUT_VIOLATION)
        self.assertEqual(row["missing"], [f"{PART_8A}:omitted_but_line_present"])

    def test_a_limited_line_that_is_not_the_lesser_of_rows_and_limit_is_a_violation(self) -> None:
        for line16 in ("5000", "9000", "6000.01"):
            with self.subTest(line16=line16):
                r = _fake_run(line8a=None, line16=line16, mortgage=[], losses=["9000"], losses_subtotal="9000")
                self.assertEqual(r.attempt_attachment(_rule()), "blocked")
                self.assertEqual(r.dispositions[-1]["code"], ITEMIZATION_TIE_OUT_VIOLATION)
                self.assertEqual(r.dispositions[-1]["missing"], [f"{PART_16}:{LINE16}"])
        ok = _fake_run(line8a=None, line16="6000", mortgage=[], losses=["9000"], losses_subtotal="9000")
        self.assertEqual(ok.attempt_attachment(_rule()), "published")

    def test_rows_that_do_not_sum_to_their_subtotal_are_still_a_violation(self) -> None:
        r = _fake_run(line8a=None, line16="6000", mortgage=[], losses=["9000"], losses_subtotal="9500")
        self.assertEqual(r.attempt_attachment(_rule()), "blocked")
        self.assertEqual(r.dispositions[-1]["code"], ITEMIZATION_TIE_OUT_VIOLATION)

    def test_an_unreadable_condition_blocks_and_is_never_read_as_omission(self) -> None:
        r = _fake_run(line8a=None, line16=None, mortgage=[], losses=[], winnings=None)
        self.assertEqual(r.attempt_attachment(_rule()), "blocked")
        self.assertEqual((r.dispositions[-1]["code"], r.dispositions[-1]["missing"]), ("DEPENDENCY_ABSENT", [LINE16]))
        r2 = _fake_run(line8a=None, line16="0", mortgage=[], losses=[], admitted=(FAMILY_16, FAMILY_LISTED))
        self.assertEqual(r2.attempt_attachment(_rule()), "blocked")
        self.assertEqual((r2.dispositions[-1]["code"], r2.dispositions[-1]["missing"]), ("DEPENDENCY_ABSENT", [FAMILY_8A]))

    def test_the_scheduling_gate_waits_only_for_what_applies(self) -> None:
        rule = _rule()
        none_yet = _fake_run(line8a=None, line16=None, mortgage=[], losses=[], winnings=None)
        self.assertEqual(none_yet._requires(rule), sorted({P + "schedule-a.excess-over-standard", LINE16}))
        zero = _fake_run(line8a=None, line16="0", mortgage=[], losses=[])
        self.assertEqual(zero._requires(rule), [P + "schedule-a.excess-over-standard"])
        both = _fake_run(line8a="1", line16="2", mortgage=["1"], losses=["2"], losses_subtotal="2")
        self.assertEqual(set(both._requires(rule)), {P + "schedule-a.excess-over-standard", LINE8A, BOX1_TOTAL, QUALIFIED, LINE16, LOSSES, WINNINGS})


# --- the validator's limited-part checks, on the current Schedule A citizen -------------------


@functools.lru_cache(maxsize=None)
def _corpus() -> dict[tuple[str, str], dict[str, Any]]:
    corpus, _ = load_corpus(core_v1.CONTENT)
    return dict(corpus)


@functools.lru_cache(maxsize=None)
def _schedule_a_package() -> str:
    """The current core cut down to Schedule A, the families it itemizes, the rules that publish
    its lines, subtotals and limit, and the bundles declaring their fact types (JSON, so the
    cache cannot be mutated). Validating the whole core takes tens of seconds; every live run
    above does."""
    package = core_v1.package()
    pins = {m["id"]: m for m in package["members"]}
    corpus = _corpus()
    citizen = corpus[(SCHEDULE_A_RULE, pins[SCHEDULE_A_RULE]["version"])]
    symbols: set[str] = set()
    families: set[str] = set()
    for part in citizen["itemizations"]:
        symbols.add(part["tie_out"]["line_symbol"])
        if part["tie_out"].get("limited_to"):
            symbols.add(part["tie_out"]["limited_to"]["symbol"])
        for row_set in part["row_sets"]:
            symbols.add(row_set["subtotal_symbol"])
            families.add(row_set["rows"]["source_family"]["id"])
    keep = {SCHEDULE_A_RULE} | families
    keep |= {m["id"] for m in package["members"] if corpus[(m["id"], m["version"])].get("publishes") in symbols}
    # A subtotal that adds up one result for each statement needs the rule for that result.
    each = {
        read["symbol"] for i in keep for path in corpus[(i, pins[i]["version"])].get("selection", {}).get("paths", [])
        for read in path["reads_subject_results"]
    }
    keep |= {m["id"] for m in package["members"] if corpus[(m["id"], m["version"])].get("publishes") in each}
    fact_types = {corpus[(f, pins[f]["version"])]["member_predicate"]["fact_type"] for f in families}
    keep |= {
        m["id"] for m in package["members"]
        if corpus[(m["id"], m["version"])].get("schema") == "bundle.v1"
        and fact_types & {ft["id"] for ft in corpus[(m["id"], m["version"])]["fact_types"]}
    }
    return json.dumps({
        **package,
        "members": [m for m in package["members"] if m["id"] in keep],
        "entrypoints": [{"id": SCHEDULE_A_RULE, "version": pins[SCHEDULE_A_RULE]["version"]}],
    })


def _attachment_issue_codes(mutate: Any = None, *others: tuple[str, Any]) -> set[str]:
    """``others`` changes other members too, each by its id."""
    package = json.loads(_schedule_a_package())
    corpus = dict(_corpus())
    pin = next(m for m in package["members"] if m["id"] == SCHEDULE_A_RULE)
    citizen = copy.deepcopy(corpus[(pin["id"], pin["version"])])
    if mutate is not None:
        mutate(citizen)
    corpus[(pin["id"], pin["version"])] = citizen
    for name, change in others:
        corpus[(name, "v1")] = copy.deepcopy(corpus[(name, "v1")])
        change(corpus[(name, "v1")])
    result = validate_package(package, corpus, DerivationSchemas(), None)
    return {issue.code for issue in result.issues if issue.code.startswith("ATTACHMENT_")}


def _sixteen(citizen: dict[str, Any]) -> dict[str, Any]:
    return cast(dict[str, Any], next(p for p in citizen["itemizations"] if p["part_id"] == PART_16))


class ValidatorChecks(unittest.TestCase):
    def test_the_current_schedule_a_has_no_attachment_issues(self) -> None:
        self.assertEqual(_attachment_issue_codes(), set())

    def test_a_nonexistent_limit_symbol_is_refused(self) -> None:
        def mutate(citizen: dict[str, Any]) -> None:
            _sixteen(citizen)["tie_out"]["limited_to"]["symbol"] = "demo.no-such-symbol"
        self.assertIn("ATTACHMENT_LIMIT_SYMBOL_ABSENT", _attachment_issue_codes(mutate))

    def test_a_limit_equal_to_the_line_is_refused(self) -> None:
        def mutate(citizen: dict[str, Any]) -> None:
            part = _sixteen(citizen)
            part["tie_out"]["limited_to"]["symbol"] = part["tie_out"]["line_symbol"]
        self.assertIn("ATTACHMENT_LIMIT_SYMBOL_ABSENT", _attachment_issue_codes(mutate))

    def test_line_nonzero_on_an_unpublished_line_is_refused(self) -> None:
        def mutate(citizen: dict[str, Any]) -> None:
            part = _sixteen(citizen)
            part["tie_out"]["line_symbol"] = "demo.unpublished-line"
            del part["tie_out"]["limited_to"]
        self.assertIn("ATTACHMENT_LINE_AUTHORITY_MISMATCH", _attachment_issue_codes(mutate))

    def test_dropping_limited_to_leaves_a_line_that_is_not_the_family_subtotal(self) -> None:
        def mutate(citizen: dict[str, Any]) -> None:
            del _sixteen(citizen)["tie_out"]["limited_to"]
        self.assertIn("ATTACHMENT_LINE_AUTHORITY_MISMATCH", _attachment_issue_codes(mutate))

    def test_another_box_needs_a_limit_and_a_subtotal_of_exactly_that_box(self) -> None:
        def points(citizen: dict[str, Any]) -> dict[str, Any]:
            return cast(dict[str, Any], next(p for p in citizen["itemizations"] if p["part_id"] == "line-8a-points"))

        def no_limit(citizen: dict[str, Any]) -> None:
            del points(citizen)["tie_out"]["limited_to"]

        def other_subtotal(citizen: dict[str, Any]) -> None:
            points(citizen)["row_sets"][0]["subtotal_symbol"] = P + "f1098.most-points-total"

        def other_box(citizen: dict[str, Any]) -> None:
            points(citizen)["row_sets"][0]["rows"]["member_fact_type"]["id"] = P + "f1098.box5-mortgage-insurance"

        for mutate in (no_limit, other_subtotal, other_box):
            with self.subTest(mutate.__name__):
                self.assertIn("ATTACHMENT_ROW_MEMBER_MISMATCH", _attachment_issue_codes(mutate))

    def test_another_box_needs_one_result_for_every_statement(self) -> None:
        each, total = P + "rule.f1098.statement-points", P + "rule.f1098.points-subtotal"

        def box(name: str) -> tuple[Any, tuple[str, Any]]:
            def rows(citizen: dict[str, Any]) -> None:
                part = next(p for p in citizen["itemizations"] if p["part_id"] == "line-8a-points")
                part["row_sets"][0]["rows"]["member_fact_type"]["id"] = P + name

            def result(rule: dict[str, Any]) -> None:
                rule["requires"], rule["value"]["name"] = [P + name], P + name
            return rows, (each, result)

        def never(rule: dict[str, Any]) -> None:
            rule["when"] = False

        def other_activity(rule: dict[str, Any]) -> None:
            rule["selection"]["paths"][0]["activity"]["member_fact_types"][0]["id"] = P + "f1098.box5-mortgage-insurance"

        def other_default(rule: dict[str, Any]) -> None:
            rule["selection"]["default"]["value"] = 100

        def no_selection(rule: dict[str, Any]) -> None:
            del rule["selection"]

        cases = {
            "a date": box("f1098.box3-origination-date"), "a listed deduction": box("schedule-a.item.amount"),
            "never runs": (None, (each, never)), "other activity": (None, (total, other_activity)),
            "other default": (None, (total, other_default)), "no selection": (None, (total, no_selection)),
        }
        for name, (mutate, change) in cases.items():
            with self.subTest(name):
                self.assertIn("ATTACHMENT_ROW_MEMBER_MISMATCH", _attachment_issue_codes(mutate, change))


if __name__ == "__main__":
    unittest.main()
