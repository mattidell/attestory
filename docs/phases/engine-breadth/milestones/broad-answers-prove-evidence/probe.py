"""Broad-answers-prove: current scratch successor, synthetic cases, replay and controls.

Run from the repository root with PYTHONPATH=. (p0.md and track1.md):

    probe.py build DIR [--design safe|answer-blind|presence]
    probe.py prepare DIR            # recorded + prior synthetic + this milestone's cases
    probe.py prepare-sales DIR      # the sale-amounts-once sale lists
    probe.py shard DIR/core.json|VERSION INPUT PART [--workers N]
    probe.py compare INPUTS PART... [--capture FILE] [--published VERSION]
    probe.py controls SAFE|VERSION BLIND PRESENCE OUTPUT
    probe.py agreement              # proved values equal the fully answered v114 result

Every case runs through the real live coordinator (tools/recorded_replay.py
saved_output) on v114 and the selected scratch or published successor.
Synthetic demo.* data only.
"""

from __future__ import annotations

import argparse
from collections import Counter
from contextlib import contextmanager, nullcontext
import copy
from dataclasses import dataclass
from functools import cache
import json
from pathlib import Path
import re
import shutil
from typing import Any

from tests.evidence_loader import load
from tools import recorded_replay as rr
from tools.package_successor import generate_to_directory
from tools.recorded_replay import json_sha256 as digest
from tools.sale_amounts_migration import migrate_recorded_acts

HERE = Path(__file__).resolve().parent
MILESTONES = HERE.parent
BASE = rr.resolve_core("v114")
P = "tax.us.2025."
INERT = P + "odc.child.inert-path-unwritten"
DESIGNS = ("safe", "answer-blind", "presence")
PINS = HERE / "track1-replay-pins.json"  # the current full-surface pins (track1.md)
OWNER = "broad-answers-prove-probe"  # evidence_loader owner; never "__main__", which spawned workers need
GIVES = "yes"  # every narrower fact here asserts an absence or a favorable condition with "yes"


@dataclass(frozen=True)
class Source:
    """A recorded answer whose value ``proves`` establishes the narrower answers that list it."""

    key: str
    fact: str
    proves: str
    note: str

    @property
    def proof(self) -> str:
        return f"{self.fact}-current-{self.proves}"


@dataclass(frozen=True)
class Narrow:
    """A narrower fact, the consumer that reads it, and the sources that settle it."""

    key: str
    fact: str
    consumers: tuple[str, ...]
    sources: tuple[str, ...]
    template: str

    @property
    def effective(self) -> str:
        return self.fact + "-effective"


SOURCES = {source.key: source for source in (
    Source("line25", P + "schedule1-adjustments-scope.no-line25-other-adjustments", "yes",
           "No adjustment on Schedule 1 lines 24a through 24z, so no line 24z write-in."),
    Source("line20", P + "schedule1-adjustments-scope.no-line20-ira-deduction", "yes",
           "No IRA deduction on Schedule 1 line 20, so no traditional IRA deduction to figure with benefits."),
    Source("line17", P + "direct-ftc-scope.no-line17-schedule2-additional", "yes",
           "No Schedule 2 amount on Form 1040 line 17, so none on Schedule 2 line 1a or 1z."),
    Source("line12a", P + "standard-deduction.can-be-claimed-as-dependent", "no",
           "Nobody can claim the filer or, on a joint return, the spouse, so nobody claims them."),
    Source("eic-taxpayer-ssn", P + "eic.taxpayer-valid-ssn", "yes",
           "The filer's SSN was issued on or before the due date, so the filer has an SSN or ITIN by then."),
    Source("eic-spouse-ssn", P + "eic.spouse-valid-ssn", "yes",
           "The spouse's SSN was issued on or before the due date, so the spouse has an SSN or ITIN by then."),
    Source("eic-unsupported", P + "eic.no-unsupported-situations", "yes",
           "The filer does not file Form 2555, among the situations the credit question lists."),
    Source("ss-2555", P + "ss-benefits-scope.no-form-2555", "yes",
           "The filer is not filing Form 2555, so no Form 2555 exclusion is claimed."),
    Source("ss-4563", P + "ss-benefits-scope.no-form-4563", "yes",
           "The filer is not filing Form 4563."),
    Source("ss-puerto-rico", P + "ss-benefits-scope.no-puerto-rico-or-samoa-income", "yes",
           "Neither the filer nor a joint spouse was a bona fide resident of Puerto Rico or American Samoa "
           "with income, so no income is excluded as such a resident and no Form 4563 is filed."),
    Source("sli-4563", P + "sli-scope.no-form-4563", "yes", "No Form 4563 is filed."),
    Source("ctc-exclusion", P + "ctc.no-puerto-rico-or-4563-exclusion", "yes",
           "No Puerto Rico income is excluded and no Form 4563 exclusion is claimed."),
    Source("senior-taxpayer-ssn", P + "senior-deduction.taxpayer-valid-ssn", "yes",
           "The filer's SSN is valid for employment and was issued before the due date, so the filer "
           "has an SSN or ITIN issued on or before it."),
    Source("senior-spouse-ssn", P + "senior-deduction.spouse-valid-ssn", "yes",
           "The spouse's SSN is valid for employment and was issued before the due date, so the spouse "
           "has an SSN or ITIN issued on or before it."),
    Source("ctc-spouse-tin", P + "ctc.spouse-ssn-or-itin", "yes",
           "The spouse has an SSN or ITIN issued on or before the due date."),
    Source("odc-spouse-tin", P + "odc.spouse-tin", "yes",
           "The spouse has an SSN or ITIN issued on or before the due date."),
    Source("schedule2-part-ii", P + "schedule2-partii-scope.no-line21-additional-taxes", "yes",
           "No Schedule 2 Part II tax, so no self-employment tax and no deductible part of it."),
)}

