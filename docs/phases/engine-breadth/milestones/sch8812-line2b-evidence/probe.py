"""Build and replay the Schedule 8812 line 2b successor."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from contextlib import contextmanager, nullcontext
from copy import deepcopy
from functools import cache
import json
from pathlib import Path
import re
import shutil
import subprocess

from tests.evidence_loader import load
from tools import recorded_replay as rr
from tools.package_successor import generate_to_directory
from tools.required_versus_read import index_content

HERE = Path(__file__).resolve().parent
BASE = rr.resolve_core("v115")
P = "tax.us.2025."
TERRITORY = P + "ctc.no-puerto-rico-or-4563-exclusion"
SSA_TERRITORY = P + "ss-benefits-scope.no-puerto-rico-or-samoa-income"
EIC = P + "eic.no-unsupported-situations"
SSA = P + "ss-benefits-scope.no-form-2555"
SLI = P + "sli-scope.no-form-2555"
ODC = P + "odc.no-form-2555"
AMOUNTS = P + "ctc.sch8812.no-form-2555-line45-or-line50-amount"
SCHEDULE1_EXCLUSION = (
    P + "schedule1-part1-scope.no-sch1-other-income",
    P + "w2g-scope.no-sch1-other-income-except-w2g",
)
SCHEDULE1_DEDUCTION = (
    P + "schedule1-adjustments-scope.no-line25-other-adjustments",
    P + "ss-benefits-scope.no-sch1-line25-other-adjustments",
)
SUM = P + "rule.ctc-sch8812-line-2d"
LINES = {line: P + "ctc.sch8812.line-" + line for line in ("2a", "2b", "2c", "2d", "3")}
TEMPLATES = ("all", "all-joint", "ctc", "odc", "part-ii-b")
QUESTION_2B = ("Were both Form 2555 amounts absent for you and, if filing jointly, your spouse in 2025? "
               "Check line 45 (net foreign earned income and housing exclusions) and line 50 (housing deduction).")
QUESTION_TERRITORY = ("Were excluded Puerto Rico income and amounts on Form 4563 line 15 both absent "
                      "for you and, if filing jointly, your spouse in 2025?")
AMOUNT_REVIEW = ("Your recorded answer says that you or your spouse on a joint return had an amount on "
                 "Form 2555 line 45 or line 50. This calculation does not support those amounts. "
                 "Review your recorded answer and correct it if needed.")
AMOUNT_REVIEW_PROMPT = "Review your recorded answer about Form 2555 amounts."
AMOUNT_REVIEW_ID = P + "answer-explanation.sch8812-line2b-form-2555-amount-present"
QUESTION_ROUTES = {
    "line-2b": (AMOUNTS, QUESTION_2B, P + "input-question.sch8812-line2b-no-form-2555-amounts", "v1"),
    "territorial": (TERRITORY, QUESTION_TERRITORY, P + "input-question.ctc-no-puerto-rico-or-4563-exclusion", "v2"),
}


@cache
def prior():
    return load(HERE.parent / "broad-answers-prove-evidence/probe.py",
                "sch8812_prior_probe", owner="sch8812-line2b-p0")


def read(path: Path):
    return json.loads(path.read_bytes())


def write(path: Path, value) -> None:
    text = json.dumps(value, indent=2, sort_keys=True) + "\n"
    rr._check_no_local_paths(text, path.name)
    path.write_text(text, encoding="utf-8")


def published_versions() -> tuple[list[str], dict[str, int]]:
    paths = subprocess.check_output(
        ["git", "ls-tree", "-r", "--name-only", "github/main", "--",
         str(BASE.content.relative_to(rr.REPO)), str(BASE.releases.relative_to(rr.REPO))],
        text=True, timeout=30).splitlines()
    stem = "published-packages.v"
    registries = [path for path in paths if Path(path).name.startswith(stem)]
    latest = max(registries, key=lambda path: int(Path(path).stem.removeprefix(stem)))
    manifest = json.loads(subprocess.check_output(
        ["git", "show", "github/main:" + latest], timeout=30))
    highest: dict[str, int] = {}
    for row in manifest["citizens"] + manifest["packages"]:
        highest[row["id"]] = max(highest.get(row["id"], 0), int(row["version"][1:]))
    return [Path(path).name for path in paths], highest


def next_filename(stem: str, directories: tuple[Path, ...], remote_names: list[str]) -> str:
    pattern = re.compile(re.escape(stem) + r"\.v(\d+)\.json")
    names = remote_names + [path.name for directory in directories for path in directory.glob(stem + "*.json")]
    return f"v{max((int(match[1]) for name in names if (match := pattern.fullmatch(name))), default=0) + 1}"


def block(fact: str, code: str = "DEPENDENCY_ABSENT") -> dict:
    return {"op": "block", "code": code, "missing": [fact]}


def is_proved(symbol: str) -> dict:
    return {"op": "compare", "cmp": "eq", "left": prior().ref(symbol), "right": 1}


def explicit_zero(fact: str) -> dict:
    pattern = prior()
    return pattern.choose(pattern.same(fact, "yes"), 0, block(fact, "DEPENDENCY_INVALID"))


def amount_bundle() -> dict:
    bundle = read(BASE.content / "ctc-return-questions.bundle.json")
    shape = deepcopy(next(fact for fact in bundle["fact_types"] if fact["id"] == TERRITORY))
    shape.update(id=AMOUNTS, title="No Form 2555 line 45 or 50 amount for either filer on the 2025 return. "
                 "Yes records absence of both amounts; no records that at least one amount is present.")
    return {**bundle, "id": P + "sch8812-line2b-questions.vocabulary",
            "label": "2025 Schedule 8812 line 2b question", "fact_types": [shape]}


def amount_review() -> dict:
    return {"schema": "answer-explanation.v1", "id": AMOUNT_REVIEW_ID, "version": "v1",
            "fact_type": {"id": AMOUNTS, "version": "v1"}, "value": "no", "explanation": AMOUNT_REVIEW}


def build(root: Path) -> dict:
    pattern = prior()
    ref, branch, choose = pattern.ref, pattern.branch, pattern.choose
    root = root.resolve()
    content, releases = root / "content", root / "releases"
    shutil.copytree(BASE.content, content)
    shutil.copytree(BASE.releases, releases)
    package = read(BASE.package_path)
    index = index_content(BASE.content)
    adopted = {row["id"]: row for row in package["members"]}
    local_versions: dict[str, int] = {}
    for ident, version in index:
        if re.fullmatch(r"v\d+", version):
            local_versions[ident] = max(local_versions.get(ident, 0), int(version[1:]))
    remote_names, remote_versions = published_versions()
    versions = {
        "version": next_filename("package.core-calculations", (content,), remote_names),
        "registry": next_filename("published-packages", (content,), remote_names),
        "release_version": next_filename(rr.RELEASE_STEM, (releases,), remote_names),
    }
    members, entrypoints = [], []
    old_sum = index[SUM, adopted[SUM]["version"]][1]
    scope = old_sum["scope"]

    def add(body: dict, role: str, stem: str, *, entrypoint: bool = True) -> None:
        ident = body["id"]
        version = f"v{max(local_versions.get(ident, 0), remote_versions.get(ident, 0)) + 1}"
        body["version"] = version
        target = content / f"{stem}.{version}.json"
        assert not target.exists(), target.name
        write(target, body)
        if ident in adopted:
            members.append({"op": "replace", "old": adopted[ident],
                            "new": {"id": ident, "version": version, "schema": body["schema"], "role": role}})
            old = {"id": ident, "version": adopted[ident]["version"]}
            if old in package["entrypoints"]:
                entrypoints.append({"op": "replace", "old": old, "new": {"id": ident, "version": version}})
        else:
            members.append({"op": "add", "new": {"id": ident, "version": version, "schema": body["schema"], "role": role}})
            if entrypoint:
                entrypoints.append({"op": "add", "value": {"id": ident, "version": version}})

    def add_rule(body: dict) -> None:
        add(body, "computation", body["id"].removeprefix(P))

    territory_q = P + "input-question.ctc-no-puerto-rico-or-4563-exclusion"
    add({**index[territory_q, adopted[territory_q]["version"]][1], "question": QUESTION_TERRITORY},
        "input-question", territory_q.removeprefix(P))
    question_id = P + "input-question.sch8812-line2b-no-form-2555-amounts"
    add({"id": question_id, "schema": "input-question.v1", "question": QUESTION_2B,
         "fact_type": {"id": AMOUNTS, "version": "v1"}}, "input-question", question_id.removeprefix(P))
    add(amount_bundle(), "fact-type-bundle", "sch8812-line2b-questions.bundle", entrypoint=False)
    add(amount_review(), "answer-explanation", AMOUNT_REVIEW_ID.removeprefix(P))

    territorial_source = pattern.SOURCES["ss-puerto-rico"]
    ssa_filed = pattern.Source("ssa-filed", SSA, "no", "The current SSA answer says Form 2555 is being filed.")
    add_rule(pattern.proof_rule(ssa_filed, scope, "safe"))

    def zero_rule(line: str, explicit: str, proofs: tuple[str, ...], proves: dict) -> None:
        symbol = LINES[line]
        rule = pattern.selection_rule(
            symbol, scope, branch("recorded", explicit_zero(explicit), (explicit,), explicit),
            branch("neither", choose(proves, 0, block(explicit)), proofs),
            f"Schedule 8812 line {line}: publish zero only on current evidence of absence. "
            "An explicit line answer takes precedence over other proof.")
        rule["id"] = P + "rule.ctc-sch8812-line-" + line
        rule["citations"] = old_sum["citations"]
        add_rule(rule)

    for line in ("2a", "2c"):
        zero_rule(line, TERRITORY, (territorial_source.proof,), is_proved(territorial_source.proof))
    eic_proof = pattern.SOURCES["eic-unsupported"].proof
    zero_rule("2b", AMOUNTS, (ssa_filed.proof, eic_proof),
              choose(is_proved(ssa_filed.proof), False, is_proved(eic_proof)))
    inputs = [LINES[line] for line in ("2a", "2b", "2c")]
    add_rule({**old_sum, "requires": inputs, "pins": branch("sum", 0, tuple(inputs))["pins"],
              "value": {"op": "add", "args": [ref(symbol) for symbol in inputs]},
              "blocked": {"code": "DEPENDENCY_ABSENT", "missing": inputs},
              "notes": "Schedule 8812 line 2d: add separately resolved lines 2a, 2b and 2c."})

    changes = root / "changes.json"
    write(changes, {"package_version": versions["version"], "release_version": versions["release_version"],
                    "members": members, "entrypoints": entrypoints})
    result = generate_to_directory(BASE.package_path, BASE.surface().package_registry_path, BASE.release_path,
                                   content, changes, root / "validated")
    assert not result["inherited_inconsistencies"], result["inherited_inconsistencies"]
    for item, destination in (
        ("package", content / f"package.core-calculations.{versions['version']}.json"),
        ("registry", content / f"published-packages.{versions['registry']}.json"),
        ("release", releases / f"{rr.RELEASE_STEM}.{versions['release_version']}.json"),
    ):
        assert not destination.exists()
        shutil.copyfile(root / "validated" / f"{item}.json", destination)
    (root / "core.json").write_text(json.dumps({**versions, "content": str(content), "releases": str(releases),
                                               "loader_from": BASE.version}))
    return {"versions": versions, "members": members}


@contextmanager
def retirement_policy(core):
    """Use exactly v115's retired companions for the unpublished scratch core."""
    from packages.derivation import live

    original = live.retired_sale_companions

    def inherited(package_id, version):
        if package_id == P + "package.core-calculations" and version == core.version:
            version = BASE.version
        return original(package_id, version)

    live.retired_sale_companions = inherited
    try:
        yield
    finally:
        live.retired_sale_companions = original


