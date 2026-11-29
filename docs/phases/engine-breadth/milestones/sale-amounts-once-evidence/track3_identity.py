"""Live v109/v110 twins for the sale identity protections."""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
from decimal import Decimal
from unittest.mock import patch

from collection_probe import ATTACHMENT, run
from packages.derivation.runner import _Run
from tools import recorded_replay as rr
from track1_probe import row_for
from track2_sales import (
    Case, KINDS, PREFIX, SCHEDULE_D, TERMS, make_acts, members, numeric_line, sale_only,
)

LEGACY, SUCCESSOR = (rr.resolve_core(version) for version in ("v109", "v110"))
FAMILY_TERMS = tuple((kind, term) for kind in KINDS for term in TERMS)
SCHEDULE_D_LINES = ("1a-gain", "1b", "2", "3", "7", "8a-gain", "8b", "9", "10", "15", "16", "21")


def expression_nodes(expression):
    if isinstance(expression, dict):
        yield expression
        for child in expression.values():
            yield from expression_nodes(child)
    elif isinstance(expression, list):
        for child in expression:
            yield from expression_nodes(child)


def legacy_identity_pairs() -> tuple[set[tuple[str, str]], set[tuple[str, str]]]:
    """Inventory adopted family exclusivities and subject-scoped rule counts."""
    h = rr._get_harness()
    old = members("v109")
    sales = {h.member_fact(kind, term): h.family_id(kind, term) for kind, term in FAMILY_TERMS}
    declarations = {
        (family, guard["incompatible_family"]["id"])
        for family in sales.values()
        for guard in old[family].get("identity_exclusivity", ())
    }
    counts = set()
    for member in old.values():
        subject = member.get("subject", {}).get("id")
        if subject not in sales or not member["id"].endswith((".admission", ".amounts-agree")):
            continue
        for node in expression_nodes(member["value"]):
            count = node.get("left", {})
            if count.get("op") == "count" and count["name"] in sales:
                assert node["cmp"] == "eq" and node["right"] == 0
                assert count["source_set"] == sales[count["name"]]
                counts.add((sales[subject], count["source_set"]))
    return declarations, counts


def pair_acts(first: tuple[str, str], second: tuple[str, str], *, same_identity: bool = True) -> rr.Acts:
    h = rr._get_harness()
    acts = h.opened()
    for index, (kind, term) in enumerate((first, second)):
        tag = "demo.track3.sale" if same_identity else f"demo.track3.sale-{index}"
        adjustment = 0 if kind == "covered" else 20
        acts = h.sale(
            acts, kind, term, tag=tag, proceeds=1000, basis=2000, corrected=2200,
            wash=adjustment,
        )
    return h.answer(acts, **h.honest({first[0], second[0]}, loss=True))


def sale_outcomes(result: dict) -> dict:
    outputs = {
        PREFIX + "rule.schedule-d-line" + line for line in SCHEDULE_D_LINES
    } | {PREFIX + "rule.form1040-line7a"}
    outcomes = {name: numeric_line(result, name) for name in outputs}
    for attachment in (ATTACHMENT, SCHEDULE_D):
        row = row_for(result, attachment)
        outcomes[attachment] = (row["disposition"], row.get("code"))
    return outcomes


GUARD_TOKENS = {"codeb": ".code-b-", "noncovered": ".noncovered-", "no1099b": ".no1099b-"}


def omit_guards(kind: str):
    """Patch v110 so the named family's identity-conflict rules always publish zero."""
    evaluate = _Run.evaluate_subject_scoped_rule
    token = GUARD_TOKENS[kind]

    def omit_guard(self, *, subject_type, rule):
        if token in rule["id"] and rule["id"].endswith(".identity-conflict"):
            rule = {**rule, "value": 0}
        return evaluate(self, subject_type=subject_type, rule=rule)

    return patch.object(_Run, "evaluate_subject_scoped_rule", omit_guard)


def twin_differences(pair, without: str | None = None) -> dict:
    first, second = pair
    acts = pair_acts(first, second)
    base = run(LEGACY, acts, "identity-twin")
    if without is None:
        candidate = run(SUCCESSOR, sale_only(acts), "identity-twin")
    else:
        with omit_guards(without):
            candidate = run(SUCCESSOR, sale_only(acts), "identity-twin-without-guard")
    expected, actual = sale_outcomes(base), sale_outcomes(candidate)
    return {name: (expected[name], actual[name]) for name in expected if expected[name] != actual[name]}


def compare_pair(pair):
    differences = twin_differences(pair)
    assert not differences, (pair, differences)
    return pair


