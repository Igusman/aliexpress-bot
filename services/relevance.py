"""How well a product title matches a search query (0-100).

AliExpress titles are keyword-stuffed, so counting shared words is not enough:
a "Silicone Strap for Smart Watch" contains every word of "smart watch". The
score starts from the share of query words found in the title and is lowered
when the title is an accessory for the searched product, is missing the
product word itself, or names a different model number.
"""
import re

# Words that say nothing about the product.
STOPWORDS = {
    "a", "an", "the", "for", "with", "and", "or", "of", "to", "in", "on", "by",
    "from", "my", "s", "new", "good", "best", "cheap", "quality", "high",
}

# The words before one of these name the product, the rest describe it.
_SEPARATORS = {"for", "with", "of", "to", "in", "on", "from", "compatible"}

_IRREGULAR = {
    "women": "woman", "men": "man", "children": "child", "knives": "knife",
    "shelves": "shelf", "mice": "mouse", "scarves": "scarf",
}

# Interchangeable words. A synonym counts, but less than the exact word.
_SYNONYM_GROUPS = [
    {"phone", "smartphone", "cellphone", "mobile"},
    {"headphone", "earphone", "earbud", "headset", "tws"},
    {"woman", "female", "lady"},
    {"man", "male"},
    {"kid", "child", "toddler"},
    {"shoe", "sneaker", "footwear"},
    {"pants", "trouser"},
    {"bag", "handbag"},
    {"backpack", "rucksack"},
    {"case", "cover"},
    {"strap", "band"},
    {"lamp", "light"},
    {"notebook", "laptop"},
    {"holder", "mount", "stand"},
]
_SYNONYMS = {word: group for group in _SYNONYM_GROUPS for word in group}
SYNONYM_CREDIT = 0.8

# Right after the product words, these make the title an accessory
# ("Smart Watch Strap", "Shoe Rack").
_ACCESSORY_NOUNS = {
    "accessory", "adhesive", "band", "bracket", "case", "cover", "film", "glue", "guard", "holder", "insole", "lace", "mount",
    "organizer", "part", "patch", "pouch", "protector", "rack", "repair",
    "replacement", "shoelace", "skin", "stand", "sticker", "strap", "stretcher", "tire", "tree", "tube",
}
# Before "for <product>", these do too ("Charger for iPhone").
_ACCESSORY_FOR_NOUNS = _ACCESSORY_NOUNS | {
    "adapter", "bag", "battery", "box", "brush", "cable", "charger", "cleaner", "converter",
    "cord", "dock", "filter", "glass", "hook", "kit", "lens", "remote",
    "screen", "tool",
}

# Never the product itself, so skipped when looking for the product word.
_DESCRIPTORS = {
    "size", "xl", "xxl", "pro", "max", "mini", "plus", "ultra", "woman", "man",
    "kid", "child", "girl", "boy", "lady", "baby", "black", "white", "red",
    "blue", "green", "pink", "gray", "grey", "brown", "yellow", "purple",
    "gold", "silver", "beige",
}

ACCESSORY_PENALTY = 60
MISSING_PRODUCT_PENALTY = 30
OTHER_MODEL_PENALTY = 40
OTHER_GENDER_PENALTY = 40


def tokenize(text: str) -> list[str]:
    return re.findall(r"\b\w+\b", (text or "").lower())


def stem(word: str) -> str:
    """Singular form, good enough for comparing product words."""
    if word in _IRREGULAR:
        return _IRREGULAR[word]
    if word == "pants" or len(word) <= 3 or not word.endswith("s") or word.endswith("ss"):
        return word
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith(("ches", "shes", "sses", "xes")):
        return word[:-2]
    return word[:-1]


def _is_number(word: str) -> bool:
    return word[0].isdigit()


def _content_words(keyword_words: list[str]) -> list[str]:
    words = [stem(w.lower()) for w in keyword_words]
    content = [w for w in words if w not in STOPWORDS]
    return list(dict.fromkeys(content or words))