def direct(acts, value, tag):
    harness = rr._get_harness()
    out = deepcopy(acts)
    harness._add(out, "bundle-adoption", {"bundle": amount_bundle()})
    fact_id = harness.fact_id_for(AMOUNTS, (("tax-year", harness.YEAR),))
    harness._add(out, "assertion", {"finding": harness._attested(f"demo.sch8812.{tag}", fact_id, value)})
    return harness.renumber(out)


def cases() -> dict:
    """Test the same admitted journal on both cores, with per-line expectations on scratch."""
    pattern = prior()
    out = {}
    for name in TEMPLATES:
        template = pattern.template(name)
        # Each row gives the current answer history and which inputs should publish zero.
        rows = {
            "housing-deduction-legacy-only": ({TERRITORY: "yes", ODC: "yes", SLI: "yes", EIC: "no"}, None, "2a 2c"),
            "housing-deduction-only": ({TERRITORY: "yes", EIC: "no"}, "no", "2a 2c"),
            "exclusion-only": ({TERRITORY: "yes", EIC: "no"}, "no", "2a 2c"),
            "housing-exclusion-only": ({TERRITORY: "yes", EIC: "no"}, "no", "2a 2c"),
            "both-amounts": ({TERRITORY: "yes", EIC: "no"}, "no", "2a 2c"),
            "neither-answered": ({TERRITORY: "yes"}, "yes", "2a 2b 2c 2d"),
            "unanswered": ({TERRITORY: "yes"}, None, "2a 2c"),
            "narrow-exclusions-only": ({TERRITORY: "yes", SLI: "yes", ODC: "yes"}, None, "2a 2c"),
            "eic-proves": ({TERRITORY: "yes", EIC: "yes"}, None, "2a 2b 2c 2d"),
            "ssa-legacy-ambiguous": ({TERRITORY: "yes", SSA: "yes"}, None, "2a 2c"),
            "ssa-files": ({TERRITORY: "yes", SSA: "no"}, None, "2a 2c"),
            "ssa-files-eic-denies": ({TERRITORY: "yes", SSA: "no", EIC: "yes"}, None, "2a 2c"),
            "explicit-present-wins": ({TERRITORY: "yes", EIC: "yes", SSA: "yes"}, "no", "2a 2c"),
            "explicit-absent-wins": ({TERRITORY: "yes", EIC: "no", SSA: "no"}, "yes", "2a 2b 2c 2d"),
            "a15-alone": ({SSA_TERRITORY: "yes"}, None, "2a 2c"),
            "a15-and-eic": ({SSA_TERRITORY: "yes", EIC: "yes"}, None, "2a 2b 2c 2d"),
            "territory-explicit-wins": ({TERRITORY: "no", SSA_TERRITORY: "yes", EIC: "yes"}, None, "2b"),
            "territory-absent-wins": ({TERRITORY: "yes", SSA_TERRITORY: "no", EIC: "yes"}, None, "2a 2b 2c 2d"),
            "territory-unanswered": ({EIC: "yes"}, None, "2b"),
            "territory-not-proved": ({SSA_TERRITORY: "no", EIC: "yes"}, None, "2b"),
        }
        cleared = dict.fromkeys((TERRITORY, SSA_TERRITORY, EIC, SSA, SLI, ODC))
        for case, (answers, value, expected) in rows.items():
            tag = f"{name}.{case}"
            acts = pattern.answered(template, {**cleared, **answers}, tag)
            if value is not None:
                acts = direct(acts, value, tag)
            out[f"synthetic/sch8812/{name}/{case}"] = (acts, expected.split())

        for source in (EIC, SSA, SSA_TERRITORY, TERRITORY, AMOUNTS):
            territorial = source in (SSA_TERRITORY, TERRITORY)
            setup = {EIC: "yes"} if territorial else {TERRITORY: "yes"}
            for mode in ("corrected-stops", "corrected-proves", "retracted"):
                tag = f"{name}.{source.removeprefix(P)}.{mode}"
                value = "no" if mode == "corrected-proves" else "yes"
                acts = pattern.answered(template, {**cleared, **setup, **({source: value} if source != AMOUNTS else {})}, tag)
                if source == AMOUNTS:
                    acts = direct(acts, value, tag)
                if mode == "retracted":
                    finding = f"demo.sch8812.{tag}" if source == AMOUNTS else pattern.answer_id(tag, source)
                    acts = pattern.retracted(acts, finding)
                else:
                    acts = pattern.corrected(acts, source, pattern.other(value), tag)
                expected = ["2a", "2b", "2c", "2d"] if mode == "corrected-proves" and source != SSA else (
                    ["2b"] if territorial else ["2a", "2c"])
                case = "corrected-to-legacy-absence" if source == SSA and mode == "corrected-proves" else mode
                out[f"synthetic/sch8812/{name}/{source.removeprefix(P)}/{case}"] = (acts, expected)
    return out


