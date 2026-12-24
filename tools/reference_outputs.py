"""Replay the committed version-free corpus on the current publication.

Compare before refreshing reviewed differences. Add synthetic demo lists
from prepared acts. See tests/fixtures/reference_outputs/README.md.
"""

from __future__ import annotations

import argparse
import copy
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


_POSTURE_BUNDLE_ID = "tax.us.2025.workspace-posture.vocabulary"
_CORPUS_SETTINGS: Json = {
    "tax.us.2025.posture.ordinary-defaults": {
        "default": "off",
        "overrides": [
            {"scope": "f1098-statement", "value": "on"},
            {"scope": "f1099k-statement", "value": "on"},
            {"scope": "itemized-deductions", "value": "on"},
        ],
    },
    "tax.us.2025.posture.source-completeness": {"default": "off", "overrides": []},
}


def materialize(person: Mapping[str, Any], *, record_settings: bool = True) -> Acts:
    """A runnable act list from version-free person acts and the current tree.

    Adds one bundle adoption per named bundle (the current package's version
    and body), fills every family pin with the current package's family
    version, numbers the envelopes, records the corpus's assumption settings for any
    setting the list does not record itself, and appends the adoption of the
    current package and release.

    The corpus settings assume a few topics and treat no document family as
    complete, so the records keep showing what each return waits for. The
    package now assumes everything it can by default; pass
    ``record_settings=False`` to run a list that way.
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
    recorded: set[str] = set()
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
            fact_id = str(finding.get("fact_id") or "")
            recorded.add(fact_id.partition("|")[0])
        append(act["act_id"], act["kind"], payload)
    settings = {name: value for name, value in _CORPUS_SETTINGS.items() if name not in recorded}
    if record_settings and settings:
        if _POSTURE_BUNDLE_ID not in person["bundles"]:
            append("demo.reference.posture.bundle", "bundle-adoption", {"bundle": bundle_body(_POSTURE_BUNDLE_ID)})
        for name, value in settings.items():
            slug = name.rpartition(".")[2]
            append(f"demo.reference.posture.{slug}", "assertion", {"finding": {
                "schema": finding_schema, "id": f"demo.reference.posture.{slug}.finding",
                "fact_id": f"{name}|tax-year=2025", "value": value, "basis": "attested", "evidence_ids": [],
            }})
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


def _write_fixtures(outputs: Mapping[Path, Any]) -> None:
    """Stage every canonical xz file before replacing any destination."""
    staged: dict[Path, Path] = {}
    try:
        for path, value in outputs.items():
            raw = json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
                staged[path] = Path(tmp.name)
                tmp.write(lzma.compress(raw, preset=9 | lzma.PRESET_EXTREME))
            if path.exists():
                staged[path].chmod(path.stat().st_mode & 0o777)
        for path, source in staged.items():
            os.replace(source, path)
    finally:
        for source in staged.values():
            source.unlink(missing_ok=True)


def _dump_xz(path: Path, value: Any) -> None:
    _write_fixtures({path: value})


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


CLASSES = ("producer move", "retired", "added", "dependency change", "value change")
FIELDS = {
    "rows": {*ROW_FIELDS, "depends_on", "missing", "value"},
    "publications": {"depends_on", "origin", "value"},
    "lines": {"disposition", "value", "codes"},
    "attachments": {"disposition", "codes"},
}


def _moves(before: Json, after: Json) -> set[str]:
    """Pair equal whole rows once each, within this list only."""
    added: dict[str, list[str]] = {}
    for key in sorted(after.keys() - before.keys()):
        if after[key].get("symbol"):
            added.setdefault(digest(after[key]), []).append(key)
    moved: set[str] = set()
    for key in sorted(before.keys() - after.keys()):
        matches = added.get(digest(before[key]))
        if matches:
            moved.update((key, matches.pop()))
    return moved


def _dependency_only(diff: Json, names: set[str]) -> bool:
    old, new = diff["expected"] or [], diff["actual"] or []
    changed = set(old) ^ set(new)
    if not changed or len(old) != len(set(old)) or len(new) != len(set(new)):
        return False
    # A pin is origin:id, with generated findings named finding~symbol.
    def declared(pin: str) -> bool:
        ident = pin.partition(":")[2] if diff["path"].endswith("/depends_on") else pin
        return pin in names or ident in names or ident.removeprefix("finding~") in names

    return all(declared(pin) for pin in changed)


def classify_paths(before: Json, after: Json, diffs: list[Json], declarations: dict[str, set[str]]) -> None:
    """Annotate every changed path or reject an unknown record shape."""
    moved = _moves(before.get("rows", {}), after.get("rows", {}))
    names = set().union(*declarations.values())
    for diff in diffs:
        path = diff["path"]
        top, _, rest = path.partition("/")
        ident, _, field = rest.rpartition("/")
        rule = ident.partition("|")[0] if top == "rows" else ident
        category = "value change"
        if top in FIELDS:
            if top == "publications" and not ident and rest:
                ident = rule = rest  # multiset of publications
            elif not ident or field not in FIELDS[top]:
                raise ValueError(f"unclassified path: {path}")
            if top == "rows" and ident in moved:
                category = "producer move"
            elif top in ("rows", "publications"):
                if ident not in after.get(top, {}) and rule in declarations["retired"]:
                    category = "retired"
                elif ident not in before.get(top, {}) and rule in declarations["added"]:
                    category = "added"
                elif (ident in before.get(top, {}) and ident in after.get(top, {})
                      and field in ("depends_on", "missing") and _dependency_only(diff, names)):
                    category = "dependency change"
        elif not (path in ("outcome", "error", "reason") or (top == "run" and rest in RUN_FIELDS)):
            raise ValueError(f"unclassified path: {path}")
        diff.update(category=category, rule=rule or path)


def summary(diffs: Mapping[str, list[Json]]) -> Json:
    counts: dict[str, dict[str, int]] = {category: {} for category in CLASSES}
    details = []
    for key in sorted(diffs):
        for diff in diffs[key]:
            category = diff.get("category")
            if category not in CLASSES:
                raise ValueError(f"unclassified path: {diff['path']}")
            group = counts[category]
            rule = diff["rule"]
            group[rule] = group.get(rule, 0) + 1
            if category in ("dependency change", "value change"):
                details.append({"list": key, **diff})
    return {"paths_by_rule": counts, "details": details}


def _compare_one(key: str, person: Json, expected: Json,
                 declarations: dict[str, set[str]] | None) -> tuple[str, list[Json]]:
    actual = _rerun(person)
    found = diff_records(expected, actual)
    if declarations is not None and found:
        classify_paths(expected, actual, found, declarations)
    return key, found


def compare(keys: Sequence[str] | None = None, workers: int | None = None,
            declarations: dict[str, set[str]] | None = None) -> tuple[dict[str, list[Json]], int]:
    """Run the committed inputs and diff each record. Returns diffs and lists run."""
    inputs = load_inputs()
    records = load_records()
    if inputs.keys() != records.keys():
        raise ValueError("reference inputs and records name different lists")
    chosen = sorted(records) if keys is None else list(keys)
    diffs: dict[str, list[Json]] = {}
    if workers == 1 or len(chosen) <= 1:
        for key in chosen:
            _, found = _compare_one(key, inputs[key], records[key], declarations)
            if found:
                diffs[key] = found
        return diffs, len(chosen)
    count = workers or max(1, (os.cpu_count() or 2) - 1)
    ctx = multiprocessing.get_context("spawn")
    with concurrent.futures.ProcessPoolExecutor(max_workers=count, mp_context=ctx) as pool:
        futures = [pool.submit(_compare_one, key, inputs[key], records[key], declarations) for key in chosen]
        for future in concurrent.futures.as_completed(futures):
            key, found = future.result()
            if found:
                diffs[key] = found
    return diffs, len(chosen)


# --------------------------------------------------------------------------
# Generation from committed person acts
# --------------------------------------------------------------------------


def corpus() -> dict[str, Json]:
    return load_inputs(INPUTS)


def _rerun(person: Json) -> Json:
    return record_for(materialize(person))


def refresh(workers: int) -> None:
    people = corpus()
    if people.keys() != load_records(RECORDS).keys():
        raise ValueError("reference inputs and records name different lists")
    if workers == 1:
        records = {key: _rerun(person) for key, person in people.items()}
    else:
        with concurrent.futures.ProcessPoolExecutor(
            max_workers=workers, mp_context=multiprocessing.get_context("spawn")
        ) as executor:
            records = dict(zip(people, executor.map(_rerun, people.values())))
    _dump_xz(RECORDS, {"format": RECORD_FORMAT, "records": records})
    print(f"refreshed {len(records)} lists")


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
    state = project(tuple(prepared), companion_registry_for_package(registry(), (core_id, current_package()["version"])))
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


def build_one(key: str, person: Json, out_dir: str) -> str:
    out = Path(out_dir) / _scratch_name(key)
    if out.exists():
        return key
    saved = run_saved(materialize(person))
    _dump_gz(out.with_suffix(".saved.json.gz"), saved)
    result = {"key": key, "person": person}
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(result), encoding="utf-8")
    tmp.replace(out)
    return key


def build(scratch: Path, workers: int) -> None:
    scratch.mkdir(parents=True, exist_ok=True)
    started = time.time()
    lists = corpus()
    (scratch / "keys.json").write_text(json.dumps(list(lists)), encoding="utf-8")
    print(f"corpus: {len(lists)} lists in {time.time() - started:.0f}s", flush=True)
    out_dir = scratch / "lists"
    out_dir.mkdir(exist_ok=True)
    pending = [key for key in lists if not (out_dir / _scratch_name(key)).exists()]
    ctx = multiprocessing.get_context("spawn")
    with concurrent.futures.ProcessPoolExecutor(max_workers=workers, mp_context=ctx) as pool:
        futures = [pool.submit(build_one, key, lists[key], str(out_dir)) for key in pending]
        for done, future in enumerate(concurrent.futures.as_completed(futures), 1):
            future.result()
            if done % 25 == 0 or done == len(futures):
                print(f"[{done}/{len(futures)}] {time.time() - started:.0f}s", flush=True)


def assemble(scratch: Path) -> None:
    """Re-normalize scratch runs without changing inputs or historical exclusions."""
    keys = json.loads((scratch / "keys.json").read_bytes())
    if set(keys) != corpus().keys():
        raise ValueError("scratch lists do not match committed inputs")
    records = {}
    for key in keys:
        path = scratch / "lists" / _scratch_name(key)
        records[key] = normalize(_load_gz(path.with_suffix(".saved.json.gz")))
    _dump_xz(RECORDS, {"format": RECORD_FORMAT, "records": records})


def _qualified_dividends(acts: Acts) -> None:
    """Populate dividends and zero withholding on the wages return's existing 1099-DIV statement."""
    for box, name, amount in (
        ("1a", "box1a-ordinary", 1000), ("1b", "box1b-qualified", 600), ("b4", "box4-withholding", 0),
    ):
        family = f"tax.us.2025.f1099div.{box}"
        genesis = next(a["payload"] for a in acts if a["kind"] == "horizon-genesis"
                       and a["payload"]["family"]["id"] == family)
        ident = f"demo.coverage.div{box}"
        closure = next(a for a in acts if a["kind"] == "assertion"
                       and a["payload"]["finding"]["fact_id"].startswith(f"{family}.source-closure|"))
        acts.remove(closure)
        closure["payload"]["finding"]["fact_id"] = (
            f"{family}.source-closure|family-horizon={ident}.h1,tax-year=2025")
        acts.append({"act_id": f"{ident}.member", "kind": "member-transition", "payload": {
            "family": genesis["family"], "scope": genesis["scope"],
            "successor": {"id": f"{ident}.h1", "predecessor": genesis["horizon_id"]},
            "member": {"action": "assert", "finding": {
                "id": ident, "basis": "attested", "evidence_ids": [], "value": amount,
                "fact_id": (f"tax.us.2025.f1099div.{name}|payer=demo.cgd.t2.payer,"
                            "statement=demo.cgd.t2.stmt,tax-year=2025"),
            }},
        }})
        acts.append(closure)


