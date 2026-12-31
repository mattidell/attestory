"""Run an act list written for a removed core on the current core (v1).

Stage 2A squashed the core-calculations package to ``v1``. The shared test
builders (the capital-gain-distribution base, the Form 1099-G, SSA-1099 and
Form 1098-E layers, the child-credit and withholding layers) record a return
the way the core they were written for asked for it. The current core reads
the same facts, plus closures and answers later cores added, and no longer
has a few families and fact types earlier cores had.

``upgrade`` keeps everything the scenario records and makes it runnable on
the current core:

- every bundle adoption carries the current package's body of that bundle;
  a bundle the current package does not have is left out;
- every family pin carries the current package's family version; an act on a
  family the current package does not have is left out, with the assertions
  keyed on its horizons;
  A member whose fact type is still current is kept as a plain answer (the
  child tax credit's own list of children is gone, and "claimed" is not);
- an assertion of a fact type no current bundle declares is left out;
- every finding carries the current finding schema;
- the four answers that once said every sale is of a kind the return handles become the
  one answer about another adjustment;
- a package adoption is left out (``_finish`` appends the current one).

Then the return is completed from the reference outputs' complete base return
(``demo/coverage/wages-50000``, the same builder chain migrated to the
current core by ``tools/reference_outputs.py``): a family the scenario never
opened is opened and closed as the base does (with the entities, members and
statement facts on it), and a return-level answer (keyed on the tax year
only) the scenario does not give is given as the base gives it. A statement
fact keyed on the scenario's own entities is never invented. A scenario that
leaves a return-level answer out on purpose names it in ``withhold``; the
completion can otherwise supply the very fact or bundle a test is about, so a
test of an absence should withhold it and assert it stayed absent. A joint
return that never states the spouse's age, blindness and retirement contributions
states them as none, and a separate return that the spouse doesn't itemize (the base
return is single, so it has no answer to copy).

Synthetic ``demo.*`` data only; test code only.
"""

from __future__ import annotations

import copy
import re
from functools import cache
from typing import Any, Mapping, Sequence

from tools import reference_outputs as ro
from tools.package_successor import load_corpus

Json = dict[str, Any]

BASE_KEY = "demo/coverage/wages-50000"
_HORIZON_KEY = re.compile(r"(?:^|[|,])family-horizon=([^,]+)")


@cache
def _corpus() -> Mapping[tuple[str, str], Json]:
    corpus, _ = load_corpus(ro.CONTENT)
    return corpus


@cache
def _bundles() -> dict[str, Json]:
    """Current bundle id -> its body in the current package."""
    return {
        bundle_id: _corpus()[bundle_id, version]
        for bundle_id, version in ro._member_versions("fact-type-bundle").items()
    }


@cache
def _bundle_of_type() -> dict[str, str]:
    """Fact type -> the current bundle that declares it (the first, by id)."""
    found: dict[str, str] = {}
    for bundle_id in sorted(_bundles()):
        for fact_type in _bundles()[bundle_id].get("fact_types", ()):
            found.setdefault(fact_type["id"], bundle_id)
    return found


@cache
def _families() -> dict[str, str]:
    return dict(ro._member_versions("source-family"))


@cache
def _base() -> tuple[Json, ...]:
    """The reference complete base return, materialized, without its adoption."""
    acts = ro.materialize(ro.load_inputs()[BASE_KEY])
    return tuple(act for act in acts if act["kind"] != "package-adoption")


def base_return() -> list[Json]:
    """A copy of the complete current-core base return (no package adoption).

    Single filer, one W-2 with wages 50,000 and 4,500 withheld, standard
    deduction, every closure and absence answer the current core asks;
    a run publishes the bottom line.
    """
    return copy.deepcopy(list(_base()))


def _finding(payload: Mapping[str, Any]) -> Json | None:
    finding = payload.get("finding")
    if finding is None and isinstance(payload.get("member"), dict):
        finding = payload["member"].get("finding")
    return finding if isinstance(finding, dict) else None


def _type(fact_id: str) -> str:
    return fact_id.split("|", 1)[0]


def _horizon(fact_id: str) -> str | None:
    found = _HORIZON_KEY.search(fact_id)
    return found.group(1) if found else None


def _entities(fact_id: str) -> set[str]:
    """The entity ids a fact id is keyed on (every key but the tax year and horizon)."""
    if "|" not in fact_id:
        return set()
    keys = fact_id.split("|", 1)[1].split(",")
    return {
        key.split("=", 1)[1] for key in keys
        if "=" in key and key.split("=", 1)[0] not in ("tax-year", "family-horizon")
    }


