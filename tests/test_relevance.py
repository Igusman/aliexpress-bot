import asyncio

import pytest

import services.aliexpress_api as api
import services.translation as translation
from services.hebrew_queries import translate_known_query
from services.relevance import match_search_words, search_relevance_score, tokenize
from services.utils import pick_top_products, rank_products


@pytest.mark.parametrize("query, title", [
    ("shoe", "Men Running Shoes Breathable"),
    ("watches", "Luxury Quartz Watch"),
    ("smartwatch", "Smart Watch Men Bluetooth Call"),
    ("smart watch", "Smartwatch 2026 AMOLED"),
    ("smart watch", "Smart Watch with Silicone Strap"),
    ("earphones", "Wireless Headphones Bluetooth 5.3"),
    ("a case for the iphone 15", "Magnetic Case For iPhone 15 Pro Max"),
    ("iphone 15", "Apple iPhone 15 128GB Unlocked"),
    ("power bank", "Power Bank 20000mAh Fast Charger"),
    ("women shoes", "Casual Shoes for Women"),
    ("wireless mouse for laptop", "Wireless Mouse 2.4G Silent"),
    ("robot vacuum", "Robot Vacuum Cleaner Mop 4000Pa"),
    ("earbuds", "Wireless Earbuds Charging Case Bluetooth 5.3"),
    ("t-shirt", "Cotton Tshirt Men"),
])
def test_matches(query, title):
    assert match_search_words(title, tokenize(query))


@pytest.mark.parametrize("query, title", [
    ("smart watch", "Smart Watch 22mm Silicone Strap"),
    ("smart watch", "Silicone Strap for Xiaomi Smart Watch"),
    ("iphone 15", "Shockproof Case For iPhone 15 Pro"),
    ("iphone 15", "Apple iPhone 14 128GB"),
    ("electric scooter", "Electric Scooter Tire Inner Tube"),
    ("men shoes", "Women Casual Shoes Summer"),
    ("shoes", "Stackable Shoe Rack Organizer"),
    ("wireless gaming mouse", "Desk Lamp"),
    ("gaming mouse", "Gaming Keyboard RGB"),
])
def test_rejects(query, title):
    assert not match_search_words(title, tokenize(query))


def test_keyword_stuffing_does_not_raise_score():
    words = tokenize("shoes")
    assert search_relevance_score("Shoes Sneakers Running Walking Shoes", words) == 100
    assert search_relevance_score("Leather Shoes", words) == 100


def _p(pid, title="", rate=95.0, sales=100, image=None):
    return {"product_id": pid, "__title": title or f"item {pid}", "__relevance": 100.0,
            "__rate": rate, "__total_sales": sales, "product_main_image_url": image}


def test_rating_with_few_sales_is_not_trusted():
    ranked = rank_products([_p(1, rate=100, sales=2), _p(2, rate=97, sales=5000)], min_rating=0)
    assert [p["product_id"] for p in ranked] == [2, 1]


def test_pick_top_products_skips_repeats():
    ranked = [_p(1, "Mouse X"), _p(2, "mouse  x"), _p(3, image="a.jpg"), _p(4, image="a.jpg"), _p(5)]
    assert [p["product_id"] for p in pick_top_products(ranked)] == [1, 3, 5]


def _response(*products):
    return {"r": {"resp_result": {"resp_code": 200, "result": {"products": {"product": list(products)}}}}}


def test_hybrid_merges_all_searches(monkeypatch):
    monkeypatch.delenv("ALI_SEARCH_MODE", raising=False)

    async def fake(method, params):
        if method.endswith("smartmatch"):
            return {"error": "timeout"}
        if params.get("sort") == "LAST_VOLUME_DESC":
            return _response({"product_id": 1, "evaluate_rate": "96%"}, {"product_id": 2})
        return _response({"product_id": 1, "evaluate_rate": None})

    monkeypatch.setattr(api, "call_aliexpress_sync_api", fake)
    data, _ = asyncio.run(api.search_products_with_fallback("mouse"))
    products = api.find_products_in_response(data)
    assert products == [{"product_id": 1, "evaluate_rate": "96%"}, {"product_id": 2}]


def test_hybrid_reports_error_when_everything_fails(monkeypatch):
    monkeypatch.delenv("ALI_SEARCH_MODE", raising=False)

    async def fake(method, params):
        return {"error": "timeout"}

    monkeypatch.setattr(api, "call_aliexpress_sync_api", fake)
    data, _ = asyncio.run(api.search_products_with_fallback("mouse"))
    assert api.get_api_error(data) == "timeout"


def test_glossary_query_needs_no_translation_service(monkeypatch):
    def fail(*args):
        raise AssertionError("should not be called")

    monkeypatch.setattr(translation, "_translate_with_provider", fail)
    text, provider, _ = asyncio.run(translation.translate_to_english_with_debug("סוללת  גיבוי"))
    assert (text, provider) == ("power bank", "dictionary")


@pytest.mark.parametrize("query, expected", [
    ("נעלי גברים", "men shoes"),
    ("נעלי ספורט לגברים", "men sneakers"),
    ("אוזניות אלחוטיות", "wireless headphones"),
    ("כיסוי לאייפון 15", "iphone 15 case"),
    ("כיסוי ל iphone 15 pro", "iphone 15 pro case"),
    ("רצועה לשעון חכם", "smart watch strap"),
    ("בקבוק מים לילדים", "kids water bottle"),
    ("משהו לא מוכר", None),
])
def test_known_hebrew_queries(query, expected):
    assert translate_known_query(query) == expected


def test_escaped_translation_is_cleaned(monkeypatch):
    translation._cache.clear()
    monkeypatch.setattr(translation, "_translate_with_provider", lambda *args: "Men\\'\\s Clogs")
    text, _, _ = asyncio.run(translation.translate_to_english_with_debug("קבקבי גברים"))
    assert text == "Men's Clogs"


def test_low_sellers_dropped_when_enough_better_ones():
    low = [_p(i, rate=100, sales=2) for i in range(5)]
    sellers = [{**_p(10 + i, rate=92, sales=300), "__relevance": 80.0} for i in range(5)]
    top = pick_top_products(rank_products(low + sellers))
    assert {p["product_id"] for p in top} == {10, 11, 12, 13, 14}


def test_perfect_title_without_sales_loses_to_popular_partial_match():
    exact = [_p(i, rate=100, sales=2) for i in range(5)]
    popular = [{**_p(10 + i, rate=95, sales=2000), "__relevance": 66.0} for i in range(5)]
    top = pick_top_products(rank_products(exact + popular))
    assert {p["product_id"] for p in top} == {10, 11, 12, 13, 14}


def test_low_sellers_kept_when_nothing_better():
    top = pick_top_products(rank_products([_p(1, sales=2), _p(2, sales=500)]))
    assert [p["product_id"] for p in top] == [2, 1]


def test_golf_trainer_is_not_a_sneaker():
    words = tokenize("men sneakers")
    assert not match_search_words("PVC Golf Swing Trainer Aid Portable Men Women", words)
    assert match_search_words("Men Shoes Sneakers Male Casual Running Shoes", words)
