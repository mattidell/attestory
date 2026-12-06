"""A recursive view of the npe walk graph, for tests that assert on trees.

The engine publishes the flat ``npe-walk.v1`` graph. These tests were written
against a nested tree, so this helper expands the graph into one.
"""

from __future__ import annotations

from typing import Any

from packages.derivation.explanation import walk_npe


def walk_npe_recursive(**kwargs: Any) -> dict[str, Any]:
    graph = walk_npe(**kwargs)
    memo: dict[str, dict[str, Any]] = {}

    def expand(key: str) -> dict[str, Any]:
        if key in memo:
            return memo[key]
        source = graph["nodes"][key]
        node = {name: value for name, value in source.items() if name not in ("children", "explanation_root")}
        memo[key] = node
        if "children" in source:
            node["children"] = [expand(child) for child in source["children"]]
        return node

    return {"schema": "npe-walk.recursive", "id": graph["id"], "run_id": graph["run_id"],
            "workspace_revision": graph["workspace_revision"], "root": expand(graph["root"])}