def _horizons_of(payload: Mapping[str, Any]) -> list[str]:
    found = [str(payload["horizon_id"])] if "horizon_id" in payload else []
    successor = payload.get("successor")
    if isinstance(successor, dict) and "id" in successor:
        found.append(str(successor["id"]))
    return found


_CLAIMED = "tax.us.2025.ctc.child.claimed-as-dependent"
_OTHER_DEPENDENT_BOX = "tax.us.2025.odc.child.other-dependent-box"
_DENIED = "tax.us.2025.ctc.denied-before"  # asked only with a dependent, so the base return has no answer to copy
_DEPENDENT = ("tax.us.2025.ctc.child.", "tax.us.2025.eic.child.", "tax.us.2025.odc.")
_SPOUSE_FACTS: dict[str, dict[str, bool | int | str]] = {
    "married_filing_jointly": {
        "tax.us.2025.spouse-over-65": False, "tax.us.2025.spouse-blind": False,
        "tax.us.2025.form8880.spouse-contributions": 0,
        "tax.us.2025.income.divided-under-community-property-law": "no"},
    "married_filing_separately": {
        "tax.us.2025.standard-deduction.spouse-itemizes": "no",
        "tax.us.2025.income.divided-under-community-property-law": "no"},
    "head_of_household": {"tax.us.2025.income.divided-under-community-property-law": "no"},
    "single": {"tax.us.2025.income.divided-under-community-property-law": "no"},
    "qualifying_surviving_spouse": {"tax.us.2025.income.divided-under-community-property-law": "no"},
}


def _spouse_facts(kept: Sequence[Json], asserted: set[str], withhold: tuple[str, ...]) -> list[Json]:
    """A joint return's spouse age, blindness and retirement contributions, stated as none when left out,
    on a separate return, that the spouse doesn't itemize and no income is divided with them, with a dependent,
    that no credit was denied before, and with an IRA withdrawal, that all of it is taxed.

    The current core reads them on a married return (the base return is single, so it has no
    answer to copy); a scenario written for an earlier core never stated them.
    """
    said = {
        str(f["value"]) for act in kept
        if (f := _finding(act.get("payload") or {})) is not None
        and str(f.get("fact_id", "")).startswith("tax.us.2025.filing-status|")
    }
    facts = {fact: value for status, values in _SPOUSE_FACTS.items() if status in said for fact, value in values.items()}
    if any(fact_id.startswith(_DEPENDENT) for fact_id in asserted):
        facts[_DENIED] = "no"
    if any(fact_id.startswith("tax.us.2025.f1099r.ira-box1-taxable-distribution|") for fact_id in asserted):
        facts["tax.us.2025.ira.already-taxed-money"] = "no"
        facts["tax.us.2025.ira.withdrawal-not-all-taxed"] = "no"
    out: list[Json] = []
    for fact_type, value in facts.items():
        fact_id = f"{fact_type}|tax-year=2025"
        if fact_id in asserted or fact_type.startswith(withhold):
            continue
        out.append({
            "schema": "act.v1", "act_id": f"demo.upgrade.{fact_type.rsplit('.', 1)[-1]}", "kind": "assertion",
            "actor": ro.SCOPE_USER, "at": "2026-01-01T00:00:00Z", "committed_against": 0,
            "payload": {"finding": {
                "schema": ro.newest_finding_schema(), "id": f"demo.upgrade.{fact_type.rsplit('.', 1)[-1]}",
                "fact_id": fact_id, "value": value, "basis": "attested", "evidence_ids": [],
            }},
        })
    return out


_BOUNDARY = "tax.us.2025.schedule-d-boundary."
_NO_OTHER = _BOUNDARY + "no-other-form8949-adjustments"
# The kinds of sale each retired answer was about, narrowest question first.
_COVERS: dict[str, set[str]] = {
    _NO_OTHER: {"covered", "covered-w"},
    _BOUNDARY + "noncovered-in-class": {"covered", "noncovered"},
    _BOUNDARY + "form8949-in-class": {"covered", "covered-w", "noncovered", "no1099b"},
    _BOUNDARY + "form8949-code-b-in-class": {"covered", "covered-w", "noncovered", "no1099b", "code-b"},
}
_SALE = re.compile(r"tax\.us\.2025\.(?:f1099b|f8949)\.(covered-w|covered|noncovered|code-b|no1099b)-[sl]t-txn")
OTHER_ADJUSTMENT = _BOUNDARY + "sale-needs-other-adjustment"