def _product_word(keyword_words: list[str]) -> str | None:
    """The word naming the product: "mouse" in "wireless gaming mouse for laptop"."""
    head = []
    for word in keyword_words:
        if word in _SEPARATORS and head:
            break
        word = stem(word)
        if word not in STOPWORDS and word not in _DESCRIPTORS and not _is_number(word):
            head.append(word)
    return head[-1] if head else None


def _match_positions(title: list[str], query: list[str]) -> dict[str, tuple[float, int]]:
    """query word -> (credit, index of its first appearance in the title)."""
    found: dict[str, tuple[float, int]] = {}
    for word in query:
        if word in title:
            found[word] = (1.0, title.index(word))

    # "smartwatch" vs. "smart watch", in both directions.
    for first, second in zip(query, query[1:]):
        if first + second in title:
            index = title.index(first + second)
            found.setdefault(first, (1.0, index))
            found.setdefault(second, (1.0, index))
    joined_title = [a + b for a, b in zip(title, title[1:])]
    for word in query:
        if word not in found and word in joined_title:
            found[word] = (1.0, joined_title.index(word) + 1)

    for word in query:
        if word not in found:
            group = _SYNONYMS.get(word, ())
            index = next((i for i, t in enumerate(title) if t in group), None)
            if index is not None:
                found[word] = (SYNONYM_CREDIT, index)
    return found


def _is_accessory(title: list[str], query: list[str], product_index: int | None) -> bool:
    if any(word in _ACCESSORY_FOR_NOUNS for word in query):
        return False  # the accessory is what the user wants
    if product_index is None:
        return False
    if any(word in _ACCESSORY_FOR_NOUNS for word in title[:product_index]) \
            and any(word in ("for", "compatible") for word in title[:product_index]):
        return True
    following = title[product_index + 1:]
    following = [w for w in following if not _is_number(w)][:2]
    for word in following:
        if word in _SEPARATORS or word == "and":
            return False
        if word == "charging":
            return False  # "Earbuds Charging Case": the case comes with the product
        if word in _ACCESSORY_NOUNS:
            return True
    return False


def _names_other_model(title: list[str], query: list[str]) -> bool:
    """"iphone 15" vs. a title with "iPhone 14" and no 15."""
    for name, number in zip(query, query[1:]):
        if _is_number(name) or not number.isdigit() or number in title or name + number in title:
            continue
        if any(a == name and b.isdigit() for a, b in zip(title, title[1:])):
            return True
    return False


def _for_other_gender(title: list[str], query: list[str]) -> bool:
    """"men shoes" vs. a title that mentions only women (or the reverse)."""
    men, women = _SYNONYMS["man"], _SYNONYMS["woman"]
    for wanted, other in ((men, women), (women, men)):
        if wanted & set(query) and not other & set(query):
            return bool(other & set(title)) and not wanted & set(title)
    return False


def search_relevance_score(product_title: str, keyword_words: list[str]) -> float:
    query = _content_words(keyword_words)
    title = [stem(w) for w in tokenize(product_title)]
    if not query or not title:
        return 0.0

    found = _match_positions(title, query)
    if not found:
        return 0.0
    score = 100 * sum(credit for credit, _ in found.values()) / len(query)

    product = _product_word([w.lower() for w in keyword_words])
    if product and product not in found:
        score -= MISSING_PRODUCT_PENALTY
    if _is_accessory(title, query, found[product][1] if product in found else None):
        score -= ACCESSORY_PENALTY
    if _names_other_model(title, query):
        score -= OTHER_MODEL_PENALTY
    if _for_other_gender(title, query):
        score -= OTHER_GENDER_PENALTY
    return max(0.0, round(score, 2))


def match_search_words(product_title: str, keyword_words: list[str], threshold: float = 0.5) -> bool:
    return search_relevance_score(product_title, keyword_words) >= threshold * 100
