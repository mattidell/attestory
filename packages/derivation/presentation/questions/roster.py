"""Roster members a question can name (ADR 0087)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from packages.derivation.source_authority import unfinished_entries
from packages.derivation.validation.passes_layered import ROSTER_ENTITY_KINDS
from packages.kernel.currency import compute_currency
from packages.kernel.findings import FindingState

# Statements a total names by payer and statement, whose own rows say what is missing.
# A Form 1098-E has its own sentences, so it is not here.
_NAMED_STATEMENTS = frozenset({
    "tax.us.1098-statement", "tax.us.1099k-statement", "tax.us.1099r-statement", "tax.us.w2-slip"})


class _RosterMembers:
    """What the question walk needs to follow a blocked roster member (ADR 0087).

    A roster count that blocks names a member's subject key, for example
    ``<member fact type>|child=<entity>,tax-year=2025``. The member's own rows
    are recorded under ``<symbol>|<subject fact id>`` for each subject result
    the count reads (``subject_dispatch``). This reads the count's declared
    ``reads_subject_results``, the per-subject publisher of a name a member row
    is missing, the declared identity keys of a fact type, and the member's
    recorded entity label. It adds nothing to the record.
    """

    def __init__(self, rules_by_id: Mapping[str, Mapping[str, Any]], state: FindingState,
                 fact_types: Mapping[str, Mapping[str, Any]] | None = None,
                 families: Sequence[Mapping[str, Any]] = ()) -> None:
        self._rules = rules_by_id
        # The package's own declarations: a workspace adopts a vocabulary only when it first records with it.
        self._declared = fact_types or {}
        self._state = state
        self._current: set[str] | None = None
        self._families = families
        self._unfinished: dict[str, tuple[str, ...]] | None = None
        self._subjects_by_symbol: dict[str, list[str]] = {}
        for rule in rules_by_id.values():
            subject = rule.get("subject")
            if isinstance(subject, Mapping) and isinstance(subject.get("id"), str):
                self._subjects_by_symbol.setdefault(str(rule.get("publishes")), []).append(subject["id"])

    def reads(self, artifact_id: Any, subject_type: str) -> list[str]:
        """The subject-result symbols the blocked row's rule reads for members of ``subject_type``."""
        return [symbol for symbol, subject in self.all_reads(artifact_id) if subject == subject_type]

    def all_reads(self, artifact_id: Any) -> list[tuple[str, str]]:
        """Each subject-result symbol the rule reads, with its subject's fact type."""
        rule = self._rules.get(str(artifact_id))
        if rule is None:
            return []
        declared: list[Any] = list(rule.get("reads_subject_results") or [])
        selection = rule.get("selection")
        if isinstance(selection, Mapping):
            for path in [*(selection.get("paths") or []), selection.get("default")]:
                if isinstance(path, Mapping):
                    declared.extend(path.get("reads_subject_results") or [])
        found: list[tuple[str, str]] = []
        for read in declared:
            subject = read.get("subject") if isinstance(read, Mapping) else None
            symbol = read.get("symbol") if isinstance(read, Mapping) else None
            if isinstance(subject, Mapping) and isinstance(symbol, str) and (symbol, str(subject.get("id"))) not in found:
                found.append((symbol, str(subject.get("id"))))
        return found

    def subjects(self, symbol: str) -> list[str]:
        """The subject fact types of the per-subject rules that publish ``symbol``."""
        return list(self._subjects_by_symbol.get(symbol, ()))

    def _member(self, keys: str) -> tuple[str, Mapping[str, Any]] | None:
        """The current, labelled entity a subject's keys name, with its id.

        Keys that also name who sent a statement mean the statement: one payer
        can send several.
        """
        found: list[tuple[str, Mapping[str, Any]]] = []
        for part in keys.split(","):
            _, sep, value = part.partition("=")
            lifecycle = self._state.fact_state.entities.get(value) if sep else None
            if lifecycle is not None and lifecycle.status == "current":
                recorded = lifecycle.entity.get("label")
                if isinstance(recorded, str) and recorded:
                    if lifecycle.entity.get("kind") in _NAMED_STATEMENTS:
                        return value, lifecycle.entity
                    found.append((value, lifecycle.entity))
        return found[0] if len(found) == 1 else None

    def recorded(self, fact_type: str, keys: str) -> bool:
        """Whether a current answer to ``fact_type`` is on record, for the person ``keys`` names if any."""
        if self._current is None:
            self._current = {
                str(self._state.findings[finding_id]["fact_id"])
                for finding_id in compute_currency(self._state).current_finding_ids if finding_id in self._state.findings
            }
        person = {part for part in keys.split(",") if part.partition("=")[0] == "child"}
        return any(
            fact_id.startswith(fact_type + "|") and person <= set(fact_id.partition("|")[2].split(","))
            for fact_id in self._current
        )

    def on_record(self, fact_id: str) -> bool:
        """Whether this exact fact has a current answer."""
        return any(finding.get("fact_id") == fact_id for finding in getattr(self._state, "findings", {}).values()) \
            and self.recorded(fact_id.partition("|")[0], "") and fact_id in (self._current or ())

    def unfinished(self, family: str) -> tuple[str, ...]:
        """The member facts that a list's started entries lack."""
        if self._unfinished is None:
            self.recorded("", "")
            self._unfinished = unfinished_entries(self._families, self._current or (), self._state)
        return self._unfinished.get(family, ())

    def shares_key(self, fact_type: str, key: str, keys: str) -> bool:
        """Whether a current answer to ``fact_type`` has the same ``key`` as a subject's ``keys``."""
        self.recorded(fact_type, "")
        shared = next((part for part in keys.split(",") if part.startswith(f"{key}=")), None)
        return any(fact_id.startswith(fact_type + "|") and shared in fact_id.partition("|")[2].split(",")
                   for fact_id in self._current or ())

    def is_person(self, keys: str) -> bool:
        """Whether a subject's keys name a child or relative, labelled or not."""
        named = (self._state.fact_state.entities.get(part.partition("=")[2]) for part in keys.split(","))
        return any(entity is not None and entity.entity.get("kind") in ROSTER_ENTITY_KINDS for entity in named)

    def label(self, keys: str) -> str | None:
        """The recorded label of the one current entity named in a subject's keys."""
        member = self._member(keys)
        return str(member[1]["label"]) if member is not None else None

    def reason_label(self, keys: str) -> tuple[str, str, int] | None:
        """The label, kind, and place among current same-kind peers with that label.

        Entry order is the order the workspace introduced the entities; a
        member replaced by a successor entity is introduced again, at the end.
        A unique label within a kind has no displayed ordinal and sorts as zero.
        """
        member = self._member(keys)
        if member is None:
            return None
        entity_id, entity = member
        peers = [eid for eid, lifecycle in self._state.fact_state.entities.items()
                 if lifecycle.status == "current"
                 and lifecycle.entity.get("label") == entity.get("label")
                 and lifecycle.entity.get("kind") == entity.get("kind")]
        ordinal = peers.index(entity_id) + 1 if len(peers) > 1 else 0
        return str(entity["label"]), str(entity["kind"]), ordinal

    def keyed_on_member(self, fact_type: str, keys: str) -> bool:
        """Whether ``fact_type`` is individuated on an entity named in the member's keys."""
        declaration = self._state.fact_state.fact_types.get(fact_type) or self._declared.get(fact_type)
        identity = declaration.get("identity_keys") if isinstance(declaration, Mapping) else None
        names = {part.partition("=")[0] for part in keys.split(",")}
        entity_keys = [key.get("name") for key in identity or []
                       if isinstance(key, Mapping) and key.get("kind") == "entity"]
        return bool(entity_keys) and all(name in names for name in entity_keys)
