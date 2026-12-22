"""Prices in shekels.

ILS is not on the documented list of AliExpress target currencies, so the API is
asked for dollars (ALI_TARGET_CURRENCY) and the prices are converted here.
Prices that already arrive in shekels are left as they are.
"""
import asyncio
import os
import time

import requests

from services.utils import parse_price

RATE_URL = "https://api.frankfurter.dev/v2/rate/{currency}/ils"  # central bank rates, no key
RATE_TIMEOUT_SECONDS = 3
RATE_MAX_AGE_SECONDS = 12 * 60 * 60
RETRY_AFTER_SECONDS = 10 * 60

# Used until the first successful request (rate of 2026-12-22).
FALLBACK_RATES = {"USD": 3.35}

_rates: dict[str, float] = {}
_next_fetch: dict[str, float] = {}


def target_currency() -> str:
    return os.getenv("ALI_TARGET_CURRENCY", "USD").strip().upper() or "USD"


def _fetch_rate(currency: str) -> float:
    response = requests.get(RATE_URL.format(currency=currency.lower()), timeout=RATE_TIMEOUT_SECONDS)
    response.raise_for_status()
    rate = float(response.json()["rate"])
    if rate <= 0:
        raise ValueError(f"bad rate: {rate}")
    return rate


async def ils_rate(currency: str) -> float | None:
    """Shekels per one unit of the currency. If the rate service fails, the last
    known rate is used; None if there is none."""
    currency = currency.upper()
    if currency == "ILS":
        return 1.0
    if time.monotonic() >= _next_fetch.get(currency, float("-inf")):
        # Set first, so that searches running at the same time don't all ask.
        _next_fetch[currency] = time.monotonic() + RETRY_AFTER_SECONDS
        try:
            _rates[currency] = await asyncio.to_thread(_fetch_rate, currency)
            _next_fetch[currency] = time.monotonic() + RATE_MAX_AGE_SECONDS
        except Exception as e:
            print(f"Exchange rate error ({currency}->ILS): {e}")
    return _rates.get(currency) or FALLBACK_RATES.get(currency)


async def convert_prices_to_ils(products: list[dict]) -> None:
    """Rewrite target_sale_price and target_original_price in shekels, in place.
    A currency without a known rate is left unconverted."""
    for p in products:
        sale_currency = p.get("target_sale_price_currency") or target_currency()
        for field in ("target_sale_price", "target_original_price"):
            price = parse_price(p.get(field))
            currency = str(p.get(f"{field}_currency") or sale_currency).strip().upper()
            rate = await ils_rate(currency) if price > 0 else None
            if rate is None:
                continue
            if currency != "ILS":
                p[field] = f"{price * rate:.2f}"
                p["__converted_price"] = True
            p[f"{field}_currency"] = "ILS"
