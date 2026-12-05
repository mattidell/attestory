"""Loader for the tax content family (First Tax Slice, Track 1).

ADR-0011: the W-2 vocabulary is ordinary kernel ``fact-type.v1`` content
carried in a ``bundle.v1`` — no specialized tax-fact-type schema exists.
ADR-0012: an official form field is a first-class versioned content citizen
validated against the published tax schema directory, distinct from the
derivation output symbol it presents.

Like the derivation loader, every citizen is validated against the
*published* schema files via the kernel SchemaRegistry; a schema mutated out
from under its checksum is a registry defect, never a silent pass. This
module loads declared content only — it contains no runner, no workspace,
and no form-identifier-aware scheduling (E11.3 posture).
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

from packages.derivation.loader import DERIVATION_SCHEMA_DIR
from packages.derivation.package_validation import CLOSURE_MAPPING_SCHEMAS
from packages.derivation.source_authority import (
    validate_listed_family,
    validate_mapping_against_family,
)
from packages.tax import f1099k_box4
from packages.kernel.schema_registry import (
    KERNEL_SCHEMA_DIR,
    SchemaRegistry,
    SchemaValidationError,
)

_PACKAGES_DIR = Path(__file__).resolve().parent.parent
TAX_SCHEMA_DIR = _PACKAGES_DIR / "schemas" / "tax"
TAX_CONTENT_DIR = _PACKAGES_DIR / "content" / "tax" / "2025"

F1099K_BOX4_UNREAD_WITNESS = "tax.us.2025.f1099k.read-by-core-v120-witness"
W2G_UNREAD_WITNESS = "tax.us.2025.w2g.read-by-core-v65-witness"
GAMBLING_LOSS_UNREAD_WITNESS = "tax.us.2025.gambling.read-by-core-v67-witness"
FORM_FIELD_SCHEMA = "form-field.v1"
SOURCE_FAMILY_SCHEMA = "source-family.v1"
SOURCE_FAMILY_SCHEMAS = {"source-family.v1", "source-family.v2"}
CLOSURE_MAPPING_SCHEMA = "source-closure-mapping.v1"
W2_BUNDLE_FILE = "w2.bundle.json"
F1099INT_BUNDLE_FILE = "f1099int.bundle.json"
NOMINEE_ALLOCATION_BUNDLE_FILE = "nominee-allocation.bundle.json"
MORTGAGE_BORROWING_BUNDLE_FILE = "mortgage-borrowing.bundle.json"
SLI_RELATIONSHIP_SOURCE_BUNDLE_FILE = "sli-relationship-source.bundle.v2.json"
F1098_CIRCUMSTANCES_BUNDLE_FILE = "f1098-circumstances.bundle.json"
F1098_CIRCUMSTANCES_BUNDLE_V2_FILE = "f1098-circumstances.bundle.v2.json"
F1099K_BUNDLE_FILE = "f1099k.bundle.json"
F1099K_BUNDLE_V2_FILE = "f1099k.bundle.v2.json"
F1099K_BUNDLE_V3_FILE = "f1099k.bundle.v3.json"
F1099K_CIRCUMSTANCES_BUNDLE_FILE = "f1099k-circumstances.bundle.json"


def _version_rank(version: str) -> int:
    """Return the numeric rank of a schema-validated ``v<N>`` citizen version."""
    return int(version.removeprefix("v"))


_CORE_CALCULATIONS = "tax.us.2025.package.core-calculations"
# Core v75 is the first package on which an unconfirmed constrained family
# names its existing closure question. Earlier cores keep the recorded block.
_CLOSURE_QUESTION_COVERAGE_FROM = 75


def unconfirmed_family_names_closure_question(package_id: str, version: str) -> bool:
    """Whether this adopted package names an unconfirmed family's closure question.

    On from core-calculations v75. The runner and the presentation projection
    both read this switch. A package that is not core-calculations, or an
    earlier core, keeps the recorded member-validation block and the
    selection-only reason. No schema carries the switch: it is the adopted
    package id and version, the same key a companion declaration uses.
    """
    if package_id != _CORE_CALCULATIONS:
        return False
    if not version.startswith("v") or not version[1:].isdigit():
        return False
    return _version_rank(version) >= _CLOSURE_QUESTION_COVERAGE_FROM


# Core v76 is the first package on which a blocked count inside any also
# names the refs of the later arms, when a compared set already has a member.
_LATER_ANY_ARM_REFS_FROM = 76


def later_any_arm_refs_while_count_blocked(package_id: str, version: str) -> bool:
    """Whether a blocked count inside ``any`` also names the later arms' refs.

    On from core-calculations v76. The runner and the presentation projection
    both read this switch. A package that is not core-calculations, or an
    earlier core, keeps the blocked row and the walk that core recorded.
    Values do not change. No schema carries the switch: it is the adopted
    package id and version, the same key a companion declaration uses.
    """
    if package_id != _CORE_CALCULATIONS:
        return False
    if not version.startswith("v") or not version[1:].isdigit():
        return False
    return _version_rank(version) >= _LATER_ANY_ARM_REFS_FROM


def shows_f8949_row_codes(package_id: str, version: str) -> bool:
    """Whether the adopted core projects Form 8949 column (f) by sale."""
    return (
        package_id == _CORE_CALCULATIONS
        and version.startswith("v")
        and version[1:].isdigit()
        and _version_rank(version) >= 119
    )


# Core v118 is the first package on which a row blocked on its ``requires``
# also names every cause its ``when`` and ``value`` reach whatever the
# unanswered inputs are.
_UNCONDITIONAL_CAUSES_FROM = 118


def unconditional_causes_named(package_id: str, version: str) -> bool:
    """Whether a requires-blocked row also names its unconditional causes.

    On from core-calculations v118. Causes behind an unknown guard, branch,
    condition or earlier ``all`` / ``any`` arm are not named. A package that
    is not core-calculations, or an earlier core, keeps the blocked row that
    core recorded. Values, codes and ``missing[0]`` do not change. No schema
    carries the switch: it is the adopted package id and version.
    """
    if package_id != _CORE_CALCULATIONS:
        return False
    if not version.startswith("v") or not version[1:].isdigit():
        return False
    return _version_rank(version) >= _UNCONDITIONAL_CAUSES_FROM


def settles_decided_causes(package_id: str, version: str) -> bool:
    """Whether the adopted core collects past a determined blocked result."""
    return unconditional_causes_named(package_id, version) and _version_rank(version) >= 121


def selection_causes_named(package_id: str, version: str) -> bool:
    """Whether the adopted core names causes past selection requires."""
    return settles_decided_causes(package_id, version) and _version_rank(version) >= 122


# Core v86 is the first package on which a selection path's collect of its
# activity family is not a symbol dependency. Earlier cores keep the stand-in.
_SELECTION_COLLECT_BY_FAMILY_FROM = 86


def selection_collect_satisfied_by_family(package_id: str, version: str) -> bool:
    """Whether a selection path's collect of its activity family is not a symbol.

    On from core-calculations v86. Package validation stops expecting that
    collect name in the path's requires. An earlier core, or a package that is
    not core-calculations, keeps the recorded stand-in symbol wait. No schema
    carries the switch: it is the adopted package id and version, the same key
    a companion declaration uses.
    """
    if package_id != _CORE_CALCULATIONS:
        return False
    if not version.startswith("v") or not version[1:].isdigit():
        return False
    return _version_rank(version) >= _SELECTION_COLLECT_BY_FAMILY_FROM


# A covered sale recorded with basis_reported_to_irs "no" is not that
# family's admitted member. The kernel companion declaration accepts only
# presence pairs and value domains, so the map is a sibling of that
# declaration, keyed by the same (package id, version). The map names only the
# four covered sale objects core v79 publishes; covered-ltcg is not a member.
COVERED_FLAG_REFUSAL_CODE = "BASIS_NOT_REPORTED_ON_COVERED"
COVERED_FLAG_REFUSAL_SENTENCE = (
    "Record this sale as a noncovered sale. The broker did not report its basis to the IRS."
)
COVERED_FLAG_REFUSAL_OBJECTS: dict[str, str] = {
    "tax.us.2025.f1099b.covered-st-txn": "tax.us.2025.f1099b.covered-st",
    "tax.us.2025.f1099b.covered-lt-txn": "tax.us.2025.f1099b.covered-lt",
    "tax.us.2025.f1099b.covered-w-st-txn": "tax.us.2025.f1099b.covered-w-st",
    "tax.us.2025.f1099b.covered-w-lt-txn": "tax.us.2025.f1099b.covered-w-lt",
}

_IDENTITY_EXCLUSIVITY_EXPLANATION_FROM = 106
IDENTITY_EXCLUSIVITY_COLLISION_CODE = "IDENTITY_EXCLUSIVITY_COLLISION"
IDENTITY_EXCLUSIVITY_COLLISION_SENTENCE = (
    "The same sale was entered in more than one sale category; keep this sale in "
    "only one category and remove the duplicate entry."
)
SALE_COLLISION_CATEGORY_LABELS: dict[str, str] = {
    "tax.us.2025.f1099b.covered-st": "a short-term covered Form 1099-B sale (no adjustment)",
    "tax.us.2025.f1099b.covered-lt": "a long-term covered Form 1099-B sale (no adjustment)",
    "tax.us.2025.f1099b.covered-w-st": "a short-term covered Form 1099-B wash sale (code W)",
    "tax.us.2025.f1099b.covered-w-lt": "a long-term covered Form 1099-B wash sale (code W)",
    "tax.us.2025.f1099b.noncovered-st": "a short-term noncovered Form 1099-B sale (basis not reported to the IRS)",
    "tax.us.2025.f1099b.noncovered-lt": "a long-term noncovered Form 1099-B sale (basis not reported to the IRS)",
    "tax.us.2025.f1099b.code-b-st": "a short-term Form 1099-B sale with corrected basis (code B)",
    "tax.us.2025.f1099b.code-b-lt": "a long-term Form 1099-B sale with corrected basis (code B)",
}


def explains_identity_exclusivity_collision(package_id: str, version: str) -> bool:
    """Whether presentation projection explains cross-family identity collisions.

    On from core-calculations v106. Earlier cores keep pre-v106 empty
    reasons so historical golden fixtures remain unchanged.
    """
    if package_id != _CORE_CALCULATIONS:
        return False
    if not version.startswith("v") or not version[1:].isdigit():
        return False
    return _version_rank(version) >= _IDENTITY_EXCLUSIVITY_EXPLANATION_FROM


_STATEMENT_QUESTION_LABELS_FROM = 106
# ADR 0089 Decision 5: the per-statement questions that name their statement
# are those individuated on one Form 1099-B statement.
STATEMENT_QUESTION_ENTITY_KINDS: frozenset[str] = frozenset({"tax.us.f1099b-statement"})
_F1099B_SALE_KINDS = (
    "covered-st", "covered-lt", "covered-w-st", "covered-w-lt",
    "noncovered-st", "noncovered-lt", "code-b-st", "code-b-lt",
)
# ADR 0089 Decision 2: line 25b runs its box 4 pairing only while some sale
# still needs an amount, and then over every statement. The per-sale
# ``box4-amount-needed`` results (above zero = needed) are the need, so a
# statement whose box 4 the filer said shows nothing is not named.
STATEMENT_QUESTION_NEEDS: dict[str, frozenset[str]] = {
    "tax.us.2025.f1099b.statement-box4-withholding": frozenset(
        f"tax.us.2025.f1099b.{kind}-txn.box4-amount-needed" for kind in _F1099B_SALE_KINDS
    ),
}

# ADR 0089 amendment. The line 25b withholding answers use these exact
# entity keys and a literal tax-year. SSA-1099 has no payer in its identity.
_WITHHOLDING_STATEMENT_QUESTION_ENTITIES: dict[str, dict[str, str]] = {
    "tax.us.2025.f1099int.box4-withholding": {
        "payer": "tax.us.interest-payer", "statement": "tax.us.1099int-statement",
    },
    "tax.us.2025.f1099div.box4-withholding": {
        "payer": "tax.us.dividend-payer", "statement": "tax.us.1099div-statement",
    },
    "tax.us.2025.f1099r.ira-box4-withholding": {
        "payer": "tax.us.ira-payer", "statement": "tax.us.1099r-statement",
    },
    "tax.us.2025.f1099g.box4-withholding": {
        "payer": "tax.us.unemployment-payer", "statement": "tax.us.1099g-statement",
    },
    "tax.us.2025.ssa1099.box6-voluntary-withholding": {
        "statement": "tax.us.ssa1099-statement",
    },
}


def withholding_statement_question_entities(package_id: str, version: str) -> Mapping[str, Mapping[str, str]]:
    """Return the line 25b answer identity shapes admitted from core v109."""
    if labels_statement_questions(package_id, version) and _version_rank(version) >= 109:
        return _WITHHOLDING_STATEMENT_QUESTION_ENTITIES
    return {}


STATEMENT_BROKER_SALES = frozenset(f"tax.us.2025.f1099b.{kind}-txn" for kind in _F1099B_SALE_KINDS)
STATEMENT_BROKER_PAIRINGS: Mapping[str, Mapping[str, frozenset[str]]] = {
    "tax.us.2025.f1099b.statement-box4-withholding": {
        "tax.us.2025.rule.form1040-line25b": STATEMENT_BROKER_SALES,
    },
    "tax.us.2025.f1099b.statement-box7-loss-not-allowed": {
        "tax.us.2025.rule.schedule-d-line16": STATEMENT_BROKER_SALES,
        **{f"tax.us.2025.rule.f1099b.{kind}-txn.box7-loss-check": frozenset({f"tax.us.2025.f1099b.{kind}-txn"})
           for kind in _F1099B_SALE_KINDS},
    },
}
STATEMENT_BROKER_ANCHOR = "tax.us.2025.f1099b.statement-anchor"
STATEMENT_BROKER_ENTITIES: Mapping[str, str] = {
    "statement": "tax.us.f1099b-statement", "broker": "tax.us.f1099b-broker",
}
STATEMENT_BROKER_SALE_ENTITIES: Mapping[str, str] = {
    **STATEMENT_BROKER_ENTITIES, "transaction": "tax.us.f1099b-transaction",
}
STATEMENT_PAYER_INCOME: Mapping[str, frozenset[str]] = {
    "tax.us.2025.f1099int.box4-withholding": frozenset({
        "tax.us.2025.f1099int.box1-interest", "tax.us.2025.f1099int.box3-interest",
        "tax.us.2025.f1099int.box8-tax-exempt-interest", "tax.us.2025.f1099int.box10-market-discount",
    }),
    "tax.us.2025.f1099div.box4-withholding": frozenset({
        "tax.us.2025.f1099div.box1a-ordinary", "tax.us.2025.f1099div.box2a-capital-gain-distribution",
        "tax.us.2025.f1099div.box12-exempt-interest-dividends",
    }),
    "tax.us.2025.f1099r.ira-box4-withholding": frozenset({"tax.us.2025.f1099r.ira-box1-taxable-distribution"}),
    "tax.us.2025.f1099g.box4-withholding": frozenset({"tax.us.2025.f1099g.box1-unemployment"}),
}


def labels_statement_questions(package_id: str, version: str) -> bool:
    """Whether a per-statement Form 1099-B question names its statement (ADR 0089).

    Core-calculations v105 already has all eight per-sale
    ``box4-amount-needed`` rules. ADR 0089 deliberately enables statement
    labels from v106, leaving earlier cores with the unlabelled sentence.
    """
    if package_id != _CORE_CALCULATIONS:
        return False
    if not version.startswith("v") or not version[1:].isdigit():
        return False
    return _version_rank(version) >= _STATEMENT_QUESTION_LABELS_FROM


def labels_empty_selection_blocks(package_id: str, version: str) -> bool:
    """Whether an empty selection block can name its statements (ADR 0089)."""
    return labels_statement_questions(package_id, version) and _version_rank(version) >= 123


def polishes_box7_loss_reasons(package_id: str, version: str) -> bool:
    """Whether this core draws one box 7 loss sentence per line and labels the question.

    From core-calculations v125. The walk still records one loss reason per
    statement. The projection orders those reasons by workspace entry, stamps
    the key from ``box7_loss_reason_group`` on each, and an unanswered box 7
    question on
    the same walk carries its statement's label. Earlier cores stay as recorded.
    """
    return labels_empty_selection_blocks(package_id, version) and _version_rank(version) >= 125


def box7_loss_check_ids() -> tuple[str, ...]:
    """The box 7 loss checks the box 7 pairing declares, in that declaration's order.

    Schedule D line 16 is the consumer of those checks, not one of them.
    """
    pairing = STATEMENT_BROKER_PAIRINGS["tax.us.2025.f1099b.statement-box7-loss-not-allowed"]
    return tuple(rule_id for rule_id in pairing if rule_id.endswith(".box7-loss-check"))


def box7_loss_reason_group(package_id: str, version: str, rule_id: str) -> str | None:
    """Grouping key for one box 7 loss reason, or None when this core does not stamp one.

    The key is the declared check ids joined, shared by every check, so two
    families still draw once. It is not the check's wording. Earlier cores,
    and any rule that is not one of those checks, leave the reason without a key.
    """
    checks = box7_loss_check_ids()
    if rule_id not in checks or not polishes_box7_loss_reasons(package_id, version):
        return None
    return "|".join(checks)


def noncovered_scalar_presence_pairs() -> dict[str, str]:
    """Each noncovered scalar amount requires its sale object on the same identity.

    ADR-0082. A proceeds, basis, or adjustment figure recorded without the sale
    is refused. The sale object may be recorded on its own. Core v79 installs
    these pairs; earlier cores do not.
    """
    pairs: dict[str, str] = {}
    for term in ("st", "lt"):
        sale = f"tax.us.2025.f1099b.noncovered-{term}-txn"
        for kind in ("proceeds", "basis", "adjustment"):
            pairs[f"{sale}.{kind}"] = sale
    return pairs


def no1099b_scalar_presence_pairs() -> dict[str, str]:
    """Each no-Form-1099-B scalar amount requires its sale object on the same identity.

    ADR-0082, as for the noncovered pairs. A box C or box F proceeds, basis, or
    adjustment figure recorded without the sale is refused. Core v80 installs
    these pairs; earlier cores do not.
    """
    pairs: dict[str, str] = {}
    for term in ("st", "lt"):
        sale = f"tax.us.2025.f8949.no1099b-{term}-txn"
        for kind in ("proceeds", "basis", "adjustment"):
            pairs[f"{sale}.{kind}"] = sale
    return pairs


def code_b_scalar_presence_pairs() -> dict[str, str]:
    """Each code B scalar amount requires its sale object on the same identity.

    ADR-0082, as for the noncovered and no-Form-1099-B pairs. A box A or box D
    code B proceeds, basis-shown, or column (g) figure recorded without the sale
    is refused. Core v81 installs these pairs; earlier cores do not.
    """
    pairs: dict[str, str] = {}
    for term in ("st", "lt"):
        sale = f"tax.us.2025.f1099b.code-b-{term}-txn"
        for kind in ("proceeds", "basis", "adjustment"):
            pairs[f"{sale}.{kind}"] = sale
    return pairs


def covered_scalar_presence_pairs() -> dict[str, str]:
    """Each covered and code W scalar amount requires its sale object on the same identity.

    ADR-0082, as for the noncovered, no-Form-1099-B and code B pairs. A line
    1a, 8a, 1b or 8b proceeds, basis, or column (g) figure recorded without its
    own sale is refused: beside another sale, alone, or after its sale is
    removed. Core v82 installs these pairs; earlier cores do not.
    """
    pairs: dict[str, str] = {}
    for kind, scalars in (("covered", ("proceeds", "basis")), ("covered-w", ("proceeds", "basis", "adjustment"))):
        for term in ("st", "lt"):
            sale = f"tax.us.2025.f1099b.{kind}-{term}-txn"
            for scalar in scalars:
                pairs[f"{sale}.{scalar}"] = sale
    return pairs


# Cores that record each sale amount once, on the sale (ADR 0092). Core v111,
# its repair v112, and cores v113 through v125 keep the same sale inputs.
SALE_ONLY_CORES = frozenset(
    (_CORE_CALCULATIONS, version) for version in ("v110", "v111", "v112", "v113", "v114", "v115", "v116", "v117", "v118", "v119", "v120", "v121", "v122", "v123", "v124", "v125")
)


def retired_sale_companions(package_id: str, version: str) -> frozenset[str]:
    """Legacy sale amounts that the sale-only core cannot run beside a sale."""
    if (package_id, version) not in SALE_ONLY_CORES:
        return frozenset()
    return frozenset(
        key
        for pairs in (noncovered_scalar_presence_pairs(), no1099b_scalar_presence_pairs(),
                      code_b_scalar_presence_pairs(), covered_scalar_presence_pairs())
        for key in pairs
    )


def named_covered_flag_refusal_maps() -> dict[tuple[str, str], dict[str, str]]:
    """Packages whose companion declaration names the covered-flag refusal.

    Core v79 is the first package that names it, and cores v80, v81, v82, v83,
    v84, v85, v86, v87, v88, v89, v90, v91, v92, v93 and v94 name the same map. Core v78 and earlier are
    absent, so their runs never consult the map. The map is a sibling of the
    companion declaration: the kernel declaration only carries presence pairs
    and value domains.
    """
    return {
        ("tax.us.2025.package.core-calculations", "v79"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        # Core v80 adds no covered sale object, so it names v79's map.
        ("tax.us.2025.package.core-calculations", "v80"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        # Core v81 adds the code B sale objects. Their basis was reported to the
        # IRS by definition, so they are not in the map; it names v80's map.
        ("tax.us.2025.package.core-calculations", "v81"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        # Core v82 (the sale family audit) adds no sale object, so it names v81's map.
        ("tax.us.2025.package.core-calculations", "v82"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        # Core v83 reads a Form 1099-B box 4 amount. That amount is its own
        # statement-keyed fact, not a covered sale object, so the map is v82's.
        ("tax.us.2025.package.core-calculations", "v83"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        # Core v84 refuses a checked Form 1099-B box 7 only through per-sale
        # verdicts. Those rules add no covered sale object, so the map is v83's.
        ("tax.us.2025.package.core-calculations", "v84"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        # Core v85 asks a return-level yes/no and amount for Form 1099-B box 4
        # on a statement with no sale. Those facts are return-keyed, not covered
        # sale objects, so the map is v84's.
        ("tax.us.2025.package.core-calculations", "v85"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        # Core v86 retires the box 4 amount-symbol stand-in. It adds no covered
        # sale object, so the map is v85's.
        ("tax.us.2025.package.core-calculations", "v86"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        # Core v87 changes only question words and fact titles. It adds no
        # covered sale object, so the map is v86's.
        ("tax.us.2025.package.core-calculations", "v87"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        # Core v88 asks age, blindness, and the separate-return spouse
        # condition. It adds no covered sale object, so the map is v87's.
        ("tax.us.2025.package.core-calculations", "v88"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        # Core v89 adds explanation routing only. It adds no covered sale
        # object, so the map is v88's.
        ("tax.us.2025.package.core-calculations", "v89"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        # Core v90 shows line 12d's four boxes. It adds no covered sale
        # object, so the map is v89's.
        ("tax.us.2025.package.core-calculations", "v90"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        # Core v91 names the eight questions. It adds no covered sale object,
        # so the map is v90's.
        ("tax.us.2025.package.core-calculations", "v91"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        # Core v92 draws line 6c and cites the Schedule 1 top entry. It adds
        # no covered sale object, so the map is v91's.
        ("tax.us.2025.package.core-calculations", "v92"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        # Core v93 names the SSA worksheet questions. It adds no covered
        # sale object, so the map is v92's.
        ("tax.us.2025.package.core-calculations", "v93"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        # Core v94 changes only box 4 requirements and wording; v93's map is unchanged.
        ("tax.us.2025.package.core-calculations", "v94"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        # Core v95 changes declaring names only and carries v94's map.
        ("tax.us.2025.package.core-calculations", "v95"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        # Core v96 changes filer-visible texts only and carries v95's map.
        ("tax.us.2025.package.core-calculations", "v96"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        # Core v97 changes five input-question texts only and carries v96's map.
        ("tax.us.2025.package.core-calculations", "v97"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        # Core v98 adds the head of household and qualifying surviving spouse answers and carries v97's map.
        ("tax.us.2025.package.core-calculations", "v98"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        # Core v99 adds the earned income credit marital-status answer and the separated-spouse question and carries v98's map.
        ("tax.us.2025.package.core-calculations", "v99"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        # Core v100 adds four earned income credit input questions only and carries v99's map.
        ("tax.us.2025.package.core-calculations", "v100"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        # Core v101 adds twenty-six roster member input questions only and carries v100's map.
        ("tax.us.2025.package.core-calculations", "v101"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        # Core v102 routes a qualifying child who has no valid SSN and carries v101's map.
        ("tax.us.2025.package.core-calculations", "v102"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        # Core v103 asks Step 3 question 3 of a head of household with a qualifying child and carries v102's map.
        ("tax.us.2025.package.core-calculations", "v103"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        # Core v104 blocks the preferential ceilings when a claimed head of household or qualifying surviving spouse does not meet that status's tests, and carries v103's map.
        ("tax.us.2025.package.core-calculations", "v104"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        # Core v105 drops the unread inert path from the two married-taxpayer selection rules and carries v104's map.
        ("tax.us.2025.package.core-calculations", "v105"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        # Core v106 adds family-block-explanation.v1 and 6 *.adjustment input questions (ADR 0088) and carries v105's map.
        ("tax.us.2025.package.core-calculations", "v106"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        # Core v107 rewords the 30 sale explanations and 8 sale adjustment questions only and carries v106's map.
        ("tax.us.2025.package.core-calculations", "v107"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        # Core v108 rewords the 4 code B wash-sale explanations only and carries v107's map.
        ("tax.us.2025.package.core-calculations", "v108"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        # Core v109 adds four answer-explanation.v1 citizens (ADR 0091) and carries v108's map.
        ("tax.us.2025.package.core-calculations", "v109"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        ("tax.us.2025.package.core-calculations", "v110"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        # Core v111 derives two answers the record proves and restores the Form 1098 contradiction, and carries v110's map.
        ("tax.us.2025.package.core-calculations", "v111"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        ("tax.us.2025.package.core-calculations", "v112"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        # Core v113 reuses a recorded line 12a No for the credit and adds no covered sale object.
        ("tax.us.2025.package.core-calculations", "v113"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        ("tax.us.2025.package.core-calculations", "v114"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        # Core v115 lets broader recorded answers settle narrower ones and adds no covered sale object.
        ("tax.us.2025.package.core-calculations", "v115"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        ("tax.us.2025.package.core-calculations", "v116"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        # Core v117 rewords blocked line sentences only and carries v116's map.
        ("tax.us.2025.package.core-calculations", "v117"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        # Core v118 republishes v117's members and carries v117's map.
        ("tax.us.2025.package.core-calculations", "v118"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        ("tax.us.2025.package.core-calculations", "v119"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        ("tax.us.2025.package.core-calculations", "v120"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        ("tax.us.2025.package.core-calculations", "v121"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        ("tax.us.2025.package.core-calculations", "v122"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        ("tax.us.2025.package.core-calculations", "v123"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        ("tax.us.2025.package.core-calculations", "v124"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
        # Core v125 changes only box 7 loss wording and how that reason is drawn. It adds no covered sale object.
        ("tax.us.2025.package.core-calculations", "v125"): dict(COVERED_FLAG_REFUSAL_OBJECTS),
    }


def covered_flag_refusal_map(package_id: str, version: str) -> dict[str, str] | None:
    """The object-to-family map when this package's declaration names it.

    ``None`` unless the package has a companion declaration and
    ``named_covered_flag_refusal_maps`` lists it. Callers treat ``None`` as
    the refusal being off.
    """
    key = (package_id, version)
    if key not in domain_package_companion_declarations():
        return None
    objects = named_covered_flag_refusal_maps().get(key)
    if objects is None:
        return None
    return dict(objects)


def domain_companion_presence_pairs() -> dict[str, str | list[str]]:
    """Domain companion-presence pairs enforced at finding admission.

    Production projection (``live_coordinate_run`` → ``project``) must install
    these on its registry. ``tax_registry()`` installs the same map for domain
    loaders and direct registry-path tests.

    Values may be one companion fact-type id or a list of required same-statement
    companions. Presence is always required; optional value-domain restrictions
    live in ``domain_companion_value_domains``.
    """
    return {
        # Form 1099-DIV box-12 route (B12-C3): each box-12 statement member
        # requires an explicit same-statement box-13 absence/zero companion.
        # Kernel enforces presence generically; value domain rejects nonzero
        # without creating Form 6251.
        "tax.us.2025.f1099div.box12-exempt-interest-dividends": (
            "tax.us.2025.f1099div.box13-specified-pab-authority"
        ),
        # Form 1099-G box-1 route (UG-C2): each box-1 statement member requires
        # an explicit same-statement box-4 absence/zero companion. Nonzero is
        # rejected without creating Form 1040 line 25b.
        "tax.us.2025.f1099g.box1-unemployment": (
            "tax.us.2025.f1099g.box4-federal-withholding-authority"
        ),
        # Form W-2G (ADR-0082, core v65): no package before core v65 reads a
        # Form W-2G, so a W-2G amount recorded in a log is refused under any
        # earlier package, naming this witness, rather than silently left out
        # of Schedule 1 line 8b or Form 1040 line 25c. The witness is not a
        # registered fact type, so no log can satisfy it; core v65's
        # package-scoped declaration removes both pairs.
        # Earlier cores cannot read the successor amount. Coverage markers are
        # projected by the runner and cannot be recorded under any core.
        f1099k_box4.BOX4: F1099K_BOX4_UNREAD_WITNESS,
        f1099k_box4.AMOUNT_NEEDED: F1099K_BOX4_UNREAD_WITNESS,
        f1099k_box4.STATEMENT_UNMATCHED: F1099K_BOX4_UNREAD_WITNESS,
        "tax.us.2025.w2g.box1-winnings": W2G_UNREAD_WITNESS,
        "tax.us.2025.w2g.box4-withholding": W2G_UNREAD_WITNESS,
        # Gambling losses (ADR-0082, core v67): no package before core v67 reads
        # a gambling loss entry, so one recorded in a log is refused under any
        # earlier package, naming this witness, rather than silently left out of
        # Schedule A line 16. The witness is not a registered fact type; core
        # v67's package-scoped declaration removes the pair.
        "tax.us.2025.gambling.loss": GAMBLING_LOSS_UNREAD_WITNESS,
        # Form 1099-INT box-8 route (B8-C2): each box-8 statement member
        # requires an explicit same-statement box-9 absence/zero companion.
        # Live production projection must install this pair (box-12 review
        # lesson). Nonzero is rejected without creating Form 6251.
        "tax.us.2025.f1099int.box8-tax-exempt-interest": (
            "tax.us.2025.f1099int.box9-specified-pab-authority"
        ),
        # Form 1099-DIV box-7 direct FTC route (B7-C3/C4): each box-7 member
        # requires an explicit same-statement box-8 companion (country string or
        # RIC not_applicable) and associated same-statement box-1a ordinary
        # dividends (presence only; never invent foreign-income amount from tax).
        "tax.us.2025.f1099div.box7-foreign-tax-paid": [
            "tax.us.2025.f1099div.box8-country-companion",
            "tax.us.2025.f1099div.box1a-ordinary",
        ],
        # Form 1099-R IRA-family route: each collected box-1 member requires
        # an explicit false box-2b-not-determined witness on the same logical
        # statement. The combined IRA/SEP/SIMPLE checkbox and code-7 values
        # are restricted below; box-1/box-2a equality is installed separately
        # as an admission invariant.
        "tax.us.2025.f1099r.ira-box1-taxable-distribution": [
            "tax.us.2025.f1099r.ira-box2a-taxable-amount",
            "tax.us.2025.f1099r.ira-sep-simple-checkbox",
            "tax.us.2025.f1099r.distribution-code",
            "tax.us.2025.f1099r.box2b-not-determined",
        ],
        # Form SSA-1099 ordinary benefits route: each box-5 member requires
        # same-statement box-3, box-4, box-6, recipient, statement-kind, and
        # lump-sum-election companions. Box 3/4/5 equality is enforced in
        # domain equality admission separately from presence.
        "tax.us.2025.ssa1099.box5-net-benefits": [
            "tax.us.2025.ssa1099.box3-benefits-paid",
            "tax.us.2025.ssa1099.box4-repayment",
            "tax.us.2025.ssa1099.box6-withholding",
            "tax.us.2025.ssa1099.recipient",
            "tax.us.2025.ssa1099.statement-kind",
            "tax.us.2025.ssa1099.lump-sum-election",
        ],
        # Form 1098-E box-1 route (T0-2 component 8 / T0-3): each box-1
        # statement member requires an explicit same-statement box-2
        # checked/unchecked companion. A checked box 2 is rejected without
        # silently narrowing or overstating the worksheet's total-interest
        # figure (mirrors the f1099g box-1/box-4 pattern).
        "tax.us.2025.f1098e.box1-student-loan-interest": (
            "tax.us.2025.f1098e.box2-checked-authority"
        ),
    }


def domain_companion_value_domains() -> dict[str, frozenset[object]]:
    """Optional admitted companion value domains beyond fact-type value_schema.

    Absence/zero companions for tax-exempt and withholding authority witnesses
    remain restricted after multi-companion generalization. Box-7 country and
    box-1a companions rely on their fact-type value_schema alone.
    """
    return {
        "tax.us.2025.f1099div.box13-specified-pab-authority": frozenset({None, 0, 0.0}),
        "tax.us.2025.f1099g.box4-federal-withholding-authority": frozenset({None, 0, 0.0}),
        "tax.us.2025.f1098e.box2-checked-authority": frozenset({None, False}),
        "tax.us.2025.f1099int.box9-specified-pab-authority": frozenset({None, 0, 0.0}),
        "tax.us.2025.f1099r.box2b-not-determined": frozenset({False}),
        "tax.us.2025.f1099r.ira-sep-simple-checkbox": frozenset({True}),
        "tax.us.2025.f1099r.distribution-code": frozenset({"7"}),
        "tax.us.2025.ssa1099.box6-withholding": frozenset({None, 0, 0.0}),
        "tax.us.2025.ssa1099.statement-kind": frozenset({"ssa-1099"}),
        "tax.us.2025.ssa1099.lump-sum-election": frozenset({False}),
        "tax.us.2025.ssa1099.recipient": frozenset({"taxpayer", "spouse"}),
    }


def domain_package_companion_declarations() -> dict[tuple[str, str], dict[str, Any]]:
    """Per-package companion declarations, keyed by adopted (package id, version).

    ADR-0082. A package listed here replaces the global presence pairs and value
    domains above for the entries it names, and only under that package; a
    package not listed here (every package published before this mechanism)
    is admitted and read under the global maps exactly as before. An entry is
    ``{"presence_pairs": {subordinate: companion | [companions] | None},
    "value_domains": {companion_type: frozenset | None}}``; ``None`` removes
    the global entry. A published package is immutable, so its (id, version)
    is a stable key; a successor package adds its own entry in the same
    change that publishes it.

    Core calculations v59 (Form 1099 withholding): earlier packages read
    neither Form 1099-G box 4 nor Form SSA-1099 box 6, so each is an
    absent-or-zero authority witness there and a nonzero amount is refused.
    v59 reads both amounts (its own families, summed on Form 1040 line 25b),
    so it removes the 1099-G box-1 pair to the box-4 authority companion,
    drops the box-6 companion from the SSA-1099 box-5 list, and removes both
    companions' absent-or-zero domains. Every other pair and domain stays as
    the global maps declare it. A log recorded under v59 with withholding and
    run under an earlier package is refused with the companion named (ADR-0082
    decision 4), never computed without the withholding.

    Core calculations v60 publishes the Schedule 1 line 10 successor and reads
    the same withholding amounts, so it shares v59's declaration. Core v61
    publishes the line 25b successor that waits for every withholding family's
    closure and reads the same amounts, so it shares it too.
    Core v62 publishes the guarded successors of the box 2a, line 4b, line 6a
    and Schedule D line 1a and 8a rules and reads the same amounts, so it shares
    it as well.
    Core v63 publishes the guarded successors of the attachment and line 2b
    subtotal rules, which wait for their source sets to be closed, and reads
    the same amounts, so it shares it too.
    Core v64 publishes form-field text successors only (no rule or value
    changes), so it shares it as well.
    Core v65 reads Form W-2G box 1 and box 4 (its own families, summed on
    Schedule 1 line 8b and Form 1040 line 25c), so it shares the withholding
    declaration and additionally removes the two W-2G presence pairs that make
    every earlier package refuse a recorded W-2G amount (ADR-0082 decision 4).
    """
    withholding: dict[str, dict[str, Any]] = {
        "presence_pairs": {
            "tax.us.2025.f1099g.box1-unemployment": None,
            "tax.us.2025.ssa1099.box5-net-benefits": [
                "tax.us.2025.ssa1099.box3-benefits-paid",
                "tax.us.2025.ssa1099.box4-repayment",
                "tax.us.2025.ssa1099.recipient",
                "tax.us.2025.ssa1099.statement-kind",
                "tax.us.2025.ssa1099.lump-sum-election",
            ],
        },
        "value_domains": {
            "tax.us.2025.f1099g.box4-federal-withholding-authority": None,
            "tax.us.2025.ssa1099.box6-withholding": None,
        },
    }
    w2g: dict[str, dict[str, Any]] = {
        "presence_pairs": {
            **withholding["presence_pairs"],
            "tax.us.2025.w2g.box1-winnings": None,
            # A box 4 amount credits line 25c only beside the same statement's
            # box 1 winnings, so a withholding amount cannot be taken while the
            # winnings it belongs to are omitted from line 8b.
            "tax.us.2025.w2g.box4-withholding": "tax.us.2025.w2g.box1-winnings",
        },
        "value_domains": dict(withholding["value_domains"]),
    }
    gambling: dict[str, dict[str, Any]] = {
        "presence_pairs": {**w2g["presence_pairs"], "tax.us.2025.gambling.loss": None},
        "value_domains": dict(w2g["value_domains"]),
    }
    return {
        ("tax.us.2025.package.core-calculations", "v59"): withholding,
        ("tax.us.2025.package.core-calculations", "v60"): withholding,
        ("tax.us.2025.package.core-calculations", "v61"): withholding,
        ("tax.us.2025.package.core-calculations", "v62"): withholding,
        ("tax.us.2025.package.core-calculations", "v63"): withholding,
        ("tax.us.2025.package.core-calculations", "v64"): withholding,
        ("tax.us.2025.package.core-calculations", "v65"): w2g,
        # Core v66 changes where lines round (itemization-cents) and asks no new
        # question, so it shares v65's declaration.
        ("tax.us.2025.package.core-calculations", "v66"): w2g,
        # Core v67 reads gambling loss entries (its own family, limited to winnings
        # on Schedule A line 16): v66's declaration, and the loss pair removed.
        ("tax.us.2025.package.core-calculations", "v67"): gambling,
        # Core v68 changes where interest rounds (interest-cents) and asks no new
        # question, so it shares v67's declaration.
        ("tax.us.2025.package.core-calculations", "v68"): gambling,
        # Core v69 only declares the question each closure asks and asks no new
        # question itself, so it shares v68's declaration.
        ("tax.us.2025.package.core-calculations", "v69"): gambling,
        # Core v70 only makes the Schedule A attachment itemize line 16 (a conditional,
        # limited part) and asks no new question, so it shares v69's declaration.
        ("tax.us.2025.package.core-calculations", "v70"): gambling,
        # Core v71 only makes line 25b wait for each statement's withholding answer (a count check,
        # as line 25a has for Form W-2) and asks no new companion, so it shares v70's declaration.
        ("tax.us.2025.package.core-calculations", "v71"): gambling,
        # Core v72 only declares the question a filer answers to supply eight missing amounts and asks
        # no new question itself, so it shares v71's declaration.
        ("tax.us.2025.package.core-calculations", "v72"): gambling,
        # Core v73 only declares the question for each scope answer and filing status and asks no new
        # companion, so it shares v72's declaration.
        ("tax.us.2025.package.core-calculations", "v73"): gambling,
        # Core v74 reads a recorded Form 1098 in place of the mortgage scope answer, and skips the
        # Form 1116 answer when box 7 is over the cap. It asks no new companion, so it shares v73's
        # declaration.
        ("tax.us.2025.package.core-calculations", "v74"): gambling,
        # Core v75 names an unconfirmed family's existing closure question. It asks no new
        # companion, so it shares v74's declaration. Without this entry, v75 would fall back
        # to the global maps and refuse amounts v74 admits.
        ("tax.us.2025.package.core-calculations", "v75"): gambling,
        # Core v76 names a closure that was already knowable, and a later withholding
        # ref while a count is blocked. It asks no new companion, so it shares v75's
        # declaration. Without this entry, v76 would fall back to the global maps and
        # refuse amounts v75 admits.
        ("tax.us.2025.package.core-calculations", "v76"): gambling,
        # Core v77 pairs each statement with its own withholding row. It asks no new
        # companion, so it shares v76's declaration. Without this entry, v77 would
        # fall back to the global maps and refuse amounts v76 admits.
        ("tax.us.2025.package.core-calculations", "v77"): gambling,
        # Core v78 only replaces explain text on form fields. It asks no new
        # companion, so it shares v77's declaration. Without this entry, v78 would
        # fall back to the global maps and refuse amounts v77 admits.
        ("tax.us.2025.package.core-calculations", "v78"): gambling,
        # Core v79 reads a noncovered sale from a filer-supplied basis. Each
        # proceeds, basis, and adjustment figure requires its sale object
        # (ADR-0082). The covered-flag refusal is named beside this declaration,
        # not inside it. Without this entry, v79 would fall back to the global
        # maps and refuse amounts v78 admits.
        ("tax.us.2025.package.core-calculations", "v79"): {
            "presence_pairs": {**gambling["presence_pairs"], **noncovered_scalar_presence_pairs()},
            "value_domains": dict(gambling["value_domains"]),
        },
        # Core v80 reads a sale with no Form 1099-B (Form 8949 boxes C and F)
        # from filer-supplied proceeds and basis. Each of its proceeds, basis,
        # and adjustment figures requires its sale object, as v79's noncovered
        # figures do. Without this entry, v80 would fall back to the global maps
        # and refuse amounts v79 admits.
        ("tax.us.2025.package.core-calculations", "v80"): {
            "presence_pairs": {
                **gambling["presence_pairs"],
                **noncovered_scalar_presence_pairs(),
                **no1099b_scalar_presence_pairs(),
            },
            "value_domains": dict(gambling["value_domains"]),
        },
        # Core v81 reads a Form 1099-B sale whose reported basis is wrong (Form
        # 8949 boxes A and D, code B). Each of its proceeds, basis-shown, and
        # column (g) figures requires its sale object, as v80's figures do.
        # Without this entry, v81 would fall back to the global maps and refuse
        # amounts v80 admits.
        ("tax.us.2025.package.core-calculations", "v81"): {
            "presence_pairs": {
                **gambling["presence_pairs"],
                **noncovered_scalar_presence_pairs(),
                **no1099b_scalar_presence_pairs(),
                **code_b_scalar_presence_pairs(),
            },
            "value_domains": dict(gambling["value_domains"]),
        },
        # Core v82 (the sale family audit) adds no sale amount and no sale
        # object. It carries v81's declaration, code B pairs included, and adds
        # the covered and code W pairs, so a line 1a, 8a, 1b or 8b amount row
        # with no sale of its own is refused as the other kinds' rows are.
        # Without this entry, v82 would fall back to the global maps and
        # refuse amounts v81 admits.
        ("tax.us.2025.package.core-calculations", "v82"): {
            "presence_pairs": {
                **gambling["presence_pairs"],
                **noncovered_scalar_presence_pairs(),
                **no1099b_scalar_presence_pairs(),
                **code_b_scalar_presence_pairs(),
                **covered_scalar_presence_pairs(),
            },
            "value_domains": dict(gambling["value_domains"]),
        },
        # Core v83 reads Form 1099-B box 4 as one nonnegative amount per
        # statement. That amount's identity is the statement and the tax year,
        # not a scalar sibling of a sale object, so it takes no presence pair.
        # require_paired asks it once per sale statement. Line 25b adds every
        # current amount, including one recorded after its statement's sales
        # are gone. v83 carries every scalar presence pair and value domain
        # v82 carries. Without this entry, v83 would fall back to the global
        # maps and refuse amounts v82 admits.
        ("tax.us.2025.package.core-calculations", "v83"): {
            "presence_pairs": {
                **gambling["presence_pairs"],
                **noncovered_scalar_presence_pairs(),
                **no1099b_scalar_presence_pairs(),
                **code_b_scalar_presence_pairs(),
                **covered_scalar_presence_pairs(),
            },
            "value_domains": dict(gambling["value_domains"]),
        },
        # Core v84 refuses a checked box 7 where a sale on that statement is at
        # a loss. The verdict and check rules add no sale amount and no sale
        # object, so v84 carries every scalar presence pair and value domain
        # v83 carries. Without this entry, v84 would fall back to the global
        # maps and refuse amounts v83 admits.
        ("tax.us.2025.package.core-calculations", "v84"): {
            "presence_pairs": {
                **gambling["presence_pairs"],
                **noncovered_scalar_presence_pairs(),
                **no1099b_scalar_presence_pairs(),
                **code_b_scalar_presence_pairs(),
                **covered_scalar_presence_pairs(),
            },
            "value_domains": dict(gambling["value_domains"]),
        },
        # Core v85 asks a return-level yes/no and amount for Form 1099-B box 4
        # on a statement with no sale. Those facts add no sale object or amount
        # pair, so v85 carries every scalar presence pair and value domain v84
        # carries. Without this entry, v85 would fall back to the global maps
        # and refuse amounts v84 admits.
        ("tax.us.2025.package.core-calculations", "v85"): {
            "presence_pairs": {
                **gambling["presence_pairs"],
                **noncovered_scalar_presence_pairs(),
                **no1099b_scalar_presence_pairs(),
                **code_b_scalar_presence_pairs(),
                **covered_scalar_presence_pairs(),
            },
            "value_domains": dict(gambling["value_domains"]),
        },
        # Core v86 retires the box 4 amount-symbol stand-in and the subtotal's
        # inert path. Those edits add no sale object or amount pair, so v86
        # carries every scalar presence pair and value domain v85 carries.
        # Without this entry, v86 would fall back to the global maps and
        # refuse amounts v85 admits.
        ("tax.us.2025.package.core-calculations", "v86"): {
            "presence_pairs": {
                **gambling["presence_pairs"],
                **noncovered_scalar_presence_pairs(),
                **no1099b_scalar_presence_pairs(),
                **code_b_scalar_presence_pairs(),
                **covered_scalar_presence_pairs(),
            },
            "value_domains": dict(gambling["value_domains"]),
        },
        # Core v87 changes only question words and fact titles. It adds no
        # sale object or amount pair, so v87 carries every scalar presence
        # pair and value domain v86 carries. Without this entry, v87 would
        # fall back to the global maps and refuse amounts v86 admits.
        ("tax.us.2025.package.core-calculations", "v87"): {
            "presence_pairs": {
                **gambling["presence_pairs"],
                **noncovered_scalar_presence_pairs(),
                **no1099b_scalar_presence_pairs(),
                **code_b_scalar_presence_pairs(),
                **covered_scalar_presence_pairs(),
            },
            "value_domains": dict(gambling["value_domains"]),
        },
        # Core v88 asks age, blindness, and the separate-return spouse
        # condition. It adds no sale object or amount pair, so v88 carries
        # every scalar presence pair and value domain v87 carries. Without
        # this entry, v88 would fall back to the global maps and refuse
        # amounts v87 admits.
        ("tax.us.2025.package.core-calculations", "v88"): {
            "presence_pairs": {
                **gambling["presence_pairs"],
                **noncovered_scalar_presence_pairs(),
                **no1099b_scalar_presence_pairs(),
                **code_b_scalar_presence_pairs(),
                **covered_scalar_presence_pairs(),
            },
            "value_domains": dict(gambling["value_domains"]),
        },
        # Core v89 adds explanation routing and two question citizens. It adds
        # no sale object or amount pair, so it carries v88's declaration.
        # Without this entry, v89 would fall back to the global maps and refuse
        # amounts v88 admits.
        ("tax.us.2025.package.core-calculations", "v89"): {
            "presence_pairs": {
                **gambling["presence_pairs"],
                **noncovered_scalar_presence_pairs(),
                **no1099b_scalar_presence_pairs(),
                **code_b_scalar_presence_pairs(),
                **covered_scalar_presence_pairs(),
            },
            "value_domains": dict(gambling["value_domains"]),
        },
        # Core v90 shows line 12d's four boxes. It adds no sale object or
        # amount pair, so it carries v89's declaration. Without this entry,
        # v90 would fall back to the global maps and refuse amounts v89 admits.
        ("tax.us.2025.package.core-calculations", "v90"): {
            "presence_pairs": {
                **gambling["presence_pairs"],
                **noncovered_scalar_presence_pairs(),
                **no1099b_scalar_presence_pairs(),
                **code_b_scalar_presence_pairs(),
                **covered_scalar_presence_pairs(),
            },
            "value_domains": dict(gambling["value_domains"]),
        },
        # Core v91 names the eight questions. It adds no sale object or amount
        # pair, so it carries v90's declaration. Without this entry, v91 would
        # fall back to the global maps and refuse amounts v90 admits.
        ("tax.us.2025.package.core-calculations", "v91"): {
            "presence_pairs": {
                **gambling["presence_pairs"],
                **noncovered_scalar_presence_pairs(),
                **no1099b_scalar_presence_pairs(),
                **code_b_scalar_presence_pairs(),
                **covered_scalar_presence_pairs(),
            },
            "value_domains": dict(gambling["value_domains"]),
        },
        # Core v92 draws line 6c and cites the Schedule 1 top entry. It adds
        # no sale object or amount pair, so it carries v91's declaration.
        # Without this entry, v92 would fall back to the global maps and refuse
        # amounts v91 admits.
        ("tax.us.2025.package.core-calculations", "v92"): {
            "presence_pairs": {
                **gambling["presence_pairs"],
                **noncovered_scalar_presence_pairs(),
                **no1099b_scalar_presence_pairs(),
                **code_b_scalar_presence_pairs(),
                **covered_scalar_presence_pairs(),
            },
            "value_domains": dict(gambling["value_domains"]),
        },
        # Core v93 adds question citizens only and carries v92's declaration.
        ("tax.us.2025.package.core-calculations", "v93"): {
            "presence_pairs": {
                **gambling["presence_pairs"],
                **noncovered_scalar_presence_pairs(),
                **no1099b_scalar_presence_pairs(),
                **code_b_scalar_presence_pairs(),
                **covered_scalar_presence_pairs(),
            },
            "value_domains": dict(gambling["value_domains"]),
        },
        # Core v94 carries v93's companion declaration without additions.
        ("tax.us.2025.package.core-calculations", "v94"): {
            "presence_pairs": {
                **gambling["presence_pairs"],
                **noncovered_scalar_presence_pairs(),
                **no1099b_scalar_presence_pairs(),
                **code_b_scalar_presence_pairs(),
                **covered_scalar_presence_pairs(),
            },
            "value_domains": dict(gambling["value_domains"]),
        },
        # Core v95 names failing Exception 1 criteria and carries v94 unchanged.
        ("tax.us.2025.package.core-calculations", "v95"): {
            "presence_pairs": {
                **gambling["presence_pairs"],
                **noncovered_scalar_presence_pairs(),
                **no1099b_scalar_presence_pairs(),
                **code_b_scalar_presence_pairs(),
                **covered_scalar_presence_pairs(),
            },
            "value_domains": dict(gambling["value_domains"]),
        },
        # Core v96 changes filer-visible texts only and carries v95's declaration.
        ("tax.us.2025.package.core-calculations", "v96"): {
            "presence_pairs": {
                **gambling["presence_pairs"],
                **noncovered_scalar_presence_pairs(),
                **no1099b_scalar_presence_pairs(),
                **code_b_scalar_presence_pairs(),
                **covered_scalar_presence_pairs(),
            },
            "value_domains": dict(gambling["value_domains"]),
        },
        # Core v97 changes five input-question texts only and carries v96's declaration.
        ("tax.us.2025.package.core-calculations", "v97"): {
            "presence_pairs": {
                **gambling["presence_pairs"],
                **noncovered_scalar_presence_pairs(),
                **no1099b_scalar_presence_pairs(),
                **code_b_scalar_presence_pairs(),
                **covered_scalar_presence_pairs(),
            },
            "value_domains": dict(gambling["value_domains"]),
        },
        # Core v98 adds two return-level answers and one rule successor and carries v97's declaration.
        ("tax.us.2025.package.core-calculations", "v98"): {
            "presence_pairs": {
                **gambling["presence_pairs"],
                **noncovered_scalar_presence_pairs(),
                **no1099b_scalar_presence_pairs(),
                **code_b_scalar_presence_pairs(),
                **covered_scalar_presence_pairs(),
            },
            "value_domains": dict(gambling["value_domains"]),
        },
        # Core v99 adds one return-level answer, a new rule and two rule successors and carries v98's declaration.
        ("tax.us.2025.package.core-calculations", "v99"): {
            "presence_pairs": {
                **gambling["presence_pairs"],
                **noncovered_scalar_presence_pairs(),
                **no1099b_scalar_presence_pairs(),
                **code_b_scalar_presence_pairs(),
                **covered_scalar_presence_pairs(),
            },
            "value_domains": dict(gambling["value_domains"]),
        },
        # Core v100 adds four earned income credit input questions only and carries v99's declaration.
        ("tax.us.2025.package.core-calculations", "v100"): {
            "presence_pairs": {
                **gambling["presence_pairs"],
                **noncovered_scalar_presence_pairs(),
                **no1099b_scalar_presence_pairs(),
                **code_b_scalar_presence_pairs(),
                **covered_scalar_presence_pairs(),
            },
            "value_domains": dict(gambling["value_domains"]),
        },
        # Core v101 adds twenty-six roster member input questions only and carries v100's declaration.
        ("tax.us.2025.package.core-calculations", "v101"): {
            "presence_pairs": {
                **gambling["presence_pairs"],
                **noncovered_scalar_presence_pairs(),
                **no1099b_scalar_presence_pairs(),
                **code_b_scalar_presence_pairs(),
                **covered_scalar_presence_pairs(),
            },
            "value_domains": dict(gambling["value_domains"]),
        },
        # Core v102 routes a qualifying child who has no valid SSN and carries v101's declaration.
        ("tax.us.2025.package.core-calculations", "v102"): {
            "presence_pairs": {
                **gambling["presence_pairs"],
                **noncovered_scalar_presence_pairs(),
                **no1099b_scalar_presence_pairs(),
                **code_b_scalar_presence_pairs(),
                **covered_scalar_presence_pairs(),
            },
            "value_domains": dict(gambling["value_domains"]),
        },
        # Core v103 asks Step 3 question 3 of a head of household with a qualifying child and carries v102's declaration.
        ("tax.us.2025.package.core-calculations", "v103"): {
            "presence_pairs": {
                **gambling["presence_pairs"],
                **noncovered_scalar_presence_pairs(),
                **no1099b_scalar_presence_pairs(),
                **code_b_scalar_presence_pairs(),
                **covered_scalar_presence_pairs(),
            },
            "value_domains": dict(gambling["value_domains"]),
        },
        # Core v104 blocks the preferential ceilings when a claimed head of household or qualifying surviving spouse does not meet that status's tests, and carries v103's declaration.
        ("tax.us.2025.package.core-calculations", "v104"): {
            "presence_pairs": {
                **gambling["presence_pairs"],
                **noncovered_scalar_presence_pairs(),
                **no1099b_scalar_presence_pairs(),
                **code_b_scalar_presence_pairs(),
                **covered_scalar_presence_pairs(),
            },
            "value_domains": dict(gambling["value_domains"]),
        },
        # Core v105 drops the unread inert path from the two married-taxpayer selection rules and carries v104's declaration.
        ("tax.us.2025.package.core-calculations", "v105"): {
            "presence_pairs": {
                **gambling["presence_pairs"],
                **noncovered_scalar_presence_pairs(),
                **no1099b_scalar_presence_pairs(),
                **code_b_scalar_presence_pairs(),
                **covered_scalar_presence_pairs(),
            },
            "value_domains": dict(gambling["value_domains"]),
        },
        # Core v106 adds family-block-explanation.v1 and 6 *.adjustment input questions (ADR 0088) and carries v105's declaration.
        ("tax.us.2025.package.core-calculations", "v106"): {
            "presence_pairs": {
                **gambling["presence_pairs"],
                **noncovered_scalar_presence_pairs(),
                **no1099b_scalar_presence_pairs(),
                **code_b_scalar_presence_pairs(),
                **covered_scalar_presence_pairs(),
            },
            "value_domains": dict(gambling["value_domains"]),
        },
        # Core v107 rewords the 30 sale explanations and 8 sale adjustment questions only and carries v106's declaration.
        ("tax.us.2025.package.core-calculations", "v107"): {
            "presence_pairs": {
                **gambling["presence_pairs"],
                **noncovered_scalar_presence_pairs(),
                **no1099b_scalar_presence_pairs(),
                **code_b_scalar_presence_pairs(),
                **covered_scalar_presence_pairs(),
            },
            "value_domains": dict(gambling["value_domains"]),
        },
        # Core v108 rewords the 4 code B wash-sale explanations only and carries v107's declaration.
        ("tax.us.2025.package.core-calculations", "v108"): {
            "presence_pairs": {
                **gambling["presence_pairs"],
                **noncovered_scalar_presence_pairs(),
                **no1099b_scalar_presence_pairs(),
                **code_b_scalar_presence_pairs(),
                **covered_scalar_presence_pairs(),
            },
            "value_domains": dict(gambling["value_domains"]),
        },
        # Core v109 adds four answer-explanation.v1 citizens (ADR 0091) and carries v108's declaration.
        ("tax.us.2025.package.core-calculations", "v109"): {
            "presence_pairs": {
                **gambling["presence_pairs"],
                **noncovered_scalar_presence_pairs(),
                **no1099b_scalar_presence_pairs(),
                **code_b_scalar_presence_pairs(),
                **covered_scalar_presence_pairs(),
            },
            "value_domains": dict(gambling["value_domains"]),
        },
        # Sale columns now publish from their sale; only the independent
        # gambling declaration carries over.
        ("tax.us.2025.package.core-calculations", "v110"): {
            "presence_pairs": dict(gambling["presence_pairs"]),
            "value_domains": dict(gambling["value_domains"]),
        },
        # Core v111 derives two answers the record proves and restores the
        # Form 1098 contradiction, and carries v110's declaration.
        ("tax.us.2025.package.core-calculations", "v111"): {
            "presence_pairs": dict(gambling["presence_pairs"]),
            "value_domains": dict(gambling["value_domains"]),
        },
        ("tax.us.2025.package.core-calculations", "v112"): {
            "presence_pairs": dict(gambling["presence_pairs"]),
            "value_domains": dict(gambling["value_domains"]),
        },
        # Core v113 reuses a recorded line 12a No for the credit and carries v112's declaration.
        ("tax.us.2025.package.core-calculations", "v113"): {
            "presence_pairs": dict(gambling["presence_pairs"]),
            "value_domains": dict(gambling["value_domains"]),
        },
        # Core v114 derives residual box 4 presence and carries v113's declaration.
        ("tax.us.2025.package.core-calculations", "v114"): {
            "presence_pairs": dict(gambling["presence_pairs"]),
            "value_domains": dict(gambling["value_domains"]),
        },
        # Core v115 lets broader recorded answers settle narrower ones and carries v114's declaration.
        ("tax.us.2025.package.core-calculations", "v115"): {
            "presence_pairs": dict(gambling["presence_pairs"]),
            "value_domains": dict(gambling["value_domains"]),
        },
        ("tax.us.2025.package.core-calculations", "v116"): {
            "presence_pairs": dict(gambling["presence_pairs"]),
            "value_domains": dict(gambling["value_domains"]),
        },
        # Core v117 rewords blocked line sentences only and carries v116's declaration.
        ("tax.us.2025.package.core-calculations", "v117"): {
            "presence_pairs": dict(gambling["presence_pairs"]),
            "value_domains": dict(gambling["value_domains"]),
        },
        # Core v118 republishes v117's members unchanged; a blocked row names
        # every unconditional cause. It carries v117's declaration.
        ("tax.us.2025.package.core-calculations", "v118"): {
            "presence_pairs": dict(gambling["presence_pairs"]),
            "value_domains": dict(gambling["value_domains"]),
        },
        ("tax.us.2025.package.core-calculations", "v119"): {
            "presence_pairs": dict(gambling["presence_pairs"]),
            "value_domains": dict(gambling["value_domains"]),
        },
        **{
            core: {
                "presence_pairs": {
                    **gambling["presence_pairs"],
                    f1099k_box4.BOX4: None,
                },
                "value_domains": dict(gambling["value_domains"]),
            }
            for core in sorted(f1099k_box4.CORES)
        },
    }


def domain_companion_equality_pairs() -> dict[str, str]:
    """Same-statement numeric equality witnesses for bounded tax families."""
    return {
        "tax.us.2025.f1099r.ira-box1-taxable-distribution": (
            "tax.us.2025.f1099r.ira-box2a-taxable-amount"
        ),
    }


def install_domain_companion_equalities(registry: SchemaRegistry) -> SchemaRegistry:
    """Install same-statement equality admission invariants."""
    registry.companion_equality_pairs.update(domain_companion_equality_pairs())
    return registry


def domain_migration_resolution_policies() -> dict[str, str]:
    """Migration id -> opt-in resolution policy, enforced generically by
    ``packages.kernel.findings.apply_migration_adoption`` (ADR-0072
    Decision 4).

    ``tax.us.2025.scheduleb-accrued-interest.succession``'s v1 artifact
    presents a claim for any then-current legacy finding; without this
    policy, adoption would immediately retire the predecessor type
    regardless of that finding's value, silently discarding a live legacy
    claim genuinely unrelated to any new pairing, with no refusal and no
    trace. "resolved-required" refuses adoption outright while any
    predecessor fact this migration would retire -- live or withdrawn --
    last recorded a nonzero value.

    A nonzero legacy claim blocks migration. The only currently accepted
    resolution is a same-identity correction to a genuinely zero value
    (the same free same-identity correction ADR-0072's amount-collision
    case already uses), never by asserting zero for a claim that is still
    true. Withdrawing a nonzero claim (an ordinary member-transition
    removal, ADR-0017) does **not** resolve it, with or without naming
    ``corresponds_to_fact_id`` (``act-member-transition.v3``): no accepted
    mechanism can check a claimed representation transfer against
    anything, since the predecessor fact type carries no obligation,
    payer, or report identity -- a real, current, but domain-wrong
    correspondence would otherwise let a genuinely distinct nonzero claim
    be discarded. Withdrawal only matters for a claim whose value was
    already genuinely zero, where it migrates without naming any
    replacement. Whether to build a genuine representation-transfer
    adjudication act that could let a nonzero claim resolve honestly
    remains an explicit, undecided owner question (see ADR-0072 and the
    open owner-held questions in
    ``docs/phases/engine-breadth/engine-breadth-roadmap.md``); this policy does not
    approximate that decision with a structural proxy.
    """
    return {
        "tax.us.2025.scheduleb-accrued-interest.succession": "resolved-required",
    }


def install_domain_migration_resolution_policies(registry: SchemaRegistry) -> SchemaRegistry:
    """Install domain migration-resolution policies on a published registry."""
    registry.migration_resolution_policies.update(domain_migration_resolution_policies())
    return registry


def domain_scoped_supersession_declarations() -> list[dict[str, Any]]:
    """ADR 0077 Part 5: the one scoped-supersession declaration.

    A new current Form 1098-E box 1 finding is refused at ``ActLog.append``
    while a current statement inclusion names that statement, unless it is
    the one successor its reviewed-scope evidence binds. The kernel reads
    this map generically (``packages.kernel.findings.enforce_new_write_
    invariants``) and never names the form, the inclusion, or the evidence
    kinds; every domain name it needs is declared here.

    ``reviewed_scope.binds`` is in role order: the source finding the review
    saw, the corrected value, and the correction identity. The successor's
    corrected-statement evidence carries the correction identity under that
    same field name. A fresh copy is returned on every call.
    """
    return [
        {
            "source_fact_type": "tax.us.2025.f1098e.box1-student-loan-interest",
            "dependent_fact_type": "tax.us.2025.sli.statement-inclusion-relationship",
            "dependent_keys_not_identifying_source": ["borrowing"],
            "reviewed_scope": {
                "evidence_kind": "tax.student-loan.relationship-answer",
                "correction_path": ["recognition_context", "statement_correction"],
                "source_field": "statement_fact_id",
                "scope_field": "scope",
                "scopes": ["amount-only", "inclusion-added", "inclusion-removed", "inclusion-uncertain"],
                "refresh_field": "refreshes_inclusion_applicability",
                "binds": ["reviewed_statement_finding_id", "corrected_box1_total", "source_correction_id"],
                "successor_evidence_kind": "tax.form-1098e-corrected-statement-source",
            },
        }
    ]


def install_domain_scoped_supersession(registry: SchemaRegistry) -> SchemaRegistry:
    """Install the Part 5 declaration, replacing any earlier copy (idempotent).

    ``packages.kernel.act_log.ActLog`` refuses to be built over a registry
    that carries no new-write declaration, so every writer runs the step.
    """
    setattr(registry, "scoped_supersession_declarations", domain_scoped_supersession_declarations())
    return registry


def install_domain_companion_presence(registry: SchemaRegistry) -> SchemaRegistry:
    """Install domain companion-presence pairs on an existing published registry.

    Idempotent: re-applying the same pairs is a no-op for equal keys.

    Also installs migration-resolution policies (``install_domain_
    migration_resolution_policies``) and the ADR 0077 Part 5 scoped-
    supersession declaration (``install_domain_scoped_supersession``): this
    function's exact call sites (``tax_registry()`` below and
    ``packages.derivation.live.live_coordinate_run``) are the two places
    every registry a workspace fold or production run actually uses gets
    domain maps layered onto it, so folding those installs in here -- rather
    than adding a third call site to each -- reaches the live path without
    touching ``packages/derivation/live.py``.
    """
    # The new box 4 fact is a family member even in the live projection
    # registry. The historical box 4 type keeps its plain-assertion route.
    registry.family_member_predicates.add(f1099k_box4.BOX4)
    registry.companion_presence_pairs.update(domain_companion_presence_pairs())
    domains = getattr(registry, "companion_value_domains", None)
    if domains is None:
        registry.companion_value_domains = {}
        domains = registry.companion_value_domains
    domains.update(domain_companion_value_domains())
    declarations = getattr(registry, "package_companion_declarations", None)
    if declarations is None:
        registry.package_companion_declarations = {}
        declarations = registry.package_companion_declarations
    declarations.update(domain_package_companion_declarations())
    install_domain_migration_resolution_policies(registry)
    install_domain_scoped_supersession(registry)
    return registry


def domain_declaration_signal_contradictions() -> list[dict[str, str]]:
    """Domain declaration/signal contradictions enforced at finding admission.

    Production projection (``live_coordinate_run`` → ``project``) must install
    these on its registry. ``tax_registry()`` installs the same list for domain
    loaders and direct registry-path tests.
    """
    return [
        # ADR-0038 decision 5 / ADR-0050 decisions 2 and 4: a current "no"
        # capital-gain-distributions declaration and the
        # CAPITAL_GAIN_DISTRIBUTION_RECORDED signal may never both be current.
        {
            "declaration_fact_type": "tax.us.2025.capital-gain-distributions",
            "declaration_value": "no",
            "signal_fact_type": "tax.us.2025.f1099div.box2a-capital-gain-distribution",
        },
        # Path A (no-f1099int-tax-exempt = yes) contradicts any current non-null
        # box-8 tax-exempt interest member. Path B uses declaration = no with a
        # closed box-8 family instead of silently ignoring box-8 amounts.
        {
            "declaration_fact_type": "tax.us.2025.line2a-scope.no-f1099int-tax-exempt",
            "declaration_value": "yes",
            "signal_fact_type": "tax.us.2025.f1099int.box8-tax-exempt-interest",
        },
    ]


def install_domain_declaration_signal_contradictions(
    registry: SchemaRegistry,
) -> SchemaRegistry:
    """Install domain declaration/signal contradictions on a published registry.

    Idempotent for equal rule dicts: skips rules already present.
    """
    existing = {
        (
            rule.get("declaration_fact_type"),
            rule.get("declaration_value"),
            rule.get("signal_fact_type"),
            rule.get("signal_field"),
        )
        for rule in registry.declaration_signal_contradictions
    }
    for rule in domain_declaration_signal_contradictions():
        key = (
            rule.get("declaration_fact_type"),
            rule.get("declaration_value"),
            rule.get("signal_fact_type"),
            rule.get("signal_field"),
        )
        if key not in existing:
            registry.declaration_signal_contradictions.append(dict(rule))
            existing.add(key)
    return registry


def tax_registry() -> SchemaRegistry:
    """A registry spanning the kernel, tax, and derivation schema families.

    Bundle and fact-type content validate against the kernel family;
    form-field content validates against the tax family; source-family
    declarations and closure mappings validate against the derivation
    family. Schema ids are unique across the directories (enforced on
    load).
    """
    reg = SchemaRegistry([KERNEL_SCHEMA_DIR, TAX_SCHEMA_DIR, DERIVATION_SCHEMA_DIR])
    families = load_source_families(reg)
    for family in families.values():
        reg.family_member_predicates.add(family["member_predicate"]["fact_type"])
    # ADR-0035 decision 4: 1099-DIV box 1b (qualified) is a per-statement
    # subset of box 1a (ordinary) - enforced generically by the kernel via
    # the declared pair, at admission, before state mutation is observed.
    reg.subset_invariant_pairs["tax.us.2025.f1099div.box1b-qualified"] = (
        "tax.us.2025.f1099div.box1a-ordinary"
    )
    install_domain_declaration_signal_contradictions(reg)
    install_domain_companion_presence(reg)
    install_domain_companion_equalities(reg)
    return reg


def _load_bundle(filename: str, reg: SchemaRegistry) -> dict[str, Any]:
    bundle: dict[str, Any] = json.loads(
        (TAX_CONTENT_DIR / filename).read_text("utf-8")
    )
    reg.validate_declared(bundle)
    seen: set[str] = set()
    for fact_type in bundle["fact_types"]:
        reg.validate_declared(fact_type)
        if fact_type["id"] in seen:
            raise SchemaValidationError(
                "bundle.v1", [f"duplicate fact-type id in bundle: {fact_type['id']}"]
            )
        seen.add(fact_type["id"])
    return bundle


def load_w2_bundle(registry: SchemaRegistry | None = None) -> dict[str, Any]:
    """Load and strictly validate the 2025 W-2 vocabulary bundle.

    The bundle envelope and every nested fact type validate against their
    declared schema versions. Nested fact-type ids must be unique.
    """
    reg = registry if registry is not None else tax_registry()
    return _load_bundle(W2_BUNDLE_FILE, reg)


def load_f1099int_bundle(registry: SchemaRegistry | None = None) -> dict[str, Any]:
    """Load and strictly validate the 2025 Form 1099-INT box-1 bundle."""
    reg = registry if registry is not None else tax_registry()
    return _load_bundle(F1099INT_BUNDLE_FILE, reg)


def load_nominee_allocation_bundle(registry: SchemaRegistry | None = None) -> dict[str, Any]:
    """Load and strictly validate the nominee-allocation recording bundle.

    Nominee-Allocation Assertion Recording milestone, Track 1. Declares the
    ordinary allocation fact type and its recipient entity kind only -- no
    rule, no derived symbol, no nominee tax consequence.
    """
    reg = registry if registry is not None else tax_registry()
    return _load_bundle(NOMINEE_ALLOCATION_BUNDLE_FILE, reg)


def load_sli_relationship_source_bundle(registry: SchemaRegistry | None = None) -> dict[str, Any]:
    """Load and strictly validate the student-loan relationship bundle, v2.

    v2 keeps v1's three relationship types unchanged and adds the two
    ordinary borrowing answers, the recorded inclusion and financing
    outcomes (cannot tell, no, withdrawn), and the system applicability
    marker that no recorder writes. v1 stays beside it, byte for byte.
    """
    reg = registry if registry is not None else tax_registry()
    return _load_bundle(SLI_RELATIONSHIP_SOURCE_BUNDLE_FILE, reg)


def load_mortgage_borrowing_bundle(registry: SchemaRegistry | None = None) -> dict[str, Any]:
    """Load the narrowly scoped ordinary mortgage-borrowing vocabulary."""
    reg = registry if registry is not None else tax_registry()
    return _load_bundle(MORTGAGE_BORROWING_BUNDLE_FILE, reg)


def load_f1098_circumstances_bundle(
    registry: SchemaRegistry | None = None, *, version: str = "v1",
) -> dict[str, Any]:
    """Load one explicitly selected mortgage vocabulary; the legacy default stays v1."""
    reg = registry if registry is not None else tax_registry()
    if version == "v1":
        filename = F1098_CIRCUMSTANCES_BUNDLE_FILE
    elif version == "v2":
        filename = F1098_CIRCUMSTANCES_BUNDLE_V2_FILE
    else:
        raise ValueError(f"unsupported mortgage circumstances bundle version {version!r}")
    bundle = _load_bundle(filename, reg)
    if bundle.get("version") != version:
        raise SchemaValidationError("bundle.v2", [f"{filename} is not {version}"])
    return bundle


def load_f1099k_bundle(
    registry: SchemaRegistry | None = None, *, version: str = "v1",
) -> dict[str, Any]:
    """Load one explicitly selected Form 1099-K vocabulary bundle; the legacy default stays v1."""
    reg = registry if registry is not None else tax_registry()
    if version == "v1":
        filename = F1099K_BUNDLE_FILE
    elif version == "v2":
        filename = F1099K_BUNDLE_V2_FILE
    elif version == "v3":
        filename = F1099K_BUNDLE_V3_FILE
    else:
        raise ValueError(f"unsupported Form 1099-K bundle version {version!r}")
    bundle = _load_bundle(filename, reg)
    if bundle.get("version") != version:
        raise SchemaValidationError("bundle.v2", [f"{filename} is not {version}"])
    return bundle


def load_f1099k_circumstances_bundle(
    registry: SchemaRegistry | None = None,
) -> dict[str, Any]:
    """Load and strictly validate the Form 1099-K circumstances vocabulary bundle."""
    reg = registry if registry is not None else tax_registry()
    return _load_bundle(F1099K_CIRCUMSTANCES_BUNDLE_FILE, reg)


def load_source_families(
    registry: SchemaRegistry | None = None,
) -> dict[str, dict[str, Any]]:
    """Load every committed source-family declaration, mapped id -> citizen."""
    reg = registry if registry is not None else tax_registry()
    by_id: dict[str, dict[str, Any]] = {}
    for path in sorted(TAX_CONTENT_DIR.glob("family.*.json")):
        citizen: dict[str, Any] = json.loads(path.read_text("utf-8"))
        declared = reg.validate_declared(citizen)
        if declared not in SOURCE_FAMILY_SCHEMAS:
            raise SchemaValidationError(
                SOURCE_FAMILY_SCHEMA,
                [f"{path.name} declares {declared}, not one of {sorted(SOURCE_FAMILY_SCHEMAS)}"],
            )
        existing = by_id.get(citizen["id"])
        if existing is None:
            by_id[citizen["id"]] = citizen
            continue
        if existing["version"] == citizen["version"]:
            raise SchemaValidationError(
                SOURCE_FAMILY_SCHEMA,
                [f"duplicate source-family id/version: {citizen['id']}@{citizen['version']}"],
            )
        if _version_rank(citizen["version"]) > _version_rank(existing["version"]):
            by_id[citizen["id"]] = citizen
    return by_id


def _pinned_family(
    families: dict[str, dict[str, Any]],
    family_id: str,
    version: str,
    reg: SchemaRegistry,
) -> dict[str, Any] | None:
    """The committed declaration a mapping pins, including a historical version."""
    family = families.get(family_id)
    if family is not None and family["version"] != version:
        family = None
    if family is not None:
        return family
    for family_path in sorted(TAX_CONTENT_DIR.glob("family.*.json")):
        candidate = json.loads(family_path.read_text("utf-8"))
        if (
            isinstance(candidate, dict)
            and candidate.get("id") == family_id
            and candidate.get("version") == version
        ):
            reg.validate_declared(candidate)
            return cast(dict[str, Any], candidate)
    return None


def _validate_group_mapping(
    filename: str,
    citizen: dict[str, Any],
    families: dict[str, dict[str, Any]],
    reg: SchemaRegistry,
) -> None:
    """Each family a v4 mapping lists honors its pinned declaration."""
    rows = citizen.get("families")
    if not isinstance(rows, list) or not rows:
        raise SchemaValidationError(
            "source-closure-mapping.v4",
            [f"{filename} lists no families"],
        )
    for row in rows:
        pin = row.get("family") if isinstance(row, dict) else None
        if not isinstance(pin, dict) or "id" not in pin or "version" not in pin:
            raise SchemaValidationError(
                "source-closure-mapping.v4",
                [f"{filename} lists a family with no pin"],
            )
        family = _pinned_family(families, str(pin["id"]), str(pin["version"]), reg)
        if family is None:
            raise SchemaValidationError(
                "source-closure-mapping.v4",
                [f"{filename} pins family {pin['id']}, which no committed declaration provides"],
            )
        validate_listed_family(str(citizen["id"]), row, family)


def load_closure_mappings(
    registry: SchemaRegistry | None = None,
) -> dict[str, dict[str, Any]]:
    """Load every committed closure mapping, validated against its family.

    Each mapping validates against the published schema *and* against the
    declaration it pins (ADR-0014/0016): a mapping whose family is not
    committed, whose member fact type diverges from the canonical
    predicate, or whose admitted symbol is not the declaration's
    authorized subtotal is a content defect, never a silent pass.
    """
    reg = registry if registry is not None else tax_registry()
    families = load_source_families(reg)
    by_id: dict[str, dict[str, Any]] = {}
    for path in sorted(TAX_CONTENT_DIR.glob("closure-mapping.*.json")):
        citizen: dict[str, Any] = json.loads(path.read_text("utf-8"))
        declared = reg.validate_declared(citizen)
        if declared not in {"source-closure-mapping.v1"} | CLOSURE_MAPPING_SCHEMAS:
            raise SchemaValidationError(
                "source-closure-mapping.v2",
                [f"{path.name} declares {declared}, not source-closure-mapping.v1, v2, v3, or v4"],
            )
        if declared == "source-closure-mapping.v4":
            _validate_group_mapping(path.name, citizen, families, reg)
            existing = by_id.get(citizen["id"])
            if existing is None:
                by_id[citizen["id"]] = citizen
                continue
            if existing["version"] == citizen["version"]:
                raise SchemaValidationError(
                    "source-closure-mapping.v4",
                    [f"duplicate mapping id/version: {citizen['id']}@{citizen['version']}"],
                )
            if _version_rank(citizen["version"]) > _version_rank(existing["version"]):
                by_id[citizen["id"]] = citizen
            continue
        family = families.get(citizen["family"]["id"])
        if family is not None and family["version"] != citizen["family"]["version"]:
            # Validate historical mappings against their exact family
            # successor, while the domain registry exposes the highest
            # version as the current declaration.
            family = None
            for family_path in sorted(TAX_CONTENT_DIR.glob("family.*.json")):
                candidate = json.loads(family_path.read_text("utf-8"))
                if candidate.get("id") == citizen["family"]["id"] and candidate.get("version") == citizen["family"]["version"]:
                    family = candidate
                    reg.validate_declared(candidate)
                    break
        if family is None:
            raise SchemaValidationError(
                "source-closure-mapping.v2",
                [f"{path.name} pins family {citizen['family']['id']}, "
                 "which no committed declaration provides"],
            )
        validate_mapping_against_family(citizen, family)
        existing = by_id.get(citizen["id"])
        if existing is None:
            by_id[citizen["id"]] = citizen
            continue
        if existing["version"] == citizen["version"]:
            raise SchemaValidationError(
                "source-closure-mapping.v2",
                [f"duplicate mapping id/version: {citizen['id']}@{citizen['version']}"],
            )
        if _version_rank(citizen["version"]) > _version_rank(existing["version"]):
            by_id[citizen["id"]] = citizen
    return by_id


def load_form_fields(registry: SchemaRegistry | None = None) -> dict[str, dict[str, Any]]:
    """Load every committed form-field citizen, mapped id -> citizen.

    Each citizen validates against a published ``form-field`` schema version.
    A duplicate id/version pair is a content defect: two published fields with
    one identity would make the printed-locator identity ambiguous. Distinct
    versions of one id follow the closure-mapping convention: the highest
    published version is the current citizen.
    """
    reg = registry if registry is not None else tax_registry()
    by_id: dict[str, dict[str, Any]] = {}
    for path in sorted(TAX_CONTENT_DIR.glob("*.form-field*.json")):
        citizen: dict[str, Any] = json.loads(path.read_text("utf-8"))
        declared = reg.validate_declared(citizen)
        if declared not in {"form-field.v1", "form-field.v2", "form-field.v3"}:
            raise SchemaValidationError(
                "form-field.v3",
                [f"{path.name} declares {declared}, not a published form-field schema"],
            )
        existing = by_id.get(citizen["id"])
        if existing is None:
            by_id[citizen["id"]] = citizen
            continue
        if existing["version"] == citizen["version"]:
            raise SchemaValidationError(
                "form-field.v3", [f"duplicate form-field id: {citizen['id']}"]
            )
        if _version_rank(citizen["version"]) > _version_rank(existing["version"]):
            by_id[citizen["id"]] = citizen
    return by_id
