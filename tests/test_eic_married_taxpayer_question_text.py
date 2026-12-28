"""Published Step 3 question 3 keeps every marital clause.

The check reads the question. It names no live-lane
token. Losing a clause, or putting the yes list ahead of the no list, fails.
"""
from __future__ import annotations

import json
from pathlib import Path

CONTENT = Path(__file__).resolve().parents[1] / "packages" / "content" / "tax" / "2025"
QUESTION_FILE = CONTENT / "input-question.eic-married-taxpayer.v1.json"

CLAUSES = (
    "never married",
    "widowed before January 1, 2025",
    "final decree",
    "interlocutory decree",
    "spouse died in 2025",
    "spouse died in 2026",
    "nonresident alien",
    "lived apart",
    "Rule 3",
)


def require_clauses(text: str) -> None:
    missing = [clause for clause in CLAUSES if clause not in text]
    assert not missing, missing
    assert text.index("Answer no") < text.index("Otherwise answer yes")


def test_the_question_keeps_every_rule_clause() -> None:
    question = json.loads(QUESTION_FILE.read_text(encoding="utf-8"))["question"]
    require_clauses(question)
