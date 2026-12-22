"""Keeps the products of recent searches, so that "show more" and the sort
buttons can answer without searching AliExpress or asking Gemini again.

Searches live in memory only: after a restart the old buttons stop working and
the user is asked to search again.
"""
import secrets
from collections import OrderedDict
from dataclasses import dataclass, field

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from services.utils import drop_low_rated, parse_price, pick_top_products, rank_products

PAGE_SIZE = 5
MAX_SESSIONS = 300

# Sorting by price or rating brings up products nobody bought (100% on one
# order), so those are left out while enough others remain.
MIN_SALES_FOR_SORT = 10

CALLBACK_PREFIX = "res"

# sort key -> button label. "best" is the bot's own ranking.
SORT_LABELS = {
    "best": "🎯 הכי מתאים",
    "cheap": "💰 הכי זול",
    "sales": "🛍️ הכי נמכר",
    "rating": "⭐ דירוג הכי גבוה",
}


def order_by_best(products: list[dict]) -> list[dict]:
    """Every different product, best first. rank_products drops weak sellers
    while enough good ones remain, so the rest is ranked again for each page."""
    remaining = drop_low_rated(products)
    ordered: list[dict] = []
    while remaining:
        page = pick_top_products(rank_products(remaining), PAGE_SIZE)
        ordered += page
        shown = {id(p) for p in page}
        remaining = [p for p in remaining if id(p) not in shown]
    return pick_top_products(ordered, len(ordered))


def _sort_key(sort: str):
    if sort == "cheap":
        # No price: last.
        return lambda p: (parse_price(p.get("target_sale_price")) or float("inf"), -p["__total_sales"])
    if sort == "sales":
        return lambda p: (-p["__total_sales"], -p["__rate"])
    return lambda p: (-p["__rate"], -p["__total_sales"])


@dataclass
class SearchSession:
    query: str
    chat_id: int
    products: list[dict]  # best first, without repeats
    # Button presses being answered right now, so a double tap sends once.
    in_progress: set[str] = field(default_factory=set)

    def ordered(self, sort: str) -> list[dict]:
        if sort == "best":
            return self.products
        sellers = [p for p in self.products if p["__total_sales"] >= MIN_SALES_FOR_SORT]
        pool = sellers if len(sellers) >= PAGE_SIZE else self.products
        return sorted(pool, key=_sort_key(sort))


_sessions: OrderedDict[str, SearchSession] = OrderedDict()


def save_session(query: str, chat_id: int, products: list[dict]) -> str:
    token = secrets.token_urlsafe(6)
    _sessions[token] = SearchSession(query, chat_id, products)
    while len(_sessions) > MAX_SESSIONS:
        _sessions.popitem(last=False)
    return token


def get_session(token: str, chat_id: int) -> SearchSession | None:
    session = _sessions.get(token)
    if session is None or session.chat_id != chat_id:
        return None
    _sessions.move_to_end(token)
    return session


def parse_callback(data: str) -> tuple[str, str, int] | None:
    """(session token, sort, offset of the first product to show)."""
    parts = (data or "").split(":")
    if len(parts) != 4 or parts[0] != CALLBACK_PREFIX or parts[2] not in SORT_LABELS or not parts[3].isdecimal():
        return None
    return parts[1], parts[2], int(parts[3])


def results_keyboard(token: str, session: SearchSession, sort: str, offset: int) -> InlineKeyboardMarkup | None:
    """The buttons under the page that starts at `offset`. None when all the
    products fit on one page, so there is nothing more to show or to sort."""
    if len(session.products) <= PAGE_SIZE:
        return None

    def button(label: str, to_sort: str, to_offset: int) -> InlineKeyboardButton:
        return InlineKeyboardButton(label, callback_data=f"{CALLBACK_PREFIX}:{token}:{to_sort}:{to_offset}")

    rows = []
    left = len(session.ordered(sort)) - offset - PAGE_SIZE
    if left > 0:
        label = "➕ הצג עוד אחד" if left == 1 else f"➕ הצג עוד {min(left, PAGE_SIZE)}"
        rows.append([button(label, sort, offset + PAGE_SIZE)])
    sorts = [button(label, key, 0) for key, label in SORT_LABELS.items() if key != sort]
    rows += [sorts[:2], sorts[2:]]
    return InlineKeyboardMarkup(rows)
