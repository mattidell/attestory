"""Complete returns on the current core, and the runner that drives them.

Why this exists: lines 2a (Form 1099-INT box 8, Form 1099-DIV box 12), Schedule 8812
line 21 (W-2 boxes 4 and 6) and Schedule 1 line 21 (Form 1098-E) had no committed return
that reaches them on a current core. The old harnesses sit on pre-v59 bases that stop at
the Social Security chain, and a box 8 / box 12 / Form 1098-E member needs companion facts
the current-core base does not record. Each adder here takes a complete, unblocked
current-core return and records one family the way a filer does: the statement entities
are introduced, the same-statement companions are asserted, each amount is a
member-transition advancing the family horizon, and the family closure is attested at the
horizon that results.

Every adder documents what it asserts. Synthetic ``demo.*`` data only; test code only.
"""

from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Mapping, Sequence

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.production_resolver import PublicationSurface
from packages.kernel.facts import fact_id_for
from packages.kernel.findings import FindingModelError
from tests import core_v1
from tests import test_collect_closure as cc
from tests import test_other_dependents_credit_track1 as odc
from tests import test_w2g_gambling as w2g
from tests.test_w2g_gambling import _set_answer
from tests.test_form_1099_withholding import (
    YEAR,
    _add,
    _assert,
    _close,
    _introduce,
    _social_security_withholding,
    _unemployment_withholding,
)
from tests.test_form_1099_k_income import _handover
from tests.test_refund_or_amount_owed_track1 import _act, _attested, _elective, _finish, _load
from tests.test_withholding_closure import _drop_repeat_genesis, _horizons, _strip_closure

ROOT = Path(__file__).resolve().parents[2]
CONTENT = core_v1.CONTENT
RELEASE_DIR = core_v1.RELEASE_DIR

# The current core (Stage 2A squashed every earlier core into v1).
PACKAGE = core_v1.PACKAGE
PACKAGE_VERSION = core_v1.PACKAGE_VERSION
RELEASE = core_v1.RELEASE
RELEASE_VERSION = core_v1.RELEASE_VERSION
SURFACE: PublicationSurface = core_v1.SURFACE

P = "tax.us.2025."
USER = "demo.user.filer-1"

LINE2A = P + "tax-exempt-interest.line2a-total"
SCH8812_LINE21 = P + "ctc.sch8812.line-21"
SCH1_LINE21 = P + "schedule1.line21-sli-deduction"
BOX8_SUBTOTAL = P + "interest.b8-tax-exempt-subtotal"
BOX12_SUBTOTAL = P + "dividends.12-subtotal"

LINE2A_NO_INT_SCOPE = P + "line2a-scope.no-f1099int-tax-exempt"
BOX2_COMPANION = P + "f1098e.box2-checked-authority"
BOX7_COUNTRY_COMPANION = P + "f1099div.box8-country-companion"
BOX7_ORDINARY_COMPANION = P + "f1099div.box1a-ordinary"
DIRECT_FTC_ELECTION = P + "direct-ftc.election"
SCH3_LINE1 = P + "schedule3.line1-direct-ftc"
SLI_WITNESSES = tuple(
    P + "f1098e." + token for token in (
        "no-related-person-interest",
        "no-qualified-employer-plan-interest",
        "no-non-qualified-loan-component",
        "no-employer-educational-assistance-interest",
        "no-qtp-earnings-used",
    )
)

# The dependent tie-breaker answers each child needs: another person could claim the child
# (the child also lived with a grandparent), no multiple other claimants, the filer is the parent.
_TIE_BREAKER_ANSWERS = {
    "another-could-claim": "yes", "multiple-other-claimants": "no",
    "filer-is-parent": "yes", "other-is-parent": "no",
}

W2_EMPLOYER = "demo.cgd.t2.employer"
W2_SLIP = "demo.cgd.t2.w2"


# --- running ---------------------------------------------------------------------------


