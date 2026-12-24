"""Interaction mechanics of the correction page, in Chrome, with no tax content.

The page is the real adopted correction surface. The session behind it is
scripted: synthetic choices and outcomes with no tax meaning, and a record of
every request the page sends. Each journey checks what the page does with a
reply (which controls show, which outcome class it takes) and what it sends
(how many confirmations, retries and calculations), never what it says.

What the outcomes mean, and what a person sees in each tax case, is asserted
on the runtime and the model: tests/test_sli_correction_runtime.py,
tests/test_sli_correction_view.py and tests/test_sli_correction_transport.py.
"""

from __future__ import annotations

import json
import os
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Lock
from typing import Any, Mapping, Sequence

from packages.derivation.correction_session import (
    CorrectionSessionError,
    CorrectionSessionServer,
    build_correction_surface,
)
from packages.derivation.response_seam import LOSE, LostResponse, ResponseAlteration
from tests.helpers import browsers
from tests.helpers.correction_runtime import session_workspace
from tests.helpers.lost_responses import lose_first

REPO = Path(__file__).resolve().parents[1]
_CLIENT = REPO / "tests" / "helpers" / "correction_browser_client.mjs"
# One browser step may wait this long (WAIT_MS in the client); the client
# reports its own timeout first.
_CLIENT_SECONDS = 8 * 600 + 120

_CHOICES = {
    "demo-answer-one": {
        "finding_id": "demo-answer-one", "status": "current", "borrowing_label": "Demo item one",
        "recognition_clues": ["demo clue"], "forms": [],
    },
    "demo-answer-two": {
        "finding_id": "demo-answer-two", "status": "current", "borrowing_label": "Demo item two",
        "recognition_clues": ["other demo clue"], "forms": [],
    },
}
_UNKNOWN = {"outcome": "unknown", "reason": "Demo: undetermined."}