def coverage_demos() -> dict[str, Acts]:
    """Build the Stage 2B dividend and age/blindness returns for add."""
    base = load_inputs()["demo/coverage/wages-120000"]

    def build(*yes: str, joint: bool = False, dividends: bool = False) -> Acts:
        person = copy.deepcopy(base)
        acts = person["acts"]
        answers = {a["payload"]["finding"]["fact_id"]: a["payload"]["finding"]
                   for a in acts if a["kind"] == "assertion"}

        def assert_answer(name: str, value: bool | str) -> None:
            fact = f"tax.us.2025.{name}|tax-year=2025"
            finding: Json = {"id": f"demo.coverage.{name}", "fact_id": fact,
                       "value": value, "basis": "attested", "evidence_ids": []}
            acts.append({"act_id": f"demo.coverage.{name}.assert", "kind": "assertion",
                         "payload": {"finding": finding}})

        if joint:
            answers["tax.us.2025.filing-status|tax-year=2025"]["value"] = "married_filing_jointly"
            for name in ("spouse-over-65", "spouse-blind"):
                assert_answer(name, name in yes)
        for name in yes:
            if name.startswith("taxpayer-"):
                answers[f"tax.us.2025.{name}|tax-year=2025"]["value"] = True
            if name.endswith("-over-65"):
                who = name.split("-")[0]
                assert_answer(f"senior-deduction.{who}-valid-ssn", "yes")
        if dividends:
            _qualified_dividends(acts)
        return materialize(person)

    return {
        "demo/coverage/qualified-dividends-single": build(dividends=True),
        "demo/coverage/qualified-dividends-joint": build(joint=True, dividends=True),
        "demo/coverage/age65-single": build("taxpayer-over-65"),
        "demo/coverage/blind-single": build("taxpayer-blind"),
        "demo/coverage/spouse-age65-joint": build("spouse-over-65", joint=True),
        "demo/coverage/spouse-blind-joint": build("spouse-blind", joint=True),
        "demo/coverage/both-age65-blind-joint": build(
            "taxpayer-over-65", "taxpayer-blind", "spouse-over-65", "spouse-blind", joint=True),
    }