SS, SLI = (P + "rule.ss-benefits-worksheet",), (P + "rule.sli-worksheet",)
ODC = (P + "rule.odc-return-gate",)
NARROWS = {narrow.key: narrow for narrow in (
    Narrow("line24z", P + "schedule1-adjustments-scope.no-line24z-writein", SS, ("line25",), "all"),
    Narrow("ira", P + "ss-benefits-scope.no-traditional-ira-deduction", SS, ("line20",), "all"),
    # Schedule 8812 line 22 reads line 15 in its expression only (not in ``requires``);
    # Track 1's repair added it after review found P0's census had missed it.
    Narrow("sch1-line15", P + "schedule1-adjustments-scope.no-line15-deductible-se",
           (P + "rule.schedule1-line26", *SLI, *SS, P + "rule.ctc-sch8812-line-22"), ("schedule2-part-ii",), "all"),
    Narrow("sch2", P + "direct-ftc-scope.no-schedule2-regular-tax-add", (P + "rule.schedule3-line1-direct-ftc",),
           ("line17",), "all"),
    Narrow("sli-claimed", P + "sli-scope.not-claimed-as-dependent", SLI, ("line12a",), "all"),
    Narrow("odc-taxpayer-tin", P + "odc.taxpayer-tin", ODC, ("eic-taxpayer-ssn", "senior-taxpayer-ssn"), "odc"),
    Narrow("odc-spouse-tin", P + "odc.spouse-tin", (P + "rule.odc-spouse-gate",),
           ("eic-spouse-ssn", "senior-spouse-ssn", "ctc-spouse-tin"), "odc"),
    Narrow("ctc-spouse-tin", P + "ctc.spouse-ssn-or-itin", (P + "rule.ctc-spouse-gate",),
           ("eic-spouse-ssn", "senior-spouse-ssn", "odc-spouse-tin"), "ctc"),
    Narrow("ss-2555", P + "ss-benefits-scope.no-form-2555", SS, ("eic-unsupported",), "all"),
    Narrow("sli-2555", P + "sli-scope.no-form-2555", SLI, ("eic-unsupported", "ss-2555"), "all"),
    Narrow("odc-2555", P + "odc.no-form-2555", ODC, ("eic-unsupported", "ss-2555"), "odc"),
    Narrow("ss-4563", P + "ss-benefits-scope.no-form-4563", SS, ("ss-puerto-rico", "sli-4563", "ctc-exclusion"), "all"),
    Narrow("sli-4563", P + "sli-scope.no-form-4563", SLI, ("ss-puerto-rico", "ss-4563", "ctc-exclusion"), "all"),
    Narrow("sli-puerto-rico", P + "sli-scope.no-puerto-rico-or-samoa-income", SLI,
           ("ss-puerto-rico", "ctc-exclusion"), "all"),
)}
CONSUMERS = tuple(dict.fromkeys(consumer for narrow in NARROWS.values() for consumer in narrow.consumers))


def read(path: Path) -> Any:
    return json.loads(path.read_bytes())


def write(path: Path, body: Any) -> None:
    text = json.dumps(body, indent=2, sort_keys=True) + "\n"
    rr._check_no_local_paths(text, path.name)
    path.write_text(text, encoding="utf-8")


def next_version(directory: Path, stem: str) -> str:
    pattern = re.compile(re.escape(stem) + r"\.v(\d+)\.json")
    versions = [int(match[1]) for path in directory.glob(stem + ".v*.json")
                if (match := pattern.fullmatch(path.name))]
    return f"v{max(versions, default=0) + 1}"


# --- rule construction --------------------------------------------------------

def ref(name: str) -> dict[str, Any]:
    return {"op": "ref", "name": name}


def category(fact: str, value: str) -> dict[str, Any]:
    return {"op": "category_literal", "fact_type": {"id": fact, "version": "v1"}, "value": value}


def same(fact: str, value: str) -> dict[str, Any]:
    return {"op": "categorical_compare", "cmp": "eq", "left": ref(fact), "right": category(fact, value)}


def choose(when: Any, then: Any, otherwise: Any) -> dict[str, Any]:
    return {"op": "choose", "when": when, "then": then, "else": otherwise}


