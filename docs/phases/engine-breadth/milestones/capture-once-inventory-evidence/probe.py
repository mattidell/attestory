"""Build and replay the residual Form 1099-B box 4 capture-once candidate."""

from __future__ import annotations

import argparse
from collections import Counter
from contextlib import contextmanager, nullcontext
import json
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory

from packages.derivation.loader import DerivationSchemas
from packages.derivation.projection import workspace_currency
from tests.evidence_loader import load
from tools import recorded_replay as rr
from tools.recorded_replay import json_sha256 as digest
from tools.package_successor import generate_to_directory
from tools.sale_amounts_migration import migrate_recorded_acts

HERE = Path(__file__).resolve().parent
BASE = rr.resolve_core("v113")
PREFIX = "tax.us.2025."
AMOUNT = PREFIX + "f1099b.no-sale-box4-withholding"
PRESENT = rr.PRESENT_NO_SALE_BOX4
PROOF = PREFIX + "f1099b.no-sale-box4-positive-total"
EFFECTIVE = PREFIX + "f1099b.no-sale-box4-effective-presence"
CONSUMER = PREFIX + "rule.form1040-line25b"
LINE = PREFIX + "payments.line25b"
TARGET = "line-25b"
PAYMENT_FIELDS = {TARGET, "line-25d", "line-33", "line-34", "line-35a", "line-37"}


def read(path):
    return json.loads(path.read_bytes())


