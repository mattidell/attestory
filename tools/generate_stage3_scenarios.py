"""Generate the synthetic Stage 3 walkthrough workspaces, or check them with --check.

Each scenario is a person's own record: the statements they received and the
answers no standing default may supply (filing status, dependents, elections,
amounts). The person sets nothing about assumptions, so everything else is
assumed by default and shows in the page's assumption tree. ``packages/sample_data/stage3/README.md``
says what each one is for.

    python3 tools/generate_stage3_scenarios.py                 write the workspaces
    python3 tools/generate_stage3_scenarios.py --check         fail if one is stale
    python3 tools/generate_stage3_scenarios.py --pages DIR     also render each page

``posture_demos`` builds the posture lists of the reference corpus from the
same returns. Synthetic ``demo.*`` data only.
"""

from __future__ import annotations

import argparse
import copy
import json
from functools import cache
from pathlib import Path
import sys
import tempfile
from typing import Any, Callable, Mapping

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from packages.kernel.facts import fact_id_for
from tools import reference_outputs as ro

OUT = Path("packages/sample_data/stage3")
P = "tax.us.2025."
SCOPE = {"subject": "demo.primary", "tax-year": "2025"}
Json = dict[str, Any]
Keys = Mapping[str, str]


@cache
def _declared() -> dict[str, tuple[str, Json]]:
    """Fact type id -> the bundle that declares it and its declaration."""
    members = {m["id"]: m["version"] for m in ro.current_package()["members"] if m["role"] == "fact-type-bundle"}
    return {
        fact_type["id"]: (bundle_id, fact_type)
        for (bundle_id, version), body in ro._bundle_bodies().items() if members.get(bundle_id) == version
        for fact_type in body["fact_types"]
    }


class Return:
    """One person's record as version-free acts, in the order they were recorded."""

    def __init__(self) -> None:
        self.acts: list[Json] = []
        self._bundles: set[str] = set()
        self._horizons: dict[str, int] = {}

    def person(self) -> Json:
        return {"bundles": sorted(self._bundles), "acts": copy.deepcopy(self.acts)}

    def _act(self, name: str, kind: str, payload: Json) -> None:
        self.acts.append({"act_id": f"demo.stage3.{name}", "kind": kind, "payload": payload})

    def _finding(self, fact: str, keys: Keys, value: Any) -> Json:
        bundle, declaration = _declared()[fact]
        self._bundles.add(bundle)
        filled = {"tax-year": "2025", **keys}
        return {
            "id": f"demo.stage3.finding.{len(self.acts):03d}", "value": value, "evidence_ids": [],
            "basis": "elective" if declaration["nature"] == "elective" else "attested",
            "fact_id": fact_id_for(fact, tuple((k["name"], filled[k["name"]]) for k in declaration["identity_keys"])),
        }

    def entity(self, name: str, kind: str, label: str) -> str:
        ident = f"demo.stage3.{name}"
        self._act(f"{name}.entity", "entity-introduced", {"entity": {
            "schema": "entity.v1", "id": ident, "kind": f"tax.us.{kind}", "label": label}})
        return ident

    def answer(self, fact: str, value: Any, keys: Keys = {}, *, prefix: str = P) -> None:
        finding = self._finding(prefix + fact, keys, value)
        self._act(f"answer.{len(self.acts):03d}", "assertion", {"finding": finding})

    def answers(self, area: str, value: Any, *facts: str) -> None:
        for fact in facts:
            self.answer(area + fact, value)

    def _open(self, family: str) -> str:
        horizon = f"demo.stage3.{family}.h0"
        self._horizons[family] = 0
        self._act(f"{family}.genesis", "horizon-genesis", {
            "family": {"id": P + family}, "scope": SCOPE, "horizon_id": horizon})
        return horizon

    def member(self, family: str, fact: str, keys: Keys, value: Any) -> None:
        if family not in self._horizons:
            self._open(family)
        before = self._horizons[family]
        self._horizons[family] = before + 1
        self._act(f"{family}.member.{before + 1}", "member-transition", {
            "family": {"id": P + family}, "scope": SCOPE,
            "member": {"action": "assert", "finding": self._finding(P + fact, keys, value)},
            "successor": {"id": f"demo.stage3.{family}.h{before + 1}", "predecessor": f"demo.stage3.{family}.h{before}"},
        })

    def none(self, family: str) -> None:
        """Say that a family is complete and empty."""
        self.answer(f"{family}.source-closure", True, {"family-horizon": self._open(family)})

    def postures(self, *, ordinary: Mapping[str, str] = {}) -> None:
        """Turn both postures on, with any topic override of ordinary defaults."""
        for posture, overrides in (("ordinary-defaults", ordinary), ("source-completeness", {})):
            self.answer(f"posture.{posture}", {"default": "on", "overrides": [
                {"scope": scope, "value": value} for scope, value in sorted(overrides.items())]})


