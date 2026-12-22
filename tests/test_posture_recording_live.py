"""Witness posture recording, real package resolution and correction currency."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.package_validation import citizen_checksum
from packages.derivation.production_resolver import PublicationSurface
from packages.derivation.projection import workspace_currency
from packages.derivation.runner import _content_id
from packages.kernel.act_log import ActLog, ActLogError
from packages.kernel.findings import FindingModelError
from packages.tax.loader import tax_registry
from packages.tax.posture_recording import ORDINARY_DEFAULTS, SOURCE_COMPLETENESS, set_posture
from tests.derivation import test_layered_contracts as demo
from tests.derivation.test_layered_resolution import act, answer
from tests.helpers.rule_slice import SliceSpec, prepare_slice

SCOPE = {"jurisdiction": "us", "year": "2025"}
AT = "2026-01-01T00:00:00Z"
USER = "demo.user"
TOPIC = "student-loan-interest"


def _record(log: ActLog, default: str, overrides: dict[str, str], posture: str = ORDINARY_DEFAULTS) -> int:
    revision = log.read().revision
    return set_posture(log, posture=posture, default=default, overrides=overrides,
                       submission_id=f"demo.setting.{revision}", actor=USER, at=AT, expected_revision=revision)


def test_posture_is_one_sorted_validated_fact(tmp_path: Path) -> None:
    log = ActLog(tmp_path, tax_registry())
    with pytest.raises(FindingModelError):
        _record(log, "on", {"demo.unknown": "on"})
    with pytest.raises(FindingModelError):
        _record(log, "on", {"tax.us.2025.ctc.child-roster": "on"}, SOURCE_COMPLETENESS)
    assert log.read().revision == 0
    assert _record(log, "off", {TOPIC: "on", "f1098-statement": "off"}) == 2
    assert _record(log, "on", {}, SOURCE_COMPLETENESS) == 3
    _, ordinary, source = log.read().acts
    assert ordinary["payload"]["finding"]["value"]["overrides"] == [
        {"scope": "f1098-statement", "value": "off"}, {"scope": TOPIC, "value": "on"},
    ]
    assert source["payload"]["finding"]["fact_id"] == SOURCE_COMPLETENESS + "|tax-year=2025"
    with pytest.raises(ActLogError, match="stale"):
        set_posture(log, posture=ORDINARY_DEFAULTS, default="off", overrides={},
                    submission_id="demo.stale", actor=USER, at=AT, expected_revision=2)
    assert log.read().revision == 3


def _publish(
    root: Path, log: ActLog, bound: tuple[str, ...] = (demo.NODE, demo.CHILD_A, ORDINARY_DEFAULTS),
) -> PublicationSurface:
    """Publish synthetic rules beside the real posture citizens, outside core."""
    bundle = {"schema": "bundle.v1", "id": "demo.layered.bundle", "version": "v1",
              "label": "Demo answers", "fact_types": [
                  f for f in demo._fact_types() if f["id"] != demo.POSTURE
              ]}
    posture = json.loads((demo.CONTENT / "workspace-posture.bundle.json").read_bytes())
    parameter = json.loads((demo.CONTENT / "parameter.posture-off.json").read_bytes())
    rules = list(demo._rules().values())
    for rule in rules:
        if "layered" in rule:
            rule["layered"]["standing_default"].update(posture=demo._pin(ORDINARY_DEFAULTS), scope=TOPIC)
    rules.append(demo._rule("demo.rule.dependent", "demo.dependent", requires=[demo.SAME_EFFECTIVE],
                            value={"op": "ref", "name": demo.SAME_EFFECTIVE}))
    scope = {k: parameter["scope"][k] for k in demo.SCOPE}
    for rule in rules:
        rule["scope"] = scope
    members = [(bundle, "fact-type-bundle"), (posture, "fact-type-bundle"), (parameter, "parameter"),
               *((r, "computation") for r in rules)]
    spec = SliceSpec(
        package_id="demo.package.postures", scope=scope,
        members=tuple((m["id"], "v1", role) for m, role in members),
        roots=tuple((r["id"], "v1") for r in rules),
        input_bindings=tuple({
            "symbol": "demo.alias." + name, "fact_type": demo._pin(name),
            "mode": "optional_default" if name == ORDINARY_DEFAULTS else "required",
        } for name in bound),
    )
    package = prepare_slice(spec, {(m["id"], "v1"): m for m, _ in members}).package
    surface = PublicationSurface(root / "releases", root / "registry.json", root / "members")
    surface.release_dir.mkdir()
    member_dir = root / "members"
    member_dir.mkdir()
    for citizen in [package, *(m for m, _ in members)]:
        (member_dir / f"{citizen['id']}.json").write_text(json.dumps(citizen))
    pin = {**demo._pin(package["id"]), "checksum": package["package_checksum"]}
    registry = {"packages": [pin], "citizens": [
        {**demo._pin(m["id"]), "checksum": citizen_checksum(m)} for m, _ in members
    ]}
    encoded = json.dumps(registry).encode()
    (root / "registry.json").write_bytes(encoded)
    release = demo._pin("demo.release.postures")
    raw = json.dumps({**release, "schema": "release-registry.v1",
                      "package_registry_sha256": hashlib.sha256(encoded).hexdigest()}).encode()
    (surface.release_dir / "demo.release.postures.v1.json").write_bytes(raw)
    log.append_batch([
        act(0, "bundle-adoption", {"bundle": bundle}),
        act(1, "assertion", answer(demo.NODE, "yes")),
        act(2, "assertion", answer(demo.CHILD_A, "yes")),
        act(3, "package-adoption", {
            "package": pin, "release": {**release, "checksum": hashlib.sha256(raw).hexdigest()},
            "scope": SCOPE, "revision": 4, "audit": {"note": "Demo posture witness"},
        }),
    ], expected_revision=0)
    return surface


@pytest.mark.live
def test_correcting_posture_displaces_only_its_dependents(tmp_path: Path) -> None:
    log = ActLog(tmp_path / "workspace", tax_registry())
    surface = _publish(tmp_path, log)
    revision = _record(log, "off", {TOPIC: "on"})
    outcome = live_coordinate_run(
        WorkspaceCapability(tmp_path / "live"), repo_root=demo.REPO, authoritative_acts=log.read().acts,
        workspace_revision=revision, run_scope=SCOPE, scope_user=USER, request={"schema": "run-request.v1"},
        run_id="demo.run.postures", governance_pins=[], surface=surface, output_name="out.json",
    )
    assert outcome.refusal is None, outcome.refusal
    assert outcome.output_path and outcome.publications
    saved = json.loads(outcome.output_path.read_bytes())
    published = {p.finding["symbol"]: p.finding for p in outcome.publications}
    assert {r["finding_id"] for r in saved["dispositions"] if r["disposition"] == "published"} == {
        f["id"] for f in published.values()
    }
    shortcut = published["demo.layered.node-effective"]
    assert shortcut["resolution"]["level"] == "shortcut"
    assert {i.get("finding_id") for i in shortcut["resolution"]["items"]} == {
        f"demo.answer.{demo.NODE}", f"demo.answer.{demo.CHILD_A}", None,
    }
    assumed = {f["id"] for f in published.values() if "posture" in f.get("resolution", {})}
    assert len(assumed) == 3
    for publication in outcome.publications:
        envelope = act(revision, "derived-publication", publication.act)
        envelope["act_id"] = _content_id("act:publication:", publication.act)
        revision = log.append(envelope, expected_revision=revision)
    assert assumed <= workspace_currency(log.read().acts, log.registry)[1].current_derived_ids
    _record(log, "off", {})
    _, currency = workspace_currency(log.read().acts, log.registry)
    assert currency.displaced_derived_ids == assumed | {published["demo.dependent"]["id"]}
    assert currency.current_derived_ids == {shortcut["id"]}