@dataclass
class CurrentRun:
    """One run on the current core: every published finding by symbol, and the blocked rows."""

    pubs: dict[str, dict[str, Any]]
    blocked: list[dict[str, Any]]

    def value(self, symbol: str) -> Decimal | None:
        return Decimal(str(self.pubs[symbol]["value"])) if symbol in self.pubs else None

    def blocked_names(self) -> set[tuple[str, str]]:
        """(rule name without the tax prefix, code) for every blocked row."""
        return {(str(r.get("artifact_id", "")).replace(P, ""), str(r.get("code"))) for r in self.blocked}


def run_current_core(acts: list[dict[str, object]], run_id: str, *, core: str = "v1") -> CurrentRun:
    """Adopts the current core on ``acts`` and runs them through ``live_coordinate_run``.

    ``core`` is accepted for callers that named a removed core; every run is on the current one.

    Does not change ``acts``. A recorded member that contradicts a base declaration is a
    defect in the return, not something to repair here: it raises ``AssertionError`` naming the
    declaration, and the adder that records the member should have changed that answer.
    """
    try:
        return _run_once(acts, run_id, core)
    except FindingModelError as exc:
        found = re.search(r"contradiction: (\S+) is currently", str(exc))
        if not found:
            raise
        raise AssertionError(
            f"{run_id}: a recorded member contradicts the base declaration {found.group(1)}; "
            "the adder that records the member must change that answer (as add_tax_exempt_interest_1099int "
            "does for the line 2a scope answer)"
        ) from exc


def finished_acts(acts: list[dict[str, object]], note: str, *, core: str = "v1",
                  package: Path | None = None, version: str | None = None) -> list[dict[str, object]]:
    """``acts`` upgraded to the current core, with its adoption and the hand-over appended.

    ``core``, ``package`` and ``version`` are accepted for callers that named a removed core.
    A family opened twice keeps its later chain (``_drop_repeat_genesis``).
    """
    del core, package, version
    finished = _finish(
        _drop_repeat_genesis(copy.deepcopy(acts)), package_path=PACKAGE, package_version=PACKAGE_VERSION,
        release_path=RELEASE, release_version=RELEASE_VERSION, note=note,
    )
    return _handover(finished, surface=SURFACE, reconfirm=True)


def _run_once(acts: list[dict[str, object]], run_id: str, core: str = "v1") -> CurrentRun:
    finished = finished_acts(acts, run_id, core=core)
    surface = SURFACE
    with TemporaryDirectory() as tmp:
        outcome = live_coordinate_run(
            WorkspaceCapability(Path(tmp) / "L"),
            repo_root=ROOT,
            authoritative_acts=finished,
            workspace_revision=len(finished),
            run_scope={"jurisdiction": "us", "year": YEAR},
            scope_user=USER,
            request={"schema": "run-request.v1"},
            run_id=run_id,
            governance_pins=[],
            surface=surface,
            output_name="out.json",
        )
        if outcome.refusal is not None:
            raise AssertionError(f"{run_id} refused: {outcome.refusal.reason} {outcome.refusal.detail}")
        pubs = {str(p.finding["symbol"]): p.finding for p in outcome.publications or ()}
        blocked: list[dict[str, Any]] = []
        if outcome.output_path is not None:
            report = json.loads(outcome.output_path.read_text(encoding="utf-8"))
            blocked = [r for r in report.get("dispositions", []) if r.get("disposition") == "blocked"]
    return CurrentRun(pubs, blocked)


# --- recording -------------------------------------------------------------------------


