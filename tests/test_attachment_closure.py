"""Track 1: attachments wait for their statements (runs go through ``live_coordinate_run``).

On core v62 an attachment published the amount of a recorded member whether or not the family
closure was answered. Core v63 guarded the subtotal rules the attachments read, so the subtotal
blocks ``SOURCE_SET_UNCLOSED`` and every reader waits. Every case runs on the current core (v1)
for the scalar sets an attachment still itemizes: Form 1099-G box 1 on Schedule 1 and the
nominee and ABP adjustments on Schedule B. (Since core v110 a sale is one object; the sale
families' closures are checked in ``tests/test_schedule_d_current_year_losses_t1.py`` and
``tests/test_schedule_d_form8949_covered_wash_sale_t1.py``. The interest sets behind line 2b
are in ``tests/test_collect_closure.py``.) Synthetic ``demo.*`` data only.
"""

from __future__ import annotations

import functools

import pytest

from packages.kernel.facts import fact_id_for
from tests.test_collect_closure import (
    P,
    Result,
    _SPOUSE_ONLY_BLOCKED,
    _adopt,
    _add_member,
    _base_return,
    _package_index,
    _run,
)
from tests.test_form_1099_withholding import YEAR, _add, _assert, _introduce
from tests.test_refund_or_amount_owed_track1 import _attested
from tests.test_withholding_closure import _horizons, _strip_closure

# --- the attachment gaps -------------------------------------------------------------------

# set under test -> (closed trigger family or None, trigger amount, attachment symbol,
#                    part id of the amount, subtotal rule that blocks while the closure is open)
ATTACHMENT_GAPS: dict[str, tuple[str | None, float, str, str, str]] = {
    "f1099g.1": (None, 0.0, "schedule1.disposition", "line-7-unemployment", "f1099g-1-subtotal"),
    "scheduleb.adjustment.nominee": ("f1099int.b1", 2000.0, "scheduleb.disposition", "nominee_distribution", "scheduleb-adjustment.nominee-subtotal"),
    "scheduleb.adjustment.abp-adjustment": ("f1099int.b1", 2000.0, "scheduleb.disposition", "abp_adjustment", "scheduleb-adjustment.abp-adjustment-subtotal"),
}


# Statement families whose box 4 withholding line 25b reads for each recorded statement.
BOX4 = {"f1099g.1": P + "f1099g.box4-withholding", "f1099int.b1": P + "f1099int.box4-withholding"}


def _statement_member(acts: list[dict[str, object]], family: str, amount: float, *, close: bool,
                      tag: str) -> list[dict[str, object]]:
    """``_add_member``, plus a $0 box 4 on the same statement when the family is a statement
    line 25b reads: the current core asks box 4 for each recorded statement."""
    out = _add_member(acts, P + family, amount, close=close, tag=tag)
    box4 = BOX4.get(family)
    if box4 is not None:
        _adopt(out, box4)
        _assert(out, f"demo.ac.{tag}.box4", box4,
                (("payer", f"demo.cc.{tag}.payer"), ("statement", f"demo.cc.{tag}.statement")), 0.0)
    return out


def _gap_acts(suffix: str, *, close: bool) -> list[dict[str, object]]:
    trigger, amount, _, _, _ = ATTACHMENT_GAPS[suffix]
    tag = suffix.replace(".", "-")
    acts = _base_return()
    if trigger is not None:
        acts = _statement_member(acts, trigger, amount, close=True, tag="t" + trigger.replace(".", "-"))
    return _statement_member(acts, suffix, 1000.0, close=close, tag=tag)


@functools.lru_cache(maxsize=None)
def _attachment_case(suffix: str, answered: bool) -> Result:
    tag = suffix.replace(".", "-")
    return _run(_gap_acts(suffix, close=answered), f"demo.ac.{tag}.{'a' if answered else 'u'}", "v1")


def _unexpected_blocked(result: Result) -> set[tuple[str, str]]:
    """Blocked rows other than the spouse-TIN rules a single return always leaves blocked."""
    blocked = {(str(r["artifact_id"]).removeprefix(P), str(r["code"])) for r in result.blocked}
    return blocked - set(_SPOUSE_ONLY_BLOCKED)


