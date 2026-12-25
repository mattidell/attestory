"""Form 1099-K statement explanation and its validation."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import InvalidOperation
from typing import Any, Sequence

from packages.derivation.presentation.shared import PresentationModelError, _require_keys
from packages.derivation.presentation.topics.base import BlockTopic, TopicInputs
from packages.derivation.presentation.walk import _numeric_value
from packages.kernel.facts import fact_id_for
from packages.kernel.findings import FindingState


_F1099K_REASON_SYMBOL = "tax.us.2025.f1099k.statement-loss-reason"
_F1099K_BOX1A_FACT_TYPE = "tax.us.2025.f1099k.box1a-gross-amount"
_F1099K_ENTERED_FACT_TYPE = "tax.us.2025.f1099k.error-or-personal-loss-amount"
_F1099K_COMPUTATION_SYMBOLS = {
    "tax.us.2025.f1099k.amount-realized": "amountRealized",
    "tax.us.2025.f1099k.selling-expenses": "sellingExpenses",
    "tax.us.2025.f1099k.net-proceeds": "netProceeds",
    "tax.us.2025.f1099k.adjusted-basis": "adjustedBasis",
    "tax.us.2025.f1099k.expected-box1a-gross-amount": "expectedBox1aGrossAmount",
}
_F1099K_COMPARISONS = {
    "supported-loss": "net proceeds < adjusted basis",
    "unsupported-gain": "net proceeds > adjusted basis",
    "break-even-sale": "net proceeds == adjusted basis",
}


def _extract_f1099k_statement_keys(symbol: str) -> dict[str, str]:
    """Parse identity keys from the statement suffix of a Form 1099-K symbol."""
    suffix = str(symbol).partition("|")[2]
    last_seg = suffix.split("|")[-1]
    keys: dict[str, str] = {}
    for part in last_seg.split(","):
        if "=" in part:
            k, _, v = part.partition("=")
            keys[k.strip()] = v.strip()
    return keys


def _f1099k_statement_assumptions(
    reason_finding: Mapping[str, Any],
    publications_by_id: Mapping[str, Mapping[str, Any]],
    state: FindingState,
) -> Any:
    """Collect declared_default input pins on the reason finding, or 'none' if empty."""
    default_pins = [
        pin for pin in reason_finding.get("pins", []) or []
        if isinstance(pin, Mapping)
        and pin.get("role") == "input"
        and pin.get("origin") == "declared_default"
    ]
    if not default_pins:
        return "none"
    assumptions: list[dict[str, Any]] = []
    for pin in default_pins:
        pin_id = pin.get("id")
        if not pin_id:
            continue
        pub = publications_by_id.get(str(pin_id))
        if pub is None and hasattr(state, "findings"):
            pub = state.findings.get(str(pin_id))
        if pub is None:
            continue
        fact_id = (
            pub.get("resolved_input", {}).get("fact_id")
            or pub.get("fact_id")
            or str(pub.get("symbol", ""))
        )
        val = pub.get("value")
        if val == "not-asked":
            continue
        default_val: Any
        try:
            default_val = _numeric_value(val, symbol=str(pub.get("symbol", "")))
        except (PresentationModelError, InvalidOperation, ValueError, TypeError):
            default_val = val
        item: dict[str, Any] = {
            "factId": fact_id,
            "declaredDefault": default_val,
        }
        resolution = pub.get("resolution")
        if isinstance(resolution, Mapping) and isinstance(resolution.get("posture"), Mapping):
            raw_posture = resolution["posture"]
            posture_id = raw_posture.get("posture")
            scope = raw_posture.get("scope")
            finding_id = raw_posture.get("finding_id")
            if (
                isinstance(posture_id, str) and posture_id
                and isinstance(scope, str) and scope
                and isinstance(finding_id, str) and finding_id
            ):
                item["posture"] = {
                    "posture": posture_id,
                    "scope": scope,
                    "findingId": finding_id,
                }
        assumptions.append(item)
    return assumptions if assumptions else "none"


def _f1099k_statement_computation(
    reason_finding: Mapping[str, Any],
    publications_by_id: Mapping[str, Mapping[str, Any]],
    *,
    publications: Sequence[Any] = (),
    statement_keys: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Extract the 5 recorded Form 1099-K computation figures and comparison from published findings."""
    result: dict[str, Any] = {
        "amountRealized": "missing",
        "sellingExpenses": "missing",
        "netProceeds": "missing",
        "adjustedBasis": "missing",
        "expectedBox1aGrossAmount": "missing",
        "comparison": "not-computed",
    }
    for pin in reason_finding.get("pins", []) or []:
        if not isinstance(pin, Mapping):
            continue
        pin_id = pin.get("id")
        if not pin_id:
            continue
        pub = publications_by_id.get(str(pin_id))
        if pub is None:
            continue
        sym = str(pub.get("symbol", "")).split("|")[0]
        if sym in _F1099K_COMPUTATION_SYMBOLS:
            field_name = _F1099K_COMPUTATION_SYMBOLS[sym]
            val = pub.get("value")
            if val == "not-computed":
                result[field_name] = "not-computed"
            else:
                result[field_name] = _numeric_value(val, symbol=sym)

    missing_fields = {
        fact_id: field_name
        for fact_id, field_name in _F1099K_COMPUTATION_SYMBOLS.items()
        if result[field_name] == "missing"
    }
    if missing_fields and publications:
        if statement_keys is None:
            statement_keys = _extract_f1099k_statement_keys(str(reason_finding.get("symbol", "")))
        reason_payer = statement_keys.get("payer")
        reason_stmt = statement_keys.get("statement")
        reason_tax_year = statement_keys.get("tax-year")
        if (
            isinstance(reason_payer, str) and reason_payer
            and isinstance(reason_stmt, str) and reason_stmt
            and isinstance(reason_tax_year, str) and reason_tax_year
        ):
            target_identity = (reason_payer, reason_stmt, reason_tax_year)
            for pub_item in publications:
                pub_finding = getattr(pub_item, "finding", pub_item if isinstance(pub_item, Mapping) else None)
                if not isinstance(pub_finding, Mapping):
                    continue
                sym = str(pub_finding.get("symbol", ""))
                fact_id = pub_finding.get("fact_id") or sym.split("|")[0]
                if fact_id not in missing_fields:
                    continue
                fig_keys = _extract_f1099k_statement_keys(sym)
                if not fig_keys and pub_finding.get("fact_id"):
                    fig_keys = _extract_f1099k_statement_keys(str(pub_finding.get("fact_id", "")))
                fig_identity = (
                    fig_keys.get("payer"),
                    fig_keys.get("statement"),
                    fig_keys.get("tax-year"),
                )
                if fig_identity == target_identity:
                    field_name = missing_fields[fact_id]
                    val = pub_finding.get("value")
                    if val == "not-computed":
                        result[field_name] = "not-computed"
                    else:
                        result[field_name] = _numeric_value(val, symbol=sym)
                    del missing_fields[fact_id]
                    if not missing_fields:
                        break

    reason_val = str(reason_finding.get("value", ""))
    result["comparison"] = _F1099K_COMPARISONS.get(reason_val, "not-computed")
    return result


