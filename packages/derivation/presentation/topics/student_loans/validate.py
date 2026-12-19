"""Validation of the line 21 explanation block."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from packages.derivation.presentation.shared import PresentationModelError, _require_keys
from packages.derivation.presentation.topics.student_loans.constants import (
    LINE21_EXPLANATION_VERSION,
    _SLI_COMBINED_RULE_ID,
    _SLI_DENIAL_PROPOSITION,
    _SLI_DENIED,
    _SLI_NOT_USED,
    _SLI_OLDER_SOURCE,
    _SLI_OLDER_VALUES,
    _SLI_SUPPORTED_VALUE,
    _SLI_SUPPORT_BOX_ASSUMPTION,
    _SLI_SUPPORT_RULE_ID,
    _SLI_USED_KINDS,
    _SLI_WITNESS_FACT_TYPES,
)


def _validate_said_item(item: Any, path: str) -> None:
    _require_keys(item, frozenset({"findingId", "factType", "response"}), frozenset({"proposition"}), path)
    for key in ("findingId", "factType", "response"):
        if not isinstance(item[key], str) or not item[key]:
            raise PresentationModelError(f"{path}.{key}: expected non-empty string")
    if item["factType"] in _SLI_WITNESS_FACT_TYPES:
        raise PresentationModelError(f"{path}: a form witness is not something the person said")
    if "proposition" in item and (not isinstance(item["proposition"], str) or not item["proposition"]):
        raise PresentationModelError(f"{path}.proposition: expected non-empty string")
    if item["factType"] == _SLI_DENIED and item.get("proposition") != _SLI_DENIAL_PROPOSITION:
        raise PresentationModelError(f"{path}: a denial must say this form does not include that borrowing")


def _validate_line21_account(row: Mapping[str, Any], path: str) -> None:
    if "account" not in row and "statementKeys" not in row:
        return
    keys = row.get("statementKeys")
    key_path = f"{path}.statementKeys"
    if not isinstance(keys, Mapping):
        raise PresentationModelError(f"{key_path}: expected lender, statement, and taxYear")
    _require_keys(keys, frozenset({"lender", "statement", "taxYear"}), frozenset(), key_path)
    for key in ("lender", "statement", "taxYear"):
        if not isinstance(keys[key], str) or not keys[key]:
            raise PresentationModelError(f"{key_path}.{key}: expected non-empty string")
    if "account" not in row:
        raise PresentationModelError(f"{path}: account requires statementKeys")
    account = row["account"]
    account_path = f"{path}.account"
    _require_keys(account, frozenset({"said", "used", "recordedNotUsed"}), frozenset(), account_path)
    said = account["said"]
    said_path = f"{account_path}.said"
    _require_keys(said, frozenset({"olderAnswer", "current", "history"}), frozenset(), said_path)
    older = said["olderAnswer"]
    older_path = f"{said_path}.olderAnswer"
    _require_keys(
        older, frozenset({"value", "findingId", "currency"}),
        frozenset({"sourceFactType", "sourceFindingId"}), older_path,
    )
    if older["value"] not in _SLI_OLDER_VALUES:
        raise PresentationModelError(f"{older_path}.value: expected a declared older-answer value")
    if older["currency"] not in ("current", "history", "absent"):
        raise PresentationModelError(f"{older_path}.currency: expected current, history, or absent")
    if not isinstance(older["findingId"], str) or not older["findingId"]:
        raise PresentationModelError(f"{older_path}.findingId: expected non-empty string")
    if older["currency"] == "absent":
        if "sourceFindingId" in older or "sourceFactType" in older:
            raise PresentationModelError(f"{older_path}: an absent older answer has no source finding")
    else:
        if older.get("sourceFactType") != _SLI_OLDER_SOURCE:
            raise PresentationModelError(f"{older_path}.sourceFactType: expected the older-answer source fact")
        if not isinstance(older.get("sourceFindingId"), str) or not older["sourceFindingId"]:
            raise PresentationModelError(f"{older_path}.sourceFindingId: expected non-empty string")
        if older["sourceFindingId"] == older["findingId"]:
            raise PresentationModelError(f"{older_path}: the publication is not distinct from its source finding")
    for key in ("current", "history"):
        items = said[key]
        if not isinstance(items, list):
            raise PresentationModelError(f"{said_path}.{key}: expected a list")
        for index, item in enumerate(items):
            _validate_said_item(item, f"{said_path}.{key}[{index}]")
    used = account["used"]
    used_path = f"{account_path}.used"
    _require_keys(used, frozenset({"kind", "combined", "combinedFindingId"}), frozenset(), used_path)
    if used["kind"] not in _SLI_USED_KINDS:
        raise PresentationModelError(f"{used_path}.kind: expected a declared kind")
    if not isinstance(used["combined"], str) or not used["combined"]:
        raise PresentationModelError(f"{used_path}.combined: expected non-empty string")
    if not isinstance(used["combinedFindingId"], str) or not used["combinedFindingId"]:
        raise PresentationModelError(f"{used_path}.combinedFindingId: expected non-empty string")
    recorded = account["recordedNotUsed"]
    recorded_path = f"{account_path}.recordedNotUsed"
    if not isinstance(recorded, list):
        raise PresentationModelError(f"{recorded_path}: expected a list")
    for index, item in enumerate(recorded):
        item_path = f"{recorded_path}[{index}]"
        _require_keys(item, frozenset({"findingId", "text"}), frozenset(), item_path)
        if not isinstance(item["findingId"], str) or not item["findingId"]:
            raise PresentationModelError(f"{item_path}.findingId: expected non-empty string")
        text = item["text"]
        if (
            not isinstance(text, str) or not text.startswith(_SLI_NOT_USED)
            or "replaced" in text or "tax.us." in text
        ):
            raise PresentationModelError(f"{item_path}.text: expected a plain Recorded, not used sentence")
    kind = used["kind"]
    basis = row.get("basis")
    if kind == "nothing":
        if "basis" in row:
            raise PresentationModelError(f"{path}: a blocked form shows no favorable basis")
        if row.get("support") == _SLI_SUPPORTED_VALUE and not recorded:
            raise PresentationModelError(
                f"{path}: plain-case detail on a blocked form was not marked recorded, not used",
            )
    elif kind == "plain-case":
        if not isinstance(basis, Mapping) or basis.get("ruleId") != _SLI_SUPPORT_RULE_ID or "standsInFor" in basis:
            raise PresentationModelError(f"{path}: a plain-case row must show the support rule's basis")
    elif kind in ("older-yes-cover", "older-method"):
        if not isinstance(basis, Mapping) or basis.get("ruleId") != _SLI_COMBINED_RULE_ID:
            raise PresentationModelError(f"{path}: a cover row must show the combined rule's basis")
        stands = basis.get("standsInFor")
        if not isinstance(stands, list) or not stands or not all(isinstance(item, str) and item for item in stands):
            raise PresentationModelError(f"{path}.basis.standsInFor: expected a non-empty list of sentences")
        assumed = basis.get("assumed") or []
        if any(isinstance(sentence, str) and _SLI_SUPPORT_BOX_ASSUMPTION in sentence for sentence in assumed):
            raise PresentationModelError(f"{path}: cover basis reuses the support rule's box 1 assumption")
        if kind == "older-method":
            method = any("is the method" in sentence for sentence in stands)
            stand_in = any("stands in for" in sentence for sentence in stands)
            if stand_in or not method:
                raise PresentationModelError(f"{path}: the older yes is the method, not a stand-in")
        elif not all("stands in for" in sentence for sentence in stands):
            raise PresentationModelError(f"{path}: a cover must say what the older yes stands in for")
    if older["value"] == "yes" and kind in ("plain-case", "nothing"):
        if not any(item["findingId"] == older["findingId"] for item in recorded):
            raise PresentationModelError(f"{path}: the older yes was not marked recorded, not used")


def _validate_line21_explanation(value: Any) -> None:
    path = "$.line21Explanation"
    _require_keys(
        value, frozenset({"schema", "runId", "workspaceRevision", "rows"}), frozenset({"working"}), path,
    )
    if value["schema"] != LINE21_EXPLANATION_VERSION:
        raise PresentationModelError(f"{path}.schema: expected {LINE21_EXPLANATION_VERSION!r}")
    if not isinstance(value["runId"], str) or not value["runId"]:
        raise PresentationModelError(f"{path}.runId: expected non-empty string")
    if isinstance(value["workspaceRevision"], bool) or not isinstance(value["workspaceRevision"], int):
        raise PresentationModelError(f"{path}.workspaceRevision: expected an integer")
    rows = value["rows"]
    if not isinstance(rows, list) or not rows:
        raise PresentationModelError(f"{path}.rows: expected a non-empty list")
    for index, row in enumerate(rows):
        rp = f"{path}.rows[{index}]"
        _require_keys(
            row, frozenset({"statementLabel", "loans", "status"}),
            frozenset({"amount", "support", "standing", "basis", "statementKeys", "account"}), rp,
        )
        label = row["statementLabel"]
        if not isinstance(label, dict) or not all(isinstance(v, str) and v for v in label.values()) \
                or set(label) - {"lender", "statement", "taxYear"}:
            raise PresentationModelError(f"{rp}.statementLabel: expected lender/statement/taxYear strings")
        if not isinstance(row["loans"], list) or not all(isinstance(v, str) and v for v in row["loans"]):
            raise PresentationModelError(f"{rp}.loans: expected a list of non-empty strings")
        status = row["status"]
        if not isinstance(status, dict) or status.get("kind") not in ("no-reason", "named-by-reason"):
            raise PresentationModelError(f"{rp}.status: expected a recognized status")
        if status["kind"] == "no-reason":
            _require_keys(status, frozenset({"kind"}), frozenset(), f"{rp}.status")
        else:
            _require_keys(status, frozenset({"kind", "reasonIndices"}), frozenset(), f"{rp}.status")
            indices = status["reasonIndices"]
            if not isinstance(indices, list) or not indices or not all(
                isinstance(i, int) and not isinstance(i, bool) and i >= 0 for i in indices
            ):
                raise PresentationModelError(f"{rp}.status.reasonIndices: expected a non-empty list of indices")
        if "amount" in row and (not isinstance(row["amount"], (int, float)) or isinstance(row["amount"], bool)):
            raise PresentationModelError(f"{rp}.amount: expected a number")
        for key in ("support", "standing"):
            if key in row and (not isinstance(row[key], str) or not row[key]):
                raise PresentationModelError(f"{rp}.{key}: expected non-empty string")
        if "basis" in row:
            basis = row["basis"]
            bp = f"{rp}.basis"
            _require_keys(
                basis, frozenset({"ruleId", "ruleVersion", "assumed", "leftWithPerson", "answers"}),
                frozenset({"standsInFor"}), bp,
            )
            if "standsInFor" in basis:
                stands = basis["standsInFor"]
                if not isinstance(stands, list) or not stands or not all(
                    isinstance(item, str) and item for item in stands
                ):
                    raise PresentationModelError(f"{bp}.standsInFor: expected a non-empty list of sentences")
            for key in ("ruleId", "ruleVersion"):
                if not isinstance(basis[key], str) or not basis[key]:
                    raise PresentationModelError(f"{bp}.{key}: expected non-empty string")
            for key in ("assumed", "leftWithPerson"):
                if not isinstance(basis[key], list) or not all(isinstance(v, str) and v for v in basis[key]):
                    raise PresentationModelError(f"{bp}.{key}: expected a list of non-empty strings")
            answers = basis["answers"]
            if not isinstance(answers, list):
                raise PresentationModelError(f"{bp}.answers: expected a list")
            for ai, answer in enumerate(answers):
                ap = f"{bp}.answers[{ai}]"
                _require_keys(answer, frozenset({"findingId", "factType", "response"}), frozenset({"proposition"}), ap)
                for key in ("findingId", "factType", "response"):
                    if not isinstance(answer[key], str) or not answer[key]:
                        raise PresentationModelError(f"{ap}.{key}: expected non-empty string")
                if "proposition" in answer and (not isinstance(answer["proposition"], str) or not answer["proposition"]):
                    raise PresentationModelError(f"{ap}.proposition: expected non-empty string")
        _validate_line21_account(row, rp)
    if "working" in value:
        working = value["working"]
        wp = f"{path}.working"
        _require_keys(working, frozenset({"lineOneSubtotal", "parameters", "value"}), frozenset({"totalIncome"}), wp)
        if not isinstance(working["lineOneSubtotal"], (int, float)) or isinstance(working["lineOneSubtotal"], bool):
            raise PresentationModelError(f"{wp}.lineOneSubtotal: expected a number")
        if "totalIncome" in working and (
            not isinstance(working["totalIncome"], (int, float)) or isinstance(working["totalIncome"], bool)
        ):
            raise PresentationModelError(f"{wp}.totalIncome: expected a number")
        if not isinstance(working["value"], (int, float)) or isinstance(working["value"], bool):
            raise PresentationModelError(f"{wp}.value: expected a number")
        parameters = working["parameters"]
        if not isinstance(parameters, list):
            raise PresentationModelError(f"{wp}.parameters: expected a list")
        for pi, parameter in enumerate(parameters):
            pp = f"{wp}.parameters[{pi}]"
            _require_keys(parameter, frozenset({"id", "version", "value"}), frozenset({"label", "title"}), pp)
            for key in ("id", "version"):
                if not isinstance(parameter[key], str) or not parameter[key]:
                    raise PresentationModelError(f"{pp}.{key}: expected non-empty string")
            if not isinstance(parameter["value"], (str, int, float)) or isinstance(parameter["value"], bool):
                raise PresentationModelError(f"{pp}.value: expected a string or number")
            for key in ("label", "title"):
                if key in parameter and (not isinstance(parameter[key], str) or not parameter[key]):
                    raise PresentationModelError(f"{pp}.{key}: expected a non-empty string")
