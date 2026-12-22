import asyncio
import json
import urllib.error
import urllib.request

import pytest

from services import stats
from services.stats_api import start_stats_api


@pytest.fixture
def address(monkeypatch):
    monkeypatch.setenv("STATS_API_TOKEN", "secret")
    monkeypatch.setenv("PORT", "0")  # any free port
    server = start_stats_api()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


def get(url, authorization=None):
    request = urllib.request.Request(url, headers={"Authorization": authorization} if authorization else {})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=5) as answer:
            return answer.status, json.load(answer)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


def test_the_hub_gets_the_numbers(address):
    asyncio.run(stats.record_user(987654))
    asyncio.run(stats.record_search("שעון", stats.NOTHING))
    status, data = get(f"{address}/stats", "Bearer secret")
    assert status == 200
    assert data["users"] == {"total": 1, "new_7d": 1, "active_7d": 1}
    assert data["nothing_found_30d"] == [{"query": "שעון", "count": 1}]
    assert "987654" not in json.dumps(data)


@pytest.mark.parametrize("authorization", [None, "Bearer wrong", "secret", "Bearer "])
def test_without_the_token_nothing_is_shown(address, authorization):
    assert get(f"{address}/stats", authorization) == (401, {"error": "unauthorized"})


def test_other_paths_do_not_exist(address):
    assert get(f"{address}/", "Bearer secret")[0] == 404


def test_it_does_not_start_without_a_token(monkeypatch):
    monkeypatch.delenv("STATS_API_TOKEN", raising=False)
    assert start_stats_api() is None