def branch(name: str, value: Any, reads: tuple[str, ...] = (), activity: str | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {"id": name, "reads_subject_results": [], "requires": list(reads),
                            "pins": [{"id": item, "version": "v1", "role": "input", "origin": "assertion"}
                                     for item in reads],
                            "when": True, "value": value}
    if activity is not None:
        body["activity"] = {"kind": "source_nonempty", "member_fact_types": [{"id": activity, "version": "v1"}]}
    return body


def selection_rule(symbol: str, scope: Any, path: dict[str, Any], default: dict[str, Any], notes: str) -> dict[str, Any]:
    rule_id = P + "rule." + symbol.removeprefix(P)
    return {
        "schema": "rule-artifact.v17", "id": rule_id, "scope": scope, "role": "computation",
        "requires": [], "pins": [], "when": True, "citations": [], "publishes": symbol,
        "blocked": {"code": "DEPENDENCY_ABSENT", "missing": []},
        "selection": {"mode": "exclusive_presence", "conflict": "refuse", "paths": [path], "default": default,
                      "refusal": {"code": "DEPENDENCY_INVALID", "missing": [rule_id + ".conflict"], "pins": []}},
        "notes": notes,
    }


def proof_rule(source: Source, scope: Any, design: str) -> dict[str, Any]:
    """1 when the current recorded answer has the proving value; 0 otherwise or with none.

    The presence control reads the answer and proves whatever its value.
    """
    proving = choose(same(source.fact, source.proves), 1, 1 if design == "presence" else 0)
    return selection_rule(
        source.proof, scope, branch("recorded", proving, (source.fact,), source.fact), branch("neither", 0),
        f"{source.note} 1 when the current answer is {source.proves!r}; 0 for any other answer or none. "
        "Zero is never an answer; only effective answers read this result.")


def effective_rule(narrow: Narrow, scope: Any, design: str) -> dict[str, Any]:
    """The current explicit narrower answer; else a proving source; else ask the narrower question."""
    proofs = tuple(SOURCES[key].proof for key in narrow.sources)
    tests = [{"op": "compare", "cmp": "eq", "left": ref(proof), "right": 1} for proof in proofs]
    proved = tests[0] if len(tests) == 1 else {"op": "any", "args": tests}
    explicit = choose(same(narrow.fact, "yes"), category(narrow.fact, "yes"), category(narrow.fact, "no"))
    ask = {"op": "block", "code": "DEPENDENCY_ABSENT", "missing": [narrow.fact]}
    return selection_rule(
        narrow.effective, scope,
        branch("answered", explicit, (narrow.fact,), INERT if design == "answer-blind" else narrow.fact),
        branch("neither", choose(proved, category(narrow.fact, GIVES), ask), proofs),
        "The current explicit answer wins and no other answer is read. Otherwise a current proving answer "
        f"({', '.join(proof.removeprefix(P) for proof in proofs)}) settles it as {GIVES!r}; otherwise "
        "the existing question is asked.")


def redirect(node: Any, old: str, new: str, counts: Counter[str]) -> Any:
    """Every read of ``old`` in a consumer becomes a read of ``new``.

    Expression refs, dependency lists (``requires``, ``missing``) and input pins
    move; category literals keep naming the fact type whose values they are.
    """
    if isinstance(node, list):
        return [redirect(child, old, new, counts) for child in node]
    if not isinstance(node, dict):
        return node
    if node.get("op") == "ref" and node.get("name") == old:
        counts["ref"] += 1
        return {**node, "name": new}
    out = {}
    for key, value in node.items():
        if key in {"requires", "missing"} and isinstance(value, list):
            counts[key] += value.count(old)
            out[key] = [new if item == old else item for item in value]
        elif key == "pins" and isinstance(value, list):
            out[key] = []
            for pin in value:
                if isinstance(pin, dict) and pin.get("id") == old:
                    counts["pin"] += 1
                    pin = {**pin, "id": new}
                out[key].append(pin)
        elif key in {"notes", "citations", "fact_type"}:
            out[key] = value
        else:
            out[key] = redirect(value, old, new, counts)
    return out


def build(root: Path, design: str = "safe") -> dict[str, Any]:
    root = root.resolve()
    content, releases = root / "content", root / "releases"
    shutil.copytree(BASE.content, content)
    shutil.copytree(BASE.releases, releases)
    # Drop the published Track 1 files before building the current scratch successor
    # from v114 at the same version coordinates.
    published = HERE / "track1-build.json"
    for name in read(published)["published"] if published.exists() else ():
        for folder in (content, releases):
            if (folder / name).exists():
                (folder / name).unlink()
    package_version = next_version(content, "package.core-calculations")
    registry_version = next_version(content, "published-packages")
    release_version = next_version(releases, rr.RELEASE_STEM)
    package = read(BASE.package_path)
    adopted = {member["id"]: member for member in package["members"]}
    scope = read(content / "rule.eic.line12a-proves-not-claimable.v1.json")["scope"]
    members: list[dict[str, Any]] = []
    entrypoints: list[dict[str, Any]] = []
    report: dict[str, Any] = {"redirects": {}, "consumers": {}, "rules": []}

    def add(rule: dict[str, Any]) -> None:
        rule["version"] = next_version(content, rule["id"].removeprefix(P))
        target = content / f"{rule['id'].removeprefix(P)}.{rule['version']}.json"
        assert not target.exists()
        write(target, rule)
        members.append({"op": "add", "new": {key: rule[key] for key in ("id", "version", "role", "schema")}})
        report["rules"].append(f"{rule['id'].removeprefix(P + 'rule.')}@{rule['version']}")

    for source in SOURCES.values():
        add(proof_rule(source, scope, design))
    for narrow in NARROWS.values():
        add(effective_rule(narrow, scope, design))
    for consumer_id in CONSUMERS:
        old = adopted[consumer_id]
        stem = consumer_id.removeprefix(P)
        found = [path for path in content.glob(stem + "*.json")
                 if (body := read(path)).get("id") == consumer_id and body.get("version") == old["version"]]
        assert len(found) == 1, (consumer_id, found)
        consumer = read(found[0])
        # Some v1 consumers are stored without a version suffix; never reuse a version.
        consumer["version"] = f"v{max(int(old['version'][1:]) + 1, int(next_version(content, stem)[1:]))}"
        for narrow in (narrow for narrow in NARROWS.values() if consumer_id in narrow.consumers):
            counts: Counter[str] = Counter()
            consumer = redirect(consumer, narrow.fact, narrow.effective, counts)
            assert counts["ref"] > 0, (narrow.key, consumer_id, counts)
            report["redirects"][f"{narrow.key}@{stem.removeprefix('rule.')}"] = dict(sorted(counts.items()))
        target = content / f"{stem}.{consumer['version']}.json"
        assert not target.exists()
        write(target, consumer)
        members.append({"op": "replace", "old": old,
                        "new": {key: consumer[key] for key in ("id", "version", "role", "schema")}})
        entry = {"id": consumer_id, "version": old["version"]}
        if entry in package["entrypoints"]:
            entrypoints.append({"op": "replace", "old": entry, "new": {**entry, "version": consumer["version"]}})
        report["consumers"][stem.removeprefix("rule.")] = [old["version"], consumer["version"]]
    changes = root / "changes.json"
    write(changes, {"package_version": package_version, "release_version": release_version,
                    "members": members, "entrypoints": entrypoints})
    output = root / "validated"
    result = generate_to_directory(BASE.package_path, BASE.surface().package_registry_path,
                                   BASE.release_path, content, changes, output)
    assert not result["inherited_inconsistencies"], result["inherited_inconsistencies"]
    for name, target in (
        ("package.json", content / f"package.core-calculations.{package_version}.json"),
        ("registry.json", content / f"published-packages.{registry_version}.json"),
        ("release.json", releases / f"{rr.RELEASE_STEM}.{release_version}.json"),
    ):
        assert not target.exists()
        shutil.copyfile(output / name, target)
    (root / "core.json").write_text(json.dumps({
        "version": package_version, "registry": registry_version, "release_version": release_version,
        "content": str(content), "releases": str(releases), "loader_from": BASE.version}))
    report.update(design=design, versions=[package_version, registry_version, release_version])
    print(json.dumps(report, sort_keys=True))
    return report


@contextmanager
def retired_sale_policy(core: Any):
    """Give the scratch core v114's exact retired-companion set in memory."""
    from packages.derivation import live

    original = live.retired_sale_companions

    def inherited(package_id: str, version: str) -> Any:
        if package_id == P + "package.core-calculations" and version == core.version:
            version = BASE.version
        return original(package_id, version)

    live.retired_sale_companions = inherited
    try:
        yield
    finally:
        live.retired_sale_companions = original


# --- synthetic cases ------------------------------------------------------------

@cache
def template(name: str) -> tuple[dict[str, Any], ...]:
    """Complete returns that answer every question v114 asks and reach the consumers.

    ``all``: single, wages 50,000 with the base W-2; one SSA-1099 with 12,000
    benefits and box 6 zero (line 6b); one Form 1099-DIV with 40 foreign tax
    and box 4 zero (Schedule 3 line 1); one Form 1098-E with 800 interest
    (Schedule 1 line 21); Schedule 8812 line 2d. ``odc``: joint, wages 7,000,
    a parent as other dependent (both ODC TIN gates and the ODC Form 2555
    answer) with the credit's answers. ``ctc``: joint, wages 30,000, one
    counted child (the CTC spouse gate). ``all-joint``: ``all`` filed jointly.
    ``part-ii-b``: single, wages 15,000, three counted children, so Schedule
    8812 Part II-B (line 22) is read.
    """
    if name in {"odc", "ctc"}:
        hoh = load(MILESTONES / "hoh-eic-evidence/probe.py", "bap_hoh_eic_probe", owner=OWNER)
        return tuple(hoh.build({"odc": "mfj/parent/7000", "ctc": "mfj/child/30000"}[name]))
    from tests import test_derived_answers as derived
    from tests import test_form_1099_withholding as fw
    from tests.helpers import current_core_returns as ccr

    prior = load(MILESTONES / "answers-record-proves-evidence/probe.py", "bap_arp_probe", owner=OWNER)
    if name == "part-ii-b":
        return tuple(prior.complete(ccr.part_ii_b_return(box4=300.0, box6=200.0, core="v88")))
    joint = name == "all-joint"
    acts = ccr.state_taxpayer_facts(derived._return(joint=joint), core="v88")
    if joint:
        for fact in ("spouse-over-65", "spouse-blind"):
            fw._assert(acts, f"demo.bap.{fact}", P + fact, (), False)
    fw._social_security(acts, [12000.0], witness=None)
    acts = ccr._record_members(acts, fw.SSA_B6_FAMILY, [0.0], tag="bapb6",
                               entities={"statement": "demo.fw.ssa.stmt.0"})
    acts = ccr.add_foreign_tax_1099div(acts, [40.0])
    acts = ccr._record_members(acts, P + "f1099div.b4", [0.0], tag="bapb4",
                               entities={"payer": "demo.ccr.b70.payer", "statement": "demo.ccr.b70.statement"})
    acts = ccr.add_student_loan_interest_1098e(acts, [800.0])
    return tuple(prior.complete(acts))


def without(acts: list[dict[str, Any]], *facts: str) -> list[dict[str, Any]]:
    h = rr._get_harness()
    return h.renumber([act for act in acts
                       if act.get("payload", {}).get("finding", {}).get("fact_id", "").split("|")[0] not in facts])


def answered(acts: Any, answers: dict[str, str | None], tag: str) -> list[dict[str, Any]]:
    """``acts`` with exactly these return-level answers for the named facts (None: none)."""
    h = rr._get_harness()
    acts = without(copy.deepcopy(list(acts)), *answers)
    for fact, value in answers.items():
        if value is not None:
            acts = h.say(acts, fact, value, f"bap.{tag}.{fact.removeprefix(P)}")
    return acts


def corrected(acts: list[dict[str, Any]], fact: str, value: str, tag: str) -> list[dict[str, Any]]:
    """A later current assertion of ``fact`` replacing the earlier one (free supersession)."""
    h = rr._get_harness()
    out = copy.deepcopy(acts)
    fact_id = h.fact_id_for(fact, (("tax-year", h.YEAR),))
    h._add(out, "assertion", {"finding": h._attested(f"demo.bap.{tag}.corrected", fact_id, value)})
    return h.renumber(out)


def retracted(acts: list[dict[str, Any]], finding_id: str) -> list[dict[str, Any]]:
    h = rr._get_harness()
    out = copy.deepcopy(acts)
    h._add(out, "finding-retracted", {"finding_id": finding_id})
    return h.renumber(out)


def other(value: str) -> str:
    return {"yes": "no", "no": "yes"}[value]


def answer_id(tag: str, fact: str) -> str:
    return f"demo.sfa.answer.bap.{tag}.{fact.removeprefix(P)}"


def tag(case: str) -> str:
    return case.replace("/", ".")


def narrow_cases(narrow: Narrow) -> dict[str, tuple[list[dict[str, Any]], list[Any]]]:
    """Each case: its act list and its expected [class, narrow fact] on the successor.

    ``same``: the narrow's own question stays where v114 asks it. ``moves``:
    it disappears. Other narrowers may also be settled in the same list (a
    source here can be another narrow's answer); check_row holds every list
    to the page contract either way.
    """
    base = template(narrow.template)
    n, k = narrow.fact, narrow.key
    sources = [SOURCES[key] for key in narrow.sources]
    proving = {source.fact: source.proves for source in sources}
    silent = {source.fact: None for source in sources}
    cases = {
        f"{k}/explicit-agree": ({n: GIVES, **proving}, "same"),
        f"{k}/explicit-disagree": ({n: other(GIVES), **proving}, "same"),
        f"{k}/explicit-only": ({n: GIVES, **silent}, "same"),
        f"{k}/neither": ({n: None, **silent}, "same"),
    }
    out = {case: (answered(base, answers, tag(case)), [expected, n]) for case, (answers, expected) in cases.items()}
    for source in sources:
        prefix = f"{k}/{source.key}"
        alone = {n: None, **silent}
        out[f"{prefix}/proved"] = (
            answered(base, {**alone, source.fact: source.proves}, tag(f"{prefix}/proved")), ["moves", n])
        out[f"{prefix}/other"] = (
            answered(base, {**alone, source.fact: other(source.proves)}, tag(f"{prefix}/other")), ["same", n])
        stale = answered(base, {**alone, source.fact: source.proves}, tag(f"{prefix}/corrected-stops"))
        out[f"{prefix}/corrected-stops"] = (
            corrected(stale, source.fact, other(source.proves), tag(f"{prefix}/corrected-stops")), ["same", n])
        late = answered(base, {**alone, source.fact: other(source.proves)}, tag(f"{prefix}/corrected-proves"))
        out[f"{prefix}/corrected-proves"] = (
            corrected(late, source.fact, source.proves, tag(f"{prefix}/corrected-proves")), ["moves", n])
        gone = answered(base, {**alone, source.fact: source.proves}, tag(f"{prefix}/retracted"))
        out[f"{prefix}/retracted"] = (
            retracted(gone, answer_id(tag(f"{prefix}/retracted"), source.fact)), ["same", n])
    return out


@cache
def synthetic_cases() -> dict[str, tuple[list[dict[str, Any]], list[Any]]]:
    cases: dict[str, tuple[list[dict[str, Any]], list[Any]]] = {
        f"template/{name}": (list(template(name)), ["same", None]) for name in ("all", "all-joint", "odc", "ctc")}
    for narrow in NARROWS.values():
        cases.update(narrow_cases(narrow))
    line24z, ira = NARROWS["line24z"], NARROWS["ira"]
    base = template("all")
    cases["ss/both-proved"] = (answered(base, {line24z.fact: None, ira.fact: None}, "ss.both"), ["moves", line24z.fact])
    cases["ss/one-proved-one-asked"] = (answered(
        base, {line24z.fact: None, ira.fact: None, SOURCES["line20"].fact: "no"}, "ss.one"), ["moves", line24z.fact])
    claimed, line12a = NARROWS["sli-claimed"], SOURCES["line12a"]
    joint = template("all-joint")
    cases["sli-claimed/joint/proved"] = (answered(joint, {claimed.fact: None, line12a.fact: "no"}, "jt.p"), ["moves", claimed.fact])
    cases["sli-claimed/joint/other"] = (answered(joint, {claimed.fact: None, line12a.fact: "yes"}, "jt.o"), ["same", claimed.fact])
    cases.update(part_ii_b_cases())
    return {"synthetic/bap/" + key: value for key, value in cases.items()}


def part_ii_b_cases() -> dict[str, tuple[list[dict[str, Any]], list[Any]]]:
    """Line 15 on a Schedule 8812 Part II-B return, where line 22 reads it.

    With no line 15 answer and Schedule 2 Part II "no other taxes" recorded,
    line 22 and the refundable credit lines after it publish; with neither
    answer, or a non-proving one, the line 15 question stays where v114 asks it.
    """
    narrow, source = NARROWS["sch1-line15"], SOURCES["schedule2-part-ii"]
    base, n = template("part-ii-b"), narrow.fact
    cases = {
        "neither": ({n: None, source.fact: None}, "same"),
        "explicit-only": ({n: GIVES, source.fact: None}, "same"),
        "proved": ({n: None, source.fact: source.proves}, "moves"),
        "other": ({n: None, source.fact: other(source.proves)}, "same"),
    }
    out: dict[str, tuple[list[dict[str, Any]], list[Any]]] = {"part-ii-b/template": (list(base), ["same", None])}
    for case, (answers, expected) in cases.items():
        out[f"part-ii-b/{case}"] = (answered(base, answers, tag(f"p2b/{case}")), [expected, n])
    return out


# --- corpus and replay ----------------------------------------------------------

def prior_probe() -> Any:
    owner = OWNER + ".prior"
    load(MILESTONES / "eic-claimable-derived-evidence/scratch_core.py", "scratch_core", owner=owner)
    return load(MILESTONES / "capture-once-inventory-evidence/probe.py", "bap_capture_probe", owner=owner)


def corpus() -> list[tuple[str, Any]]:
    lists = prior_probe().corpus()
    lists += [(key, acts) for key, (acts, _) in synthetic_cases().items()]
    keys = [key for key, _ in lists]
    assert len(keys) == len(set(keys))
    return lists


def prepare(directory: Path) -> None:
    directory.mkdir()
    lists = corpus()
    write(directory / "census.json", {key: digest(acts) for key, acts in lists})
    write(directory / "expected.json", {key: expected for key, (_, expected) in synthetic_cases().items()})
    for index in range(3):
        write(directory / f"input-{index}.json", lists[index::3])
    print(len(lists), "lists")


def prepare_sales(directory: Path) -> None:
    owner = OWNER + ".sales"
    prior = MILESTONES / "sale-amounts-once-evidence"
    load(prior / "collection_probe.py", "collection_probe", owner=owner)
    load(prior / "track1_probe.py", "track1_probe", owner=owner)
    sales = load(prior / "track2_sales.py", "bap_prior_sales", owner=owner)
    cases = [("synthetic/sales/" + case.name, sales.make_acts(case)) for case in sales.cases()]
    assert len(cases) == len({key for key, _ in cases})
    write(directory / "sale-census.json", {key: digest(acts) for key, acts in cases})
    for index in range(3):
        write(directory / f"sale-input-{index}.json", cases[index::3])
    print(len(cases), "sale lists")


def paired(key: str, acts: Any, cores: tuple[Any, Any], capture: bool = False) -> tuple[Any, Any]:
    run_id = "demo.bap." + digest(key)[:20]
    try:
        migrated = migrate_recorded_acts(acts)
    except Exception as exc:
        failed = {"outcome": "error", "error": "migration:" + type(exc).__name__, "message": str(exc)}
        return failed, failed
    before = rr.saved_output(cores[0], migrated, run_id, capture_publications=capture)
    policy = retired_sale_policy(cores[1]) if cores[1].loader_from else nullcontext()
    with policy:
        after = rr.saved_output(cores[1], migrated, run_id, capture_publications=capture)
    return before, after


def saved_snapshot(saved: Any) -> Any:
    if saved["outcome"] == "success":
        return rr.snapshot(saved["model"], saved["report"])
    return rr.failure_snapshot(saved["outcome"], saved["error"], saved["message"])


def page(saved: Any) -> dict[str, Any]:
    if saved["outcome"] != "success":
        return {}
    return {field["id"]: {name: field["resolved"].get(name)
                          for name in ("value", "disposition", "explain", "reasons")}
            for field in saved["model"]["sections"]}


def compare_saved(before: Any, after: Any) -> dict[str, Any]:
    left, right = map(saved_snapshot, (before, after))
    differences = rr.diff_snapshots(left, right)
    page_a, page_b = page(before), page(after)
    return {"outcomes": [left["outcome"], right["outcome"]],
            "errors": [snap["records"] for snap in (left, right) if snap["outcome"] != "success"],
            "page": {name: [page_a.get(name), page_b.get(name)] for name in sorted(page_a.keys() | page_b.keys())
                     if page_a.get(name) != page_b.get(name)},
            "surfaces": dict(Counter(diff["kind"] for diff in differences)),
            "kinds": dict(Counter("/".join((diff["kind"], diff["change"], diff["attribute"]))
                                  for diff in differences)),
            "delta": digest(differences)}


def compare_list(key: str, acts: Any, cores: tuple[Any, Any]) -> dict[str, Any]:
    return compare_saved(*paired(key, acts, cores))


def questions(entry: Any) -> list[str]:
    return [reason.get("sentence") for reason in (entry or {}).get("reasons") or []]


def narrow_questions() -> dict[str, str]:
    """Each narrower fact's existing question sentence, from v114's adopted questions."""
    adopted = {(member["id"], member["version"]) for member in read(BASE.package_path)["members"]}
    facts = {narrow.fact for narrow in NARROWS.values()}
    out = {}
    for path in sorted(BASE.content.glob("input-question.*.json")):
        body = read(path)
        if (body["id"], body["version"]) in adopted and body["fact_type"]["id"] in facts:
            out[body["fact_type"]["id"]] = body["question"]
    return out


def check_row(key: str, row: dict[str, Any], expected: Any, asked: set[str], own: dict[str, str]) -> None:
    """The page contract for every list, and each synthetic case's expected class.

    A saved field may change only if it was blocked. A field that names its
    questions keeps naming a subset: every question it stops naming is an
    existing narrower question, and it names no new one. A field that published
    (or showed its guard does not hold) named only narrower questions. A
    blocked field that named no question (a narrower fact without a question
    citizen was missing) may name the
    questions that remain once that fact is settled.

    ``expected`` is [class, narrow fact]. ``same``: no field stops asking the
    narrow's own question. ``moves``: a field stops asking it, or, for a
    narrow without a question citizen, some field moves.
    """
    for name, (old, new) in row["page"].items():
        assert old and new and old["disposition"] == "blocked", (key, name, old)
        before, after = set(questions(old)), set(questions(new))
        assert before - after <= asked, (key, name, before, after)
        assert not after - before or not before, (key, name, before, after)
        if new["disposition"] == "blocked":
            assert after != before, (key, name, before, after)
        else:
            # A settled input can also show that a worksheet's guard does not hold
            # (``guard_inapplicable``: no value); ``agreement`` checks every such
            # field against v114's fully answered result.
            assert not after and new["disposition"] in {"published_value", "computed_zero",
                                                        "guard_inapplicable"}, (key, name, new)
    if expected is None:
        return
    kind, fact = expected
    question = own.get(fact)
    dropped = [name for name, (old, new) in row["page"].items()
               if question in questions(old) and question not in questions(new)]
    if kind == "same":
        assert not dropped, (key, dropped)
        if question is None:
            assert not row["page"], (key, sorted(row["page"]))
    else:
        assert dropped if question else row["page"], (key, sorted(row["page"]))


def summarize(inputs: Path, parts: list[Path]) -> dict[str, Any]:
    expected = read(inputs / "census.json")
    sale_cases = read(inputs / "sale-census.json")
    assert not expected.keys() & sale_cases.keys(), "overlapping input keys"
    expected.update(sale_cases)
    classes = read(inputs / "expected.json")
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
        assert all(expected.get(key) == value for key, value in case_digests.items()), \
            "replay case digest differs from census"
        results.update(rows)
    assert results.keys() == expected.keys(), "replay census differs"
    own = narrow_questions()
    asked = set(own.values())
    names: dict[str, str] = {}
    for narrow in NARROWS.values():
        if (question := own.get(narrow.fact)) is not None:  # a grouped sentence names every narrow it asks
            names[question] = "+".join(filter(None, (names.get(question), narrow.key)))

    def label(question: str) -> str:
        """A narrower question by its narrow's key; any other by a digest of its sentence."""
        return names.get(question) or "q-" + digest(question)[:12]

    for key, row in results.items():
        assert row["outcomes"][0] == row["outcomes"][1], (key, row["outcomes"])
        if row["errors"]:
            assert row["errors"][0] == row["errors"][1], (key, row["errors"])
        if not key.startswith("synthetic/"):
            assert not row["page"], "a recorded return's saved fields moved"
        check_row(key, row, classes.get(key), asked, own)
    return {
        "cores": fingerprints,
        "lists": len(results), "inputs_sha256": digest(expected),
        "outcomes": dict(Counter(row["outcomes"][0] for row in results.values())),
        "errors": {key: row["errors"][0] for key, row in results.items() if row["errors"]},
        "page_changes": {key: {name: [[side["disposition"], side["value"], [label(q) for q in questions(side)]]
                                      for side in sides]
                               for name, sides in row["page"].items()}
                         for key, row in results.items() if row["page"]},
        "question_labels": {label(q): q for row in results.values() for sides in row["page"].values()
                            for side in sides for q in questions(side)},
        "surface_deltas_sha256": digest({key: row["delta"] for key, row in results.items()}),
        "surface_difference_counts": dict(sum((Counter(row["surfaces"]) for row in results.values()), Counter())),
        "recorded_difference_kinds": dict(sum((Counter(row["kinds"]) for key, row in results.items()
                                               if not key.startswith("synthetic/")), Counter())),
    }


# --- controls -------------------------------------------------------------------

def findings(saved: Any) -> dict[str, Any]:
    return {finding["symbol"]: finding for finding in saved.get("findings", {}).values() if finding.get("symbol")}


def provenance(saved: Any, narrow: Narrow) -> dict[str, Any]:
    """Value and input pins (named by symbol when derived) of the narrow's effective answer and proofs."""
    found = findings(saved)
    by_id = {finding["id"]: symbol.removeprefix(P) for symbol, finding in found.items()}
    out = {}
    for symbol in (narrow.effective, *(SOURCES[key].proof for key in narrow.sources)):
        if symbol in found:
            out[symbol.removeprefix(P)] = {
                "value": found[symbol]["value"],
                "inputs": sorted(by_id.get(pin["id"], pin["id"]) for pin in found[symbol]["pins"]
                                 if pin["role"] == "input")}
    return out


def provenance_list(key: str, acts: Any, cores: tuple[Any, Any]) -> dict[str, Any]:
    """The successor run's provenance for the narrow a synthetic case key names."""
    narrow = NARROWS[key.split("/")[2]]
    run_id = "demo.bap." + digest(key)[:20]
    with retired_sale_policy(cores[1]):
        saved = rr.saved_output(cores[1], migrate_recorded_acts(acts), run_id, capture_publications=True)
    assert saved["outcome"] == "success", (key, saved.get("error"))
    return provenance(saved, narrow)


# Use the CTC source to isolate the SLI territorial question on the page.
PRESENCE_SOURCE = {"sli-puerto-rico": "ctc-exclusion"}


def presence_case(narrow: Narrow) -> tuple[str, list[dict[str, Any]], list[Any]]:
    key = f"synthetic/bap/{narrow.key}/{PRESENCE_SOURCE.get(narrow.key, narrow.sources[0])}/other"
    return key, synthetic_cases()[key][0], synthetic_cases()[key][1]


def run_controls(safe: Path, blind: Path, presence: Path, workers: int) -> dict[str, Any]:
    from tests import evidence_loader

    cases = synthetic_cases()
    for narrow in NARROWS.values():
        presence_case(narrow)  # build every control list before worker processes spawn
    if evidence_loader.current_owner():  # park the harness copies before worker processes spawn
        evidence_loader.release(evidence_loader.current_owner())
    # SAFE may also name a published successor version (Track 1: v115).
    cores = {name: (BASE, rr.resolve_core(path / "core.json" if path.is_dir() else str(path)))
             for name, path in (("safe", safe), ("answer-blind", blind), ("presence", presence))}
    own = narrow_questions()
    asked = set(own.values())
    narrow_keys = [key for key in cases if key.split("/")[2] in NARROWS]
    rows = rr.replay([(key, cases[key][0]) for key in narrow_keys], cores["safe"], provenance_list, workers=workers)
    out: dict[str, Any] = {"provenance": {key.removeprefix("synthetic/bap/"): row for key, row in rows.items()},
                           "answer_blind": {}, "presence": {}, "mutations": {}}
    # An answer-blind effective rule lets a proving answer override a recorded
    # explicit disagreement. A presence-only proof lets a non-proving answer
    # prove. The safe successor does neither (its rows hold to check_row).
    chosen = {"answer-blind": [(f"synthetic/bap/{narrow.key}/explicit-disagree",
                                *cases[f"synthetic/bap/{narrow.key}/explicit-disagree"])
                               for narrow in NARROWS.values()],
              "presence": [presence_case(narrow) for narrow in NARROWS.values()]}
    for design, rows_ in chosen.items():
        keys = [key for key, _, _ in rows_]
        expectations = {key: expected for key, _, expected in rows_}
        lists = [(key, acts) for key, acts, _ in rows_]
        good = rr.replay(lists, cores["safe"], compare_list, workers=workers)
        bad = rr.replay(lists, cores[design], compare_list, workers=workers)
        for key in keys:
            check_row(key, good[key], expectations[key], asked, own)
            # The explicit "no" blocks the line on v114 without asking; the blind
            # rule overrides it. The presence rule drops the asked question.
            question = None if design == "answer-blind" else own.get(expectations[key][1])
            moved = sorted(name for name, (old, new) in bad[key]["page"].items()
                           if question is None or (question in questions(old) and question not in questions(new)))
            assert moved, (design, key, sorted(bad[key]["page"]))
            out[design.replace("-", "_")][key.split("/")[2]] = moved
    for key in ("synthetic/bap/template/all", "synthetic/bap/ss/both-proved"):
        before, after = paired(key, cases[key][0], cores["safe"])
        baseline = saved_snapshot(before)
        expected = rr.diff_snapshots(baseline, saved_snapshot(after))
        for mutation, entry in rr.standard_controls(after["model"], after["report"]).items():
            if not entry["available"] or entry["must"] != "reject":
                continue
            changed = {"outcome": "success", "model": entry["model"], "report": entry["report"]}
            assert rr.diff_snapshots(baseline, saved_snapshot(changed)) != expected, (key, mutation)
            out["mutations"][mutation] = "rejected"
    return out


def agreement(pins: dict[str, Any]) -> dict[str, int]:
    """Every field a proof newly publishes equals what v114 publishes with every answer recorded.

    Each synthetic case is its template with answers removed or changed, so
    the fully answered template on v114 is the explicit-answer result.
    """
    expected = {}
    for name in ("all", "all-joint", "odc", "ctc", "part-ii-b"):
        saved = rr.saved_output(BASE, list(template(name)), "demo.bap.agreement." + name)
        assert saved["outcome"] == "success", name
        expected[name] = {section["id"]: [section["resolved"]["disposition"], section["resolved"].get("value")]
                          for section in saved["model"]["sections"]}
    checked = 0
    for key, changes in pins["page_changes"].items():
        narrow = key.split("/")[2]
        name = ("all-joint" if "/joint/" in key else "part-ii-b" if narrow == "part-ii-b"
                else NARROWS[narrow].template if narrow in NARROWS else "all")
        for line, (_, after) in changes.items():
            if after[0] != "blocked":
                assert after[:2] == expected[name][line], (key, line, after, expected[name][line])
                checked += 1
    return {"published_fields_checked": checked, "differing": 0}


def check_provenance(result: dict[str, Any]) -> None:
    """The effective answer pins the explicit assertion, or the proofs; a proof pins the current source."""
    rows = result["provenance"]
    for narrow in NARROWS.values():
        k, effective = narrow.key, narrow.effective.removeprefix(P)
        order = [SOURCES[key].proof.removeprefix(P) for key in narrow.sources]
        agree = rows[f"{k}/explicit-agree"][effective]
        assert agree == {"value": GIVES, "inputs": [answer_id(tag(f"{k}/explicit-agree"), narrow.fact)]}, k
        disagree = rows[f"{k}/explicit-disagree"][effective]
        assert disagree == {"value": other(GIVES),
                            "inputs": [answer_id(tag(f"{k}/explicit-disagree"), narrow.fact)]}, k
        assert effective not in rows[f"{k}/neither"], k
        for position, source in enumerate(SOURCES[key] for key in narrow.sources):
            prefix, proof = f"{k}/{source.key}", source.proof.removeprefix(P)
            # ``any`` stops at the first proving helper: the effective answer pins
            # the helpers read up to and including it, in source order.
            proofs = sorted(order[:position + 1])
            for suffix, value, pinned in (
                ("proved", "1", answer_id(tag(f"{prefix}/proved"), source.fact)),
                ("corrected-proves", "1", f"demo.bap.{tag(prefix + '/corrected-proves')}.corrected"),
                ("other", "0", answer_id(tag(f"{prefix}/other"), source.fact)),
                ("corrected-stops", "0", f"demo.bap.{tag(prefix + '/corrected-stops')}.corrected"),
            ):
                row = rows[f"{prefix}/{suffix}"]
                assert row[proof] == {"value": value, "inputs": [pinned]}, (prefix, suffix, row[proof])
                if value == "1":
                    assert row[effective] == {"value": GIVES, "inputs": proofs}, (prefix, suffix, row[effective])
                else:
                    assert effective not in row, (prefix, suffix)
            withdrawn = rows[f"{prefix}/retracted"]
            assert withdrawn[proof] == {"value": "0", "inputs": []} and effective not in withdrawn, prefix


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="action", required=True)
    builder = sub.add_parser("build")
    builder.add_argument("directory", type=Path)
    builder.add_argument("--design", choices=DESIGNS, default="safe")
    for name in ("prepare", "prepare-sales"):
        sub.add_parser(name).add_argument("directory", type=Path)
    shard = sub.add_parser("shard")
    shard.add_argument("candidate", type=Path, help="scratch core.json or a published version such as v115")
    shard.add_argument("input", type=Path)
    shard.add_argument("output", type=Path)
    shard.add_argument("--workers", type=int, default=3)
    summary = sub.add_parser("compare")
    summary.add_argument("inputs", type=Path)
    summary.add_argument("parts", type=Path, nargs="+")
    summary.add_argument("--capture", type=Path)
    summary.add_argument("--published", help="the published successor version the parts ran against (Track 1)")
    controls = sub.add_parser("controls")
    for name in ("safe", "blind", "presence"):
        controls.add_argument(name, type=Path)
    controls.add_argument("output", type=Path)
    controls.add_argument("--workers", type=int, default=3)
    sub.add_parser("agreement", help="check proved values against the fully answered templates")
    args = parser.parse_args()
    if args.action == "build":
        args.directory.mkdir()
        build(args.directory, args.design)
    elif args.action == "prepare":
        prepare(args.directory)
    elif args.action == "prepare-sales":
        prepare_sales(args.directory)
    elif args.action == "shard":
        cores = (BASE, rr.resolve_core(args.candidate))
        rr.replay(read(args.input), cores, compare_list, workers=args.workers, part=args.output)
    elif args.action == "compare":
        result = summarize(args.inputs, args.parts)
        # Both candidates use current Track 1 pins. The P0 pins describe the
        # original scratch package, before line 22 and the withdrawal of A15.
        pins = read(PINS)
        assert result["cores"][0] == pins["cores"][0], "replay parts were not run against v114"
        assert result["errors"] == pins["errors"], "replay error set changed"
        if args.published is not None:
            # The published successor has its own fingerprint (production loader, attested release).
            assert result["cores"][1] == rr.core_fingerprint(rr.resolve_core(args.published)), \
                "replay parts were not run against the published successor"
        if args.capture is not None:
            write(args.capture, result)
        elif args.published is not None:
            assert result == pins, "published replay differs from the Track 1 pins"
        else:
            assert {**result, "cores": pins["cores"]} == pins, "scratch replay differs from the Track 1 pins"
        print(result["lists"], result["outcomes"], len(result["page_changes"]), "page-changing lists")
    elif args.action == "agreement":
        print(json.dumps(agreement(read(PINS)), sort_keys=True))
    else:
        result = run_controls(args.safe, args.blind, args.presence, args.workers)
        write(args.output, result)
        check_provenance(result)
        print(json.dumps({key: result[key] for key in ("answer_blind", "presence", "mutations")}, sort_keys=True))


if __name__ == "__main__":
    main()
