"""Pass 8 of package validation: inbound reachability (ADR-0027 decision 4)."""

from __future__ import annotations

from packages.derivation.validation.context import ValidationContext
from packages.derivation.validation.reach_edges import add_member_edges
from packages.derivation.validation.reach_index import ReachIndex, build_reach_index


def check_inbound_reachability(ctx: ValidationContext) -> None:
    """Every member must be reachable from an entrypoint or a form field.

    Runs only for a package that declares entrypoints. The steps run in the
    order their issues are recorded: entrypoint pins, then the member graph
    (which can record undeclared bound sources), then unreachable members.
    """
    if "entrypoints" not in ctx.package:
        return
    _check_entrypoint_pins(ctx)
    ix = build_reach_index(ctx)
    for pin, citizen in ix.resolved:
        m_id = pin["id"]
        member_key = (m_id, pin["version"])
        member_edges = ix.adj_by_pin.setdefault(member_key, set()) if ix.exact_surface else ix.adj[m_id]
        add_member_edges(ix, pin, citizen, member_key, member_edges)
    if ix.exact_surface:
        _report_unreachable_pins(ix)
    else:
        _report_unreachable_ids(ix)


def _check_entrypoint_pins(ctx: ValidationContext) -> None:
    """Each entrypoint must be an exact ``{id, version}`` pin of a package member."""
    from packages.derivation.package_validation import MemberIssue

    package = ctx.package
    package_id = ctx.package_id
    issues = ctx.issues

    members_by_key = {
        (pin["id"], pin["version"]): pin for pin in package["members"]
    }
    members_by_id = {pin["id"]: pin for pin in package["members"]}
    for entry in package.get("entrypoints", []):
        entry_id = entry.get("id")
        entry_version = entry.get("version")
        if not isinstance(entry_id, str) or not isinstance(entry_version, str):
            issues.append(MemberIssue(
                str(entry_id or package_id),
                str(entry_version or ""),
                "ENTRYPOINT_MALFORMED",
                f"entrypoint must declare string id and version, got {entry!r}",
            ))
            continue
        if (entry_id, entry_version) in members_by_key:
            continue
        if entry_id not in members_by_id:
            issues.append(MemberIssue(
                entry_id,
                entry_version,
                "ENTRYPOINT_DANGLING",
                f"entrypoint {entry_id}@{entry_version} names no package member",
            ))
        else:
            actual = members_by_id[entry_id]["version"]
            issues.append(MemberIssue(
                entry_id,
                entry_version,
                "ENTRYPOINT_VERSION_MISMATCH",
                f"entrypoint {entry_id}@{entry_version} does not match member version {actual}",
            ))


def _report_unreachable_pins(ix: ReachIndex) -> None:
    """Exact-surface walk: citation names target exact member pins."""
    from packages.derivation.package_validation import MemberIssue

    package = ix.package
    issues = ix.issues
    resolved = ix.resolved
    citation_edges = ix.citation_edges
    adj_by_pin = ix.adj_by_pin

    # Citation names target exact members. Leave id-only dependencies
    # with their existing meaning, even when an id has several pins.
    pins_by_id: dict[str, set[tuple[str, str]]] = {}
    for pin in package["members"]:
        pins_by_id.setdefault(pin["id"], set()).add((pin["id"], pin["version"]))
    roots_by_pin = {
        (pin["id"], pin["version"]) for pin in package.get("entrypoints", [])
        if (pin["id"], pin["version"]) in pins_by_id.get(pin["id"], ())
    }
    roots_by_pin.update(
        (pin["id"], pin["version"]) for pin, citizen in resolved
        if citizen["schema"] == "form-field.v1"
    )
    pending = list(roots_by_pin)
    visited_pins = set(pending)
    while pending:
        current = pending.pop()
        neighbors = citation_edges.get(current, set()).union(
            neighbor for ident in adj_by_pin.get(current, ())
            for neighbor in pins_by_id.get(ident, ())
        )
        new_pins = neighbors - visited_pins
        visited_pins.update(new_pins)
        pending.extend(new_pins)
    for pin in package["members"]:
        if (pin["id"], pin["version"]) not in visited_pins:
            issues.append(MemberIssue(
                pin["id"], pin["version"], "MEMBER_UNREACHABLE",
                f"member {pin['id']} is unreachable from package entrypoints or form fields",
            ))


def _report_unreachable_ids(ix: ReachIndex) -> None:
    """Legacy walk: members are reached by id."""
    from packages.derivation.package_validation import MemberIssue

    package = ix.package
    issues = ix.issues
    resolved = ix.resolved
    member_ids = ix.member_ids
    adj = ix.adj

    roots = set()
    for entry in package.get("entrypoints", []):
        roots.add(entry["id"])
    for pin, citizen in resolved:
        if citizen["schema"] == "form-field.v1":
            roots.add(pin["id"])

    queue = list(roots & member_ids)
    visited = set(queue)
    while queue:
        curr = queue.pop(0)
        for neighbor in adj.get(curr, []):
            if neighbor not in visited:
                visited.add(neighbor)
                queue.append(neighbor)

    for m_id in member_ids:
        if m_id not in visited:
            m_pin = next(p for p in package["members"] if p["id"] == m_id)
            issues.append(MemberIssue(m_id, m_pin["version"], "MEMBER_UNREACHABLE",
                                     f"member {m_id} is unreachable from package entrypoints or form fields"))