def _wages(r: Return, wages: int, withheld: int) -> None:
    keys = {"employer": r.entity("employer", "employer", "Demo Workshop"),
            "w2-slip": r.entity("w2", "w2-slip", "Demo Workshop W-2")}
    r.member("w2", "w2.box1-wages", keys, wages)
    r.member("w2-box2", "w2.box2-withholding", keys, withheld)


def _interest(r: Return) -> None:
    keys = {"payer": r.entity("bank", "interest-payer", "Demo Savings Bank"),
            "statement": r.entity("1099int", "1099int-statement", "Demo Savings Bank 1099-INT")}
    r.member("f1099int.b1", "f1099int.box1-interest", keys, 340)
    r.member("f1099int.b4", "f1099int.box4-withholding", keys, 0)


def _student_loan(r: Return) -> None:
    keys = {"lender": r.entity("lender", "student-loan-lender", "Demo Student Loans"),
            "statement": r.entity("1098e", "1098e-statement", "Demo Student Loans 1098-E")}
    r.answer("f1098e.box2-checked-authority", False, keys)
    r.member("f1098e.1", "f1098e.box1-student-loan-interest", keys, 1150)


def _covered(proceeds: int, basis: int, long_term: str) -> Json:
    return {
        "proceeds": proceeds, "basis": basis, "long_term": long_term, "covered_security": "yes",
        "basis_reported_to_irs": "yes", "box_1f_market_discount": "no", "box_1g_wash_sale_adjustment": "no",
        "ordinary_indicated": "no", "qof_indicated": "no", "collectibles_or_special_rate": "no",
        "taxpayer_side_adjustment": "no",
    }


def _sales(r: Return) -> None:
    """Two covered sales, and one whose basis was not reported, so Form 8949 is needed."""
    broker = r.entity("broker", "f1099b-broker", "Demo Brokerage")
    statement = r.entity("1099b", "f1099b-statement", "Demo Brokerage 1099-B")
    for name, label, family, value in (
        ("sale-1", "Demo index fund, held over a year", "f1099b.covered-lt", _covered(9400, 6100, "yes")),
        ("sale-2", "Demo stock, held four months", "f1099b.covered-st", _covered(2300, 2900, "no")),
        ("sale-3", "Demo shares bought in 2008", "f1099b.noncovered-lt", {
            "proceeds": 5000, "basis": 3200, "basis_reported_to_irs": "no", "long_term": "yes", "wash_disallowed": 0}),
    ):
        transaction = r.entity(name, "f1099b-transaction", label)
        r.member(family, f"{family}-txn", {"broker": broker, "statement": statement, "transaction": transaction}, value)
    r.answer("f1099b.statement-box4-withholding-reported", "no", {"statement": statement})