def _parts(result: Result, symbol: str) -> dict[str, float]:
    """part id (or adjustment kind) -> the row sum an attachment itemizes, summed over the
    part's row sets; empty when the attachment is not published."""
    pub = result.pubs.get(P + symbol)
    if pub is None:
        return {}
    out: dict[str, float] = {}
    for part in pub["value"]["itemizations"]:
        for rs in part["row_sets"]:
            out[part["part_id"]] = out.get(part["part_id"], 0.0) + float(rs["row_sum"])
        for adj in part.get("adjustment_rows", []):
            out[adj["kind"]] = out.get(adj["kind"], 0.0) + float(adj["row_sum"])
    return out


@pytest.mark.parametrize("suffix", sorted(ATTACHMENT_GAPS))
def test_unanswered_closure_publishes_no_amount_and_the_subtotal_blocks_unclosed(suffix: str) -> None:
    _, _, symbol, part, rule = ATTACHMENT_GAPS[suffix]
    result = _attachment_case(suffix, False)
    assert part not in _parts(result, symbol), (suffix, _parts(result, symbol))
    assert any(r == rule and P + suffix in missing for r, missing in result.unclosed()), result.unclosed()


@pytest.mark.parametrize("suffix", sorted(ATTACHMENT_GAPS))
def test_answered_closure_publishes_the_amount_on_the_attachment(suffix: str) -> None:
    _, _, symbol, part, _ = ATTACHMENT_GAPS[suffix]
    result = _attachment_case(suffix, True)
    assert _unexpected_blocked(result) == set(), _unexpected_blocked(result)
    assert _parts(result, symbol).get(part) == 1000.0


# --- a stale closure and a closure attested false ----------------------------------------------


def _later_member(acts: list[dict[str, object]], family: str, value: float, tag: str) -> list[dict[str, object]]:
    """One more member after the family's current horizon, leaving any closure attested at the
    earlier horizon where it is (so that closure is stale)."""
    families, _, fact_types, _ = _package_index()
    fam = families[family]
    ftype = fact_types[fam["member_predicate"]["fact_type"]]
    out = list(acts)
    declared: list[tuple[str, str]] = []
    for key in ftype["identity_keys"]:
        if key["kind"] == "entity":
            eid = f"demo.ac.{tag}.{key['name']}"
            _introduce(out, eid, key["entity_kind"])
            declared.append((key["name"], eid))
        else:
            declared.append((key["name"], key["values"][0]))
    _add(out, "member-transition", {
        "family": {"id": family, "version": fam["version"]},
        "scope": {"tax-year": YEAR, "subject": "demo.primary"},
        "member": {"action": "assert", "finding": _attested(f"demo.ac.{tag}.member", fact_id_for(ftype["id"], tuple(declared)), value)},
        "successor": {"id": f"demo.ac.{tag}.h2", "predecessor": _horizons(out, family)[-1]},
    })
    return out


def _closure_variant(suffix: str, kind: str) -> list[dict[str, object]]:
    family = P + suffix
    _, mappings, _, _ = _package_index()
    closure = mappings[family]["closure_fact_type"]["id"]
    tag = "v" + suffix.replace(".", "-")
    if kind == "stale":
        acts = _add_member(_base_return(), family, 1000.0, close=True, tag=tag)
        return _later_member(acts, family, 1000.0, tag + "-2")
    acts = _add_member(_base_return(), family, 1000.0, close=False, tag=tag)
    horizon = _horizons(acts, family)[-1]
    _add(acts, "assertion", {"finding": _attested(f"demo.ac.{tag}.closure-false", f"{closure}|family-horizon={horizon},tax-year={YEAR}", False)})
    return acts


@pytest.mark.parametrize("kind", ["stale", "false"])
def test_stale_or_false_closure_keeps_the_attachment_waiting(kind: str) -> None:
    suffix = "f1099g.1"
    _, _, symbol, part, rule = ATTACHMENT_GAPS[suffix]
    result = _run(_closure_variant(suffix, kind), f"demo.ac.{kind}.{suffix}", "v1")
    assert part not in _parts(result, symbol), (suffix, kind)
    assert any(r == rule and P + suffix in missing for r, missing in result.unclosed()), result.unclosed()


@pytest.mark.parametrize("kind", ["stale", "false"])
def test_stale_or_false_interest_closure_blocks_line_2b(kind: str) -> None:
    result = _run(_closure_variant("f1099int.b1", kind), f"demo.ac.{kind}.int", "v1")
    assert not result.has("interest.taxable-total") and not result.has("income.agi")


# --- a complete return ----------------------------------------------------------------------


