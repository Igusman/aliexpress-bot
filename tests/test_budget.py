import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from handlers import messages, results
from services import aliexpress_api as api
from services import currency, search_sessions
from services.budget import Budget, api_price_limits, parse_budget


@pytest.mark.parametrize("text, rest, low, high", [
    ("אוזניות עד 100 שקל", "אוזניות", None, 100),
    ("אוזניות עד 100", "אוזניות", None, 100),
    ("אוזניות עד 100₪", "אוזניות", None, 100),
    ("אוזניות עד ₪100", "אוזניות", None, 100),
    ('אוזניות עד 100 ש"ח', "אוזניות", None, 100),
    ("אוזניות עד 100 ש״ח", "אוזניות", None, 100),
    ("אוזניות עד 99.90 שח", "אוזניות", None, 99.9),
    ("עד 100 שקל אוזניות אלחוטיות", "אוזניות אלחוטיות", None, 100),
    ("אוזניות עד 100 שקלים לילדים", "אוזניות לילדים", None, 100),
    ("רחפן עד 1,500 שקל", "רחפן", None, 1500),
    ("אוזניות עד מאה שקל", "אוזניות", None, 100),
    ("רחפן עד חמש מאות שקל", "רחפן", None, 500),
    ("אוזניות מתחת ל-100 שקל", "אוזניות", None, 100),
    ("אוזניות מתחת ל100", "אוזניות", None, 100),
    ("אוזניות בפחות מ-100 שקל", "אוזניות", None, 100),
    ("אוזניות לא יותר מ-100 שקל", "אוזניות", None, 100),
    ("אוזניות במחיר של עד 100 שקל", "אוזניות", None, 100),
    ("אוזניות בתקציב של 100 שקל", "אוזניות", None, 100),
    ("אוזניות תקציב 100", "אוזניות", None, 100),
    ("אוזניות ב-100 שקל", "אוזניות", None, 100),
    ("אוזניות 100 שקל", "אוזניות", None, 100),
    ("תיק גב בין 50 ל-150 שקל", "תיק גב", 50, 150),
    ("תיק גב מ-50 עד 150 שקל", "תיק גב", 50, 150),
    ("תיק גב 50-150 שקל", "תיק גב", 50, 150),
    ("תיק גב מעל 200 שקל", "תיק גב", 200, None),
    ("אייפון 15 עד 3000 שקל", "אייפון 15", None, 3000),
    ("headphones under 100 ILS", "headphones", None, 100),
    ("עד 100 שקל", "", None, 100),
    ("אוזניות עד 100 שקל!", "אוזניות", None, 100),
    ("אוזניות עד 100.", "אוזניות", None, 100),
    ("אוזניות שיעלו עד 100 שקל", "אוזניות", None, 100),
    ("אוזניות שעולות פחות מ 100 שקל", "אוזניות", None, 100),
    ("אוזניות עד 100 ש\"ח בלבד", "אוזניות", None, 100),
    ("xiaomi redmi 12 100-200 שקל", "xiaomi redmi 12", 100, 200),
])
def test_parse_budget(text, rest, low, high):
    assert parse_budget(text) == (rest, Budget(low, high))


def test_parse_budget_in_dollars():
    assert parse_budget("אוזניות עד 20 דולר") == ("אוזניות", Budget(None, 20, "USD"))
    assert parse_budget("headphones under $20") == ("headphones", Budget(None, 20, "USD"))
    assert asyncio.run(Budget(None, 20, "USD").in_ils()) == Budget(None, 80)


@pytest.mark.parametrize("text", [
    "אוזניות", "אייפון 15", "כבל עד 100 וואט", "משחק לילדים עד 10", "iphone 15 pro 256", "כבל 2 מטר",
    "סוללה מעל 20000", "shoes size 42", "led strip up to 10m", "מועדון 100", "מברגה 21v", "עד מחר",
    "שקל עתיק", "min 100 camera",
])
def test_not_a_budget(text):
    assert parse_budget(text) == (text, None)


# prices

def test_prices_are_converted_and_marked_as_approximate():
    p = {"target_sale_price": "7.5", "target_original_price": "10", "target_sale_price_currency": "USD", "__discount": 25.0}
    asyncio.run(currency.convert_prices_to_ils([p]))
    assert messages.price_line(p) == "כ-30.00₪ (במקום 40.00₪, 25% הנחה)"