def sale_answer(acts: Sequence[Mapping[str, Any]]) -> str | None:
    """Whether a sale needs another adjustment, as far as the four retired answers settle it.

    A "yes, every sale is of these kinds" settles it only for the kinds it was about, and not
    beside a "no" to a broader question. Otherwise a "no" says some sale needs one. A "no" to
    the narrowest says only that a sale of another kind is there, which is no answer.
    """
    said: dict[str, str] = {}
    sold: set[str] = set()
    for act in acts:
        finding = _finding(act.get("payload") or {}) or {}
        kind = _type(str(finding.get("fact_id", "")))
        if kind in _COVERS:
            said[kind] = str(finding["value"])
        elif sale := _SALE.fullmatch(kind):
            sold.add(sale[1])
    order = [fact for fact in _COVERS if fact in said]
    yes = [fact for fact in order if said[fact] == "yes" and sold <= _COVERS[fact]]
    no = [fact for fact in order if said[fact] == "no" and fact != _NO_OTHER]
    if yes:
        return "no" if not no or order.index(yes[-1]) > order.index(no[-1]) else None
    return "yes" if no else None


def _sale_answer(acts: Sequence[Mapping[str, Any]]) -> list[Json]:
    """``acts``, with the four retired answers about Form 8949 sales as the one that replaced them."""
    answer = sale_answer(acts)
    out: list[Json] = []
    for act in acts:
        finding = _finding(act.get("payload") or {}) or {}
        fact_id = str(finding.get("fact_id", ""))
        if _type(fact_id) not in _COVERS:
            out.append(dict(act))
        elif answer is not None:
            moved = copy.deepcopy(dict(act))
            changed = _finding(moved["payload"])
            assert changed is not None
            changed.update(fact_id=fact_id.replace(_type(fact_id), OTHER_ADJUSTMENT), value=answer)
            out.append(moved)
            answer = None
    return out


# Boxes a form can leave blank: the box that puts the form on the return, the blank box, its
# family, and a name for the acts that fill it in.
_BLANK_BOXES = tuple((f"tax.us.2025.{shown}", f"tax.us.2025.{blank}", f"tax.us.2025.{family}", name)
                     for shown, blank, family, name in (
    ("f1099div.box1a-ordinary", "f1099div.box5-section-199a-dividends", "f1099div.5", "box5"),
    ("f1099int.box1-interest", "f1099int.box2-early-withdrawal-penalty", "f1099int.b2", "int-box2"),
    ("f1099int.box1-interest", "f1099int.box6-foreign-tax", "f1099int.b6", "int-box6"),
    ("f1099oid.box1-interest-oid", "f1099oid.box3-early-withdrawal-penalty", "f1099oid.b3", "oid-box3"),
    ("w2.box1-wages", "w2.box10-dependent-care-benefits", "w2-box10", "w2-box10"),
    ("w2.box1-wages", "w2.box12-retirement-plan-pay", "w2-box12", "w2-box12"),
    ("w2.box1-wages", "w2.box17-state-and-local-tax", "w2-box17", "w2-box17"),
))


def blank_boxes(acts: Sequence[Json], withhold: tuple[str, ...] = ()) -> list[Json]:
    """``acts``, with $0 in each of ``_BLANK_BOXES`` a recorded form says nothing about."""
    out = list(acts)
    for shown, blank, family, name in _BLANK_BOXES:
        if not blank.startswith(withhold):
            out = _fill_blank(out, shown, blank, family, name)
    return out