def schedule1_controls() -> dict:
    """Reported Schedule 1 exceptions consistent with the synthetic Form 2555 scenario."""
    pattern = prior()
    scenarios = {
        "housing-deduction-only": (False, True, "yes"),
        "earned-income-exclusion-only": (True, False, "no"),
        "housing-exclusion-only": (True, False, "yes"),
        "both-amounts": (True, True, "no"),
    }
    out = {}
    for name in TEMPLATES:
        template = pattern.template(name)
        for scenario, (exclusion, deduction, sli) in scenarios.items():
            answers = {
                TERRITORY: "yes", SSA_TERRITORY: None, EIC: "no", SSA: "no", SLI: sli,
                ODC: "no" if exclusion else "yes",
                **dict.fromkeys(SCHEDULE1_EXCLUSION, "no" if exclusion else "yes"),
                **dict.fromkeys(SCHEDULE1_DEDUCTION, "no" if deduction else "yes"),
            }
            for mode in ("legacy", "explicit"):
                tag = f"{name}.{scenario}.{mode}.schedule1"
                recorded = {**answers, SSA: "yes"} if scenario == "housing-deduction-only" and mode == "legacy" else answers
                acts = pattern.answered(template, recorded, tag)
                if mode == "explicit":
                    acts = direct(acts, "no", tag)
                out[f"synthetic/sch8812/{name}/schedule1/{scenario}/{mode}"] = (acts, ["2a", "2c"])
    return out