def _record_members(
    acts: list[dict[str, object]],
    family: str,
    amounts: Sequence[float],
    *,
    tag: str,
    companions: Sequence[tuple[str, object]] = (),
    entities: Mapping[str, str] | None = None,
) -> list[dict[str, object]]:
    """One member per amount of ``family`` by member-transition, the family closed after the last.

    Before each member, ``companions`` ((fact type, value) pairs) are asserted on the member's
    own entities (the kernel checks a companion's presence before the member touches). When
    ``entities`` names an entity per identity key, those existing entities are used instead of
    introducing new ones (a W-2 slip already in the base). Any closure the base holds for the
    family is withdrawn first and re-attested at the final horizon.
    """
    families, mappings, fact_types, _ = cc._package_index()
    fam, mapping = families[family], mappings[family]
    ftype = fact_types[fam["member_predicate"]["fact_type"]]
    closure_type = mapping["closure_fact_type"]["id"]
    if any(f'"demo.ccr.{tag}0.' in json.dumps(a["payload"]) for a in acts):
        raise AssertionError(
            f"{family} was already recorded by this helper (tag {tag!r}): give all amounts in one call")
    out = _strip_closure(copy.deepcopy(acts), closure_type)
    cc._adopt(out, ftype["id"])
    cc._adopt(out, closure_type)
    for companion, _ in companions:
        cc._adopt(out, companion)
    horizons = _horizons(out, family)
    if not horizons:
        genesis = f"demo.ccr.{tag}.g0"
        _add(out, "horizon-genesis", {"family": {"id": family, "version": fam["version"]},
                                      "scope": {"tax-year": YEAR, "subject": "demo.primary"}, "horizon_id": genesis})
        horizons = [genesis]
    head = horizons[-1]
    for i, amount in enumerate(amounts):
        declared: list[tuple[str, str]] = []
        for key in ftype["identity_keys"]:
            if key["kind"] == "entity":
                if entities is not None and key["name"] in entities:
                    declared.append((key["name"], entities[key["name"]]))
                else:
                    eid = f"demo.ccr.{tag}{i}.{key['name']}"
                    _introduce(out, eid, key["entity_kind"])
                    declared.append((key["name"], eid))
            else:
                declared.append((key["name"], key["values"][0]))
        keys = tuple(d for d in declared if d[0] != "tax-year")
        for j, (companion, value) in enumerate(companions):
            _assert(out, f"demo.ccr.{tag}{i}.companion{j}", companion, keys, value)
        successor = f"demo.ccr.{tag}{i}.h1"
        _add(out, "member-transition", {
            "family": {"id": family, "version": fam["version"]},
            "scope": {"tax-year": YEAR, "subject": "demo.primary"},
            "member": {"action": "assert",
                       "finding": _attested(f"demo.ccr.{tag}{i}.member", fact_id_for(ftype["id"], tuple(declared)), amount)},
            "successor": {"id": successor, "predecessor": head},
        })
        head = successor
    _close(out, closure_type, head, f"demo.ccr.{tag}.closure")
    return _renumbered(out)


def _renumbered(acts: list[dict[str, object]]) -> list[dict[str, object]]:
    """``acts`` with unique act ids and ``committed_against`` equal to each act's position.

    Withdrawing a closure removes an act, so the next appended act would reuse an id the log
    still holds (a workspace log refuses a duplicate). The first holder keeps its id.
    """
    seen: set[str] = set()
    for index, act in enumerate(acts):
        act_id = str(act["act_id"])
        if act_id in seen:
            act_id = f"{act_id}.ccr{index}"
            act["act_id"] = act_id
        seen.add(act_id)
        act["committed_against"] = index
    return acts


# --- the returns -----------------------------------------------------------------------


def _states(acts: Sequence[Mapping[str, Any]], fact_type: str) -> bool:
    prefix = fact_type + "|"
    for act in acts:
        payload = act.get("payload")
        finding = payload.get("finding") if isinstance(payload, dict) else None
        if isinstance(finding, dict) and str(finding.get("fact_id", "")).startswith(prefix):
            return True
    return False


