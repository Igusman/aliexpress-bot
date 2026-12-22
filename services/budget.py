"""Finds a budget inside a search: "אוזניות עד 100 שקל" -> "אוזניות" + up to 100 ILS."""
import re
from dataclasses import dataclass

from services.currency import ils_rate, target_currency
from services.utils import parse_price

_NUMBER_WORDS = {
    "עשרה": 10, "עשרים": 20, "שלושים": 30, "ארבעים": 40, "חמישים": 50, "שישים": 60, "שבעים": 70,
    "שמונים": 80, "תשעים": 90, "מאה": 100, "מאתיים": 200, "מאתים": 200, "שלוש מאות": 300,
    "ארבע מאות": 400, "חמש מאות": 500, "אלף": 1000, "אלפיים": 2000,
}
_NUMBER = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|" + "|".join(sorted(_NUMBER_WORDS, key=len, reverse=True))
_ILS = r"שקלים|שקל|ש[\"״”'׳]{1,2}ח|שח|₪|shekels?|nis|ils"
_USD = r"דולרים|דולר|\$|dollars?|usd"
_CURRENCY = rf"{_ILS}|{_USD}"


def _amount(name: str, needs_currency: bool = True) -> str:
    """A number with its currency on either side ("100 שקל", "₪100")."""
    after = rf"(?:{_NUMBER})\s*(?P<{name}_cur>{_CURRENCY})(?!\w)"
    before = rf"(?P<{name}_sign>[₪$])\s*(?:{_NUMBER})(?![\w.])"
    options = [after, before]
    if not needs_currency:
        options.append(rf"(?:{_NUMBER})(?![\w.])")
    return rf"(?P<{name}>{'|'.join(options)})"


_VERB = r"(?:ש?(?:יעלו|יעלה|תעלה|עולה|עולות|עולים|עלות|מחירו|מחירה)\s+)?"
_START = rf"(?<!\w){_VERB}(?:(?:ב?(?:מחיר|תקציב|עלות)|במחירים)(?:\s+של)?\s+)?"
_ABOUT = r"\s*(?:ל|מ|כ)?\s*[-–]?\s*"
_MAX = r"ב?(?:עד|ועד|מתחת|פחות|לא\s+יותר|לא\s+מעל|בסביבות|בערך|מקסימום|under|below|up\s+to|less\s+than|max)"
_MIN = r"(?:מעל|לפחות|יותר|החל|מינימום|over|above|more\s+than|at\s+least|min)"

# Tried in this order.
_LOW, _HIGH = _amount("low", False), _amount("high")
_RANGES = [
    rf"{_START}(?:בין|between|from|מ)\s*[-–]?\s*{_LOW}\s*(?:עד|ועד|ל|and|to|[-–])\s*[-–]?\s*{_HIGH}",
    # Without "from" only with a dash: the 15 of "אייפון 15 עד 3000 שקל" is the model.
    rf"{_START}{_LOW}\s*[-–]\s*{_HIGH}",
]
_UPPER = [
    rf"{_START}{_MAX}{_ABOUT}{_amount('high')}",
    # Without a currency only at the end: "כבל עד 100 וואט" is not a budget.
    rf"{_START}{_MAX}{_ABOUT}(?P<high>{_NUMBER})\s*$",
    rf"(?<!\w)ב?תקציב(?:\s+של)?{_ABOUT}(?P<high>{_NUMBER})\s*$",
]
_LOWER = [rf"{_START}{_MIN}{_ABOUT}{_amount('low')}"]
# "אוזניות ב-100 שקל", "אוזניות 100 שקל"
_PLAIN = [rf"{_START}ב?\s*[-–]?\s*{_amount('high')}"]
# Words that only make sense next to the price.
_END = r"(?:\s+(?:בלבד|מקסימום|כולל\s+משלוח)(?!\w))*"
_PATTERNS = [re.compile(p + _END, re.IGNORECASE) for p in _RANGES + _UPPER + _LOWER + _PLAIN]

# "לילדים עד 10" is an age: a bare number this small is not taken as a budget.
MIN_BARE_AMOUNT = 20


@dataclass(frozen=True)
class Budget:
    """Limits as the user wrote them, in ILS or USD."""
    low: float | None
    high: float | None
    currency: str = "ILS"

    async def in_ils(self) -> "Budget":
        rate = await ils_rate(self.currency) or 1.0
        return Budget(self.low and self.low * rate, self.high and self.high * rate)

    def label(self) -> str:
        """Of a budget in ILS: "עד 100₪"."""
        if self.low and self.high:
            return f"בין {self.low:.0f}₪ ל-{self.high:.0f}₪"
        return f"עד {self.high:.0f}₪" if self.high else f"מעל {self.low:.0f}₪"

    def fits(self, product: dict) -> bool:
        """For a budget in ILS and a product whose price was converted."""
        price = price_in_ils(product)
        return price is not None and (self.low or 0) <= price <= (self.high or float("inf"))


def price_in_ils(product: dict) -> float | None:
    if product.get("target_sale_price_currency") != "ILS":
        return None
    return parse_price(product.get("target_sale_price")) or None


def _value(text: str) -> float:
    text = text.strip()
    for word in sorted(_NUMBER_WORDS, key=len, reverse=True):
        if word in text:
            return float(_NUMBER_WORDS[word])
    return float(re.search(r"\d[\d,]*(?:\.\d+)?", text).group().replace(",", ""))


def parse_budget(text: str) -> tuple[str, Budget | None]:
    """(the search without the budget, the budget or None)."""
    query = text.rstrip(" .,!?")
    for pattern in _PATTERNS:
        match = pattern.search(query)
        if not match:
            continue
        groups = match.groupdict()
        low = _value(groups["low"]) if groups.get("low") else None
        high = _value(groups["high"]) if groups.get("high") else None
        units = [value for name, value in groups.items() if name.endswith(("_cur", "_sign")) and value]
        if not (low or high) or (not units and high < MIN_BARE_AMOUNT):
            continue
        if low and high and low > high:
            low, high = high, low
        is_usd = any(re.fullmatch(_USD, unit, re.IGNORECASE) for unit in units)
        rest = f"{query[:match.start()]} {query[match.end():]}"
        rest = " ".join(rest.split()).strip(" ,.-–")
        return rest, Budget(low, high, "USD" if is_usd else "ILS")
    return text, None


async def api_price_limits(budget: Budget) -> dict:
    """The budget (in ILS) as product.query parameters: whole cents of the target
    currency. AliExpress compares them with its own base price, so the result
    still has to be checked with Budget.fits."""
    rate = await ils_rate(target_currency())
    if not rate:
        return {}
    limits = {}
    if budget.low:
        limits["min_sale_price"] = int(budget.low / rate * 100)
    if budget.high:
        limits["max_sale_price"] = int(budget.high / rate * 100) + 1
    return limits