def prepare_schedule1(directory: Path) -> None:
    cases_by_key = schedule1_controls()
    census = read(directory / "all-census.json")
    controls = read(directory / "controls.json")
    assert not census.keys() & cases_by_key.keys()
    census.update({key: rr.json_sha256(acts) for key, (acts, _) in cases_by_key.items()})
    controls.update({key: expected for key, (_, expected) in cases_by_key.items()})
    write(directory / "all-census.json", census)
    write(directory / "controls.json", controls)
    write(directory / "schedule1-input.json", [(key, acts) for key, (acts, _) in cases_by_key.items()])
    print(f"{len(cases_by_key)} Schedule 1 consistency controls", flush=True)


def prepare(directory: Path, shards: int) -> None:
    directory.mkdir()
    inherited = prior().corpus()
    prior().prepare_sales(directory)
    inherited.extend(item for path in sorted(directory.glob("sale-input-*.json")) for item in read(path))
    added = cases()
    lists = inherited + [(key, acts) for key, (acts, _) in added.items()]
    census = {key: rr.json_sha256(acts) for key, acts in lists}
    assert len(census) == len(lists), "duplicate case key"
    write(directory / "all-census.json", census)
    write(directory / "controls.json", {key: expected for key, (_, expected) in added.items()})
    for index in range(shards):
        write(directory / f"batch-{index}.json", lists[index::shards])
    print(f"{len(inherited)} inherited and {len(added)} new lists", flush=True)
    prepare_schedule1(directory)


