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
from packages.derivation.shapes import is_group_mapping
from packages.derivation.source_authority import (
    validate_listed_family,
    validate_mapping_against_family,
)
from packages.tax import core, f1099k_box4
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
SOURCE_FAMILY_SCHEMAS = {"source-family.v1"}
CLOSURE_MAPPING_SCHEMA = "source-closure-mapping.v1"
W2_BUNDLE_FILE = "w2.bundle.v3.json"
F1099INT_BUNDLE_FILE = "f1099int.bundle.json"
NOMINEE_ALLOCATION_BUNDLE_FILE = "nominee-allocation.bundle.json"
MORTGAGE_BORROWING_BUNDLE_FILE = "mortgage-borrowing.bundle.json"
SLI_RELATIONSHIP_SOURCE_BUNDLE_FILE = "sli-relationship-source.bundle.v2.json"
F1098_CIRCUMSTANCES_BUNDLE_FILE = "f1098-circumstances.bundle.v2.json"
F1098_CIRCUMSTANCES_BUNDLE_VERSION = "v2"
F1099K_BUNDLE_FILE = "f1099k.bundle.v3.json"
F1099K_BUNDLE_VERSION = "v3"
F1099K_CIRCUMSTANCES_BUNDLE_FILE = "f1099k-circumstances.bundle.json"


def _version_rank(version: str) -> int:
    """Return the numeric rank of a schema-validated ``v<N>`` citizen version."""
    return int(version.removeprefix("v"))


_CORE_CALCULATIONS = "tax.us.2025.package.core-calculations"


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

