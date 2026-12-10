"""Reference outputs: the invariant-level oracle for the pre-1.0 squash (Stage 2A).

Every recorded act list (``tools/recorded_replay.recorded_lists``, 775 lists)
and the synthetic demo starts of the recent evidence censuses are migrated to
the current core, run once through the live coordinator, and reduced to an
invariant record: run outcome, every report row (disposition, block or
refusal code, missing names, value) with the set of facts it depends on, the
publications no row names, and every page line's value, disposition and
codes. Presentation (sentences, layout, question wording, ordering) is not in
the record. Inputs are committed version-free (``person_acts``) and made
runnable on whatever tree is checked out by ``materialize``. ``tests/fixtures/reference_outputs/README.md`` says exactly what
is kept, what is normalized and why.

Generate (slow; the inputs build from old-core test helpers, once):

    python3 tools/reference_outputs.py build --scratch <dir> [--workers N]
    python3 tools/reference_outputs.py assemble --scratch <dir>

Compare a run of the committed inputs on the current tree with the records
(``tests/test_reference_outputs.py`` does this; REFERENCE_OUTPUTS=1 for all):

    python3 tools/reference_outputs.py compare [--workers N] [--only GLOB]
    python3 tools/reference_outputs.py show <list key>

Only this module's run/normalize/compare half is used by the test. It needs
``packages/`` and the committed fixtures, nothing from old-core test helpers,
so it keeps working after those are retired.
"""

from __future__ import annotations

import argparse
import concurrent.futures
from fnmatch import fnmatchcase
import gzip
import lzma
import hashlib
import json
import multiprocessing
import os
from pathlib import Path
import re
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from functools import cache
from typing import Any, Iterable, Mapping, Sequence

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

FIXTURES = REPO / "tests/fixtures/reference_outputs"
INPUTS = FIXTURES / "inputs.json.xz"
RECORDS = FIXTURES / "records.json.xz"
EXCLUDED = FIXTURES / "excluded.json"
ALLOWED = FIXTURES / "allowed_differences.json"

CONTENT = REPO / "packages/content/tax/2025"
KERNEL_SCHEMAS = REPO / "packages/schemas/kernel"
RELEASES = REPO / "packages/sample_data/student_loan_worksheet_integration/publication_surface/releases"
RECORD_FORMAT = "reference-record.1"
INPUT_FORMAT = "reference-inputs.2"
SOURCE_CORE = "v125"  # the core the inputs were migrated to when generated
RUN_ID = "demo.reference-outputs.run"
PACKAGE_STEM = "core-calculations"
ACT_EPOCH = datetime(2026, 1, 1, tzinfo=timezone.utc)
RELEASE_ID = "demo.release.sli-worksheet-integration.2025"
RUN_SCOPE = {"jurisdiction": "us", "year": "2025"}
SCOPE_USER = "demo.user.filer-1"

GENERATED_ID = re.compile(r"(?:finding:derived|act:publication):[0-9a-f]{24}")
VERSION_TOKEN = re.compile(r"(?<![A-Za-z0-9])v\d+(?![0-9])")
LOCAL_PATH = re.compile(r"/(?:Users|private|tmp|var|opt|home)/\S+")
# Pin roles that name what a result is computed from. Adoption, package,
# citation, computation, operation-semantics and field-mapping pins name the
# rule text and its version, not a fact.
DEPENDENCY_ROLES = ("input", "parameter")
ROW_FIELDS = ("disposition", "symbol", "code", "guard_result", "no_groups_selected")
RUN_FIELDS = ("stop_reason", "authorization_status", "current")

Json = dict[str, Any]
Acts = list[Json]


# --------------------------------------------------------------------------
# Running one list on the current tree
# --------------------------------------------------------------------------


def _newest(paths: Iterable[Path]) -> Path:
    def number(path: Path) -> int:
        match = re.search(r"\.v(\d+)(?:\.schema)?\.json$", path.name)
        return int(match.group(1)) if match else -1

    return max(paths, key=number)


def current_surface() -> Any:
    """The publication surface: the newest published-packages registry."""
    from packages.derivation.production_resolver import PublicationSurface

    return PublicationSurface(RELEASES, _newest(CONTENT.glob("published-packages.v*.json")), CONTENT)


@cache
def current_package() -> Json:
    """The newest core-calculations package of the current tree."""
    return dict(json.loads(_newest(CONTENT.glob(f"package.{PACKAGE_STEM}.v*.json")).read_bytes()))


@cache
def current_release() -> Path:
    return _newest(RELEASES.glob(f"{RELEASE_ID}.v*.json"))


@cache
def _member_versions(role: str) -> dict[str, str]:
    return {m["id"]: m["version"] for m in current_package()["members"] if m["role"] == role}


@cache
def _bundle_bodies() -> dict[tuple[str, str], Json]:
    found: dict[tuple[str, str], Json] = {}
    for path in CONTENT.glob("*.json"):
        if "vocabulary" not in path.name and "bundle" not in path.name:
            continue
        body = json.loads(path.read_bytes())
        if isinstance(body, dict) and str(body.get("schema", "")).startswith("bundle."):
            found[body["id"], body["version"]] = body
    return found


def bundle_body(bundle_id: str) -> Json:
    """The current tree's body of one fact-type bundle (the package's version)."""
    version = _member_versions("fact-type-bundle").get(bundle_id)
    if version is None:
        raise ValueError(f"bundle {bundle_id} is not a member of the current package")
    return _bundle_bodies()[bundle_id, version]


@cache
def newest_finding_schema() -> str:
    """The newest kernel finding schema in the tree (``finding.vN``)."""
    return _newest(KERNEL_SCHEMAS.glob("finding.v*.schema.json")).name.removesuffix(".schema.json")


