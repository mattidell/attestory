"""The correction session's routes over real loopback.

The runtime behind the server is the real one, opened on a committed seed
and calculated through its ``coordinate_run`` seam (the slice, or a
refusal). These checks are about the transport: which route answers what,
that a token is never echoed, that refusals stay redacted, and that a lost
reply is recovered by its own token without a second save. What the
outcomes mean is checked in tests/test_sli_correction_runtime.py; the live
path end to end is
``tests/test_sli_correction_session.py::CorrectionSessionWitness::test_outcome_routes``.
"""

from __future__ import annotations

import json
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Sequence


import pytest
from packages.derivation.correction_session import (
    CorrectionRuntime,
    CorrectionSessionError,
    CorrectionSessionServer,
    build_correction_surface,
    resolve_correction_surface,
)
from tests.helpers.correction_runtime import (
    AUTUMN_PERIOD,
    BIRCH,
    CEDAR,
    REPO,
    SPRING_PERIOD,
    RefusedCalculation,
    SliceCalculation,
    api,
    api_status,
    assert_redacted,
    assert_refusal_text_absent,
    choice_on,
    correction_evidence,
    opened_runtime,
    session_workspace,
    withdraw_financing,
)
from tests.helpers.lost_responses import lose_first

# Opens a committed seed and calculates it on the worksheet slice (both runners and
# the presentation model): 2 to 4.5 s a call under xdist, over the fast-lane budget.
SEEDED = pytest.mark.live


_NO_CONFIRMATION = "no confirmation was received"
_UNKNOWN = {"outcome": "unknown", "reason": "The outcome cannot be determined in this session."}


class _StubRuntime:
    """Just enough of ``CorrectionRuntime`` to drive admission."""

    def state(self) -> dict[str, Any]:
        return {"saved_run_id": "demo.stub", "line21_rows": [], "choices": {}}

    def choose(self, finding_id: str) -> dict[str, Any]:
        return {"status": "not-a-target", "reason": "stub"}

    def confirm(
        self, token: str, response: str, *,
        revision: int | None = None, supersede: Sequence[str] | None = None,
    ) -> dict[str, Any]:
        raise CorrectionSessionError("correction-unknown-token")

    def cancel(self, token: str) -> dict[str, Any]:
        return {"outcome": "cancelled"}

    def outcome(self, token: str) -> dict[str, Any]:
        return dict(_UNKNOWN)

    def retry(self, token: str) -> dict[str, Any]:
        raise CorrectionSessionError("correction-retry-no-correction")

    def calculate(self) -> dict[str, Any]:
        return {"calculated": False}


def _static_root(directory: Path) -> Path:
    root = directory / "static"
    root.mkdir()
    (root / "index.html").write_text("<!doctype html><title>demo</title>", encoding="utf-8")
    return root


class Admission(unittest.TestCase):
    def test_malformed_and_unknown_token_refused_without_echo(self) -> None:
        with TemporaryDirectory(prefix="sli-correction-admission-") as tmp:
            with CorrectionSessionServer(_StubRuntime(), _static_root(Path(tmp))) as server:
                root = server.url.rsplit("/", 1)[0]

                request = urllib.request.Request(
                    f"{root}/api/choose", data=b"not json",
                    headers={"Content-Type": "application/json"}, method="POST")
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    urllib.request.urlopen(request, timeout=10)
                self.assertEqual(caught.exception.code, 400)
                self.assertNotIn("not json", json.dumps(json.loads(caught.exception.read())))
                caught.exception.close()

                status, _body = api_status(root, "choose", {"finding_id": "x", "extra": "y"})
                self.assertEqual(status, 422)
                status, body = api_status(root, "confirm", {"token": "nope", "response": "no"})
                self.assertEqual(status, 422)
                self.assertNotIn("nope", json.dumps(body))

                # Outcome and retry take exactly {token}.
                for route, payload, leaked in (
                    ("outcome", {"token": "kept-secret", "extra": "leaked-extra"}, "leaked-extra"),
                    ("retry", {}, "retry-without-a-token"),
                ):
                    status, refused = api_status(root, route, payload)
                    self.assertEqual(status, 422)
                    self.assertNotIn(leaked, json.dumps(refused))
                    self.assertNotIn("kept-secret", json.dumps(refused))