def add(demos: Mapping[str, Acts]) -> None:
    inputs = _load_xz(INPUTS)
    records = load_records(RECORDS)
    pool, lists = inputs["pool"], inputs["lists"]
    if inputs["format"] != INPUT_FORMAT or lists.keys() != records.keys():
        raise ValueError("invalid reference inputs or mismatched records")
    index = {digest(act): i for i, act in enumerate(pool)}
    for key, acts in demos.items():
        if not key.startswith("demo/") or key in lists:
            raise ValueError(f"expected a new demo/ key: {key}")
        person = person_acts(acts)
        records[key] = _rerun(person)
        refs = []
        for act in person["acts"]:
            d = digest(act)
            if d not in index:
                index[d] = len(pool)
                pool.append(act)
            refs.append(index[d])
        lists[key] = {"bundles": person["bundles"], "acts": refs}
    _write_fixtures({INPUTS: inputs, RECORDS: {"format": RECORD_FORMAT, "records": records}})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    b = sub.add_parser("build")
    b.add_argument("--scratch", type=Path, required=True)
    b.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    a = sub.add_parser("assemble")
    a.add_argument("--scratch", type=Path, required=True)
    r = sub.add_parser("refresh")
    r.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    sub.add_parser("add").add_argument("demos", type=Path, help="JSON object mapping demo/ keys to prepared acts")
    c = sub.add_parser("compare")
    c.add_argument("--workers", type=int, default=None)
    c.add_argument("--summary", action="store_true")
    for name in ("retired", "added", "pinned"):
        c.add_argument(f"--{name}", action="append", default=[], help="repeat for each declared name")
    c.add_argument("--only", default="*", help="fnmatch glob over list keys")
    s = sub.add_parser("show")
    s.add_argument("key")
    args = parser.parse_args()
    if args.command == "build":
        build(args.scratch, args.workers)
    elif args.command == "assemble":
        assemble(args.scratch)
    elif args.command == "refresh":
        refresh(args.workers)
    elif args.command == "add":
        add(json.loads(args.demos.read_bytes()))
    elif args.command == "show":
        print(json.dumps(load_records()[args.key], indent=1, sort_keys=True))
    else:
        started = time.time()
        keys = [key for key in sorted(load_records()) if fnmatchcase(key, args.only)]
        declarations = {name: set(getattr(args, name)) for name in ("retired", "added", "pinned")}
        diffs, count = compare(keys, args.workers, declarations if args.summary else None)
        if args.summary:
            print(json.dumps({"lists": count, **summary(diffs)}, indent=2, sort_keys=True))
            return
        unexpected, unused = classify(diffs, load_allowed())
        if args.only != "*":
            unused = []  # an entry for a list this run skipped is not stale
        print(f"{count} lists compared in {time.time() - started:.0f}s")
        report = format_report(unexpected, unused)
        print(report or "no unexpected differences")
        sys.exit(1 if report else 0)


if __name__ == "__main__":
    main()