def materialize(person: Mapping[str, Any]) -> Acts:
    """A runnable act list from version-free person acts and the current tree.

    Adds one bundle adoption per named bundle (the current package's version
    and body), fills every family pin with the current package's family
    version, numbers the envelopes, and appends the adoption of the current
    package and release.
    """
    families = _member_versions("source-family")
    finding_schema = newest_finding_schema()
    acts: Acts = []

    def append(act_id: str, kind: str, payload: Json) -> None:
        acts.append({
            "schema": "act.v1", "act_id": act_id, "kind": kind, "actor": SCOPE_USER,
            "at": (ACT_EPOCH + timedelta(seconds=len(acts))).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "committed_against": len(acts), "payload": payload,
        })

    for index, bundle_id in enumerate(person["bundles"]):
        append(f"demo.reference.bundle.{index:03d}", "bundle-adoption", {"bundle": bundle_body(bundle_id)})
    for act in person["acts"]:
        payload = json.loads(json.dumps(act["payload"]))
        if "family" in payload:
            family_id = payload["family"]["id"]
            if family_id not in families:
                raise ValueError(f"family {family_id} is not a member of the current package")
            payload["family"] = {"id": family_id, "version": families[family_id]}
        finding = payload.get("finding") or (payload.get("member") or {}).get("finding")
        if isinstance(finding, dict):
            finding["schema"] = finding_schema
        append(act["act_id"], act["kind"], payload)
    package = current_package()
    release = current_release()
    append("demo.reference.adopt", "package-adoption", {
        "audit": {"note": RUN_ID},
        "package": {"id": package["id"], "version": package["version"], "checksum": package["package_checksum"]},
        "release": {
            "id": RELEASE_ID, "version": json.loads(release.read_bytes())["version"],
            "checksum": hashlib.sha256(release.read_bytes()).hexdigest(),
        },
        "revision": len(acts),
        "scope": dict(RUN_SCOPE),
    })
    return acts


def run_saved(acts: Sequence[Mapping[str, Any]]) -> Json:
    """Run one prepared list through the live coordinator; return what it saved.

    Mirrors ``tools.recorded_replay.saved_output`` for a list whose current
    adoption is already recorded, without the old-core harness.
    """
    from packages.derivation.live import live_coordinate_run
    from packages.derivation.live_workspace import WorkspaceCapability

    try:
        with tempfile.TemporaryDirectory() as tmp:
            outcome = live_coordinate_run(
                WorkspaceCapability(Path(tmp) / "L"), repo_root=REPO, authoritative_acts=list(acts),
                workspace_revision=len(acts), run_scope=RUN_SCOPE, scope_user=SCOPE_USER,
                request={"schema": "run-request.v1"}, run_id=RUN_ID, governance_pins=[],
                surface=current_surface(), output_name="out.json",
            )
            if outcome.refusal:
                return {"outcome": "refused", "error": "refusal", "message": str(outcome.refusal.reason)}
            if outcome.presentation_path is None or outcome.output_path is None:
                raise ValueError("the live run saved no output")
            return {
                "outcome": "success",
                "model": json.loads(outcome.presentation_path.read_text(encoding="utf-8")),
                "report": json.loads(outcome.output_path.read_text(encoding="utf-8")),
                "findings": {p.finding["id"]: p.finding for p in outcome.publications or ()},
            }
    except Exception as exc:  # the error class is part of the compared outcome
        return {"outcome": "error", "error": type(exc).__name__, "message": str(exc)}


# --------------------------------------------------------------------------
# Normalizing a saved run to its invariant record
# --------------------------------------------------------------------------


def _mask(text: str) -> str:
    return VERSION_TOKEN.sub("v#", LOCAL_PATH.sub("<path>", text))


def _sorted_unique(values: Iterable[Any]) -> list[Any]:
    return sorted(set(values), key=lambda v: json.dumps(v, sort_keys=True))


