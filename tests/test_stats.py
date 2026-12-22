import asyncio
import sqlite3
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from handlers import messages
from handlers.stats import count_user, stats_command
from services import stats

OWNER = 111


def run(coroutine):
    return asyncio.run(coroutine)


def section(report, title):
    """The lines under a heading, up to the next blank line."""
    lines = report.split("\n")
    start = next(i for i, line in enumerate(lines) if title in line) + 1
    end = lines.index("", start) if "" in lines[start:] else len(lines)
    return lines[start:end]


def ask_stats(user_id, chat_type="private"):
    reply = AsyncMock()
    update = SimpleNamespace(
        effective_user=SimpleNamespace(id=user_id),
        effective_chat=SimpleNamespace(type=chat_type),
        message=SimpleNamespace(reply_text=reply),
    )
    run(stats_command(update, None))
    return reply


# the report

def test_report_counts_users_and_ranks_searches(monkeypatch):
    now = 1_800_000_000
    clock = SimpleNamespace(time=lambda: now)
    monkeypatch.setattr(stats, "time", clock)
    clock.time = lambda: now - 40 * stats.DAY
    run(stats.record_user(1))
    run(stats.record_user(2))
    run(stats.record_search("ישן", stats.NOTHING))
    clock.time = lambda: now
    run(stats.record_user(2))
    run(stats.record_user(3))
    for query, outcome in [("שעון", stats.FOUND), ("שעון", stats.FOUND), ("גמל", stats.NOTHING),
                           ("אוהל", stats.CLOSE), ("כיסא", stats.ERROR)]:
        run(stats.record_search(query, outcome))

    report = stats.build_report()
    assert "👥 משתמשים: 3" in report
    assert "חדשים ב-7 הימים האחרונים: 1" in report
    assert "פעילים ב-7 הימים האחרונים: 2" in report
    assert "🔍 חיפושים: 6" in report
    assert "ב-7 הימים האחרונים: 5" in report
    assert "נכשלו בגלל תקלה ב-30 הימים האחרונים: 1" in report
    assert section(report, "הכי מחופשים")[0] == "1. שעון (2)"
    assert "ישן" not in report
    assert section(report, "לא נמצא כלום") == ["1. גמל (1)"]
    assert section(report, "תוצאות קרובות") == ["1. אוהל (1)"]


def test_empty_report():
    assert "👥 משתמשים: 0" in stats.build_report()


def test_searches_are_not_linked_to_users(stats_file):
    run(stats.record_search("שעון", stats.FOUND))
    columns = [row[1] for row in sqlite3.connect(stats_file).execute("PRAGMA table_info(searches)")]
    assert columns == ["query", "outcome", "searched_at"]


def test_longest_report_fits_one_telegram_message():
    for outcome in (stats.FOUND, stats.NOTHING, stats.CLOSE):
        for n in range(stats.TOP_LIMIT):
            run(stats.record_search(f"{outcome}{n}" + "א" * 500, outcome))
    assert len(stats.build_report()) <= 4096


# where the file is kept

def test_file_is_kept_on_the_railway_volume(monkeypatch):
    monkeypatch.delenv("STATS_DB_PATH")
    monkeypatch.setenv("RAILWAY_PROJECT_ID", "p")
    monkeypatch.delenv("RAILWAY_VOLUME_MOUNT_PATH", raising=False)
    assert stats.is_lost_on_redeploy()
    monkeypatch.setenv("RAILWAY_VOLUME_MOUNT_PATH", "/data")
    assert stats.db_path() == Path("/data/stats.db")
    assert not stats.is_lost_on_redeploy()


def test_a_storage_failure_does_not_raise(monkeypatch, capsys):
    monkeypatch.setenv("STATS_DB_PATH", "/no/such/folder/stats.db")
    run(stats.record_search("שעון", stats.FOUND))
    assert "STATS_ERROR" in capsys.readouterr().out


# who may see it

def test_only_the_owner_gets_the_report(monkeypatch):
    monkeypatch.setenv("OWNER_TELEGRAM_ID", str(OWNER))
    assert "סטטיסטיקות הבוט" in ask_stats(OWNER).await_args.args[0]
    ask_stats(222).assert_not_awaited()
    ask_stats(OWNER, chat_type="group").assert_not_awaited()


