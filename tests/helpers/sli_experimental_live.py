"""Coordinator path for the experimental relationship witnesses.

The slice grids read the reader slice. The witnesses in
``tests/test_sli_track10_saved_account_witness.py``,
``tests/test_sli_track11_declaration_witness.py`` and the Track 13
explicit-claim witness save the act log, reopen it, run the coordinator on
the sealed disposable package, check the coordinator against the
full-package forward runner, and save the account from the coordinator's own
output.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any, Sequence

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.loader import DerivationSchemas, workspace_registry
from packages.kernel.act_log import ActLog
from packages.kernel.currency import compute_currency
from packages.kernel.facts import facts_of
from packages.kernel.findings import project
from packages.tax.loader import install_domain_scoped_supersession
from tests.helpers.sli_experimental_parity import runner_parity
from tests.helpers.sli_reader_surface import ROOT, generator_surface, track6b_generator
from tests.helpers.sli_relationship_chain import (
    AVAILABLE_RULE,
    EXPECTED_RULE,
    FINANCE_RULE,
    MEMBERSHIP_RULE,
    finance_views,
)
from tools.sli_saved_account_evidence import capture, dumps, loads


def coordinate_saved_account(
    track: str, name: str, acts: Sequence[dict[str, Any]], surface: Any, *,
    selected_producers: Sequence[str] = (),
    experiment_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Save, reopen and run the coordinator; save its account and read it back.

    Raises unless the coordinator's publications and dispositions equal the
    full-package forward runner's on the same reopened acts. The record keeps
    both runners' snapshots so a caller can compare them.
    """
    generator = track6b_generator()
    scratch = ROOT / "temp" / track
    scratch.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f"{track}-{name}-") as raw:
        authoritative = ActLog(
            Path(raw) / "authoritative", install_domain_scoped_supersession(workspace_registry()),
        )
        for act_row in acts:
            authoritative.append(act_row, expected_revision=act_row["committed_against"])
        recovered = ActLog(Path(raw) / "authoritative", workspace_registry(), read_only=True).read().acts
        outcome = live_coordinate_run(
            WorkspaceCapability(Path(raw) / "workspace"), repo_root=ROOT,
            authoritative_acts=recovered, workspace_revision=len(recovered),
            run_scope={"jurisdiction": "us", "year": "2025"},
            scope_user=generator.USER, request={"schema": "run-request.v1"},
            run_id=f"demo.{track}.{name}", governance_pins=[],
            surface=generator_surface(surface), output_name=f"{name}.json",
        )
        if outcome.refusal is not None or outcome.output_path is None or outcome.publications is None:
            raise AssertionError(f"{track} coordinator failed: {outcome.refusal!r}")
        output = json.loads(outcome.output_path.read_text("utf-8"))
        recovered_rows = [dict(row) for row in recovered]
        forward, reference = runner_parity(recovered_rows, surface)
        live_rows = sorted(
            [(item.finding["symbol"], item.finding.get("value"), item.finding.get("pins"))
             for item in outcome.publications], key=lambda row: json.dumps(row, sort_keys=True),
        )
        live_dispositions = [
            (row.get("artifact_id"), row.get("symbol"), row["disposition"], row.get("finding_id"),
             row.get("code"), row.get("missing")) for row in output["dispositions"]
        ]
        live_dispositions.sort(key=lambda row: json.dumps(row, sort_keys=True))
        live_matches_forward = live_rows == forward["publications"]
        live_dispositions_match_forward = live_dispositions == forward["dispositions"]
        if not live_matches_forward or not live_dispositions_match_forward:
            raise AssertionError(
                f"{name}: coordinator output does not match the forward runner "
                f"(publications={live_matches_forward}, dispositions={live_dispositions_match_forward})"
            )
        state = project(tuple(dict(row) for row in recovered), DerivationSchemas().registry)
        currency = compute_currency(state)
        lattice = facts_of(state.fact_state)
        current = {key: row for key, row in state.findings.items() if key in currency.current_finding_ids}
        evidence = {key: lifecycle.evidence for key, lifecycle in state.evidence.items()}
        adoption = next(
            pin for publication in outcome.publications
            for pin in publication.finding.get("pins", []) if pin.get("role") == "adoption"
        )
        saved = capture(
            run_id=outcome.run_id or "", package=adoption,
            publications=outcome.publications, dispositions=output["dispositions"],
            current_findings=current,
            fact_keys={
                fact_id: {"fact_type_id": fact.fact_type_id, "bindings": dict(fact.keys),
                          "individuated_by": list(fact.individuated_by)}
                for fact_id, fact in lattice.items()
            },
            evidence_by_id=evidence,
            selected_producer_ids=selected_producers,
            all_findings=state.findings,
            displacement_reasons={
                finding_id: [{"kind": reason.kind, "by": reason.by} for reason in reasons]
                for finding_id, reasons in currency.reasons.items()
            },
            lineage_acts=[row for row in recovered if row.get("kind") == "finding-retracted"],
            experiment_metadata=experiment_metadata,
        )
        save_path = scratch / f"{name}.saved-account.json"
        save_path.write_bytes(dumps(saved))
        source_finance_ids, source_finance_map = finance_views(state, currency)
    return {
        "forward": forward, "reference": reference, "output": output,
        "live_dispositions": live_dispositions,
        "live_matches_forward": live_matches_forward,
        "live_dispositions_match_forward": live_dispositions_match_forward,
        "live_publications": live_rows,
        "source_finance_ids": sorted(source_finance_ids),
        "source_finance_map": source_finance_map,
        "recovered_acts": recovered_rows,
        "saved": loads(save_path.read_bytes()),
    }


def execute_track11_live(
    name: str, acts: list[dict[str, Any]], surface: Any,
    resolved_rule_sequence: tuple[str, ...] = (),
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Run the coordinator and both full-package runners, then save the account."""
    record = coordinate_saved_account(
        "track11", name, acts, surface,
        selected_producers=(FINANCE_RULE, MEMBERSHIP_RULE, EXPECTED_RULE, AVAILABLE_RULE),
        experiment_metadata={"declaration_order": name, "status": "unadopted"},
    )
    record["resolved_rule_sequence"] = list(resolved_rule_sequence)
    return record, record["forward"], record["reference"]