def normalize(saved: Mapping[str, Any]) -> Json:
    """The invariant record of one saved run.

    Kept: run outcome; per report row its disposition, symbol, code,
    sorted missing names, guard flags, published value and the sorted set of
    facts it depends on; publications no row names; per page line its value,
    disposition and sorted codes; per attachment its disposition and codes.
    Dropped: every version pin, package id and
    checksum, generated finding/act id (a dependency on a derived finding is
    named by that finding's symbol), run id, act ids, sentences, labels,
    question wording, page layout and list order.
    """
    if saved.get("outcome") != "success":
        record: Json = {"format": RECORD_FORMAT, "outcome": saved.get("outcome"), "error": saved.get("error")}
        if saved.get("outcome") == "refused":
            record["reason"] = _mask(str(saved.get("message", "")))
        return record
    findings: Mapping[str, Json] = saved.get("findings") or {}
    report: Mapping[str, Any] = saved["report"]
    model: Mapping[str, Any] = saved["model"]

    def ref(pin: Mapping[str, Any]) -> str:
        ident = str(pin.get("id"))
        if GENERATED_ID.fullmatch(ident):
            ident = symbol_of(ident)
        return f"{pin.get('origin') or pin.get('role')}:{ident}"

    def symbol_of(ident: str) -> str:
        finding = findings.get(ident)
        return "finding~" + (str(finding["symbol"]) if finding else "?")

    def value(item: Any) -> Any:
        """A published value, with generated ids and version pins inside a
        structured value (an attachment itemization) normalized like pins."""
        if isinstance(item, str):
            return GENERATED_ID.sub(lambda m: symbol_of(m.group(0)), item)
        if isinstance(item, list):
            return [value(x) for x in item]
        if isinstance(item, dict):
            return {key: value(x) for key, x in item.items()
                    if not (key == "version" and "id" in item)}
        return item

    def depends(*pin_lists: Any) -> list[str]:
        return _sorted_unique(
            ref(pin) for pins in pin_lists for pin in pins or ()
            if isinstance(pin, dict) and pin.get("role") in DEPENDENCY_ROLES
        )

    rows: Json = {}
    named: set[str] = set()
    dispositions = report.get("dispositions") or []
    per_rule: dict[str, int] = {}
    for row in dispositions:
        per_rule[str(row.get("artifact_id"))] = per_rule.get(str(row.get("artifact_id")), 0) + 1
    for row in dispositions:
        # A rule with several rows keys every one of them by symbol too, so
        # no key depends on row order.
        key = str(row.get("artifact_id"))
        if per_rule[key] > 1:
            key = f"{key}|{row.get('symbol')}"
        if key in rows:
            raise ValueError(f"two report rows share artifact and symbol: {key}")
        entry = {field: row[field] for field in ROW_FIELDS if field in row}
        if "missing" in row:
            entry["missing"] = sorted(row["missing"])
        finding = findings.get(str(row.get("finding_id")))
        if row.get("finding_id") is not None:
            if finding is None:
                raise ValueError(f"row {key} names a finding that was not published")
            named.add(str(row["finding_id"]))
            entry["value"] = value(finding.get("value"))
        entry["depends_on"] = depends(row.get("pins"), (finding or {}).get("pins"))
        rows[key] = entry

    others: dict[str, list[Json]] = {}
    for fid, finding in findings.items():
        if fid in named:
            continue
        entry = {"value": value(finding.get("value")), "depends_on": depends(finding.get("pins"))}
        resolved = finding.get("resolved_input")
        if isinstance(resolved, dict) and "origin" in resolved:
            entry["origin"] = resolved["origin"]
        others.setdefault(str(finding.get("symbol")), []).append(entry)
    publications = {
        symbol: entries[0] if len(entries) == 1 else _sorted_unique_dicts(entries)
        for symbol, entries in others.items()
    }

    lines: Json = {}
    for section in model.get("sections") or []:
        field = section.get("field") or {}
        key = str(field.get("id") or section.get("id"))
        resolved = section.get("resolved") or {}
        entry = {"disposition": resolved.get("disposition"), "value": value(resolved.get("value"))}
        if resolved.get("activeCodes"):
            entry["codes"] = sorted(resolved["activeCodes"])
        if key in lines:
            raise ValueError(f"two page lines bind one field: {key}")
        lines[key] = entry

    attachments: Json = {}
    for attachment in model.get("attachments") or []:
        resolved = attachment.get("resolved") or {}
        entry = {"disposition": resolved.get("disposition")}
        if resolved.get("activeCodes"):
            entry["codes"] = sorted(resolved["activeCodes"])
        attachments[str(attachment.get("id"))] = entry

    return {
        "format": RECORD_FORMAT,
        "outcome": "success",
        "run": {field: report.get(field) for field in RUN_FIELDS},
        "rows": dict(sorted(rows.items())),
        "publications": dict(sorted(publications.items())),
        "lines": dict(sorted(lines.items())),
        "attachments": dict(sorted(attachments.items())),
    }


def _sorted_unique_dicts(entries: list[Json]) -> list[Json]:
    """Several publications of one symbol, as a multiset in a fixed order."""
    return sorted(entries, key=lambda e: json.dumps(e, sort_keys=True))


def record_for(acts: Sequence[Mapping[str, Any]]) -> Json:
    return normalize(run_saved(acts))


# --------------------------------------------------------------------------
# Comparing records
# --------------------------------------------------------------------------


def flatten(record: Mapping[str, Any]) -> dict[str, Any]:
    """Path -> value. Rows, publications and lines are keyed by id, so a
    path names one row field ("rows/<artifact>/value")."""
    flat: dict[str, Any] = {}
    for top, value in record.items():
        if top in ("rows", "publications", "lines", "attachments") and isinstance(value, dict):
            for ident, entry in value.items():
                if isinstance(entry, dict):
                    for field, item in entry.items():
                        flat[f"{top}/{ident}/{field}"] = item
                else:
                    flat[f"{top}/{ident}"] = entry
        elif top == "run" and isinstance(value, dict):
            for field, item in value.items():
                flat[f"run/{field}"] = item
        else:
            flat[top] = value
    return flat


def _same(left: Any, right: Any) -> bool:
    return json.dumps(left, sort_keys=True) == json.dumps(right, sort_keys=True)


def diff_records(expected: Mapping[str, Any], actual: Mapping[str, Any]) -> list[Json]:
    """Every path whose value differs, was added or was removed."""
    a, b = flatten(expected), flatten(actual)
    found = []
    for path in sorted(a.keys() | b.keys()):
        if path not in b:
            found.append({"path": path, "change": "removed", "expected": a[path], "actual": None})
        elif path not in a:
            found.append({"path": path, "change": "added", "expected": None, "actual": b[path]})
        elif not _same(a[path], b[path]):
            found.append({"path": path, "change": "changed", "expected": a[path], "actual": b[path]})
    return found


def load_allowed(path: Path = ALLOWED) -> list[Json]:
    """The reviewed allowlist of intended differences.

    Each entry: {"list": glob over list keys, "path": glob over record paths,
    "reason": one line}. Globs are fnmatch patterns (``*`` crosses ``/``).
    """
    entries = json.loads(path.read_text(encoding="utf-8"))["allowed"] if path.exists() else []
    for entry in entries:
        if set(entry) != {"list", "path", "reason"} or not str(entry["reason"]).strip():
            raise ValueError(f"allowlist entry needs list, path and a reason: {entry}")
    return list(entries)