def _f1099k_statement_explanation(
    *,
    resolved_members: Sequence[Mapping[str, Any]],
    state: FindingState,
    publications: Sequence[Any],
    publications_by_id: Mapping[str, Mapping[str, Any]],
    dispositions: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """Project Form 1099-K statement computation and explanation per statement from the saved run."""
    current_statement_keys: list[dict[str, str]] = []
    entered: dict[tuple[tuple[str, str], ...], Any] = {}
    if hasattr(state, "findings") and state.findings and hasattr(state, "fact_state") and state.fact_state is not None:
        from packages.kernel.currency import compute_currency
        from packages.kernel.facts import facts_of
        current = compute_currency(state).current_finding_ids
        lattice = facts_of(state.fact_state, include_displaced=True)
        for fid, finding in state.findings.items():
            if fid in current and finding.get("fact_id") in lattice:
                fact = lattice[finding["fact_id"]]
                if fact.fact_type_id == _F1099K_BOX1A_FACT_TYPE:
                    k_dict = dict(fact.keys)
                    if k_dict not in current_statement_keys:
                        current_statement_keys.append(k_dict)
                elif fact.fact_type_id == _F1099K_ENTERED_FACT_TYPE:
                    entered[tuple(sorted(dict(fact.keys).items()))] = finding["value"]

    reason_publications = [
        getattr(pub, "finding", pub) for pub in publications
        if isinstance(getattr(pub, "finding", pub), Mapping)
        and str(getattr(pub, "finding", pub).get("symbol", "")).startswith(_F1099K_REASON_SYMBOL)
    ]

    # If no statement keys were discovered from finding state, discover from publications and dispositions as fallback
    if not current_statement_keys:
        for rf in reason_publications:
            keys = _extract_f1099k_statement_keys(str(rf.get("symbol", "")))
            if keys and keys not in current_statement_keys:
                current_statement_keys.append(keys)
        if dispositions:
            for row in dispositions:
                if (
                    isinstance(row, Mapping)
                    and str(row.get("symbol", "")).startswith(_F1099K_REASON_SYMBOL)
                ):
                    keys = _extract_f1099k_statement_keys(str(row["symbol"]))
                    if keys and keys not in current_statement_keys:
                        current_statement_keys.append(keys)

    if not current_statement_keys and not reason_publications:
        return None

    # Statement entity ids are composed by joining payer, year and reference, so
    # two statements with different full identities can share one entity id. A
    # statement keeps its entity id as its explanation key only while that id
    # names exactly one current statement; otherwise every statement sharing it
    # is keyed by its full Box 1a fact identity, which is collision-safe. The
    # reader never trusts the key: it matches each entry's recorded statementKeys.
    statement_id_counts: dict[str, int] = {}
    for sk in current_statement_keys:
        sid = sk.get("statement")
        if sid:
            statement_id_counts[sid] = statement_id_counts.get(sid, 0) + 1

    explanations: dict[str, Any] = {}
    for stmt_keys in sorted(
        current_statement_keys,
        key=lambda k: (k.get("tax-year", ""), k.get("payer", ""), k.get("statement", "")),
    ):
        stmt_id = stmt_keys.get("statement") or str(stmt_keys)
        target_tuple = tuple(sorted(stmt_keys.items()))

        # 1. Match published reason finding if one exists
        matching_rf = None
        for rf in reason_publications:
            rf_keys = _extract_f1099k_statement_keys(str(rf.get("symbol", "")))
            if not rf_keys:
                for pin in rf.get("pins", []) or []:
                    if isinstance(pin, Mapping) and pin.get("role") == "input":
                        src = publications_by_id.get(str(pin.get("id"))) or (
                            state.findings.get(str(pin.get("id"))) if hasattr(state, "findings") else None
                        )
                        if src is not None:
                            src_keys = _extract_f1099k_statement_keys(str(src.get("fact_id", "")))
                            if src_keys.get("statement"):
                                rf_keys = src_keys
                                break
            if rf_keys and tuple(sorted(rf_keys.items())) == target_tuple:
                matching_rf = rf
                break

        if matching_rf is not None:
            comp = _f1099k_statement_computation(
                matching_rf,
                publications_by_id,
                publications=publications,
                statement_keys=stmt_keys,
            )
            assumptions = _f1099k_statement_assumptions(matching_rf, publications_by_id, state)
            reason_val = str(matching_rf.get("value", ""))

            expl_data = {
                "statementKeys": stmt_keys,
                "reason": reason_val,
                "computation": comp,
                "assumptions": assumptions,
            }
        else:
            # 2. Blocked reason: capture blocked code and missing dependencies from dispositions
            blocked_row = None
            if dispositions:
                for row in dispositions:
                    if not isinstance(row, Mapping) or row.get("disposition") != "blocked":
                        continue
                    sym = str(row.get("symbol", ""))
                    art_id = str(row.get("artifact_id", ""))
                    if sym.startswith(_F1099K_REASON_SYMBOL) or art_id == "tax.us.2025.rule.f1099k-statement-loss-reason":
                        row_keys = _extract_f1099k_statement_keys(sym)
                        if row_keys and tuple(sorted(row_keys.items())) == target_tuple:
                            blocked_row = row
                            break
            code = str((blocked_row or {}).get("code") or "DEPENDENCY_ABSENT")
            missing = list((blocked_row or {}).get("missing") or [])

            expl_data = {
                "statementKeys": stmt_keys,
                "disposition": "blocked",
                "code": code,
                "missing": missing,
                "computation": None,
                "assumptions": "none",
            }

        if target_tuple in entered:
            expl_data["enteredAmount"] = _numeric_value(entered[target_tuple], symbol=_F1099K_ENTERED_FACT_TYPE)

        explanation_key = (
            stmt_id
            if statement_id_counts.get(stmt_id, 0) == 1
            else fact_id_for(_F1099K_BOX1A_FACT_TYPE, target_tuple)
        )
        if explanation_key in explanations:
            raise PresentationModelError(
                f"duplicate Form 1099-K statement explanation key {explanation_key!r}"
            )
        explanations[explanation_key] = expl_data

    return explanations if explanations else None


def _validate_f1099k_statement_explanation(value: Any) -> None:
    path = "$.f1099kStatementExplanation"
    if not isinstance(value, Mapping):
        raise PresentationModelError(f"{path}: expected an object")
    if not value:
        raise PresentationModelError(f"{path}: expected non-empty mapping")

    # If legacy unkeyed dictionary (has 'computation' and 'assumptions' directly):
    if "computation" in value and "assumptions" in value:
        items: list[tuple[str, Any]] = [("<legacy>", value)]
    else:
        items = list(value.items())

    for stmt_id, stmt_data in items:
        sp = path if stmt_id == "<legacy>" else f"{path}[{stmt_id!r}]"
        if not isinstance(stmt_id, str) or not stmt_id:
            raise PresentationModelError(f"{path}: expected non-empty string statement identity key")
        if not isinstance(stmt_data, Mapping):
            raise PresentationModelError(f"{sp}: expected an object")
        _require_keys(
            stmt_data,
            frozenset({"computation", "assumptions"}),
            frozenset({"statementKeys", "reason", "disposition", "code", "missing", "enteredAmount"}),
            sp,
        )
        if "disposition" in stmt_data:
            disp = stmt_data["disposition"]
            if disp != "blocked":
                raise PresentationModelError(f"{sp}.disposition: expected 'blocked'")
            if "code" not in stmt_data or not isinstance(stmt_data["code"], str) or not stmt_data["code"]:
                raise PresentationModelError(f"{sp}.code: expected non-empty string")
            if "missing" not in stmt_data or not isinstance(stmt_data["missing"], list):
                raise PresentationModelError(f"{sp}.missing: expected a list")
        if "enteredAmount" in stmt_data and (
            not isinstance(stmt_data["enteredAmount"], (int, float)) or isinstance(stmt_data["enteredAmount"], bool)
        ):
            raise PresentationModelError(f"{sp}.enteredAmount: expected a number")
        if "reason" in stmt_data:
            reason = stmt_data["reason"]
            if not isinstance(reason, str) or not reason:
                raise PresentationModelError(f"{sp}.reason: expected non-empty string")
        assumptions = stmt_data["assumptions"]
        if assumptions != "none":
            if not isinstance(assumptions, list) or not assumptions:
                raise PresentationModelError(f"{sp}.assumptions: expected 'none' or a non-empty list")
            for idx, item in enumerate(assumptions):
                ipath = f"{sp}.assumptions[{idx}]"
                if not isinstance(item, Mapping):
                    raise PresentationModelError(f"{ipath}: expected an object")
                _require_keys(
                    item,
                    frozenset({"factId", "declaredDefault"}),
                    frozenset({"posture"}),
                    ipath,
                )
                if not isinstance(item["factId"], str) or not item["factId"]:
                    raise PresentationModelError(f"{ipath}.factId: expected non-empty string")
                if "posture" in item:
                    posture = item["posture"]
                    if not isinstance(posture, Mapping):
                        raise PresentationModelError(f"{ipath}.posture: expected an object")
                    _require_keys(
                        posture,
                        frozenset({"posture", "scope", "findingId"}),
                        frozenset(),
                        f"{ipath}.posture",
                    )
                    for pk in ("posture", "scope", "findingId"):
                        if not isinstance(posture[pk], str) or not posture[pk]:
                            raise PresentationModelError(f"{ipath}.posture.{pk}: expected non-empty string")
        comp = stmt_data["computation"]
        if comp is not None:
            if not isinstance(comp, Mapping):
                raise PresentationModelError(f"{sp}.computation: expected an object")
            _require_keys(
                comp,
                frozenset({
                    "amountRealized",
                    "sellingExpenses",
                    "netProceeds",
                    "adjustedBasis",
                    "expectedBox1aGrossAmount",
                    "comparison",
                }),
                frozenset(),
                f"{sp}.computation",
            )
            for k in (
                "amountRealized",
                "sellingExpenses",
                "netProceeds",
                "adjustedBasis",
                "expectedBox1aGrossAmount",
            ):
                val = comp[k]
                if not (isinstance(val, (int, float)) and not isinstance(val, bool)) and val not in ("not-computed", "missing"):
                    raise PresentationModelError(
                        f"{sp}.computation.{k}: expected number, 'not-computed', or 'missing'"
                    )
            comp_val = comp["comparison"]
            if not isinstance(comp_val, str) or not comp_val:
                raise PresentationModelError(f"{sp}.computation.comparison: expected non-empty string")
        if "statementKeys" in stmt_data:
            sk = stmt_data["statementKeys"]
            if not isinstance(sk, Mapping):
                raise PresentationModelError(f"{sp}.statementKeys: expected a mapping")


def _build(inputs: TopicInputs) -> dict[str, Any] | None:
    return _f1099k_statement_explanation(
        resolved_members=inputs.resolved_members, state=inputs.state,
        publications=inputs.publications, publications_by_id=inputs.publications_by_id,
        dispositions=inputs.dispositions,
    )


F1099K_STATEMENT = BlockTopic("f1099kStatementExplanation", _build, _validate_f1099k_statement_explanation)
