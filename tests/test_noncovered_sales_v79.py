"""Current-core noncovered sale arithmetic, grouped closure, and covered-route refusals."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from tests import core_v1, evidence_loader
from tests.helpers import current_core_returns as ccr
from tests.helpers.current_core_upgrade import finish
from tests.test_sale_explanation_wording_v107_live import _load as _load_sale_harness

# The evidence harness runs each case through the live coordinator.
pytestmark = pytest.mark.live

REPO = Path(__file__).resolve().parents[1]
EVIDENCE = REPO / "docs/phases/engine-breadth/milestones/noncovered-sales-evidence"
QUESTION = "Did you sell any securities whose basis was not reported to the IRS?"
REFUSAL = "BASIS_NOT_REPORTED_ON_COVERED"
REFUSAL_SENTENCE = (
    "Record this sale as a noncovered sale. The broker did not report its basis to the IRS."
)
WASH_SENTENCE = "You entered a wash-sale loss for column (g), but this sale has no loss, so there is nothing to disallow."
# Lines 2 and 9 select closure_backed_zero under a "yes" with no member of that
# term as well as under a "no", and block for an unanswered, stale or
# conflicting answer, a refused in-class boundary, or a failed sale check.
LINE_EXPLAINS = {
    "schedule-d.line-2": {
        "computed_zero": (
            "Schedule D line 2, column (h), is zero because nothing of this kind was sold, or because "
            "your box B proceeds, basis, and adjustments net to zero."
        ),
        "closure_backed_zero": (
            "Schedule D line 2, column (h), is zero. No short-term sale whose basis was not "
            "reported to the IRS is recorded, and your answer about those sales confirms the list is complete."
        ),
        "blocked": (
            "Schedule D line 2, column (h), has no value yet. It waits for your answers about sales "
            "whose basis was not reported to the IRS, or for a recorded short-term sale of that kind "
            "to pass its checks."
        ),
    },
    "schedule-d.line-9": {
        "computed_zero": (
            "Schedule D line 9, column (h), is zero because nothing of this kind was sold, or because "
            "your box E proceeds, basis, and adjustments net to zero."
        ),
        "closure_backed_zero": (
            "Schedule D line 9, column (h), is zero. No long-term sale whose basis was not "
            "reported to the IRS is recorded, and your answer about those sales confirms the list is complete."
        ),
        "blocked": (
            "Schedule D line 9, column (h), has no value yet. It waits for your answers about sales "
            "whose basis was not reported to the IRS, or for a recorded long-term sale of that kind "
            "to pass its checks."
        ),
    },
}
RETIRED_EXPLAINS = ("You said you have no", "waiting for the basis of")
QUESTION_CASES = {
    "boundary_no_with_member",
    "late_member_unclosed",
    "late_yes_stale",
    "yes_then_no_with_member",
}
REFUSAL_CASES = {
    "covered_both_boundaries_no",
    "covered_flag_corrected_to_no",
    "covered_flag_no_path_a",
    "covered_flag_no_st",
    "covered_flag_no_w_lt",
    "covered_flag_no_w_st",
}

EXPECTED: dict[str, dict[str, Any]] = {
    'boundary_no_with_member': {
        "lines": {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-7': ['blocked', None],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['blocked', None],
            'schedule-d.line-15': ['blocked', None],
            'schedule-d.line-16': ['blocked', None],
            'schedule-d.line-21': ['blocked', None],
        },
        'attachments': {'f8949': 'blocked', 'schedule-d': 'blocked'},
        'error': None,
    },
    'boundary_no_without_member': {
        "lines": {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-1a': ['computed_zero', 0],
            'schedule-d.line-2': ['computed_zero', 0],
            'schedule-d.line-7': ['blocked', None],
            'schedule-d.line-8a': ['computed_zero', 0],
            'schedule-d.line-9': ['computed_zero', 0],
            'schedule-d.line-15': ['blocked', None],
            'schedule-d.line-16': ['blocked', None],
            'schedule-d.line-21': ['blocked', None],
        },
        'attachments': {'f8949': 'blocked', 'schedule-d': 'blocked'},
        'error': None,
    },
    'code_w_on_gain': {
        "lines": {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['blocked', None],
            'schedule-d.line-15': ['blocked', None],
            'schedule-d.line-16': ['blocked', None],
            'schedule-d.line-21': ['blocked', None],
        },
        'attachments': {'f8949': 'blocked', 'schedule-d': 'blocked'},
        'error': None,
    },
    'covered_both_boundaries_no': {
        "lines": {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-7': ['blocked', None],
            'schedule-d.line-8a': ['blocked', None],
            'schedule-d.line-9': ['closure_backed_zero', 0],
            'schedule-d.line-15': ['blocked', None],
            'schedule-d.line-16': ['blocked', None],
            'schedule-d.line-21': ['blocked', None],
        },
        'attachments': {'f8949': 'blocked', 'schedule-d': 'blocked'},
        'error': None,
    },
    'covered_flag_corrected_to_no': {
        "lines": {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['blocked', None],
            'schedule-d.line-9': ['closure_backed_zero', 0],
            'schedule-d.line-15': ['blocked', None],
            'schedule-d.line-16': ['blocked', None],
            'schedule-d.line-21': ['blocked', None],
        },
        'attachments': {'f8949': 'guard_inapplicable', 'schedule-d': 'blocked'},
        'error': None,
    },
    'covered_flag_corrected_to_yes': {
        "lines": {
            'form1040.line-15': ['published_value', 38250],
            'form1040.line-16': ['published_value', 3875],
            'form1040.line-7a': ['published_value', 4000],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['published_value', 4000],
            'schedule-d.line-9': ['closure_backed_zero', 0],
            'schedule-d.line-15': ['published_value', 4000],
            'schedule-d.line-16': ['published_value', 4000],
            'schedule-d.line-21': ['computed_zero', 0],
        },
        'attachments': {'f8949': 'guard_inapplicable', 'schedule-d': 'published'},
        'error': None,
    },
    'covered_flag_no_path_a': {
        "lines": {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['blocked', None],
            'schedule-d.line-9': ['closure_backed_zero', 0],
            'schedule-d.line-15': ['blocked', None],
            'schedule-d.line-16': ['blocked', None],
            'schedule-d.line-21': ['blocked', None],
        },
        'attachments': {'f8949': 'guard_inapplicable', 'schedule-d': 'blocked'},
        'error': None,
    },
    'covered_flag_no_st': {
        "lines": {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-1a': ['blocked', None],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-7': ['blocked', None],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['closure_backed_zero', 0],
            'schedule-d.line-15': ['computed_zero', 0],
            'schedule-d.line-16': ['blocked', None],
            'schedule-d.line-21': ['blocked', None],
        },
        'attachments': {'f8949': 'guard_inapplicable', 'schedule-d': 'blocked'},
        'error': None,
    },
    'covered_flag_no_w_lt': {
        "lines": {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['closure_backed_zero', 0],
            'schedule-d.line-15': ['blocked', None],
            'schedule-d.line-16': ['blocked', None],
            'schedule-d.line-21': ['blocked', None],
        },
        'attachments': {'f8949': 'blocked', 'schedule-d': 'blocked'},
        'error': None,
    },
    'covered_flag_no_w_st': {
        "lines": {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-7': ['blocked', None],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['closure_backed_zero', 0],
            'schedule-d.line-15': ['computed_zero', 0],
            'schedule-d.line-16': ['blocked', None],
            'schedule-d.line-21': ['blocked', None],
        },
        'attachments': {'f8949': 'blocked', 'schedule-d': 'blocked'},
        'error': None,
    },
    'covered_flag_yes': {
        "lines": {
            'form1040.line-15': ['published_value', 38250],
            'form1040.line-16': ['published_value', 3875],
            'form1040.line-7a': ['published_value', 4000],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['published_value', 4000],
            'schedule-d.line-9': ['closure_backed_zero', 0],
            'schedule-d.line-15': ['published_value', 4000],
            'schedule-d.line-16': ['published_value', 4000],
            'schedule-d.line-21': ['computed_zero', 0],
        },
        'attachments': {'f8949': 'guard_inapplicable', 'schedule-d': 'published'},
        'error': None,
    },
    'duplicate_horizon': {
        "lines": {
        },
        'attachments': {},
        'error': 'HorizonModelError',
    },
    'late_member_reopened': {
        "lines": {
            'form1040.line-15': ['published_value', 38250],
            'form1040.line-16': ['published_value', 3875],
            'form1040.line-7a': ['published_value', 4000],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['published_value', 4000],
            'schedule-d.line-15': ['published_value', 4000],
            'schedule-d.line-16': ['published_value', 4000],
            'schedule-d.line-21': ['computed_zero', 0],
        },
        'attachments': {'f8949': 'published', 'schedule-d': 'published'},
        'error': None,
    },
    'late_member_unclosed': {
        "lines": {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-7': ['blocked', None],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['blocked', None],
            'schedule-d.line-15': ['blocked', None],
            'schedule-d.line-16': ['blocked', None],
            'schedule-d.line-21': ['blocked', None],
        },
        'attachments': {'f8949': 'blocked', 'schedule-d': 'blocked'},
        'error': None,
    },
    'late_yes_reanswered': {
        "lines": {
            'form1040.line-15': ['published_value', 38250],
            'form1040.line-16': ['published_value', 3875],
            'form1040.line-7a': ['published_value', 4000],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['published_value', 4000],
            'schedule-d.line-15': ['published_value', 4000],
            'schedule-d.line-16': ['published_value', 4000],
            'schedule-d.line-21': ['computed_zero', 0],
        },
        'attachments': {'f8949': 'published', 'schedule-d': 'published'},
        'error': None,
    },
    'late_yes_stale': {
        "lines": {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-7': ['blocked', None],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['blocked', None],
            'schedule-d.line-15': ['blocked', None],
            'schedule-d.line-16': ['blocked', None],
            'schedule-d.line-21': ['blocked', None],
        },
        'attachments': {'f8949': 'blocked', 'schedule-d': 'blocked'},
        'error': None,
    },
    'lt_gain': {
        "lines": {
            'form1040.line-15': ['published_value', 38250],
            'form1040.line-16': ['published_value', 3875],
            'form1040.line-7a': ['published_value', 4000],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['published_value', 4000],
            'schedule-d.line-15': ['published_value', 4000],
            'schedule-d.line-16': ['published_value', 4000],
            'schedule-d.line-21': ['computed_zero', 0],
        },
        'attachments': {'f8949': 'published', 'schedule-d': 'published'},
        'error': None,
    },
    'one_exempt_dividend': {
        "lines": {
            'form1040.line-15': ['published_value', 34250],
            'form1040.line-16': ['published_value', 3875],
            'form1040.line-7a': ['computed_zero', 0],
            'schedule-d.line-1a': ['computed_zero', 0],
            'schedule-d.line-2': ['computed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['computed_zero', 0],
            'schedule-d.line-9': ['computed_zero', 0],
            'schedule-d.line-15': ['computed_zero', 0],
            'schedule-d.line-16': ['computed_zero', 0],
            'schedule-d.line-21': ['computed_zero', 0],
        },
        'attachments': {'f8949': 'guard_inapplicable', 'schedule-d': 'guard_inapplicable'},
        'error': None,
    },
    'one_exempt_interest': {
        "lines": {
            'form1040.line-15': ['published_value', 34250],
            'form1040.line-16': ['published_value', 3875],
            'form1040.line-7a': ['computed_zero', 0],
            'schedule-d.line-1a': ['computed_zero', 0],
            'schedule-d.line-2': ['computed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['computed_zero', 0],
            'schedule-d.line-9': ['computed_zero', 0],
            'schedule-d.line-15': ['computed_zero', 0],
            'schedule-d.line-16': ['computed_zero', 0],
            'schedule-d.line-21': ['computed_zero', 0],
        },
        'attachments': {'f8949': 'guard_inapplicable', 'schedule-d': 'guard_inapplicable'},
        'error': None,
    },
    'one_finding': {
        "lines": {
            'form1040.line-15': ['published_value', 34250],
            'form1040.line-16': ['published_value', 3875],
            'form1040.line-7a': ['computed_zero', 0],
            'schedule-d.line-1a': ['computed_zero', 0],
            'schedule-d.line-2': ['computed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['computed_zero', 0],
            'schedule-d.line-9': ['computed_zero', 0],
            'schedule-d.line-15': ['computed_zero', 0],
            'schedule-d.line-16': ['computed_zero', 0],
            'schedule-d.line-21': ['computed_zero', 0],
        },
        'attachments': {'f8949': 'guard_inapplicable', 'schedule-d': 'guard_inapplicable'},
        'error': None,
    },
    'one_foreign_tax': {
        "lines": {
            'form1040.line-15': ['published_value', 34350],
            'form1040.line-16': ['published_value', 3887],
            'form1040.line-7a': ['computed_zero', 0],
            'schedule-d.line-1a': ['computed_zero', 0],
            'schedule-d.line-2': ['computed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['computed_zero', 0],
            'schedule-d.line-9': ['computed_zero', 0],
            'schedule-d.line-15': ['computed_zero', 0],
            'schedule-d.line-16': ['computed_zero', 0],
            'schedule-d.line-21': ['computed_zero', 0],
        },
        'attachments': {'f8949': 'guard_inapplicable', 'schedule-d': 'guard_inapplicable'},
        'error': None,
    },
    'one_gambling_loss': {
        "lines": {
            'form1040.line-15': ['published_value', 34250],
            'form1040.line-16': ['published_value', 3875],
            'form1040.line-7a': ['computed_zero', 0],
            'schedule-d.line-1a': ['computed_zero', 0],
            'schedule-d.line-2': ['computed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['computed_zero', 0],
            'schedule-d.line-9': ['computed_zero', 0],
            'schedule-d.line-15': ['computed_zero', 0],
            'schedule-d.line-16': ['computed_zero', 0],
            'schedule-d.line-21': ['computed_zero', 0],
        },
        'attachments': {'f8949': 'guard_inapplicable', 'schedule-d': 'guard_inapplicable'},
        'error': None,
    },
    'one_itemized': {
        "lines": {
            'form1040.line-15': ['published_value', 34250],
            'form1040.line-16': ['published_value', 3875],
            'form1040.line-7a': ['computed_zero', 0],
            'schedule-d.line-1a': ['computed_zero', 0],
            'schedule-d.line-2': ['computed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['computed_zero', 0],
            'schedule-d.line-9': ['computed_zero', 0],
            'schedule-d.line-15': ['computed_zero', 0],
            'schedule-d.line-16': ['computed_zero', 0],
            'schedule-d.line-21': ['computed_zero', 0],
        },
        'attachments': {'f8949': 'guard_inapplicable', 'schedule-d': 'guard_inapplicable'},
        'error': None,
    },
    'one_mortgage': {
        "lines": {
            'form1040.line-15': ['published_value', 34250],
            'form1040.line-16': ['published_value', 3875],
            'form1040.line-7a': ['computed_zero', 0],
            'schedule-d.line-1a': ['computed_zero', 0],
            'schedule-d.line-2': ['computed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['computed_zero', 0],
            'schedule-d.line-9': ['computed_zero', 0],
            'schedule-d.line-15': ['computed_zero', 0],
            'schedule-d.line-16': ['computed_zero', 0],
            'schedule-d.line-21': ['computed_zero', 0],
        },
        'attachments': {'f8949': 'guard_inapplicable', 'schedule-d': 'guard_inapplicable'},
        'error': None,
    },
    'one_part_ii_b': {
        "lines": {
            'form1040.line-15': ['computed_zero', 0],
            'form1040.line-16': ['computed_zero', 0],
            'form1040.line-7a': ['computed_zero', 0],
            'schedule-d.line-1a': ['computed_zero', 0],
            'schedule-d.line-2': ['computed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['computed_zero', 0],
            'schedule-d.line-9': ['computed_zero', 0],
            'schedule-d.line-15': ['computed_zero', 0],
            'schedule-d.line-16': ['computed_zero', 0],
            'schedule-d.line-21': ['computed_zero', 0],
        },
        'attachments': {'f8949': 'guard_inapplicable', 'schedule-d': 'guard_inapplicable'},
        'error': None,
    },
    'one_student_loan': {
        "lines": {
            'form1040.line-15': ['published_value', 34050],
            'form1040.line-16': ['published_value', 3851],
            'form1040.line-7a': ['computed_zero', 0],
            'schedule-d.line-1a': ['computed_zero', 0],
            'schedule-d.line-2': ['computed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['computed_zero', 0],
            'schedule-d.line-9': ['computed_zero', 0],
            'schedule-d.line-15': ['computed_zero', 0],
            'schedule-d.line-16': ['computed_zero', 0],
            'schedule-d.line-21': ['computed_zero', 0],
        },
        'attachments': {'f8949': 'guard_inapplicable', 'schedule-d': 'guard_inapplicable'},
        'error': None,
    },
    'one_wage': {
        "lines": {
            'form1040.line-15': ['published_value', 34250],
            'form1040.line-16': ['published_value', 3875],
            'form1040.line-7a': ['computed_zero', 0],
            'schedule-d.line-1a': ['computed_zero', 0],
            'schedule-d.line-2': ['computed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['computed_zero', 0],
            'schedule-d.line-9': ['computed_zero', 0],
            'schedule-d.line-15': ['computed_zero', 0],
            'schedule-d.line-16': ['computed_zero', 0],
            'schedule-d.line-21': ['computed_zero', 0],
        },
        'attachments': {'f8949': 'guard_inapplicable', 'schedule-d': 'guard_inapplicable'},
        'error': None,
    },
    'st_loss': {
        "lines": {
            'form1040.line-15': ['published_value', 31250],
            'form1040.line-16': ['published_value', 3515],
            'form1040.line-7a': ['published_value', -3000],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['published_value', -6000],
            'schedule-d.line-7': ['published_value', -6000],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['closure_backed_zero', 0],
            'schedule-d.line-15': ['computed_zero', 0],
            'schedule-d.line-16': ['published_value', -6000],
            'schedule-d.line-21': ['published_value', 3000],
        },
        'attachments': {'f8949': 'published', 'schedule-d': 'published'},
        'error': None,
    },
    'wage_unclosed': {
        "lines": {
            'form1040.line-15': ['published_value', 34250],
            'form1040.line-16': ['published_value', 3875],
            'form1040.line-7a': ['computed_zero', 0],
            'schedule-d.line-1a': ['computed_zero', 0],
            'schedule-d.line-2': ['computed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['computed_zero', 0],
            'schedule-d.line-9': ['computed_zero', 0],
            'schedule-d.line-15': ['computed_zero', 0],
            'schedule-d.line-16': ['computed_zero', 0],
            'schedule-d.line-21': ['computed_zero', 0],
        },
        'attachments': {'f8949': 'blocked', 'schedule-d': 'blocked'},
        'error': None,
    },
    'wash': {
        "lines": {
            'form1040.line-15': ['published_value', 32250],
            'form1040.line-16': ['published_value', 3635],
            'form1040.line-7a': ['published_value', -2000],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-7': ['computed_zero', 0],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['published_value', -2000],
            'schedule-d.line-15': ['published_value', -2000],
            'schedule-d.line-16': ['published_value', -2000],
            'schedule-d.line-21': ['published_value', 2000],
        },
        'attachments': {'f8949': 'published', 'schedule-d': 'published'},
        'error': None,
    },
    'yes_then_no_with_member': {
        "lines": {
            'form1040.line-15': ['blocked', None],
            'form1040.line-16': ['blocked', None],
            'form1040.line-7a': ['blocked', None],
            'schedule-d.line-1a': ['closure_backed_zero', 0],
            'schedule-d.line-2': ['closure_backed_zero', 0],
            'schedule-d.line-7': ['blocked', None],
            'schedule-d.line-8a': ['closure_backed_zero', 0],
            'schedule-d.line-9': ['blocked', None],
            'schedule-d.line-15': ['blocked', None],
            'schedule-d.line-16': ['blocked', None],
            'schedule-d.line-21': ['blocked', None],
        },
        'attachments': {'f8949': 'blocked', 'schedule-d': 'blocked'},
        'error': None,
    },
}


def _install(world: SimpleNamespace) -> None:
    proto = world.proto
    content = world.probe.CONTENT
    if proto.BUILT.get("families"):
        return
    proto.USE_V2 = True
    bundles = {
        key: core_v1.load_content(name)
        for key, name in (
            ("st", "f1099b.noncovered-st.vocabulary.json"),
            ("lt", "f1099b.noncovered-lt.vocabulary.json"),
            ("boundary", "schedule-d-boundary-noncovered.bundle.json"),
        )
    }
    facts = {
        fact["id"]: fact
        for bundle in bundles.values()
        for fact in bundle["fact_types"]
    }
    families = []
    member_of = {}
    for path in sorted(content.glob("family.f1099b-noncovered-*.json")):
        body = json.loads(path.read_text(encoding="utf-8"))
        families.append(body["id"])
        member_of[body["id"]] = body["member_predicate"]["fact_type"]
    for term in ("st", "lt"):
        for kind in ("proceeds", "basis", "adjustment"):
            legacy = proto._family_id(term, kind)
            families.append(legacy)
            fact_id = proto._member_fact(term, kind)
            member_of[legacy] = fact_id
            facts[fact_id] = next(f for f in proto._bundle(term)["fact_types"] if f["id"] == fact_id)
    probe = world.probe
    from tests.test_collect_closure import _package_index

    _, _, current_facts, _ = _package_index()
    probe.FACT_TYPES.update(current_facts)
    for operation in ("record", "correct"):
        original = getattr(probe, operation)

        def keep_sale(acts: list[dict[str, Any]], family_id: str, *args: Any, _original: Any = original) -> list[dict[str, Any]]:
            if family_id.startswith("tax.us.2025.f1099b.covered-") and family_id.endswith(("-proceeds", "-basis", "-adjustment")):
                return acts
            return cast(list[dict[str, Any]], _original(acts, family_id, *args))

        setattr(probe, operation, keep_sale)
    proto.BUILT.clear()
    proto.BUILT.update({
        "bundles": bundles,
        "facts": facts,
        "families": families,
        "member_of": member_of,
    })


@pytest.fixture(scope="module")
def world() -> SimpleNamespace:
    sys.path.insert(0, str(EVIDENCE))
    p0b = cast(Any, evidence_loader.load(EVIDENCE / "p0b.py", "p0b"))
    probe = cast(Any, evidence_loader.load(EVIDENCE / "probe.py", "probe"))
    proto = cast(Any, evidence_loader.load(EVIDENCE / "prototype.py", "prototype"))
    track0 = cast(Any, evidence_loader.load(EVIDENCE / "track0.py", "track0"))

    loaded = SimpleNamespace(p0b=p0b, probe=probe, proto=proto, track0=track0)
    _install(loaded)
    cases = p0b._cases()
    cases.pop("_part_ii_b_build_error", None)
    neighbors = p0b._neighbors()
    neighbors.pop("_part_ii_b_build_error", None)
    loaded.track0._finish = lambda acts, *, note, **_: _finish_sale(
        acts, note, withhold=("tax.us.2025.f1099b.noncovered-sold.source-closure",),
    )
    loaded.cases = cases
    loaded.neighbors = neighbors
    return loaded


def _finish_sale(acts: list[dict[str, Any]], note: str, *, withhold: tuple[str, ...]) -> list[dict[str, Any]]:
    h, probe = _load_sale_harness()
    has_1099b = any(
        act.get("kind") == "member-transition"
        and str(act["payload"]["family"]["id"]).startswith("tax.us.2025.f1099b.")
        and not str(act["payload"]["family"]["id"]).endswith(("-proceeds", "-basis", "-adjustment"))
        for act in acts
    )
    answered = probe.add_standard_answers(acts, h.CURRENT, h, ccr, has_1099b=has_1099b, tag="current.sale")
    return finish(answered, note=note, withhold=withhold)


def _pin(probe: Any) -> None:
    probe.PACKAGE = core_v1.PACKAGE.name
    probe.PACKAGE_VERSION = core_v1.PACKAGE_VERSION
    probe.REGISTRY = core_v1.REGISTRY.name
    probe.RELEASE = core_v1.RELEASE.name
    probe.RELEASE_VERSION = core_v1.RELEASE_VERSION


def _line_map(result: dict[str, Any]) -> dict[str, list[Any]]:
    found: dict[str, list[Any]] = {}
    for row in result.get("lines") or []:
        citizen = str(row.get("id") or "")
        short = citizen.removeprefix("tax.us.2025.")
        if short in {
            "form1040.line-15", "form1040.line-16", "form1040.line-7a",
            "schedule-d.line-1a", "schedule-d.line-2", "schedule-d.line-7", "schedule-d.line-8a",
            "schedule-d.line-9", "schedule-d.line-15", "schedule-d.line-16",
            "schedule-d.line-21",
        }:
            value = row.get("value")
            if isinstance(value, float) and value.is_integer():
                value = int(value)
            found[short] = [row.get("disposition"), value]
    return found


def _attachments(result: dict[str, Any]) -> dict[str, str]:
    found: dict[str, str] = {}
    for row in result.get("attachments") or []:
        name = str(row.get("id") or "").split(".")[-1]
        if name in {"f8949", "schedule-d"}:
            found[name] = row.get("disposition")
    return found


def _explains(result: dict[str, Any]) -> dict[str, tuple[Any, Any]]:
    found: dict[str, tuple[Any, Any]] = {}
    for row in result.get("lines") or []:
        short = str(row.get("id") or "").removeprefix("tax.us.2025.")
        if short in LINE_EXPLAINS:
            found[short] = (row.get("disposition"), row.get("explain"))
    return found


def _sentences(result: dict[str, Any]) -> list[str]:
    found: list[str] = []
    for row in result.get("lines") or []:
        found.extend(str(reason) for reason in (row.get("reasons") or []))
    return found


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_current_noncovered_sale_cases(world: SimpleNamespace, name: str) -> None:
    _pin(world.probe)
    result = world.track0._execute(world.cases[name], f"demo.ns.current.{name}")
    expected = EXPECTED[name]
    if expected["error"] == "HorizonModelError":
        assert result.get("error") == "HorizonModelError"
        assert result.get("horizon_refused") is True
        assert "demo.ns.p0b.shared.h0" in str(result.get("message"))
        return
    assert result.get("error") is None, result.get("message")
    assert result.get("presentation_valid") is True
    assert result.get("stop_reason") == "saturated"
    assert _line_map(result) == expected["lines"]
    assert _attachments(result) == expected["attachments"]
    sentences = _sentences(result)
    if name in QUESTION_CASES:
        assert any(QUESTION in sentence for sentence in sentences)
    if name in REFUSAL_CASES:
        assert any(REFUSAL in (row.get("missing") or []) for row in (result.get("blocked") or []))
        assert any(REFUSAL_SENTENCE in sentence for sentence in sentences)
    if name == "code_w_on_gain":
        assert any(WASH_SENTENCE in sentence for sentence in sentences)
    for field, (disposition, explain) in _explains(result).items():
        assert not any(retired in str(explain) for retired in RETIRED_EXPLAINS), (field, explain)
        if disposition in LINE_EXPLAINS[field]:
            assert explain == LINE_EXPLAINS[field][disposition], (field, disposition)
    if name == "lt_gain":
        # A "yes" with no short-term member: the zero must not claim a denial.
        assert _explains(result)["schedule-d.line-2"][0] == "closure_backed_zero"
    if name in {"lt_gain", "st_loss", "wash"}:
        # A pure box B or box E return attaches Schedule D.
        assert _attachments(result)["schedule-d"] == "published"
    if name == "one_wage":
        # One "no" on a wage return: no Schedule D, on the current core.
        assert _attachments(result)["schedule-d"] == "guard_inapplicable"



def test_expectation_table_covers_every_rerun_case(world: SimpleNamespace) -> None:
    assert set(EXPECTED) == set(world.cases)
    assert set(EXPECTED) >= QUESTION_CASES | REFUSAL_CASES | {"code_w_on_gain", "duplicate_horizon"}
    assert len(EXPECTED) == 31
