"""Track 1 and Track 2 regressions through the real coordinate run.

Each case runs synthetic ``demo.*`` returns through ``live_coordinate_run``.
The projector must refuse a derived attachment whose rows were deleted,
duplicated, reordered or given a forged finding id. Recording and correcting
a sale validate the whole object before anything is appended, a blocked
amount question links to its sale's field, and a sale companion recorded
beside a v110 sale is refused with ``RETIRED_SALE_COMPANION``.
"""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

from tests import evidence_loader

EVIDENCE = (
    Path(__file__).resolve().parents[1]
    / "docs/phases/engine-breadth/milestones/sale-amounts-once-evidence"
)
for _name in ("collection_probe", "track1_probe", "track2_sales", "track2_replay"):
    evidence_loader.load(EVIDENCE / f"{_name}.py", _name, owner=__name__)
PROBE = evidence_loader.load(EVIDENCE / "collection_probe.py", "collection_probe", owner=__name__)
TRACK1 = evidence_loader.load(EVIDENCE / "track1_probe.py", "track1_probe", owner=__name__)
SALES = evidence_loader.load(EVIDENCE / "track2_sales.py", "track2_sales", owner=__name__)


def test_projector_refuses_deleted_duplicated_reordered_and_forged_rows() -> None:
    modes = ("deleted", "duplicated", "reordered", "forged-row-id")
    with TemporaryDirectory() as directory:
        candidate = TRACK1.successor(Path(directory) / "candidate")
        acts = PROBE.sales(2100, first_row=None, second_row=None)
        assert TRACK1.check_projection_controls(candidate, acts, [2100, 3300], modes) == list(modes)


def test_attachment_admission_refusals_on_a_successor_package() -> None:
    with TemporaryDirectory() as directory:
        assert "both-representations" in TRACK1.check_admission_controls(Path(directory))


def test_sale_entry_and_correction_validate_before_append() -> None:
    SALES.recording_control()
    SALES.flag_correction_control()


def test_companion_beside_a_v110_sale_is_refused() -> None:
    SALES.legacy_companion_control()
