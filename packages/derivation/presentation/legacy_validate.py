"""Legacy flat presentation-model structural validator."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Sequence

from packages.derivation.presentation.shared import (
    FIELD_SCHEMAS,
    LEGACY_PRESENTATION_MODEL_VERSION,
    PresentationModelError,
    _require_keys,
)
from packages.derivation.presentation.topics import BLOCK_TOPICS
from packages.derivation.presentation.topics.f1099b import (
    _F8949_ATTACHMENT_ID,
    _validate_f8949_part,
)
from packages.derivation.presentation.validate_parts import (
    _check_no_unsafe_strings,
    _validate_attachment_resolved,
    _validate_authorization_provenance,
    _validate_calculation_view,
    _validate_citation_site,
    _validate_resolved,
    _validate_tie_breaker_decisions,
)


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