def classify(diffs: Mapping[str, list[Json]], allowed: list[Json]) -> tuple[dict[str, list[Json]], list[Json]]:
    """Split differences into unexpected ones and unused allowlist entries."""
    used = [False] * len(allowed)
    unexpected: dict[str, list[Json]] = {}
    for key, items in diffs.items():
        for item in items:
            for index, entry in enumerate(allowed):
                if fnmatchcase(key, entry["list"]) and fnmatchcase(item["path"], entry["path"]):
                    used[index] = True
                    break
            else:
                unexpected.setdefault(key, []).append(item)
    return unexpected, [entry for entry, hit in zip(allowed, used) if not hit]


def format_report(unexpected: Mapping[str, list[Json]], unused: list[Json], limit: int = 40) -> str:
    lines: list[str] = []
    total = sum(len(v) for v in unexpected.values())
    if total:
        lines.append(f"{total} unexpected difference(s) in {len(unexpected)} list(s):")
        shown = 0
        for key in sorted(unexpected):
            lines.append(f"  {key}")
            for item in unexpected[key]:
                if shown >= limit:
                    break
                lines.append(
                    f"    {item['change']:8} {item['path']}: expected {json.dumps(item['expected'])}"
                    f" got {json.dumps(item['actual'])}"
                )
                shown += 1
            if shown >= limit:
                lines.append(f"  ... (showing the first {limit}; run `python3 tools/reference_outputs.py show <key>`)")
                break
    if unused:
        lines.append(f"{len(unused)} allowlist entr(ies) matched nothing (remove them):")
        lines.extend(f"  {json.dumps(entry)}" for entry in unused)
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Committed fixtures
# --------------------------------------------------------------------------


def _dump_xz(path: Path, value: Any) -> None:
    """Canonical JSON, xz-compressed. The records repeat across lists far
    beyond gzip's 32 KB window; xz keeps the whole corpus under 0.5 MB."""
    raw = json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")
    path.write_bytes(lzma.compress(raw, preset=9 | lzma.PRESET_EXTREME))


def _load_xz(path: Path) -> Any:
    return json.loads(lzma.decompress(path.read_bytes()))


def _dump_gz(path: Path, value: Any) -> None:
    """Scratch copies of raw runs (not committed)."""
    raw = json.dumps(value, separators=(",", ":")).encode("utf-8")
    with path.open("wb") as handle, gzip.GzipFile(filename="", mode="wb", fileobj=handle, mtime=0) as gz:
        gz.write(raw)


def _load_gz(path: Path) -> Any:
    with gzip.open(path, "rb") as handle:
        return json.loads(handle.read())


def load_inputs(path: Path = INPUTS) -> dict[str, Json]:
    """Committed inputs: per list, its bundle ids and version-free person acts.

    Distinct acts are stored once in ``pool``; a list names them by index.
    ``materialize`` turns one into a runnable list on the current tree.
    """
    body = _load_xz(path)
    if body.get("format") != INPUT_FORMAT:
        raise ValueError("unexpected reference input format")
    pool = body["pool"]
    return {
        key: {"bundles": entry["bundles"], "acts": [pool[i] for i in entry["acts"]]}
        for key, entry in body["lists"].items()
    }


def load_records(path: Path = RECORDS) -> dict[str, Json]:
    body = _load_xz(path)
    if body.get("format") != RECORD_FORMAT:
        raise ValueError("unexpected reference record format")
    return dict(body["records"])


def _compare_one(key: str, person: Json, expected: Json) -> tuple[str, list[Json]]:
    return key, diff_records(expected, record_for(materialize(person)))


def compare(keys: Sequence[str] | None = None, workers: int | None = None) -> tuple[dict[str, list[Json]], int]:
    """Run the committed inputs and diff each record. Returns diffs and lists run."""
    inputs = load_inputs()
    records = load_records()
    if inputs.keys() != records.keys():
        raise ValueError("reference inputs and records name different lists")
    chosen = sorted(records) if keys is None else list(keys)
    diffs: dict[str, list[Json]] = {}
    if workers == 1 or len(chosen) <= 1:
        for key in chosen:
            _, found = _compare_one(key, inputs[key], records[key])
            if found:
                diffs[key] = found
        return diffs, len(chosen)
    count = workers or max(1, (os.cpu_count() or 2) - 1)
    ctx = multiprocessing.get_context("spawn")
    with concurrent.futures.ProcessPoolExecutor(max_workers=count, mp_context=ctx) as pool:
        futures = [pool.submit(_compare_one, key, inputs[key], records[key]) for key in chosen]
        for future in concurrent.futures.as_completed(futures):
            key, found = future.result()
            if found:
                diffs[key] = found
    return diffs, len(chosen)


# --------------------------------------------------------------------------
# Generation (old-core helpers; run once per regeneration)
# --------------------------------------------------------------------------

MILESTONES = REPO / "docs/phases/engine-breadth/milestones"


