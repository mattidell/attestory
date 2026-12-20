"""Parity of ``packages/kernel/json_schema.py`` with the reference validator.

The engine validates with ``jsonschema-rs``. The pure-Python ``jsonschema``
library it replaced stays a test dependency as the reference: on plain JSON
data both must reach the same verdict. Where the adapter is deliberately
stricter (a tuple, a non-string key, NaN or an infinity is not JSON), the test
says so.
"""

from __future__ import annotations

import copy
import json
import random
import unittest
from pathlib import Path
from typing import Any

import jsonschema

from packages.derivation.loader import DERIVATION_SCHEMA_DIR, TAX_SCHEMA_DIR
from packages.kernel import json_schema
from packages.kernel.schema_registry import (
    KERNEL_SCHEMA_DIR,
    SchemaRegistry,
    SchemaValidationError,
)

CONTENT_DIR = Path(__file__).resolve().parent.parent / "packages" / "content"

_OBJECT = {
    "type": "object",
    "properties": {
        "name": {"type": "string", "minLength": 1, "pattern": "^demo"},
        "kind": {"enum": ["a", "b"]},
        "amount": {"type": "integer", "minimum": 0},
        "rate": {"type": "number"},
        "tags": {"type": "array", "items": {"type": "string"}, "minItems": 1},
        "ref": {"$ref": "#/$defs/label"},
        "either": {"oneOf": [{"type": "string"}, {"type": "integer"}]},
        "date": {"type": "string", "format": "date"},
    },
    "required": ["name"],
    "additionalProperties": False,
    "$defs": {"label": {"type": "string", "const": "demo.label"}},
}


def _published_schemas() -> dict[str, dict[str, Any]]:
    documents: dict[str, dict[str, Any]] = {}
    for directory in (KERNEL_SCHEMA_DIR, DERIVATION_SCHEMA_DIR, TAX_SCHEMA_DIR):
        for path in sorted(directory.glob("*.schema.json")):
            document = json.loads(path.read_text("utf-8"))
            document.pop("$id", None)
            documents[path.name.removesuffix(".schema.json")] = document
    return documents


class SameVerdictAsReference(unittest.TestCase):
    def assert_same(self, schema: dict[str, Any], instance: object) -> None:
        expected = jsonschema.Draft202012Validator(schema).is_valid(instance)
        validator = json_schema.Validator(schema)
        self.assertEqual(validator.is_valid(instance), expected, instance)
        self.assertEqual(not validator.errors(instance), expected, instance)

    def test_keywords(self) -> None:
        cases: list[object] = [
            {"name": "demo.x"},
            {},
            {"name": ""},
            {"name": "other"},
            {"name": "demo.x", "kind": "c"},
            {"name": "demo.x", "amount": -1},
            {"name": "demo.x", "amount": 1.0},
            {"name": "demo.x", "amount": 1.5},
            {"name": "demo.x", "amount": True},
            {"name": "demo.x", "tags": []},
            {"name": "demo.x", "tags": ["a", 1]},
            {"name": "demo.x", "extra": 1},
            {"name": "demo.x", "either": 1.5},
            {"name": "demo.x", "either": "s"},
            [],
            "demo",
            None,
        ]
        for instance in cases:
            with self.subTest(instance=instance):
                self.assert_same(_OBJECT, instance)

    def test_local_ref_resolves_against_the_root(self) -> None:
        self.assert_same(_OBJECT, {"name": "demo.x", "ref": "demo.label"})
        self.assert_same(_OBJECT, {"name": "demo.x", "ref": "other"})
        self.assert_same(_OBJECT, {"name": "demo.x", "ref": 1})

    def test_format_is_an_annotation(self) -> None:
        self.assert_same(_OBJECT, {"name": "demo.x", "date": "not a date"})

    def test_mutated_published_content_reaches_the_same_verdict(self) -> None:
        schemas = _published_schemas()
        # Documents under 8 KB: the pure-Python reference is slow on the large
        # ones, and size adds no keyword the small ones lack.
        paths = sorted(p for p in CONTENT_DIR.rglob("*.json") if p.stat().st_size < 8192)
        random.Random(2025).shuffle(paths)
        reference: dict[str, jsonschema.Draft202012Validator] = {}
        compiled: dict[str, json_schema.Validator] = {}
        documents = [json.loads(path.read_text("utf-8")) for path in paths[:20]]
        rng = random.Random(1)
        checked = 0
        for document in documents:
            schema_id = document.get("schema") if isinstance(document, dict) else None
            if schema_id not in schemas:
                continue
            if schema_id not in compiled:
                reference[schema_id] = jsonschema.Draft202012Validator(schemas[schema_id])
                compiled[schema_id] = json_schema.Validator(schemas[schema_id])
            for mutant in (document, *(_mutate(document, rng) for _ in range(2))):
                expected = reference[schema_id].is_valid(mutant)
                self.assertEqual(compiled[schema_id].is_valid(mutant), expected, schema_id)
                checked += 1
        self.assertGreater(checked, 30)