def guarded_twin(task):
    kind, pair = task
    return kind, pair, bool(twin_differences(pair, without=kind))


def guard_removal_controls(pairs, declared, workers) -> dict[str, list]:
    """Remove each family's v110 identity-conflict rule and rerun its twins.

    A family's twins are the pairs only its guard protects: not a declared
    family exclusivity, which v110 keeps, and not a Code B pair, which the
    Code B guard also blocks. Exactly those twins must then differ from v109.
    """
    tasks = [(kind, pair) for kind in ("noncovered", "no1099b") for pair in pairs
             if kind in {pair[0][0], pair[1][0]}]
    caught: dict[str, list] = {"noncovered": [], "no1099b": []}
    for kind, pair, failed in workers.map(guarded_twin, tasks):
        partner = ({pair[0][0], pair[1][0]} - {kind}) or {kind}
        own = pair not in declared and partner.isdisjoint(GUARD_TOKENS.keys() - {kind})
        if failed != own:
            raise AssertionError(f"the {kind} guard removal did not match its twin: {pair} {failed}")
        caught[kind].append((pair, failed))
    for kind, results in caught.items():
        assert any(failed for _, failed in results), kind
    return caught


def code_b_control() -> None:
    pair = (("codeb", "st"), ("codeb", "lt"))
    acts = pair_acts(*pair)
    successor = sale_only(acts)
    before = run(LEGACY, acts, "code-b-collision")
    after = run(SUCCESSOR, successor, "code-b-collision")
    for term, line in zip(TERMS, ("1b", "8b"), strict=True):
        old_guard = PREFIX + f"rule.f1099b.code-b-{term}-txn.amounts-check"
        guard = PREFIX + f"rule.f1099b.code-b-{term}-txn.identity-check"
        tax_line = PREFIX + f"rule.schedule-d-line{line}"
        assert numeric_line(before, old_guard) == numeric_line(after, guard) == ("blocked", "DEPENDENCY_INVALID", None)
        assert numeric_line(before, tax_line) == numeric_line(after, tax_line) == ("blocked", "DEPENDENCY_ABSENT", None)

    with omit_guards("codeb"):
        mutant = run(SUCCESSOR, successor, "code-b-collision-without-guard")
    for line in ("1b", "8b"):
        assert numeric_line(mutant, PREFIX + f"rule.schedule-d-line{line}") == ("published", None, Decimal(-1180))


def distinct_and_duplicate() -> None:
    distinct = pair_acts(("codeb", "st"), ("codeb", "lt"), same_identity=False)
    correction = make_acts(Case("superseded", "no1099b", "st"))
    for acts, line, amount in ((distinct, "1b", -1180), (correction, "3", -680)):
        before = run(LEGACY, acts, "distinct-or-superseded")
        after = run(SUCCESSOR, sale_only(acts), "distinct-or-superseded")
        assert sale_outcomes(before) == sale_outcomes(after)
        assert numeric_line(after, PREFIX + f"rule.schedule-d-line{line}") == ("published", None, Decimal(amount))

    duplicate = pair_acts(("covered", "st"), ("covered", "st"))
    before = rr.saved_output(LEGACY, duplicate, "demo.track3.duplicate")
    try:  # the list cannot be folded, so the product migration refuses it with the same error
        after = rr.saved_output(SUCCESSOR, sale_only(duplicate), "demo.track3.duplicate")
    except Exception as exc:
        after = {"outcome": "error", "error": type(exc).__name__, "message": str(exc)}
    assert before == after and before["outcome"] == "error" and before["error"] == "FindingModelError"
    assert "already in the family is rejected" in before["message"]


def main() -> None:
    h = rr._get_harness()
    declarations, counts = legacy_identity_pairs()
    assert len(declarations) == 18
    assert len(counts) == 16
    families = {h.family_id(kind, term): (kind, term) for kind, term in FAMILY_TERMS}
    pairs = sorted({tuple(sorted((families[first], families[second]))) for first, second in declarations | counts})
    with ProcessPoolExecutor(max_workers=5) as workers:
        for pair in workers.map(compare_pair, pairs):
            print(pair, flush=True)
        declared = {tuple(sorted((families[first], families[second]))) for first, second in declarations}
        for kind, results in guard_removal_controls(pairs, declared, workers).items():
            for pair, failed in results:
                print(f"without the {kind} guard", pair, "differs from v109" if failed else "still blocked by a retained guard", flush=True)
    code_b_control()
    distinct_and_duplicate()
    print(f"{len(pairs)} collision twins, three identity controls, and the guard-removal control passed")


if __name__ == "__main__":
    main()
