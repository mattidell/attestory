"""Generic assumption tree projector from recorded run resolutions and rule basis.

Builds ``assumptionTree`` for ``presentation-model.v1`` solely from what the
run published or recorded (published finding resolutions, blocked disposition
resolutions, input pins, and declared ``layered`` / ``basis`` metadata on the
resolved rules). Never re-evaluates rules and never invents values.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from packages.derivation.answer_trace import member_fact_types
from packages.derivation.presentation.conflicts import build_conflict, resolution_item
from packages.derivation.presentation.shared import PresentationModelError
from packages.derivation.source_authority import SOURCE_COMPLETENESS_POSTURE
from packages.kernel.facts import Fact, facts_of
from packages.kernel.findings import FindingState

_PRODUCER_ROLES = frozenset({"computation", "applicability", "field-mapping", "cross-form-bridge"})


def _subject_keys(symbol: str, fact_map: Mapping[str, Fact]) -> list[dict[str, str]]:
    if "|" not in symbol:
        return []
    subject_fact_id = symbol.partition("|")[2]
    fact = fact_map.get(subject_fact_id)
    if fact is not None:
        return [{"name": name, "value": value} for name, value in fact.keys]
    # A per-subject result is named by its symbol and its subject's fact; an
    # assumed answer about a person is named by its own fact alone.
    _, sep, raw_keys = subject_fact_id.partition("|")
    if not sep:
        raw_keys = subject_fact_id
    keys: list[dict[str, str]] = []
    for part in raw_keys.split(","):
        name, eq, value = part.partition("=")
        if eq and name and value:
            keys.append({"name": name, "value": value})
    return keys


def _descriptions_for_rule(rule: Mapping[str, Any] | None) -> dict[str, str]:
    if rule is None or not isinstance(rule.get("layered"), Mapping):
        return {}
    layered = rule["layered"]
    descriptions: dict[str, str] = {}
    node = layered.get("node")
    if isinstance(node, Mapping):
        ft, desc = node.get("fact_type"), node.get("description")
        if isinstance(ft, Mapping) and isinstance(ft.get("id"), str) and isinstance(desc, str):
            descriptions[ft["id"]] = desc
    for child in layered.get("children") or ():
        if not isinstance(child, Mapping) or not isinstance(child.get("description"), str):
            continue
        if isinstance(child.get("symbol"), str):
            descriptions[child["symbol"]] = child["description"]
        elif isinstance(child.get("fact_type"), Mapping) and isinstance(child["fact_type"].get("id"), str):
            descriptions[child["fact_type"]["id"]] = child["description"]
    return descriptions


def _rule_basis(rule: Mapping[str, Any] | None) -> dict[str, list[str]] | None:
    if rule is None or "basis" not in rule:
        return None
    basis = rule["basis"]
    if not isinstance(basis, Mapping) or set(basis) != {"said", "derived", "assumed", "left_with_person"}:
        raise PresentationModelError(f"{rule.get('id')!r}@{rule.get('version')!r} has a malformed declared basis")
    for key in ("said", "derived", "assumed", "left_with_person"):
        items = basis[key]
        if not isinstance(items, list) or not all(isinstance(s, str) and s.strip() for s in items):
            raise PresentationModelError(
                f"{rule.get('id')!r}@{rule.get('version')!r} has malformed basis group {key!r}"
            )
    return {
        "said": list(basis["said"]),
        "derived": list(basis["derived"]),
        "assumed": list(basis["assumed"]),
        "leftWithPerson": list(basis["left_with_person"]),
    }


def _posture_finding_for_closure(
    finding: Mapping[str, Any], publications_by_id: Mapping[str, Mapping[str, Any]], state: FindingState,
) -> str:
    prefix = SOURCE_COMPLETENESS_POSTURE + "|"
    for pin in finding.get("pins") or ():
        if not isinstance(pin, Mapping) or pin.get("role") != "input":
            continue
        pid = pin.get("id")
        if not isinstance(pid, str) or not pid:
            continue
        recorded = state.findings.get(pid)
        if recorded is not None:
            fact_id = str(recorded.get("fact_id") or "")
            if fact_id == SOURCE_COMPLETENESS_POSTURE or fact_id.startswith(prefix):
                return pid
        published = publications_by_id.get(pid)
        if published is not None and published.get("symbol") == SOURCE_COMPLETENESS_POSTURE:
            return pid
    raise PresentationModelError(
        f"finding {finding.get('id')!r} records closure_basis without a source-completeness posture pin"
    )


def _posture_closed_families(
    finding: Mapping[str, Any],
    closure_basis: Sequence[Mapping[str, Any]],
    publications_by_id: Mapping[str, Mapping[str, Any]],
    state: FindingState,
) -> list[dict[str, Any]]:
    posture_fid = _posture_finding_for_closure(finding, publications_by_id, state)
    rows: list[dict[str, Any]] = []
    for entry in sorted(closure_basis, key=lambda row: str(row.get("family", ""))):
        family = entry.get("family")
        if not isinstance(family, str) or not family:
            raise PresentationModelError(f"finding {finding.get('id')!r} has a closure_basis row without a family")
        item: dict[str, Any] = {
            "family": family,
            "posture": {"posture": SOURCE_COMPLETENESS_POSTURE, "scope": family, "findingId": posture_fid},
        }
        horizon_id = entry.get("horizon_id")
        if isinstance(horizon_id, str) and horizon_id:
            item["horizonId"] = horizon_id
        rows.append(item)
    return rows


def _partition_resolution_items(
    resolution: Mapping[str, Any],
    *,
    descriptions: Mapping[str, str],
    publications_by_id: Mapping[str, Mapping[str, Any]],
    state: FindingState,
    published_node_value: tuple[bool, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    said: list[dict[str, Any]] = []
    derived: list[dict[str, Any]] = []
    assumed: list[dict[str, Any]] = []
    unresolved: list[dict[str, Any]] = []
    missing: list[dict[str, Any]] = []

    raw_posture = resolution.get("posture")
    posture_obj: dict[str, str] | None = (
        {"posture": str(raw_posture["posture"]), "scope": str(raw_posture["scope"]),
         "findingId": str(raw_posture["finding_id"])}
        if isinstance(raw_posture, Mapping) else None
    )
    node_source = resolution.get("node")
    for item in resolution.get("items") or ():
        source, provenance = str(item["source"]), item["provenance"]
        if provenance == "assumed":
            if posture_obj is None:
                raise PresentationModelError(f"assumed item {source!r} on node {node_source!r} is missing its posture")
            entry: dict[str, Any] = {"source": source, "posture": dict(posture_obj)}
            if source in descriptions:
                entry["description"] = descriptions[source]
            if published_node_value[0] and source == node_source:
                entry["value"] = published_node_value[1]
            assumed.append(entry)
        elif provenance == "missing":
            missing.append(resolution_item(
                source, descriptions=descriptions, publications_by_id=publications_by_id, state=state,
            ))
        elif provenance in ("said", "derived", "unresolved"):
            built = resolution_item(
                source, descriptions=descriptions, finding_id=str(item["finding_id"]),
                publications_by_id=publications_by_id, state=state,
            )
            (said if provenance == "said" else derived if provenance == "derived" else unresolved).append(built)
        else:
            raise PresentationModelError(f"unknown resolution provenance {provenance!r}")

    # When the runner supplies a standing default without assuming individual
    # children (childless or any_proves nodes, including level="granular" when
    # explicit children did not prove), record the node itself under assumed.
    if posture_obj is not None and not assumed and isinstance(node_source, str) and node_source:
        entry = {"source": node_source, "posture": dict(posture_obj)}
        if node_source in descriptions:
            entry["description"] = descriptions[node_source]
        if published_node_value[0]:
            entry["value"] = published_node_value[1]
        assumed.append(entry)

    return said, derived, assumed, unresolved, missing


def _pin_with_roles(finding: Mapping[str, Any], roles: frozenset[str]) -> Mapping[str, Any] | None:
    found = [pin for pin in finding.get("pins") or () if isinstance(pin, Mapping) and pin.get("role") in roles]
    return found[-1] if found else None


def _keys_compatible(parent_keys: Mapping[str, str], child_keys: Sequence[Mapping[str, str]]) -> bool:
    return not parent_keys or all(
        parent_keys[entry["name"]] == entry["value"]
        for entry in child_keys if entry["name"] in parent_keys
    )


def _matching_symbol_nodes(
    sym: str,
    *,
    self_id: str,
    subject_suffix: str,
    parent_keys: Mapping[str, str],
    nodes_by_symbol: Mapping[str, list[str]],
    nodes: Mapping[str, Mapping[str, Any]],
) -> list[str]:
    candidates = [f"{sym}|{subject_suffix}", sym] if subject_suffix and "|" not in sym else [sym]
    for candidate in candidates:
        found = [nid for nid in nodes_by_symbol.get(candidate, ()) if nid != self_id]
        if found:
            return found
    if "|" not in sym:
        prefix = sym + "|"
        return [
            nid for candidate, nids in nodes_by_symbol.items() if candidate.startswith(prefix)
            for nid in nids if nid != self_id and _keys_compatible(parent_keys, nodes[nid].get("subjectKeys") or ())
        ]
    return []


def _nearest_published_children(
    start_ids: Sequence[str],
    *,
    self_id: str,
    nodes: Mapping[str, Any],
    publications_by_id: Mapping[str, Mapping[str, Any]],
) -> set[str]:
    found: set[str] = set()
    seen: set[str] = {self_id}
    pending = list(start_ids)
    while pending:
        current = pending.pop()
        if current in seen:
            continue
        seen.add(current)
        if current in nodes:
            found.add(current)
            continue
        pub = publications_by_id.get(current)
        if pub is not None:
            for pin in pub.get("pins") or ():
                if isinstance(pin, Mapping) and pin.get("role") == "input" and isinstance(pin.get("id"), str):
                    if pin["id"] not in seen:
                        pending.append(pin["id"])
    return found


def _nearest_blocked_children(
    missing_symbols: Sequence[str],
    *,
    self_id: str,
    subject_suffix: str,
    parent_keys: Mapping[str, str],
    item_sources: Sequence[str],
    nodes: Mapping[str, Mapping[str, Any]],
    blocked_nodes_by_symbol: Mapping[str, list[str]],
    blocked_rows_by_symbol: Mapping[str, list[Mapping[str, Any]]],
) -> set[str]:
    found: set[str] = set()
    seen: set[str] = set()
    pending = list(missing_symbols)
    while pending:
        sym = pending.pop()
        if sym in seen:
            continue
        seen.add(sym)
        matched = _matching_symbol_nodes(
            sym, self_id=self_id, subject_suffix=subject_suffix, parent_keys=parent_keys,
            nodes_by_symbol=blocked_nodes_by_symbol, nodes=nodes,
        )
        if matched:
            found.update(matched)
            continue
        if "|" in sym:
            # DEPENDENCY_INVALID on a per-subject helper records the subject
            # fact id in ``missing`` rather than the helper's symbol.
            matched_subject = False
            for src in item_sources:
                scoped_sym = f"{src}|{sym}"
                nids = [nid for nid in blocked_nodes_by_symbol.get(scoped_sym, ()) if nid != self_id]
                if nids:
                    found.update(nids)
                    matched_subject = True
                elif scoped_sym in blocked_rows_by_symbol:
                    for row in blocked_rows_by_symbol[scoped_sym]:
                        pending.extend(str(dep) for dep in row.get("missing") or () if isinstance(dep, str) and dep)
                    matched_subject = True
            if matched_subject:
                continue
        candidates = [f"{sym}|{subject_suffix}", sym] if subject_suffix and "|" not in sym else [sym]
        walked = False
        for candidate in candidates:
            rows = blocked_rows_by_symbol.get(candidate, ())
            if rows:
                for row in rows:
                    pending.extend(str(dep) for dep in row.get("missing") or () if isinstance(dep, str) and dep)
                walked = True
                break
        if not walked and "|" not in sym:
            prefix = sym + "|"
            for candidate, rows in blocked_rows_by_symbol.items():
                if candidate.startswith(prefix) and _keys_compatible(parent_keys, _subject_keys(candidate, {})):
                    for row in rows:
                        pending.extend(str(dep) for dep in row.get("missing") or () if isinstance(dep, str) and dep)
    return found


def _relied_on(
    resolved_members: Sequence[Mapping[str, Any]],
    publications_by_id: Mapping[str, Mapping[str, Any]],
    dispositions: Sequence[Mapping[str, Any]],
) -> set[str] | None:
    """The findings some line, form or waiting rule read, followed down through their pins.

    ``None`` when the package shows no line or form, so nothing says what a return rests on.
    """
    shown = {
        str(member["binds_symbol"] if member["schema"].startswith("form-field.") else member["publishes"])
        for member in resolved_members
        if str(member.get("schema", "")).startswith(("form-field.", "attachment-rule."))
    }
    if not shown:
        return None

    def inputs(row: Mapping[str, Any]) -> list[str]:
        return [str(pin["id"]) for pin in row.get("pins") or () if pin.get("role") == "input"]

    pending = [fid for fid, finding in publications_by_id.items()
               if str(finding["symbol"]).partition("|")[0] in shown]
    for row in dispositions:
        if row.get("disposition") != "published":
            pending.extend(inputs(row))
    found: set[str] = set()
    while pending:
        finding_id = pending.pop()
        if finding_id not in found and finding_id in publications_by_id:
            found.add(finding_id)
            pending.extend(inputs(publications_by_id[finding_id]))
    return found


def build_assumption_tree(
    *,
    resolved_members: Sequence[Mapping[str, Any]],
    state: FindingState,
    publications_by_id: Mapping[str, Mapping[str, Any]],
    dispositions: Sequence[Mapping[str, Any]],
) -> dict[str, Any] | None:
    """Project the assumption tree from recorded resolutions and rule basis.

    An assumption nothing on the return read is left out.
    Returns ``None`` when no published finding or blocked disposition carries a
    layered resolution, a posture-closed family, or a declared rule ``basis``.
    """
    rules_by_exact: dict[tuple[str, str], Mapping[str, Any]] = {}
    rules_by_id: dict[str, Mapping[str, Any]] = {}
    for member in resolved_members:
        if "publishes" in member and isinstance(member.get("id"), str):
            rules_by_id[member["id"]] = member
            if isinstance(member.get("version"), str):
                rules_by_exact[(member["id"], member["version"])] = member

    fact_map = facts_of(state.fact_state)
    member_types = member_fact_types(resolved_members)
    declared_defaults = {
        str(fact["id"]): fact["optional_default"]
        for member in resolved_members for fact in member.get("fact_types") or () if "optional_default" in fact
    }
    relied_on = _relied_on(resolved_members, publications_by_id, dispositions)
    nodes: dict[str, dict[str, Any]] = {}
    published_node_ids: list[str] = []
    blocked_node_rows: dict[str, Mapping[str, Any]] = {}
    blocked_nodes_by_symbol: dict[str, list[str]] = {}
    blocked_rows_by_symbol: dict[str, list[Mapping[str, Any]]] = {}

    # A line that waits for a fact asks for it, so its default isn't assumed.
    asked = {
        dep for row in dispositions if row.get("disposition") == "blocked" for dep in row.get("missing") or ()
    }

    for row in dispositions:
        if row.get("disposition") == "blocked":
            sym = row.get("symbol")
            if not isinstance(sym, str) or not sym:
                disp_rule = rules_by_id.get(str(row.get("artifact_id", "")))
                sym = str(disp_rule["publishes"]) if disp_rule is not None else ""
            if sym:
                blocked_rows_by_symbol.setdefault(sym, []).append(row)

    for finding_id in sorted(publications_by_id):
        finding = publications_by_id[finding_id]
        resolution = finding.get("resolution") if isinstance(finding.get("resolution"), Mapping) else None
        resolved_input = finding.get("resolved_input") if isinstance(finding.get("resolved_input"), Mapping) else None
        is_declared_default = resolved_input is not None and resolved_input.get("origin") == "declared_default"

        rule: Mapping[str, Any] | None = None
        rule_ref: dict[str, str] | None = None
        param_ref: dict[str, str] | None = None
        default_descriptions: dict[str, str] = {}

        if is_declared_default:
            if resolution is None or finding["symbol"] in asked:
                continue
            ppin = _pin_with_roles(finding, frozenset({"parameter"}))
            if ppin is None:
                raise PresentationModelError(
                    f"declared default finding {finding_id!r} with resolution is missing its parameter pin"
                )
            param_ref = {"id": str(ppin["id"]), "version": str(ppin["version"])}
            default_type = str(resolution.get("node"))
            default = declared_defaults.get(default_type, {})
            # An answer elsewhere can swap in another value, and the sentence is about the usual one.
            if default.get("description") and default.get("parameter") == param_ref:
                default_descriptions = {default_type: str(default["description"])}
        else:
            rpin = _pin_with_roles(finding, _PRODUCER_ROLES)
            if rpin is not None:
                rule_ref = {"id": str(rpin["id"]), "version": str(rpin["version"])}
                rule = rules_by_exact.get((rule_ref["id"], rule_ref["version"])) or rules_by_id.get(rule_ref["id"])
            basis_block = _rule_basis(rule)
            if resolution is None and basis_block is None:
                continue
            if rule_ref is None:
                if resolution is not None and "node" not in resolution:
                    # Synthesized family member-validation findings carry
                    # closure_basis without a producing rule artifact.
                    continue
                raise PresentationModelError(
                    f"finding {finding_id!r} with assumption provenance is missing its producing rule pin"
                )

        symbol = str(finding["symbol"])
        descriptions = _descriptions_for_rule(rule) or default_descriptions
        layered = rule.get("layered") if isinstance(rule, Mapping) and isinstance(rule.get("layered"), Mapping) else None
        basis_block = _rule_basis(rule)
        entry: dict[str, Any] = {
            "nodeId": finding_id, "symbol": symbol, "status": "published",
            "findingId": finding_id, "value": finding["value"],
            "said": [], "derived": [], "assumed": [], "unresolved": [], "missing": [],
            "leftWithPerson": list(layered.get("left_with_person", ())) if layered is not None else [],
            "children": [],
        }
        if rule_ref is not None:
            entry["rule"] = rule_ref
        else:
            assert param_ref is not None
            entry["defaultParameter"] = param_ref
        subject_keys = _subject_keys(symbol, fact_map)
        if subject_keys:
            entry["subjectKeys"] = subject_keys
        if resolution is not None and "node" in resolution:
            node_fact_type = str(resolution["node"])
            entry["node"] = node_fact_type
            entry["level"] = str(resolution["level"])
            if node_fact_type in descriptions:
                entry["description"] = descriptions[node_fact_type]
            said, derived, assumed, unresolved, missing = _partition_resolution_items(
                resolution, descriptions=descriptions, publications_by_id=publications_by_id,
                state=state, published_node_value=(True, finding["value"]),
            )
            entry.update(said=said, derived=derived, assumed=assumed, unresolved=unresolved, missing=missing)
        if resolution is not None and resolution.get("closure_basis"):
            entry["postureClosedFamilies"] = _posture_closed_families(
                finding, resolution["closure_basis"], publications_by_id, state,
            )
        if basis_block is not None:
            entry["basis"] = basis_block
        if entry["assumed"] and relied_on is not None and finding_id not in relied_on:
            continue
        nodes[finding_id] = entry
        published_node_ids.append(finding_id)

    for row in dispositions:
        if row.get("disposition") != "blocked" or not isinstance(row.get("resolution"), Mapping):
            continue
        artifact_id = str(row["artifact_id"])
        blocked_rule = rules_by_id.get(artifact_id)
        if blocked_rule is None or not isinstance(blocked_rule.get("version"), str):
            raise PresentationModelError(f"blocked layered disposition cites unknown rule {artifact_id!r}")
        symbol = str(row.get("symbol") or blocked_rule["publishes"])
        node_id = f"blocked:{artifact_id}:{symbol}"
        if node_id in nodes:
            raise PresentationModelError(f"duplicate blocked assumption node {node_id!r}")
        resolution = row["resolution"]
        descriptions = _descriptions_for_rule(blocked_rule)
        layered = blocked_rule.get("layered") if isinstance(blocked_rule.get("layered"), Mapping) else None
        basis_block = _rule_basis(blocked_rule)
        node_fact_type = str(resolution["node"])
        said, derived, assumed, unresolved, missing = _partition_resolution_items(
            resolution, descriptions=descriptions, publications_by_id=publications_by_id,
            state=state, published_node_value=(False, None),
        )
        entry = {
            "nodeId": node_id, "rule": {"id": artifact_id, "version": str(blocked_rule["version"])},
            "symbol": symbol, "node": node_fact_type, "status": "blocked", "code": str(row["code"]),
            "said": said, "derived": derived, "assumed": assumed, "unresolved": unresolved, "missing": missing,
            "leftWithPerson": list(layered.get("left_with_person", ())) if layered is not None else [],
            "children": [],
        }
        if node_fact_type in descriptions:
            entry["description"] = descriptions[node_fact_type]
        subject_keys = _subject_keys(symbol, fact_map)
        if subject_keys:
            entry["subjectKeys"] = subject_keys
        if "conflict" in resolution:
            entry["conflict"] = build_conflict(
                resolution["conflict"], descriptions=descriptions, publications_by_id=publications_by_id,
                state=state, member_types=member_types, rules=rules_by_id,
            )
        if basis_block is not None:
            entry["basis"] = basis_block
        nodes[node_id] = entry
        blocked_node_rows[node_id] = row
        blocked_nodes_by_symbol.setdefault(symbol, []).append(node_id)

    if not nodes:
        return None

    nodes_by_symbol: dict[str, list[str]] = {}
    for nid, node in nodes.items():
        nodes_by_symbol.setdefault(node["symbol"], []).append(nid)

    for finding_id in published_node_ids:
        finding = publications_by_id[finding_id]
        input_ids = [
            str(pin["id"]) for pin in finding.get("pins") or ()
            if isinstance(pin, Mapping) and pin.get("role") == "input" and isinstance(pin.get("id"), str)
        ]
        children = _nearest_published_children(
            input_ids, self_id=finding_id, nodes=nodes, publications_by_id=publications_by_id,
        )
        node = nodes[finding_id]
        symbol = node["symbol"]
        subject_suffix = symbol.partition("|")[2] if "|" in symbol else ""
        parent_keys = {k["name"]: k["value"] for k in node.get("subjectKeys") or ()}
        node_source = node.get("node")
        for assumed_item in node.get("assumed") or ():
            src = assumed_item["source"]
            if src != node_source:
                children.update(_matching_symbol_nodes(
                    src, self_id=finding_id, subject_suffix=subject_suffix, parent_keys=parent_keys,
                    nodes_by_symbol=nodes_by_symbol, nodes=nodes,
                ))
        node["children"] = sorted(children)

    for node_id, row in blocked_node_rows.items():
        resolution = row["resolution"]
        item_fids = [
            str(item["finding_id"]) for item in resolution.get("items") or ()
            if isinstance(item, Mapping) and isinstance(item.get("finding_id"), str)
        ]
        children = _nearest_published_children(
            item_fids, self_id=node_id, nodes=nodes, publications_by_id=publications_by_id,
        )
        node = nodes[node_id]
        symbol = node["symbol"]
        subject_suffix = symbol.partition("|")[2] if "|" in symbol else ""
        parent_keys = {k["name"]: k["value"] for k in node.get("subjectKeys") or ()}
        missing_syms = [str(dep) for dep in row.get("missing") or () if isinstance(dep, str) and dep]
        node_source = node.get("node")
        item_sources = [
            str(item["source"]) for item in resolution.get("items") or ()
            if isinstance(item, Mapping) and isinstance(item.get("source"), str) and item["source"] != node_source
        ]
        children.update(_nearest_blocked_children(
            missing_syms, self_id=node_id, subject_suffix=subject_suffix, parent_keys=parent_keys,
            item_sources=item_sources, nodes=nodes, blocked_nodes_by_symbol=blocked_nodes_by_symbol,
            blocked_rows_by_symbol=blocked_rows_by_symbol,
        ))
        node["children"] = sorted(children)

    referenced = {child_id for node in nodes.values() for child_id in node["children"]}
    roots = sorted(nid for nid in nodes if nid not in referenced)
    return {"roots": roots, "nodes": {nid: nodes[nid] for nid in sorted(nodes)}}
