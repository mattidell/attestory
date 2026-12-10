"""Schema registry: versioned JSON Schema citizens with strict validation.

Per Article 9 (Canon) and ADR-0003: a published schema version is
immutable (enforced by checksum manifest), instances name their schema
version, and validation is strict with rejection — no tolerant reading,
no coercion, no repair.
"""

from __future__ import annotations

import hashlib
import json
from contextlib import contextmanager
from contextvars import ContextVar
from copy import copy, deepcopy
from pathlib import Path
from typing import Any, Callable, Iterator, Sequence

from packages.kernel import json_schema

KERNEL_SCHEMA_DIR = Path(__file__).resolve().parent.parent / "schemas" / "kernel"
PUBLISHED_MANIFEST_NAME = "published.json"

# A content-addressed memo of compiled schemas. Loading is a pure function of
# bytes: a published schema version is immutable (Article 9, ADR-0003), so the
# same bytes always compile to the same validator. The key is the content
# digest, never a path or a schema id alone, so a mutated published file misses
# the memo and takes the full path that raises, the failure
# `tests/test_schema_registry.py` exists to catch.
_COMPILED_SCHEMAS: dict[tuple[str, str], tuple[dict[str, Any], json_schema.Validator]] = {}
_declared_check: ContextVar[tuple[SchemaRegistry, Callable[[], None]] | None] = (
    ContextVar("declared_schema_check", default=None)
)


@contextmanager
def observing_declared_checks(
    registry: SchemaRegistry,
    before_check: Callable[[], None],
) -> Iterator[None]:
    """Observe declared checks on this registry and copies sharing its schema map."""
    token = _declared_check.set((registry, before_check))
    try:
        yield
    finally:
        _declared_check.reset(token)


def clear_caches() -> None:
    """Drop the compile memo. For tests that need a cold registry; never
    required for correctness, since every key is content-addressed."""
    _COMPILED_SCHEMAS.clear()


class SchemaRegistryError(Exception):
    """A defect in the schema set itself (missing, mutated, malformed)."""