def _fill_blank(acts: list[Json], shown: str, blank: str, family: str, name: str) -> list[Json]:
    """``acts``, with $0 in the box ``blank`` of each form they record with the box ``shown``.

    A scenario written for an earlier core never said the box was blank. One that records
    the box itself, or never opens its family, is returned as it is.
    """
    forms: list[str] = []
    said: set[str] = set()  # the forms whose box is recorded as a plain answer
    genesis: Json | None = None
    for act in acts:
        payload = act.get("payload") or {}
        member = payload.get("member") or {}
        if (payload.get("family") or {}).get("id") == family:
            if act["kind"] != "horizon-genesis":
                return list(acts)
            genesis = act
        fact_id = str((_finding(payload) or {}).get("fact_id") or member.get("fact_id", ""))
        kind, _, keys = fact_id.partition("|")
        if kind == blank:
            said.add(keys)
        if kind != shown:
            continue
        if member.get("action") == "remove":
            forms.remove(keys)
        elif keys not in forms:
            forms.append(keys)
    forms = [keys for keys in forms if keys not in said]
    if not forms or genesis is None:
        return list(acts)
    first = horizon = str(genesis["payload"]["horizon_id"])
    out: list[Json] = []
    closing: list[Json] = []
    for act in acts:
        finding = _finding(act.get("payload") or {})
        if finding is not None and _horizon(str(finding.get("fact_id", ""))) == first:
            closing.append(act)
        elif act is not genesis:
            out.append(act)
    out.append(genesis)
    for index, keys in enumerate(forms):
        out.append({
            **genesis, "act_id": f"demo.upgrade.{name}.{index}", "kind": "member-transition",
            "payload": {
                "family": genesis["payload"]["family"], "scope": genesis["payload"]["scope"],
                "member": {"action": "assert", "finding": {
                    "schema": ro.newest_finding_schema(), "id": f"demo.upgrade.{name}.{index}",
                    "fact_id": f"{blank}|{keys}", "value": 0, "basis": "attested", "evidence_ids": [],
                }},
                "successor": {"id": f"demo.upgrade.{name}.h{index}", "predecessor": horizon},
            },
        })
        horizon = f"demo.upgrade.{name}.h{index}"
    for act in closing:
        act = copy.deepcopy(act)
        finding = _finding(act["payload"])
        assert finding is not None
        finding["fact_id"] = finding["fact_id"].replace(f"family-horizon={first}", f"family-horizon={horizon}")
        out.append(act)
    return out