class ServedPage(unittest.TestCase):
    def test_the_page_served_is_the_adopted_surface_artifact(self) -> None:
        resolved = resolve_correction_surface(REPO)
        with TemporaryDirectory(prefix="sli-correction-served-") as tmp:
            dist = build_correction_surface(session_workspace(Path(tmp)), repo_root=REPO)
            with CorrectionSessionServer(_StubRuntime(), dist) as server:
                with urllib.request.urlopen(server.url, timeout=10) as response:
                    self.assertEqual(response.status, 200)
                    served = response.read()
        self.assertEqual(served, (resolved.content_dir / resolved.manifest["entrypoint_html"]).read_bytes())


class _Served(unittest.TestCase):
    def serve(self, runtime: CorrectionRuntime, directory: Path, **server_options: Any) -> str:
        server = CorrectionSessionServer(runtime, _static_root(directory), **server_options)
        self.addCleanup(server.close)
        return server.url.rsplit("/", 1)[0]

    def open(self) -> tuple[CorrectionRuntime, SliceCalculation, Path]:
        held = TemporaryDirectory(prefix="demo-correction-transport-")
        self.addCleanup(held.cleanup)
        runtime, calculation = opened_runtime(Path(held.name))
        return runtime, calculation, Path(held.name)


@SEEDED
class OutcomeRoutes(_Served):
    def test_a_calculated_outcome_is_recovered_by_its_own_token(self) -> None:
        runtime, _calculation, directory = self.open()
        root = self.serve(runtime, directory)
        state = api(root, "state")
        self.assertEqual(state["line21_value"], 2300)
        cedar, birch = choice_on(state["choices"], CEDAR), choice_on(state["choices"], BIRCH)

        token = api(root, "choose", {"finding_id": cedar["finding_id"]})["token"]
        result = api(root, "confirm", {"token": token, "response": "no"})
        self.assertEqual(result["outcome"], "saved-and-calculated")
        recovered = api(root, "outcome", {"token": token})
        self.assertTrue(recovered["recovered"])
        self.assertEqual({k: v for k, v in recovered.items() if k != "recovered"}, result)
        self.assertNotIn(token, json.dumps(recovered))
        self.assertEqual(api(root, "outcome", {"token": "foreign-token"}), _UNKNOWN)
        self.assertEqual(len(correction_evidence(runtime._log.read().acts)), 1)
        self.assertEqual(api(root, "state")["line21_value"], 2300)

    def test_a_token_refused_before_saving_keeps_its_own_outcome(self) -> None:
        runtime, _calculation, directory = self.open()
        root = self.serve(runtime, directory)
        runtime.coordinate_run = RefusedCalculation()
        state = api(root, "state")
        cedar, birch = choice_on(state["choices"], CEDAR), choice_on(state["choices"], BIRCH)
        token = api(root, "choose", {"finding_id": cedar["finding_id"]})["token"]
        result = api(root, "confirm", {"token": token, "response": "no"})
        self.assertEqual(result["outcome"], "saved-not-calculated")

        birch_token = api(root, "choose", {"finding_id": birch["finding_id"]})["token"]
        withdraw_financing(runtime, birch["borrowing_ref"], SPRING_PERIOD)
        refused = api(root, "confirm", {"token": birch_token, "response": "no"})
        self.assertEqual(refused["outcome"], "not-saved")
        assert_redacted(self, refused["reason"])
        other = api(root, "outcome", {"token": birch_token})
        self.assertEqual(other, {**refused, "recovered": True})
        self.assertEqual(api(root, "outcome", {"token": token})["successor_finding_id"],
                         result["successor_finding_id"])
        self.assertEqual(len(correction_evidence(runtime._log.read().acts)), 1)

    def test_an_unconfirmed_token_is_closed_by_reading_its_outcome(self) -> None:
        runtime, _calculation, directory = self.open()
        root = self.serve(runtime, directory)
        cedar = choice_on(api(root, "state")["choices"], CEDAR)
        pending_token = api(root, "choose", {"finding_id": cedar["finding_id"]})["token"]
        unconfirmed = api(root, "outcome", {"token": pending_token})
        self.assertEqual((unconfirmed["outcome"], unconfirmed["reason"]), ("not-saved", _NO_CONFIRMATION))
        status, body = api_status(root, "confirm", {"token": pending_token, "response": "yes"})
        self.assertEqual(status, 422)
        self.assertNotIn(pending_token, json.dumps(body))
        self.assertEqual(correction_evidence(runtime._log.read().acts), [])

    def test_a_lost_confirm_reply_is_recovered_without_a_second_save(self) -> None:
        runtime, _calculation, directory = self.open()
        root = self.serve(runtime, directory, alter_response=lose_first("/api/confirm"))
        runtime.coordinate_run = RefusedCalculation()
        cedar = choice_on(api(root, "state")["choices"], CEDAR)
        token = api(root, "choose", {"finding_id": cedar["finding_id"]})["token"]
        with self.assertRaises((urllib.error.URLError, ConnectionError, OSError)):
            api(root, "confirm", {"token": token, "response": "no"}, timeout=60)
        recovered = api(root, "outcome", {"token": token})
        self.assertEqual(recovered["outcome"], "saved-not-calculated")
        self.assertEqual(recovered["predecessor_finding_id"], cedar["finding_id"])
        self.assertEqual(len(correction_evidence(runtime._log.read().acts)), 1)
        # Confirming the same token again replays it and saves nothing more.
        replayed = api(root, "confirm", {"token": token, "response": "no"})
        self.assertTrue(replayed["already_used"])
        self.assertEqual(replayed["successor_finding_id"], recovered["successor_finding_id"])
        self.assertEqual(len(correction_evidence(runtime._log.read().acts)), 1)


