"""Render the product page and count citation buttons by drawn text and pin kind.

Reads committed synthetic presentation models. Classification uses only the
saved model: a field citation is the section field's citation pin; a source
site is a section or citation-group citationSite; a named source is one whose
pinId is in pinLabels.
"""
from __future__ import annotations

import json
import os
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[5]
PAGE = ROOT / "packages/presentation/pages/citation-walk.v1.html"
CHECKER = Path(__file__).with_name("census.mjs")
HARNESS = ROOT / "tools/presentation_harness/examples/pages/citation-walk-fixtures"
SAMPLE = ROOT / "packages/sample_data"

PRESENTED = {
    "published_value",
    "computed_zero",
    "closure_backed_zero",
    "published_categorical",
}

FALLBACK_SOURCE = "Supporting record"
FALLBACK_FIELD = "Line reference"


def model_paths() -> list[tuple[str, Path]]:
    found: list[tuple[str, Path]] = []
    for path in sorted(HARNESS.glob("*.json")):
        found.append((f"harness/{path.name}", path))
    for path in sorted(SAMPLE.rglob("*presentation-model*.json")):
        found.append((f"sample/{path.relative_to(SAMPLE).as_posix()}", path))
    return found


def classify_pin(pin_id: str, model: dict[str, Any]) -> str:
    field_ids = {
        ((section.get("field") or {}).get("citation") or {}).get("id")
        for section in model.get("sections") or []
    }
    if pin_id in field_ids:
        return "rule"
    nodes = (model.get("explanationGraph") or {}).get("nodes") or {}
    if isinstance(nodes, dict):
        for node in nodes.values():
            if isinstance(node, dict) and node.get("id") == pin_id:
                kind = node.get("kind")
                if kind == "input":
                    return "source-fact"
                if kind == "derived":
                    return "derived-finding"
                if kind == "parameter":
                    return "parameter"
                if isinstance(kind, str) and kind:
                    return kind
    labels = model.get("pinLabels") or {}
    if pin_id in labels:
        return "source-fact"
    if "citation" in pin_id:
        return "rule"
    if ".parameter." in pin_id:
        return "parameter"
    if ".rule." in pin_id:
        return "rule"
    return "source-or-answer"


def load_models() -> list[tuple[str, dict[str, Any]]]:
    loaded: list[tuple[str, dict[str, Any]]] = []
    for key, path in model_paths():
        body = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(body, dict):
            loaded.append((key, body))
    return loaded


def render(models: list[tuple[str, dict[str, Any]]]) -> dict[str, dict[str, Any]]:
    payload = "".join(json.dumps({"key": key, "model": model}) + "\n" for key, model in models)
    proc = subprocess.run(
        ["node", str(CHECKER), str(PAGE)],
        input=payload,
        text=True,
        capture_output=True,
        timeout=120,
        check=False,
        cwd=str(ROOT),
        env={**os.environ, "PYTHONHASHSEED": "0"},
    )
    if proc.returncode != 0:
        raise SystemExit(proc.stderr or f"census renderer exited {proc.returncode}")
    out: dict[str, dict[str, Any]] = {}
    for line in proc.stdout.splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        out[rec["key"]] = rec
    return out


def summarize(models: list[tuple[str, dict[str, Any]]], rendered: dict[str, dict[str, Any]]) -> dict[str, Any]:
    by_kind: dict[str, Counter[str]] = {}
    by_label: Counter[str] = Counter()
    fallback_where_named = 0
    named_buttons = 0
    unnamed_fallback = 0
    engine_id_buttons = 0
    errors: list[dict[str, str]] = []
    case_rows: list[dict[str, Any]] = []
    for key, model in models:
        rec = rendered.get(key) or {}
        if rec.get("error"):
            errors.append({"key": key, "error": rec["error"]})
            continue
        labels = model.get("pinLabels") or {}
        buttons = rec.get("buttons") or []
        case_kinds: Counter[str] = Counter()
        case_labels: Counter[str] = Counter()
        for button in buttons:
            pin_id = button.get("pinId") or ""
            text = button.get("label") or ""
            kind = classify_pin(pin_id, model)
            by_kind.setdefault(kind, Counter())[text] += 1
            by_label[text] += 1
            case_kinds[kind] += 1
            case_labels[text] += 1
            named = pin_id in labels
            if named:
                named_buttons += 1
                if text in {FALLBACK_SOURCE, FALLBACK_FIELD}:
                    fallback_where_named += 1
            elif text in {FALLBACK_SOURCE, FALLBACK_FIELD}:
                unnamed_fallback += 1
            if "@" in text or text.startswith("demo.") or text.startswith("tax.us."):
                engine_id_buttons += 1
        case_rows.append({
            "key": key,
            "button_count": len(buttons),
            "pin_label_entries": len(labels),
            "kinds": dict(case_kinds),
            "labels": [
                {"label": label, "count": count}
                for label, count in sorted(case_labels.items(), key=lambda item: (-item[1], item[0]))
            ],
        })
    kind_table = {
        kind: {
            "button_count": sum(counts.values()),
            "labels": [
                {"label": label, "count": count}
                for label, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
            ],
        }
        for kind, counts in sorted(by_kind.items())
    }
    return {
        "page": "packages/presentation/pages/citation-walk.v1.html",
        "case_count": len(case_rows),
        "error_count": len(errors),
        "errors": errors,
        "button_count": sum(row["button_count"] for row in case_rows),
        "named_buttons": named_buttons,
        "unnamed_fallback_buttons": unnamed_fallback,
        "fallback_where_named": fallback_where_named,
        "engine_id_buttons": engine_id_buttons,
        "labels": [
            {"label": label, "count": count}
            for label, count in by_label.most_common()
        ],
        "by_kind": kind_table,
        "cases": case_rows,
    }


def main() -> None:
    models = load_models()
    rendered = render(models)
    report = summarize(models, rendered)
    dest = Path(__file__).with_name("census-synthetic.json")
    dest.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "wrote": dest.name,
        "cases": report["case_count"],
        "errors": report["error_count"],
        "buttons": report["button_count"],
        "named": report["named_buttons"],
        "unnamed_fallback": report["unnamed_fallback_buttons"],
        "fallback_where_named": report["fallback_where_named"],
        "engine_id": report["engine_id_buttons"],
        "labels": report["labels"][:12],
        "by_kind": {k: v["button_count"] for k, v in report["by_kind"].items()},
    }, indent=2))


if __name__ == "__main__":
    main()