class ScriptedSession:
    """A ``CorrectionRuntimeLike`` with synthetic replies that records every request.

    ``demo-answer-two`` is refused when chosen. A confirmation returns
    ``confirm_outcome``; a retry always calculates. ``calculations`` is the
    answer to each ``calculate`` call in turn; while the account is opened,
    ``state`` returns the opened account.
    """

    def __init__(self, *, confirm_outcome: str = "saved-and-calculated", opened: bool = False,
                 calculations: tuple[bool, ...] = (), hold_confirm: bool = False) -> None:
        self.hold_confirm = hold_confirm
        self.second_review = Event()
        self.confirm_outcome = confirm_outcome
        self.opened = opened
        self.calculations = list(calculations)
        self.calculated = False
        self.calls: list[tuple[str, ...]] = []
        self._issued: set[str] = set()
        self._outcomes: dict[str, dict[str, Any]] = {}
        self._lock = Lock()

    def count(self, route: str) -> int:
        return sum(1 for call in self.calls if call[0] == route)

    def state(self) -> dict[str, Any]:
        with self._lock:
            self.calls.append(("state",))
            if self.opened:
                return {
                    "opened": True, "historical": False, "calculate": True,
                    "answers": [{"borrowing_label": "Demo item one", "response": "yes", "predecessor": None}],
                    "earlier_result": {"status": "none"}, "did_not_finish": False,
                    "records_not_established": False,
                }
            return {
                "saved_run_id": "demo.run.page", "line21_rows": [], "line21_value": None,
                "line21_disposition": None, "choices": _CHOICES, "unavailable": [],
                "historical": False, "calculated_in_session": self.calculated,
            }

    def choose(self, finding_id: str) -> dict[str, Any]:
        with self._lock:
            self.calls.append(("choose", finding_id))
            if finding_id != "demo-answer-one":
                self.second_review.set()
                return {"status": "indistinguishable", "reason": "Demo refusal."}
            token = f"demo-token-{len(self._issued) + 1}"
            self._issued.add(token)
            if len(self._issued) > 1:
                self.second_review.set()
            return {"status": "current", "token": token, "confirmation": {
                "status": "current", "borrowing_label": "Demo item one", "recognition_clues": ["demo clue"],
                "question": "Demo question?", "current_answer": "yes", "displayed_answer": None,
                "forms_using_this_answer_now": [], "disclaimer": "",
                "replaces": [{"answer": "no", "can_replace": True, "earlier_answers": [
                    {"question": "Demo question?", "answer": "yes", "about": "Demo"}]}]
                if self.confirm_outcome == "confirm-supersession" else [],
            }}

    def _result(self, outcome: str) -> dict[str, Any]:
        result: dict[str, Any] = {
            "outcome": outcome, "predecessor_finding_id": "demo-answer-one",
            "successor_finding_id": "demo-answer-one-b", "saved_run_id": "demo.run.page",
        }
        if outcome == "saved-and-calculated":
            result.update({"line21_rows": [], "line21_value": None, "line21_disposition": None})
        return result

    def confirm(
        self, token: str, response: str, *,
        revision: int | None = None, supersede: Sequence[str] | None = None,
    ) -> dict[str, Any]:
        if self.hold_confirm and not self.second_review.wait(timeout=60):
            raise AssertionError("no second review was opened")
        with self._lock:
            self.calls.append(("confirm", token, response))
            if self.confirm_outcome == "confirm-supersession" and token in self._issued:
                if supersede is None:
                    return {"outcome": "confirm-supersession", "revision": 1, "supersede": ["demo-earlier"],
                            "earlier_answers": [{"question": "Demo question?", "answer": "yes", "about": "Demo"}]}
                self.calls.append(("supersede", *supersede))
                return self._result("saved-and-calculated")
            if token in self._outcomes:
                return {**self._outcomes[token], "already_used": True}
            if token not in self._issued:
                raise CorrectionSessionError("correction-unknown-token")
            self._outcomes[token] = self._result(self.confirm_outcome)
            return self._outcomes[token]

    def cancel(self, token: str) -> dict[str, Any]:
        with self._lock:
            self.calls.append(("cancel", token))
            self._issued.discard(token)
            return {"outcome": "cancelled"}

    def outcome(self, token: str) -> dict[str, Any]:
        with self._lock:
            self.calls.append(("outcome", token))
            if token in self._outcomes:
                return {**self._outcomes[token], "recovered": True}
            return dict(_UNKNOWN)

    def retry(self, token: str) -> dict[str, Any]:
        with self._lock:
            self.calls.append(("retry", token))
            if token not in self._outcomes:
                raise CorrectionSessionError("correction-retry-no-correction")
            self._outcomes[token] = self._result("saved-and-calculated")
            return self._outcomes[token]

    def calculate(self) -> dict[str, Any]:
        with self._lock:
            self.calls.append(("calculate",))
            calculated = self.calculations.pop(0) if self.calculations else False
            if calculated:
                self.opened = False
                self.calculated = True
            return {"calculated": calculated}


def lose_nth(path_suffix: str, n: int) -> ResponseAlteration:
    """Lose only the ``n``-th response to a request whose path ends with ``path_suffix``."""
    lock = Lock()
    seen = 0

    def alter(path: str, _status: int, _body: Mapping[str, Any]) -> LostResponse | None:
        nonlocal seen
        with lock:
            if not path.split("?", 1)[0].endswith(path_suffix):
                return None
            seen += 1
            return LOSE if seen == n else None

    return alter


def drive(url: str, scenario: str) -> dict[str, Any]:
    """Run one journey in a borrowed context of this worker's shared Chrome."""
    from tests.helpers.correction_browser_owner import acquire

    node = browsers.node()
    assert node is not None
    env = os.environ.copy()
    env["DEMO_SHARED_CHROME_WS"] = acquire()
    result = subprocess.run(
        [node, str(_CLIENT), url, scenario], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True, timeout=_CLIENT_SECONDS, check=False, env=env,
    )
    if result.returncode != 0:
        raise AssertionError(result.stderr)
    observed = json.loads(result.stdout)
    if not isinstance(observed, dict):
        raise AssertionError(result.stdout)
    return observed


