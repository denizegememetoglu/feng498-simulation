"""Shared fixtures.

The raw partner data (the SAP workbook under data/ and the dispatch-record
cache under output/) is confidential and is not part of the repository. Tests
that need it ask for the fixtures below and are skipped when it is absent, so
the suite passes from a fresh clone and still runs in full next to the data.
"""

import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


@pytest.fixture(autouse=True)
def _run_from_repo_root(monkeypatch):
    """The loaders resolve data/, output/ and config/ relative to the repo root."""
    monkeypatch.chdir(ROOT)


@pytest.fixture
def raw_workbook():
    """Path of the raw SAP workbook; skips the test when it is not available."""
    from src.data_loader import _resolve_data_path

    try:
        return _resolve_data_path()
    except FileNotFoundError:
        pytest.skip("raw SAP workbook (data/) is partner data and is not in the repository")


@pytest.fixture
def zwm92_cache():
    """Path of the cached dispatch records; skips the test when it is not available."""
    from src import config

    path = config.ZWM92_ORDERS_CACHE
    if not os.path.exists(path):
        pytest.skip("dispatch-record cache (output/) is built from partner data "
                    "and is not in the repository")
    return path