def state_taxpayer_facts(
    acts: list[dict[str, object]], *, core: str | None = None,
) -> list[dict[str, object]]:
    """Record the taxpayer's age and blindness as false when opted in and unstated.

    On core v1 these two bindings are required, so a return that does not state
    them blocks. Callers that omit ``core`` get ``acts`` back unchanged; passing
    ``core="v1"`` (or the legacy opt-in ``"v88"``) states any missing fact as
    ``False``. A fact the list already states is left as recorded. Does not
    state the spouse's facts or the separate-return condition.
    """
    if core not in ("v1", "v88"):
        return acts
    missing = [
        (fact, tag)
        for fact, tag in (
            (P + "taxpayer-over-65", "taxpayer-age"),
            (P + "taxpayer-blind", "taxpayer-blind"),
        )
        if not _states(acts, fact)
    ]
    if not missing:
        return acts
    out = copy.deepcopy(acts)
    for fact, tag in missing:
        _assert(out, f"demo.ccr.{tag}", fact, (), False)
    return _renumbered(out)


def base_return(*, core: str | None = None) -> list[dict[str, object]]:
    """A complete return on the current core with no statement of any family.

    Single filer, wages 50,000 and 4,500 withheld on one W-2, standard deduction, no
    dependents; every closure and absence answer the current core asks is given, so a run
    publishes the bottom line (Form 1040 line 34) with no blocked rule.
    ``core="v1"`` (or legacy ``"v88"``) also states the taxpayer's two facts false.
    Callers that omit ``core`` get the same act list as before.
    Asserts: ``test_base_return_publishes_with_nothing_blocked``.
    """
    acts = w2g._w2g_return([])
    acts.append(_act(len(acts), "assertion", {"finding": _attested(
        "demo.ccr.no-other-part1-credits", f"{P}schedule3-scope.no-other-part1-credits|tax-year={YEAR}", "yes")}))
    return state_taxpayer_facts(acts, core=core)


def add_tax_exempt_interest_1099int(acts: list[dict[str, object]], amounts: Sequence[float]) -> list[dict[str, object]]:
    """Form 1099-INT box 8 statements, one per amount, each with its box 9 companion.

    Box 9 (specified private activity bond interest) is recorded as absent (null) on each
    statement, the only values the fact type admits besides zero. The box 8 family is closed
    after the last statement. The base's line 2a scope answer "no Form 1099-INT tax-exempt
    interest" is changed to "no" (it is the filer's own answer, contradicted by the statements),
    which selects the route that reads the box 8 subtotal. Reaches Form 1040 line 2a. Each
    statement also has a box 4 answer of 0 (``_pair_box4``).

    All amounts go in one call: a second call on the same return raises ``AssertionError``.
    Does not change ``acts``; returns a new act list.
    """
    acts = copy.deepcopy(acts)
    _set_answer(acts, LINE2A_NO_INT_SCOPE, "no")
    acts = _record_members(acts, P + "f1099int.b8", amounts, tag="b8")
    acts = _pair_zero(acts, P + "f1099int.b9", tag="b8", suffix="p", count=len(amounts))
    return _pair_box4(acts, P + "f1099int.b4", tag="b8", count=len(amounts))


def add_exempt_interest_dividends_1099div(acts: list[dict[str, object]], amounts: Sequence[float]) -> list[dict[str, object]]:
    """Form 1099-DIV box 12 statements, one per amount, each with its box 13 companion.

    Box 13 is recorded as absent (null) on each statement. The box 12 family is closed after
    the last statement. Reaches Form 1040 line 2a through the box 12 subtotal. Each statement
    also has a box 4 answer of 0 (``_pair_box4``).

    All amounts go in one call: a second call on the same return raises ``AssertionError``.
    Does not change ``acts``; returns a new act list.
    """
    acts = _record_members(acts, P + "f1099div.12", amounts, tag="b12")
    acts = _pair_zero(acts, P + "f1099div.13", tag="b12", suffix="p", count=len(amounts))
    return _pair_box4(acts, P + "f1099div.b4", tag="b12", count=len(amounts))