def ruled_lines(saved):
    findings = {finding.get("symbol"): finding for finding in saved.get("findings", {}).values()}
    return {line: findings[symbol]["value"] for line, symbol in LINES.items() if symbol in findings}


def snapshot(saved):
    if saved["outcome"] == "success":
        return rr.snapshot(saved["model"], saved["report"])
    return rr.failure_snapshot(saved["outcome"], saved["error"], saved["message"])


def page(saved):
    model = saved.get("model", {})
    groups = {group["id"]: group for group in model.get("questionGroups", ())}
    result = {}
    for field in model.get("sections", ()):
        resolved = field["resolved"]
        refs = sorted(resolved.get("questionRefs", ()), key=lambda ref: ref["groupId"])
        result[field["id"]] = {
            **{name: resolved.get(name) for name in ("value", "disposition", "explain", "reasons")},
            "questionRefs": [
                {**ref, "scopes": sorted(ref["scopes"], key=rr.json_sha256),
                 "reasonIndices": sorted(ref["reasonIndices"])} for ref in refs
            ],
            "questionGroups": [groups[ref["groupId"]] for ref in refs],
        }
    return result


def with_amount_vocabulary(acts):
    """Mirror the successor's bundle adoption before its replay package pin."""
    bundle = amount_bundle()
    if any(act["kind"] == "bundle-adoption" and act["payload"]["bundle"] == bundle for act in acts):
        return acts
    successor_acts = list(acts)
    rr._get_harness()._add(successor_acts, "bundle-adoption", {"bundle": bundle})
    return successor_acts


