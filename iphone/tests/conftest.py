"""Lets the tests find the app, and makes sure the copied files are there."""

import sys
from pathlib import Path

import pytest

SRC = Path(__file__).parents[1] / "src"

# The main test run has no toga and uses the real Apollo, so it skips this folder.
try:
    import toga_dummy  # noqa: F401
except ImportError:
    collect_ignore_glob = ["test_*.py"]
else:
    sys.path.insert(0, str(SRC))


@pytest.fixture
def resources() -> Path:
    folder = SRC / "apollo_iphone" / "resources"
    if not (folder / "band.wav").exists():
        pytest.fail("Run copy_core.py first.")
    return folder