def add_foreign_tax_1099div(acts: list[dict[str, object]], amounts: Sequence[float]) -> list[dict[str, object]]:
    """Form 1099-DIV box 7 statements, one per amount of foreign tax paid.

    Each statement carries its box 8 country companion ("FR") and a box 1a ordinary dividend
    of 100.00, both asserted on the statement's own entities. The base's direct foreign tax
    credit election is set to "yes" (a foreign-tax return must elect to be complete; the
    scope answers the base already gives are kept). The box 7 family is closed after the
    last statement. Reaches Schedule 3 line 1 through the box 7 subtotal. Each statement also
    has a box 4 answer of 0 (``_pair_box4``).

    All amounts go in one call: a second call on the same return raises ``AssertionError``.
    Does not change ``acts``; returns a new act list.
    """
    acts = copy.deepcopy(acts)
    prefix = DIRECT_FTC_ELECTION + "|"
    acts = [a for a in acts if not str(_finding_of(a).get("fact_id", "")).startswith(prefix)]
    acts.append(_act(len(acts), "assertion", {
        "finding": _elective("demo.ccr.b7.election", f"{DIRECT_FTC_ELECTION}|tax-year={YEAR}", "yes")}))
    acts = _record_members(
        acts, P + "f1099div.7", amounts, tag="b7",
        companions=[(BOX7_COUNTRY_COMPANION, "FR"), (BOX7_ORDINARY_COMPANION, 100.0)])
    return _pair_box4(acts, P + "f1099div.b4", tag="b7", count=len(amounts))


def _pair_box4(acts: list[dict[str, object]], family: str, *, tag: str, count: int) -> list[dict[str, object]]:
    """A box 4 (federal income tax withheld) answer of 0 on each statement ``tag`` recorded.

    The current core pairs every Form 1099-INT and 1099-DIV statement with its box 4 answer;
    without one, line 25b waits. The box 4 family is re-closed after the last answer.
    """
    return _pair_zero(acts, family, tag=tag, suffix="w", count=count)


def _pair_zero(acts: list[dict[str, object]], family: str, *, tag: str, suffix: str, count: int) -> list[dict[str, object]]:
    """A box recorded as 0 on each statement ``tag`` recorded, its family closed after the last."""
    for i in range(count):
        statement = {"payer": f"demo.ccr.{tag}{i}.payer", "statement": f"demo.ccr.{tag}{i}.statement"}
        acts = _record_members(acts, family, [0.0], tag=f"{tag}{suffix}{i}", entities=statement)
    return acts


def _finding_of(act: Mapping[str, Any]) -> Mapping[str, Any]:
    finding = act.get("payload", {}).get("finding")
    return finding if isinstance(finding, dict) else {}


def add_student_loan_interest_1098e(acts: list[dict[str, object]], amounts: Sequence[float]) -> list[dict[str, object]]:
    """Form 1098-E statements, one per amount of box 1 interest.

    Each statement carries its box 2 companion (the checked-box authority, False) and the
    five per-statement universal answers (no related-person interest, no qualified employer
    plan interest, no non-qualified loan component, no employer educational assistance, no
    qualified tuition program earnings used), all "yes". The family is closed after the last
    statement. Reaches Schedule 1 line 21 through the student loan interest worksheet.

    All amounts go in one call: a second call on the same return raises ``AssertionError``.
    Does not change ``acts``; returns a new act list.
    """
    companions: list[tuple[str, object]] = [(BOX2_COMPANION, False)] + [(w, "yes") for w in SLI_WITNESSES]
    return _record_members(acts, P + "f1098e.1", amounts, tag="sli", companions=companions)


