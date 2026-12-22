"""Usage statistics for the bot's owner, kept in a small SQLite file.

Users and searches are stored separately on purpose: the file shows how many
people use the bot and what is searched, but not who searched for what.

Statistics must never break a search, so every write failure is only logged.
"""
import asyncio
import os
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

DB_FILE = "stats.db"
DAY = 24 * 60 * 60
MAX_QUERY_LENGTH = 100
TOP_LIMIT = 10
TOP_DAYS = 30

# How a search ended.
FOUND = "found"
CLOSE = "close"  # nothing exact, the closest products were shown
NOTHING = "nothing"
ERROR = "error"  # translation or AliExpress failed, so it says nothing about the query

_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    first_seen INTEGER NOT NULL,
    last_seen INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS searches (
    query TEXT NOT NULL,
    outcome TEXT NOT NULL,
    searched_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS searches_by_time ON searches (searched_at);
"""


def db_path() -> Path:
    """STATS_DB_PATH, or the Railway volume when one is attached, or the working directory."""
    explicit = os.getenv("STATS_DB_PATH", "").strip()
    if explicit:
        return Path(explicit)
    return Path(os.getenv("RAILWAY_VOLUME_MOUNT_PATH", "").strip()) / DB_FILE


def is_lost_on_redeploy() -> bool:
    """On Railway only an attached volume survives a new deployment."""
    on_railway = bool(os.getenv("RAILWAY_PROJECT_ID"))
    return on_railway and not (os.getenv("STATS_DB_PATH") or os.getenv("RAILWAY_VOLUME_MOUNT_PATH"))


def _connect() -> sqlite3.Connection:
    connection = sqlite3.connect(db_path(), timeout=5)
    connection.executescript(_SCHEMA)
    return connection


def _write(sql: str, values: tuple) -> None:
    try:
        with closing(_connect()) as connection, connection:
            connection.execute(sql, values)
    except (sqlite3.Error, OSError) as e:
        print(f"STATS_ERROR: {e}")


async def record_user(user_id: int) -> None:
    now = int(time.time())
    await asyncio.to_thread(
        _write,
        "INSERT INTO users VALUES (?, ?, ?) ON CONFLICT (user_id) DO UPDATE SET last_seen = excluded.last_seen",
        (user_id, now, now),
    )


async def record_search(query: str, outcome: str) -> None:
    await asyncio.to_thread(
        _write,
        "INSERT INTO searches VALUES (?, ?, ?)",
        (query[:MAX_QUERY_LENGTH], outcome, int(time.time())),
    )


def _top_queries(connection: sqlite3.Connection, since: int, outcomes: tuple[str, ...]) -> list[tuple[str, int]]:
    marks = ", ".join("?" * len(outcomes))
    return connection.execute(
        f"SELECT query, COUNT(*) AS times FROM searches WHERE searched_at >= ? AND outcome IN ({marks}) "
        "GROUP BY query ORDER BY times DESC, MAX(searched_at) DESC LIMIT ?",
        (since, *outcomes, TOP_LIMIT),
    ).fetchall()


def collect_stats() -> dict:
    """The numbers behind both the /stats command and the HTTP endpoint."""
    now = int(time.time())
    week, month = now - 7 * DAY, now - TOP_DAYS * DAY
    with closing(_connect()) as connection:
        users, new_users, active_users = connection.execute(
            "SELECT COUNT(*), COALESCE(SUM(first_seen >= ?), 0), COALESCE(SUM(last_seen >= ?), 0) FROM users",
            (week, week),
        ).fetchone()
        searches, week_searches = connection.execute(
            "SELECT COUNT(*), COALESCE(SUM(searched_at >= ?), 0) FROM searches", (week,),
        ).fetchone()
        errors = connection.execute(
            "SELECT COUNT(*) FROM searches WHERE outcome = ? AND searched_at >= ?", (ERROR, month),
        ).fetchone()[0]
        started = connection.execute(
            "SELECT MIN(t) FROM (SELECT MIN(first_seen) AS t FROM users UNION ALL SELECT MIN(searched_at) FROM searches)"
        ).fetchone()[0]

        def top(*outcomes: str) -> list[dict]:
            return [{"query": q, "count": n} for q, n in _top_queries(connection, month, outcomes)]

        return {
            "since": datetime.fromtimestamp(started, timezone.utc).isoformat() if started else None,
            "lost_on_redeploy": is_lost_on_redeploy(),
            "users": {"total": users, "new_7d": new_users, "active_7d": active_users},
            "searches": {"total": searches, "last_7d": week_searches, "errors_30d": errors},
            "top_searches_30d": top(FOUND, CLOSE, NOTHING, ERROR),
            "nothing_found_30d": top(NOTHING),
            "only_close_results_30d": top(CLOSE),
        }


def _numbered(rows: list[dict]) -> list[str]:
    return [f"{place}. {row['query']} ({row['count']})" for place, row in enumerate(rows, 1)] or ["אין עדיין"]


def build_report() -> str:
    data = collect_stats()
    users, searches = data["users"], data["searches"]
    lines = ["📊 סטטיסטיקות הבוט"]
    if data["since"]:
        lines.append(f"נספר מאז {datetime.fromisoformat(data['since']):%d.%m.%Y}")
    if data["lost_on_redeploy"]:
        lines.append("⚠️ לא מחובר Volume ב-Railway, ולכן הנתונים יימחקו בפריסה הבאה.")
    lines += [
        "",
        f"👥 משתמשים: {users['total']}",
        f"חדשים ב-7 הימים האחרונים: {users['new_7d']}",
        f"פעילים ב-7 הימים האחרונים: {users['active_7d']}",
        "",
        f"🔍 חיפושים: {searches['total']}",
        f"ב-7 הימים האחרונים: {searches['last_7d']}",
        f"נכשלו בגלל תקלה ב-{TOP_DAYS} הימים האחרונים: {searches['errors_30d']}",
        "",
        f"🏆 הכי מחופשים ({TOP_DAYS} יום):",
        *_numbered(data["top_searches_30d"]),
        "",
        f"❌ לא נמצא כלום ({TOP_DAYS} יום):",
        *_numbered(data["nothing_found_30d"]),
    ]
    if data["only_close_results_30d"]:
        lines += [
            "",
            f"🤏 הוצגו רק תוצאות קרובות ({TOP_DAYS} יום):",
            *_numbered(data["only_close_results_30d"]),
        ]
    return "\n".join(lines)