def demo_lists() -> list[tuple[str, Acts, bool]]:
    """Synthetic demo starts of the recent censuses: (key, acts, needs migration).

    Each source is run the way its census ran it: lists the census passed
    through ``migrate_recorded_acts`` are flagged, lists it built already
    migrated are not.
    """
    from tools import recorded_replay as rr

    found: list[tuple[str, Acts, bool]] = []

    # citation-labels-plain (v123/v124): five current-core returns, migrated.
    clp = rr._module("ro_clp_census", MILESTONES / "citation-labels-plain-evidence/census.py")
    found += [(f"demo/citation-labels-plain/{k.removeprefix('demo.')}", list(a), True) for k, a in clp.demo_lists()]

    # box7-reason-polish (v124/v125) reuses box7-loss-reason's targeted starts.
    b7 = rr._module("ro_b7r_census", MILESTONES / "box7-loss-reason-evidence/census.py")
    found += [(f"demo/box7-loss-reason/{k.removeprefix('targeted/')}", list(a), False) for k, a in b7.targeted_starts()]

    # line10-both-questions (v121): its targeted starts and the
    # blocked-cause-named synthetic personas (also blocked-cause-decided's).
    l10 = rr._module("ro_l10_census", MILESTONES / "line10-both-questions-evidence/census.py")
    l10_core = rr.resolve_core(l10.CORE)
    found += [(f"demo/line10-both-questions/{k.removeprefix('targeted/')}", list(a), False)
              for k, a in l10.targeted_starts(l10_core)]
    found += [(f"demo/blocked-cause-named/{k.removeprefix('synthetic/')}", list(a), False)
              for k, a in l10.prior_starts(l10_core)]

    for name, source in (("coverage", coverage_lists), ("eic", eic_lists), ("sch8812-line2b", sch8812_lists),
                         ("ctc-presentation", ctc_presentation_lists)):
        try:
            found += source()
        except Exception as exc:  # noqa: BLE001 - a source that cannot build is reported, not fatal
            print(f"demo source {name} failed: {type(exc).__name__}: {_mask(str(exc))[:200]}", flush=True)

    try:
        from tests import evidence_loader

        owner = evidence_loader.current_owner()
        if owner:
            evidence_loader.release(owner)
    except (ImportError, AttributeError):
        pass
    return found


def coverage_lists() -> list[tuple[str, Acts, bool]]:
    """Complete returns that reach the bottom line, one per form family.

    Built like the blocked-cause-named personas (complete for core v117 with
    the sale harness's standard answers, which answer the bottom-line questions), with the
    1099-K family closed so lines 25b to 37 can publish, at several amounts
    and with and without estimated payments.
    """
    import copy

    from tests import test_w2g_gambling as w2g
    from tests.helpers import current_core_returns as ccr
    from tests.test_form_1099_k_income import _splice_many
    from tools import recorded_replay as rr

    h = rr._get_harness()
    probe = rr._module("ro_inventory_probe", MILESTONES / "sale-block-explanations-evidence/inventory_probe.py")
    core = rr.resolve_core("v117")

    def complete(acts: Acts) -> Acts:
        acts = copy.deepcopy(acts)
        for name in h.OPEN_BUNDLES:
            h.adopt(acts, name)
        for kind in ("noncovered", "no1099b", "codeb"):
            for term in h.TERMS:
                for scalar in (None, *h.SALE_KINDS[kind]["kinds"]):
                    fam = h.family_id(kind, term, scalar)
                    h._add(acts, "horizon-genesis", {
                        "family": {"id": fam, "version": h.SALE_KINDS[kind]["version"]},
                        "scope": {"tax-year": h.YEAR, "subject": "demo.primary"},
                        "horizon_id": f"demo.cov.{fam.removeprefix('tax.us.2025.')}.h0",
                    })
        acts = h.answer(h.renumber(acts), **h.honest(set()))
        return list(probe.add_standard_answers(acts, core, h, ccr, has_1099b=False, tag="cov"))

    def base(wages: float = 50000.0) -> Acts:
        acts: Acts = json.loads(json.dumps(ccr.base_return()))
        if wages != 50000.0:
            for act in acts:
                finding = (act.get("payload") or {}).get("finding") or \
                    ((act.get("payload") or {}).get("member") or {}).get("finding") or {}
                if str(finding.get("fact_id", "")).startswith("tax.us.2025.w2.box1-wages|"):
                    finding["value"] = wages
        return acts

    people: dict[str, Acts] = {
        "wages-30000": base(30000.0),
        "wages-50000": base(),
        "wages-120000": base(120000.0),
        "mortgage-8400": ccr.add_mortgage_itemizer(base(), 8400.0),
        "mortgage-24000": ccr.add_mortgage_itemizer(base(120000.0), 24000.0),
        "student-loan-600": ccr.add_student_loan_interest_1098e(base(), [600.0]),
        "student-loan-2500": ccr.add_student_loan_interest_1098e(base(30000.0), [2500.0]),
        "w2g-6000": ccr.add_gambling_losses(w2g._w2g_return([(6000.0, 1440.0)]), [2000.0]),
        "w2g-12000": w2g._w2g_return([(12000.0, 2880.0), (1500.0, 0.0)]),
        "foreign-tax-30": ccr.add_foreign_tax_1099div(base(), [30.0]),
        "tax-exempt-interest-120": ccr.add_tax_exempt_interest_1099int(base(), [120.0]),
        "children-3": ccr.part_ii_b_return(box4=300.0, box6=200.0),
        "children-1": ccr.part_ii_b_return(box4=0.0, box6=0.0, wages=30000.0, children=1),
        "children-2": ccr.part_ii_b_return(box4=500.0, box6=300.0, wages=60000.0, children=2),
        "f1099k-box4-50": _splice_many(base(), statements=[(0.0, None)]),
        "f1099k-two-statements": _splice_many(base(), statements=[(0.0, None), (0.0, None)]),
    }
    found: list[tuple[str, Acts, bool]] = []
    for name, acts in people.items():
        if not name.startswith("f1099k"):
            acts = _splice_many(acts, statements=[], closed=True)
        done = complete(acts)
        found.append((f"demo/coverage/{name}", done, True))
        estimated = json.loads(json.dumps(done))
        for act in estimated:
            finding = (act.get("payload") or {}).get("finding") or {}
            if finding.get("id") == "demo.t2.estimated":
                finding["value"] = 3000.0
        if estimated != done:
            found.append((f"demo/coverage/{name}/estimated-3000", estimated, True))
    return found


