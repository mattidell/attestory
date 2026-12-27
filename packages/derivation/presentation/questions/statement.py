"""Per-statement Form 1099-B question labels (ADR 0089) and answer explanations."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from typing import Any, Sequence

from packages.derivation.presentation.shared import (
    PresentationModelError,
    _UNSAFE_STRING_PATTERN,
    _activity_fact_type_ids,
    _favorable_values,
    _statement_label,
    _value_descriptions,
)
from packages.derivation.shapes import takes_subject_selection
from packages.kernel.currency import compute_currency
from packages.kernel.facts import Fact, FactTypeDeclaration, fact_id_for, facts_of
from packages.kernel.findings import FindingState
from packages.presentation.labels import has_sale_label_text
from packages.tax.loader import (
    STATEMENT_BROKER_ANCHOR,
    STATEMENT_BROKER_ENTITIES,
    STATEMENT_BROKER_PAIRINGS,
    STATEMENT_BROKER_SALES,
    STATEMENT_BROKER_SALE_ENTITIES,
    STATEMENT_PAYER_INCOME,
    STATEMENT_QUESTION_RULE,
)

_SALE_ENTITY_KINDS = (STATEMENT_BROKER_SALE_ENTITIES["transaction"], "tax.us.f8949-sale")


class _StatementQuestions:
    """Which statements a per-statement question asks about (ADR 0089).

    An eligible question reaches a blocked line through a
    ``require_paired`` block that names only the bare fact type.
    The statements it asks about are recovered by running the evaluator's
    own pairing test (``evaluator.paired_coverage``) over the rows that
    block read, which it pins as inputs. A declared need narrows a gated
    pairing (``STATEMENT_QUESTION_NEEDS``). Every method answers ``None``
    when it cannot say, and the caller then keeps the unlabelled sentence.
    It adds nothing to the record.
    """

    def __init__(
        self,
        *,
        rules_by_id: Mapping[str, Mapping[str, Any]],
        state: FindingState,
        resolved_members: Sequence[Mapping[str, Any]],
        publications_by_id: Mapping[str, Mapping[str, Any]],
        by_symbol: Mapping[str, Sequence[Mapping[str, Any]]],
        entity_kinds: frozenset[str],
        needs: Mapping[str, frozenset[str]],
        withholding_entities: Mapping[str, Mapping[str, str]] | None = None,
        current_finding_ids: frozenset[str] | None = None,
        adopted_package: tuple[str, str] | None = None,
    ) -> None:
        self._rules = rules_by_id
        self._state = state
        self._publications = publications_by_id
        self._by_symbol = by_symbol
        self._needs = needs
        self._withholding_entities = withholding_entities or {}
        self._current_finding_ids = current_finding_ids
        self._adopted_package = adopted_package
        self._layered: dict[str, list[Mapping[str, Any]]] | None = None
        self._descriptions = _value_descriptions(resolved_members)
        self._f1099k_coverage: list[tuple[str, str, tuple[tuple[str, str], ...]]] | None = None
        self._fact_map: dict[str, Fact] | None = None
        self._identity: dict[str, list[str]] = {}
        self._withholding_years: dict[str, frozenset[str]] = {}
        self._broker_years: dict[str, frozenset[str]] = {}
        self._party_sources: dict[str, dict[str, Fact]] | None = None
        self._unresolved_source_types: set[str] = set()
        self._cohorts: dict[str, dict[tuple[str, str], dict[str, tuple[str, str]]]] = {}
        pinned_identities = set(self._withholding_entities)
        source_entities = {
            source: self._withholding_entities[answer]
            for answer, sources in STATEMENT_PAYER_INCOME.items() if answer in self._withholding_entities
            for source in sources
        }
        if self._withholding_entities:  # The second amendment has the same core v109 floor.
            pinned_identities.update(STATEMENT_BROKER_PAIRINGS)
            source_entities[STATEMENT_BROKER_ANCHOR] = STATEMENT_BROKER_ENTITIES
            source_entities.update(dict.fromkeys(STATEMENT_BROKER_SALES, STATEMENT_BROKER_SALE_ENTITIES))
        declared: dict[str, Mapping[str, Any]] = {}
        pinned_declarations: dict[tuple[str, str], Mapping[str, Any] | None] = {}
        question_versions: dict[str, set[str | None]] = {}
        for member in resolved_members:
            schema = str(member.get("schema", ""))
            if schema.startswith("bundle."):
                for fact_type in member.get("fact_types") or []:
                    if isinstance(fact_type, Mapping) and isinstance(fact_type.get("id"), str):
                        fact_type_id = fact_type["id"]
                        declared.setdefault(fact_type_id, fact_type)
                        version = fact_type.get("version")
                        if (fact_type_id in pinned_identities or fact_type_id in source_entities) and isinstance(version, str):
                            key = (fact_type_id, version)
                            previous = pinned_declarations.setdefault(key, fact_type)
                            if previous != fact_type:
                                pinned_declarations[key] = None
            if schema.startswith("input-question."):
                pin = member.get("fact_type")
                question = member.get("question")
                if isinstance(pin, Mapping) and isinstance(question, str) and question.strip():
                    fact_type_id = str(pin.get("id"))
                    if fact_type_id in pinned_identities:
                        version = pin.get("version")
                        question_versions.setdefault(fact_type_id, set()).add(
                            version if isinstance(version, str) else None,
                        )
        self._source_years = {
            source: self._declared_source_years(source, entities, pinned_declarations)
            for source, entities in source_entities.items()
        }
        for fact_type_id, declaration in {**declared, **state.fact_state.fact_types}.items():
            withholding_keys = self._withholding_entities.get(fact_type_id)
            if fact_type_id in pinned_identities:
                versions = question_versions.get(fact_type_id, set())
                version = next(iter(versions)) if len(versions) == 1 else None
                pinned = pinned_declarations.get((fact_type_id, version)) if version is not None else None
                expected_keys = withholding_keys if withholding_keys is not None else {
                    "statement": STATEMENT_BROKER_ENTITIES["statement"],
                }
                years = self._identity_years(pinned, expected_keys)
                if withholding_keys is not None:
                    if years and pinned is not None:
                        self._identity[fact_type_id] = [key["name"] for key in pinned["identity_keys"]]
                        self._withholding_years[fact_type_id] = years
                    continue
                if years:
                    self._broker_years[fact_type_id] = years
            identity = declaration.get("identity_keys") if isinstance(declaration, Mapping) else None
            array_type = tuple if isinstance(declaration, FactTypeDeclaration) else list
            if not isinstance(identity, array_type) or not all(isinstance(key, Mapping) for key in identity):
                continue
            entity = [key for key in identity if key.get("kind") == "entity"]
            if (len(entity) == 1 and entity[0].get("name") == "statement"
                    and entity[0].get("entity_kind") in entity_kinds
                    and all(key.get("kind") in {"entity", "literal"} for key in identity)):
                self._identity[fact_type_id] = [str(key.get("name")) for key in identity]

    @staticmethod
    def _identity_years(declaration: Mapping[str, Any] | None, entities: Mapping[str, str]) -> frozenset[str]:
        identity = declaration.get("identity_keys") if declaration is not None else None
        array_type = tuple if isinstance(declaration, FactTypeDeclaration) else list
        if not isinstance(identity, array_type) or not all(isinstance(key, Mapping) for key in identity):
            return frozenset()
        expected = [*((name, "entity", kind) for name, kind in entities.items()), ("tax-year", "literal", None)]
        if len(identity) != len(expected) or not all(
            (key.get("name"), key.get("kind"), key.get("entity_kind")) in expected for key in identity
        ) or len({key["name"] for key in identity}) != len(expected):
            return frozenset()
        years = next(key.get("values") for key in identity if key["name"] == "tax-year")
        return frozenset(years) if isinstance(years, array_type) and all(isinstance(year, str) for year in years) else frozenset()

    def _declared_source_years(
        self, source: str, entities: Mapping[str, str],
        declarations: Mapping[tuple[str, str], Mapping[str, Any] | None],
    ) -> frozenset[str]:
        adopted = {version: body for (type_id, version), body in declarations.items() if type_id == source}
        if not adopted:
            return frozenset()
        years = frozenset.intersection(*(self._identity_years(body, entities) for body in adopted.values()))
        workspace = self._state.fact_state.fact_types.get(source)
        if workspace is None:
            return years  # The package can declare sources absent from this workspace.
        version = workspace.get("version")
        if not isinstance(version, str) or version not in adopted:
            return frozenset()
        return years & self._identity_years(workspace, entities)

    def applies(self, fact_type: str) -> bool:
        """Whether ``fact_type`` is a per-statement fact this decision labels."""
        from packages.tax.f1099k_box4 import CORES, QUESTION_MARKERS

        return fact_type in self._identity or (self._adopted_package in CORES and fact_type in QUESTION_MARKERS)

    def polishes_box7_loss_page(self) -> bool:
        """Box 7 loss reasons are ordered by entry and the question is labelled."""

        return self._adopted_package is not None

    def names_one_statement(self, fact_type: str) -> bool:
        return fact_type in self._withholding_entities

    def _facts(self) -> dict[str, Fact]:
        if self._fact_map is None:
            self._fact_map = facts_of(self._state.fact_state)
        return self._fact_map

    def _current_ids(self) -> frozenset[str]:
        if self._current_finding_ids is None:
            from packages.kernel.currency import compute_currency

            self._current_finding_ids = compute_currency(self._state).current_finding_ids
        return self._current_finding_ids

    def _valid_withholding_identity(self, fact_type: str, keys: Mapping[str, str]) -> bool:
        if keys["tax-year"] not in self._withholding_years[fact_type]:
            return False
        for name, kind in self._withholding_entities[fact_type].items():
            entity = self._state.fact_state.entities.get(keys[name])
            if entity is None or entity.status != "current" or entity.entity.get("kind") != kind:
                return False
        return True

    @staticmethod
    def _paired_nodes(node: Any, withholding: str) -> list[Mapping[str, Any]]:
        found: list[Mapping[str, Any]] = []
        if isinstance(node, Mapping):
            if node.get("op") == "require_paired" and node.get("withholding") == withholding:
                found.append(node)
            for value in node.values():
                found.extend(_StatementQuestions._paired_nodes(value, withholding))
        elif isinstance(node, list):
            for item in node:
                found.extend(_StatementQuestions._paired_nodes(item, withholding))
        return found

    @staticmethod
    def _mentions_outside_pair(node: Any, pairing: Mapping[str, Any], fact_type: str) -> bool:
        """Look for another route that could put this fact type in missing."""
        if node is pairing:
            return False
        match node:
            case {"op": "any", "args": [
                {"op": "all", "args": [{"op": "require_closed", "source_set": str(source_set)}, check]},
                {"op": "ref", "name": name},
            ]} if check is pairing and name == fact_type and source_set != fact_type:
                # Both first-arm checks return true or block. The second arm
                # therefore cannot be the source of this DEPENDENCY_ABSENT.
                return False
            case Mapping():
                return any(_StatementQuestions._mentions_outside_pair(value, pairing, fact_type)
                           for value in node.values())
            case list():
                return any(_StatementQuestions._mentions_outside_pair(value, pairing, fact_type)
                           for value in node)
            case _:
                return isinstance(node, str) and node == fact_type

    def _needed(self, need_symbols: frozenset[str]) -> set[str]:
        """Statement entity ids of every sale whose published need is above zero."""
        needed: set[str] = set()
        facts = self._facts()
        for symbol, rows in self._by_symbol.items():
            base, sep, subject = symbol.partition("|")
            if not sep or base not in need_symbols:
                continue
            for row in rows:
                if row.get("disposition") != "published":
                    continue
                finding = self._publications.get(str(row.get("finding_id")))
                value = finding.get("value") if isinstance(finding, Mapping) else None
                if isinstance(value, bool):
                    continue
                try:
                    amount = Decimal(str(value))
                    if not amount.is_finite() or amount <= 0:
                        continue
                except (InvalidOperation, ValueError):
                    continue
                fact = facts.get(subject)
                statement = dict(fact.keys).get("statement") if fact is not None else None
                if statement:
                    needed.add(statement)
        return needed

    def f1099k_targets(self, row: Mapping[str, Any], fact_type: str) -> list[tuple[str, dict[str, str]]] | None:
        from packages.tax.f1099k_box4 import BOX4_RULES, CORES, KNOWN, QUESTION_MARKERS, coverage_issues

        if (self._adopted_package not in CORES or fact_type not in QUESTION_MARKERS
                or row.get("artifact_id") not in BOX4_RULES):
            return None
        if self._f1099k_coverage is None:
            findings = (self._state.findings[fid] for fid in self._current_ids() if fid in self._state.findings)
            blanks = any(known.get("disposition") == "blocked" for known in self._by_symbol.get(KNOWN, ()))
            self._f1099k_coverage = coverage_issues(findings, self._facts(), blanks=blanks)
        return [
            (fact_id_for(fact_type, keys), dict(keys))
            for marker, _, keys in self._f1099k_coverage
            if marker == QUESTION_MARKERS[fact_type]
        ]

    def targets(self, row: Mapping[str, Any], fact_type: str) -> list[tuple[str, dict[str, str]]] | None:
        """``(fact id, identity keys)`` of each answer the blocked row waits on, or None when it cannot say."""
        from packages.derivation.evaluator import PairedSourceRow, paired_coverage

        coverage_targets = self.f1099k_targets(row, fact_type)
        if coverage_targets is not None:
            return coverage_targets

        names = self._identity.get(fact_type)
        rule = self._rules.get(str(row.get("artifact_id")))
        if row.get("code") != "DEPENDENCY_ABSENT" or names is None or rule is None:
            return None
        nodes = self._paired_nodes(rule, fact_type)
        if len(nodes) != 1:
            return None
        node = nodes[0]
        if node.get("key") != "statement":
            return None
        withholding = self.names_one_statement(fact_type)
        if withholding and (
            row.get("artifact_id") != STATEMENT_QUESTION_RULE.get(fact_type)
            or row.get("missing") != [fact_type]
            or self._mentions_outside_pair(rule, node, fact_type)
        ):
            return None
        facts = self._facts()
        # The rows the block read: its input pins, as the evaluator saw them.
        rows_by_name: dict[str, list[PairedSourceRow]] = {}
        paired_types = {fact_type, *node["income"]}
        for pin in row.get("pins") or []:
            if not isinstance(pin, Mapping) or pin.get("role") != "input":
                continue
            pin_id = str(pin.get("id"))
            finding = self._state.findings.get(pin_id)
            fact_id = finding.get("fact_id") if isinstance(finding, Mapping) else None
            fact = facts.get(fact_id) if isinstance(fact_id, str) else None
            if fact is None:
                # A resolved derived publication cannot be a source row in the pairing. The
                # runner pins a ref'd publication (line 25b's ``box4-amounts-ready``) with
                # ``origin="assertion"``, so the publications map decides, not the pin's origin.
                if withholding and pin_id not in self._publications:
                    return None
                continue
            if withholding and fact.fact_type_id in paired_types and pin_id not in self._current_ids():
                return None
            rows_by_name.setdefault(fact.fact_type_id, []).append(
                PairedSourceRow(finding_id=pin_id, keys=tuple(fact.keys)))
        coverage = paired_coverage(node, rows_by_name)
        if coverage.bad:
            return None
        uncovered = set(coverage.uncovered)
        need = self._needs.get(fact_type)
        if need is not None and uncovered:
            uncovered &= self._needed(need)
        if not uncovered:
            return None
        identities: dict[str, set[tuple[tuple[str, str], ...]]] = {value: set() for value in uncovered}
        for name in node["income"]:
            for source in rows_by_name.get(name, ()):
                keys = dict(source.keys or ())
                statement = keys.get("statement", "")
                if statement not in identities:
                    continue
                if not all(keys.get(key) for key in names):
                    return None
                if withholding and not self._valid_withholding_identity(fact_type, keys):
                    return None
                identities[statement].add(tuple((key, keys[key]) for key in names))
        if any(len(matches) != 1 for matches in identities.values()):
            return None
        return [(fact_id_for(fact_type, identity), dict(identity))
                for matches in identities.values() for identity in matches]

    def label(self, identity: Mapping[str, str]) -> dict[str, str]:
        return _statement_label(identity, self._state)

    def empty_selection_block(
        self, row: Mapping[str, Any],
    ) -> dict[tuple[str, str, str, str], dict[str, Any]]:
        """Name the statements whose current subject results explain an empty block."""
        from packages.tax.loader import box7_loss_reason_group

        group_key = (
            box7_loss_reason_group(*self._adopted_package, str(row.get("artifact_id")))
            if self._adopted_package is not None else None
        )
        if (row.get("disposition") != "blocked" or row.get("code") != "DEPENDENCY_ABSENT"
                or row.get("missing") != []):
            return {}
        rule = self._rules.get(str(row.get("artifact_id")))
        if rule is None or not takes_subject_selection(rule):
            return {}
        wording = rule.get("wording")
        selection = rule.get("selection")
        if not isinstance(wording, str) or not wording.strip() or not isinstance(selection, Mapping):
            return {}
        sources = self._current_sources_by_type()
        active = []
        for path in selection.get("paths") or ():
            try:
                activity = _activity_fact_type_ids(path)
            except PresentationModelError:
                return {}
            if self._unresolved_source_types.intersection(activity):
                return {}
            if any(sources.get(fact_type) for fact_type in activity):
                active.append(path)
        if len(active) > 1:
            return {}
        declaration = active[0] if active else selection.get("default") or {}
        reasons: dict[tuple[str, str, str, str], dict[str, Any]] = {}
        for read in declaration.get("reads_subject_results") or ():
            symbol = read["symbol"]
            subject_type = read["subject"]["id"]
            favorable = _favorable_values(declaration, symbol)
            if len(favorable) != 1 or subject_type in self._unresolved_source_types:
                return {}
            for subject in sources.get(subject_type, {}).values():
                results = self._by_symbol.get(f"{symbol}|{subject.fact_id}", ())
                publication = (
                    self._publications.get(str(results[0].get("finding_id")))
                    if len(results) == 1 and results[0].get("disposition") == "published" else None
                )
                value = publication.get("value") if publication is not None else None
                if not isinstance(value, str):
                    return {}
                if value in favorable:
                    continue
                keys = dict(subject.keys)
                broker, statement, year = (keys.get(key, "") for key in ("broker", "statement", "tax-year"))
                if not broker or not statement or year not in self._source_years.get(subject_type, ()):
                    return {}
                label = self._current_label(statement, STATEMENT_BROKER_ENTITIES["statement"])
                if label is None:
                    return {}
                reason: dict[str, Any] = {
                    "sentence": wording, "statementLabel": {"statement": label, "taxYear": year},
                }
                party = self._cohort_party(
                    STATEMENT_BROKER_ENTITIES, "broker", year, label, statement,
                    STATEMENT_BROKER_SALES | {STATEMENT_BROKER_ANCHOR},
                )
                if party is not None and party[0] == broker:
                    reason["statementPayerLabel"] = party[1]
                if group_key is not None:
                    reason["box7LossGroup"] = group_key
                reasons[wording, broker, statement, year] = reason
        return reasons

    def refusing_answers(self, row: Mapping[str, Any]) -> list[tuple[str, str]]:
        """``(fact id, fact type)`` of each recorded answer a rule's own test read, and the
        fact type alone where a layered rule took that answer to fail its node."""
        found: list[tuple[str, str]] = []
        for pin in row.get("pins") or ():
            finding = self._state.findings.get(str(pin.get("id")))
            if finding is not None:
                fact_id = str(finding.get("fact_id"))
                found.append((fact_id, fact_id.partition("|")[0]))
                continue
            published = self._publications.get(str(pin.get("id"))) or {}
            for rule in self._layered_rules().get(str(published.get("symbol")).partition("|")[0], ()):
                node = rule["layered"]["node"]
                if published.get("value") in node.get("fails", ()):
                    found.append((node["fact_type"]["id"], node["fact_type"]["id"]))
        return found

    def _layered_rules(self) -> dict[str, list[Mapping[str, Any]]]:
        if self._layered is None:
            self._layered = {}
            for rule in self._rules.values():
                if "layered" in rule:
                    self._layered.setdefault(str(rule["publishes"]), []).append(rule)
        return self._layered

    def rejected_sales(self, row: Mapping[str, Any]) -> dict[tuple[str, str, str, str], dict[str, Any]]:
        """Name each sale whose own check stops a total, and say why.

        The reason is the description its check's value declares, or the total's
        own ``wording`` when the check only counts.
        """
        rule = self._rules.get(str(row.get("artifact_id")))
        if row.get("disposition") != "blocked" or row.get("code") != "DEPENDENCY_INVALID" or rule is None:
            return {}
        selection = rule.get("selection")
        if not takes_subject_selection(rule) or not isinstance(selection, Mapping):
            return {}
        sources = self._current_sources_by_type()
        reasons: dict[tuple[str, str, str, str], dict[str, Any]] = {}
        for path in selection.get("paths") or ():
            for read in path.get("reads_subject_results") or ():
                symbol = str(read["symbol"])
                favorable = _favorable_values(path, symbol)
                for subject in sources.get(str(read["subject"]["id"]), {}).values():
                    keys = dict(subject.keys)
                    sale = keys.get("transaction") or keys.get("sale")
                    results = self._by_symbol.get(f"{symbol}|{subject.fact_id}", ())
                    if not sale or len(results) != 1 or results[0].get("disposition") != "published":
                        continue
                    value = (self._publications.get(str(results[0].get("finding_id"))) or {}).get("value")
                    if value in favorable or (not favorable and value == 0):
                        continue
                    sentence = self._descriptions.get(symbol, {}).get(str(value)) or rule.get("wording")
                    if not isinstance(sentence, str):
                        continue
                    label = next((name for kind in _SALE_ENTITY_KINDS if (name := self._current_label(sale, kind))), None)
                    reasons[sentence, "", sale, keys.get("tax-year", "")] = {
                        "sentence": sentence, **({"saleLabel": label} if has_sale_label_text(label) else {}),
                    }
        return reasons

    def _current_label(self, entity_id: str, kind: str) -> str | None:
        entity = self._state.fact_state.entities.get(entity_id)
        if entity is None or entity.status != "current" or entity.entity.get("kind") != kind:
            return None
        label = entity.entity.get("label")
        return label if isinstance(label, str) and label.strip() and not _UNSAFE_STRING_PATTERN.search(label) else None

    def _current_sources_by_type(self) -> dict[str, dict[str, Fact]]:
        if self._party_sources is None:
            self._party_sources = {}
            facts = self._facts()
            for finding_id in self._current_ids():
                finding = self._state.findings.get(finding_id)
                fact_id = finding.get("fact_id") if finding else None
                if not isinstance(fact_id, str):
                    continue
                fact = facts.get(fact_id)
                if fact is not None:
                    self._party_sources.setdefault(fact.fact_type_id, {})[finding_id] = fact
                else:
                    self._unresolved_source_types.add(fact_id.partition("|")[0])
        return self._party_sources

    def _party_cohorts(
        self, entities: Mapping[str, str], party_key: str, source_types: frozenset[str],
    ) -> dict[tuple[str, str], dict[str, tuple[str, str]]]:
        groups: dict[tuple[str, str], dict[str, set[str]]] = {}
        uncertain_labels: set[str] = set()
        sources = self._current_sources_by_type()
        if source_types & self._unresolved_source_types:
            return {}
        for source_type in source_types:
            for fact in sources.get(source_type, {}).values():
                keys = dict(fact.keys)
                statement = keys.get("statement", "")
                if not statement:
                    return {}
                label = self._current_label(statement, entities["statement"])
                if label is None:
                    continue
                year = keys.get("tax-year")
                if not year:
                    uncertain_labels.add(label)
                    continue
                groups.setdefault((year, label), {}).setdefault(statement, set()).add(keys.get(party_key, ""))
        return {
            key: self._distinct_party_names(peers, entities[party_key])
            for key, peers in groups.items() if len(peers) > 1 and key[1] not in uncertain_labels
        }

    def _distinct_party_names(self, peers: Mapping[str, set[str]], kind: str) -> dict[str, tuple[str, str]]:
        names: dict[str, tuple[str, str]] = {}
        normalized: set[str] = set()
        for statement, parties in peers.items():
            if len(parties) != 1:
                return {}
            party, = parties
            name = self._current_label(party, kind)
            if name is None:
                return {}
            folded = " ".join(name.split()).casefold()
            if folded in normalized:
                return {}
            normalized.add(folded)
            names[statement] = (party, name)
        return names

    def _cohort_party(
        self, entities: Mapping[str, str], party_key: str, year: str, label: str,
        statement: str, sources: frozenset[str],
    ) -> tuple[str, str] | None:
        if any(year not in self._source_years.get(source, ()) for source in sources):
            return None
        kind = entities["statement"]
        if kind not in self._cohorts:
            self._cohorts[kind] = self._party_cohorts(entities, party_key, sources)
        return self._cohorts[kind].get((year, label), {}).get(statement)

    def _party_inputs(self, row: Mapping[str, Any], fact_type: str) -> list[Fact] | None:
        """Establish the pairing's current, versioned source inputs before naming a party."""
        rule_id = row.get("artifact_id")
        if not isinstance(rule_id, str) or row.get("code") != "DEPENDENCY_ABSENT" or row.get("missing") != [fact_type]:
            return None
        rule = self._rules.get(rule_id)
        if rule is None:
            return None
        nodes = self._paired_nodes(rule, fact_type)
        if len(nodes) != 1:
            return None
        node = nodes[0]
        if node.get("key") != "statement" or self._mentions_outside_pair(rule, node, fact_type):
            return None
        pairings = STATEMENT_BROKER_PAIRINGS.get(fact_type)
        income = pairings.get(rule_id) if pairings is not None else STATEMENT_PAYER_INCOME.get(fact_type)
        source_types = node.get("income")
        if not income or not isinstance(source_types, list) or len(source_types) != len(income) or not all(
            isinstance(source, str) for source in source_types
        ) or set(source_types) != income:
            return None
        pins = row.get("pins")
        if self._adopted_package is None or not isinstance(pins, list) or [
            (pin.get("id"), pin.get("version"))
            for pin in pins if isinstance(pin, Mapping) and pin.get("role") == "adoption"
        ] != [self._adopted_package]:
            return None
        expected = {fid: fact for source in source_types for fid, fact in
                    self._current_sources_by_type().get(source, {}).items()}
        covered = self._current_sources_by_type().get(fact_type, {})
        paired_types = {*source_types, fact_type}
        if paired_types & self._unresolved_source_types:
            return None
        seen: set[str] = set()
        for pin in pins:
            if not isinstance(pin, Mapping):
                return None
            if pin.get("role") != "input":
                continue
            fid = pin.get("id")
            version = pin.get("version")
            if not isinstance(fid, str) or not isinstance(version, str) or not version:
                return None
            finding = self._state.findings.get(fid)
            if finding is None:
                publication = self._publications.get(fid)
                if publication is None or version != publication.get("version"):
                    return None
                continue
            fact_id = finding.get("fact_id")
            fact = self._facts().get(fact_id) if isinstance(fact_id, str) else None
            if fact is None:
                return None
            if fact.fact_type_id in paired_types:
                # The ordinary marshal records these sources as SourceFact v1,
                # independently of the asserted finding's schema version.
                if (fid not in expected and fid not in covered) or version != "v1" or pin.get("origin") != "assertion":
                    return None
                seen.add(fid)
        if seen != expected.keys() | covered.keys():
            return None
        return list(expected.values())

    def party_label(
        self, fact_type: str, identity: Mapping[str, str], rows: Sequence[Mapping[str, Any]],
    ) -> str | None:
        """Find a distinguishing recorded name within a same-form, same-year cohort."""
        broker = fact_type in STATEMENT_BROKER_PAIRINGS
        if broker:
            sources = STATEMENT_BROKER_SALES | {STATEMENT_BROKER_ANCHOR}
            entities = STATEMENT_BROKER_ENTITIES
            party_key = "broker"
            years = self._broker_years.get(fact_type, frozenset())
        else:
            sources = STATEMENT_PAYER_INCOME.get(fact_type, frozenset())
            entities = self._withholding_entities.get(fact_type, {})
            party_key = "payer"
            years = self._withholding_years.get(fact_type, frozenset())
        statement, year = identity.get("statement", ""), identity.get("tax-year", "")
        expected_keys = ({"statement"} if broker else set(entities)) | {"tax-year"}
        if not sources or set(identity) != expected_keys or year not in years or not rows:
            return None
        label = self._current_label(statement, entities["statement"])
        if label is None:
            return None
        party = self._cohort_party(entities, party_key, year, label, statement, sources)
        if party is None:
            return None
        party_id, name = party
        if not broker and identity.get(party_key) != party_id:
            return None
        for row in rows:
            inputs = self._party_inputs(row, fact_type)
            if inputs is None:
                return None
            matches = [keys for fact in inputs if (keys := dict(fact.keys)).get("statement") == statement]
            if not matches or any(keys.get("tax-year") != year or keys.get(party_key) != party_id for keys in matches):
                return None
        return name