@unittest.skipUnless(browsers.journeys_available(), "needs Node and a local Chrome/Chromium")
class CorrectionPageMechanics(unittest.TestCase):
    def _serve(self, session: ScriptedSession, **options: Any) -> str:
        held = TemporaryDirectory(prefix="demo-correction-page-")
        self.addCleanup(held.cleanup)
        dist = build_correction_surface(session_workspace(Path(held.name)), repo_root=REPO)
        server = CorrectionSessionServer(session, dist, **options)
        self.addCleanup(server.close)
        return server.url

    def test_choose_then_confirm_and_a_refusal_offers_nothing_further(self) -> None:
        session = ScriptedSession()
        observed = drive(self._serve(session), "confirmed")
        self.assertEqual(observed, {
            "complete": True,
            "clueShownBeforeChoosing": True,
            "refusalShowsError": True,
            "refusalHidesConfirmation": True,
            "refusalHidesOutcome": True,
            "confirmationShowedClue": True,
            "confirmShowsOutcome": True,
            "confirmHidesRetry": True,
            "reloadShowsOutcome": True,
        })
        self.assertEqual([call for call in session.calls if call[0] == "confirm"],
                         [("confirm", "demo-token-1", "no")])
        # The reload asked for the outcome of its own token; it did not confirm again.
        self.assertIn(("outcome", "demo-token-1"), session.calls)

    def test_a_lost_confirm_reply_is_recovered_after_reload_without_a_second_confirm(self) -> None:
        session = ScriptedSession()
        observed = drive(self._serve(session, alter_response=lose_first("/api/confirm")), "lost-confirm")
        self.assertEqual(observed, {
            "complete": True,
            "recoveredOutcome": True,
            "reloadRecoveredOutcome": True,
            "foreignTokenHidesActions": True,
            "foreignTokenDropped": True,
        })
        self.assertEqual(session.count("confirm"), 1)
        self.assertEqual([call[1] for call in session.calls if call[0] == "outcome"],
                         ["demo-token-1", "demo-token-1", "demo-foreign-token"])

    def test_an_earlier_answer_is_replaced_only_by_a_second_click(self) -> None:
        session = ScriptedSession(confirm_outcome="confirm-supersession")
        observed = drive(self._serve(session), "supersede")
        self.assertEqual(observed, {
            "complete": True,
            "noticeWithQuestion": 'If you answer "no", it replaces this one: Demo: Demo question? Your earlier answer: yes.',
            "lockedInFlight": True,
            "askedWithoutOutcome": True,
            "unlockedToAnswer": True,
        })
        self.assertEqual(session.count("confirm"), 2)
        self.assertIn(("supersede", "demo-earlier"), session.calls)

    def test_a_late_reply_leaves_the_review_now_open(self) -> None:
        session = ScriptedSession(hold_confirm=True)
        observed = drive(self._serve(session), "stale")
        self.assertEqual(observed, {
            "complete": True, "reviewStillOpen": True, "noOutcome": True, "reviewUsable": True,
        })
        self.assertEqual(session.count("confirm"), 1)

    def test_a_refused_choice_during_a_confirm_strands_nothing(self) -> None:
        session = ScriptedSession(hold_confirm=True)
        observed = drive(self._serve(session), "refused-in-flight")
        self.assertEqual(observed, {"complete": True, "noStrandedConfirmation": True})

    def test_calculate_again_starts_one_request(self) -> None:
        session = ScriptedSession(confirm_outcome="saved-not-calculated")
        observed = drive(self._serve(session), "retry")
        self.assertEqual(observed, {"complete": True, "retryOffered": True, "retryReplacedByOutcome": True})
        self.assertEqual(session.count("confirm"), 1)
        self.assertEqual([call for call in session.calls if call[0] == "retry"], [("retry", "demo-token-1")])

    def test_calculating_an_opened_account_after_a_refusal_and_a_lost_reply(self) -> None:
        session = ScriptedSession(opened=True, calculations=(False, True))
        observed = drive(self._serve(session, alter_response=lose_nth("/api/calculate", 2)), "calculate")
        self.assertEqual(observed, {
            "complete": True,
            "saysDidNotCalculate": True,
            "refusalKeepsAccount": True,
            "refusalOffersCalculateAgain": True,
            "lostReplyShowsResult": True,
            "lostReplyClaimsNoFailure": True,
        })
        self.assertEqual(session.count("calculate"), 2)


if __name__ == "__main__":
    unittest.main()
