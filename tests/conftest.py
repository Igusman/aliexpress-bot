import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

from services import currency


@pytest.fixture(autouse=True)
def fixed_exchange_rate(monkeypatch):
    """No network: 1 USD = 4 ILS."""
    monkeypatch.setattr(currency, "_rates", {})
    monkeypatch.setattr(currency, "_next_fetch", {})
    monkeypatch.setattr(currency, "_fetch_rate", lambda code: {"USD": 4.0}[code])