def test_prices_in_shekels_stay_as_they_are():
    p = {"target_sale_price": "27.5", "target_sale_price_currency": "ILS"}
    asyncio.run(currency.convert_prices_to_ils([p]))
    assert messages.price_line(p) == "27.5₪"


def test_rate_is_fetched_once_and_survives_a_failure(monkeypatch):
    calls = []

    def fail(code):
        calls.append(code)
        raise OSError("down")

    monkeypatch.setattr(currency, "_fetch_rate", fail)
    assert asyncio.run(currency.ils_rate("USD")) == currency.FALLBACK_RATES["USD"]
    asyncio.run(currency.ils_rate("USD"))
    assert calls == ["USD"]
    assert asyncio.run(currency.ils_rate("XYZ")) is None


def test_api_limits_are_in_cents_of_the_target_currency(monkeypatch):
    monkeypatch.delenv("ALI_TARGET_CURRENCY", raising=False)
    assert asyncio.run(api_price_limits(Budget(40, 100))) == {"min_sale_price": 1000, "max_sale_price": 2501}
    monkeypatch.setenv("ALI_TARGET_CURRENCY", "ILS")
    assert asyncio.run(api_price_limits(Budget(None, 100))) == {"max_sale_price": 10001}


# the whole search; prices are 1-30 USD, which is 4-120 ILS

def search(monkeypatch, text, keywords="wireless headphones"):
    monkeypatch.delenv("ALI_TARGET_CURRENCY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    search_sessions._sessions.clear()
    requests = []

    async def fake_api(method, params):
        requests.append(params)
        products = [
            {"product_id": n, "product_title": f"Wireless Headphones {n}", "lastest_volume": 1000 + n,
             "evaluate_rate": "95%", "target_sale_price": str(n), "target_sale_price_currency": "USD",
             "promotion_link": f"https://s.click.aliexpress.com/e/{n}"}
            for n in range(1, 31)
        ]
        return {"r": {"resp_result": {"resp_code": 200, "result": {"products": {"product": products}}}}}

    monkeypatch.setattr(api, "call_aliexpress_sync_api", fake_api)
    monkeypatch.setattr(messages, "translate_titles_to_hebrew", AsyncMock(side_effect=lambda titles: titles))
    translate = AsyncMock(return_value=(keywords, "test", {}))
    monkeypatch.setattr(messages, "translate_to_english_with_debug", translate)
    message = SimpleNamespace(text=text, chat=SimpleNamespace(id=7), reply_text=AsyncMock())
    context = SimpleNamespace(bot=SimpleNamespace(send_media_group=AsyncMock()))
    asyncio.run(messages.handle_message(SimpleNamespace(message=message), context))
    return message.reply_text.await_args.args[0], requests, translate


def test_every_page_and_sort_respects_the_budget(monkeypatch):
    _, requests, translate = search(monkeypatch, "אוזניות אלחוטיות עד 40 שקל")
    translate.assert_awaited_once_with("אוזניות אלחוטיות")
    assert sorted(r.get("max_sale_price", 0) for r in requests) == [0, 0, 0, 1001, 1001]
    session = next(iter(search_sessions._sessions.values()))
    for sort in search_sessions.SORT_LABELS:
        assert sorted(p["product_id"] for p in session.ordered(sort)) == list(range(1, 11))


def test_search_without_a_budget_is_unchanged(monkeypatch):
    text, requests, _ = search(monkeypatch, "אוזניות אלחוטיות")
    assert len(requests) == 3 and not any("max_sale_price" in r for r in requests)
    assert "₪" in text and "$" not in text


def test_nothing_in_budget_names_the_cheapest(monkeypatch):
    text, _, _ = search(monkeypatch, "אוזניות אלחוטיות עד 2 שקל")
    assert "עד 2₪" in text and "כ-4₪" in text


def test_hot_products_with_a_budget(monkeypatch):
    search(monkeypatch, "🔥 מוצרים חמים עד 20 שקל")
    session = next(iter(search_sessions._sessions.values()))
    assert sorted(p["product_id"] for p in session.products) == [1, 2, 3, 4, 5]


def test_only_a_budget_asks_for_the_product(monkeypatch):
    text, requests, _ = search(monkeypatch, "עד 100 שקל")
    assert "איזה מוצר" in text and not requests