# ADR 0089 amendment. The line 25b withholding answers, box 5 of Form 1099-DIV,
# the early withdrawal penalties, private activity bond interest and foreign tax
# on interest use these exact entity keys and a literal tax-year. SSA-1099 has no
# payer in its identity.
_WITHHOLDING_STATEMENT_QUESTION_ENTITIES: dict[str, dict[str, str]] = {
    "tax.us.2025.f1099int.box4-withholding": {
        "payer": "tax.us.interest-payer", "statement": "tax.us.1099int-statement",
    },
    "tax.us.2025.f1099div.box4-withholding": {
        "payer": "tax.us.dividend-payer", "statement": "tax.us.1099div-statement",
    },
    "tax.us.2025.f1099div.box5-section-199a-dividends": {
        "payer": "tax.us.dividend-payer", "statement": "tax.us.1099div-statement",
    },
    "tax.us.2025.f1099int.box2-early-withdrawal-penalty": {
        "payer": "tax.us.interest-payer", "statement": "tax.us.1099int-statement",
    },
    "tax.us.2025.f1099oid.box3-early-withdrawal-penalty": {
        "payer": "tax.us.interest-payer", "statement": "tax.us.1099oid-statement",
    },
    "tax.us.2025.f1099int.box9-private-activity-bond-interest": {
        "payer": "tax.us.interest-payer", "statement": "tax.us.1099int-statement",
    },
    "tax.us.2025.f1099div.box13-private-activity-bond-interest": {
        "payer": "tax.us.dividend-payer", "statement": "tax.us.1099div-statement",
    },
    "tax.us.2025.f1099int.box6-foreign-tax": {
        "payer": "tax.us.interest-payer", "statement": "tax.us.1099int-statement",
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

# The rule whose block names the statements still waiting for an answer: Form
# 1040 line 25b for withholding, Form 8995 line 15 for section 199A
# dividends, Schedule 1 line 18 for early withdrawal penalties,
# and the check that box 6, 9 or 13 is known for foreign tax and private activity bond interest.
_LINE_25B = "tax.us.2025.rule.form1040-line25b"
STATEMENT_QUESTION_RULE: Mapping[str, str] = {
    **dict.fromkeys(_WITHHOLDING_STATEMENT_QUESTION_ENTITIES, _LINE_25B),
    "tax.us.2025.f1099div.box5-section-199a-dividends": "tax.us.2025.rule.form8995-line15",
    "tax.us.2025.f1099int.box6-foreign-tax": "tax.us.2025.rule.f1099int.box6-known",
    "tax.us.2025.f1099int.box9-private-activity-bond-interest": "tax.us.2025.rule.f1099int.box9-known",
    "tax.us.2025.f1099div.box13-private-activity-bond-interest": "tax.us.2025.rule.f1099div.box13-known",
    "tax.us.2025.f1099int.box2-early-withdrawal-penalty": "tax.us.2025.rule.schedule1-line18",
    "tax.us.2025.f1099oid.box3-early-withdrawal-penalty": "tax.us.2025.rule.schedule1-line18",
}


def withholding_statement_question_entities(package_id: str, version: str) -> Mapping[str, Mapping[str, str]]:
    """The identity shapes of the answers asked about one statement at a time."""
    return _WITHHOLDING_STATEMENT_QUESTION_ENTITIES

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
    "tax.us.2025.f1099div.box5-section-199a-dividends": frozenset({"tax.us.2025.f1099div.box1a-ordinary"}),
    "tax.us.2025.f1099int.box2-early-withdrawal-penalty": frozenset({"tax.us.2025.f1099int.box1-interest"}),
    "tax.us.2025.f1099oid.box3-early-withdrawal-penalty": frozenset({"tax.us.2025.f1099oid.box1-interest-oid"}),
    "tax.us.2025.f1099int.box9-private-activity-bond-interest": frozenset({"tax.us.2025.f1099int.box8-tax-exempt-interest"}),
    "tax.us.2025.f1099div.box13-private-activity-bond-interest": frozenset({"tax.us.2025.f1099div.box12-exempt-interest-dividends"}),
    "tax.us.2025.f1099int.box6-foreign-tax": frozenset({"tax.us.2025.f1099int.box1-interest"}),
    "tax.us.2025.f1099r.ira-box4-withholding": frozenset({"tax.us.2025.f1099r.ira-box1-taxable-distribution"}),
    "tax.us.2025.f1099g.box4-withholding": frozenset({"tax.us.2025.f1099g.box1-unemployment"}),
}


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
    if rule_id not in checks:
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


# The core records each sale amount once, on the sale (ADR 0092).
SALE_ONLY_CORES = frozenset({core.CORE})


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

    The map is a sibling of the companion declaration: the kernel declaration
    only carries presence pairs and value domains.
    """
    return {core.CORE: dict(COVERED_FLAG_REFUSAL_OBJECTS)}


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

    Absence/zero companions for withholding authority witnesses
    remain restricted after multi-companion generalization. Box-7 country and
    box-1a companions rely on their fact-type value_schema alone.
    """
    return {
        "tax.us.2025.f1099g.box4-federal-withholding-authority": frozenset({None, 0, 0.0}),
        "tax.us.2025.f1098e.box2-checked-authority": frozenset({None, False}),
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

    ADR-0082. A package listed here replaces the global presence pairs and
    value domains above for the entries it names, and only under that
    package; a package not listed here is admitted and read under the global
    maps. An entry is ``{"presence_pairs": {subordinate: companion |
    [companions] | None}, "value_domains": {companion_type: frozenset |
    None}}``; ``None`` removes the global entry.

    The core reads Form 1099-G box 4 and Form SSA-1099 box 6 withholding
    (summed on Form 1040 line 25b), Form W-2G box 1 and box 4, gambling loss
    entries, and Form 1099-K box 4, so it removes the presence pairs and
    absent-or-zero domains that make a package which does not read them
    refuse those amounts. A W-2G box 4 amount still requires the same
    statement's box 1 winnings.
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
        core.CORE: {
            "presence_pairs": {
                **gambling["presence_pairs"],
                f1099k_box4.BOX4: None,
            },
            "value_domains": dict(gambling["value_domains"]),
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
    # Box 5 (section 199A dividends) is part of box 1a too.
    reg.subset_invariant_pairs["tax.us.2025.f1099div.box5-section-199a-dividends"] = (
        "tax.us.2025.f1099div.box1a-ordinary"
    )
    # Private activity bond interest is part of the tax-exempt interest beside it.
    reg.subset_invariant_pairs["tax.us.2025.f1099int.box9-private-activity-bond-interest"] = (
        "tax.us.2025.f1099int.box8-tax-exempt-interest"
    )
    # Private activity bond interest is part of the tax-exempt interest beside it.
    reg.subset_invariant_pairs["tax.us.2025.f1099div.box13-private-activity-bond-interest"] = (
        "tax.us.2025.f1099div.box12-exempt-interest-dividends"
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
    registry: SchemaRegistry | None = None, *, version: str = F1098_CIRCUMSTANCES_BUNDLE_VERSION,
) -> dict[str, Any]:
    """Load the mortgage circumstance vocabulary the core reads."""
    reg = registry if registry is not None else tax_registry()
    if version != F1098_CIRCUMSTANCES_BUNDLE_VERSION:
        raise ValueError(f"unsupported mortgage circumstances bundle version {version!r}")
    return _load_bundle(F1098_CIRCUMSTANCES_BUNDLE_FILE, reg)


def load_f1099k_bundle(
    registry: SchemaRegistry | None = None, *, version: str = F1099K_BUNDLE_VERSION,
) -> dict[str, Any]:
    """Load the Form 1099-K vocabulary bundle the core reads."""
    reg = registry if registry is not None else tax_registry()
    if version != F1099K_BUNDLE_VERSION:
        raise ValueError(f"unsupported Form 1099-K bundle version {version!r}")
    return _load_bundle(F1099K_BUNDLE_FILE, reg)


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
            "source-closure-mapping.v1",
            [f"{filename} lists no families"],
        )
    for row in rows:
        pin = row.get("family") if isinstance(row, dict) else None
        if not isinstance(pin, dict) or "id" not in pin or "version" not in pin:
            raise SchemaValidationError(
                "source-closure-mapping.v1",
                [f"{filename} lists a family with no pin"],
            )
        family = _pinned_family(families, str(pin["id"]), str(pin["version"]), reg)
        if family is None:
            raise SchemaValidationError(
                "source-closure-mapping.v1",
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
        if declared not in CLOSURE_MAPPING_SCHEMAS:
            raise SchemaValidationError(
                "source-closure-mapping.v1",
                [f"{path.name} declares {declared}, not source-closure-mapping.v1"],
            )
        if is_group_mapping(citizen):
            _validate_group_mapping(path.name, citizen, families, reg)
            existing = by_id.get(citizen["id"])
            if existing is None:
                by_id[citizen["id"]] = citizen
                continue
            if existing["version"] == citizen["version"]:
                raise SchemaValidationError(
                    "source-closure-mapping.v1",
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
                "source-closure-mapping.v1",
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
                "source-closure-mapping.v1",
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
        if declared != "form-field.v1":
            raise SchemaValidationError(
                "form-field.v1",
                [f"{path.name} declares {declared}, not a published form-field schema"],
            )
        existing = by_id.get(citizen["id"])
        if existing is None:
            by_id[citizen["id"]] = citizen
            continue
        if existing["version"] == citizen["version"]:
            raise SchemaValidationError(
                "form-field.v1", [f"duplicate form-field id: {citizen['id']}"]
            )
        if _version_rank(citizen["version"]) > _version_rank(existing["version"]):
            by_id[citizen["id"]] = citizen
    return by_id