class SchemaValidationError(Exception):
    """An instance does not conform to its declared schema version."""

    def __init__(self, schema_id: str, errors: list[str]) -> None:
        self.schema_id = schema_id
        self.errors = errors
        summary = "; ".join(errors[:3])
        super().__init__(f"instance does not conform to {schema_id}: {summary}")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class SchemaRegistry:
    """Loads a directory of published schema versions and validates instances.

    The directory must contain a manifest (``published.json``) mapping
    each schema filename to its sha256. Loading verifies every published
    file matches its checksum and every schema file is published —
    a mutated or unlisted schema is a registry defect, not a warning.
    """

    def __init__(self, schema_dir: Path | Sequence[Path] | None = None) -> None:
        if schema_dir is None:
            self._dirs: list[Path] = [KERNEL_SCHEMA_DIR]
        elif isinstance(schema_dir, Path):
            self._dirs = [schema_dir]
        else:
            self._dirs = list(schema_dir)
        self._schemas: dict[str, dict[str, Any]] = {}
        self._validators: dict[str, json_schema.Validator] = {}
        self._uses_standard_validators = True
        self.family_member_predicates: set[str] = set()
        # Domain-declared subset invariants (e.g. ADR-0035 decision 4: 1099-DIV
        # box 1b <= box 1a per statement). Maps a subordinate fact type id to
        # the dominant fact type id it must never exceed for the same key
        # suffix. Empty by default; a tax-layer registry populates pairs. The
        # kernel enforces the relation generically, never naming a domain.
        self.subset_invariant_pairs: dict[str, str] = {}
        # Bidirectional admission-locus contradiction rules (ADR-0038 decision
        # 5, reusing this same mechanism rather than a new admitted citizen):
        # a categorical declaration value and a derived signal read from a
        # *different* recorded fact type's value may never both be current.
        # Each entry names the declaration fact type and its contradicting
        # value, plus the recorded fact type and the field within its value
        # whose presence (non-null on any current instance) raises the
        # signal. Empty by default; a tax-layer registry populates entries.
        # The kernel enforces the relation generically, never naming a domain.
        self.declaration_signal_contradictions: list[dict[str, str]] = []
        # Companion-presence pairs: subordinate member fact type -> one companion
        # fact-type id or a list of companion fact-type ids sharing the same
        # identity-key suffix. Empty by default; a tax-layer registry populates
        # pairs. The kernel enforces presence generically and never names a
        # domain. Optional companion_value_domains restricts admitted values
        # for selected companion types (e.g. absence/zero).
        self.companion_presence_pairs: dict[str, str | list[str]] = {}
        self.companion_value_domains: dict[str, frozenset[object]] = {}
        # ADR-0082: per-package overlays on the two maps above, keyed by the
        # adopted package's (id, version). Empty by default, in which case
        # the maps above apply to every package unchanged. A domain loader
        # populates entries; the kernel resolves the package in force
        # (``findings.companion_registry_for_package`` /
        # ``companion_registry_in_force``) and never names a package.
        self.package_companion_declarations: dict[tuple[str, str], dict[str, Any]] = {}
        # True on a registry copy whose companion maps were resolved for one
        # package already; projection then does not resolve a package again.
        self.companion_scope_fixed: bool = False
        # Same-statement equality witnesses: subordinate member fact type ->
        # numeric companion fact type.  The kernel enforces the relation
        # generically at finding admission; domain loaders provide the map.
        self.companion_equality_pairs: dict[str, str] = {}
        # Migration id -> resolution policy (e.g. "resolved-required"). Empty
        # by default: apply_migration_adoption's unconditional-adoption
        # behavior is unchanged for any migration id absent from this map.
        # A domain loader populates entries (ADR-0072 Decision 4): resolution
        # for a nonzero predecessor claim is withdrawal or a genuinely-zero
        # correction, never a forced false zero; the kernel enforces the
        # policy generically and never names a migration or fact-type id.
        self.migration_resolution_policies: dict[str, str] = {}
        self._load()

    def _load(self) -> None:
        # A registry may span several published directories (e.g. the kernel and
        # derivation schema families sharing one workspace act log). Each is its
        # own checksum-manifested set; schema ids must be unique across them.
        for directory in self._dirs:
            self._load_directory(directory)

    def _load_directory(self, directory: Path) -> None:
        manifest_path = directory / PUBLISHED_MANIFEST_NAME
        if not manifest_path.exists():
            raise SchemaRegistryError(f"missing schema manifest: {manifest_path}")
        manifest: dict[str, str] = json.loads(manifest_path.read_text("utf-8"))

        schema_files = sorted(directory.glob("*.schema.json"))
        listed = set(manifest)
        present = {p.name for p in schema_files}
        for unlisted in sorted(present - listed):
            raise SchemaRegistryError(f"schema file not published in manifest: {unlisted}")
        for missing in sorted(listed - present):
            raise SchemaRegistryError(f"published schema file is missing: {missing}")

        for path in schema_files:
            # Every file is still hashed on every load: this is the
            # immutability check itself, and it is also the cache key below.
            # Nothing here is skipped by memoization.
            digest = _sha256(path)
            if digest != manifest[path.name]:
                raise SchemaRegistryError(
                    f"published schema was mutated: {path.name} "
                    f"(expected {manifest[path.name][:12]}..., found {digest[:12]}...)"
                )
            schema_id = path.name.removesuffix(".schema.json")
            if schema_id in self._schemas:
                raise SchemaRegistryError(f"duplicate schema id across directories: {schema_id}")
            compiled = _COMPILED_SCHEMAS.get((schema_id, digest))
            if compiled is None:
                document: dict[str, Any] = json.loads(path.read_text("utf-8"))
                try:
                    json_schema.check_schema(document)
                except json_schema.SchemaDocumentError as exc:
                    raise SchemaRegistryError(
                        f"schema document is not valid JSON Schema: {path.name}: {exc.message}"
                    ) from exc
                # Schemas carry relative family-scoped ids such as
                # ``kernel/fact-type.v2``. The published bytes stay intact for
                # checksum immutability; only the compiled validator drops
                # ``$id`` so ``#/$defs/...`` refs resolve against the root.
                validator_document = {
                    key: value for key, value in document.items() if key != "$id"
                }
                compiled = (document, json_schema.Validator(validator_document))
                # Keyed on (schema id, digest): two registries may publish the
                # same id with different bytes and must never share a compile.
                _COMPILED_SCHEMAS[(schema_id, digest)] = compiled
            self._schemas[schema_id] = compiled[0]
            self._validators[schema_id] = compiled[1]

    def schema_ids(self) -> list[str]:
        return sorted(self._schemas)

    def get(self, schema_id: str) -> dict[str, Any]:
        if schema_id not in self._schemas:
            raise SchemaRegistryError(f"no published schema version: {schema_id}")
        return self._schemas[schema_id]

    @property
    def uses_standard_validators(self) -> bool:
        """Whether all validators come from the published schema loader."""
        return self._uses_standard_validators

    def with_validator_factory(
        self,
        schema_id: str,
        factory: Callable[[dict[str, Any] | bool], json_schema.Validator],
    ) -> SchemaRegistry:
        """Return a registry copy with a custom validator for one published schema.

        The factory receives a detached copy of the document used for validation.
        """
        if schema_id not in self._validators:
            raise SchemaRegistryError(f"no published schema version: {schema_id}")
        registry = copy(self)
        registry._validators = self._validators.copy()
        registry._validators[schema_id] = factory(deepcopy(self._validators[schema_id].schema))
        registry._uses_standard_validators = False
        return registry

    def validate(self, schema_id: str, instance: object) -> None:
        """Strictly validate ``instance`` against a published schema version.

        Raises SchemaValidationError listing every violation. Never
        coerces, defaults, or repairs.
        """
        if schema_id not in self._validators:
            raise SchemaRegistryError(f"no published schema version: {schema_id}")

        messages = [
            f"{'/'.join(str(p) for p in error.path) or '<root>'}: {error.message}"
            for error in self._validators[schema_id].errors(instance)
        ]
        if messages:
            raise SchemaValidationError(schema_id, messages)

    def validate_declared(self, instance: dict[str, Any]) -> str:
        """Validate an instance against the schema version it names.

        Every citizen names its schema (Article 9); an instance without
        a declaration is rejected outright.
        """
        observation = _declared_check.get()
        if observation is not None and observation[0]._schemas is self._schemas:
            observation[1]()
        declared = instance.get("schema")
        if not isinstance(declared, str):
            raise SchemaValidationError("<undeclared>", ["instance names no schema version"])
        self.validate(declared, instance)
        return declared


def write_manifest(schema_dir: Path) -> dict[str, str]:
    """Publish every schema file in a directory by recording checksums.

    Tooling helper for adding new schema versions; republishing an
    existing file with different bytes is the immutability violation the
    registry exists to catch, so callers must only ever add entries.
    """
    manifest = {
        path.name: _sha256(path) for path in sorted(schema_dir.glob("*.schema.json"))
    }
    manifest_path = schema_dir / PUBLISHED_MANIFEST_NAME
    existing: dict[str, str] = {}
    if manifest_path.exists():
        existing = json.loads(manifest_path.read_text("utf-8"))
    for name, digest in existing.items():
        if name in manifest and manifest[name] != digest:
            raise SchemaRegistryError(
                f"refusing to republish mutated schema: {name}; publish a new version instead"
            )
        if name not in manifest:
            raise SchemaRegistryError(f"refusing to unpublish schema: {name}")
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", "utf-8")
    return manifest
