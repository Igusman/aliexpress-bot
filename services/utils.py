import math
import os
import re
from telegram.ext import ContextTypes
from telegram import Update

# Share of each signal in the value score (sums to 1). AliExpress discounts are
# often inflated, so the discount only breaks near-ties.
SALES_WEIGHT = 0.55
RATING_WEIGHT = 0.40
DISCOUNT_WEIGHT = 0.05

# A rating counts as this many average ratings plus the product's own sales, so
# 100% on 2 orders does not beat 97% on 5,000.
RATING_PRIOR = 90.0
RATING_PRIOR_ORDERS = 20


def parse_price(value) -> float:
    try:
        return float(re.sub(r"[^0-9.]", "", str(value)))
    except (TypeError, ValueError):
        return 0.0


def discount_percent(product: dict) -> float:
    """Discount in percent: the API's "discount" field ("35%"), or computed
    from target_original_price vs target_sale_price."""
    raw = product.get("discount")
    if raw not in (None, ""):
        pct = parse_price(raw)
        if 0 < pct < 100:
            return pct
    original = parse_price(product.get("target_original_price"))
    sale = parse_price(product.get("target_sale_price"))
    if original > 0 and 0 < sale < original:
        return round((1 - sale / original) * 100, 1)
    return 0.0


# (lowest relevance tier, fewest sales). The first pair that still leaves 5
# different products is used, so a product with a handful of orders shows up
# only when there is nothing better, even if its title matches perfectly.
SELECTION_LEVELS = ((3, 100), (3, 30), (2, 100), (2, 30), (3, 10), (2, 10), (2, 1), (0, 10), (0, 1))

# Added to the value score (0-1) of a full match, to break near-ties.
RELEVANCE_BONUS = 0.2


def relevance_tier(product: dict) -> int:
    """3: matches the query, 2: matches at least half of it, 0-1: barely."""
    return min(3, int(product.get("__relevance", 0.0) // 25))


def keep_best_sellers(products: list[dict]) -> list[dict]:
    """Only well-selling products, preferring good matches, as long as at
    least 5 different ones remain."""
    for min_tier, min_sales in SELECTION_LEVELS:
        kept = [
            p for p in products
            if relevance_tier(p) >= min_tier and p.get("__total_sales", 0) >= min_sales
        ]
        if len(pick_top_products(kept)) == 5:
            return kept
    return products


def drop_low_rated(products: list[dict], min_rating: float | None = None) -> list[dict]:
    """Without products rated below min_rating (default ALI_MIN_RATING or
    85%), as long as at least 5 remain. Unrated products are kept."""
    if min_rating is None:
        try:
            min_rating = float(os.getenv("ALI_MIN_RATING", "85"))
        except ValueError:
            min_rating = 85.0
    well_rated = [p for p in products if not p.get("__rate") or p["__rate"] >= min_rating]
    return well_rated if len(well_rated) >= 5 else products


def rank_products(products: list[dict], min_rating: float | None = None) -> list[dict]:
    """Order annotated products (see annotate_product) best first.

    1. Products with few sales are dropped when enough better sellers match
       the query (see keep_best_sellers).
    2. Relevance tier, so a title that matches the query beats one that
       matches half of it.
    3. Within a tier, a value score combining sales volume (55%, log scale
       vs. the best seller in the list), rating (40%, pulled towards average
       when there are few sales) and discount (5%).
    Products with a low rating are dropped first (see drop_low_rated)."""
    products = drop_low_rated(products, min_rating)
    products = keep_best_sellers(products)
    add_value_scores(products)
    return sorted(
        products,
        key=lambda x: (
            -relevance_tier(x),
            -(x["__value_score"] + RELEVANCE_BONUS * x.get("__relevance", 0.0) / 100),
        ),
    )


def shortlist(products: list[dict], limit: int) -> list[dict]:
    """Different products worth a closer look: popular, or a good word match."""
    add_value_scores(products)
    ranked = sorted(products, key=lambda x: -(x["__value_score"] + x.get("__relevance", 0.0) / 100))
    return pick_top_products(ranked, limit)


def add_value_scores(products: list[dict]) -> None:
    """Set __discount and __value_score (0-1: sales, rating and discount)."""
    max_sales = max((p.get("__total_sales", 0) for p in products), default=0)
    for p in products:
        rate = p.get("__rate") or 0.0
        sales = p.get("__total_sales", 0)
        if rate:
            rate = (rate * sales + RATING_PRIOR * RATING_PRIOR_ORDERS) / (sales + RATING_PRIOR_ORDERS)
        rate_n = min(1.0, max(0.0, (rate - 80) / 20)) if rate else 0.3  # unknown rating: below average
        sales_n = math.log1p(sales) / math.log1p(max_sales) if max_sales > 0 else 0.0
        p["__discount"] = discount_percent(p)
        disc_n = min(p["__discount"], 80.0) / 80.0
        p["__value_score"] = round(
            RATING_WEIGHT * rate_n + SALES_WEIGHT * sales_n + DISCOUNT_WEIGHT * disc_n, 4
        )


def pick_top_products(ranked: list[dict], limit: int = 5) -> list[dict]:
    """The first `limit` products, skipping repeats of the same item: many
    sellers list one product with the same title or the same photo."""
    top: list[dict] = []
    seen: set[str] = set()
    for p in ranked:
        keys = {
            f"{name}:{value}" for name, value in (
                ("id", p.get("product_id")),
                ("title", " ".join(str(p.get("__title") or "").lower().split())),
                ("image", p.get("product_main_image_url")),
            ) if value
        }
        if keys & seen:
            continue
        seen |= keys
        top.append(p)
        if len(top) == limit:
            break
    return top


async def error_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    print(f"❌ שגיאה: {context.error}")
