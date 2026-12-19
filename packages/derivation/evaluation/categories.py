"""Categorical domain resolution and value validation."""

from __future__ import annotations

from typing import Any

from packages.derivation.evaluation.environment import (
    BLOCK_CATEGORICAL_DOMAIN_MISMATCH,
    BLOCK_INVALID,
    Environment,
    EvalBlocked,
    _CATEGORICAL_VERSION_SEP,
    categorical_domain_key,
)
from packages.derivation.rule_ast.nodes import RefExpr


def _domain_versions(env: Environment, fact_type_id: str) -> tuple[str, ...]:
    versions = env.categorical_domain_versions
    if versions is not None:
        return versions.get(fact_type_id, ())
    prefix = fact_type_id + _CATEGORICAL_VERSION_SEP
    return tuple(key[len(prefix):] for key in env.categorical_domains if key.startswith(prefix))


def _resolve_categorical_domain(
    env: Environment, fact_type_id: str, version: str | None,
) -> tuple[str, list[str]] | None:
    """The exact domain, or None when this id is not categorical.

    A named version that is absent while a sibling version is present blocks.
    Several versions and no named version block. One version keeps the bare
    id as its identity so a comparison against today's id-keyed domain still
    agrees. Two versions are different domains: their identities differ.
    """
    present = _domain_versions(env, fact_type_id)
    if version is not None:
        exact_key = categorical_domain_key(fact_type_id, version)
        enum = env.categorical_domains.get(exact_key)
        if enum is not None:
            known_versions = env.fact_type_versions.get(fact_type_id)
            version_count = len(known_versions) if known_versions else len(present)
            identity = exact_key if version_count > 1 else fact_type_id
            return identity, enum
        known_versions = env.fact_type_versions.get(fact_type_id)
        if known_versions and version not in known_versions:
            raise EvalBlocked(
                BLOCK_CATEGORICAL_DOMAIN_MISMATCH, [f"{fact_type_id}@{version}"],
            )
        if present:
            raise EvalBlocked(
                BLOCK_CATEGORICAL_DOMAIN_MISMATCH, [f"{fact_type_id}@{version}"],
            )
        legacy = env.categorical_domains.get(fact_type_id)
        if legacy is not None:
            return fact_type_id, legacy
        return None
    known_versions = env.fact_type_versions.get(fact_type_id)
    if len(present) > 1 or (version is None and known_versions and len(known_versions) > 1):
        raise EvalBlocked(BLOCK_CATEGORICAL_DOMAIN_MISMATCH, [fact_type_id])
    if len(present) == 1:
        only = present[0]
        return fact_type_id, env.categorical_domains[categorical_domain_key(fact_type_id, only)]
    legacy = env.categorical_domains.get(fact_type_id)
    if legacy is not None:
        return fact_type_id, legacy
    return None


def _categorical_ref_type(expr: RefExpr, env: Environment) -> tuple[str, str | None]:
    name = expr.name
    produced_type = env.symbol_result_fact_types.get(name)
    if produced_type is not None:
        return produced_type
    declared_type = env.declared_input_types.get(name)
    if name not in env.symbols and declared_type is not None:
        return declared_type
    return str(env.symbol_fact_types.get(name, name)), env.symbol_fact_versions.get(name)


def _declared_enum(expr: RefExpr, env: Environment) -> list[str] | None:
    """The declared enum when every member validates as itself.

    Validation checks ``str(value)`` against the enum, so an admitted
    non-string member such as ``None`` or ``0`` fails it. Only an all-string
    enum lets the collector read past an unanswered operand.
    """
    domain = _declared_domain(expr, env)
    if domain is None or not all(isinstance(member, str) for member in domain):
        return None
    return domain


def _declared_domain(expr: RefExpr, env: Environment) -> list[Any] | None:
    if expr.field is not None:
        return None
    fact_type_id, version = _categorical_ref_type(expr, env)
    if (
        version is not None
        and version in env.fact_type_versions.get(fact_type_id, frozenset())
        and categorical_domain_key(fact_type_id, version) not in env.categorical_domains
    ):
        return None
    try:
        domain = _resolve_categorical_domain(env, fact_type_id, version)
    except EvalBlocked:
        return None
    return None if domain is None else domain[1]


def _validate_categorical_value(
    fact_type_id: str, val: str, env: Environment, version: str | None = None,
) -> str:
    """Check ``val`` against the exact domain. Return the domain identity.

    The identity is what ``categorical_compare`` treats as the domain. An
    unknown non-categorical id returns ``fact_type_id`` and checks nothing,
    matching a value that was never declared categorical.
    """
    resolved = _resolve_categorical_domain(env, fact_type_id, version)
    if resolved is None:
        return fact_type_id
    identity, enum = resolved
    if val not in enum:
        raise EvalBlocked(BLOCK_INVALID, [val])
    return identity


def _validate_ref_categorical_value(
    fact_type_id: str, val: str, env: Environment, version: str | None,
) -> str:
    """Validate an input ref against its exact enum, if that definition has one."""
    known_versions = env.fact_type_versions.get(fact_type_id, frozenset())
    if version is not None and version in known_versions:
        exact_key = categorical_domain_key(fact_type_id, version)
        if exact_key not in env.categorical_domains:
            # Existing noncategorical definitions have no value membership
            # rule, but their identity remains version-specific beside another
            # definition of the same id.
            return exact_key if len(known_versions) > 1 else fact_type_id
    return _validate_categorical_value(fact_type_id, val, env, version)