def _mortgage(r: Return) -> tuple[Json, Json]:
    """One Form 1098 linked to its borrowing. Returns the statement's and the borrowing's keys."""
    statement = {"payer": r.entity("mortgage-lender", "mortgage-lender", "Demo Home Loans"),
                 "statement": r.entity("1098", "1098-statement", "Demo Home Loans 1098")}
    r.member("f1098", "f1098.box1-mortgage-interest", statement, 21400)
    for fact, value in (
        ("box2-outstanding-principal", 385000), ("box3-origination-date", "2021-05-14"),
        ("box4-overpaid-refund", 0), ("box5-mortgage-insurance", 0), ("box6-points", 0), ("box11-other", 0),
        ("filing-unit-owns-home", "yes"), ("shared-main-home", "yes"), ("home-is-collateral", "yes"),
        ("paid-the-interest", "yes"), ("what-the-money-paid-for", "bought-the-home"),
    ):
        r.answer(f"f1098.{fact}", value, statement)
    borrowing = {"borrowing": r.entity("home-loan", "mortgage-borrowing-reference", "Demo home loan")}
    r.answer("mortgage.continuing-borrowing", "yes", borrowing)
    r.answer("f1098.borrowing-year-ceiling", 395000, borrowing)
    r.answer("mortgage.other-secured-home-debt", "no", borrowing)
    r.answer("f1098.borrowing-inclusion", "affirmed", {**statement, **borrowing})
    r.answers("schedule-a-boundary.", "yes", *(f"no-{kind}-declared" for kind in (
        "medical", "salt", "other-interest", "investment-interest", "charitable", "casualty-theft",
        "gambling-other", "other-line16")))
    return statement, borrowing


def _about_the_person(r: Return) -> None:
    """What no standing default supplies for a single filer with no dependents."""
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", "single")
    r.answers("taxpayer-", False, "over-65", "blind")
    r.answer("standard-deduction.can-be-claimed-as-dependent", "no")
    for roster in ("ctc.child", "eic.child", "odc.child", "odc.relative"):
        r.none(f"{roster}-roster")
    r.answer("ctc.no-other-dependent", "yes")
    r.answer("odc.taxpayer-tin", "yes")
    r.answer("payments.estimated-and-prior-year-applied", 0)
    r.answer("payments.overpayment-applied-to-2026", 0)
    r.answer("direct-ftc.election", "no")
    r.answer("ss-benefits-scope.no-lump-sum-election", "yes")


def _wages_interest_student_loan(*, itemized: int | None = None, ordinary: Mapping[str, str] = {}) -> Return:
    r = Return()
    _wages(r, 62000, 6100)
    _interest(r)
    _student_loan(r)
    _about_the_person(r)
    r.postures(ordinary=ordinary)
    if itemized is not None:
        r.answer("deductions.itemized", itemized)
    return r


def _sales_mortgage() -> Return:
    r = Return()
    _wages(r, 118000, 16800)
    _sales(r)
    _mortgage(r)
    _about_the_person(r)
    r.postures()
    return r


def _cosigned_mortgage(*, shared_answer: str | None = None) -> Return:
    r = Return()
    _wages(r, 118000, 16800)
    statement, borrowing = _mortgage(r)
    _about_the_person(r)
    r.postures()
    r.answer("f1098.no-one-else-owes-it", "no", statement)
    if shared_answer is not None:
        r.answer("mortgage.shared-no-one-else-owes-it", shared_answer, borrowing)
    return r


SCENARIOS: dict[str, Callable[[], Return]] = {
    "wages-interest-student-loan": _wages_interest_student_loan,
    "sales-mortgage": _sales_mortgage,
    "exception-itemized": lambda: _wages_interest_student_loan(itemized=17900),
    "exception-cosigned-mortgage": _cosigned_mortgage,
}


def _is_setting(act: Json) -> bool:
    finding = act["payload"].get("finding") or {}
    return str(finding.get("fact_id")).startswith(f"{P}posture.")


def scenario_acts(name: str, *, record_settings: bool = False) -> list[Json]:
    """The runnable log of one scenario on the checked-out core.

    ``record_settings`` keeps the assumption settings the return builder records
    explicitly; without them the package's own defaults decide.
    """
    person = SCENARIOS[name]().person()
    if not record_settings:
        person["acts"] = [act for act in person["acts"] if not _is_setting(act)]
        person["bundles"].remove(f"{P}workspace-posture.vocabulary")
    return ro.materialize(person, record_settings=record_settings)


