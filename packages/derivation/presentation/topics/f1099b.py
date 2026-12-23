"""Form 1099-B / Form 8949 attachment-part pieces: sale rows, pinned parts, part validation."""

from __future__ import annotations

import json
from collections.abc import Mapping
from decimal import Decimal
from functools import cache
from typing import Any, Sequence

from packages.derivation.presentation.labels import _citation_site
from packages.derivation.presentation.shared import PresentationModelError
from packages.derivation.presentation.walk import _numeric_value


_F8949_ATTACHMENT_ID = "tax.us.2025.rule.attachment.f8949"
_F8949_ATTACHMENT_SYMBOL = "tax.us.2025.form8949.disposition"


def _f8949_sale_display(part_id: str, sale: Mapping[str, Any], description: str) -> dict[str, Any]:
    box = part_id.split("-")[1].upper()
    correction = Decimal(0)
    if part_id.endswith("-code-b-proceeds"):
        correction = Decimal(str(sale["basis"])) - Decimal(str(sale["corrected_basis"]))
    wash_field = (
        "box_1g_wash_sale_disallowed_amount"
        if part_id in {"box-a-proceeds", "box-d-proceeds"} else "wash_disallowed"
    )
    amounts = {key: Decimal(str(sale[key])) for key in ("proceeds", "basis", wash_field)}
    if not all(amount.is_finite() for amount in (*amounts.values(), correction)):
        raise ValueError("invalid Form 8949 sale amount")
    wash = amounts[wash_field]
    code = ("B" if correction else "") + ("W" if wash > 0 else "")
    return {
        "box": box, "description": description, "columnF": code,
        "columnD": format(amounts["proceeds"], "f"),
        "columnE": format(amounts["basis"], "f"),
        "columnG": format(correction + wash, "f") if code else None,
    }


def _f8949_sale_rows(
    part_id: str,
    sales: Mapping[str, Mapping[str, Any]],
    sites: Sequence[dict[str, Any]],
    pin_labels: Mapping[str, str],
) -> list[dict[str, Any]]:
    sites_by_pin = {site["pinId"]: site for site in sites}
    return [
        {
            "subject": subject, "citation": sites_by_pin[sale["id"]],
            **_f8949_sale_display(
                part_id, sale["value"], pin_labels.get(sale["id"], "Supporting record"),
            ),
        }
        for subject, sale in sales.items()
    ]


@cache
def _f8949_itemization_specs() -> tuple[Mapping[str, Any], ...]:
    # Core v119 adopts this immutable citizen. Its labels are the authority
    # for saved headings, including headings of parts with no citation sites.
    from packages.tax.loader import TAX_CONTENT_DIR

    attachment = json.loads((TAX_CONTENT_DIR / "attachment.f8949.v8.json").read_bytes())
    return tuple(attachment["itemizations"])


def _f8949_pinned_parts(
    model: Mapping[str, Any], graph: Mapping[str, Any],
) -> list[dict[str, Any]] | None:
    """Rebuild the complete ordered Form 8949 group from its pinned attachment."""
    from packages.derivation.runner import derived_finding_id

    published = any(
        entry["id"] == _F8949_ATTACHMENT_ID and entry["resolved"]["disposition"] == "published"
        for entry in model["attachments"]
    )
    has_group = any(group["id"] == _F8949_ATTACHMENT_ID for group in model["citationGroups"])
    if not (published or has_group):
        return None

    nodes = graph["nodes"]
    # The run's adoption pins identify a successor even when the attachment
    # root has been removed. No optional presentation row is the version gate.
    if not any(
        edge["pin"]["role"] == "adoption"
        for node in nodes.values() for edge in node["edges"]
    ):
        return None
    if not published or not has_group:
        raise ValueError("Form 8949 group disagrees with the published attachment status")
    root, = (
        root for root in graph["roots"] if root["role"] == "output"
        and nodes[root["target"]]["symbol"] == _F8949_ATTACHMENT_SYMBOL
    )
    attachment = nodes[root["target"]]
    pins = sorted(
        (edge["pin"] for edge in attachment["edges"]),
        key=lambda pin: (pin["role"], pin["id"], pin["version"]),
    )
    adoption, = (pin for pin in pins if pin["role"] == "adoption")
    publication = {"symbol": attachment["symbol"], "value": attachment["value"], "pins": pins}
    if "resolution" in attachment:
        publication["resolution"] = attachment["resolution"]
    if (
        root.get("authorization") != model.get("authorization")
        or derived_finding_id(publication) != attachment["id"]
    ):
        raise ValueError("invalid Form 8949 attachment publication")

    publications = {
        edge["pin"]["id"]: nodes[edge["target"]]
        for edge in attachment["edges"]
        if edge["pin"]["role"] == "input" and edge["pin"].get("origin") == "derived"
    }
    parts = []
    for spec, itemization in zip(_f8949_itemization_specs(), attachment["value"]["itemizations"], strict=True):
        part_id, heading = spec["part_id"], spec["label"]
        row_spec, = spec["row_sets"]
        row_set, = itemization["row_sets"]
        tie_out = itemization["tie_out"]
        if part_id != itemization["part_id"] or tie_out["line_symbol"] != spec["tie_out"]["line_symbol"]:
            raise ValueError("invalid Form 8949 itemization")
        subtotal = _numeric_value(tie_out["line_value"], symbol=tie_out["line_symbol"])
        sales = {}
        for row in row_set["rows"]:
            column = publications[row["finding_id"]]
            symbol, sep, subject = column["symbol"].partition("|")
            if (
                column["kind"] != "derived" or not sep or not subject or subject in sales
                or symbol != row_spec["rows"]["symbol"] or not subject.startswith(row_spec["rows"]["subject"]["id"] + "|")
                or column["value"] != row["value"]
            ):
                raise ValueError("invalid Form 8949 column publication")
            sale, = (
                nodes[edge["target"]] for edge in column["edges"]
                if edge["pin"]["role"] == "input" and edge["pin"].get("origin") == "assertion"
                and nodes[edge["target"]]["kind"] == "input"
            )
            sales[subject] = sale
        pins_by_sale = sorted({(sale["id"], sale["version"]) for sale in sales.values()})
        sites = [_citation_site(f"{part_id}-src-{index}", pin_id, version, heading)
                 for index, (pin_id, version) in enumerate(pins_by_sale)]
        part: dict[str, Any] = {
            "heading": heading, "tieOutText": f"Reported subtotal: {subtotal}", "citationSites": sites,
        }
        if part_id.endswith("-proceeds") and sales:
            part["saleRows"] = _f8949_sale_rows(part_id, sales, sites, model["pinLabels"])
        parts.append(part)
    return parts


def _validate_f8949_part(part: Mapping[str, Any], pinned: Mapping[str, Any], path: str) -> None:
    for key in ("heading", "tieOutText", "citationSites"):
        if part[key] != pinned[key]:
            raise PresentationModelError(f"{path}.{key}: disagrees with the pinned itemization")
    rows, expected = part.get("saleRows", []), pinned.get("saleRows", [])
    if part.keys() != pinned.keys() or not isinstance(rows, list) or len(rows) != len(expected):
        raise PresentationModelError(f"{path}.saleRows: expected complete coverage of the pinned itemization")
    for index, (row, pinned_row) in enumerate(zip(rows, expected, strict=True)):
        if row != pinned_row:
            raise PresentationModelError(f"{path}.saleRows[{index}]: disagrees with the pinned sale")