def eic_lists() -> list[tuple[str, Acts, bool]]:
    """Earned income credit returns of the EIC census probe (head of household
    with a child at several earnings, and the claimable-as-dependent cases)."""
    from tools import recorded_replay as rr

    probe = rr._module("ro_eicq_probe", MILESTONES / "eic-answer-questions-evidence/probe.py")
    keys = [key for key in probe.base.KEYS]
    keys += ["single/none/7000", "mfj/none/16000"]
    found: list[tuple[str, Acts, bool]] = []
    for key in keys:
        try:
            found.append((f"demo/eic/{key}", list(probe.build(key, "-")), True))
        except Exception as exc:  # noqa: BLE001 - a key this probe cannot build is reported
            print(f"eic {key} failed: {type(exc).__name__}", flush=True)
    return found


def sch8812_lists() -> list[tuple[str, Acts, bool]]:
    """Schedule 8812 line 2b controls (every template, the explicit answers)."""
    from tools import recorded_replay as rr

    probe = rr._module("ro_sch8812_probe", MILESTONES / "sch8812-line2b-evidence/probe.py")
    found: list[tuple[str, Acts, bool]] = []
    for name, case in sorted(probe.cases().items()):
        if not any(tag in name for tag in ("explicit-absent-wins", "eic-proves", "neither-answered", "exclusion-only")):
            continue
        acts = case[0] if isinstance(case, tuple) else case
        found.append((f"demo/sch8812-line2b/{name}", list(acts), True))
    return found


def ctc_presentation_lists() -> list[tuple[str, Acts, bool]]:
    """The child tax credit and dependent tie-breaker presentation returns."""
    from tests import test_child_tax_credit_presentation as ctc
    from tests import test_dtb_presentation as dtb

    def person(acts: Any) -> Acts:
        # These tests adopt the core they were written for; the reference
        # adopts the current core, so their own adoption is left out.
        return [act for act in json.loads(json.dumps(acts)) if act["kind"] != "package-adoption"]

    return [
        ("demo/ctc/joint-two-children", person(ctc._acts_joint_two_children()), True),
        ("demo/ctc/hoh-one-child-and-unclaimed-17", person(ctc._acts_hoh_one_child_and_unclaimed_17()), True),
        ("demo/dtb/single-parent-wins", person(dtb._acts_single_parent_wins()), True),
        ("demo/dtb/single-grandparent-loses", person(dtb._acts_single_grandparent_loses()), True),
    ]


def corpus() -> list[tuple[str, Acts, bool]]:
    from tools import recorded_replay as rr

    lists = [(f"recorded/{key}", list(acts), True) for key, acts in rr.recorded_lists()]
    if len(lists) != 775:
        raise ValueError(f"expected 775 recorded lists, found {len(lists)}")
    seen = {digest(acts) for _, acts, _ in lists}
    for key, acts, migrate in demo_lists():
        if digest(acts) not in seen:
            seen.add(digest(acts))
            lists.append((key, acts, migrate))
    return lists


def digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _scratch_name(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()[:20] + ".json"


HORIZON_KEY = re.compile(r"(?:^|[|,])family-horizon=([^,]+)")


def person_acts(prepared: Acts) -> Json:
    """The version-free person acts of a list prepared for the source core.

    Projects the prepared list, keeps the current findings and rebuilds the
    record from them: entities as recorded; per current horizon chain of a
    family the current package still has, a genesis and one member
    transition per current member, ending at the recorded current horizon
    id (closure facts key on it); every other current finding as a plain
    assertion. Bundle adoptions, package adoption, family handovers,
    retractions, withdrawn members, displaced corrections and anything on a
    retired family or fact type are left out; ``materialize`` adds the
    current tree's bundles and adoption back. Acts keep their recorded order;
    an assertion keyed on a horizon waits until that horizon exists.
    """
    from packages.kernel.currency import compute_currency
    from packages.kernel.findings import companion_registry_for_package, project
    from tools.sale_amounts_migration import registry

    core_id = f"tax.us.2025.package.{PACKAGE_STEM}"
    state = project(tuple(prepared), companion_registry_for_package(registry(), (core_id, SOURCE_CORE)))
    current = compute_currency(state).current_finding_ids
    package_bundles = _member_versions("fact-type-bundle")
    families = _member_versions("source-family")

    bundles: list[str] = []
    origin: dict[str, int] = {}  # finding id -> position of the act that recorded it
    member_of: dict[str, tuple[str, Json, int]] = {}  # fact id -> family id, scope, transition position
    genesis_at: dict[tuple[str, str], int] = {}
    entities: list[tuple[int, Json]] = []
    supports: dict[str, tuple[int, Json]] = {}  # evidence or contribution id -> its act
    for position, act in enumerate(prepared):
        kind, payload = act["kind"], act["payload"]
        if kind == "bundle-adoption":
            bundle_id = payload["bundle"]["id"]
            if bundle_id in package_bundles and bundle_id not in bundles:
                bundles.append(bundle_id)
        elif kind == "assertion":
            origin[payload["finding"]["id"]] = position
        elif kind == "member-transition" and payload["member"]["action"] in ("assert", "reclassify"):
            finding = payload["member"]["finding"]
            origin[finding["id"]] = position
            member_of[finding["fact_id"]] = (payload["family"]["id"], payload["scope"], position)
        elif kind == "horizon-genesis":
            genesis_at.setdefault((payload["family"]["id"], json.dumps(payload["scope"], sort_keys=True)), position)
        elif kind == "entity-introduced":
            entities.append((position, {"act_id": act["act_id"], "kind": kind, "payload": payload}))
        elif kind == "evidence-submitted":
            supports[payload["evidence"]["id"]] = (position, {"act_id": act["act_id"], "kind": kind, "payload": payload})
        elif kind == "contribution":
            supports[payload["contribution"]["id"]] = (position, {"act_id": act["act_id"], "kind": kind, "payload": payload})

    plan: list[tuple[float, int, Json]] = [(float(p), 0, a) for p, a in entities]
    created_at: dict[str, float] = {}
    kept: set[str] = set()
    for (family_id, _version, scope_items), final in sorted(state.horizon_state.current_by_chain.items()):
        if family_id not in families:
            continue
        scope = dict(scope_items)
        chain = (family_id, json.dumps(scope, sort_keys=True))
        members = sorted(
            (member_of[f["fact_id"]][2], fid, f) for fid, f in state.findings.items()
            if fid in current and f["fact_id"] in member_of
            and member_of[f["fact_id"]][:2] == (family_id, scope)
        )
        ids = [f"{final}.rebuilt.{i}" for i in range(len(members))] + [final]
        start = float(genesis_at.get(chain, members[0][0] if members else 0))
        plan.append((start, 1, {"act_id": f"{ids[0]}.genesis", "kind": "horizon-genesis", "payload": {
            "family": {"id": family_id}, "scope": scope, "horizon_id": ids[0]}}))
        created_at[ids[0]] = start
        for index, (position, fid, finding) in enumerate(members):
            at = max(float(position), start)
            plan.append((at, 2, {"act_id": f"{ids[index + 1]}.member", "kind": "member-transition", "payload": {
                "family": {"id": family_id}, "scope": scope,
                "member": {"action": "assert", "finding": finding.to_json()},
                "successor": {"id": ids[index + 1], "predecessor": ids[index]}}}))
            created_at[ids[index + 1]] = at
            kept.add(fid)

    dropped: dict[str, int] = {}
    for fid in sorted(current - kept, key=lambda f: origin.get(f, -1)):
        finding = state.findings[fid]
        if fid not in origin:
            dropped["not recorded by an assertion"] = dropped.get("not recorded by an assertion", 0) + 1
            continue
        if finding["fact_id"] in member_of:
            dropped["member of a retired family"] = dropped.get("member of a retired family", 0) + 1
            continue
        at = float(origin[fid])
        horizon = HORIZON_KEY.search(finding["fact_id"])
        if horizon:
            if horizon.group(1) not in created_at:
                dropped["keyed on a retired horizon"] = dropped.get("keyed on a retired horizon", 0) + 1
                continue
            at = max(at, created_at[horizon.group(1)] + 0.5)
        plan.append((at, 3, {"act_id": f"{fid}.assert", "kind": "assertion", "payload": {"finding": finding.to_json()}}))
    # Evidence and contributions the kept findings name (or a kept
    # contribution names) stay at their recorded positions.
    wanted: set[str] = set()
    for _, _, act in plan:
        finding = act["payload"].get("finding") or (act["payload"].get("member") or {}).get("finding") or {}
        wanted.update(finding.get("evidence_ids") or ())
        if finding.get("contribution_id"):
            wanted.add(finding["contribution_id"])
    for ident in list(wanted):
        if ident in supports and supports[ident][1]["kind"] == "contribution":
            wanted.add(supports[ident][1]["payload"]["contribution"].get("evidence_id", ""))
    for ident in sorted(wanted & supports.keys(), key=lambda i: supports[i][0]):
        position, act = supports[ident]
        plan.append((float(position), 0, act))
    plan.sort(key=lambda item: (item[0], item[1]))
    return {"bundles": bundles, "acts": [act for _, _, act in plan], "dropped": dropped}


def _answer_f1099k_box4(key: str, prepared: Acts) -> Acts:
    """Close the Form 1099-K box 4 family (with box 4 amounts for the 1099-K
    returns) through the product's own durable writers, so line 25b and the
    lines after it can publish."""
    from packages.kernel.act_log import ActLog
    from packages.tax.f1099k_statement_recording import close_f1099k_box4_durably, record_f1099k_box4_durably
    from tools.sale_amounts_migration import registry

    with tempfile.TemporaryDirectory() as tmp:
        log = ActLog(Path(tmp) / "acts.jsonl", registry())
        package_act, = (act for act in prepared if act["kind"] == "package-adoption")
        ordered = [package_act, *(act for act in prepared if act is not package_act)]
        ordered = [{**act, "committed_against": index} for index, act in enumerate(ordered)]
        log.append_batch(ordered, expected_revision=0)

        def provenance(note: str) -> Json:
            return {"submission_id": f"demo.reference.{note}", "actor": SCOPE_USER,
                    "at": "2026-12-02T12:00:00Z", "expected_revision": log.read().revision}

        if "f1099k-box4-50" in key:
            record_f1099k_box4_durably(log, log.registry, amounts=[(
                {"payer": "demo.platform.a", "statement": "demo.stmt.a", "tax-year": "2025"}, 50.0,
            )], **provenance("box4"))
        if "f1099k-two-statements" in key:
            record_f1099k_box4_durably(log, log.registry, amounts=[
                ({"payer": "demo.platform.a", "statement": "demo.stmt.a", "tax-year": "2025"}, 25.0),
                ({"payer": "demo.platform.b", "statement": "demo.stmt.b", "tax-year": "2025"}, 0.0),
            ], **provenance("box4"))
        close_f1099k_box4_durably(log, log.registry, **provenance("box4-closed"))
        return [dict(act) for act in log.read().acts]


def build_one(key: str, acts: Acts, migrate: bool, out_dir: str) -> str:
    """Migrate, prepare for the current core, run, and save to the scratch dir."""
    from tools import recorded_replay as rr
    from tools.sale_amounts_migration import migrate_recorded_acts

    out = Path(out_dir) / _scratch_name(key)
    if out.exists():
        return key
    result: Json = {"key": key}
    try:
        stage = "migration"
        migrated = migrate_recorded_acts(acts) if migrate else acts
        stage = "preparation"
        core = rr.resolve_core(SOURCE_CORE)
        harness = rr._get_harness()
        with harness.loader_entries(core):
            prepared = rr.prepare_replay_acts(core, migrated, RUN_ID, harness=harness)
        if key.startswith("demo/coverage/"):
            stage = "form 1099-K box 4 answers"
            prepared = _answer_f1099k_box4(key, prepared)
    except Exception as exc:  # noqa: BLE001 - recorded as an exclusion with its reason
        result["excluded"] = {"stage": stage, "error": type(exc).__name__, "message": _mask(str(exc))[:400]}
    else:
        saved = run_saved(prepared)
        # The raw output stays in scratch so assemble can re-normalize.
        _dump_gz(out.with_suffix(".saved.json.gz"), saved)
        result["acts"] = prepared
        result["record"] = normalize(saved)
        result["row_keys"] = sorted({k for row in (saved.get("report") or {}).get("dispositions") or [] for k in row})
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(result), encoding="utf-8")
    tmp.replace(out)
    return key