def upgrade(
    acts: Sequence[Mapping[str, Any]],
    *,
    complete: bool = True,
    withhold: tuple[str, ...] = (),
    inject_bundles: bool | None = None,
) -> list[Json]:
    """``acts`` made runnable on the current core (see the module docstring).

    ``withhold`` names fact-type prefixes the completion must not answer
    (including baseline family members and horizon-keyed closures): a scenario
    that leaves such an answer out on purpose (to see the rule that needs it
    block) passes them.

    ``inject_bundles`` controls whether undeclared bundles are auto-adopted;
    it defaults to ``complete`` so ``complete=False`` admission tests never
    receive unrequested bundles unless they explicitly opt in.
    """
    bundles = _bundles()
    declared = _bundle_of_type()
    families = _families()
    schema = ro.newest_finding_schema()

    adopted: set[str] = set()
    opened: set[str] = set()
    asserted: set[str] = set()
    entities: set[str] = set()
    supports: set[str] = set()
    dead: set[str] = set()
    other_dependents: set[str] = set()  # children on the retired list for the other credit
    kept: list[Json] = []
    for raw in _sale_answer(acts):
        act = copy.deepcopy(dict(raw))
        kind = act.get("kind")
        payload = act.get("payload")
        if kind == "package-adoption" or not isinstance(payload, dict):
            if kind != "package-adoption":
                kept.append(act)
            continue
        if kind == "bundle-adoption":
            body = payload.get("bundle") or {}
            bundle_id = body.get("id")
            if bundle_id not in bundles:
                continue
            payload["bundle"] = copy.deepcopy(bundles[bundle_id])
            adopted.add(bundle_id)
            kept.append(act)
            continue
        if isinstance(payload.get("family"), dict):
            family_id = payload["family"].get("id")
            if family_id not in families:
                dead.update(_horizons_of(payload))
                member = _finding(payload)
                if member is not None and _type(str(member.get("fact_id"))) == _OTHER_DEPENDENT_BOX:
                    other_dependents.add(str(member["fact_id"]).partition("|")[2])
                if member is None or _type(str(member.get("fact_id"))) not in declared:
                    continue
                # The list is gone and the fact is not: it is an ordinary answer now.
                act["kind"] = "assertion"
                payload = act["payload"] = {"finding": member}
            else:
                payload["family"] = {"id": family_id, "version": families[family_id]}
                if kind == "horizon-genesis":
                    opened.add(family_id)
        finding = _finding(payload)
        if finding is not None:
            fact_id = str(finding.get("fact_id", ""))
            if _type(fact_id) not in declared or _horizon(fact_id) in dead:
                continue
            finding["schema"] = schema
            asserted.add(fact_id)
        if kind == "entity-introduced":
            entities.add(str(payload["entity"]["id"]))
        for key in ("evidence", "contribution"):
            if isinstance(payload.get(key), dict):
                supports.add(str(payload[key].get("id")))
        kept.append(act)

    # A child marked only for the credit for other dependents was "not claimed" for the
    # child tax credit. There is one claim now, and the credit follows from the tests.
    for act in kept:
        claim = _finding(act["payload"]) if isinstance(act.get("payload"), dict) else None
        if claim is not None and str(claim.get("fact_id")).partition("|")[::2] in {
                (_CLAIMED, keys) for keys in other_dependents}:
            claim["value"] = "yes"

    do_inject = complete if inject_bundles is None else inject_bundles
    declared_by_adopted = {
        str(fact_type["id"])
        for bundle_id in adopted
        for fact_type in bundles[bundle_id].get("fact_types", ())
    }
    needed: set[str] = set()
    if do_inject:
        needed.update(
            declared[fact_type]
            for act in kept
            if isinstance(act.get("payload"), dict)
            and (f := _finding(act["payload"])) is not None
            and (fact_type := _type(str(f.get("fact_id", "")))) not in declared_by_adopted
        )
    filled: list[Json] = []
    if complete and kept:
        filled_horizons: set[str] = set()
        withheld_horizons: set[str] = set()
        member_entities: set[str] = set()  # entities of the members the completion records
        for act in copy.deepcopy(list(_base())):
            kind, payload = act["kind"], act["payload"]
            if kind == "bundle-adoption":
                if do_inject:
                    needed.add(payload["bundle"]["id"])
                continue
            if kind == "entity-introduced":
                if payload["entity"]["id"] not in entities:
                    filled.append(act)
                continue
            if kind in ("evidence-submitted", "contribution"):
                key = "evidence" if kind == "evidence-submitted" else "contribution"
                if payload[key]["id"] not in supports:
                    filled.append(act)
                continue
            if isinstance(payload.get("family"), dict):
                if payload["family"]["id"] in opened:
                    continue
                act_horizons = _horizons_of(payload)
                member = _finding(payload)
                if (
                    any(h in withheld_horizons for h in act_horizons)
                    or (member is not None and _type(str(member["fact_id"])).startswith(withhold))
                ):
                    withheld_horizons.update(act_horizons)
                    continue
                filled_horizons.update(act_horizons)
                if member is not None:
                    member_entities.update(_entities(str(member["fact_id"])))
                filled.append(act)
                continue
            finding = _finding(payload)
            if finding is None:
                continue
            fact_id = str(finding["fact_id"])
            if _type(fact_id).startswith(withhold):
                continue
            horizon = _horizon(fact_id)
            if horizon is not None:
                if horizon in filled_horizons and horizon not in withheld_horizons:
                    filled.append(act)
                continue
            if fact_id in asserted:
                continue
            named = _entities(fact_id)
            if named and not named <= member_entities:
                continue
            filled.append(act)
        filled.extend(_spouse_facts(kept, asserted, withhold))
    prefix = (
        [
            {"schema": "act.v1", "act_id": f"demo.upgrade.bundle.{bundle_id}", "kind": "bundle-adoption",
             "actor": ro.SCOPE_USER, "at": "2026-01-01T00:00:00Z", "committed_against": 0,
             "payload": {"bundle": copy.deepcopy(bundles[bundle_id])}}
            for bundle_id in sorted(needed - adopted)
        ]
        if do_inject
        else []
    )
    out = prefix + kept + filled
    if complete:
        out = blank_boxes(out, withhold)
    seen: set[str] = set()
    for index, act in enumerate(out):
        act_id = str(act.get("act_id", f"demo.upgrade.{index}"))
        if act_id in seen:
            act_id = f"{act_id}.u{index}"
        seen.add(act_id)
        act["act_id"] = act_id
        act["committed_against"] = index
    return out


def finish(
    acts: Sequence[Mapping[str, Any]], *, note: str, withhold: tuple[str, ...] = (),
    actor: str = ro.SCOPE_USER,
) -> list[Json]:
    """``upgrade(acts)`` with the current core's adoption appended (any earlier one dropped).

    An empty ``acts`` gives the adoption alone.
    """
    from tests import core_v1

    built = upgrade(acts, withhold=withhold) if acts else []
    built.append({
        "schema": "act.v1",
        "act_id": f"demo.upgrade.adopt.{len(built):03d}",
        "kind": "package-adoption",
        "actor": actor,
        "at": "2026-08-08T12:00:00Z",
        "committed_against": len(built),
        "payload": core_v1.adoption_payload(revision=len(built), scope=dict(ro.RUN_SCOPE), note=note),
    })
    for index, act in enumerate(built):
        act["committed_against"] = index
        act["actor"] = actor
    return built
