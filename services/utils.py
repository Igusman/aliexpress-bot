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


def rank_products(products: list[dict], min_rating: float | None = None) -> list[dict]:
    """Order annotated products (see annotate_product) best first.

    1. Relevance to the query, in buckets of 25 points, so a title that
       matches all search words beats one that matches half of them.
    2. Within a bucket, a value score combining sales volume (55%, log scale
       vs. the best seller in the list), rating (40%, pulled towards average
       when there are few sales) and discount (5%).
    Products rated below min_rating (default ALI_MIN_RATING or 85%) are
    dropped, as long as at least 5 products remain."""
    if min_rating is None:
        try:
            min_rating = float(os.getenv("ALI_MIN_RATING", "85"))
        except ValueError:
            min_rating = 85.0

    well_rated = [p for p in products if not p.get("__rate") or p["__rate"] >= min_rating]
    if len(well_rated) >= 5:
        products = well_rated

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

    return sorted(
        products,
        key=lambda x: (-(x.get("__relevance", 0.0) // 25), -x["__value_score"]),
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
