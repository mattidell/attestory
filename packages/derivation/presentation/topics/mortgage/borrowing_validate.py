"""Validation of the mortgage borrowing explanation block."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

from packages.derivation.presentation.shared import PresentationModelError, _require_keys
from packages.derivation.presentation.topics.mortgage.constants import (
    _MORTGAGE_BORROWING_EXPLANATION_COMPARISON_VERSIONS,
    _MORTGAGE_BORROWING_EXPLANATION_LEGACY_VERSIONS,
    _MORTGAGE_BORROWING_EXPLANATION_VERSION,
    _MORTGAGE_BOX1_FACT_TYPE,
    _MORTGAGE_BOX_FACT_TYPES,
    _MORTGAGE_LOCAL_FACT_TYPES,
    _MORTGAGE_REPORT_LINK_TYPES,
)


def _validate_mortgage_borrowing_explanation(value: Any) -> None:
    path = "$.mortgageBorrowingExplanation"
    schema_version = value.get("schema") if isinstance(value, Mapping) else None
    legacy = schema_version == "mortgage-borrowing-explanation.v1"
    comparison_version = schema_version in _MORTGAGE_BORROWING_EXPLANATION_COMPARISON_VERSIONS
    required = {"schema", "runId", "workspaceRevision", "reports", "orphanRelationships", "line8aDispositions", "line8aFindings", "groups"}
    if not legacy:
        required.add("calculationChain")
    _require_keys(value, frozenset(required), frozenset(), path)
    if value["schema"] not in (_MORTGAGE_BORROWING_EXPLANATION_COMPARISON_VERSIONS
                                | _MORTGAGE_BORROWING_EXPLANATION_LEGACY_VERSIONS) or not isinstance(value["runId"], str) or not value["runId"]:
        raise PresentationModelError(f"{path}: unsupported schema or missing run id")
    if value["workspaceRevision"] is not None and (not isinstance(value["workspaceRevision"], int) or value["workspaceRevision"] < 0):
        raise PresentationModelError(f"{path}.workspaceRevision: expected non-negative integer or null")
    groups = value["groups"]
    if not isinstance(groups, list):
        raise PresentationModelError(f"{path}.groups: expected list")
    reports = value["reports"]
    if not isinstance(reports, list):
        raise PresentationModelError(f"{path}.reports: expected list")
    report_keys: set[tuple[str, str, str]] = set()
    for index, report in enumerate(reports):
        rp = f"{path}.reports[{index}]"
        report_keys_required = {"payer", "statement", "taxYear", "reportedInterest", "reasonChain", "localAnswers", "relationships", "effectiveAnswers"}
        if not legacy:
            report_keys_required |= {"statementLabel", "boxObservations"}
        if comparison_version:
            report_keys_required.add("paymentComparisons")
        _require_keys(report, frozenset(report_keys_required),
                      frozenset() if legacy else frozenset({"answerConflicts"} | ({"paymentComparisons"} if not comparison_version else set())), rp)
        key = tuple(report.get(field) for field in ("payer", "statement", "taxYear"))
        if not all(isinstance(item, str) and item for item in key) or key in report_keys:
            raise PresentationModelError(f"{rp}: malformed or duplicate current report identity")
        report_keys.add(key)
        source = report["reportedInterest"]
        _require_keys(source, frozenset({"findingId", "value"}), frozenset(), f"{rp}.reportedInterest")
        if (not isinstance(source["findingId"], str) or not source["findingId"]
                or not isinstance(source["value"], (int, float)) or isinstance(source["value"], bool)
                or not math.isfinite(float(source["value"])) or source["value"] < 0):
            raise PresentationModelError(f"{rp}.reportedInterest: malformed Box 1 source")
        if not legacy and (
            not isinstance(report["statementLabel"], dict)
            or any(key not in {"lender", "statement", "taxYear"} or not isinstance(label, str) or not label
                   for key, label in report["statementLabel"].items())
            or report["statementLabel"].get("taxYear") not in (None, report["taxYear"])
            or not isinstance(report["boxObservations"], list)
        ):
            raise PresentationModelError(f"{rp}: malformed report label or Box 2/3 observations")
        for bindex, observation in enumerate(report.get("boxObservations", [])):
            bp = f"{rp}.boxObservations[{bindex}]"
            _require_keys(observation, frozenset({"findingId", "factType", "value"}), frozenset(), bp)
            if observation["factType"] not in (_MORTGAGE_BOX_FACT_TYPES - {_MORTGAGE_BOX1_FACT_TYPE}) or not isinstance(observation["findingId"], str) or not observation["findingId"]:
                raise PresentationModelError(f"{bp}: malformed Box 2/3 source observation")
            if observation["factType"] == "tax.us.2025.f1098.box2-outstanding-principal":
                if (not isinstance(observation["value"], (int, float)) or isinstance(observation["value"], bool)
                        or not math.isfinite(float(observation["value"])) or observation["value"] < 0):
                    raise PresentationModelError(f"{bp}: Box 2 must be the finite observed numeric value")
            elif not isinstance(observation["value"], str) or not observation["value"]:
                raise PresentationModelError(f"{bp}: Box 3 must be the observed date string")
        reason = report["reasonChain"]
        if reason is not None:
            _require_keys(reason, frozenset({"findingId", "value", "pins"}), frozenset(), f"{rp}.reasonChain")
            if not isinstance(reason["findingId"], str) or not reason["findingId"] or not isinstance(reason["value"], str) or not isinstance(reason["pins"], list):
                raise PresentationModelError(f"{rp}.reasonChain: malformed actual reason finding")
        for list_key in ("localAnswers", "relationships", "effectiveAnswers"):
            if not isinstance(report[list_key], list):
                raise PresentationModelError(f"{rp}.{list_key}: expected list")
        for aindex, answer in enumerate(report["localAnswers"]):
            ap = f"{rp}.localAnswers[{aindex}]"
            answer_keys = {"findingId", "factType", "value"}
            optional_answer_keys: set[str] = set()
            if not legacy:
                answer_keys.add("title")
                optional_answer_keys.add("valueLabel")
            _require_keys(answer, frozenset(answer_keys), frozenset(optional_answer_keys), ap)
            if answer["factType"] not in _MORTGAGE_LOCAL_FACT_TYPES or not isinstance(answer["findingId"], str):
                raise PresentationModelError(f"{ap}: malformed statement-local answer")
            if not legacy and (not isinstance(answer["title"], str) or not answer["title"] or (answer.get("valueLabel") is not None and not isinstance(answer["valueLabel"], str))):
                raise PresentationModelError(f"{ap}: malformed statement-local wording")
        for aindex, answer in enumerate(report["effectiveAnswers"]):
            ap = f"{rp}.effectiveAnswers[{aindex}]"
            answer_keys = {"borrowing", "findingId", "factType", "value", "pins"}
            optional_answer_keys = set()
            if not legacy:
                answer_keys.add("title")
                answer_keys.add("consumption")
                optional_answer_keys.add("valueLabel")
            _require_keys(answer, frozenset(answer_keys), frozenset(optional_answer_keys), ap)
            if not isinstance(answer["borrowing"], str) or not answer["borrowing"] or not isinstance(answer["pins"], list):
                raise PresentationModelError(f"{ap}: malformed effective answer provenance")
            if not legacy and (not isinstance(answer["title"], str) or not answer["title"]
                               or answer["consumption"] not in {"consumed", "available-not-consumed"}
                               or (answer.get("valueLabel") is not None and not isinstance(answer["valueLabel"], str))):
                raise PresentationModelError(f"{ap}: malformed effective answer wording")
        if not legacy and "answerConflicts" in report and not isinstance(report["answerConflicts"], list):
            raise PresentationModelError(f"{rp}.answerConflicts: expected list")
        for cindex, conflict in enumerate(report.get("answerConflicts", [])):
            cp = f"{rp}.answerConflicts[{cindex}]"
            _require_keys(
                conflict,
                frozenset({"question", "local", "shared", "correctionGuidance"}),
                frozenset({"borrowing", "borrowingLabel"}),
                cp,
            )
            if any(key in conflict and (not isinstance(conflict[key], str) or not conflict[key])
                   for key in ("borrowing", "borrowingLabel")):
                raise PresentationModelError(f"{cp}: malformed borrowing attribution")
            for side in ("local", "shared"):
                answer = conflict[side]
                _require_keys(answer, frozenset({"scope", "findingId", "factType", "value"}),
                              frozenset({"valueLabel"}), f"{cp}.{side}")
                if any(not isinstance(answer[key], str) or not answer[key]
                       for key in ("scope", "findingId", "factType")):
                    raise PresentationModelError(f"{cp}.{side}: malformed scoped answer")
            if any(not isinstance(conflict[key], str) or not conflict[key]
                   for key in ("question", "correctionGuidance")):
                raise PresentationModelError(f"{cp}: malformed question or correction guidance")
        if comparison_version:
            if not isinstance(report["paymentComparisons"], list):
                raise PresentationModelError(f"{rp}.paymentComparisons: expected list")
            for pindex, comparison in enumerate(report["paymentComparisons"]):
                cp = f"{rp}.paymentComparisons[{pindex}]"
                comparison_keys = {"findingId", "value", "title", "peer", "applicability",
                                   "supportFindingIds", "explanation"}
                if schema_version == _MORTGAGE_BORROWING_EXPLANATION_VERSION:
                    comparison_keys.add("peerIdentityStatus")
                _require_keys(comparison, frozenset(comparison_keys), frozenset({"valueLabel"}), cp)
                peer_ok = (
                    isinstance(comparison["peer"], Mapping)
                    and all(isinstance(comparison["peer"].get(key), str) and comparison["peer"].get(key)
                            for key in ("payer", "statement", "tax-year"))
                )
                peer_missing_ok = (
                    schema_version == _MORTGAGE_BORROWING_EXPLANATION_VERSION
                    and comparison.get("peerIdentityStatus") == "unavailable"
                    and comparison["peer"] is None
                    and comparison["applicability"] == "unresolved-applicability"
                )
                if schema_version == _MORTGAGE_BORROWING_EXPLANATION_VERSION:
                    peer_ok = peer_ok and comparison.get("peerIdentityStatus") == "present"
                if (not isinstance(comparison["findingId"], str) or not comparison["findingId"]
                        or comparison["value"] not in {"different-payments", "copy-or-correction", "cannot-tell", "withdrawn"}
                        or not isinstance(comparison["title"], str) or not comparison["title"]
                        or not (peer_ok or peer_missing_ok)
                        or comparison["applicability"] not in {"current", "unresolved-applicability"}
                        or not isinstance(comparison["supportFindingIds"], list)
                        or not all(isinstance(item, str) and item for item in comparison["supportFindingIds"])
                        or not isinstance(comparison["explanation"], str) or not comparison["explanation"]
                        or (comparison.get("valueLabel") is not None and not isinstance(comparison["valueLabel"], str))):
                    raise PresentationModelError(f"{cp}: malformed saved payment comparison")
        for lindex, relationship in enumerate(report["relationships"]):
            lp = f"{rp}.relationships[{lindex}]"
            _require_keys(relationship, frozenset({"borrowing", "findingId", "factType", "response", "disposition"}), frozenset(), lp)
            if relationship["factType"] not in _MORTGAGE_REPORT_LINK_TYPES or relationship["disposition"] != _MORTGAGE_REPORT_LINK_TYPES[relationship["factType"]]:
                raise PresentationModelError(f"{lp}: unknown current relationship outcome")
    orphans = value["orphanRelationships"]
    if not isinstance(orphans, list):
        raise PresentationModelError(f"{path}.orphanRelationships: expected list")
    orphan_identities: set[tuple[str, str, str, str, str]] = set()
    for index, orphan in enumerate(orphans):
        op = f"{path}.orphanRelationships[{index}]"
        _require_keys(orphan, frozenset({"borrowing", "findingId", "factType", "response", "disposition", "payer", "statement", "taxYear"}), frozenset(), op)
        if tuple(orphan[key] for key in ("payer", "statement", "taxYear")) in report_keys:
            raise PresentationModelError(f"{op}: orphan relationship has a current exact report")
        orphan_key = tuple(orphan[key] for key in ("borrowing", "payer", "statement", "taxYear", "findingId"))
        if orphan_key in orphan_identities:
            raise PresentationModelError(f"{op}: duplicate orphan relationship")
        orphan_identities.add(orphan_key)
    amounts = value["line8aDispositions"]
    if not isinstance(amounts, list) or ((reports or orphans) and len(amounts) != 1):
        raise PresentationModelError(f"{path}.line8aDispositions: expected exactly one adopted line-8a disposition")
    for index, amount in enumerate(amounts):
        ap = f"{path}.line8aDispositions[{index}]"
        if (not isinstance(amount, Mapping) or amount.get("artifact_id") != "tax.us.2025.rule.f1098-line8a"
                or amount.get("disposition") not in {"published", "blocked", "inapplicable"}):
            raise PresentationModelError(f"{ap}: not the exact adopted line-8a publisher")
    line_findings = value["line8aFindings"]
    if not isinstance(line_findings, list) or len(line_findings) > 1:
        raise PresentationModelError(f"{path}.line8aFindings: expected at most one actual published line-8a finding")
    for index, finding in enumerate(line_findings):
        fp = f"{path}.line8aFindings[{index}]"
        if (not isinstance(finding, Mapping) or finding.get("symbol") != "tax.us.2025.schedule-a.line8a"
                or not isinstance(finding.get("id"), str) or not finding.get("id")
                or not isinstance(finding.get("pins"), list)
                or not isinstance(finding.get("value"), (int, float)) or isinstance(finding.get("value"), bool)
                or not math.isfinite(float(finding["value"])) or finding["value"] < 0):
            raise PresentationModelError(f"{fp}: malformed actual numeric line-8a publication")
    published_dispositions = [
        row for row in amounts if row.get("disposition") == "published"
    ]
    if bool(published_dispositions) != bool(line_findings):
        raise PresentationModelError(
            f"{path}.line8aFindings: published disposition and actual finding must agree"
        )
    if line_findings and published_dispositions[0].get("finding_id") != line_findings[0].get("id"):
        raise PresentationModelError(f"{path}.line8aFindings: actual finding does not match its exact publisher disposition")
    if not legacy:
        chain = value["calculationChain"]
        _require_keys(chain, frozenset({"publications", "dispositions", "resolvedContent"}), frozenset(), f"{path}.calculationChain")
        if (not isinstance(chain["publications"], list) or not isinstance(chain["dispositions"], list)
                or not isinstance(chain["resolvedContent"], list)):
            raise PresentationModelError(f"{path}.calculationChain: expected saved publications, dispositions and resolved content")
        for index, finding in enumerate(chain["publications"]):
            if (not isinstance(finding, Mapping) or not isinstance(finding.get("id"), str) or not finding["id"]
                    or not isinstance(finding.get("symbol"), str) or not isinstance(finding.get("pins"), list)):
                raise PresentationModelError(f"{path}.calculationChain.publications[{index}]: malformed actual publication")
        for index, row in enumerate(chain["dispositions"]):
            if (not isinstance(row, Mapping) or not isinstance(row.get("artifact_id"), str)
                    or row.get("disposition") not in {"published", "blocked", "inapplicable"}):
                raise PresentationModelError(f"{path}.calculationChain.dispositions[{index}]: malformed actual disposition")
        for index, member in enumerate(chain["resolvedContent"]):
            if (not isinstance(member, Mapping) or not isinstance(member.get("id"), str)
                    or not isinstance(member.get("schema"), str)):
                raise PresentationModelError(f"{path}.calculationChain.resolvedContent[{index}]: malformed resolved content")
    seen_borrowings: set[str] = set()
    for index, group in enumerate(groups):
        gp = f"{path}.groups[{index}]"
        group_required = {"borrowing", "recordedApplicableClaims", "consumedFindingIds", "reportKeys"}
        if not legacy:
            group_required.add("borrowingLabel")
        _require_keys(group, frozenset(group_required), frozenset(), gp)
        if not isinstance(group["borrowing"], str) or not group["borrowing"] or group["borrowing"] in seen_borrowings:
            raise PresentationModelError(f"{gp}.borrowing: missing or duplicate borrowing")
        if not legacy and (not isinstance(group["borrowingLabel"], str) or not group["borrowingLabel"]):
            raise PresentationModelError(f"{gp}.borrowingLabel: expected recorded label or exact identity")
        seen_borrowings.add(group["borrowing"])
        if not isinstance(group["recordedApplicableClaims"], dict):
            raise PresentationModelError(f"{gp}: malformed recorded support")
        if not isinstance(group["consumedFindingIds"], list) or not all(isinstance(item, str) and item for item in group["consumedFindingIds"]):
            raise PresentationModelError(f"{gp}.consumedFindingIds: expected finding ids")
        if not isinstance(group["reportKeys"], list):
            raise PresentationModelError(f"{gp}.reportKeys: expected list")
        for rindex, key in enumerate(group["reportKeys"]):
            rp = f"{gp}.reportKeys[{rindex}]"
            _require_keys(key, frozenset({"payer", "statement", "taxYear"}), frozenset(), rp)
            ident = tuple(key[field] for field in ("payer", "statement", "taxYear"))
            if ident not in report_keys:
                raise PresentationModelError(f"{rp}: account reference does not resolve to a current report")
        for claim_id, claim in group["recordedApplicableClaims"].items():
            cp = f"{gp}.recordedApplicableClaims[{claim_id!r}]"
            claim_required = {"findingId", "value", "keys"}
            claim_optional = set()
            if not legacy:
                claim_required.add("title")
                claim_optional.add("valueLabel")
            if schema_version == _MORTGAGE_BORROWING_EXPLANATION_VERSION:
                claim_optional.add("statementLabel")
            _require_keys(claim, frozenset(claim_required), frozenset(claim_optional), cp)
            if not isinstance(claim["findingId"], str) or not claim["findingId"] or not isinstance(claim["keys"], dict):
                raise PresentationModelError(f"{cp}: malformed recorded claim")
            if not legacy and (not isinstance(claim["title"], str) or not claim["title"] or (claim.get("valueLabel") is not None and not isinstance(claim["valueLabel"], str))):
                raise PresentationModelError(f"{cp}: malformed recorded claim wording")
            if schema_version == _MORTGAGE_BORROWING_EXPLANATION_VERSION:
                statement_key = claim["keys"].get("statement")
                names_statement = isinstance(statement_key, str) and bool(statement_key)
                statement_label = claim.get("statementLabel")
                if names_statement and (not isinstance(statement_label, str) or not statement_label):
                    raise PresentationModelError(f"{cp}: statement-keyed claim must name its statement")
                if not names_statement and "statementLabel" in claim:
                    raise PresentationModelError(f"{cp}: borrowing-wide claim must not name a statement")
            elif "statementLabel" in claim:
                raise PresentationModelError(f"{cp}: statement label is not part of this explanation version")
            if claim["keys"].get("borrowing") != group["borrowing"]:
                raise PresentationModelError(f"{cp}: claim belongs to a different borrowing")
            if claim["keys"].get("tax-year") != "2025":
                raise PresentationModelError(f"{cp}: claim belongs to an unsupported tax year")
