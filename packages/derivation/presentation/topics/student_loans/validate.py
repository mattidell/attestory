"""Validation of the line 21 explanation block."""

from __future__ import annotations

from typing import Any

from packages.derivation.presentation.shared import PresentationModelError, _require_keys
from packages.derivation.presentation.topics.student_loans.constants import (
    LINE21_EXPLANATION_VERSION,
    _SLI_INCLUSION_STATES,
    _SLI_QUALIFIED_BY,
)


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
            row, frozenset({"statementKeys", "statementLabel", "loans", "status", "answers"}),
            frozenset({"amount", "qualifiedAmount", "qualifiedBy", "takenAsGiven", "leftWithPerson"}), rp,
        )
        keys = row["statementKeys"]
        _require_keys(keys, frozenset({"lender", "statement", "taxYear"}), frozenset(), f"{rp}.statementKeys")
        if not all(isinstance(v, str) and v for v in keys.values()):
            raise PresentationModelError(f"{rp}.statementKeys: expected non-empty strings")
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
        if "qualifiedAmount" in row and (
            not isinstance(row["qualifiedAmount"], (int, float)) or isinstance(row["qualifiedAmount"], bool)
        ):
            raise PresentationModelError(f"{rp}.qualifiedAmount: expected a number")
        answers = row["answers"]
        if not isinstance(answers, list):
            raise PresentationModelError(f"{rp}.answers: expected a list")
        for ai, answer in enumerate(answers):
            ap = f"{rp}.answers[{ai}]"
            texts = ("findingId", "factType", "response", "proposition", "loan", "inclusion")
            _require_keys(answer, frozenset(texts), frozenset(), ap)
            if not all(isinstance(answer[key], str) and answer[key] for key in texts):
                raise PresentationModelError(f"{ap}: expected non-empty strings")
            if answer["inclusion"] not in _SLI_INCLUSION_STATES:
                raise PresentationModelError(f"{ap}.inclusion: expected a declared state")
        qualified_by = row.get("qualifiedBy")
        if "qualifiedBy" in row:
            if qualified_by not in _SLI_QUALIFIED_BY:
                raise PresentationModelError(f"{rp}.qualifiedBy: expected a declared route")
            if status["kind"] != "no-reason":
                raise PresentationModelError(f"{rp}: a form named by a reason shows no favorable route")
        for key in ("takenAsGiven", "leftWithPerson"):
            if (key in row) != (qualified_by == "loan-record"):
                raise PresentationModelError(f"{rp}.{key}: only the loan record route states it")
            if key in row and (not isinstance(row[key], list) or not row[key]
                               or not all(isinstance(v, str) and v for v in row[key])):
                raise PresentationModelError(f"{rp}.{key}: expected a non-empty list of sentences")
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
