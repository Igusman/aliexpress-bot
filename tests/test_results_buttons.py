import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from telegram import Chat, Message

from handlers import messages, results
from services import search_sessions
from services.search_sessions import order_by_best, parse_callback, results_keyboard, save_session
from services.utils import pick_top_products, rank_products

CHAT_ID = 7


def product(n, price=10.0, sales=100, rate=95.0, relevance=100.0):
    return {
        "product_id": n, "__title": f"Item {n}", "product_title": f"Item {n}",
        "target_sale_price": str(price), "promotion_link": f"https://s.click.aliexpress.com/e/{n}",
        "evaluate_rate": f"{rate}%", "lastest_volume": sales,
        "__total_sales": sales, "__trade_count": sales, "__rate": rate, "__relevance": relevance,
    }


def ids(products):
    return [p["product_id"] for p in products]


def labels(keyboard):
    return [button.text for row in keyboard.inline_keyboard for button in row]


def data_of(keyboard, text):
    return next(b.callback_data for row in keyboard.inline_keyboard for b in row if text in b.text)


@pytest.fixture(autouse=True)
def clean_sessions(monkeypatch):
    search_sessions._sessions.clear()
    monkeypatch.setattr(messages, "translate_titles_to_hebrew", AsyncMock(side_effect=lambda titles: titles))


# ordering

def test_first_page_is_the_regular_ranking_and_nothing_is_lost():
    products = [product(n, sales=n * 40 if n > 6 else n) for n in range(1, 13)]
    ordered = order_by_best(products)
    assert ids(ordered[:5]) == ids(pick_top_products(rank_products(products)))
    assert sorted(ids(ordered)) == list(range(1, 13))


def test_repeats_and_low_ratings_are_not_on_later_pages():
    products = [product(n) for n in range(1, 9)]
    repeat = {**product(20, sales=1), "__title": "Item 1"}
    ordered = order_by_best(products + [repeat, product(21, rate=60.0)])
    assert sorted(ids(ordered)) == list(range(1, 9))


def test_sorting():
    products = [product(n, price=n, sales=1000 - n, rate=90 + n) for n in range(1, 7)]
    no_price = {**product(8), "target_sale_price": None}
    unsold = product(9, price=0.5, sales=1, rate=100.0)
    session = search_sessions.SearchSession("q", CHAT_ID, products + [no_price, unsold])
    assert ids(session.ordered("cheap")) == [1, 2, 3, 4, 5, 6, 8]
    assert ids(session.ordered("sales")) == [1, 2, 3, 4, 5, 6, 8]
    assert ids(session.ordered("rating"))[:3] == [6, 5, 8]


def test_products_with_few_sales_are_sorted_when_there_is_nothing_better():
    session = search_sessions.SearchSession("q", CHAT_ID, [product(n, price=9 - n, sales=1) for n in range(6)])
    assert ids(session.ordered("cheap")) == [5, 4, 3, 2, 1, 0]


# keyboard

def make_session(count):
    token = save_session("אוזניות <בלוטות'>", CHAT_ID, [product(n, price=20 - n) for n in range(count)])
    return token, search_sessions._sessions[token]


@pytest.mark.parametrize("count, offset, more", [
    (12, 0, "הצג עוד 5"), (12, 5, "הצג עוד 2"), (11, 5, "הצג עוד אחד"), (12, 10, None), (10, 5, None),
])
def test_show_more_label(count, offset, more):
    token, session = make_session(count)
    found = [text for text in labels(results_keyboard(token, session, "best", offset)) if "הצג עוד" in text]
    assert (found[0].endswith(more) if more else not found)


def test_keyboard_offers_the_other_sorts_and_fits_telegram_limits():
    token, session = make_session(12)
    keyboard = results_keyboard(token, session, "cheap", 0)
    assert "💰 הכי זול" not in labels(keyboard)
    assert len(labels(keyboard)) == 4
    assert all(len(b.callback_data.encode()) <= 64 for row in keyboard.inline_keyboard for b in row)


def test_no_buttons_when_everything_is_shown():
    assert results_keyboard(*make_session(5), "best", 0) is None


@pytest.mark.parametrize("data", ["", "res:x", "res:x:nope:0", "res:x:best:-5", "other:x:best:0"])
def test_parse_callback_rejects_bad_data(data):
    assert parse_callback(data) is None


def test_old_searches_are_forgotten(monkeypatch):
    monkeypatch.setattr(search_sessions, "MAX_SESSIONS", 2)
    tokens = [make_session(1)[0] for _ in range(3)]
    assert list(search_sessions._sessions) == tokens[1:]


