"""Match an observed derived finding to its same-run publication act."""

from __future__ import annotations

from typing import Any, Mapping

from packages.derivation.runner import _content_id


def matches_publication_act(
    finding: Mapping[str, Any],
    act: Mapping[str, Any] | None,
    run_id: str,
    act_id: Any,
) -> bool:
    return (
        act is not None
        and act.get("run_id") == run_id
        and act.get("finding") == finding
        and act_id == _content_id("act:publication:", act)
    )