def test_without_an_owner_nobody_gets_the_report(monkeypatch):
    monkeypatch.delenv("OWNER_TELEGRAM_ID", raising=False)
    text = ask_stats(222).await_args.args[0]
    assert "222" in text and "משתמשים:" not in text


# counting

def test_users_are_counted_once_and_bots_are_not():
    for user in [SimpleNamespace(id=5, is_bot=False)] * 2 + [SimpleNamespace(id=6, is_bot=True), None]:
        run(count_user(SimpleNamespace(effective_user=user), None))
    assert "👥 משתמשים: 1" in stats.build_report()


def response(titles):
    items = [{"product_id": n, "product_title": t, "target_sale_price": "9", "evaluate_rate": "95%",
              "lastest_volume": 100, "promotion_link": f"https://s.click.aliexpress.com/e/{n}"}
             for n, t in enumerate(titles)]
    return {"r": {"resp_result": {"resp_code": 200, "result": {"products": {"product": items}}}}}


@pytest.mark.parametrize("answer, outcome", [
    (response(["Camping Tent"]), stats.FOUND),
    (response(["Ceramic Mug"]), stats.NOTHING),
    (response([]), stats.NOTHING),
    ({"error_response": {"code": "x", "msg": "bad key"}}, stats.ERROR),
])
def test_each_search_is_recorded_with_its_outcome(monkeypatch, stats_file, answer, outcome):
    monkeypatch.setattr(messages, "search_products_with_fallback", AsyncMock(return_value=(answer, "test")))
    monkeypatch.setattr(messages, "judge_titles", AsyncMock(return_value=None))
    monkeypatch.setattr(messages, "enrich_products_with_details", AsyncMock(side_effect=lambda products: products))
    monkeypatch.setattr(messages, "translate_titles_to_hebrew", AsyncMock(side_effect=lambda titles: titles))
    message = SimpleNamespace(text=" Camping  TENT ", chat=SimpleNamespace(id=1), reply_text=AsyncMock())
    run(messages.handle_message(SimpleNamespace(message=message), SimpleNamespace(bot=AsyncMock())))
    rows = sqlite3.connect(stats_file).execute("SELECT query, outcome FROM searches").fetchall()
    assert rows == [("camping tent", outcome)]


def test_a_crashed_search_is_recorded_as_an_error(monkeypatch, stats_file):
    monkeypatch.setattr(messages, "search_products_with_fallback", AsyncMock(side_effect=RuntimeError("boom")))
    message = SimpleNamespace(text="tent", chat=SimpleNamespace(id=1), reply_text=AsyncMock())
    with pytest.raises(RuntimeError):
        run(messages.handle_message(SimpleNamespace(message=message), SimpleNamespace(bot=AsyncMock())))
    assert sqlite3.connect(stats_file).execute("SELECT outcome FROM searches").fetchall() == [(stats.ERROR,)]


@pytest.mark.parametrize("text, rows", [
    ("tent עד 100 שקל", [("tent", stats.FOUND)]),
    ("tent עד 5 שקל", [("tent עד 5 שקל", stats.NOTHING)]),
    ("עד 100 שקל", []),
])
def test_budget_searches(monkeypatch, stats_file, text, rows):
    run(stats.record_user(1))  # creates the file
    monkeypatch.setattr(messages, "search_products_with_fallback",
                        AsyncMock(return_value=(response(["Camping Tent"]), "test")))
    monkeypatch.setattr(messages, "judge_titles", AsyncMock(return_value=None))
    monkeypatch.setattr(messages, "enrich_products_with_details", AsyncMock(side_effect=lambda products: products))
    monkeypatch.setattr(messages, "translate_titles_to_hebrew", AsyncMock(side_effect=lambda titles: titles))
    monkeypatch.setattr(messages, "translate_to_english_with_debug", AsyncMock(return_value=("tent", "test", {})))
    message = SimpleNamespace(text=text, chat=SimpleNamespace(id=1), reply_text=AsyncMock())
    run(messages.handle_message(SimpleNamespace(message=message), SimpleNamespace(bot=AsyncMock())))
    assert sqlite3.connect(stats_file).execute("SELECT query, outcome FROM searches").fetchall() == rows
