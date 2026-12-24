"""Resolve a shortcut, explicit children and a scoped standing default.

Shared by both traversals and both subject scopes. Only a default that
actually supplies the result reads (and therefore pins) the posture.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING, Any

from packages.derivation.evaluator import AccessLog, EvalBlocked
from packages.derivation.rule_ast import ExactPin, Layered, LayeredChild
from packages.derivation.runner_parts.records import SourceFact

if TYPE_CHECKING:
    from packages.derivation.runner import _Run

Pin = tuple[str, str, str, str | None]


# A posture the person set, or the package default while they have not.
POSTURE_ORIGINS = ("assertion", "declared_default")


def posture_on(value: Any, scope: str) -> bool:
    """Resolve one scope. Reject ambiguous or noncanonical imported overrides."""
    if not isinstance(value, dict) or value.get("default") not in ("on", "off"):
        return False
    enabled: bool = value["default"] == "on"
    previous = ""
    if not isinstance(value.get("overrides"), list):
        return False
    for row in value["overrides"]:
        if (not isinstance(row, dict) or not isinstance(row.get("scope"), str)
                or row["scope"] <= previous or row.get("value") not in ("on", "off")):
            return False
        previous = row["scope"]
        if previous == scope:
            enabled = row["value"] == "on"
    return enabled


def _bound_name(run: _Run, fact: ExactPin) -> str | None:
    """Resolve an exact fact pin even when the input symbol is an alias."""
    for name, key in run.declared_input_types.items():
        if key == (fact.id, fact.version) and name in run.symbol_pin:
            return name
    # The legacy unbound input path names the fact itself. An unrelated
    # alias or a produced symbol with that spelling cannot answer the fact.
    if fact.id not in run.declared_input_types and run.symbol_fact_types.get(fact.id) == fact.id:
        return fact.id
    return None


def _eq_value(left: Any, right: Any) -> bool:
    """Equality that keeps true and false apart from 1 and 0."""
    if isinstance(left, bool) or isinstance(right, bool):
        return type(left) is type(right) and left == right
    return bool(left == right)


def _category(child: LayeredChild, value: Any) -> str:
    # Numeric helpers in the keyed source transport have rendered decimals.
    if isinstance(value, str) and any(
        isinstance(v, int) and not isinstance(v, bool) for v in (*child.qualifies, *child.fails)
    ):
        try:
            value = Decimal(value)
        except InvalidOperation:
            pass
    if any(_eq_value(value, v) for v in child.qualifies):
        return "qualifies"
    if any(_eq_value(value, v) for v in child.fails):
        return "fails"
    return "unresolved"


def _combine(layer: Layered, values: dict[str, Any], groups: dict[str, list[str]]) -> tuple[str | bool | None, list[str]]:
    """Return the granular answer and exactly the children that prove it."""
    qualifies, fails = groups["qualifies"], groups["fails"]
    if layer.combine == "any_proves":
        return (layer.qualifies[0], qualifies) if qualifies else (None, [])
    if layer.combine == "same":
        name = layer.children[0].source
        return (values[name], [name]) if qualifies or fails else (None, [])
    if fails:
        return layer.fails[0], fails
    if qualifies and len(qualifies) == len(layer.children):
        return layer.qualifies[0], qualifies
    return None, []


def _pins_use_disagreed_default(
    run: _Run,
    pins: list[dict[str, Any]],
    subject_types: set[str],
    is_subject_scoped: bool,
) -> bool:
    from packages.derivation.subject_dispatch import _is_per_subject_type

    if any(pin["role"] == "input" and pin["id"] in run.disagreed_default_findings for pin in pins):
        return True
    if not run.disagreed_default_symbols:
        return False
    disagreed_pins = [
        default_sym
        for pin in pins
        if pin["role"] == "input"
        and (default_sym := run.disagreed_default_symbols.get(pin["id"])) is not None
    ]
    if not disagreed_pins:
        return False
    if not is_subject_scoped:
        return True
    # A per-subject optional_default is valid for a subject with no row
    # of its own; only a non-per-subject fallback hides a disagreement.
    return not subject_types or any(
        not _is_per_subject_type(run, subject_type, default_sym)
        for subject_type in subject_types
        for default_sym in disagreed_pins
    )


def _scan_publications(run: _Run) -> None:
    """Follow standing assumptions and disagreed declared defaults once, lazily.

    Publications follow their inputs. Scan each once so every helper path
    participates without making the other dispatchers layer-aware.
    """
    while run.checked_publications < len(run.publications):
        finding = run.publications[run.checked_publications].finding
        run.checked_publications += 1
        fid = finding["id"]
        pins = finding["pins"]
        resolution = finding.get("resolution", {})
        if "posture" in resolution or any(
            pin["role"] == "input" and pin["id"] in run.assumed_findings
            for pin in pins
        ) or any(
            basis["family"] in run.assumed_closures
            for basis in resolution.get("closure_basis", ())
        ):
            run.assumed_findings.add(fid)
        resolved_input = finding.get("resolved_input")
        if (
            isinstance(resolved_input, dict)
            and resolved_input.get("origin") == "declared_default"
            and finding["symbol"] in run.ctx.unbound_inputs
        ):
            run.disagreed_default_symbols[fid] = finding["symbol"]
            continue
        symbol, sep, _ = finding["symbol"].partition("|")
        subject_types = (
            {
                pin["id"]
                for producer in run.producer_rules_by_symbol.get(symbol, ())
                if isinstance((pin := producer.get("subject")), dict) and isinstance(pin.get("id"), str)
            }
            if sep
            else set()
        )
        if _pins_use_disagreed_default(run, pins, subject_types, bool(sep)):
            run.disagreed_default_findings.add(fid)


def _uses_assumption(run: _Run, finding_id: str) -> bool:
    _scan_publications(run)
    return finding_id in run.assumed_findings


def _uses_disagreed_default(run: _Run, finding_id: str) -> bool:
    _scan_publications(run)
    return finding_id in run.disagreed_default_findings


def _invalid_helpers(run: _Run, source: str) -> set[str | None]:
    """Find blocked, guard-tainted, or assumed-tainted subjects (None for return scope).

    Every transitive upstream producer of a layered rule's symbol children
    settles before the layered rule runs. Propagate failures to a fixpoint over
    all settled dispositions (blocked, inapplicable, and assumed published) so
    an assumed sibling cannot hide a disagreement behind a standing default.
    Multi-producer symbols keep the engine's mutually-exclusive-guard contract.
    Overlapping producers that can both publish are outside it: at return scope
    the first publisher wins, so the result can differ across schedulers; at
    subject scope every producer publishes its own row, and a layered reader
    blocks when those rows disagree.
    """
    from packages.derivation.subject_dispatch import _is_per_subject_type, _scope

    _scan_publications(run)
    if not run.blocked and not run.disagreed_default_symbols and not run.disagreed_default_findings:
        return set()
    invalid: dict[str, set[str | None]] = {}
    subjects = {s.fact_id or s.finding_id: s for s in run.live_sources}
    rules = {r["id"]: r for r in run.ctx.rules}
    pub_symbols = {p.finding["id"]: p.finding["symbol"] for p in run.publications}

    def related(current: str | None, upstream: str | None) -> bool:
        if current is None or upstream is None or current == upstream:
            return True
        if current not in subjects or upstream not in subjects:
            return True  # Unknown identity cannot establish absence.
        return _scope(subjects[current], [subjects[upstream]]) != []

    def pin_upstream_invalid(subject: str | None, pins: list[dict[str, Any]]) -> bool:
        for pin in pins:
            if pin["role"] != "input":
                continue
            pin_id = pin["id"]
            if pin_id not in run.assumed_findings and pin_id not in run.disagreed_default_findings:
                continue
            pinned_symbol = pub_symbols.get(pin_id)
            if pinned_symbol is None:
                continue
            base, sep, up_subject = pinned_symbol.partition("|")
            upstream = up_subject if sep else None
            if any(
                related(subject, inv_subj)
                for producer in run.producers_by_symbol.get(base, ())
                for inv_subj in invalid.get(producer, ())
                if upstream is None or inv_subj is None or inv_subj == upstream
            ):
                return True
        return False

    def unbound_disagreement(rule_id: str, subject: str | None, name: str) -> bool:
        if name not in run.ctx.unbound_inputs and not (
            subject is None and any(
                _uses_disagreed_default(run, fid) or not _uses_assumption(run, fid)
                for fid in run.source_fids.get(name, ())
            )
        ):
            return False
        if subject is None:
            return True
        rule = rules.get(rule_id)
        subject_pin = rule.get("subject") if rule else None
        if not isinstance(subject_pin, dict):
            return True
        return not _is_per_subject_type(run, str(subject_pin["id"]), name)

    def mark(rule_id: str, subject: str | None) -> bool:
        bucket = invalid.setdefault(rule_id, set())
        if subject in bucket:
            return False
        bucket.add(subject)
        return True

    changed = True
    while changed:
        changed = False
        for disp in run.dispositions:
            rule_id = disp["artifact_id"]
            kind = disp.get("disposition")
            disp_symbol = disp.get("symbol")
            if isinstance(disp_symbol, str) and "|" in disp_symbol:
                is_subject_scoped = True
                subject: str | None = disp_symbol.partition("|")[2]
                scoped_symbol: str | None = disp_symbol
            else:
                is_subject_scoped = False
                subject = None
                scoped_symbol = None

            if kind == "blocked":
                if disp.get("code") != "DEPENDENCY_ABSENT" or any(
                    unbound_disagreement(rule_id, subject, name)
                    or any(
                        related(subject, upstream)
                        for producer in run.producers_by_symbol.get(name, ())
                        for upstream in invalid.get(producer, ())
                    )
                    for name in disp.get("missing", ())
                ):
                    changed |= mark(rule_id, subject)
            elif kind == "inapplicable" and disp.get("guard_result") is False:
                rule = rules.get(rule_id)
                if is_subject_scoped:
                    published_symbol: str | None = scoped_symbol
                    subject_pin = rule.get("subject") if rule else None
                    subject_types = (
                        {subject_pin["id"]}
                        if isinstance(subject_pin, dict) and isinstance(subject_pin.get("id"), str)
                        else set()
                    )
                else:
                    raw_pub = rule.get("publishes") if rule else None
                    published_symbol = raw_pub if isinstance(raw_pub, str) else None
                    subject_types = set()
                if published_symbol is not None and published_symbol in run.symbols:
                    pub_pin = run.symbol_pin.get(published_symbol)
                    if (
                        pub_pin is not None
                        and not _uses_assumption(run, pub_pin[0])
                        and not _uses_disagreed_default(run, pub_pin[0])
                    ):
                        continue
                pins = disp.get("pins", [])
                if _pins_use_disagreed_default(run, pins, subject_types, is_subject_scoped) or pin_upstream_invalid(
                    subject, pins
                ):
                    changed |= mark(rule_id, subject)
            elif kind == "published":
                fid = disp.get("finding_id")
                if isinstance(fid, str) and fid in run.assumed_findings and pin_upstream_invalid(
                    subject, disp.get("pins", [])
                ):
                    changed |= mark(rule_id, subject)
    return {
        subject_id for producer in run.producers_by_symbol.get(source, ())
        for subject_id in invalid.get(producer, ())
    }


def _unclosed_families(run: _Run, sources: list[str]) -> list[str]:
    """The families to close, when open families are all that block these helpers.

    An open family is a question to answer, not an invalid child, so the
    layered rule reports it as the helper did. Empty if anything else blocks.
    """
    families: list[str] = []
    for source in sources:
        producers = run.producers_by_symbol.get(source, ())
        rows = [d for d in run.dispositions if d["artifact_id"] in producers and d.get("disposition") == "blocked"]
        if not rows or any(d.get("code") != "SOURCE_SET_UNCLOSED" for d in rows):
            return []
        families.extend(str(name) for d in rows for name in d.get("missing", ()))
    return list(dict.fromkeys(families))


def _keyed_input(
    run: _Run, source: str, fact: ExactPin | None, subject: SourceFact | None,
) -> tuple[Any, Pin] | None:
    """Join entity answers only on shared identity, never just a common year.

    A year-only helper still publishes a keyed row, even when the parent
    has no year key. It supplies one return-wide value. Unjoinable or
    disagreeing rows cannot establish absence and authorize a default.
    """
    from packages.derivation.subject_dispatch import _one_source, _scope, distinguishing_identity_keys

    blocked: set[str] = set()
    if fact is not None:
        declaration = run.fact_types_by_exact_key.get((fact.id, fact.version), {})
        keys = distinguishing_identity_keys(declaration)
        rows = run.ctx.layered_sources.get(source)
        if rows is None:
            rows = [row for row in run.ctx.sources if row.name == source]
    else:
        # Join failed subjects alongside explicit publications. Assumed
        # rows and genuine absences supply no evidence under either posture.
        invalid_subjects = _invalid_helpers(run, source)
        if None in invalid_subjects:
            raise EvalBlocked("DEPENDENCY_INVALID", [source])
        blocked = {sid for sid in invalid_subjects if sid is not None}
        keys = set()
        subject_types = set()
        for producer in run.producer_rules_by_symbol.get(source, ()):
            if pin := producer.get("subject"):
                subject_types.add(pin["id"])
                declaration = run.fact_types_by_exact_key.get((pin["id"], pin["version"]), {})
                keys.update(distinguishing_identity_keys(declaration))
        rows = []
        for row in run.live_sources:
            if row.name == source:
                if _uses_disagreed_default(run, row.finding_id):
                    blocked.add(row.fact_id or row.finding_id)
                    rows.append(row)
                elif not _uses_assumption(run, row.finding_id):
                    rows.append(row)
            elif row.name in subject_types and (row.fact_id or row.finding_id) in blocked:
                rows.append(row)
    if not rows:
        return None
    if keys and subject is not None:
        if not keys.intersection(dict(subject.keys or ())):
            raise EvalBlocked("DEPENDENCY_INVALID", sorted(row.fact_id or row.finding_id for row in rows))
        matched = _scope(subject, rows)
        if matched is None:
            raise EvalBlocked("DEPENDENCY_INVALID", [source])
        if not matched:
            return None
        rows = matched
    if blocked:
        failures = sorted({row.fact_id or row.finding_id for row in rows} & blocked)
        if failures:
            raise EvalBlocked("DEPENDENCY_INVALID", failures)
    chosen = _one_source(rows)
    if chosen is None:
        raise EvalBlocked("DEPENDENCY_INVALID", sorted(row.fact_id or row.finding_id for row in rows))
    return chosen.value, (chosen.finding_id, chosen.finding_version, "input", "assertion")


def resolve(
    run: _Run, layer: Layered, access: AccessLog, *,
    subject: SourceFact | None = None, local_pins: dict[str, Pin] | None = None,
) -> str | bool:
    """Read keyed rows only in their subject, and all other inputs return-wide."""
    from packages.derivation.subject_dispatch import distinguishing_identity_keys

    node = layer.node.id
    items: dict[str, dict[str, Any]] = {}
    values: dict[str, Any] = {}
    groups: dict[str, list[str]] = {"qualifies": [], "fails": [], "unresolved": []}
    invalid_node: list[str] = []
    invalid_children: list[str] = []
    resolution: dict[str, Any] = {"node": node, "items": []}
    access.resolution = resolution
    for source, fact, child in [
        (node, layer.node, None),
        *((c.source, c.fact_type, c) for c in layer.children),
    ]:
        items[source] = {"source": source, "provenance": "missing"}
        keyed_helper = fact is None and any(
            "subject" in r for r in run.producer_rules_by_symbol.get(source, ())
        )
        keyed_answer = fact is not None and subject is not None and distinguishing_identity_keys(
            run.fact_types_by_exact_key.get((fact.id, fact.version), {})
        )
        if keyed_helper or keyed_answer:
            try:
                entry = _keyed_input(run, source, fact, subject)
            except EvalBlocked as exc:
                (invalid_node if child is None else invalid_children).extend(exc.missing)
                continue
            if entry is None:
                continue
            name = source
            value, pin = entry
        else:
            bound = _bound_name(run, fact) if fact else source
            raw_pin = run.symbol_pin.get(bound) if bound else None
            if bound is None or raw_pin is None or (fact is not None and raw_pin[3] == "declared_default"):
                if fact is None and _invalid_helpers(run, source):
                    invalid_children.append(source)
                # An unbound scalar can mean disagreeing rows, even when
                # the binding supplied a declared default in their place.
                elif fact and (rows := run.ctx.layered_sources.get(source)):
                    target = invalid_node if child is None else invalid_children
                    target.extend(sorted(r.fact_id or r.finding_id for r in rows))
                continue
            name = bound
            value, pin = run.symbols[name], raw_pin
        fid, version, _, _ = pin
        if fact is None:
            if _uses_disagreed_default(run, fid):
                invalid_children.append(source)
                continue
            # A helper that needed a standing assumption is not explicit evidence.
            if _uses_assumption(run, fid):
                if _invalid_helpers(run, source):
                    invalid_children.append(source)
                continue
            access.subject_result_findings.add((fid, version))
            provenance = "derived"
        else:
            access.refs.add(name)
            if local_pins is not None:
                local_pins[name] = pin
            provenance = "said"
        values[source] = value
        if child is not None:
            category = _category(child, values[source])
            groups[category].append(source)
            if category == "unresolved":
                provenance = "unresolved"
        items[source].update(provenance=provenance, finding_id=fid)
    resolution["items"] = [items[name] for name in sorted(items)]
    access.result_fact_type = (node, layer.node.version)
    if invalid_node:
        raise EvalBlocked("DEPENDENCY_INVALID", list(dict.fromkeys(invalid_node)))
    granular, deciding = _combine(layer, values, groups)
    if node in values:
        if granular is not None and not _eq_value(granular, values[node]):
            def side(name: str) -> dict[str, str]:
                return {"source": name, "finding_id": items[name]["finding_id"]}

            resolution["conflict"] = {
                "shortcut": side(node), "children": [side(name) for name in sorted(deciding)],
            }
            raise EvalBlocked("LAYER_CONFLICT", [node, *sorted(deciding)])
        resolution["level"] = "shortcut"
        return values[node] if isinstance(values[node], bool) else str(values[node])
    if granular is not None:
        resolution["level"] = "granular"
        return granular
    unresolved = [*(groups["unresolved"] if layer.combine != "any_proves" else ()), *invalid_children]
    if unresolved:
        if not groups["unresolved"] and (families := _unclosed_families(run, invalid_children)):
            raise EvalBlocked("SOURCE_SET_UNCLOSED", families)
        raise EvalBlocked("DEPENDENCY_INVALID", list(dict.fromkeys(unresolved)))

    default = layer.standing_default
    if default is not None and (posture_name := _bound_name(run, default.posture)) is not None:
        name = posture_name
        posture_pin = run.symbol_pin.get(name)
        if posture_pin and posture_pin[3] in POSTURE_ORIGINS and posture_on(run.symbols[name], default.scope):
            access.refs.add(name)
            if local_pins is not None:
                local_pins[name] = posture_pin
            resolution["posture"] = {
                "posture": default.posture.id, "scope": default.scope, "finding_id": posture_pin[0],
            }
            resolution["level"] = "granular" if values else "standing_default"
            if layer.combine != "any_proves":
                for child in layer.children:
                    if child.source not in values:
                        items[child.source]["provenance"] = "assumed"
            return default.value
    raise EvalBlocked("DEPENDENCY_ABSENT", [name for name in items if name not in values])
