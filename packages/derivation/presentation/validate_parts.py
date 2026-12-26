"""Shared field, resolved-row, attachment, and calculation-view validators."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from packages.derivation.presentation.shared import (
    PresentationModelError,
    _KNOWN_DISPOSITIONS,
    _NUMERIC_DISPOSITIONS,
    _UNSAFE_STRING_PATTERN,
    _require_keys,
)
from packages.presentation.labels import has_sale_label_text


def _check_no_unsafe_strings(value: Any, path: str) -> None:
    if isinstance(value, str):
        if _UNSAFE_STRING_PATTERN.search(value):
            raise PresentationModelError(f"{path}: contains an unsafe serialization sequence")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _check_no_unsafe_strings(item, f"{path}[{index}]")
    elif isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str) or _UNSAFE_STRING_PATTERN.search(key):
                raise PresentationModelError(f"{path}: unsafe or non-string key {key!r}")
            _check_no_unsafe_strings(item, f"{path}.{key}")


def _validate_tie_breaker_decisions(rows: Any, path: str) -> None:
    """The optional child-count key: label, deciding fact, answer, and path.

    The sentence for that key lives on the page. This check rejects a missing
    or extra field. It does not accept a title gloss in place of the key.
    """
    if not isinstance(rows, list) or not rows:
        raise PresentationModelError(f"{path}: expected a non-empty list")
    required = frozenset({"childLabel", "factType", "answer", "path"})
    for index, row in enumerate(rows):
        row_path = f"{path}[{index}]"
        _require_keys(row, required, frozenset(), row_path)
        for key in ("childLabel", "factType", "answer", "path"):
            if not isinstance(row[key], str) or not row[key]:
                raise PresentationModelError(f"{row_path}.{key}: expected non-empty string")


def _validate_citation_site(site: Mapping[str, Any], path: str) -> None:
    _require_keys(site, frozenset({"siteId", "pinId", "pinVersion", "context"}), frozenset(), path)
    for key in ("siteId", "pinId", "pinVersion", "context"):
        if not isinstance(site[key], str) or not site[key]:
            raise PresentationModelError(f"{path}.{key}: expected non-empty string")


def _validate_authorization_provenance(authorization: Any, path: str) -> None:
    """The optional ``authorization.authorization_provenance(...)`` payload.

    The resolved standing authorization is represented on the production
    presentation root, not only on the in-memory coordinator outcome.
    """
    _require_keys(
        authorization,
        frozenset({"kind", "role", "status", "grant_id", "detail", "admitted"}),
        frozenset(),
        path,
    )
    if authorization["kind"] != "authorization" or authorization["role"] != "authorization":
        raise PresentationModelError(f"{path}: expected kind/role 'authorization'")
    if not isinstance(authorization["status"], str) or not authorization["status"]:
        raise PresentationModelError(f"{path}.status: expected non-empty string")
    if authorization["grant_id"] is not None and not isinstance(authorization["grant_id"], str):
        raise PresentationModelError(f"{path}.grant_id: expected string or null")
    if not isinstance(authorization["detail"], dict):
        raise PresentationModelError(f"{path}.detail: expected an object")
    if not isinstance(authorization["admitted"], bool):
        raise PresentationModelError(f"{path}.admitted: expected boolean")


def _validate_assumed_closures(resolved: Mapping[str, Any], path: str) -> None:
    if "assumedClosures" not in resolved:
        return
    rows = resolved["assumedClosures"]
    if not isinstance(rows, list) or not rows:
        raise PresentationModelError(f"{path}.assumedClosures: expected a non-empty list")
    for index, row in enumerate(rows):
        rp = f"{path}.assumedClosures[{index}]"
        _require_keys(row, frozenset({"family", "question"}), frozenset(), rp)
        if not all(isinstance(row[key], str) and row[key] for key in ("family", "question")):
            raise PresentationModelError(f"{rp}: expected non-empty strings")


def _validate_assumption_tree(model: Mapping[str, Any]) -> None:
    """Validate cross-node invariants of ``assumptionTree`` beyond JSON Schema."""
    if "assumptionTree" not in model:
        return
    tree = model["assumptionTree"]
    path = "$.assumptionTree"
    _require_keys(tree, frozenset({"roots", "nodes"}), frozenset(), path)
    roots = tree["roots"]
    nodes = tree["nodes"]
    if not isinstance(roots, list) or not isinstance(nodes, dict):
        raise PresentationModelError(f"{path}: expected roots list and nodes mapping")
    seen_roots: set[str] = set()
    for index, root_id in enumerate(roots):
        if not isinstance(root_id, str) or not root_id or root_id not in nodes:
            raise PresentationModelError(f"{path}.roots[{index}]: unknown root node {root_id!r}")
        if root_id in seen_roots:
            raise PresentationModelError(f"{path}.roots[{index}]: duplicate root node {root_id!r}")
        seen_roots.add(root_id)
    if nodes and not roots:
        raise PresentationModelError(f"{path}.roots: non-empty tree must name at least one root")

    for key, node in nodes.items():
        np = f"{path}.nodes.{key}"
        if not isinstance(node, dict):
            raise PresentationModelError(f"{np}: expected an object")
        if node.get("nodeId") != key:
            raise PresentationModelError(f"{np}.nodeId: must match map key {key!r}")
        children = node.get("children")
        if not isinstance(children, list):
            raise PresentationModelError(f"{np}.children: expected a list")
        seen_children: set[str] = set()
        for ci, child_id in enumerate(children):
            if not isinstance(child_id, str) or not child_id or child_id not in nodes:
                raise PresentationModelError(f"{np}.children[{ci}]: unknown child node {child_id!r}")
            if child_id in seen_children:
                raise PresentationModelError(f"{np}.children[{ci}]: duplicate child node {child_id!r}")
            seen_children.add(child_id)

    active: set[str] = set()
    done: set[str] = set()

    def check_acyclic(node_id: str) -> None:
        if node_id in active:
            raise PresentationModelError(f"{path}.nodes.{node_id}: cyclic assumption tree")
        if node_id in done:
            return
        active.add(node_id)
        for child_id in nodes[node_id]["children"]:
            check_acyclic(child_id)
        active.remove(node_id)
        done.add(node_id)

    for node_id in nodes:
        check_acyclic(node_id)

    _check_no_unsafe_strings(tree, path)


def _validate_resolved(resolved: Mapping[str, Any], path: str) -> None:
    if not isinstance(resolved, dict) or "disposition" not in resolved:
        raise PresentationModelError(f"{path}: missing disposition")
    disposition = resolved["disposition"]
    if disposition not in _KNOWN_DISPOSITIONS:
        raise PresentationModelError(f"{path}.disposition: unknown disposition {disposition!r}")
    if disposition in _NUMERIC_DISPOSITIONS:
        _require_keys(resolved, frozenset({"disposition", "value", "act"}), frozenset(), path)
        if not isinstance(resolved["value"], (int, float)) or isinstance(resolved["value"], bool):
            raise PresentationModelError(f"{path}.value: expected a number")
        if not isinstance(resolved["act"], dict):
            raise PresentationModelError(f"{path}.act: expected an object")
    elif disposition == "published_categorical":
        _require_keys(resolved, frozenset({"disposition", "act"}), frozenset(), path)
        if not isinstance(resolved["act"], dict):
            raise PresentationModelError(f"{path}.act: expected an object")
    elif disposition == "blocked":
        _require_keys(resolved, frozenset({"disposition", "activeCodes", "act"}), frozenset({"reasons"}), path)
        if resolved["act"] is not None:
            raise PresentationModelError(f"{path}.act: must be null for a blocked line")
        if not isinstance(resolved["activeCodes"], list) or not all(isinstance(c, str) for c in resolved["activeCodes"]):
            raise PresentationModelError(f"{path}.activeCodes: expected a list of strings")
        if "reasons" in resolved:
            reasons = resolved["reasons"]
            if not isinstance(reasons, list) or not reasons:
                raise PresentationModelError(f"{path}.reasons: expected a non-empty list")
            for index, reason in enumerate(reasons):
                rp = f"{path}.reasons[{index}]"
                _require_keys(reason, frozenset({"sentence"}), frozenset({
                    "factId", "statementLabel", "statementPayerLabel", "memberLabel", "memberOrdinal", "saleLabel",
                    "box7LossGroup",
                }), rp)
                if not isinstance(reason["sentence"], str) or not reason["sentence"]:
                    raise PresentationModelError(f"{rp}.sentence: expected non-empty string")
                if "memberLabel" in reason and (not isinstance(reason["memberLabel"], str) or not reason["memberLabel"]):
                    raise PresentationModelError(f"{rp}.memberLabel: expected non-empty string")
                if "memberOrdinal" in reason and ("memberLabel" not in reason
                                                  or not isinstance(reason["memberOrdinal"], int)
                                                  or isinstance(reason["memberOrdinal"], bool)
                                                  or reason["memberOrdinal"] < 1):
                    raise PresentationModelError(f"{rp}.memberOrdinal: expected a positive integer beside memberLabel")
                if "factId" in reason and (not isinstance(reason["factId"], str) or not reason["factId"]):
                    raise PresentationModelError(f"{rp}.factId: expected non-empty string")
                if "saleLabel" in reason:
                    name = reason["saleLabel"]
                    if set(reason) != {"sentence", "saleLabel"} or not has_sale_label_text(name):
                        raise PresentationModelError(f"{rp}.saleLabel: expected a display-only recorded sale name")
                label = reason.get("statementLabel", {})
                if not isinstance(label, dict) or not all(isinstance(v, str) and v for v in label.values()) \
                        or set(label) - {"lender", "statement", "taxYear"}:
                    raise PresentationModelError(f"{rp}.statementLabel: expected lender/statement/taxYear strings")
                if "statementPayerLabel" in reason:
                    name = reason["statementPayerLabel"]
                    if (not isinstance(name, str) or not name.strip()
                            or not label.get("statement", "").strip() or not label.get("taxYear", "").strip()
                            or "memberLabel" in reason or "factId" in reason):
                        raise PresentationModelError(f"{rp}.statementPayerLabel: expected a recorded name beside a statement")
                if "box7LossGroup" in reason:
                    group = reason["box7LossGroup"]
                    if (not isinstance(group, str) or not group.strip()
                            or not label.get("statement", "").strip() or not label.get("taxYear", "").strip()
                            or "memberLabel" in reason or "factId" in reason or "saleLabel" in reason):
                        raise PresentationModelError(
                            f"{rp}.box7LossGroup: expected a declared grouping key beside a statement"
                        )
    else:  # guard_inapplicable
        _require_keys(resolved, frozenset({"disposition", "act"}), frozenset(), path)
        if resolved["act"] is not None:
            raise PresentationModelError(f"{path}.act: must be null for a guard-inapplicable line")


_ATTACHMENT_DISPOSITIONS = frozenset({"published", "blocked", "guard_inapplicable"})


def _validate_attachment_resolved(resolved: Mapping[str, Any], path: str) -> None:
    """An attachment status entry (ADR-0056): always the same three keys,
    across all three dispositions - unlike a field row, an attachment has no
    single numeric/categorical value of its own to carry. A blocked one may
    also carry the questions for the answers it waits on itself."""
    _require_keys(resolved, frozenset({"disposition", "activeCodes", "act"}), frozenset({"reasons"}), path)
    disposition = resolved.get("disposition")
    if disposition not in _ATTACHMENT_DISPOSITIONS:
        raise PresentationModelError(f"{path}.disposition: unknown attachment disposition {disposition!r}")
    if not isinstance(resolved["activeCodes"], list) or not all(isinstance(c, str) for c in resolved["activeCodes"]):
        raise PresentationModelError(f"{path}.activeCodes: expected a list of strings")
    if resolved["act"] is not None:
        raise PresentationModelError(f"{path}.act: must be null for an attachment status entry")
    if "reasons" in resolved:
        reasons = resolved["reasons"]
        if disposition != "blocked" or not isinstance(reasons, list) or not reasons or not all(
            isinstance(reason, dict) and set(reason) == {"sentence"} and isinstance(reason["sentence"], str) and reason["sentence"]
            for reason in reasons
        ):
            raise PresentationModelError(f"{path}.reasons: expected sentences on a blocked attachment")


def _validate_calculation_view(view: Any) -> None:
    path = "$.calculationView"
    _require_keys(view, frozenset({"integrated", "amountSymbol", "groups"}), frozenset(), path)
    if view["integrated"] is not False:
        raise PresentationModelError(f"{path}.integrated: must be false")
    if not isinstance(view["amountSymbol"], str) or not view["amountSymbol"]:
        raise PresentationModelError(f"{path}.amountSymbol: expected non-empty string")
    groups = view["groups"]
    if not isinstance(groups, list) or not groups:
        raise PresentationModelError(f"{path}.groups: expected a non-empty list")
    seen: set[str] = set()

    def check_missing(entries: Any, where: str) -> None:
        if not isinstance(entries, list):
            raise PresentationModelError(f"{where}: expected a list")
        shapes = {"diagnostic": {"kind", "value"}, "symbol": {"kind", "value"},
                  "text": {"kind", "value"}, "parameter": {"kind", "id"},
                  "finding": {"kind", "findingId"}}
        for mi, entry in enumerate(entries):
            mp = f"{where}[{mi}]"
            if not isinstance(entry, Mapping) or entry.get("kind") not in shapes:
                raise PresentationModelError(f"{mp}: invalid classified missing entry")
            kind = entry["kind"]
            optional = {"factId", "symbol"} if kind == "finding" else {"version"} if kind == "parameter" else set()
            _require_keys(entry, frozenset(shapes[kind]), frozenset(optional), mp)
            for key in (shapes[kind] - {"kind"}) | (set(entry) & optional):
                if not isinstance(entry[key], str):
                    raise PresentationModelError(f"{mp}.{key}: expected string")
                if not entry[key]:
                    raise PresentationModelError(f"{mp}.{key}: expected non-empty string")
            if kind == "finding" and not any(key in entry for key in ("factId", "symbol")):
                raise PresentationModelError(f"{mp}: finding missing entry requires recorded factId or symbol")

    def check_pins(pins: Any, where: str) -> None:
        if not isinstance(pins, list):
            raise PresentationModelError(f"{where}: expected a list")
        for pi, pin in enumerate(pins):
            if not isinstance(pin, Mapping):
                raise PresentationModelError(f"{where}[{pi}]: expected a pin object")
            if pin.get("role") == "parameter" and ("origin" in pin or "basisOrigin" in pin):
                raise PresentationModelError(f"{where}[{pi}]: parameter pin cannot carry origin")

    for index, group in enumerate(groups):
        p = f"{path}.groups[{index}]"
        required = {"symbol", "factId", "ruleId", "ruleVersion", "disposition", "pins", "nodes", "responsibilities", "statementOutcome", "sourceFindings", "assumptions"}
        optional = {"statementLabel", "findingId", "value", "missing", "lineNote", "code"}
        _require_keys(group, frozenset(required), frozenset(optional), p)
        for key in ("symbol", "factId", "ruleId", "ruleVersion"):
            if not isinstance(group[key], str) or not group[key]:
                raise PresentationModelError(f"{p}.{key}: expected non-empty string")
        if group["symbol"] != f"{view['amountSymbol']}|{group['factId']}":
            raise PresentationModelError(f"{p}.symbol: does not match the exact keyed amount symbol")
        if group["symbol"] in seen:
            raise PresentationModelError(f"{p}.symbol: duplicate keyed amount")
        seen.add(group["symbol"])
        disposition = group["disposition"]
        if disposition not in {"published", "blocked", "inapplicable"}:
            raise PresentationModelError(f"{p}.disposition: unknown disposition {disposition!r}")
        if disposition == "published":
            if not isinstance(group.get("findingId"), str) or "value" not in group:
                raise PresentationModelError(f"{p}: published amount requires findingId and value")
            if "missing" in group or "code" in group:
                raise PresentationModelError(f"{p}: missing and code are forbidden on a published amount")
        elif disposition == "blocked":
            if ("findingId" in group or "value" in group or not isinstance(group.get("missing"), list)
                or not isinstance(group.get("code"), str) or not group["code"]):
                raise PresentationModelError(f"{p}: blocked amount requires missing and code, and forbids a value")
            check_missing(group["missing"], f"{p}.missing")
        elif "code" in group:
            raise PresentationModelError(f"{p}.code: forbidden on a non-blocked amount")
        elif any(key in group for key in ("findingId", "value", "missing")):
            raise PresentationModelError(f"{p}: inapplicable amount cannot carry a value or missing list")
        if not isinstance(group["pins"], list) or not isinstance(group["nodes"], list) or not isinstance(group["responsibilities"], list):
            raise PresentationModelError(f"{p}: pins, nodes and responsibilities must be lists")
        check_pins(group["pins"], f"{p}.pins")
        if not isinstance(group["sourceFindings"], list) or not isinstance(group["assumptions"], list):
            raise PresentationModelError(f"{p}: sourceFindings and assumptions must be lists")
        source_ids: set[str] = set()
        for si, source in enumerate(group["sourceFindings"]):
            sp = f"{p}.sourceFindings[{si}]"
            _require_keys(source, frozenset({"findingId", "factId", "value", "factTypeId", "factTypeVersion", "factTypeTitle"}), frozenset({"label", "origin"}), sp)
            if not all(isinstance(source.get(k), str) and source[k] for k in ("findingId", "factId", "factTypeId", "factTypeVersion", "factTypeTitle")):
                raise PresentationModelError(f"{sp}: finding and fact-type identity fields must be non-empty strings")
            if source["findingId"] in source_ids:
                raise PresentationModelError(f"{sp}.findingId: duplicate source finding")
            source_ids.add(source["findingId"])
            if "label" in source and (not isinstance(source["label"], str) or not source["label"]):
                raise PresentationModelError(f"{sp}.label: expected non-empty recorded label")
            if source.get("origin") not in {None, "assertion", "declared_default"}:
                raise PresentationModelError(f"{sp}.origin: invalid origin")
        assumption_ids: set[tuple[str, str, str]] = set()
        for ai, assumption in enumerate(group["assumptions"]):
            ap = f"{p}.assumptions[{ai}]"
            _require_keys(assumption, frozenset({"id", "version", "value", "consumerRuleId", "consumerFindingId"}), frozenset(), ap)
            if not all(isinstance(assumption.get(k), str) and assumption[k] for k in ("id", "version", "consumerRuleId")):
                raise PresentationModelError(f"{ap}: malformed parameter assumption")
            if assumption["consumerFindingId"] is not None and not isinstance(assumption["consumerFindingId"], str):
                raise PresentationModelError(f"{ap}.consumerFindingId: expected string or null")
            identity = (assumption["id"], assumption["version"], assumption["consumerRuleId"])
            if identity in assumption_ids:
                raise PresentationModelError(f"{ap}: duplicate assumption consumer")
            assumption_ids.add(identity)
        for ni, node in enumerate(group["nodes"]):
            np = f"{p}.nodes[{ni}]"
            _require_keys(node, frozenset({"findingId", "ruleId", "ruleVersion", "symbol", "value", "pins"}), frozenset({"basisOrigin"}), np)
            if not isinstance(node["pins"], list) or node.get("basisOrigin") not in {None, "assertion", "declared_default"}:
                raise PresentationModelError(f"{np}: malformed pins or basisOrigin")
            check_pins(node["pins"], f"{np}.pins")
        if "statementLabel" in group:
            label = group["statementLabel"]
            _require_keys(label, frozenset(), frozenset({"lender", "statement", "taxYear"}), f"{p}.statementLabel")
            if not label or any(not isinstance(v, str) or not v for v in label.values()):
                raise PresentationModelError(f"{p}.statementLabel: expected non-empty recorded labels")
        if "lineNote" in group and (not isinstance(group["lineNote"], str) or not group["lineNote"]):
            raise PresentationModelError(f"{p}.lineNote: expected non-empty string")
        outcome = group["statementOutcome"]
        _require_keys(outcome, frozenset({"route", "statementScope", "conclusion", "responsibilityFailures"}), frozenset(), f"{p}.statementOutcome")
        for axis_name in ("route", "statementScope", "conclusion"):
            axis = outcome[axis_name]
            _require_keys(axis, frozenset({"interpretation"}), frozenset({"ruleId", "ruleVersion", "readerRole", "symbol", "disposition", "code", "pins", "findingId", "value", "missing", "claims", "factId", "label", "suppliedFindingId", "suppliedValue", "claimType", "claimTypeVersion"}), f"{p}.statementOutcome.{axis_name}")
            if not isinstance(axis["interpretation"], str) or not axis["interpretation"]:
                raise PresentationModelError(f"{p}.statementOutcome.{axis_name}.interpretation: expected string")
            if "ruleId" in axis and (not isinstance(axis.get("readerRole"), str) or not isinstance(axis.get("ruleVersion"), str)):
                raise PresentationModelError(f"{p}.statementOutcome.{axis_name}: producer identity is incomplete")
            disposition = axis.get("disposition")
            if disposition == "blocked":
                if "findingId" in axis or "value" in axis or "missing" not in axis:
                    raise PresentationModelError(f"{p}.statementOutcome.{axis_name}: malformed blocked outcome")
            elif disposition == "published":
                if not isinstance(axis.get("findingId"), str) or "value" not in axis or "missing" in axis:
                    raise PresentationModelError(f"{p}.statementOutcome.{axis_name}: malformed published outcome")
            elif disposition == "inapplicable":
                if any(k in axis for k in ("findingId", "value", "missing")):
                    raise PresentationModelError(f"{p}.statementOutcome.{axis_name}: inapplicable outcome carries a result")
            elif disposition is not None:
                raise PresentationModelError(f"{p}.statementOutcome.{axis_name}: unknown disposition")
            if "missing" in axis:
                if disposition != "blocked":
                    raise PresentationModelError(f"{p}.statementOutcome.{axis_name}.missing: only allowed for blocked outcomes")
                check_missing(axis["missing"], f"{p}.statementOutcome.{axis_name}.missing")
            if "claims" in axis:
                if not isinstance(axis["claims"], list):
                    raise PresentationModelError(f"{p}.statementOutcome.{axis_name}.claims: expected a list")
                for ci, claim in enumerate(axis["claims"]):
                    cp = f"{p}.statementOutcome.{axis_name}.claims[{ci}]"
                    claim_optional = {"ruleId", "ruleVersion", "readerRole", "symbol", "disposition", "code", "pins", "findingId", "value", "missing", "label", "claimType", "claimTypeVersion", "suppliedFindingId", "suppliedValue"}
                    _require_keys(claim, frozenset({"interpretation", "factId"}), frozenset(claim_optional), cp)
                    if not all(isinstance(claim[k], str) and claim[k] for k in ("interpretation", "factId")):
                        raise PresentationModelError(f"{cp}: interpretation and factId must be non-empty strings")
                    if "label" in claim and (not isinstance(claim["label"], str) or not claim["label"]):
                        raise PresentationModelError(f"{cp}.label: expected a recorded non-empty label")
                    if "missing" in claim:
                        check_missing(claim["missing"], f"{cp}.missing")
                    if "ruleId" in claim and (not isinstance(claim.get("readerRole"), str) or not isinstance(claim.get("ruleVersion"), str)):
                        raise PresentationModelError(f"{cp}: classifier producer identity is incomplete")
                    if "claimTypeVersion" in claim and not isinstance(claim["claimTypeVersion"], str):
                        raise PresentationModelError(f"{cp}.claimTypeVersion: expected string")
                    if "pins" in claim:
                        check_pins(claim["pins"], f"{cp}.pins")
        if not isinstance(outcome["responsibilityFailures"], list):
            raise PresentationModelError(f"{p}.statementOutcome.responsibilityFailures: expected a list")
        for fi, failure in enumerate(outcome["responsibilityFailures"]):
            fp = f"{p}.statementOutcome.responsibilityFailures[{fi}]"
            _require_keys(failure, frozenset({"ruleId", "symbol", "code", "missing", "explainedBy"}), frozenset(), fp)
            if not all(isinstance(failure[k], str) for k in ("ruleId", "symbol", "code")) or not isinstance(failure["explainedBy"], list):
                raise PresentationModelError(f"{fp}: malformed responsibility failure")
            check_missing(failure["missing"], f"{fp}.missing")
        for rindex, responsibility in enumerate(group["responsibilities"]):
            rp = f"{p}.responsibilities[{rindex}]"
            _require_keys(responsibility, frozenset({"ruleId", "ruleVersion", "symbol", "findingId", "value", "pins"}), frozenset({"wording"}), rp)
            for key in ("ruleId", "ruleVersion", "symbol", "findingId"):
                if not isinstance(responsibility[key], str) or not responsibility[key]:
                    raise PresentationModelError(f"{rp}.{key}: expected non-empty string")
            if not isinstance(responsibility["pins"], list):
                raise PresentationModelError(f"{rp}.pins: expected a list")
            check_pins(responsibility["pins"], f"{rp}.pins")
            if "wording" in responsibility and (not isinstance(responsibility["wording"], str) or not responsibility["wording"]):
                raise PresentationModelError(f"{rp}.wording: expected non-empty string")
        if (outcome["conclusion"].get("interpretation") != "published"
            and (group["responsibilities"] or "lineNote" in group)):
            raise PresentationModelError(f"{p}: responsibilities and lineNote require a published conclusion")
        if outcome["conclusion"].get("interpretation") == "published":
            if (outcome["route"].get("interpretation") != "bare"
                or outcome["statementScope"].get("interpretation") != "no-whole-amount-disqualifier"):
                raise PresentationModelError(f"{p}: published bare conclusion lacks its required outcome axes")
        if "lineNote" in group:
            conclusion_fid = outcome["conclusion"].get("findingId")
            if not isinstance(conclusion_fid, str) or not any(
                any(pin.get("id") == conclusion_fid for pin in resp.get("pins", []) if isinstance(pin, Mapping))
                for resp in group["responsibilities"]
            ):
                raise PresentationModelError(f"{p}.lineNote: requires a published responsibility pinned to the conclusion")