class StricterThanReference(unittest.TestCase):
    """Not JSON data is refused even where the schema would accept anything."""

    def test_tuple_is_not_an_array(self) -> None:
        validator = json_schema.Validator({"type": "object"})
        self.assertEqual(
            validator.errors({"a": [{"b": ("x",)}]}),
            [json_schema.InstanceError(("a", 0, "b"), "('x',) is not a JSON value")],
        )
        self.assertFalse(json_schema.Validator({"type": "array"}).is_valid((1, 2)))

    def test_non_finite_numbers_are_not_json(self) -> None:
        validator = json_schema.Validator({})
        for value in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(value=value):
                self.assertFalse(validator.is_valid({"rate": value}))
                [error] = validator.errors({"rate": value})
                self.assertEqual(error.path, ("rate",))
                self.assertIn("is not a JSON number", error.message)
        self.assertTrue(validator.is_valid({"rate": 1e308}))

    def test_non_string_keys_and_other_types_are_not_json(self) -> None:
        validator = json_schema.Validator({})
        self.assertEqual(
            validator.errors({1: "a"}),
            [json_schema.InstanceError((), "1 is not a JSON object key")],
        )
        self.assertFalse(validator.is_valid({"a": {1, 2}}))
        self.assertFalse(validator.is_valid({"a": b"bytes"}))

    def test_subclasses_of_str_and_float_are_not_json(self) -> None:
        class Label(str):
            pass

        class Amount(float):
            pass

        for schema, value in (({"type": "string"}, Label("demo")), ({"type": "number"}, Amount(1.5))):
            with self.subTest(value=type(value).__name__):
                validator = json_schema.Validator(schema)
                self.assertFalse(validator.is_valid(value))
                [error] = validator.errors(value)
                self.assertEqual(error.path, ())
                self.assertIn("is not a JSON", error.message)


class ErrorShape(unittest.TestCase):
    def test_every_error_names_its_path_in_path_order(self) -> None:
        validator = json_schema.Validator(_OBJECT)
        errors = validator.errors(
            {"name": "x", "tags": ["a", 1, "b", 2, 3, 4, 5, 6, 7, 8, 9, 10], "extra": 1}
        )
        self.assertEqual(
            [error.path for error in errors],
            [(), ("name",)] + [("tags", index) for index in (1, 3, 4, 5, 6, 7, 8, 9, 10, 11)],
        )
        self.assertIn("'extra' was unexpected", errors[0].message)
        self.assertIn("does not match", errors[1].message)
        self.assertIn("is not of type", errors[2].message)

    def test_registry_reports_path_and_message(self) -> None:
        registry = SchemaRegistry()
        schema_id = registry.schema_ids()[0]
        with self.assertRaises(SchemaValidationError) as caught:
            registry.validate(schema_id, {"demo_unexpected": 1, "schema": 1})
        self.assertEqual(caught.exception.schema_id, schema_id)
        self.assertTrue(caught.exception.errors)
        for message in caught.exception.errors:
            location, _, text = message.partition(": ")
            self.assertTrue(location and text, message)

    def test_invalid_schema_document_is_refused(self) -> None:
        documents: list[Any] = [
            {"type": 12},
            {"minimum": "zero"},
            ["not", "a", "schema"],
            {"type": "string", "pattern": "("},
            {"patternProperties": {"(": {}}},
        ]
        for document in documents:
            with self.subTest(document=document):
                with self.assertRaises(json_schema.SchemaDocumentError) as caught:
                    json_schema.check_schema(document)
                self.assertTrue(caught.exception.message)
                with self.assertRaises(jsonschema.SchemaError):
                    jsonschema.Draft202012Validator.check_schema(document)
        json_schema.check_schema(_OBJECT)
        json_schema.check_schema(True)

    def test_an_unresolvable_reference_is_a_schema_document_error(self) -> None:
        # The second handler in ``check_schema``; compiled, it must not trip
        # over the first handler's exception type.
        for document in ({"$ref": "#/$defs/missing"}, {"$ref": "urn:demo:missing"}):
            with self.subTest(document=document):
                with self.assertRaises(json_schema.SchemaDocumentError) as caught:
                    json_schema.check_schema(document)
                self.assertTrue(caught.exception.message)


def _mutate(document: dict[str, Any], rng: random.Random) -> dict[str, Any]:
    """A copy with one value replaced, removed, or one unexpected key added."""
    mutant = copy.deepcopy(document)
    node: Any = mutant
    for _ in range(6):
        if isinstance(node, dict) and node:
            key = rng.choice(sorted(node))
            child = node[key]
            if isinstance(child, (dict, list)) and child and rng.random() < 0.6:
                node = child
                continue
            choice = rng.random()
            if choice < 0.4:
                node[key] = 12345
            elif choice < 0.7:
                del node[key]
            else:
                node["demo_unexpected"] = 1
            return mutant
        if isinstance(node, list) and node:
            index = rng.randrange(len(node))
            if isinstance(node[index], (dict, list)) and node[index] and rng.random() < 0.6:
                node = node[index]
                continue
            node[index] = {"demo": True}
            return mutant
        break
    mutant["demo_unexpected"] = 1
    return mutant


if __name__ == "__main__":
    unittest.main()
