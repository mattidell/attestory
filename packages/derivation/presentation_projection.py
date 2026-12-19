"""Internal presentation projector (Presentation L2 Integration Grounding, Track 1).

Builds the citation-walk renderer's input model from exactly the four things
already available inside a successful ``live_coordinate_run``: the resolved
exclusive graph, the projected record state, ``RunResult.publications``, and
``RunResult.dispositions``. The projector remains an internal zero-authority
implementation (ADR-0046 is unchanged). Historical presentation-model.v1
was an internal shape; the v2 saved serialization has a published schema and
strict runtime validation, including its shared explanation graph.

The model's ``unsupportedSourceFindings`` list is the same two inputs this
projector already holds (``state`` and ``resolved_members``) run through
``packages.tax.coverage.untranslated_source_findings`` (T9, milestone exit
criterion 9): every current source-amount finding whose fact type the
workspace recognizes but the adopted package's own content never genuinely
consumes. This makes the unsupported boundary recoverable from the durable
run's own presentation output, not only from a caller invoking the coverage
helper directly against a separately reconstructed state.

The projector performs no tax arithmetic and invents no display value,
citation, attachment state, diagnostic, or label: every string that reaches
the model is either a value the coordinator itself published/recorded, or
content already declared on a resolved citizen (a form-field's own label/
description/citation, an attachment's own title/itemization label, a raw
finding's own evidence label, or the declaration named by a fact type's
own title). Joins are by declared symbol and exact pin;
any missing or ambiguous join, unknown disposition, or invalid numeric
publication raises :class:`PresentationModelError` (fail closed, ADR-0046
zero-authority) rather than guessing or rendering a fabricated value.
"""

from __future__ import annotations

import inspect
from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from typing import Any, Sequence
from packages.derivation.derived_enumeration import (
    derived_activity_present,
    fact_type_matches_symbol,
)
from packages.derivation.explanation_graph import (
    GraphBuilder,
    validate_graph,
    validate_output_schema,
)
from packages.derivation.presentation.calculation_view import _calculation_view, _resolve_field_row
from packages.derivation.presentation.labels import (
    _DTB_CHILD_COUNT_SYMBOL,
    _citation_site,
    _finding_record_label,
    _label_f1099k_box4_trace,
    _tie_breaker_decisions,
)
from packages.derivation.presentation.questions.closure import _closure_question_reasons
from packages.derivation.presentation.questions.groups import (
    _expand_withholding_reasons,
    _finalize_question_references,
    _question_group_catalog,
    _question_group_id,
)
from packages.derivation.presentation.questions.reasons import (
    _NONCOVERED_LT_FAMILY,
    _answer_explanation_sentences,
    _constraint_meanings,
    _line9_mixed_blocker_explanation,
    _selection_blocked_reasons,
)
from packages.derivation.presentation.questions.roster import _RosterMembers
from packages.derivation.presentation.questions.sale import _SaleQuestions
from packages.derivation.presentation.questions.statement import _StatementQuestions
from packages.derivation.presentation.shared import (
    FIELD_SCHEMAS,
    LEGACY_PRESENTATION_MODEL_VERSION,
    PRESENTATION_MODEL_VERSION,
    PresentationModelError,
    _CATEGORICAL_DISPOSITIONS,
    _KNOWN_DISPOSITIONS,
    _NUMERIC_DISPOSITIONS,
    _UNSAFE_STRING_PATTERN,
    _dispositions_by_symbol,
    _one_row,
    _reject_unsupported_presentation_schemas,
    _require_keys,
    _rules_by_id,
)
from packages.derivation.presentation.topics import BLOCK_TOPICS, TopicInputs
from packages.derivation.presentation.topics.f1099b import (
    _F8949_ATTACHMENT_ID,
    _f8949_pinned_parts,
    _f8949_sale_rows,
    _validate_f8949_part,
)
from packages.derivation.presentation.walk import (
    _is_closure_finding,
    _numeric_value,
    _raw_leaves,
    _reasons_beside,
    _store_pin_label,
)
from packages.derivation.shapes import (
    has_adjustment_rows,
    has_conditional_parts,
    has_derived_rows,
    has_exclusive_adjustment_selection,
    is_attachment,
    takes_subject_selection,
)
from packages.kernel.currency import compute_currency
from packages.kernel.facts import Fact, fact_id_for, facts_of
from packages.kernel.findings import FindingState
from packages.presentation.labels import has_sale_label_text
from packages.tax.coverage import untranslated_source_findings


def _section_id(field: Mapping[str, Any]) -> str:
    return f"line-{field['line']}"


def _citation_identity(citation: Any, *, owner: str) -> tuple[str, str]:
    """Return one declared citation identity, rejecting malformed references."""
    if not isinstance(citation, Mapping):
        raise PresentationModelError(f"{owner} lacks a well-formed citation")
    citation_id, citation_version = citation.get("id"), citation.get("version")
    if not isinstance(citation_id, str) or not citation_id or not isinstance(citation_version, str) or not citation_version:
        raise PresentationModelError(f"{owner} has an invalid citation")
    return citation_id, citation_version


def _require_declared_field_citation_chain(
    field: Mapping[str, Any], row: Mapping[str, Any], rules_by_id: Mapping[str, Mapping[str, Any]],
    citations: Mapping[tuple[str, str], Mapping[str, Any]],
) -> None:
    """Validate a field → owning-rule → graph citation chain when declared.

    Historical rules with no ``citations`` declaration remain on their
    established presentation path.  Once a rule declares citations, however,
    the chain is exact and fail-closed for every field without tax-specific
    identifiers or branches.
    """
    artifact_id = row.get("artifact_id")
    rule = rules_by_id.get(artifact_id) if isinstance(artifact_id, str) else None
    if rule is None or rule.get("publishes") != field.get("binds_symbol"):
        raise PresentationModelError(f"field {field['id']!r} lacks a joined owning rule")
    rule_citations = rule.get("citations")
    if not rule_citations:
        return
    if not isinstance(rule_citations, list):
        raise PresentationModelError(f"owning rule {rule['id']!r} has invalid citations")
    identity = _citation_identity(field.get("citation"), owner=f"field {field['id']!r}")
    exact = sum(_citation_identity(item, owner=f"owning rule {rule['id']!r}") == identity for item in rule_citations)
    if exact != 1:
        raise PresentationModelError(f"owning rule {rule['id']!r} must declare the field citation exactly once")
    if identity not in citations:
        raise PresentationModelError(f"field {field['id']!r} cites an unresolved field citation")


def _recorded_derived_pin_identities(
    finding_id: str,
    publications_by_id: Mapping[str, Mapping[str, Any]],
    *,
    seen: frozenset[str],
) -> set[tuple[str, str]]:
    finding = publications_by_id.get(finding_id)
    if finding is None:
        return set()
    identities: set[tuple[str, str]] = set()
    next_seen = seen | {finding_id}
    for pin in finding.get("pins") or []:
        if not isinstance(pin, Mapping):
            continue
        pin_id = pin.get("id")
        version = pin.get("version") or "v1"
        role = pin.get("role")
        if not isinstance(pin_id, str) or not pin_id:
            continue
        if pin_id in next_seen:
            continue
        if role in {"citation", "computation"}:
            identities.add((pin_id, str(version)))
        elif role in {"input", "choice"}:
            if pin_id in publications_by_id:
                identities |= _recorded_derived_pin_identities(
                    pin_id, publications_by_id, seen=next_seen
                )
            else:
                identities.add((pin_id, str(version)))
    return identities


def _reader_label_for_finding(finding: Mapping[str, Any], adjustment_label: str) -> str:
    symbol = finding.get("symbol")
    if isinstance(symbol, str):
        tail = symbol.rsplit("|", 1)[-1]
        for piece in tail.split(","):
            piece = piece.strip()
            if piece.startswith("payer="):
                return f"{adjustment_label} — {piece.split('=', 1)[1]}"
    return f"{adjustment_label} report group"


def _pin_identity(value: Any) -> tuple[str, str] | None:
    if not isinstance(value, Mapping):
        return None
    pin_id, version = value.get("id"), value.get("version")
    if not isinstance(pin_id, str) or not pin_id or not isinstance(version, str) or not version:
        return None
    return pin_id, version


