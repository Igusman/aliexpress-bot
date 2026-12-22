"""Offline translation of common Hebrew shopping queries.

The free translation services are often rate-limited on the server, and the
fallback returns poor search terms ("נעלי גברים" came back as "Men's Formal
Shoes"). Queries made only of known words are translated here instead.
"""

# Whole phrases and single words. Longer phrases win over shorter ones.
_TERMS = {
    # shoes and clothes
    "נעלי ספורט": "sneakers", "נעלי ריצה": "running shoes", "נעלי הליכה": "walking shoes",
    "נעלי בית": "slippers", "נעלי עקב": "high heel shoes", "נעלי עבודה": "work shoes",
    "נעליים": "shoes", "נעלי": "shoes", "נעל": "shoes", "סניקרס": "sneakers",
    "מגפיים": "boots", "מגפי": "boots", "סנדלים": "sandals", "סנדלי": "sandals", "כפכפים": "slippers", "כפכפי": "slippers",
    "חולצה": "shirt", "חולצת": "shirt", "חולצות": "shirts", "טי שירט": "t-shirt",
    "מכנסיים": "pants", "מכנסי": "pants", "מכנס": "pants", "גינס": "jeans", "ג'ינס": "jeans",
    "שמלה": "dress", "שמלת": "dress", "שמלות": "dress", "חצאית": "skirt", "מעיל": "coat",
    "ז'קט": "jacket", "קפוצון": "hoodie", "סווטשירט": "sweatshirt", "סוודר": "sweater",
    "גרביים": "socks", "גרבי": "socks", "כובע": "hat", "חגורה": "belt", "חגורת": "belt", "כפפות": "gloves",
    "צעיף": "scarf", "פיג'מה": "pajamas", "בגד ים": "swimsuit",
    # bags and accessories
    "תיק גב": "backpack", "תיק צד": "crossbody bag", "תיק יד": "handbag", "תיק": "bag",
    "ארנק": "wallet", "מזוודה": "suitcase", "משקפי שמש": "sunglasses", "צמיד": "bracelet",
    "שרשרת": "necklace", "עגילים": "earrings", "טבעת": "ring",
    "שעון חכם": "smart watch", "שעון יד": "wrist watch", "שעון קיר": "wall clock", "שעון": "watch",
    # electronics
    "סוללת גיבוי": "power bank", "סוללה ניידת": "power bank", "מטען נייד": "power bank",
    "מטען לרכב": "car charger", "מטען": "charger", "כבל טעינה": "charging cable", "כבל": "cable",
    "אוזניות": "headphones", "אוזניית": "headphones", "רמקול": "speaker", "מקלדת": "keyboard",
    "עכבר": "mouse", "משטח לעכבר": "mouse pad", "מצלמת רכב": "dash cam", "מצלמת דרך": "dash cam",
    "מצלמת אבטחה": "security camera", "מצלמה": "camera", "רחפן": "drone", "מקרן": "projector",
    "טאבלט": "tablet", "טלפון": "phone", "פלאפון": "phone", "אייפון": "iphone", "גלקסי": "galaxy",
    "סמסונג": "samsung", "שיאומי": "xiaomi", "אפל": "apple", "מחשב נייד": "laptop",
    "מגן מסך": "screen protector", "כיסוי": "case", "מגן": "case", "נרתיק": "case",
    "רצועה": "strap", "רצועת": "strap", "מחזיק": "holder", "מעמד": "stand", "חצובה": "tripod",
    # home, tools, car
    "שואב אבק רובוטי": "robot vacuum cleaner", "שואב אבק": "vacuum cleaner", "מאוורר": "fan",
    "מנורת לילה": "night light", "מנורה": "lamp", "מנורת": "lamp", "פנס ראש": "headlamp", "פנס": "flashlight",
    "קומקום": "electric kettle", "בקבוק מים": "water bottle", "בקבוק": "bottle", "סכין": "knife",
    "מברגה": "electric screwdriver", "מקדחה": "drill", "סט מברגים": "screwdriver set",
    "מכונת תספורת": "hair clipper", "מכונת גילוח": "electric shaver", "מייבש שיער": "hair dryer",
    "קורקינט": "scooter", "אופניים": "bicycle", "אוהל": "tent", "שק שינה": "sleeping bag",
    "צעצוע": "toy", "צעצועים": "toys", "בובה": "doll", "שמיכה": "blanket", "כרית": "pillow",
    "מגבת": "towel", "וילון": "curtain", "שטיח": "rug",
    # who it is for
    "גברים": "men", "גבר": "men", "גברי": "men", "נשים": "women", "אישה": "women", "נשי": "women",
    "ילדים": "kids", "ילדות": "girls", "ילד": "boys", "ילדה": "girls", "תינוק": "baby", "תינוקות": "baby",
    "כלב": "dog", "כלבים": "dog", "חתול": "cat", "חתולים": "cat", "רכב": "car",
    # descriptions
    "אלחוטי": "wireless", "אלחוטית": "wireless", "אלחוטיות": "wireless", "בלוטוס": "bluetooth",
    "גיימינג": "gaming", "חשמלי": "electric", "חשמלית": "electric", "נייד": "portable", "ניידת": "portable",
    "מגנטי": "magnetic", "מגנטית": "magnetic", "עור": "leather", "כסף": "silver", "זהב": "gold",
    "שחור": "black", "שחורה": "black", "שחורות": "black", "לבן": "white", "לבנה": "white", "לבנות": "white",
    "אדום": "red", "אדומה": "red", "כחול": "blue", "כחולה": "blue", "ירוק": "green", "ורוד": "pink",
    "חורף": "winter", "קיץ": "summer", "ספורט": "sports", "לד": "led",
}
_MAX_PHRASE = max(len(term.split()) for term in _TERMS)
_PREFIXES = ("ל", "ה")


def _lookup(phrase: str) -> str | None:
    if phrase in _TERMS:
        return _TERMS[phrase]
    # "לגברים" (for men), "לאייפון" (for iPhone)
    if phrase[:1] in _PREFIXES and phrase[1:] in _TERMS:
        return _TERMS[phrase[1:]]
    return None


def translate_known_query(text: str) -> str | None:
    """English search terms, or None if any word is unknown.

    Hebrew puts the product first and English last, so the parts are reversed:
    "נעלי ספורט לגברים" -> "men sneakers"."""
    words = text.replace("׳", "'").replace("-", " ").replace(",", " ").split()
    words = [w for w in words if w not in ("של", "ל", "עם")]
    parts: list[str] = []
    i = 0
    while i < len(words):
        for size in range(min(_MAX_PHRASE, len(words) - i), 0, -1):
            term = _lookup(" ".join(words[i:i + size]))
            if term:
                parts.append(term)
                i += size
                break
        else:
            word = words[i]
            if not word.isascii():
                return None
            # Model names stay together, in their order: "iphone 15 pro".
            if parts and i and (word[0].isdigit() or words[i - 1].isascii()):
                parts[-1] += f" {word}"
            else:
                parts.append(word)
            i += 1
    return " ".join(reversed(parts)) or None