def part_ii_b_return(*, box4: float, box6: float, wages: float = 15000.0, children: int = 3,
                     core: str | None = None) -> list[dict[str, object]]:
    """A complete return on the current core that reads Schedule 8812 Part II-B.

    Single filer with ``children`` qualifying children (three by default, the least that
    triggers Part II-B), wages low enough that line 20 stays below line 17, and the base W-2
    slip carrying ``box4`` and ``box6``. Reaches Schedule 8812 line 21 through the box 4 and
    box 6 totals.

    Builds its own return (takes no act list) and returns the new act list. The box 4 and
    box 6 amounts are recorded here once; the list is not meant for a second call of this kind.
    """
    kids = {f"demo-child-{i}": odc.ctc_child() for i in range(1, children + 1)}
    answers = {
        "tax.us.2025.eic.age-25-under-65": "yes",
        "tax.us.2025.eic.main-home-in-us": "yes",
    }
    acts = odc.build(wages=wages, children=kids, return_answers=answers)
    acts.append(_act(len(acts), "bundle-adoption", {"bundle": _load("dtb-questions.bundle.json")}))
    for name in kids:
        for question, answer in _TIE_BREAKER_ANSWERS.items():
            fid = f"{P}dtb.child.{question}|child={name},tax-year={YEAR}"
            acts.append(_act(len(acts), "assertion", {"finding": _attested(f"demo.ccr.dtb.{question}.{name}", fid, answer)}))
    acts = odc._complete(acts)
    _unemployment_withholding(acts, [])
    _social_security_withholding(acts, [])
    w2g._w2g(acts, [])
    slip = {"employer": W2_EMPLOYER, "w2-slip": W2_SLIP}
    acts = _record_members(acts, P + "w2-box4", [box4], tag="w4", entities=slip)
    return state_taxpayer_facts(_record_members(acts, P + "w2-box6", [box6], tag="w6", entities=slip), core=core)


# --- gambling losses and the Form 1098 itemizer ------------------------------------------------

LOSSES_FAMILY = P + "gambling.losses"
LOSS = P + "gambling.loss"
LOSSES_CLOSURE = P + "gambling.losses.source-closure"
NO_MORTGAGE_STATEMENT = P + "f1098-scope.no-mortgage-statement"

# A Form 1098 purchase mortgage as the current core reads it: the statement's box companions, the
# eight per-statement authority answers, and the filer's circumstance answers.
_F1098 = P + "f1098."
_F1098_COMPANIONS: tuple[tuple[str, object], ...] = (
    ("box2-outstanding-principal", 200000.0), ("box3-origination-date", "2020-06-01"),
    ("box4-overpaid-refund", 0.0), ("box5-mortgage-insurance", 0.0), ("box6-points", 0.0),
    ("box9-number-of-properties", 1.0), ("box11-other", 0.0),
    *((a, "yes") for a in (
        "liable-and-paid", "qualified-main-home", "acquisition-debt-use", "no-balance-increase",
        "no-refinance", "single-mortgage-single-home", "not-shared-except-spouse", "no-mortgage-interest-credit")),
    ("owns-the-home", "yes"), ("lives-there-most-of-the-time", "yes"), ("filing-unit-owns-home", "yes"),
    ("shared-main-home", "yes"), ("home-is-collateral", "yes"), ("owes-the-loan", "yes"),
    ("paid-the-interest", "yes"), ("no-one-else-owes-it", "yes"), ("this-is-the-original-loan", "yes"),
    ("what-the-money-paid-for", "bought-the-home"), ("mortgage-credit-certificate-received", "not-received"),
)


def _adopt_losses_bundle(acts: list[dict[str, object]]) -> None:
    for act in acts:
        payload = act.get("payload")
        bundle = payload.get("bundle") if isinstance(payload, dict) else None
        if isinstance(bundle, dict) and bundle.get("id") == P + "gambling-losses.vocabulary":
            return
    _add(acts, "bundle-adoption", {"bundle": _load("gambling-losses.bundle.json")})