def recorded_answer(acts, fact_id):
    """Read the last assertion for this synthetic target and its retraction, if any."""
    finding_id = None
    status, value = "unanswered", None
    for act in acts:
        payload = act["payload"]
        finding = payload.get("finding", {})
        if act["kind"] == "assertion" and finding.get("fact_id") == fact_id:
            finding_id = finding["id"]
            status, value = "current", finding["value"]
        elif act["kind"] == "finding-retracted" and payload["finding_id"] == finding_id:
            status, value = "stale", None
    return status, value


def check_question_routes(key, acts, changes):
    """Pin exact answer targets, producer versions and scopes on changed synthetic fields."""
    routes = {}
    harness = rr._get_harness()
    year = harness.YEAR
    for label, (fact, question, producer, version) in QUESTION_ROUTES.items():
        fact_id = harness.fact_id_for(fact, (("tax-year", year),))
        identity = {"factTypeId": fact, "factTypeVersion": "v1",
                    "identityKeys": [{"name": "tax-year", "value": year}]}
        group_id = "question-" + rr.json_sha256(identity)
        status, value = recorded_answer(acts, fact_id)
        reviewing = fact == AMOUNTS and value == "no"
        sentence = AMOUNT_REVIEW_PROMPT if reviewing else question
        for field, (_, resolved) in changes.items():
            shown = [reason["sentence"] for reason in (resolved or {}).get("reasons") or ()]
            refs = [ref for ref in (resolved or {}).get("questionRefs", ()) if ref["groupId"] == group_id]
            if reviewing:
                assert question not in shown, (key, field, "asks a current answer again")
                if AMOUNT_REVIEW in shown:
                    assert refs, (key, field, "current answer has no review link")
            if sentence not in shown and not refs:
                continue
            assert value != "yes", (key, field, "asks a proving answer again")
            index, = [index for index, text in enumerate(shown) if text == sentence]
            if reviewing:
                explanation_index, = [index for index, text in enumerate(shown) if text == AMOUNT_REVIEW]
                assert all(explanation_index not in ref["reasonIndices"] for ref in resolved["questionRefs"])
            expected_ref = {"groupId": group_id, "reasonIndices": [index],
                            "scopes": [{"kind": "fact", "id": fact_id, "status": status}]}
            assert refs == [expected_ref], (key, field, refs, expected_ref)
            group, = [group for group in resolved["questionGroups"] if group["id"] == group_id]
            assert group == {"id": group_id, "question": sentence, "answerTarget": {**identity, "factId": fact_id},
                             "producers": [{"schema": "input-question.v1", "id": producer, "version": version}]}, (
                                 key, field, group)
            routes.setdefault(label, {})[field] = {"ref": expected_ref, "group": group}
    return routes


def compare(key, acts, cores) -> dict:
    from tools.sale_amounts_migration import migrate_recorded_acts

    run_id = "demo.sch8812." + rr.json_sha256(key)[:20]
    try:
        migrated = migrate_recorded_acts(acts)
    except Exception as exc:
        failure = {"outcome": "error", "error": "migration:" + type(exc).__name__, "message": str(exc)}
        before = after = failure
    else:
        before = rr.saved_output(cores[0], migrated, run_id, capture_publications=True)
        with retirement_policy(cores[1]) if cores[1].loader_from else nullcontext():
            after = rr.saved_output(cores[1], with_amount_vocabulary(migrated), run_id, capture_publications=True)
    left, right = map(snapshot, (before, after))
    diffs = rr.diff_snapshots(left, right)
    page_a, page_b = map(page, (before, after))
    changes = {name: [page_a.get(name), page_b.get(name)] for name in sorted(page_a.keys() | page_b.keys())
               if page_a.get(name) != page_b.get(name)}
    routes = check_question_routes(key, migrated, changes) if key.startswith("synthetic/") and changes else {}
    return {"outcomes": [left["outcome"], right["outcome"]],
            "errors": [snap["records"] if snap["outcome"] != "success" else [] for snap in (left, right)],
            "snapshots": [rr.snapshot_sha256(left), rr.snapshot_sha256(right)],
            "delta": rr.json_sha256(diffs),
            "changes": dict(Counter("/".join((diff["kind"], diff["change"], diff["attribute"])) for diff in diffs)),
            "identities": dict(Counter(diff["kind"] + "|" + diff["identity"] for diff in diffs)),
            "lines": [ruled_lines(before), ruled_lines(after)],
            "page": changes, "question_routes": routes}


