"""Attachment resolution and derived attachment subject-source helpers."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from typing import Any, Sequence

from packages.derivation.presentation.citations import (
    _reader_label_for_finding,
    _recorded_derived_pin_identities,
    _validate_serialized_adjustment_correspondence,
)
from packages.derivation.presentation.labels import _citation_site, _finding_record_label
from packages.derivation.presentation.shared import PresentationModelError, _one_row
from packages.derivation.presentation.topics.f1099b import _f8949_sale_rows
from packages.derivation.presentation.walk import (
    _is_closure_finding,
    _numeric_value,
    _raw_leaves,
    _store_pin_label,
)
from packages.derivation.shapes import (
    has_adjustment_rows,
    has_conditional_parts,
    has_exclusive_adjustment_selection,
    is_attachment,
)
from packages.kernel.facts import Fact, facts_of
from packages.kernel.findings import FindingState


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

            if Decimal(str(value_itemization["not_counted"])) != 0:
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