def build(scratch: Path, workers: int) -> None:
    scratch.mkdir(parents=True, exist_ok=True)
    started = time.time()
    lists = corpus()
    (scratch / "keys.json").write_text(json.dumps([k for k, _, _ in lists]), encoding="utf-8")
    print(f"corpus: {len(lists)} lists in {time.time() - started:.0f}s", flush=True)
    out_dir = scratch / "lists"
    out_dir.mkdir(exist_ok=True)
    pending = [item for item in lists if not (out_dir / _scratch_name(item[0])).exists()]
    ctx = multiprocessing.get_context("spawn")
    with concurrent.futures.ProcessPoolExecutor(max_workers=workers, mp_context=ctx) as pool:
        futures = [pool.submit(build_one, key, acts, migrate, str(out_dir)) for key, acts, migrate in pending]
        for done, future in enumerate(concurrent.futures.as_completed(futures), 1):
            future.result()
            if done % 25 == 0 or done == len(futures):
                print(f"[{done}/{len(futures)}] {time.time() - started:.0f}s", flush=True)


def _person_one(path: str) -> Json:
    return person_acts(json.loads(Path(path).read_text(encoding="utf-8"))["acts"])


def assemble(scratch: Path, workers: int) -> None:
    """Write the fixtures: version-free inputs, records from the prepared runs."""
    keys = json.loads((scratch / "keys.json").read_text(encoding="utf-8"))
    results: dict[str, Json] = {}
    excluded: dict[str, Json] = {}
    row_keys: set[str] = set()
    for key in keys:
        result = json.loads((scratch / "lists" / _scratch_name(key)).read_text(encoding="utf-8"))
        if "excluded" in result:
            excluded[key] = result["excluded"]
            continue
        row_keys.update(result["row_keys"])
        raw = scratch / "lists" / _scratch_name(key).replace(".json", ".saved.json.gz")
        results[key] = normalize(_load_gz(raw))
    ctx = multiprocessing.get_context("spawn")
    with concurrent.futures.ProcessPoolExecutor(max_workers=workers, mp_context=ctx) as pool_exec:
        people = dict(zip(results, pool_exec.map(
            _person_one, [str(scratch / "lists" / _scratch_name(key)) for key in results], chunksize=8,
        )))
    pool: list[Json] = []
    index: dict[str, int] = {}
    lists: dict[str, Json] = {}
    dropped: dict[str, int] = {}
    for key, person in people.items():
        refs = []
        for act in person["acts"]:
            d = digest(act)
            if d not in index:
                index[d] = len(pool)
                pool.append(act)
            refs.append(index[d])
        lists[key] = {"bundles": person["bundles"], "acts": refs}
        for reason, count in person["dropped"].items():
            dropped[reason] = dropped.get(reason, 0) + count
    FIXTURES.mkdir(parents=True, exist_ok=True)
    _dump_xz(INPUTS, {"format": INPUT_FORMAT, "pool": pool, "lists": lists})
    _dump_xz(RECORDS, {"format": RECORD_FORMAT, "records": results})
    EXCLUDED.write_text(json.dumps({"excluded": excluded}, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    outcomes: dict[str, int] = {}
    for record in results.values():
        outcomes[str(record["outcome"])] = outcomes.get(str(record["outcome"]), 0) + 1
    print(json.dumps({
        "lists": len(keys), "kept": len(results), "excluded": len(excluded), "outcomes": outcomes,
        "distinct_acts": len(pool), "report_row_keys": sorted(row_keys), "dropped_findings": dropped,
        "inputs_bytes": INPUTS.stat().st_size, "records_bytes": RECORDS.stat().st_size,
    }, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    b = sub.add_parser("build")
    b.add_argument("--scratch", type=Path, required=True)
    b.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    a = sub.add_parser("assemble")
    a.add_argument("--scratch", type=Path, required=True)
    a.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    c = sub.add_parser("compare")
    c.add_argument("--workers", type=int, default=None)
    c.add_argument("--only", default="*", help="fnmatch glob over list keys")
    s = sub.add_parser("show")
    s.add_argument("key")
    args = parser.parse_args()
    if args.command == "build":
        build(args.scratch, args.workers)
    elif args.command == "assemble":
        assemble(args.scratch, args.workers)
    elif args.command == "show":
        print(json.dumps(load_records()[args.key], indent=1, sort_keys=True))
    else:
        started = time.time()
        keys = [key for key in sorted(load_records()) if fnmatchcase(key, args.only)]
        diffs, count = compare(keys, args.workers)
        unexpected, unused = classify(diffs, load_allowed())
        if args.only != "*":
            unused = []  # an entry for a list this run skipped is not stale
        print(f"{count} lists compared in {time.time() - started:.0f}s")
        report = format_report(unexpected, unused)
        print(report or "no unexpected differences")
        sys.exit(1 if report else 0)


if __name__ == "__main__":
    main()