def compare_parts(directory: Path, parts: list[Path], output: Path, *, published: str | None = None) -> None:
    census = read(directory / "all-census.json")
    controls = read(directory / "controls.json")
    cores = None
    rows = {}
    for path in parts:
        part = read(path)
        meta = part["_metadata"]
        assert len(meta["cores"]) == 2 and meta["cores"][0] == rr.core_fingerprint(BASE)
        assert cores is None or meta["cores"] == cores, "different cores"
        cores = meta["cores"]
        assert meta["case_digests"].keys() == part["results"].keys(), "incomplete part"
        for key, digest in meta["case_digests"].items():
            assert key not in rows and census[key] == digest, f"bad input binding: {key}"
            rows[key] = part["results"][key]
    assert rows.keys() == census.keys(), "incomplete census"
    inherited = {key: digest for key, digest in census.items() if key not in controls}
    prior_pins = read(HERE.parent / "broad-answers-prove-evidence/track1-replay-pins.json")
    assert rr.json_sha256(inherited) == prior_pins["inputs_sha256"], "inherited census differs"
    errors = {}
    pins = {}
    page_changes = {}
    schedule_changes = {}
    question_routes = {}
    summary = defaultdict(Counter)
    surface_kinds = defaultdict(Counter)
    for key, row in rows.items():
        group = "controls" if key in controls else ("synthetic" if key.startswith("synthetic/") else "recorded")
        assert row["outcomes"][0] == row["outcomes"][1], (key, row["outcomes"])
        assert row["errors"][0] == row["errors"][1], (key, row["errors"])
        assert group != "recorded" or not row["page"], (key, "recorded page changed")
        if row["errors"][0]:
            errors[key] = row["errors"][0]
        if key in controls:
            assert row["outcomes"] == ["success", "success"], (key, row["errors"])
            actual = set(row["lines"][1]) - {"3"}
            assert actual == set(controls[key]), (key, controls[key], row["lines"])
        before, after = row["lines"]
        if key in controls and "/schedule1/" in key:
            assert "2d" in before and "3" not in before, (key, before)
        if ("2d" in before) != ("2d" in after) or ("3" in before) != ("3" in after):
            schedule_changes[key] = [sorted(before), sorted(after)]
        assert ("2d" in after) == all(line in after for line in ("2a", "2b", "2c")), (key, after)
        assert "3" not in after or "2d" in after, (key, after)
        assert all(after[line] == "0" for line in after if line != "3"), (key, after)
        assert all(before[line] == after[line] for line in before.keys() & after), (key, row["lines"])
        summary[group]["/".join(row["outcomes"])] += 1
        summary[group]["changed-page"] += bool(row["page"])
        summary[group]["changed-saved-surface"] += bool(row["changes"])
        summary[group]["lost-line-2d"] += "2d" in before and "2d" not in after
        summary[group]["gained-line-2d"] += "2d" in after and "2d" not in before
        summary[group]["lost-line-3"] += "3" in before and "3" not in after
        summary[group]["gained-line-3"] += "3" in after and "3" not in before
        surface_kinds[group].update(row["changes"])
        if row["page"]:
            page_changes[key] = {}
            for field, sides in row["page"].items():
                displayed = [[(side or {}).get(part) for part in ("disposition", "value")] for side in sides]
                before_value, after_value = (side[1] for side in displayed)
                if before_value is not None and after_value is not None:
                    assert before_value == after_value, (key, field, displayed)
                page_changes[key][field] = displayed
        if row["question_routes"]:
            question_routes[key] = row["question_routes"]
        pins[key] = {name: row[name] for name in ("snapshots", "delta")}
    assert errors == prior_pins["errors"], "the pinned error set changed"
    for case, label, status in (
        ("odc/housing-deduction-legacy-only", "line-2b", "unanswered"),
        ("odc/explicit-present-wins", "line-2b", "current"),
        ("ctc/ctc.sch8812.no-form-2555-line45-or-line50-amount/retracted", "line-2b", "stale"),
        ("odc/territory-unanswered", "territorial", "unanswered"),
        ("odc/territory-explicit-wins", "territorial", "current"),
    ):
        route = question_routes[f"synthetic/sch8812/{case}"][label]["line-19"]
        assert route["ref"]["scopes"][0]["status"] == status, (case, route)
    report = {"cores": cores, "census": census, "census_sha256": rr.json_sha256(census),
              "summary": summary, "errors": errors, "cases": pins, "surface_kinds": surface_kinds,
              "schedule_changes": schedule_changes, "page_changes": page_changes,
              "question_routes": question_routes}
    if published is not None:
        assert cores == [rr.core_fingerprint(BASE), rr.core_fingerprint(published)], "wrong published surface"
        p0 = read(HERE / "replay-pins.json")
        assert errors == p0["errors"], "the P0 error set changed"
        report["p0_baseline_snapshot_mismatches"] = sorted(
            key for key, pin in pins.items() if p0["census"].get(key) == census[key]
            and pin["snapshots"][0] != p0["cases"][key]["snapshots"][0]
        )
        report["delta_sha256"] = rr.json_sha256({key: pin["delta"] for key, pin in pins.items()})
    write(output, report)
    print(json.dumps(summary, sort_keys=True), flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("inventory")
    build_parser = actions.add_parser("build")
    build_parser.add_argument("root", type=Path)
    prep = actions.add_parser("prepare")
    prep.add_argument("directory", type=Path)
    prep.add_argument("--shards", type=int, default=5)
    shard = actions.add_parser("shard")
    shard.add_argument("candidate", type=Path, help="scratch core.json or a published version such as v116")
    for name in ("input", "part"):
        shard.add_argument(name, type=Path)
    shard.add_argument("--workers", type=int, default=2)
    combine = actions.add_parser("combine")
    combine.add_argument("directory", type=Path)
    combine.add_argument("output", type=Path)
    combine.add_argument("parts", type=Path, nargs="+")
    combine.add_argument("--published", help="verify the published fingerprint and unchanged P0 error set")
    args = parser.parse_args()
    if args.action == "inventory":
        inventory()
    elif args.action == "build":
        print(json.dumps(build(args.root), sort_keys=True))
    elif args.action == "prepare":
        prepare(args.directory, args.shards)
    elif args.action == "shard":
        rr.replay(read(args.input), (BASE, rr.resolve_core(args.candidate)), compare,
                  workers=args.workers, part=args.part)
    else:
        compare_parts(args.directory, args.parts, args.output, published=args.published)


def inventory() -> None:
    """Find adopted vocabulary, displayed wording, and rule references for Form 2555."""
    subject = re.compile(r"2555|foreign[ -]earned[ -]income|foreign[ -]housing|puerto.rico-or-4563"
                         r"|line 24j|line 8d|8a.{0,7}8z|24a.{0,9}24z|no-(?:sch1-)?line25-other-adjustments", re.I)
    package = read(BASE.package_path)
    index = index_content(BASE.content)
    for row in package["members"]:
        path, body = index[row["id"], row["version"]]
        if body["schema"].startswith("bundle."):
            for fact in body["fact_types"]:
                if subject.search(json.dumps(fact)):
                    print(f"{Path(path).name}: {fact['id']} {fact['title']}")
        elif subject.search(json.dumps(body)):
            if body["schema"].startswith("input-question."):
                print(f"{Path(path).name}: {body['fact_type']['id']} {body['question']}")
            elif body["schema"].startswith(("rule-artifact.", "attachment-rule.")):
                print(f"{Path(path).name}: -> {body['publishes']}")


if __name__ == "__main__":
    main()