def _declared_adjustment_specs(adjustment: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Flatten direct/selected declarations into presentation join specs."""
    common = {
        "kind": adjustment.get("kind"),
        "label": adjustment.get("label"),
        "sign": adjustment.get("sign"),
    }
    selection = adjustment.get("selection")
    if isinstance(selection, Mapping):
        specs: list[dict[str, Any]] = []
        for path in selection.get("paths") or []:
            if not isinstance(path, Mapping):
                continue
            spec = dict(common)
            spec.update({
                "path_id": path.get("id"),
                "rows": path.get("rows"),
                "subtotal_symbol": path.get("subtotal_symbol"),
            })
            specs.append(spec)
        return specs
    spec = dict(common)
    spec.update({
        "rows": adjustment.get("rows"),
        "subtotal_symbol": adjustment.get("subtotal_symbol"),
    })
    return [spec]


def _serialized_row_matches(
    serialized: Mapping[str, Any],
    declared: Mapping[str, Any],
    publications_by_id: Mapping[str, Mapping[str, Any]],
) -> bool:
    """Join one serialized adjustment row to its declared producer shape."""
    for key in ("kind", "label", "sign"):
        if serialized.get(key) != declared.get(key):
            return False
    subtotal = serialized.get("subtotal")
    if not isinstance(subtotal, Mapping) or subtotal.get("symbol") != declared.get("subtotal_symbol"):
        return False
    rows_spec = declared.get("rows")
    if not isinstance(rows_spec, Mapping):
        return False
    operation = rows_spec.get("op")
    if operation == "collect_members":
        return _pin_identity(serialized.get("source_family")) == _pin_identity(rows_spec.get("source_family"))
    if operation != "enumerate_published":
        return False
    fact_type = rows_spec.get("fact_type")
    serialized_fact_type = serialized.get("fact_type")
    if _pin_identity(fact_type) == _pin_identity(serialized_fact_type):
        return True
    prefix = rows_spec.get("symbol_prefix")
    if not isinstance(prefix, str) or not prefix:
        return False
    serialized_rows = serialized.get("rows")
    if not isinstance(serialized_rows, list) or not serialized_rows:
        return False
    for row in serialized_rows:
        if not isinstance(row, Mapping) or not isinstance(row.get("finding_id"), str):
            return False
        finding = publications_by_id.get(row["finding_id"])
        if finding is None or not isinstance(finding.get("symbol"), str) or not finding["symbol"].startswith(prefix):
            return False
    return True


def _declared_adjustment_active(
    declared: Mapping[str, Any],
    *,
    current_finding_ids: frozenset[str],
    state: FindingState,
    publications_by_id: Mapping[str, Mapping[str, Any]],
    dispositions: Sequence[Mapping[str, Any]],
) -> bool:
    rows_spec = declared.get("rows")
    if not isinstance(rows_spec, Mapping):
        return False
    operation = rows_spec.get("op")
    if operation == "collect_members":
        member_pin = _pin_identity(rows_spec.get("member_fact_type"))
        if member_pin is None:
            return False
        fact_type_id, _version = member_pin
        prefix = f"{fact_type_id}|"
        return any(
            finding_id in current_finding_ids
            and (finding := state.findings.get(finding_id)) is not None
            and isinstance(fact_id := finding.get("fact_id"), str)
            and (
                fact_id == fact_type_id or fact_id.startswith(prefix)
            )
            for finding_id in current_finding_ids
        )
    if operation == "enumerate_published":
        fact_pin = _pin_identity(rows_spec.get("fact_type"))
        if fact_pin is not None:
            fact_type_id, _version = fact_pin
            return derived_activity_present(
                publications=list(publications_by_id.values()),
                dispositions=dispositions,
                fact_type_id=fact_type_id,
            )
        symbol_prefix: Any = rows_spec.get("symbol_prefix")
        return isinstance(symbol_prefix, str) and any(
            isinstance(finding.get("symbol"), str) and finding["symbol"].startswith(symbol_prefix)
            for finding in publications_by_id.values()
        )
    return False


def _current_adjustment_contributor_ids(
    declared: Mapping[str, Any],
    *,
    current_finding_ids: frozenset[str],
    state: FindingState,
    publications_by_id: Mapping[str, Mapping[str, Any]],
) -> frozenset[str]:
    rows_spec = declared.get("rows")
    if not isinstance(rows_spec, Mapping):
        return frozenset()
    if rows_spec.get("op") == "collect_members":
        member_pin = _pin_identity(rows_spec.get("member_fact_type"))
        if member_pin is None:
            return frozenset()
        fact_type_id, _version = member_pin
        return frozenset(
            finding_id
            for finding_id in current_finding_ids
            if (finding := state.findings.get(finding_id)) is not None
            and isinstance(fact_id := finding.get("fact_id"), str)
            and (
                fact_id == fact_type_id or fact_id.startswith(f"{fact_type_id}|")
            )
        )
    if rows_spec.get("op") == "enumerate_published":
        fact_pin = _pin_identity(rows_spec.get("fact_type"))
        prefix = fact_pin[0] if fact_pin is not None else rows_spec.get("symbol_prefix")
        if not isinstance(prefix, str):
            return frozenset()
        return frozenset(
            finding_id
            for finding_id, finding in publications_by_id.items()
            if isinstance(finding.get("symbol"), str)
            and (
                fact_type_matches_symbol(finding["symbol"], prefix)
                if fact_pin is not None
                else finding["symbol"].startswith(prefix)
            )
        )
    return frozenset()


def _serialized_adjustment_contributors_match(
    serialized: Mapping[str, Any],
    declared: Mapping[str, Any],
    *,
    current_finding_ids: frozenset[str],
    state: FindingState,
    publications_by_id: Mapping[str, Mapping[str, Any]],
) -> bool:
    rows = serialized.get("rows")
    if not isinstance(rows, list):
        return False
    contributor_ids: list[str] = []
    for row in rows:
        if not isinstance(row, Mapping) or not isinstance(row.get("finding_id"), str):
            return False
        contributor_ids.append(row["finding_id"])
    if len(contributor_ids) != len(set(contributor_ids)):
        return False
    return frozenset(contributor_ids) == _current_adjustment_contributor_ids(
        declared,
        current_finding_ids=current_finding_ids,
        state=state,
        publications_by_id=publications_by_id,
    )


def _validate_serialized_adjustment_correspondence(
    attachment: Mapping[str, Any],
    itemization: Mapping[str, Any],
    value_itemization: Mapping[str, Any],
    publications_by_id: Mapping[str, Mapping[str, Any]],
    state: FindingState,
    dispositions: Sequence[Mapping[str, Any]],
) -> list[Mapping[str, Any]]:
    """Require serialized adjustment rows to be declared and, for v11, selected."""
    declared_adjustments = [
        adjustment for adjustment in itemization.get("adjustment_rows", [])
        if isinstance(adjustment, Mapping)
    ]
    serialized = value_itemization.get("adjustment_rows")
    if not isinstance(serialized, list):
        raise PresentationModelError("attachment finding has malformed adjustment_rows")
    serialized_rows: list[Mapping[str, Any]] = []
    for index, row in enumerate(serialized):
        if not isinstance(row, Mapping):
            raise PresentationModelError(f"serialized adjustment row {index} is not an object")
        serialized_rows.append(row)

    needs_activity = has_exclusive_adjustment_selection(attachment)
    if needs_activity:
        from packages.kernel.currency import compute_currency

        current_finding_ids = compute_currency(state).current_finding_ids
    else:
        current_finding_ids = frozenset()
    used: set[int] = set()
    row_claims: dict[int, int] = {}
    for adjustment in declared_adjustments:
        claim_key = id(adjustment)
        specs = _declared_adjustment_specs(adjustment)
        if not specs:
            raise PresentationModelError("adjustment declaration has no joinable row or selection path")
        is_selection = isinstance(adjustment.get("selection"), Mapping)
        if is_selection:
            active_specs = [
                spec for spec in specs
                if _declared_adjustment_active(
                    spec,
                    current_finding_ids=current_finding_ids,
                    state=state,
                    publications_by_id=publications_by_id,
                    dispositions=dispositions,
                )
            ]
            if len(active_specs) > 1:
                raise PresentationModelError(
                    f"selected adjustment {adjustment.get('label')!r} has multiple active paths"
                )
            matched_rows: list[tuple[int, Any]] = []
            for index, row in enumerate(serialized_rows):
                matching_specs = [
                    spec for spec in specs
                    if _serialized_row_matches(row, spec, publications_by_id)
                ]
                if len(matching_specs) > 1:
                    raise PresentationModelError(
                        f"serialized adjustment row {index} ambiguously matches selected paths"
                    )
                if matching_specs:
                    matched_rows.append((index, matching_specs[0].get("path_id")))
            selected_paths = {path_id for _index, path_id in matched_rows}
            if len(selected_paths) > 1:
                raise PresentationModelError(
                    f"selected adjustment {adjustment.get('label')!r} has multiple serialized paths"
                )
            if len(active_specs) == 1:
                active_path_id: Any = active_specs[0].get("path_id")
                active_spec = active_specs[0]
                active_contributors = _current_adjustment_contributor_ids(
                    active_spec,
                    current_finding_ids=current_finding_ids,
                    state=state,
                    publications_by_id=publications_by_id,
                )
                active_fact_pin = _pin_identity(active_spec.get("rows", {}).get("fact_type"))
                if (
                    active_spec.get("rows", {}).get("op") == "enumerate_published"
                    and not active_contributors
                    and active_fact_pin is not None
                    and any(
                        row.get("disposition") == "blocked"
                        and isinstance(row.get("symbol"), str)
                        and fact_type_matches_symbol(row["symbol"], active_fact_pin[0])
                        for row in dispositions
                    )
                ):
                    raise PresentationModelError(
                        f"active adjustment path {active_path_id!r} is blocked and cannot publish contributors"
                    )
                active_rows = [
                    index for index, path_id in matched_rows if path_id == active_path_id
                ]
                if len(active_rows) != 1:
                    raise PresentationModelError(
                        f"active adjustment path {active_path_id!r} lacks exactly one serialized row"
                    )
                if not _serialized_adjustment_contributors_match(
                    serialized_rows[active_rows[0]],
                    active_spec,
                    current_finding_ids=current_finding_ids,
                    state=state,
                    publications_by_id=publications_by_id,
                ):
                    raise PresentationModelError(
                        f"active adjustment path {active_path_id!r} has incorrect contributors"
                    )
            elif matched_rows:
                raise PresentationModelError(
                    f"serialized adjustment {adjustment.get('label')!r} has no active declared path"
                )
            for index, _path_id in matched_rows:
                prior_claim = row_claims.get(index)
                if prior_claim is not None and prior_claim != claim_key:
                    raise PresentationModelError(
                        f"serialized adjustment row {index} satisfies multiple declarations"
                    )
                row_claims[index] = claim_key
                used.add(index)
            continue
        matches = [
            index for index, row in enumerate(serialized_rows)
            if _serialized_row_matches(row, specs[0], publications_by_id)
        ]
        if len(matches) != 1:
            raise PresentationModelError(
                f"serialized adjustment rows do not correspond exactly to declared {adjustment.get('label')!r}"
            )
        row_index = matches[0]
        if row_index in row_claims:
            raise PresentationModelError(
                f"serialized adjustment row {row_index} satisfies multiple declarations"
            )
        if has_exclusive_adjustment_selection(attachment) and not _serialized_adjustment_contributors_match(
            serialized_rows[row_index],
            specs[0],
            current_finding_ids=current_finding_ids,
            state=state,
            publications_by_id=publications_by_id,
        ):
            raise PresentationModelError(
                f"direct adjustment {adjustment.get('label')!r} has incorrect contributors"
            )
        row_claims[row_index] = claim_key
        used.add(row_index)

    if len(used) != len(serialized_rows):
        raise PresentationModelError("serialized adjustment rows contain an undeclared adjustment")
    return serialized_rows


def _derived_attachment_subject_sources(
    spec: Mapping[str, Any],
    row_set: Mapping[str, Any],
    *,
    attachment_finding: Mapping[str, Any],
    subtotal: Mapping[str, Any],
    publications: Mapping[str, Mapping[str, Any]],
    acts: Mapping[str, Mapping[str, Any]],
    ledger: Mapping[str, Mapping[str, Any]],
    subjects: Mapping[str, str],
    run_id: str,
) -> dict[str, str]:
    """Reconcile the ordered itemization with the subtotal and recorded subjects."""
    from packages.derivation.publication_correspondence import matches_publication_act
    from packages.derivation.runner import _value_str, itemized_subject_results

    adopted = [pin for pin in attachment_finding["pins"] if pin.get("role") == "adoption"]
    if len(adopted) != 1 or adopted[0] not in subtotal["pins"]:
        raise PresentationModelError("derived attachment and subtotal disagree on the adopted package")
    symbol = spec["symbol"]
    publisher = spec["publisher"]
    publisher_pin = {"role": "computation", **publisher}
    prefix = symbol + "|"
    published_subjects: set[str] = set()
    for act in acts.values():
        finding = act["finding"]
        keyed = finding.get("symbol")
        if not isinstance(keyed, str) or not keyed.startswith(prefix):
            continue
        subject = keyed.removeprefix(prefix)
        if subject not in subjects or publisher_pin not in finding.get("pins", ()):
            continue
        if subject in published_subjects:
            raise PresentationModelError(f"ambiguous derived attachment publications for current subject {subject!r}")
        published_subjects.add(subject)
    leaves: dict[str, str] = {}
    expected: dict[str, dict[str, str]] = {}
    for pin in subtotal["pins"]:
        if pin.get("role") != "input" or pin.get("origin") != "derived":
            continue
        fid = pin["id"]
        finding = publications.get(fid, {})
        disposition = ledger.get(fid, {})
        keyed = finding.get("symbol", "")
        subject = keyed.removeprefix(prefix)
        source_id = subjects.get(subject)
        if (
            not keyed.startswith(prefix)
            or subject in expected
            or source_id is None
            or finding.get("id") != fid
            or pin["version"] != finding.get("version")
            or pin not in attachment_finding["pins"]
            or adopted[0] not in finding.get("pins", ())
            or disposition.get("artifact_id") != publisher["id"]
            or disposition.get("symbol") != keyed
            or not matches_publication_act(finding, acts.get(fid), run_id, disposition.get("act_id"))
            or publisher_pin not in finding["pins"]
            or {"role": "input", "id": source_id, "version": "v1", "origin": "assertion"} not in finding["pins"]
        ):
            raise PresentationModelError(f"derived attachment row {fid!r} disagrees with its publication or current subject")
        expected[subject] = {"finding_id": fid, "value": _value_str(finding["value"])}
        leaves[subject] = source_id

    covered = tuple((subject, "", expected[subject]["value"]) for subject in sorted(expected))
    itemized = [subject for subject, _, _ in itemized_subject_results(spec, covered)]
    rows = [expected[subject] for subject in itemized]
    leaves = {subject: leaves[subject] for subject in itemized}
    total = sum((Decimal(row["value"]) for row in rows), Decimal(0))
    if (
        expected.keys() != subjects.keys()
        or row_set.get("source_family") != spec["source_family"]
        or row_set.get("rows") != rows
        or row_set.get("row_sum") != _value_str(total)
        or row_set.get("subtotal") != {"symbol": subtotal["symbol"], "value": _value_str(total)}
        or Decimal(str(subtotal["value"])) != total
    ):
        raise PresentationModelError(f"derived attachment rows disagree with the ordered subtotal coverage for {symbol!r}")
    return leaves


def _resolve_attachment(
    attachment: Mapping[str, Any],
    *,
    dispositions_by_symbol: Mapping[str, list[Mapping[str, Any]]],
    publications_by_id: Mapping[str, Mapping[str, Any]],
    state: FindingState,
    pin_labels: dict[str, str],
    dispositions: Sequence[Mapping[str, Any]] | None = None,
    publication_acts: Mapping[str, Mapping[str, Any]] | None = None,
    current_finding_ids: frozenset[str] | None = None,
    run_id: str | None = None,
    provenance_out: list[dict[str, Any]] | None = None,
    facts: Mapping[str, Fact] | None = None,
    members: Sequence[Mapping[str, Any]] | None = None,
    citation_names: Mapping[tuple[str, str], str] | None = None,
    show_f8949_row_codes: bool = False,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Resolve one attachment citizen to its status entry and, only when
    published, its itemization detail (ADR-0056).

    Returns ``(status, citation_group)``. ``status`` is always present -
    one of the three atomic dispositions (ADR-0036 Decision 1), never
    silence - and feeds the model's ``attachments`` list. ``citation_group``
    is non-``None`` only for the published case and feeds the unchanged
    ``citationGroups`` list, exactly as before this ADR.
    """
    symbol = attachment["publishes"]
    row = _one_row(dispositions_by_symbol.get(symbol, []), symbol=symbol)
    attachment_id = attachment["id"]
    title = attachment["title"].split(":", 1)[0].strip()

    if row["disposition"] == "inapplicable":
        if row.get("guard_result") is not False:
            raise PresentationModelError(f"unrecognized inapplicable disposition for attachment {attachment['id']!r}")
        status = {
            "id": attachment_id, "title": title,
            "resolved": {"disposition": "guard_inapplicable", "activeCodes": [], "act": None},
        }
        return status, None
    if row["disposition"] == "blocked":
        codes = [row["code"]] if "code" in row else []
        status = {
            "id": attachment_id, "title": title,
            "resolved": {"disposition": "blocked", "activeCodes": codes, "act": None},
        }
        return status, None
    if row["disposition"] != "published":
        raise PresentationModelError(f"unknown disposition {row['disposition']!r} for attachment {attachment['id']!r}")

    attachment_finding = publications_by_id.get(row.get("finding_id", ""))
    if attachment_finding is None:
        raise PresentationModelError(f"attachment cites unrecorded finding {row.get('finding_id')!r}")
    derived_parts = [
        part for part in attachment["itemizations"]
        if any(row_set["rows"]["op"] == "collect_subject_results" for row_set in part.get("row_sets", []))
    ]
    if derived_parts:
        from packages.derivation.publication_correspondence import matches_publication_act

        if publication_acts is None or run_id is None or current_finding_ids is None:
            raise PresentationModelError("derived attachment rows require same-run acts and current subjects")
        if not matches_publication_act(
            attachment_finding, publication_acts.get(attachment_finding["id"]), run_id, row.get("act_id"),
        ):
            raise PresentationModelError("attachment finding disagrees with its publication act")
        value = attachment_finding["value"]
        if (
            not isinstance(value, Mapping)
            or [item.get("part_id") for item in value.get("itemizations", [])]
            != [part["part_id"] for part in attachment["itemizations"]]
        ):
            raise PresentationModelError("derived attachment disagrees with the declared itemization parts")
        ledger = {
            entry["finding_id"]: entry
            for entry in dispositions or ()
            if entry.get("disposition") == "published" and "finding_id" in entry
        }
        current_facts = facts_of(state.fact_state)
        subject_types = {
            part["row_sets"][0]["rows"]["subject"]["id"] for part in derived_parts
        }
        current_subjects: dict[str, dict[str, str]] = {type_id: {} for type_id in subject_types}
        for fid in current_finding_ids:
            recorded = state.findings.get(fid)
            if recorded is None:
                continue
            fact_id = recorded["fact_id"]
            fact = current_facts.get(fact_id)
            if fact is not None and fact.fact_type_id in current_subjects:
                current = current_subjects[fact.fact_type_id]
                if fact_id in current:
                    raise PresentationModelError(f"derived attachment subject {fact_id!r} has multiple current findings")
                current[fact_id] = fid
    parts: list[dict[str, Any]] = []
    for itemization in attachment["itemizations"]:
        subject_sources: dict[str, str] = {}
        if has_conditional_parts(attachment) and not any(
            entry.get("part_id") == itemization["part_id"]
            for entry in (attachment_finding.get("value") or {}).get("itemizations", [])
        ):
            # attachment-rule.v12: a part the run omitted is absent from the
            # page; the reason stays in the finding's `omitted_parts`.
            continue
        tie_symbol = itemization["tie_out"]["line_symbol"]
        tie_row = _one_row(dispositions_by_symbol.get(tie_symbol, []), symbol=tie_symbol)
        if tie_row["disposition"] != "published":
            raise PresentationModelError(f"itemization tie-out {tie_symbol!r} is not published")
        finding = publications_by_id.get(tie_row["finding_id"])
        if finding is None:
            raise PresentationModelError(f"itemization tie-out cites unrecorded finding {tie_row['finding_id']!r}")
        value = _numeric_value(finding["value"], symbol=tie_symbol)
        part_id = itemization["part_id"]
        value_itemization = None
        if isinstance(attachment_finding.get("value"), dict):
            value_itemization = next(
                (entry for entry in attachment_finding["value"].get("itemizations", []) if entry.get("part_id") == part_id),
                None,
            )
        if is_attachment(attachment):
            if value_itemization is None:
                raise PresentationModelError(f"attachment finding omits itemization value for {part_id!r}")
            assert isinstance(value_itemization, dict)
            if itemization in derived_parts:
                assert publication_acts is not None and run_id is not None
                rows = value_itemization.get("row_sets", [])
                if len(rows) != 1:
                    raise PresentationModelError(f"expected exactly one derived row set for {part_id!r}")
                spec = itemization["row_sets"][0]["rows"]
                if (
                    finding.get("symbol") != tie_symbol
                    or value_itemization.get("adjustment_rows") != []
                    or value_itemization.get("part_sum") != rows[0].get("row_sum")
                    or value_itemization.get("tie_out") != {
                        "line_symbol": tie_symbol, "line_value": rows[0].get("row_sum"),
                    }
                ):
                    raise PresentationModelError("derived attachment disagrees with its part tie-out")
                if not matches_publication_act(
                    finding, publication_acts.get(finding["id"]), run_id, tie_row.get("act_id"),
                ):
                    raise PresentationModelError("derived attachment subtotal disagrees with its publication act")
                subject_sources = _derived_attachment_subject_sources(
                    spec, rows[0], attachment_finding=attachment_finding, subtotal=finding,
                    publications=publications_by_id, acts=publication_acts, ledger=ledger,
                    subjects=current_subjects.get(spec["subject"]["id"], {}), run_id=run_id,
                )
                leaves = {(fid, "v1") for fid in subject_sources.values()}
            else:
                positive_ids = {
                    row["finding_id"]
                    for row_set in value_itemization.get("row_sets", [])
                    for row in row_set.get("rows", [])
                }
                leaves = {(finding_id, "v1") for finding_id in positive_ids}
                for finding_id, _version in leaves:
                    if finding_id not in state.findings:
                        raise PresentationModelError(f"citation lineage references unrecorded finding {finding_id!r}")
        else:
            leaves = _raw_leaves(
                finding["pins"], publications_by_id=publications_by_id, state=state, root_id=finding["id"]
            )
        sites: list[dict[str, Any]] = []
        for index, (leaf_id, leaf_version) in enumerate(sorted(leaves)):
            if _is_closure_finding(leaf_id, state):
                continue
            _store_pin_label(
                pin_labels,
                leaf_id,
                _finding_record_label(
                    leaf_id, state, facts=facts, members=members, citation_names=citation_names,
                ),
            )
            sites.append(_citation_site(f"{part_id}-src-{index}", leaf_id, leaf_version, itemization["label"]))
        tie_out_text = f"Reported subtotal: {value}"
        if has_conditional_parts(attachment) and isinstance(value_itemization, dict) and "limited_to" in value_itemization:
            limited = value_itemization["limited_to"]
            def plain(text: Any) -> str:
                return format(Decimal(str(text)).normalize(), "f")

            tie_out_text = (
                f"Recorded: {plain(value_itemization['part_sum'])}. Limited to {limited['label']} of {plain(limited['value'])}. "
                f"On this line: {plain(value)}. Not counted: {plain(value_itemization['not_counted'])}."
            )
        part_model = {
            "heading": itemization["label"],
            "citationSites": sites,
            "tieOutText": tie_out_text,
        }
        if show_f8949_row_codes and part_id.endswith("-proceeds") and subject_sources:
            sales = {subject: state.findings[source_id] for subject, source_id in subject_sources.items()}
            part_model["saleRows"] = _f8949_sale_rows(part_id, sales, sites, pin_labels)
        parts.append(part_model)
        if has_adjustment_rows(attachment):
            assert isinstance(value_itemization, dict)
            selected_adjustments = _validate_serialized_adjustment_correspondence(
                attachment,
                itemization,
                value_itemization,
                publications_by_id,
                state,
                dispositions or [row for rows in dispositions_by_symbol.values() for row in rows],
            )
            for adjustment_value in selected_adjustments:
                if not isinstance(adjustment_value, dict):
                    continue
                adj_label = str(adjustment_value.get("label") or "")
                adj_kind = str(adjustment_value.get("kind") or "")
                adjustment_sites: list[dict[str, Any]] = []
                existing_adjustment_part = next(
                    (
                        part for part in parts
                        if has_exclusive_adjustment_selection(attachment)
                        and part.get("heading") == adj_label
                        and part.get("adjustmentKind") == adj_kind
                    ),
                    None,
                )
                site_offset = len(existing_adjustment_part.get("citationSites", [])) if existing_adjustment_part else 0
                for index, row in enumerate(adjustment_value.get("rows", [])):
                    leaf_id = row["finding_id"]
                    # v11's derived nominee path itemizes a published finding
                    # rather than a projected source assertion.  Keep the
                    # row-level citation on that published finding; the
                    # provenance walk below expands it to the recorded source
                    # leaves.  Direct/legacy rows still require a projected
                    # finding, as before.
                    if leaf_id not in state.findings and not (
                        has_exclusive_adjustment_selection(attachment)
                        and leaf_id in publications_by_id
                        and str(leaf_id).startswith("finding:derived:")
                    ):
                        raise PresentationModelError(f"citation lineage references unrecorded finding {leaf_id!r}")
                    _store_pin_label(
                        pin_labels,
                        leaf_id,
                        _finding_record_label(
                            leaf_id, state, facts=facts, members=members, citation_names=citation_names,
                        ),
                    )
                    adjustment_sites.append(
                        _citation_site(
                            f"{part_id}-adjustment-{site_offset + index}",
                            leaf_id,
                            "v1",
                            adj_label,
                        )
                    )
                adjustment_part = {
                    "heading": adj_label,
                    "citationSites": adjustment_sites,
                    "tieOutText": f"Adjustment: -{adjustment_value['row_sum']}",
                }
                if has_exclusive_adjustment_selection(attachment):
                    # Preserve the producer's declared kind beside the
                    # displayed adjustment so standalone payload validation
                    # can check the group relationship without tax-specific
                    # labels or ids.
                    adjustment_part["adjustmentKind"] = adj_kind
                if existing_adjustment_part is None:
                    parts.append(adjustment_part)
                else:
                    # The form displays one aggregate adjustment label while
                    # provenanceGroups retain one group per report finding.
                    existing_adjustment_part["citationSites"].extend(adjustment_sites)
                    existing_adjustment_part["tieOutText"] += f"; {adjustment_part['tieOutText']}"
                if provenance_out is None:
                    continue
                for index, row in enumerate(adjustment_value.get("rows") or []):
                    fid = row.get("finding_id")
                    if not isinstance(fid, str) or not fid.startswith("finding:derived:"):
                        continue
                    finding = publications_by_id.get(fid)
                    if finding is None:
                        continue
                    finding_pins = finding.get("pins") or []
                    if not any(pin.get("role") == "citation" for pin in finding_pins if isinstance(pin, Mapping)):
                        raise PresentationModelError(
                            f"derived adjustment finding {fid!r} is missing citation lineage"
                        )
                    if not any(pin.get("role") == "computation" for pin in finding_pins if isinstance(pin, Mapping)):
                        raise PresentationModelError(
                            f"derived adjustment finding {fid!r} is missing rule lineage"
                        )
                    if not any(
                        pin.get("role") in {"input", "choice"}
                        for pin in finding_pins
                        if isinstance(pin, Mapping)
                    ):
                        raise PresentationModelError(
                            f"derived adjustment finding {fid!r} is missing contributing input lineage"
                        )
                    identities = _recorded_derived_pin_identities(
                        fid, publications_by_id, seen=frozenset()
                    )
                    if not identities:
                        raise PresentationModelError(
                            f"derived adjustment finding {fid!r} has empty recorded lineage"
                        )
                    reader = _reader_label_for_finding(finding, adj_label)
                    sites = []
                    for site_index, (leaf_id, leaf_version) in enumerate(sorted(identities)):
                        _store_pin_label(
                            pin_labels,
                            leaf_id,
                            _finding_record_label(
                                leaf_id, state, facts=facts, members=members, citation_names=citation_names,
                            ),
                        )
                        sites.append(
                            _citation_site(
                                f"provenance-{fid}-{site_index}",
                                leaf_id,
                                leaf_version,
                                reader,
                            )
                        )
                    provenance_out.append({
                        "id": fid,
                        "attachmentId": attachment_id,
                        "adjustmentKind": adj_kind,
                        "adjustmentLabel": adj_label,
                        "label": reader,
                        "citationSites": sites,
                        "tieOutText": f"Recorded contributing reduction {finding.get('value')}",
                    })

    group = {"id": attachment_id, "title": title, "parts": parts}
    status = {
        "id": attachment_id, "title": title,
        "resolved": {"disposition": "published", "activeCodes": [], "act": None},
    }
    return status, group


def build_presentation_model(
    *,
    run_id: str,
    resolved_members: Sequence[Mapping[str, Any]],
    state: FindingState,
    publications: Sequence[Any],
    dispositions: Sequence[Mapping[str, Any]],
    authorization: Mapping[str, Any] | None = None,
    workspace_revision: int | None = None,
    symbol_fact_types: Mapping[str, str] | None = None,
    adopted_package: tuple[str, str] | None = None,
    current_finding_ids: frozenset[str] | None = None,
    authoritative_acts: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build the presentation-model.v1 payload from coordinator-internal state only.

    ``publications`` is ``RunResult.publications`` (a sequence of objects with
    an ``.act``/``.finding`` pair); ``dispositions`` is ``RunResult.dispositions``.
    Raises :class:`PresentationModelError` on any missing/ambiguous join,
    unknown disposition, invalid numeric publication, or untraceable citation
    lineage — never on a guess.

    ``symbol_fact_types``, when supplied, is the package's input-binding map
    (symbol -> fact type id); it lets a line blocked on a binding symbol name
    the question declared for that fact type. Omitted, behaviour is unchanged.

    ``authorization``, when supplied, is the production
    ``authorization.authorization_provenance(resolution)`` payload for this
    run's resolved standing authorization, so the resolved authorization
    reaches the production presentation/explanation root, not only the
    in-memory ``LiveCoordinatorOutcome``. Optional and omitted entirely from
    the model when ``None``, so existing callers that never resolve an
    authorization are unaffected.

    ``workspace_revision``, when supplied, is the workspace revision
    ``live_coordinate_run`` read for this run. It is the only addition this
    function reads from outside its own four coordinator-internal inputs,
    and only feeds the optional ``line21Explanation`` block (Track 1a); it is
    never read from the workspace log after the run.

    ``adopted_package``, when supplied, is ``(package id, version)`` of the
    package the run adopted. From core v75 a blocked selection line whose
    roots include an unconfirmed family names that family's closure question
    beside its selection reason. Omitted, or any earlier package, the
    selection reason stands alone, as before.
    """
    from packages.tax.loader import (
        COVERED_FLAG_REFUSAL_CODE,
        COVERED_FLAG_REFUSAL_SENTENCE,
        IDENTITY_EXCLUSIVITY_COLLISION_SENTENCE,
        SALE_COLLISION_CATEGORY_LABELS,
        STATEMENT_QUESTION_ENTITY_KINDS,
        STATEMENT_QUESTION_NEEDS,
        covered_flag_refusal_map,
        withholding_statement_question_entities,
    )

    names_closure_question = (
        adopted_package is not None
    )
    names_later_refs = (
        adopted_package is not None
    )
    names_covered_flag_refusal = (
        adopted_package is not None
        and covered_flag_refusal_map(adopted_package[0], adopted_package[1]) is not None
    )
    explains_collision = (
        adopted_package is not None
    )
    refusal_sentence = COVERED_FLAG_REFUSAL_SENTENCE if names_covered_flag_refusal else None
    refusal_token = COVERED_FLAG_REFUSAL_CODE if names_covered_flag_refusal else None
    collision_sentence = IDENTITY_EXCLUSIVITY_COLLISION_SENTENCE if explains_collision else None
    collision_category_labels = SALE_COLLISION_CATEGORY_LABELS if explains_collision else None
    constraint_meanings = _constraint_meanings(resolved_members) if names_covered_flag_refusal else None
    _reject_unsupported_presentation_schemas(resolved_members)
    fields = [m for m in resolved_members if m.get("schema") in FIELD_SCHEMAS]
    attachments = [m for m in resolved_members if is_attachment(m)]
    rules_by_id = _rules_by_id(resolved_members)
    citation_names = {
        (member["fact_type"]["id"], member["fact_type"]["version"]): member["name"]
        for member in resolved_members if member.get("schema") == "citation-name.v1"
    }
    citations: dict[tuple[str, str], Mapping[str, Any]] = {}
    for member in resolved_members:
        if member.get("schema") == "citation.v1":
            identity = _citation_identity(member, owner="resolved citation citizen")
            if identity in citations:
                raise PresentationModelError(f"duplicate resolved citation identity {identity!r}")
            citations[identity] = member
    publications_by_id: dict[str, Mapping[str, Any]] = {}
    publication_act_findings: dict[str, Mapping[str, Any]] = {}
    publication_acts: dict[str, Mapping[str, Any]] = {}
    for publication in publications:
        finding = publication.finding
        finding_id = finding.get("id") if isinstance(finding, Mapping) else None
        if not isinstance(finding_id, str) or not finding_id:
            raise PresentationModelError("publication finding is missing a non-empty id")
        if finding_id in publications_by_id:
            raise PresentationModelError(f"duplicate publication finding id {finding_id!r}")
        publications_by_id[finding_id] = finding
        act = getattr(publication, "act", None)
        if isinstance(act, Mapping) and act.get("run_id") == run_id and isinstance(act.get("finding"), Mapping):
            publication_acts[finding_id] = act
            publication_act_findings[finding_id] = act["finding"]
    by_symbol = _dispositions_by_symbol(dispositions, rules_by_id)
    question_groups, question_refs_by_family, question_refs_by_fact_type = _question_group_catalog(
        resolved_members, state, current_finding_ids=current_finding_ids,
        authoritative_acts=authoritative_acts,
    )
    roster_members = _RosterMembers(rules_by_id, state)
    statement_questions = (
        _StatementQuestions(
            rules_by_id=rules_by_id, state=state, resolved_members=resolved_members,
            publications_by_id=publications_by_id, by_symbol=by_symbol,
            entity_kinds=STATEMENT_QUESTION_ENTITY_KINDS, needs=STATEMENT_QUESTION_NEEDS,
            withholding_entities=withholding_statement_question_entities(*adopted_package),
            current_finding_ids=current_finding_ids,
            adopted_package=adopted_package,
        )
        if adopted_package is not None
        else None
    )
    labels_selection_blocks = adopted_package is not None
    sale_questions = _SaleQuestions(
        adopted_package, state, current_finding_ids, resolved_members, publications_by_id, publication_act_findings,
    )
    answer_explanations = _answer_explanation_sentences(
        resolved_members, state, current_finding_ids=current_finding_ids,
    )
    # A current Form 2555 amount needs a review link beside its separate
    # answer explanation. The linked target stays the same as when unanswered.
    amount_fact = "tax.us.2025.ctc.sch8812.no-form-2555-line45-or-line50-amount"
    amount_review_prompt = "Review your recorded answer about Form 2555 amounts."
    amount_explanations = {}
    for group_id, question_group in question_groups.items():
        target = question_group["answerTarget"]
        if target["factTypeId"] == amount_fact and target["factId"] in answer_explanations:
            amount_explanations[group_id] = answer_explanations[target["factId"]]
    member_violation_targets: dict[tuple[str, str], set[str]] = {}
    for pub in publications_by_id.values():
        sym = str(pub.get("symbol") or "")
        marker = ".member-validation.synthesized."
        if marker not in sym:
            continue
        fam_id = sym.split(marker, 1)[0]
        val = pub.get("value")
        if not isinstance(val, Mapping):
            continue
        mfid = val.get("member_fact_id")
        if not isinstance(mfid, str) or not mfid:
            continue
        for viol in val.get("violations") or ():
            if isinstance(viol, Mapping) and isinstance(viol.get("block_code"), str):
                member_violation_targets.setdefault((fam_id, viol["block_code"]), set()).add(mfid)

    pin_labels: dict[str, str] = {}
    sections: list[dict[str, Any]] = []
    graph_builder = GraphBuilder(publications_by_id, state.findings, run_id=run_id)
    section_roots: dict[str, dict[str, Any]] = {}
    disposition_nodes: dict[str, dict[str, Any]] = {}
    disposition_active: set[str] = set()
    producers_by_symbol: dict[str, list[Mapping[str, Any]]] = {}
    for rule in rules_by_id.values():
        producers_by_symbol.setdefault(str(rule["publishes"]), []).append(rule)

    def disposition_walk(symbol: str) -> str:
        if symbol in disposition_active:
            raise PresentationModelError("cyclic disposition explanation")
        if symbol in disposition_nodes:
            return symbol
        disposition_active.add(symbol)
        rows = by_symbol.get(symbol, [])
        published = [r for r in rows if r.get("disposition") == "published"]
        if len(published) > 1:
            raise PresentationModelError("ambiguous published disposition predecessor")
        blocked = [r for r in rows if r.get("disposition") == "blocked"]
        inapplicable = [r for r in rows if r.get("disposition") == "inapplicable"]
        selected = published[:1] or blocked or inapplicable
        node: dict[str, Any] = {"symbol": symbol, "records": [dict(r) for r in selected], "children": []}
        if published:
            try:
                node["findingRoot"] = graph_builder.add_root(str(published[0]["finding_id"]), role="input")
            except (KeyError, TypeError, ValueError) as exc:
                raise PresentationModelError("invalid disposition predecessor") from exc
        elif selected:
            selected_ids = {str(row.get("artifact_id")) for row in selected}
            relevant = [rule for rule in producers_by_symbol.get(symbol, []) if
                        not blocked or str(rule.get("id")) in selected_ids]
            required = {dep for rule in relevant for dep in rule.get("requires", []) if isinstance(dep, str)}
            for dependency in sorted(required & producers_by_symbol.keys()):
                node["children"].append(disposition_walk(dependency))
        disposition_active.remove(symbol)
        disposition_nodes[symbol] = node
        return symbol

    def field_closure_reasons(
        field: Mapping[str, Any], row: Mapping[str, Any], answer_sentences: set[str],
    ) -> list[dict[str, Any]]:
        closure_options: dict[str, Any] = {
            "resolved_members": resolved_members,
            "by_symbol": by_symbol,
            "question_refs_out": row_question_candidates,
            "withholding_reasons_out": withholding_reasons,
            "sale_reasons_out": sale_reasons,
            "sale_questions": sale_questions,
            "question_refs_by_family": question_refs_by_family,
            "question_refs_by_fact_type": question_refs_by_fact_type,
            "symbol_fact_types": symbol_fact_types,
            "later_any_arm_refs": names_later_refs,
            "refusal_sentence": refusal_sentence,
            "refusal_token": refusal_token,
            "constraint_meanings": constraint_meanings,
            "roster_members": roster_members,
            "member_violation_targets": member_violation_targets,
            "collision_sentence": collision_sentence,
            "collision_category_labels": collision_category_labels,
            "statement_questions": statement_questions,
            "labels_selection_blocks": labels_selection_blocks,
            "answer_explanations": answer_explanations,
            "answer_sentences_out": answer_sentences,
        }
        mixed_blocker = _line9_mixed_blocker_explanation(
            field, row, by_symbol, adopted_package,
        )
        if mixed_blocker is not None:
            explanation, partial_leaf = mixed_blocker
            closure_options.update({
                "partial_family": _NONCOVERED_LT_FAMILY,
                "partial_leaf": partial_leaf,
                "partial_explanation": explanation,
            })
        return _closure_question_reasons(row, **closure_options)

    for field in sorted(fields, key=lambda f: f["id"]):
        symbol = field["binds_symbol"]
        row = _one_row(by_symbol.get(symbol, []), symbol=symbol)
        section_id = _section_id(field)
        resolved, citation_sites = _resolve_field_row(
            row, field, section_id=section_id, publications_by_id=publications_by_id,
            state=state, run_id=run_id, pin_labels=pin_labels, members=resolved_members,
            citation_names=citation_names,
        )
        if resolved["disposition"] in _NUMERIC_DISPOSITIONS | _CATEGORICAL_DISPOSITIONS:
            _require_declared_field_citation_chain(field, row, rules_by_id, citations)
        producer = rules_by_id.get(str(row.get("artifact_id")))
        selection_attached = False
        row_question_candidates: list[dict[str, Any]] = []
        withholding_reasons: dict[str, list[dict[str, Any]]] = {}
        sale_reasons: dict[str, list[dict[str, Any]]] = {}
        answer_sentences: set[str] = set()
        if (resolved["disposition"] == "blocked" and producer is not None
                and takes_subject_selection(producer) and "selection" in producer):
            reasons = _selection_blocked_reasons(
                row, producer, resolved_members=resolved_members, rules_by_id=rules_by_id, state=state,
                publications_by_id=publications_by_id, dispositions=dispositions,
            )
            if reasons:
                resolved["reasons"] = reasons
                selection_attached = True
        if resolved["disposition"] == "blocked" and "reasons" not in resolved:
            closure_reasons = field_closure_reasons(field, row, answer_sentences)
            if closure_reasons:
                resolved["reasons"] = closure_reasons
        elif selection_attached and names_closure_question and resolved["disposition"] == "blocked":
            # The selection reason is already attached, which used to skip
            # the closure walk. From core v75 the walk still runs, and its
            # question is named beside that reason.
            closure_reasons = field_closure_reasons(field, row, answer_sentences)
            if closure_reasons:
                selection_reasons = resolved["reasons"]
                combined_reasons, closure_reason_indices = _reasons_beside(
                    selection_reasons, closure_reasons,
                )
                resolved["reasons"] = combined_reasons
                for reference in row_question_candidates:
                    reference["reasonIndices"] = closure_reason_indices.get(
                        str(reference.get("question")), [],
                    )
        if row_question_candidates:
            question_refs = _finalize_question_references(
                row_question_candidates, resolved.get("reasons", []),
            )
            if question_refs:
                resolved["questionRefs"] = question_refs
        display_reasons = withholding_reasons | sale_reasons
        if display_reasons:
            resolved["reasons"] = _expand_withholding_reasons(
                resolved["reasons"], resolved.get("questionRefs", ()), display_reasons,
            )
        for reference in resolved.get("questionRefs", ()):
            explanation = amount_explanations.get(reference["groupId"])
            if explanation is not None:
                for index in reference["reasonIndices"]:
                    resolved["reasons"][index]["sentence"] = amount_review_prompt
                answer_sentences.add(explanation)
        if answer_sentences:
            # Append the unlinked sentences after assigning existing reason indices.
            reasons = resolved.setdefault("reasons", [])
            existing = {reason["sentence"] for reason in reasons}
            reasons.extend({"sentence": sentence} for sentence in sorted(answer_sentences - existing))
        if row["disposition"] == "published":
            try:
                graph_builder.add_root(str(row["finding_id"]), role="output", authorization=authorization)
            except (KeyError, TypeError, ValueError) as exc:
                raise PresentationModelError("invalid published explanation") from exc
            section_roots[section_id] = {"kind": "published", "root": len(graph_builder.roots) - 1}
        else:
            section_roots[section_id] = {"kind": "disposition", "root": disposition_walk(str(symbol))}
        sections.append({
            "id": section_id,
            "field": dict(field),
            "resolved": resolved,
            "citationSites": citation_sites,
        })

    decisions = _tie_breaker_decisions(
        state=state,
        publications_by_id=publications_by_id,
        members=resolved_members,
    )
    if decisions:
        for section in sections:
            if section["field"].get("binds_symbol") == _DTB_CHILD_COUNT_SYMBOL:
                section["tieBreakerDecisions"] = decisions

    field_citation_labels: dict[str, str | None] = {}
    presented = _NUMERIC_DISPOSITIONS | _CATEGORICAL_DISPOSITIONS
    for section in sections:
        if section["resolved"]["disposition"] not in presented:
            continue
        citation = section["field"].get("citation") or {}
        citation_id = citation.get("id")
        field_label = section["field"].get("label")
        if not isinstance(citation_id, str) or not citation_id:
            continue
        if not isinstance(field_label, str) or not field_label:
            continue
        previous = field_citation_labels.get(citation_id, field_label)
        field_citation_labels[citation_id] = field_label if previous == field_label else None
    for citation_id, field_label in field_citation_labels.items():
        _store_pin_label(pin_labels, citation_id, field_label)

    citation_groups: list[dict[str, Any]] = []
    attachments_out: list[dict[str, Any]] = []
    provenance_groups: list[dict[str, Any]] = []
    for attachment in sorted(attachments, key=lambda a: a["id"]):
        resolver_kwargs: dict[str, Any] = {
            "dispositions_by_symbol": by_symbol,
            "publications_by_id": publications_by_id,
            "state": state,
            "pin_labels": pin_labels,
            "dispositions": dispositions,
            "members": resolved_members,
        }
        if citation_names:
            resolver_kwargs["citation_names"] = citation_names
        # The contract-unit prototype installs a temporary resolver wrapper
        # with the pre-carrier signature. Keep that exploratory harness
        # runnable while the production resolver receives the new collector
        # explicitly; no prototype behavior is part of admission.
        if "provenance_out" in inspect.signature(_resolve_attachment).parameters:
            resolver_kwargs["provenance_out"] = provenance_groups
        if has_derived_rows(attachment):
            resolver_kwargs.update(
                publication_acts=publication_acts, current_finding_ids=current_finding_ids, run_id=run_id,
            )
        if (
            attachment["id"] == _F8949_ATTACHMENT_ID and adopted_package is not None
        ):
            resolver_kwargs["show_f8949_row_codes"] = True
        status, group = _resolve_attachment(attachment, **resolver_kwargs)
        attachments_out.append(status)
        if group is not None:
            citation_groups.append(group)
            if resolver_kwargs.get("show_f8949_row_codes"):
                row = _one_row(by_symbol.get(attachment["publishes"], []), symbol=attachment["publishes"])
                graph_builder.add_root(row["finding_id"], role="output", authorization=authorization)

    unsupported_source_findings = [
        {
            "factTypeId": finding.fact_type_id,
            "factTypeTitle": finding.fact_type_title,
            "findingId": finding.finding_id,
            "factId": finding.fact_id,
            "value": finding.value,
        }
        for finding in untranslated_source_findings(state, resolved_members)
    ]

    used_question_group_ids = {
        reference["groupId"]
        for section in sections
        for reference in section["resolved"].get("questionRefs", [])
    }
    explanation_graph = graph_builder.to_dict()
    from packages.tax.f1099k_box4 import CORES as F1099K_BOX4_CORES

    if adopted_package in F1099K_BOX4_CORES:
        _label_f1099k_box4_trace(explanation_graph, pin_labels, state)
    model = {
        "schema": PRESENTATION_MODEL_VERSION,
        "runId": run_id,
        "pinLabels": pin_labels,
        "sections": sections,
        "citationGroups": citation_groups,
        "attachments": attachments_out,
        "unsupportedSourceFindings": unsupported_source_findings,
        "explanationGraph": explanation_graph,
        "sectionRoots": section_roots,
        "dispositionNodes": disposition_nodes,
        "questionGroups": [
            {**question_groups[group_id], "question": amount_review_prompt}
            if group_id in amount_explanations else question_groups[group_id]
            for group_id in sorted(used_question_group_ids)
        ],
    }
    if provenance_groups:
        model["provenanceGroups"] = provenance_groups
    if authorization is not None:
        model["authorization"] = dict(authorization)
    calculation_view = _calculation_view(
        resolved_members=resolved_members, state=state,
        publications=publications_by_id, dispositions=dispositions,
    )
    if calculation_view is not None:
        model["calculationView"] = calculation_view
    topic_inputs = TopicInputs(
        run_id=run_id, workspace_revision=workspace_revision, resolved_members=resolved_members,
        state=state, publications=publications, publications_by_id=publications_by_id,
        dispositions=dispositions, sections=sections,
    )
    for topic in BLOCK_TOPICS:
        block = topic.build(topic_inputs)
        if block is not None:
            model[topic.block_key] = block
    validate_presentation_model(model)
    return model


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
    single numeric/categorical value of its own to carry."""
    _require_keys(resolved, frozenset({"disposition", "activeCodes", "act"}), frozenset(), path)
    disposition = resolved.get("disposition")
    if disposition not in _ATTACHMENT_DISPOSITIONS:
        raise PresentationModelError(f"{path}.disposition: unknown attachment disposition {disposition!r}")
    if not isinstance(resolved["activeCodes"], list) or not all(isinstance(c, str) for c in resolved["activeCodes"]):
        raise PresentationModelError(f"{path}.activeCodes: expected a list of strings")
    if resolved["act"] is not None:
        raise PresentationModelError(f"{path}.act: must be null for an attachment status entry")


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


def project_presentation_v1(model: Mapping[str, Any]) -> dict[str, Any]:
    """Return the named historical view without inventing graph data."""
    validate_presentation_model(model)
    result = dict(model)
    if result["schema"] == PRESENTATION_MODEL_VERSION:
        result.pop("explanationGraph")
        result.pop("sectionRoots")
        result.pop("dispositionNodes")
        if result["schema"] == PRESENTATION_MODEL_VERSION:
            result.pop("questionGroups")
            projected_sections = []
            for section in result["sections"]:
                row = dict(section)
                resolved = dict(row["resolved"])
                resolved.pop("questionRefs", None)
                row["resolved"] = resolved
                projected_sections.append(row)
            result["sections"] = projected_sections
        result["schema"] = LEGACY_PRESENTATION_MODEL_VERSION
    return result


def _validate_question_groups(model: Mapping[str, Any]) -> None:
    from packages.tax.sale_recording import is_sale_flag_producer
    groups = model.get("questionGroups")
    if not isinstance(groups, list):
        raise PresentationModelError("$.questionGroups: expected a list")
    by_id: dict[str, Mapping[str, Any]] = {}
    by_target: set[tuple[str, str, str, str | None]] = set()
    for index, group in enumerate(groups):
        path = f"$.questionGroups[{index}]"
        _require_keys(group, frozenset({"id", "question", "answerTarget", "producers"}), frozenset(), path)
        if not isinstance(group["id"], str) or not group["id"] or group["id"] in by_id:
            raise PresentationModelError(f"{path}.id: expected unique non-empty string")
        if not isinstance(group["question"], str) or not group["question"].strip():
            raise PresentationModelError(f"{path}.question: expected non-empty string")
        target = group["answerTarget"]
        tp = f"{path}.answerTarget"
        _require_keys(
            target,
            frozenset({"factTypeId", "factTypeVersion", "factId", "identityKeys"}),
            frozenset({"statementLabel"}),
            tp,
        )
        for key in ("factTypeId", "factTypeVersion", "factId"):
            if not isinstance(target[key], str) or not target[key]:
                raise PresentationModelError(f"{tp}.{key}: expected non-empty string")
        keys = target["identityKeys"]
        if not isinstance(keys, list) or not keys:
            raise PresentationModelError(f"{tp}.identityKeys: expected a non-empty list")
        key_names: set[str] = set()
        identity: list[tuple[str, str]] = []
        for key_index, key in enumerate(keys):
            kp = f"{tp}.identityKeys[{key_index}]"
            _require_keys(key, frozenset({"name", "value"}), frozenset(), kp)
            name, value = key["name"], key["value"]
            if not isinstance(name, str) or not name or name in key_names:
                raise PresentationModelError(f"{kp}.name: expected a unique non-empty string")
            if not isinstance(value, str) or not value:
                raise PresentationModelError(f"{kp}.value: expected non-empty string")
            key_names.add(name)
            identity.append((name, value))
        statement_label = target.get("statementLabel")
        if statement_label is not None:
            label_path = f"{tp}.statementLabel"
            _require_keys(
                statement_label,
                frozenset(),
                frozenset({"lender", "statement", "taxYear"}),
                label_path,
            )
            if (
                not isinstance(statement_label, Mapping)
                or not (statement_label.get("statement") or statement_label.get("lender"))
                or any(not isinstance(value, str) or not value for value in statement_label.values())
            ):
                raise PresentationModelError(f"{label_path}: expected safe statement labels")
        try:
            canonical_fact_id = fact_id_for(target["factTypeId"], tuple(identity))
        except (TypeError, ValueError) as exc:
            raise PresentationModelError(f"{tp}: malformed identity keys") from exc
        if target["factId"] != canonical_fact_id:
            raise PresentationModelError(f"{tp}.factId: does not match its identity keys")
        producers = group["producers"]
        if not isinstance(producers, list) or not producers:
            raise PresentationModelError(f"{path}.producers: expected a non-empty list")
        seen_producers: set[tuple[str, str, str]] = set()
        for producer_index, producer in enumerate(producers):
            pp = f"{path}.producers[{producer_index}]"
            _require_keys(producer, frozenset({"schema", "id", "version"}), frozenset(), pp)
            if any(not isinstance(producer[key], str) or not producer[key] for key in ("schema", "id", "version")):
                raise PresentationModelError(f"{pp}: expected non-empty producer identity strings")
            producer_key = (producer["schema"], producer["id"], producer["version"])
            if producer_key in seen_producers:
                raise PresentationModelError(f"{pp}: duplicate producer reference")
            seen_producers.add(producer_key)
        flag_producers = [pin for pin in producers if is_sale_flag_producer(target["factTypeId"], pin)]
        if flag_producers and len(producers) != 1:
            raise PresentationModelError(f"{path}.producers: conflicting sale field producers")
        field_question = flag_producers[0]["id"] if flag_producers else None
        expected_id = _question_group_id(target["factTypeId"], target["factTypeVersion"], keys, field_question)
        if group["id"] != expected_id:
            raise PresentationModelError(f"{path}.id: does not match answer target")
        target_key = (target["factTypeId"], target["factTypeVersion"], target["factId"], field_question)
        if target_key in by_target:
            raise PresentationModelError(f"{path}.answerTarget: duplicate group for answer target")
        by_target.add(target_key)
        by_id[group["id"]] = group

    referenced_groups: set[str] = set()
    for section_index, section in enumerate(model.get("sections", [])):
        if not isinstance(section, Mapping) or not isinstance(section.get("resolved"), Mapping):
            continue
        resolved = section["resolved"]
        refs = resolved.get("questionRefs")
        if refs is None:
            continue
        rp = f"$.sections[{section_index}].resolved.questionRefs"
        if resolved.get("disposition") != "blocked" or not isinstance(refs, list) or not refs:
            raise PresentationModelError(f"{rp}: expected non-empty references on a blocked row")
        reasons = resolved.get("reasons")
        if not isinstance(reasons, list) or not reasons:
            raise PresentationModelError(f"{rp}: linked reasons are missing")
        row_group_ids: set[str] = set()
        for reference_index, reference in enumerate(refs):
            p = f"{rp}[{reference_index}]"
            _require_keys(reference, frozenset({"groupId", "reasonIndices", "scopes"}), frozenset(), p)
            group_id = reference["groupId"]
            group = by_id.get(group_id) if isinstance(group_id, str) else None
            if group is None or group_id in row_group_ids:
                raise PresentationModelError(f"{p}.groupId: unknown or duplicate group reference")
            row_group_ids.add(group_id)
            referenced_groups.add(group_id)
            indices = reference["reasonIndices"]
            if not isinstance(indices, list) or not indices:
                raise PresentationModelError(f"{p}.reasonIndices: expected a non-empty list")
            seen_indices: set[int] = set()
            for reason_index in indices:
                if not isinstance(reason_index, int) or isinstance(reason_index, bool) or reason_index < 0 or reason_index >= len(reasons) or reason_index in seen_indices:
                    raise PresentationModelError(f"{p}.reasonIndices: invalid reason index")
                reason = reasons[reason_index]
                if not isinstance(reason, Mapping) or reason.get("sentence") != group["question"]:
                    raise PresentationModelError(f"{p}.reasonIndices: linked reason differs from question")
                if "memberLabel" in reason:
                    raise PresentationModelError(f"{p}.reasonIndices: member reasons cannot link to a question group")
                if "saleLabel" in reason:
                    raise PresentationModelError(f"{p}.reasonIndices: sale names cannot link to a question group")
                if "statementPayerLabel" in reason:
                    raise PresentationModelError(f"{p}.reasonIndices: payer-labelled reasons cannot link to a question group")
                if "box7LossGroup" in reason:
                    raise PresentationModelError(
                        f"{p}.reasonIndices: grouped loss reasons cannot link to a question group"
                    )
                seen_indices.add(reason_index)
            scopes = reference["scopes"]
            if not isinstance(scopes, list) or not scopes:
                raise PresentationModelError(f"{p}.scopes: expected a non-empty list")
            seen_scopes: set[tuple[str, str, str, str]] = set()
            for scope_index, scope in enumerate(scopes):
                sp = f"{p}.scopes[{scope_index}]"
                if not isinstance(scope, Mapping):
                    raise PresentationModelError(f"{sp}: expected an object")
                kind = scope.get("kind")
                expected = {"kind", "id", "status"} if kind == "fact" else {"kind", "id", "version", "status"}
                optional = {"horizonId"} if kind == "family" else set()
                _require_keys(scope, frozenset(expected), frozenset(optional), sp)
                if not isinstance(scope["id"], str) or not scope["id"]:
                    raise PresentationModelError(f"{sp}.id: expected non-empty string")
                if kind == "family" and (not isinstance(scope["version"], str) or not scope["version"]):
                    raise PresentationModelError(f"{sp}.version: expected non-empty string")
                if "horizonId" in scope and (not isinstance(scope["horizonId"], str) or not scope["horizonId"]):
                    raise PresentationModelError(f"{sp}.horizonId: expected non-empty string")
                if kind not in {"family", "fact"} or scope["status"] not in {"current", "stale", "unanswered"}:
                    raise PresentationModelError(f"{sp}: invalid scope kind or status")
                if kind == "fact" and scope["id"] != group["answerTarget"]["factId"]:
                    raise PresentationModelError(f"{sp}.id: fact scope differs from answer target")
                scope_key = (str(kind), str(scope["id"]), str(scope.get("version", "")), str(scope.get("horizonId", "")))
                if scope_key in seen_scopes:
                    raise PresentationModelError(f"{sp}: duplicate scope")
                seen_scopes.add(scope_key)
    if referenced_groups != set(by_id):
        raise PresentationModelError("$.questionGroups: every group must be linked from a row")


def validate_presentation_model(model: Mapping[str, Any]) -> None:
    """Strict structural validation: unknown keys and invalid combinations reject."""
    if model.get("schema") == PRESENTATION_MODEL_VERSION:
        schema_name = str(model["schema"])
        if "explanationGraph" not in model or "sectionRoots" not in model or "dispositionNodes" not in model:
            raise PresentationModelError("missing shared explanation")
        try:
            validate_output_schema(schema_name, model)
            if schema_name == PRESENTATION_MODEL_VERSION:
                _validate_question_groups(model)
            graph = model["explanationGraph"]
            validate_graph(graph)
            pinned_parts = _f8949_pinned_parts(model, graph) if schema_name == PRESENTATION_MODEL_VERSION else None
            if graph["run_id"] != model["runId"]:
                raise ValueError("explanation run mismatch")
            roots = model["sectionRoots"]
            if not isinstance(roots, dict) or set(roots) != {section["id"] for section in model["sections"]}:
                raise ValueError("section roots do not match sections")
            for section in model["sections"]:
                item = roots[section["id"]]
                if section["resolved"]["disposition"] in _NUMERIC_DISPOSITIONS | _CATEGORICAL_DISPOSITIONS:
                    if set(item) != {"kind", "root"} or item["kind"] != "published" or not isinstance(item["root"], int) or isinstance(item["root"], bool) or not 0 <= item["root"] < len(graph["roots"]):
                        raise ValueError("invalid section root")
                    root = graph["roots"][item["root"]]
                    if root.get("authorization") != model.get("authorization"):
                        raise ValueError("section authorization mismatch")
                    target = root["target"]
                    node = graph["nodes"][target]
                    finding = section["resolved"]["act"]["finding"]
                    if section["resolved"]["act"].get("run_id") != model["runId"]:
                        raise ValueError("section run mismatch")
                    if node["kind"] != "derived" or any(node[key] != finding.get(source) for key, source in (("id", "id"), ("version", "version"), ("symbol", "symbol"), ("value", "value"))):
                        raise ValueError("section root finding mismatch")
                    pins = sorted(finding["pins"], key=lambda pin: (pin["role"], pin["id"]))
                    if [edge["pin"] for edge in node["edges"]] != pins:
                        raise ValueError("section root pins mismatch")
                    producers = [pin for pin in finding["pins"] if pin["role"] in {"computation", "applicability", "field-mapping", "cross-form-bridge"}]
                    if node["produced_by"] != (producers[-1] if producers else None):
                        raise ValueError("section producer mismatch")
                elif set(item) != {"kind", "root"} or item["kind"] != "disposition":
                    raise ValueError("invalid disposition root")
                else:
                    entry = model["dispositionNodes"][item["root"]]
                    records = entry["records"]
                    if not isinstance(records, list) or not records or not all(isinstance(row, dict) and row.get("disposition") == ("inapplicable" if section["resolved"]["disposition"] == "guard_inapplicable" else section["resolved"]["disposition"]) for row in records):
                        raise ValueError("section disposition mismatch")
                    if entry["symbol"] != section["field"]["binds_symbol"]:
                        raise ValueError("section disposition symbol mismatch")
            disposition_nodes = model["dispositionNodes"]
            if not isinstance(disposition_nodes, dict):
                raise ValueError("invalid disposition table")
            active: set[str] = set()
            done: set[str] = set()
            def check_disposition(key: str) -> None:
                if key in active:
                    raise ValueError("cyclic disposition explanation")
                if key in done:
                    return
                entry = disposition_nodes[key]
                if not isinstance(entry, dict) or not {"symbol", "records", "children"} <= set(entry) or set(entry) - {"symbol", "records", "children", "findingRoot"} or entry.get("symbol") != key or not isinstance(entry.get("children"), list) or not isinstance(entry["records"], list) or not all(isinstance(row, dict) for row in entry["records"]):
                    raise ValueError("invalid disposition node")
                if "findingRoot" in entry:
                    if entry["findingRoot"] not in graph["nodes"] or graph["nodes"][entry["findingRoot"]]["kind"] != "derived" or len(entry["records"]) != 1 or entry["records"][0].get("disposition") != "published" or entry["records"][0].get("finding_id") != graph["nodes"][entry["findingRoot"]]["id"]:
                        raise ValueError("invalid disposition predecessor")
                elif any(row.get("disposition") == "published" for row in entry["records"]):
                    raise ValueError("missing disposition predecessor")
                active.add(key)
                for child in entry["children"]:
                    check_disposition(child)
                active.remove(key)
                done.add(key)
            for key in disposition_nodes:
                check_disposition(key)
        except (AttributeError, InvalidOperation, KeyError, OSError, OverflowError, TypeError, ValueError) as exc:
            raise PresentationModelError("invalid shared explanation") from exc
        legacy = dict(model)
        legacy.pop("explanationGraph")
        legacy.pop("sectionRoots")
        legacy.pop("dispositionNodes")
        if schema_name == PRESENTATION_MODEL_VERSION:
            legacy.pop("questionGroups")
            legacy_sections = []
            for section in legacy["sections"]:
                row = dict(section)
                resolved = dict(row["resolved"])
                resolved.pop("questionRefs", None)
                row["resolved"] = resolved
                legacy_sections.append(row)
            legacy["sections"] = legacy_sections
        legacy["schema"] = LEGACY_PRESENTATION_MODEL_VERSION
        _validate_legacy_presentation_model(legacy, pinned_parts=pinned_parts)
        return
    _validate_legacy_presentation_model(model)


def _validate_legacy_presentation_model(
    model: Mapping[str, Any], *, pinned_parts: Sequence[Mapping[str, Any]] | None = None,
) -> None:
    _require_keys(
        model,
        frozenset({
            "schema", "runId", "pinLabels", "sections", "citationGroups", "attachments",
            "unsupportedSourceFindings",
        }),
        frozenset({"authorization", "provenanceGroups", "calculationView", "line21Explanation", "mortgageInterestExplanation", "mortgageBorrowingExplanation", "f1099kStatementExplanation"}),
        "$",
    )
    if "authorization" in model:
        _validate_authorization_provenance(model["authorization"], "$.authorization")
    if "calculationView" in model:
        _validate_calculation_view(model["calculationView"])
    for topic in BLOCK_TOPICS:
        if topic.block_key in model:
            topic.validate(model[topic.block_key])
    if model["schema"] != LEGACY_PRESENTATION_MODEL_VERSION:
        raise PresentationModelError(f"$.schema: expected {LEGACY_PRESENTATION_MODEL_VERSION!r}")
    if not isinstance(model["runId"], str) or not model["runId"]:
        raise PresentationModelError("$.runId: expected non-empty string")
    if not isinstance(model["pinLabels"], dict) or not all(
        isinstance(k, str) and isinstance(v, str) and v for k, v in model["pinLabels"].items()
    ):
        raise PresentationModelError("$.pinLabels: expected a string-to-non-empty-string mapping")

    if not isinstance(model["sections"], list):
        raise PresentationModelError("$.sections: expected a list")
    seen_section_ids: set[str] = set()
    for index, section in enumerate(model["sections"]):
        path = f"$.sections[{index}]"
        _require_keys(
            section,
            frozenset({"id", "field", "resolved", "citationSites"}),
            frozenset({"tieBreakerDecisions"}),
            path,
        )
        if "tieBreakerDecisions" in section:
            _validate_tie_breaker_decisions(section["tieBreakerDecisions"], f"{path}.tieBreakerDecisions")
        if not isinstance(section["id"], str) or not section["id"]:
            raise PresentationModelError(f"{path}.id: expected non-empty string")
        if section["id"] in seen_section_ids:
            raise PresentationModelError(f"{path}.id: duplicate section id {section['id']!r}")
        seen_section_ids.add(section["id"])
        if not isinstance(section["field"], dict) or section["field"].get("schema") not in FIELD_SCHEMAS:
            raise PresentationModelError(f"{path}.field: expected a form-field citizen")
        _validate_resolved(section["resolved"], f"{path}.resolved")
        if not isinstance(section["citationSites"], list):
            raise PresentationModelError(f"{path}.citationSites: expected a list")
        for site_index, site in enumerate(section["citationSites"]):
            _validate_citation_site(site, f"{path}.citationSites[{site_index}]")

    if not isinstance(model["citationGroups"], list):
        raise PresentationModelError("$.citationGroups: expected a list")
    seen_pinned_group = False
    for index, group in enumerate(model["citationGroups"]):
        path = f"$.citationGroups[{index}]"
        _require_keys(group, frozenset({"id", "title", "parts"}), frozenset(), path)
        if not isinstance(group["id"], str) or not group["id"]:
            raise PresentationModelError(f"{path}.id: expected non-empty string")
        if not isinstance(group["title"], str) or not group["title"]:
            raise PresentationModelError(f"{path}.title: expected non-empty string")
        if not isinstance(group["parts"], list) or not group["parts"]:
            raise PresentationModelError(f"{path}.parts: expected a non-empty list")
        optional_part_keys = {"adjustmentKind"}
        check_pinned = pinned_parts is not None and group["id"] == _F8949_ATTACHMENT_ID
        if check_pinned:
            assert pinned_parts is not None
            if seen_pinned_group or len(group["parts"]) != len(pinned_parts):
                raise PresentationModelError(f"{path}.parts: expected the complete pinned Form 8949 group")
            seen_pinned_group = True
            optional_part_keys.add("saleRows")
        for part_index, part in enumerate(group["parts"]):
            part_path = f"{path}.parts[{part_index}]"
            _require_keys(
                part,
                frozenset({"heading", "citationSites", "tieOutText"}),
                frozenset(optional_part_keys),
                part_path,
            )
            if not isinstance(part["heading"], str) or not part["heading"]:
                raise PresentationModelError(f"{part_path}.heading: expected non-empty string")
            if not isinstance(part["tieOutText"], str) or not part["tieOutText"]:
                raise PresentationModelError(f"{part_path}.tieOutText: expected non-empty string")
            if not isinstance(part["citationSites"], list):
                raise PresentationModelError(f"{part_path}.citationSites: expected a list")
            for site_index, site in enumerate(part["citationSites"]):
                _validate_citation_site(site, f"{part_path}.citationSites[{site_index}]")
            if check_pinned:
                assert pinned_parts is not None
                _validate_f8949_part(part, pinned_parts[part_index], part_path)

    if not isinstance(model["attachments"], list):
        raise PresentationModelError("$.attachments: expected a list")
    seen_attachment_ids: set[str] = set()
    for index, attachment in enumerate(model["attachments"]):
        path = f"$.attachments[{index}]"
        _require_keys(attachment, frozenset({"id", "title", "resolved"}), frozenset(), path)
        if not isinstance(attachment["id"], str) or not attachment["id"]:
            raise PresentationModelError(f"{path}.id: expected non-empty string")
        if attachment["id"] in seen_attachment_ids:
            raise PresentationModelError(f"{path}.id: duplicate attachment id {attachment['id']!r}")
        seen_attachment_ids.add(attachment["id"])
        if not isinstance(attachment["title"], str) or not attachment["title"]:
            raise PresentationModelError(f"{path}.title: expected non-empty string")
        _validate_attachment_resolved(attachment["resolved"], f"{path}.resolved")

    if "provenanceGroups" in model:
        groups = model["provenanceGroups"]
        if not isinstance(groups, list):
            raise PresentationModelError("$.provenanceGroups: expected a list")
        published_group_ids = {
            group["id"]
            for group in model.get("citationGroups") or []
            if isinstance(group, Mapping) and isinstance(group.get("id"), str)
        }
        parts_by_attachment: dict[str, list[dict[str, Any]]] = {}
        for citation_group in model.get("citationGroups") or []:
            if not isinstance(citation_group, Mapping):
                continue
            gid = citation_group.get("id")
            if isinstance(gid, str):
                parts_by_attachment[gid] = [
                    part for part in (citation_group.get("parts") or []) if isinstance(part, dict)
                ]
        required = frozenset({
            "id", "attachmentId", "adjustmentKind", "adjustmentLabel",
            "label", "citationSites", "tieOutText",
        })
        seen_ids: set[str] = set()
        kinds_by_part: dict[tuple[str, str], str] = {}
        expected_ids_by_part: dict[tuple[str, str], set[str]] = {}
        groups_by_part: dict[tuple[str, str], set[str]] = {}
        for index, group in enumerate(groups):
            path = f"$.provenanceGroups[{index}]"
            _require_keys(group, required, frozenset(), path)
            for key in (
                "id", "attachmentId", "adjustmentKind", "adjustmentLabel", "label", "tieOutText",
            ):
                if not isinstance(group[key], str) or not group[key]:
                    raise PresentationModelError(f"{path}.{key}: expected non-empty string")
            if group["id"] in seen_ids:
                raise PresentationModelError(f"{path}.id: duplicate provenance group id {group['id']!r}")
            seen_ids.add(group["id"])
            attachment_id = group["attachmentId"]
            if attachment_id not in published_group_ids:
                raise PresentationModelError(
                    f"{path}.attachmentId: {attachment_id!r} is not a published citation group"
                )
            part_key = (attachment_id, group["adjustmentLabel"])
            prior_kind = kinds_by_part.get(part_key)
            if prior_kind is not None and prior_kind != group["adjustmentKind"]:
                raise PresentationModelError(
                    f"{path}: adjustmentKind {group['adjustmentKind']!r} conflicts with the other groups for adjustmentLabel {group['adjustmentLabel']!r}"
                )
            kinds_by_part[part_key] = group["adjustmentKind"]
            matching_parts = [
                part for part in parts_by_attachment.get(attachment_id, [])
                if part.get("heading") == group["adjustmentLabel"]
            ]
            if len(matching_parts) != 1:
                raise PresentationModelError(
                    f"{path}.adjustmentLabel: {group['adjustmentLabel']!r} does not uniquely identify an adjustment part on {attachment_id!r}"
                )
            displayed_kind = matching_parts[0].get("adjustmentKind")
            if not isinstance(displayed_kind, str) or not displayed_kind:
                raise PresentationModelError(
                    f"{path}.adjustmentKind: displayed adjustment does not declare its producer kind"
                )
            if group["adjustmentKind"] != displayed_kind:
                raise PresentationModelError(
                    f"{path}.adjustmentKind: does not match the displayed adjustment kind"
                )
            sites = group["citationSites"]
            if not isinstance(sites, list) or not sites:
                raise PresentationModelError(f"{path}.citationSites: expected a non-empty list")
            site_ids: set[str] = set()
            for site_index, site in enumerate(sites):
                _validate_citation_site(site, f"{path}.citationSites[{site_index}]")
                site_id = site["siteId"]
                if site_id in site_ids:
                    raise PresentationModelError(f"{path}.citationSites: duplicate site id {site_id!r}")
                site_ids.add(site_id)
            if group["id"] in {site["pinId"] for site in sites}:
                raise PresentationModelError(f"{path}: grouping id must not be presented as a citation pin")
            groups_by_part.setdefault(part_key, set()).add(group["id"])

        # Each derived adjustment row is one and only one provenance group.
        # The row's citation sites are the structural join available in this
        # presentation-only model; this keeps cardinality checking generic
        # and avoids teaching the validator tax-specific fact identities.
        for attachment_id, parts in parts_by_attachment.items():
            for part in parts:
                label = part.get("heading")
                if not isinstance(label, str):
                    continue
                part_key = (attachment_id, label)
                expected = {
                    site["pinId"]
                    for site in part.get("citationSites", [])
                    if isinstance(site, Mapping)
                    and isinstance(site.get("pinId"), str)
                    and site["pinId"].startswith("finding:derived:")
                }
                if expected:
                    expected_ids_by_part[part_key] = expected
                    actual = groups_by_part.get(part_key, set())
                    if actual != expected:
                        raise PresentationModelError(
                            f"$.provenanceGroups: expected exactly one group for each contributing finding on {attachment_id!r}/{label!r}"
                        )
        for part_key in groups_by_part:
            if part_key not in expected_ids_by_part:
                raise PresentationModelError(
                    f"$.provenanceGroups: group has no contributing finding on {part_key[0]!r}/{part_key[1]!r}"
                )

    if not isinstance(model["unsupportedSourceFindings"], list):
        raise PresentationModelError("$.unsupportedSourceFindings: expected a list")
    for index, entry in enumerate(model["unsupportedSourceFindings"]):
        path = f"$.unsupportedSourceFindings[{index}]"
        _require_keys(
            entry,
            frozenset({"factTypeId", "factTypeTitle", "findingId", "factId", "value"}),
            frozenset(),
            path,
        )
        for key in ("factTypeId", "factTypeTitle", "findingId", "factId"):
            if not isinstance(entry[key], str) or not entry[key]:
                raise PresentationModelError(f"{path}.{key}: expected non-empty string")

    _check_no_unsafe_strings(model, "$")


__all__ = [
    "PRESENTATION_MODEL_VERSION",
    "PresentationModelError",
    "build_presentation_model",
    "validate_presentation_model",
]
