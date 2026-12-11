"""Reopen a saved act log and capture the reader-slice run.

The validated sealed package stays the adoption pin. Capture records the
forward runner. The coordinator witnesses compare that runner with the
coordinator on the same package.
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any, Sequence

from packages.derivation.loader import workspace_registry
from packages.derivation.package_validation import PackageValidation
from packages.kernel.act_log import ActLog
from packages.kernel.facts import facts_of
from packages.tax.loader import install_domain_scoped_supersession
from tests.helpers.rule_slice import SliceRun
from tests.helpers.sli_reader_slice import run_reader
from tools.sli_saved_account_evidence import capture, dumps, loads


def reopen_acts(acts: Sequence[dict[str, Any]], *, prefix: str) -> list[dict[str, Any]]:
    """Commit the acts in one save and read them back."""
    with tempfile.TemporaryDirectory(prefix=prefix) as raw:
        root = Path(raw)
        log = ActLog(root / "authoritative", install_domain_scoped_supersession(workspace_registry()))
        log.append_batch(list(acts), expected_revision=0)
        recovered = ActLog(root / "authoritative", workspace_registry(), read_only=True).read().acts
        return [dict(row) for row in recovered]


def capture_reader(
    acts: Sequence[dict[str, Any]],
    package: dict[str, Any],
    validation: PackageValidation,
    *,
    run_id: str,
    subject_id: str,
    save_path: Path,
    selected_producers: Sequence[str] = (),
    experiment_metadata: dict[str, Any] | None = None,
    contextual_findings: dict[str, Any] | None = None,
    check_parity: bool = True,
) -> dict[str, Any]:
    """Round-trip the log, run the reader slice, and reload the saved document."""
    saved, _outcome = capture_run(
        acts, package, validation, run_id=run_id, subject_id=subject_id, save_path=save_path,
        selected_producers=selected_producers, experiment_metadata=experiment_metadata,
        contextual_findings=contextual_findings, check_parity=check_parity,
    )
    return saved


def capture_run(
    acts: Sequence[dict[str, Any]],
    package: dict[str, Any],
    validation: PackageValidation,
    *,
    run_id: str,
    subject_id: str,
    save_path: Path,
    selected_producers: Sequence[str] = (),
    experiment_metadata: dict[str, Any] | None = None,
    contextual_findings: dict[str, Any] | None = None,
    check_parity: bool = True,
    round_trip: bool = True,
) -> tuple[dict[str, Any], SliceRun]:
    """Return the reloaded document with both runners.

    ``round_trip`` saves the prefix and reads it back. A caller that already
    checked that round trip can pass the same acts through without a second save.
    """
    recovered = reopen_acts(acts, prefix="sli-saved-reader-") if round_trip else [dict(row) for row in acts]
    outcome = run_reader(
        package, validation, recovered, run_id, subject_id=subject_id, check_parity=check_parity,
    )
    state, currency = outcome.state, outcome.currency
    lattice = facts_of(state.fact_state)
    current = {key: row for key, row in state.findings.items() if key in currency.current_finding_ids}
    keys = {
        fact_id: {
            "fact_type_id": fact.fact_type_id,
            "bindings": dict(fact.keys),
            "individuated_by": list(fact.individuated_by),
        }
        for fact_id, fact in lattice.items()
    }
    evidence = {key: lifecycle.evidence for key, lifecycle in state.evidence.items()}
    adoption = next(
        pin
        for publication in outcome.forward.publications
        for pin in publication.finding.get("pins", [])
        if pin.get("role") == "adoption"
    )
    saved = capture(
        run_id=outcome.forward.run_id,
        package=adoption,
        publications=outcome.forward.publications,
        dispositions=outcome.forward.dispositions,
        current_findings=current,
        fact_keys=keys,
        evidence_by_id=evidence,
        selected_producer_ids=selected_producers,
        all_findings=state.findings,
        displacement_reasons={
            finding_id: [{"kind": reason.kind, "by": reason.by} for reason in reasons]
            for finding_id, reasons in currency.reasons.items()
        },
        lineage_acts=[row for row in recovered if row.get("kind") == "finding-retracted"],
        experiment_metadata=experiment_metadata,
        contextual_findings=contextual_findings,
    )
    save_path.parent.mkdir(parents=True, exist_ok=True)
    save_path.write_bytes(dumps(saved))
    return loads(save_path.read_bytes()), outcome