def _complete_return() -> list[dict[str, object]]:
    """Schedule B and Schedule 1 both required, every family closed."""
    acts = _base_return()
    for suffix, amount in (
        ("f1099int.b1", 2000.0), ("scheduleb.adjustment.nominee", 1000.0),
        ("scheduleb.adjustment.abp-adjustment", 1000.0), ("f1099g.1", 1000.0),
    ):
        acts = _statement_member(acts, suffix, amount, close=True, tag="cr" + suffix.replace(".", "-"))
    return acts


def test_complete_return_publishes_every_part() -> None:
    result = _run(_complete_return(), "demo.ac.complete", "v1")
    assert _unexpected_blocked(result) == set(), _unexpected_blocked(result)
    for suffix in ATTACHMENT_GAPS:
        _, _, symbol, part, _ = ATTACHMENT_GAPS[suffix]
        assert _parts(result, symbol).get(part) == 1000.0, suffix


# --- the sets a guarded requirement read already holds: pinned live ---------------------------------


def _add_member_with_companion(acts: list[dict[str, object]], family: str, value: float, *, tag: str,
                               companion: str) -> list[dict[str, object]]:
    """``_add_member`` (closure left unanswered) plus a same-statement ``False`` companion asserted
    on the member's own entities, for a family whose member validation requires one."""
    families, mappings, fact_types, _ = _package_index()
    fam, mapping = families[family], mappings[family]
    ftype = fact_types[fam["member_predicate"]["fact_type"]]
    out = _strip_closure(acts, mapping["closure_fact_type"]["id"])
    for type_id in (ftype["id"], mapping["closure_fact_type"]["id"], companion):
        _adopt(out, type_id)
    horizons = _horizons(out, family)
    if not horizons:
        genesis = f"demo.ac.{tag}.g0"
        _add(out, "horizon-genesis", {"family": {"id": family, "version": fam["version"]},
                                      "scope": {"tax-year": YEAR, "subject": "demo.primary"}, "horizon_id": genesis})
        horizons = [genesis]
    declared: list[tuple[str, str]] = []
    for key in ftype["identity_keys"]:
        if key["kind"] == "entity":
            eid = f"demo.ac.{tag}.{key['name']}"
            _introduce(out, eid, key["entity_kind"])
            declared.append((key["name"], eid))
        else:
            declared.append((key["name"], key["values"][0]))
    _assert(out, f"demo.ac.{tag}.companion", companion, tuple(d for d in declared if d[0] != "tax-year"), False)
    _add(out, "member-transition", {
        "family": {"id": family, "version": fam["version"]},
        "scope": {"tax-year": YEAR, "subject": "demo.primary"},
        "member": {"action": "assert", "finding": _attested(f"demo.ac.{tag}.member", fact_id_for(ftype["id"], tuple(declared)), value)},
        "successor": {"id": f"demo.ac.{tag}.h1", "predecessor": horizons[-1]},
    })
    return out


# set -> (closed trigger or None, attachment symbol, symbol its requirement reads that is held)
HELD_BY_REQUIREMENT = {
    "f1099div.1a": (None, "scheduleb.disposition", "dividends.ordinary-total"),
    "f1099k": ("f1099g.1", "schedule1.disposition", "schedule1.top-entry"),
    "f1098e.1": ("f1099g.1", "schedule1.disposition", "schedule1.line21-sli-deduction"),
}


@functools.lru_cache(maxsize=None)
def _held_case(suffix: str) -> Result:
    trigger, _, _ = HELD_BY_REQUIREMENT[suffix]
    acts = _base_return()
    if trigger is not None:
        acts = _add_member(acts, P + trigger, 1000.0, close=True, tag="t" + trigger.replace(".", "-"))
    tag = suffix.replace(".", "-")
    if suffix == "f1098e.1":
        acts = _add_member_with_companion(acts, P + suffix, 1000.0, tag=tag, companion=P + "f1098e.box2-checked-authority")
    else:
        acts = _add_member(acts, P + suffix, 1000.0, close=False, tag=tag)
    return _run(acts, f"demo.ac.held.{tag}", "v1")


@pytest.mark.parametrize("suffix", sorted(HELD_BY_REQUIREMENT))
def test_held_set_publishes_no_attachment_amount(suffix: str) -> None:
    """The attachment waits on a symbol a guarded rule holds. That is a live fact of today's
    package, not a property of the attachment: if it stops holding, this fails."""
    _, symbol, held = HELD_BY_REQUIREMENT[suffix]
    result = _held_case(suffix)
    assert not result.has(symbol), suffix
    absent = {str(m) for r in result.blocked if r["code"] == "DEPENDENCY_ABSENT" for m in r["missing"]}
    assert P + held in absent, (suffix, sorted(absent))
