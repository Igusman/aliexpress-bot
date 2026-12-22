import asyncio
import json
from unittest.mock import AsyncMock, MagicMock

import pytest

import handlers.messages as messages
import services.aliexpress_api as api
import services.gemini as gemini
from services.ai_filter import CLOSE_RELEVANCE, EXACT_RELEVANCE, judge_titles


@pytest.fixture(autouse=True)
def gemini_key(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(gemini, "_blocked_until", 0.0)


def _answer(monkeypatch, answer):
    def generate(*args):
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, str) else answer(args[1])

    monkeypatch.setattr(gemini, "generate", generate)


def test_verdict_is_mapped_to_indexes_and_bad_numbers_ignored(monkeypatch):
    _answer(monkeypatch, json.dumps({"exact": [2, 99], "close": [1, 2, 0]}))
    assert asyncio.run(judge_titles("q", "q", ["a", "b", "c"])) == {0: CLOSE_RELEVANCE, 1: EXACT_RELEVANCE}


@pytest.mark.parametrize("answer", [RuntimeError("429"), "not json", "{}", "[]"])
def test_no_verdict_when_gemini_fails(monkeypatch, answer):
    _answer(monkeypatch, answer)
    assert asyncio.run(judge_titles("q", "q", ["a"])) is None


def test_no_verdict_without_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY")
    assert asyncio.run(judge_titles("q", "q", ["a"])) is None


def test_rate_limit_stops_further_requests(monkeypatch):
    calls = []

    def post(*args, **kwargs):
        calls.append(1)
        response = MagicMock(status_code=429)
        response.raise_for_status.side_effect = RuntimeError("429")
        return response

    monkeypatch.setattr(gemini.requests, "post", post)
    for _ in range(2):
        with pytest.raises(RuntimeError):
            gemini.generate("s", "t", timeout=1)
    assert len(calls) == 1


# Titles and sales from a real search for "foldable laundry drying rack".
LAUNDRY = [
    ("Folding Fish Dryer Portable Laundry Food Fruit Fish Drying Net Anti-mosquito Dry Rack Hanging Mesh Net", 1670),
    ("Foldable Hanging Dry Rack Fly Trap Net for Balcony Drying Food Fish Vegetables Laundry Drying Mesh Bag", 1560),
    ("Clothes Drying Hanger with 32 Clips Socks Underwear Drying Folding Laundry Hanging Rack", 557),
    ("1 Pcs 32 Clips Folding Clothes Hanger Dryer Windproof Socks Underwear Drying Rack Laundry Rack", 254),
    ("24 Clips Folding Clothes Dryer Rotatable Hanger Windproof Socks Underwear Drying Rack Laundry Rack", 313),
    ("Wall Mounted Retractable Clothes Hanger Foldable Laundry Drying Rack Stainless Steel", 140),
    ("RV Ladder Clothes Drying Rack Foldable Wall Mount Clothes Airer Laundry Drying Rack", 120),
]


def _search(monkeypatch):
    products = [
        {"product_id": i, "product_title": title, "lastest_volume": sales, "evaluate_rate": "95%",
         "target_sale_price": "10", "promotion_link": f"https://s.click.aliexpress.com/e/{i}"}
        for i, (title, sales) in enumerate(LAUNDRY)
    ]

    async def fake_api(method, params):
        return {"r": {"resp_result": {"resp_code": 200, "result": {"products": {"product": products}}}}}

    async def same_titles(titles):
        return titles

    monkeypatch.setattr(api, "call_aliexpress_sync_api", fake_api)
    monkeypatch.setattr(messages, "translate_titles_to_hebrew", same_titles)
    update = MagicMock()
    update.message.text = "foldable laundry drying rack"
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.bot.send_media_group = AsyncMock()
    asyncio.run(messages.handle_message(update, context))
    _search.replies = [call.args[0] for call in update.message.reply_text.call_args_list]
    return _search.replies[-1]


def test_search_drops_products_gemini_rejects(monkeypatch):
    def judge(text):
        lines = text.split("Titles:\n")[1].split("\n")
        return json.dumps({"exact": [i for i, line in enumerate(lines, 1) if "Fish" not in line], "close": []})

    _answer(monkeypatch, judge)
    message = _search(monkeypatch)
    assert "Fish" not in message
    assert message.count("s.click.aliexpress.com") == 5


def test_search_uses_word_rules_when_gemini_fails(monkeypatch):
    _answer(monkeypatch, RuntimeError("timeout"))
    message, notices = _search(monkeypatch), _search.replies
    assert message.count("s.click.aliexpress.com") == 5
    assert not any("לא נמצאו תוצאות מדויקות" in n for n in notices)


def test_search_says_so_when_nothing_fits(monkeypatch):
    _answer(monkeypatch, '{"exact": [], "close": []}')
    message, notices = _search(monkeypatch), _search.replies
    assert message.count("s.click.aliexpress.com") == 5
    assert any("לא נמצאו תוצאות מדויקות" in n for n in notices)