@SEEDED
class RetryRoute(_Served):
    def test_retry_route_recovers_saved_not_calculated(self) -> None:
        runtime, calculation, directory = self.open()
        root = self.serve(runtime, directory)
        runtime.coordinate_run = RefusedCalculation(calculation, times=1)
        cedar = choice_on(api(root, "state")["choices"], CEDAR)
        token = api(root, "choose", {"finding_id": cedar["finding_id"]})["token"]
        first = api(root, "confirm", {"token": token, "response": "no"})
        self.assertEqual(first["outcome"], "saved-not-calculated")
        assert_refusal_text_absent(self, first)
        acts_after_save = runtime._log.read().acts

        retried = api(root, "retry", {"token": token})
        self.assertEqual(retried["outcome"], "saved-and-calculated")
        self.assertEqual(retried["successor_finding_id"], first["successor_finding_id"])
        recorded = api(root, "outcome", {"token": token})
        self.assertEqual(recorded["outcome"], "saved-and-calculated")
        self.assertTrue(recorded["recovered"])
        self.assertEqual(runtime._log.read().acts, acts_after_save)

    def test_retry_route_refuses_a_superseded_correction(self) -> None:
        runtime, _calculation, directory = self.open()
        root = self.serve(runtime, directory)
        refusing = RefusedCalculation()
        runtime.coordinate_run = refusing
        cedar = choice_on(api(root, "state")["choices"], CEDAR)
        first_token = api(root, "choose", {"finding_id": cedar["finding_id"]})["token"]
        first = api(root, "confirm", {"token": first_token, "response": "no"})
        second_token = api(root, "choose", {"finding_id": cedar["finding_id"]})["token"]
        self.assertEqual(api(root, "confirm", {"token": second_token, "response": "yes"})["outcome"],
                         "saved-not-calculated")
        acts_after = runtime._log.read().acts
        calls = refusing.calls

        refused = api(root, "retry", {"token": first_token})
        self.assertEqual(refused["outcome"], "refused")
        assert_redacted(self, refused["reason"])
        self.assertNotIn(first_token, json.dumps(refused))
        self.assertEqual(refusing.calls, calls)  # nothing ran
        self.assertEqual(runtime._log.read().acts, acts_after)
        recorded = api(root, "outcome", {"token": first_token})
        self.assertEqual(recorded["successor_finding_id"], first["successor_finding_id"])
        self.assertEqual(recorded["outcome"], "saved-not-calculated")

    def test_a_pre_save_refusal_is_reported_over_the_route(self) -> None:
        runtime, _calculation, directory = self.open()
        root = self.serve(runtime, directory)
        cedar = choice_on(api(root, "state")["choices"], CEDAR)
        token = api(root, "choose", {"finding_id": cedar["finding_id"]})["token"]
        withdraw_financing(runtime, cedar["borrowing_ref"], AUTUMN_PERIOD)
        refused = api(root, "confirm", {"token": token, "response": "no"})
        self.assertEqual(refused["outcome"], "not-saved")
        assert_redacted(self, refused["reason"])
        self.assertEqual(correction_evidence(runtime._log.read().acts), [])


if __name__ == "__main__":
    unittest.main()
