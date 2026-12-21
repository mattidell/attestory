# Schemas and Packages

What a thing is, how content is grouped into something the user adopts, and
how the live run gets exactly that content. Serves invariants 5 and 6.

## Schemas

- Every citizen is a JSON Schema 2020-12 document under
  `packages/schemas/<area>/<name>.v<N>.schema.json`, in five areas: `kernel`,
  `derivation`, `tax`, `boundary`, `entry`. Each instance names its version in
  a `schema` field (`"finding.v2"`).
- `packages/kernel/schema_registry.py` validates strictly: no coercion, no
  repair, no tolerant reading. Content and acts that do not validate are
  rejected.
- Each area's `published.json` lists every published file with its SHA-256.
  The registry refuses a published file whose bytes differ; a new version is a
  new file, added with `schema_registry.write_manifest`, which may only append.
  `tests/test_schema_registry.py` proves both a mutated schema and a
  republished checksum are rejected.
- Ids are opaque strings with no meaning parsed out of them; callers supply
  them (fixtures use deterministic `demo-*` ids). Ids a run produces — derived
  findings and publication acts — are content hashes. Order comes from the
  act log, never from an id.
- A new kind of thing gets a schema before any instance exists. A
  representation that gains identity, a lifecycle, or dependents is a citizen
  and must be declared.

**Pre-1.0 exception.** There are no live users and no workspaces to preserve.
Through Stage 2B, edit pre-1.0 `v1` schemas in place without a `v2` file
or version dispatch. Keep changes additive (optional properties, enum values
or `$defs`) unless the PR explains why. Replace only the edited file's line
in `published.json` with its new `shasum -a 256` digest. Never delete entries.
Publish new schemas with `write_manifest`. Edit content citizens in place
with the same `(id, version)` and run `python3 tools/republish_core.py` to
refresh dependent checksums. Strict additive immutability returns at 1.0.

After the squash (Stage 2A-2) every family has one schema, `<family>.v1`.
Where the live content had layouts that do not share one shape, the v1
schema admits each of them (attachment rules: four layouts; closure
mappings: single family or grouped). The engine reads which layout a citizen
has from what it declares (`packages/derivation/shapes.py`), never from a
version number. Content citizens keep their `(id, version)`; only the core
package, its registry and its release were renumbered to `v1`.

## Content and packages

- Tax content is JSON under `packages/content/tax/2025/`: rules, parameters,
  source families, closure mappings, attachment rules, form fields, input
  questions, explanations, citations, and fact-type bundles. Operation
  semantics (`round`, `range_lookup`, `bracket_fold`) are versioned canon under
  `packages/canon/derivation/`.
- A **package** (`artifact-package.vN`, content `package.core-calculations.vN.json`)
  is a closed manifest of exact `{id, version}` member pins with roles, its
  `admitted_schemas`, `entrypoints`, `input_bindings`, scope (`tax_year`,
  jurisdiction), optional `conflict_semantics`, and a `package_checksum`.
  Year and jurisdiction live in scope, never in ids.
- `packages/derivation/package_validation.py` (the entry point; the ordered
  passes are in `packages/derivation/validation/`) builds a typed graph over the
  members and records every defect as a contained issue: every reference
  resolves to an exact member; every member is reachable from an entrypoint;
  each form field has exactly one reachable producer unless declared conflict
  semantics select one; unadmitted schema versions reject at load; rules that
  claim `plain-case-supported` declare `basis` (see
  `rule-language-and-execution.md`).
- **Exclusive execution.** Only members of the adopted package execute or
  render. Co-located files that are not pinned are inert, however close they
  sit.
- A published `(id, version)` is immutable; offered bytes that differ from the
  published checksum are rejected as a rewrite.
- A rule whose inputs include two or more of the same quantity must have its
  published symbol listed in the package's `composition_obligations`, which
  then requires a matching composition member
  (`FORCE_DECLARE_COMPOSITION_MISSING` in
  `validation/passes_bindings.py`). Re-check
  whether this earns its cost at Stage 2A.
- A package declares the fact types it reads (`input_bindings`). Companion
  presence pairs and value domains used at admission resolve from the package
  the log adopted, falling back to the global maps when the package declares
  none.

## Production resolution

`packages/derivation/production_resolver.py` turns the user's adoption into a
member graph or a typed `Refusal`, never an exception or a guess:

1. Find the current `package-adoption` act (`act-package-adoption.v1`), which
   pins an exact package and release, each with a checksum.
2. Verify the release (`release-registry.v1`) bytes, then the registry entries
   it authenticates, then the package instance bytes.
3. Resolve the exclusive member graph and require package validation to pass.

The resolver ignores caller-provided ids, paths, or catalogs, and is
import-fenced from the raw evaluator. The fixture path in
`packages/derivation/runners/` is production-fenced.

## UI program bytes

The presentation page and its vendored files cross into the live workspace
through a separate `surface-adoption` act (`packages/derivation/surface_resolver.py`),
reusing the package-adoption payload. Its manifest lists files checked one by
one by SHA-256 and never parsed. UI files are never package members: a member
is a typed citizen whose whole graph validates, and a raw file has nothing to
validate.

## Tradeoffs & Rationale

- **JSON Schema over Python dataclasses as the canon** keeps the definition in
  readable data that any runner, or the user's own tools, can check.
  Dataclasses remain welcome as conforming consumers (Stage 6 adds slotted
  types).
- **Closed manifests** make "what did I adopt?" a list, not a directory walk,
  and let validation prove nothing unreferenced runs.
- **Version churn is the cost.** One new op or field has meant a new schema
  version and a new package version; 175 schemas and 115 core versions
  accumulated pre-release (plan §3). The squash resets this once; after 1.0,
  versions should be cut per release, not per change.
- **Verify bytes before trusting a registry** so a tampered registry cannot
  vouch for itself.