def _posture_closed_family() -> list[Json]:
    """Wages of 50,000 on the corpus's usual ordinary defaults, with Form 1099-INT box 1 closed by the posture alone."""
    person = copy.deepcopy(ro.load_inputs()["demo/coverage/wages-50000"])
    closure = f"{P}f1099int.b1.source-closure|"
    kept = [a for a in person["acts"] if not str((a["payload"].get("finding") or {}).get("fact_id")).startswith(closure)]
    if len(kept) != len(person["acts"]) - 1:
        raise RuntimeError("the source return must close Form 1099-INT box 1 once")
    posture = f"{P}posture.source-completeness"
    kept.append({"act_id": "demo.stage3.closed-family", "kind": "assertion", "payload": {"finding": {
        "id": "demo.stage3.closed-family.finding", "fact_id": f"{posture}|tax-year=2025",
        "value": {"default": "off", "overrides": [{"scope": f"{P}f1099int.b1", "value": "on"}]},
        "basis": "attested", "evidence_ids": [],
    }}})
    return ro.materialize({"bundles": [*person["bundles"], _declared()[posture][0]], "acts": kept})


def posture_demos() -> dict[str, list[Json]]:
    """Prepared lists for ``reference_outputs.add``: the corpus with a posture on."""
    lists = {f"demo/posture/{name}": scenario_acts(name, record_settings=True) for name in SCENARIOS}
    lists["demo/posture/topic-override"] = ro.materialize(
        _wages_interest_student_loan(ordinary={"student-loan-interest": "off"}).person())
    lists["demo/posture/layer-conflict"] = ro.materialize(_cosigned_mortgage(shared_answer="yes").person())
    lists["demo/posture/closed-family"] = _posture_closed_family()
    return lists


def rendered() -> dict[Path, bytes]:
    """Every generated log, as ``tools/republish_core.py`` writes act logs."""
    return {
        OUT / name / "workspace/acts.jsonl": b"".join(
            json.dumps(act, sort_keys=True, separators=(",", ":")).encode() + b"\n" for act in scenario_acts(name))
        for name in SCENARIOS
    }


def page(name: str) -> bytes:
    """Run one scenario through the live coordinator and render the product page."""
    from packages.derivation.live import live_coordinate_run
    from packages.derivation.live_session import _render_page
    from packages.derivation.live_workspace import WorkspaceCapability

    acts = scenario_acts(name)
    with tempfile.TemporaryDirectory() as tmp:
        capability = WorkspaceCapability(Path(tmp) / "L")
        outcome = live_coordinate_run(
            capability, repo_root=REPO, authoritative_acts=acts, workspace_revision=len(acts),
            run_scope=ro.RUN_SCOPE, scope_user=ro.SCOPE_USER, request={"schema": "run-request.v1"},
            run_id=f"demo.stage3.{name}", governance_pins=[], surface=ro.current_surface(), output_name="out.json",
        )
        if outcome.refusal is not None or outcome.presentation_path is None:
            raise RuntimeError(f"{name}: the run did not produce a page")
        return _render_page(REPO, capability, outcome.presentation_path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="report stale workspaces without writing them")
    parser.add_argument("--pages", type=Path, metavar="DIR", help="render each scenario's page into DIR")
    args = parser.parse_args()
    stale = [path for path, body in rendered().items()
             if not (REPO / path).exists() or (REPO / path).read_bytes() != body]
    for path in stale:
        print(path)
        if not args.check:
            (REPO / path).parent.mkdir(parents=True, exist_ok=True)
            (REPO / path).write_bytes(rendered()[path])
    if args.pages:
        args.pages.mkdir(parents=True, exist_ok=True)
        for name in SCENARIOS:
            (args.pages / f"{name}.html").write_bytes(page(name))
    return int(args.check and bool(stale))


if __name__ == "__main__":
    sys.exit(main())