def add_gambling_losses(
    acts: list[dict[str, object]], amounts: Sequence[float], *, closure: str = "closed",
) -> list[dict[str, object]]:
    """Gambling loss entries, one per amount, in the gambling losses family.

    ``closure`` is ``"closed"`` (attested after the last entry; no amounts is the closed-empty
    family, "I had no gambling losses"), ``"never"`` (no closure) or ``"stale"`` (closed after the
    first entry, then a later entry is recorded so the closure is behind the horizon; needs two
    amounts). All amounts go in one call. Does not change ``acts``; returns a new act list.
    """
    out = _without_losses_family(copy.deepcopy(acts))
    _adopt_losses_bundle(out)
    head = "demo.gl.loss.h0"
    _add(out, "horizon-genesis", {"family": {"id": LOSSES_FAMILY, "version": "v1"},
                                  "scope": {"tax-year": YEAR, "subject": "demo.primary"}, "horizon_id": head})
    for i, amount in enumerate(amounts):
        _introduce(out, f"demo.gl.loss.{i}", "tax.us.gambling-loss-entry")
        head = _transition_member(out, head, f"demo.gl.loss.h{i + 1}", f"demo.gl.loss.member.{i}", (("loss", f"demo.gl.loss.{i}"),), amount)
        if closure == "stale" and i == 0 and len(amounts) > 1:
            _close(out, LOSSES_CLOSURE, head, "demo.gl.loss.closure.stale")
    if closure == "closed":
        _close(out, LOSSES_CLOSURE, head, "demo.gl.loss.closure")
    return _renumbered(out)


def _without_losses_family(acts: list[dict[str, object]]) -> list[dict[str, object]]:
    """``acts`` without a gambling losses family already opened (and its closure).

    The W-2G recorder opens the family and closes it empty by default; this adder opens its own.
    """
    kept: list[dict[str, object]] = []
    for act in _strip_closure(acts, LOSSES_CLOSURE):
        payload = act.get("payload")
        family = payload.get("family") if isinstance(payload, dict) else None
        if isinstance(family, dict) and family.get("id") == LOSSES_FAMILY:
            continue
        kept.append(act)
    return kept


def _transition_member(acts: list[dict[str, object]], pred: str, succ: str, finding_id: str,
                       keys: tuple[tuple[str, str], ...], amount: float) -> str:
    from tests.test_form_1099_withholding import _transition
    return _transition(acts, (LOSSES_FAMILY, "v1"), pred, succ, finding_id, LOSS, keys, amount)


def add_mortgage_itemizer(acts: list[dict[str, object]], interest: float) -> list[dict[str, object]]:
    """A Form 1098 statement of ``interest`` that makes the filer an itemizer through Schedule A line 8a.

    Records the statement by member-transition (family closed), its box companions, authority and
    circumstance answers, and the scope answer "a statement exists". Does not change ``acts``.
    """
    out = cc._add_member(copy.deepcopy(acts), P + "f1098", interest, close=True, tag="gl")
    keys = "payer=demo.cc.gl.payer,statement=demo.cc.gl.statement,tax-year=2025"
    for i, (short, value) in enumerate(_F1098_COMPANIONS):
        cc._adopt(out, _F1098 + short)
        _add(out, "assertion", {"finding": _attested(f"demo.gl.f1098.{i}", f"{_F1098}{short}|{keys}", value)})
    _set_answer(out, NO_MORTGAGE_STATEMENT, False)
    return _renumbered(out)


def add_listed_deduction(acts: list[dict[str, object]], amount: float, kind: str = "other") -> list[dict[str, object]]:
    """One deduction on the Schedule A list, and the list closed after it. Does not change ``acts``."""
    from tests.test_form_1099_withholding import _transition
    out = copy.deepcopy(acts)
    family, horizon, entry = P + "schedule-a.items", "demo.sa.items.h0", "demo.sa.deduction"
    _add(out, "bundle-adoption", {"bundle": _load("schedule-a-items.bundle.json")})
    _add(out, "horizon-genesis", {"family": {"id": family, "version": "v1"},
                                  "scope": {"tax-year": YEAR, "subject": "demo.primary"}, "horizon_id": horizon})
    _introduce(out, entry, "tax.us.itemized-deduction")
    head = _transition(out, (family, "v1"), horizon, "demo.sa.items.h1", "demo.sa.amount",
                       P + "schedule-a.item.amount", (("deduction", entry),), amount)
    _add(out, "assertion", {"finding": _attested(
        "demo.sa.kind", f"{P}schedule-a.item.kind|deduction={entry},tax-year={YEAR}", kind)})
    _close(out, family + ".source-closure", head, "demo.sa.closure")
    return _renumbered(out)