# sending

def test_a_single_product_is_sent_as_a_photo_not_an_album():
    bot = SimpleNamespace(send_media_group=AsyncMock(), send_photo=AsyncMock())
    message = SimpleNamespace(chat=SimpleNamespace(id=CHAT_ID), reply_text=AsyncMock())
    item = {**product(1), "product_main_image_url": "https://ae01.alicdn.com/kf/1.jpg"}
    asyncio.run(messages.send_products(message, SimpleNamespace(bot=bot), [item], messages.StageTimer()))
    bot.send_photo.assert_awaited_once()
    bot.send_media_group.assert_not_awaited()


# pressing a button

def press(data, reply=None, chat_id=CHAT_ID):
    bot = SimpleNamespace(send_media_group=AsyncMock())
    reply = reply or AsyncMock()

    class FakeMessage(Message):
        __slots__ = ()
        reply_text = reply

    message = FakeMessage(1, datetime.now(timezone.utc), Chat(chat_id, "private"))
    query = SimpleNamespace(data=data, message=message, answer=AsyncMock(), edit_message_reply_markup=AsyncMock())
    return SimpleNamespace(callback_query=query), SimpleNamespace(bot=bot), query, reply


def test_show_more_sends_the_next_page_and_moves_the_buttons():
    token, session = make_session(12)
    data = data_of(results_keyboard(token, session, "best", 0), "הצג עוד")
    update, context, query, reply = press(data)
    asyncio.run(results.handle_results_button(update, context))
    text = reply.await_args.args[0]
    for p in session.products[5:10]:
        assert p["__title"] in text and p["promotion_link"] in text
    assert "תוצאות 6-10" in text and "&lt;בלוטות" in text
    assert "הצג עוד 2" in labels(reply.await_args.kwargs["reply_markup"])[0]
    query.edit_message_reply_markup.assert_awaited_once_with(reply_markup=None)


def test_sort_then_more_keeps_the_sort():
    token, session = make_session(12)
    update, context, _, reply = press(data_of(results_keyboard(token, session, "best", 5), "הכי זול"))
    asyncio.run(results.handle_results_button(update, context))
    assert "Item 11\n" in reply.await_args.args[0]
    assert data_of(reply.await_args.kwargs["reply_markup"], "הצג עוד") == f"res:{token}:cheap:5"


def test_double_tap_sends_once():
    token, _ = make_session(12)

    async def slow_reply(*args, **kwargs):
        await asyncio.sleep(0.01)

    reply = AsyncMock(side_effect=slow_reply)
    update, context, _, _ = press(f"res:{token}:best:5", reply)

    async def tap_twice():
        await asyncio.gather(*(results.handle_results_button(update, context) for _ in range(2)))

    asyncio.run(tap_twice())
    assert reply.await_count == 1


@pytest.mark.parametrize("chat_id, token", [(CHAT_ID, "gone"), (99, None)])
def test_unknown_search_asks_to_search_again(chat_id, token):
    token = token or make_session(12)[0]
    update, context, query, reply = press(f"res:{token}:best:5", chat_id=chat_id)
    asyncio.run(results.handle_results_button(update, context))
    reply.assert_not_awaited()
    assert query.answer.await_args.kwargs["show_alert"] is True


def test_search_shows_the_buttons_without_another_search(monkeypatch):
    raw = [{k: v for k, v in product(n).items() if not k.startswith("__")} for n in range(12)]
    for p in raw:
        p["product_title"] = f"Wireless Headphones {p['product_id']}"
    response = {"r": {"resp_result": {"resp_code": 200, "result": {"products": {"product": raw}}}}}
    search = AsyncMock(return_value=(response, "test"))
    judge = AsyncMock(return_value={n: 100.0 for n in range(12)})
    monkeypatch.setattr(messages, "search_products_with_fallback", search)
    monkeypatch.setattr(messages, "judge_titles", judge)
    message = SimpleNamespace(text="wireless headphones", chat=SimpleNamespace(id=CHAT_ID), reply_text=AsyncMock())
    context = SimpleNamespace(bot=SimpleNamespace(send_media_group=AsyncMock()))
    asyncio.run(messages.handle_message(SimpleNamespace(message=message), context))

    keyboard = message.reply_text.await_args.kwargs["reply_markup"]
    update, context, _, reply = press(data_of(keyboard, "הצג עוד"))
    asyncio.run(results.handle_results_button(update, context))
    assert "תוצאות 6-10" in reply.await_args.args[0]
    assert search.await_count == judge.await_count == 1
