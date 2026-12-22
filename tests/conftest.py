import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest


@pytest.fixture(autouse=True)
def stats_file(tmp_path, monkeypatch):
    """Keeps the statistics of the tests out of the working directory."""
    path = tmp_path / "stats.db"
    monkeypatch.setenv("STATS_DB_PATH", str(path))
    return path