def write(path, body):
    path.write_text(json.dumps(body, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def next_version(directory, stem):
    pattern = re.compile(re.escape(stem) + r"\.v(\d+)\.json")
    versions = [int(match[1]) for path in directory.glob(stem + ".v*.json")
                if (match := pattern.fullmatch(path.name))]
    return f"v{max(versions, default=0) + 1}"


def ref(name):
    return {"op": "ref", "name": name}


def category(value):
    return {"op": "category_literal", "fact_type": {"id": PRESENT, "version": "v1"}, "value": value}


def compare(op, cmp, name, value):
    return {"op": op, "cmp": cmp, "left": ref(name), "right": value}


def choose(when, then, otherwise):
    return {"op": "choose", "when": when, "then": then, "else": otherwise}


def branch(name, value, read_name=None, *, activity=False):
    section = {"id": name, "reads_subject_results": [], "requires": [], "pins": [],
               "when": True, "value": value}
    if read_name is not None:
        section["requires"] = [read_name]
        section["pins"] = [{"id": read_name, "version": "v1", "role": "input", "origin": "assertion"}]
    if activity:
        section["activity"] = {"kind": "source_nonempty",
                               "member_fact_types": [{"id": read_name, "version": "v1"}]}
    return section


def helper(symbol, consumer, path, default):
    return {
        "schema": "rule-artifact.v17", "id": PREFIX + "rule." + symbol.removeprefix(PREFIX),
        "scope": consumer["scope"], "role": "computation", "requires": [], "pins": [],
        "when": True, "citations": [], "publishes": symbol,
        "blocked": {"code": "DEPENDENCY_ABSENT", "missing": []},
        "selection": {"mode": "exclusive_presence", "conflict": "refuse", "paths": [path],
                      "default": default, "refusal": {"code": "DEPENDENCY_INVALID",
                                                      "missing": [symbol], "pins": []}},
    }


def redirect(node):
    if isinstance(node, list):
        for child in node:
            redirect(child)
    elif isinstance(node, dict):
        if node == ref(PRESENT):
            node["name"] = EFFECTIVE
        else:
            for child in node.values():
                redirect(child)


def build(root):
    root = root.resolve()
    content, releases = root / "content", root / "releases"
    shutil.copytree(BASE.content, content)
    shutil.copytree(BASE.releases, releases)
    versions = (next_version(content, "package.core-calculations"),
                next_version(content, "published-packages"), next_version(releases, rr.RELEASE_STEM))
    package_version, registry_version, release_version = versions
    package = read(BASE.package_path)
    old, = (member for member in package["members"] if member["id"] == CONSUMER)
    consumer = read(content / f"rule.form1040-line25b.{old['version']}.json")
    redirect(consumer["when"])
    redirect(consumer["value"])
    proof = helper(PROOF, consumer, branch("recorded", choose(compare("compare", "gt", AMOUNT, 0),
                                                              1, 0), AMOUNT, activity=True),
                   branch("neither", 0))
    answer = choose(compare("categorical_compare", "eq", PRESENT, category("yes")),
                    category("yes"), category("no"))
    ask = {"op": "block", "code": "DEPENDENCY_ABSENT", "missing": [PRESENT]}
    effective = helper(EFFECTIVE, consumer, branch("explicit", answer, PRESENT, activity=True),
                       branch("neither", choose(compare("compare", "eq", PROOF, 1), category("yes"), ask),
                              PROOF))
    members = []
    for rule in (proof, effective, consumer):
        stem = rule["id"].removeprefix(PREFIX)
        rule["version"] = next_version(content, stem)
        path = content / f"{stem}.{rule['version']}.json"
        assert not path.exists()
        write(path, rule)
        new = {key: rule[key] for key in ("id", "version", "role", "schema")}
        members.append({"op": "replace", "old": old, "new": new} if rule is consumer
                       else {"op": "add", "new": new})
    entry = {key: old[key] for key in ("id", "version")}
    entrypoints = [{"op": "replace", "old": entry,
                    "new": {**entry, "version": consumer["version"]}}] if entry in package["entrypoints"] else []
    changes = root / "changes.json"
    write(changes, {"package_version": package_version, "release_version": release_version,
                    "members": members, "entrypoints": entrypoints})
    output = root / "validated"
    report = generate_to_directory(BASE.package_path, BASE.surface().package_registry_path,
                                   BASE.release_path, content, changes, output)
    assert not report["inherited_inconsistencies"], report["inherited_inconsistencies"]
    for name, target in (
        ("package.json", content / f"package.core-calculations.{package_version}.json"),
        ("registry.json", content / f"published-packages.{registry_version}.json"),
        ("release.json", releases / f"{rr.RELEASE_STEM}.{release_version}.json"),
    ):
        assert not target.exists()
        shutil.copyfile(output / name, target)
    write(root / "core.json", {"version": package_version, "registry": registry_version,
                               "release_version": release_version, "content": str(content),
                               "releases": str(releases), "loader_from": BASE.version})
    print(*versions, consumer["version"])


@contextmanager
def retired_sale_policy(core):
    from packages.derivation import live

    original = live.retired_sale_companions

    def inherited(package_id, version):
        if package_id == PREFIX + "package.core-calculations" and version == core.version:
            version = BASE.version
        return original(package_id, version)

    live.retired_sale_companions = inherited
    try:
        yield
    finally:
        live.retired_sale_companions = original


def candidate_cases(seed):
    h = rr._get_harness()
    variants = {
        "silent": (None, None), "amount-only": (None, 125), "zero-only": (None, 0),
        "agreed": ("yes", 125), "yes-only": ("yes", None),
        "explicit-no": ("no", None), "explicit-no-with-amount": ("no", 125),
        "explicit-yes-zero": ("yes", 0),
    }
    for name, (presence, amount) in variants.items():
        acts = h.renumber([act for act in seed if
                           act.get("payload", {}).get("finding", {}).get("fact_id", "").split("|")[0]
                           not in {PRESENT, AMOUNT}])
        if presence is not None:
            acts = h.say(acts, PRESENT, presence, f"capture.{name}.presence")
        if amount is not None:
            acts = h.say(acts, AMOUNT, amount, f"capture.{name}.amount")
        yield "synthetic/box4/" + name, acts


def corpus():
    recorded = rr.recorded_lists()
    load(HERE.parent / "eic-claimable-derived-evidence/scratch_core.py", "scratch_core", owner=__name__)
    eic = load(HERE.parent / "eic-claimable-derived-evidence/replay.py", "capture_eic_replay", owner=__name__)
    prior = load(HERE.parent / "answers-record-proves-evidence/probe.py", "capture_prior_probe", owner=__name__)
    prior_cases = [("synthetic/answers/" + name, prior.complete(make()))
                   for name, _, make in prior.case_table()]
    eic_cases = [(name.replace("synthetic/", "synthetic/eic/", 1), acts)
                 for name, acts in eic.synthetic_lists()]
    return recorded + prior_cases + eic_cases + list(candidate_cases(prior_cases[0][1]))


def prepare(directory):
    directory.mkdir()
    lists = corpus()
    keys = [key for key, _ in lists]
    assert len(keys) == len(set(keys))
    write(directory / "census.json", {key: digest(acts) for key, acts in lists})
    for index in range(3):
        write(directory / f"input-{index}.json", lists[index::3])
    print(len(lists), "lists")


def prepare_sales(directory):
    owner = __name__ + ".sales"
    prior = HERE.parent / "sale-amounts-once-evidence"
    load(prior / "collection_probe.py", "collection_probe", owner=owner)
    load(prior / "track1_probe.py", "track1_probe", owner=owner)
    sales = load(prior / "track2_sales.py", "capture_prior_sales", owner=owner)
    cases = [("synthetic/sales/" + case.name, sales.make_acts(case)) for case in sales.cases()]
    assert len(cases) == len({key for key, _ in cases})
    write(directory / "sale-census.json", {key: digest(acts) for key, acts in cases})
    for index in range(3):
        write(directory / f"sale-input-{index}.json", cases[index::3])
    print(len(cases), "sale lists")


def saved_snapshot(saved):
    if saved["outcome"] == "success":
        return rr.snapshot(saved["model"], saved["report"])
    return rr.failure_snapshot(saved["outcome"], saved["error"], saved["message"])


def paired(key, acts, cores):
    run_id = "demo.capture-once." + digest(key)[:20]
    try:
        migrated = migrate_recorded_acts(acts)
    except Exception as exc:
        failed = {"outcome": "error", "error": "migration:" + type(exc).__name__, "message": str(exc)}
        return failed, failed
    before = rr.saved_output(cores[0], migrated, run_id)
    policy = retired_sale_policy(cores[1]) if cores[1].loader_from else nullcontext()
    with policy:
        after = rr.saved_output(cores[1], migrated, run_id,
                                capture_publications=key.startswith("synthetic/box4/"))
    return before, after


def page(saved):
    if saved["outcome"] != "success":
        return {}
    return {field["id"]: {name: field["resolved"].get(name)
                           for name in ("value", "disposition", "explain", "reasons")}
            for field in saved["model"]["sections"]}


def compare_list(key, acts, cores):
    before, after = paired(key, acts, cores)
    return compare_saved(before, after)


def compare_saved(before, after):
    left, right = map(saved_snapshot, (before, after))
    differences = rr.diff_snapshots(left, right)
    page_a, page_b = page(before), page(after)
    details = {"outcomes": [left["outcome"], right["outcome"]],
               "errors": [snap["records"] for snap in (left, right) if snap["outcome"] != "success"],
               "page": {name: [page_a.get(name), page_b.get(name)] for name in sorted(page_a.keys() | page_b.keys())
                        if page_a.get(name) != page_b.get(name)},
               "surfaces": dict(Counter(diff["kind"] for diff in differences)),
               "delta": digest(differences)}
    return details


def retraction_history(core, positive, positive_id):
    h = rr._get_harness()
    surface = core.surface()
    run_id = "demo.capture-once.retraction"
    finished = h._finish(migrate_recorded_acts(positive), package_path=core.package_path,
                         package_version=core.version, release_path=core.release_path,
                         release_version=core.release_version, note=run_id)
    history = h._handover(finished, surface=surface, reconfirm=True)
    policy = retired_sale_policy(core) if core.loader_from else nullcontext()
    with TemporaryDirectory() as tmp, h.loader_entries(core), policy:
        schemas = DerivationSchemas()
        capability = h.WorkspaceCapability(Path(tmp) / "live")

        def run(suffix):
            outcome = h.live_coordinate_run(
                capability, repo_root=rr.REPO, authoritative_acts=history,
                workspace_revision=len(history), run_scope={"jurisdiction": "us", "year": h.YEAR},
                scope_user=h.ccr.USER, request={"schema": "run-request.v1"},
                run_id=run_id + suffix, governance_pins=[], surface=surface,
                output_name=suffix + ".json", schemas=schemas,
            )
            assert outcome.refusal is None
            return outcome

        initial = run(".before")
        publications = list(initial.publications or ())
        prior = {pub.finding["symbol"]: pub.finding["id"] for pub in publications
                 if pub.finding["symbol"] in {PROOF, EFFECTIVE, LINE}}
        assert prior.keys() == {PROOF, EFFECTIVE, LINE}
        for publication in publications:
            h._add(history, "derived-publication", publication.act)
        _, before = workspace_currency(tuple(history), schemas.registry)
        assert set(prior.values()) <= before.current_derived_ids

        h._add(history, "finding-retracted", {"finding_id": positive_id})
        _, after = workspace_currency(tuple(history), schemas.registry)
        assert set(prior.values()) <= after.displaced_derived_ids
        rerun = run(".after")
        assert not {pub.finding["symbol"] for pub in rerun.publications or ()} & {EFFECTIVE, LINE}
        line = page({"outcome": "success", "model": read(rerun.presentation_path)})[TARGET]
        return line, {symbol: ["current", "displaced"] for symbol in prior}


def run_controls(core):
    prior = load(HERE.parent / "answers-record-proves-evidence/probe.py", "capture_prior_probe", owner=__name__)
    _, _, make = prior.case_table()[0]
    cases = dict(candidate_cases(prior.complete(make())))
    h = rr._get_harness()
    positive = cases["synthetic/box4/amount-only"]
    positive_id = "demo.sfa.answer.capture.amount-only.amount"
    corrected = list(positive)
    fact = h.fact_id_for(AMOUNT, (("tax-year", h.YEAR),))
    h._add(corrected, "assertion", {"finding": h._attested("demo.capture-once.corrected-amount", fact, 0)})
    cases["synthetic/box4/corrected-to-zero"] = h.renumber(corrected)
    retracted = list(positive)
    h._add(retracted, "finding-retracted", {"finding_id": positive_id})
    cases["synthetic/box4/retracted-amount"] = h.renumber(retracted)
    saved = {key.rsplit("/", 1)[-1]: paired(key, acts, (BASE, core)) for key, acts in cases.items()}
    results = {}
    expected = {
        "silent": ("blocked", None), "amount-only": ("published_value", 125),
        "zero-only": ("blocked", None), "agreed": ("published_value", 125),
        "yes-only": ("blocked", None), "explicit-no": ("computed_zero", 0),
        "explicit-no-with-amount": ("computed_zero", 0), "explicit-yes-zero": ("computed_zero", 0),
        "corrected-to-zero": ("blocked", None), "retracted-amount": ("blocked", None),
    }
    for name, (before, after) in saved.items():
        line = [page(run)[TARGET] for run in (before, after)]
        assert (line[1]["disposition"], line[1]["value"]) == expected[name], name
        changed = compare_saved(before, after)["page"]
        if name == "amount-only":
            assert changed.keys() <= PAYMENT_FIELDS
            assert line[0]["disposition"] == "blocked"
            assert line[1] == page(saved["agreed"][1])[TARGET]
        else:
            assert not changed, name
        results[name] = line

    def input_pins(finding, ids=None):
        return sorted([[pin["id"], pin["version"]] for pin in finding["pins"]
                       if pin["role"] == "input" and (ids is None or pin["id"] in ids)])

    def bindings(name):
        return {finding["symbol"]: finding for finding in saved[name][1]["findings"].values()
                if finding.get("symbol") in {PROOF, EFFECTIVE, LINE}}

    inferred = bindings("amount-only")
    inferred_inputs = {inferred[EFFECTIVE]["id"], positive_id}
    inferred_pins = {
        "proof": input_pins(inferred[PROOF]),
        "effective": input_pins(inferred[EFFECTIVE]),
        "line25b": input_pins(inferred[LINE], inferred_inputs | {inferred[PROOF]["id"]}),
    }
    assert inferred_pins == {
        "proof": [[positive_id, "v1"]],
        "effective": [[inferred[PROOF]["id"], inferred[PROOF]["version"]]],
        "line25b": sorted([[inferred[EFFECTIVE]["id"], inferred[EFFECTIVE]["version"]],
                           [positive_id, "v1"]]),
    }

    explicit = bindings("explicit-no-with-amount")
    no_id = "demo.sfa.answer.capture.explicit-no-with-amount.presence"
    no_amount_id = "demo.sfa.answer.capture.explicit-no-with-amount.amount"
    explicit_inputs = {explicit[EFFECTIVE]["id"], explicit[PROOF]["id"], no_id, no_amount_id}
    explicit_pins = {
        "proof": input_pins(explicit[PROOF]),
        "effective": input_pins(explicit[EFFECTIVE]),
        "line25b": input_pins(explicit[LINE], explicit_inputs),
    }
    assert explicit_pins == {
        "proof": [[no_amount_id, "v1"]],
        "effective": [[no_id, "v1"]],
        "line25b": [[explicit[EFFECTIVE]["id"], explicit[EFFECTIVE]["version"]]],
    }

    assert input_pins(bindings("corrected-to-zero")[PROOF]) == [["demo.capture-once.corrected-amount", "v1"]]
    assert EFFECTIVE not in bindings("corrected-to-zero")
    withdrawn = bindings("retracted-amount")
    assert EFFECTIVE not in withdrawn and LINE not in withdrawn
    assert not input_pins(withdrawn[PROOF], {positive_id})
    assert results["retracted-amount"] == results["silent"]
    retracted_line, currency = retraction_history(core, positive, positive_id)
    assert retracted_line == results["silent"][1]
    snapshot_controls = {}
    for name in ("amount-only", "silent"):
        after = saved[name][1]
        for label, verdict in rr.run_controls(after["model"], after["report"]).items():
            if verdict["available"]:
                assert verdict["ok"], (name, label)
                snapshot_controls[label] = verdict["class"]
    return {"line25b": results, "snapshot_controls": snapshot_controls,
            "residual_input_pins": {"amount-only": inferred_pins, "explicit-no-with-amount": explicit_pins},
            "retraction_currency": currency,
            "provenance_controls": ["line-pins-effective-answer-and-current-amount",
                                    "explicit-no-line-pins-only-effective-answer-from-bucket",
                                    "correction-replaces-proof", "retraction-removes-effective-answer-and-line"]}


def summarize(inputs, parts):
    expected = read(inputs / "census.json")
    sale_cases = read(inputs / "sale-census.json")
    assert not expected.keys() & sale_cases.keys(), "overlapping input keys"
    expected.update(sale_cases)
    results, fingerprints = {}, None
    for part in parts:
        replay = read(part)
        metadata = replay["_metadata"]
        pair = metadata["cores"]
        assert len(pair) == 2 and pair[0] == rr.core_fingerprint(BASE)
        if fingerprints is None:
            fingerprints = pair
        assert pair == fingerprints, "replay parts name different cores"
        rows = replay["results"]
        assert not results.keys() & rows.keys(), "duplicate replay key"
        case_digests = metadata.get("case_digests", {})
        assert case_digests.keys() == rows.keys(), "replay part does not cover its input shard"
        assert all(expected.get(key) == value for key, value in case_digests.items()), "replay case digest differs from census"
        results.update(rows)
    assert results.keys() == expected.keys(), "replay census differs"
    assert all(left == right for left, right in (row["outcomes"] for row in results.values()))
    assert all(row["errors"][0] == row["errors"][1] for row in results.values() if row["errors"])
    assert all(row["page"].keys() <= PAYMENT_FIELDS for row in results.values()), "unrelated saved field changed"
    return {
        "cores": fingerprints,
        "lists": len(results), "inputs_sha256": digest(expected),
        "outcomes": dict(Counter(row["outcomes"][0] for row in results.values())),
        "errors": {key: row["errors"][0] for key, row in results.items() if row["errors"]},
        "page_changes": {key: row["page"] for key, row in results.items() if row["page"]},
        "surface_deltas_sha256": digest({key: row["delta"] for key, row in results.items()}),
        "surface_difference_counts": dict(sum((Counter(row["surfaces"]) for row in results.values()), Counter())),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for name in ("build", "prepare", "prepare-sales"):
        sub.add_parser(name).add_argument("directory", type=Path)
    controls = sub.add_parser("controls")
    controls.add_argument("candidate", help="published core version or scratch core.json path")
    controls.add_argument("output", type=Path)
    shard = sub.add_parser("shard")
    shard.add_argument("candidate", help="published core version or scratch core.json path")
    for name in ("input", "output"):
        shard.add_argument(name, type=Path)
    shard.add_argument("--workers", type=int, default=3)
    summary = sub.add_parser("compare")
    summary.add_argument("inputs", type=Path)
    summary.add_argument("parts", type=Path, nargs="+")
    summary.add_argument("--capture", type=Path)
    summary.add_argument("--published", help="compare using this published successor's fingerprint")
    args = parser.parse_args()
    if args.action == "build":
        args.directory.mkdir()
        build(args.directory)
    elif args.action == "prepare":
        prepare(args.directory)
    elif args.action == "prepare-sales":
        prepare_sales(args.directory)
    elif args.action == "shard":
        candidate = Path(args.candidate)
        cores = (BASE, rr.resolve_core(candidate / "core.json" if candidate.is_dir() else args.candidate))
        rr.replay(read(args.input), cores, compare_list, workers=args.workers, part=args.output)
    elif args.action == "controls":
        candidate = Path(args.candidate)
        write(args.output, run_controls(rr.resolve_core(candidate / "core.json" if candidate.is_dir() else args.candidate)))
    else:
        result = summarize(args.inputs, args.parts)
        if args.capture is not None:
            write(args.capture, result)
        else:
            expected = read(HERE / "replay-pins.json")
            if args.published:
                fingerprint = rr.core_fingerprint(rr.resolve_core(args.published))
                assert expected["cores"][1] == {**fingerprint, "loader_from": BASE.version}
                expected["cores"][1] = fingerprint
            assert result == expected, "full-surface replay differs from pins"
        print(result["lists"], result["outcomes"], len(result["page_changes"]), "page-changing lists")


if __name__ == "__main__":
    main()
