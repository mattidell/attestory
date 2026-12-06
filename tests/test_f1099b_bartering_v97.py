"""Form 1099-B box 13 bartering stays in the Schedule 1 scope questions.

The nine-return probe opened sale families the squash removed, so it cannot
be replayed. The current questions still carry the one bartering sentence.
"""
from __future__ import annotations

from tests import core_v1

SENTENCE = (
    "Also answer yes if a Form 1099-B you received shows an amount above zero in box 13 (Bartering), "
    "even if you do not think of it as a business."
)
QUESTIONS = (
    "input-question.schedule1-part1-scope-no-sch1-line2a-alimony.json",
    "input-question.schedule1-part1-scope-no-sch1-line3-business.json",
    "input-question.schedule1-part1-scope-no-sch1-line4-other-gains.json",
    "input-question.schedule1-part1-scope-no-sch1-line5-rental.json",
    "input-question.schedule1-part1-scope-no-sch1-line6-farm.json",
)


def test_the_five_schedule1_scope_questions_share_the_bartering_sentence() -> None:
    texts = []
    for name in QUESTIONS:
        body = core_v1.load_content(core_v1.content_path(name).name)
        question = body["question"]
        assert question.startswith("In 2025, did you receive alimony, or have income or loss")
        assert SENTENCE in question
        texts.append(question)
    assert len(set(texts)) == 1
