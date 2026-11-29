"""Fast regressions for the sale-only attachment and the sale-field question link.

ADR 0092 Decision 3: an attachment-rule.v13 column itemizes either derived or
asserted rows, never both, and a derived row set names its subtotal's exact
publisher, subject and closure. Decision 4: a question about a sale's amount
or Form 1099-B box 1g flag resolves to exactly one field of exactly one sale.
"""

from __future__ import annotations

from copy import deepcopy
from functools import cache
import json
from pathlib import Path
from typing import Any

import pytest

from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import validate_package
from packages.kernel.facts import fact_id_for
from packages.tax.sale_recording import BOX_1G_FLAG, SaleFieldTarget, sale_field_target
from tools.package_successor import load_corpus

REPO = Path(__file__).resolve().parents[1]
CONTENT = REPO / "packages/content/tax/2025"
P = "tax.us.2025."
F8949 = P + "rule.attachment.f8949"
Json = dict[str, Any]
# Validating the whole v110 package takes several seconds per call.
VALIDATES_PACKAGE = pytest.mark.live


@cache
def _surface() -> tuple[Json, dict[tuple[str, str], Json], DerivationSchemas]:
    corpus, _ = load_corpus(CONTENT)
    package = json.loads((CONTENT / "package.core-calculations.v110.json").read_bytes())
    return package, corpus, DerivationSchemas()


def codes(mutate: Any) -> set[str]:
    package, corpus, schemas = _surface()
    pin = next(pin for pin in package["members"] if pin["id"] == F8949)
    attachment = deepcopy(corpus[(F8949, pin["version"])])
    mutate(attachment)
    outcome = validate_package(package, {**corpus, (F8949, pin["version"]): attachment}, schemas)
    return {issue.code for issue in outcome.issues if issue.member_id == F8949}


def part(attachment: Json, part_id: str) -> Json:
    return next(item for item in attachment["itemizations"] if item["part_id"] == part_id)


@VALIDATES_PACKAGE
def test_v110_attachment_is_admitted() -> None:
    assert codes(lambda attachment: None) == set()


@VALIDATES_PACKAGE
def test_a_column_cannot_admit_derived_and_asserted_rows() -> None:
    def both(attachment: Json) -> None:
        asserted = deepcopy(part(attachment, "box-c-proceeds"))
        asserted["part_id"] += "-asserted"
        family = {"id": P + "f8949.no1099b-st-proceeds", "version": "v1"}
        asserted["authority"]["source_family"] = family
        asserted["row_sets"][0]["rows"] = {
            "op": "collect_members", "source_family": family,
            "member_fact_type": {"id": P + "f8949.no1099b-st-txn.proceeds", "version": "v1"},
        }
        attachment["itemizations"].append(asserted)

    assert "ATTACHMENT_ROW_SOURCE_CONFLICT" in codes(both)


@VALIDATES_PACKAGE
@pytest.mark.parametrize("mutation", ["publisher-version", "publisher-id", "subject", "family"])
def test_a_derived_row_set_must_share_its_subtotal_authority(mutation: str) -> None:
    def mismatch(attachment: Json) -> None:
        rows = part(attachment, "box-c-proceeds")["row_sets"][0]["rows"]
        if mutation == "publisher-version":
            rows["publisher"]["version"] = "v2"
        elif mutation == "publisher-id":
            rows["publisher"]["id"] = P + "rule.f8949.no1099b-st-txn.derived-basis"
        elif mutation == "subject":
            rows["subject"]["id"] = P + "f8949.no1099b-lt-txn"
        else:
            rows["source_family"] = {"id": P + "f8949.no1099b-lt", "version": "v1"}

    assert "ATTACHMENT_DERIVED_ROW_AUTHORITY_MISMATCH" in codes(mismatch)


SALE = P + "f8949.no1099b-st-txn"
KEYS = (("broker", "demo.link.broker"), ("statement", "demo.link.statement"),
        ("transaction", "demo.link.transaction"), ("tax-year", "2025"))


def group(fact_type: str = SALE, producer: str = P + "input-question.f8949-no1099b-st-sale-amount",
          fact_id: str | None = None) -> Json:
    return {
        "answerTarget": {
            "factTypeId": fact_type, "factTypeVersion": "v1",
            "identityKeys": [{"name": name, "value": value} for name, value in KEYS],
            "factId": fact_id or fact_id_for(fact_type, KEYS),
        },
        "producers": [{"id": producer, "schema": "input-question.v1", "version": "v1"}],
    }


def test_amount_question_links_to_the_sale_field() -> None:
    assert sale_field_target(group()) == SaleFieldTarget(fact_id_for(SALE, KEYS), "wash_disallowed")
    covered_w = P + "f1099b.covered-w-st-txn"
    assert sale_field_target(group(covered_w, P + "input-question.f1099b-covered-w-st-sale-amount")).field == (
        "box_1g_wash_sale_disallowed_amount")
    assert sale_field_target(group(covered_w, P + "input-question.f1099b-covered-w-st-box-1g-flag")).field == (
        BOX_1G_FLAG)


@pytest.mark.parametrize(("question", "message"), [
    (lambda: group(SALE + ".proceeds"), "does not target a sale amount"),
    (lambda: group(P + "f1099b.covered-st-txn"), "does not target a sale amount"),
    (lambda: group(producer=P + "input-question.f1099b-noncovered-st-sale-amount"), "does not authorize"),
    (lambda: group(fact_id=fact_id_for(SALE, KEYS[:3] + (("tax-year", "2024"),))), "does not match"),
    (lambda: {**group(), "producers": group()["producers"] * 2}, "one sale field producer"),
])
def test_amount_question_link_refuses_another_target(question: Any, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        sale_field_target(question())
