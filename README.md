# aliexpress-bot

בוט טלגרם לחיפוש מוצרים ב-AliExpress, בעברית או באנגלית.

- חיפוש בעברית שכל המילים בו מוכרות מתורגם מיד לפי מילון מקומי (`services/hebrew_queries.py`). חיפוש אחר מתורגם לאנגלית ונשלח ל-AliExpress Affiliate API. התרגום עובר דרך Google Translate. אם הוא נכשל או חסום, הבוט עובר ל-Gemini (אם מוגדר מפתח), ורק בסוף ל-MyMemory. ספק שמחזיר "יותר מדי בקשות" מדולג ל-2 דקות. אם אי אפשר לתרגם את החיפוש, הבוט מבקש לנסות שוב ולא מחפש בעברית.
- כל חיפוש שולח כמה קריאות במקביל ומאחד את התוצאות: `product.query`, ושני עמודים של `product.query` לפי כמות מכירות.
- סינון לפי כוונה (`services/ai_filter.py`): אם מוגדר `GEMINI_API_KEY`, Gemini מקבל את החיפוש המקורי ועד 50 שמות מוצרים, ומשאיר רק מוצרים מהסוג שחיפשו. אם הוא חסום, איטי או לא מוגדר, הבוט משתמש בכללי המילים שבשורה הבאה.
- סינון לפי מילים (`services/relevance.py`): יחיד ורבים, מילים נרדפות ומילים מחוברות (smartwatch / smart watch) נחשבים להתאמה. אביזרים למוצר (רצועה לשעון, כיסוי לטלפון) ודגמים אחרים (iPhone 14 בחיפוש iPhone 15) יורדים בדירוג או מסוננים, אלא אם חיפשו אותם.
- דירוג התוצאות: קודם רלוונטיות לחיפוש, ובתוך אותה רמת רלוונטיות ציון שמשלב כמות מכירות (55%), דירוג (40%, עם משקל נמוך יותר כשיש מעט מכירות) והנחה (5%). מוצרים עם מעט מכירות יורדים כשיש לפחות 5 מוצרים מתאימים שנמכרים יותר. אותו מוצר ממוכרים שונים מוצג פעם אחת. מוצרים עם דירוג נמוך מ-`ALI_MIN_RATING` מסוננים, כל עוד נשארים לפחות 5.
- הבוט מחזיר את 5 המוצרים הטובים ביותר: אלבום תמונות, ולכל מוצר שם בעברית, מחיר (כולל הנחה), דירוג, כמות הזמנות וקישור שותפים. למוצר שחזר בלי `promotion_link`, נוצר קישור שותפים דרך `aliexpress.affiliate.link.generate`.
- תקציב בחיפוש (`services/budget.py`): "אוזניות עד 100 שקל", "בין 50 ל-150 ש"ח", "מעל 200 שקל" או "עד 20 דולר". התקציב מוסר מהטקסט לפני התרגום, נוספים שני עמודי חיפוש עם הגבלת מחיר, ורק מוצרים שהמחיר שלהם בתקציב מוצגים, גם ב"הצג עוד" ובמיון. מספר בלי מטבע נחשב לתקציב רק בסוף החיפוש ("אוזניות עד 100").
- מחירים בשקלים (`services/currency.py`): מחירים שמגיעים במטבע אחר מומרים לפי שער יומי מ-frankfurter.dev (בלי מפתח) ומוצגים עם "כ-", כי ל-AliExpress יש שער משלו. אם השירות לא זמין, הבוט משתמש בשער האחרון שהתקבל.
- כפתורים מתחת לתוצאות: "הצג עוד 5", ומיון לפי הכי זול, הכי נמכר או דירוג הכי גבוה. הם עובדים על המוצרים שכבר נמצאו וסוננו, בלי חיפוש חדש ב-AliExpress ובלי סינון נוסף ב-Gemini. במיון, מוצרים עם פחות מ-10 הזמנות לא מוצגים כל עוד נשארים לפחות 5 אחרים. 300 החיפושים האחרונים נשמרים בזיכרון, ולכן אחרי הפעלה מחדש צריך לחפש שוב.
- כפתורים מהירים: נעליים, שעון חכם, אקססוריז לטלפון ומוצרים חמים (`hotproduct.query`).
- סטטיסטיקות לבעל הבוט: הפקודה `/stats` בצ'אט פרטי מציגה כמה משתמשים יש, מה מחפשים הכי הרבה ואילו חיפושים לא מצאו כלום. רק מי שמוגדר ב-`OWNER_TELEGRAM_ID` מקבל תשובה. משתמשים וחיפושים נשמרים בנפרד, כך שלא נשמר מי חיפש מה. אותם נתונים זמינים כ-JSON ל-HUB, בכתובת `GET /stats` עם הכותרת `Authorization: Bearer <STATS_API_TOKEN>`.

## מבנה

| קובץ | תפקיד |
|---|---|
| `main.py` | הפעלת הבוט, רישום ה-handlers ובדיקת משתני סביבה |
| `handlers/commands.py` | `/start`, `/help` |
| `handlers/messages.py` | טיפול בחיפוש: תרגום, קריאה ל-API, סינון, דירוג ושליחת התוצאות |
| `handlers/results.py` | הכפתורים שמתחת לתוצאות: עוד מוצרים ומיון |
| `handlers/stats.py` | ספירת משתמשים והפקודה `/stats` |
| `services/stats.py` | שמירת הסטטיסטיקות ב-SQLite ובניית הדוח |
| `services/stats_api.py` | כתובת מוגנת שמחזירה את הסטטיסטיקות כ-JSON |
| `services/search_sessions.py` | שמירת תוצאות החיפושים האחרונים, המיון והכפתורים |
| `services/aliexpress_api.py` | חתימה וקריאות ל-AliExpress Affiliate API |
| `services/translation.py` | תרגום עם ספק מועדף וגיבוי |
| `services/logging.py` | לוג חיפושים |
| `services/gemini.py` | קריאות ל-Gemini API |
| `services/ai_filter.py` | סינון מוצרים שלא מתאימים לחיפוש בעזרת Gemini |
| `services/hebrew_queries.py` | מילון לתרגום חיפושים נפוצים בעברית |
| `services/relevance.py` | ציון רלוונטיות של מוצר לחיפוש |
| `services/budget.py` | זיהוי תקציב בחיפוש וסינון לפיו |
| `services/currency.py` | המרת מחירים לשקלים |
| `services/utils.py` | דירוג התוצאות והסרת כפילויות |

## הרצה מקומית

צריך Python 3.10 ומעלה.

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

יוצרים קובץ `.env` בתיקייה הראשית. הוא כבר ב-`.gitignore`:

```env
TOKEN=123456:telegram-bot-token
ALIEXPRESS_APP_KEY=...
ALIEXPRESS_APP_SECRET=...
ALI_TRACKING_ID=...
```

```bash
python main.py
```

## בדיקות

```bash
pip install pytest
python -m pytest tests
```

## פריסה ל-Railway

הפרויקט מוגדר כבר דרך `railway.json` ו-`Procfile` (worker שמריץ `python main.py`):

1. מחברים את הריפו לפרויקט חדש ב-Railway.
2. מגדירים את משתני הסביבה בלשונית **Variables** (לפחות `TOKEN`, `ALIEXPRESS_APP_KEY` ו-`ALIEXPRESS_APP_SECRET`).
3. פורסים. לוג של כל חיפוש מודפס כשורת `SEARCH_LOG: {...}` בלוגים של Railway.
4. לסטטיסטיקות: מחברים ל-service כונן קבוע (Volume), למשל בנתיב `/data`. הבוט מוצא אותו לבד. בלי Volume הנתונים נמחקים בכל פריסה. אחר כך שולחים לבוט `/stats`, והוא עונה עם המספר שצריך להגדיר ב-`OWNER_TELEGRAM_ID`.
5. להצגה ב-HUB: מגדירים `STATS_API_TOKEN` (מחרוזת אקראית ארוכה), ויוצרים ל-service דומיין ציבורי בלשונית **Settings > Networking**. השרת של ה-HUB קורא את הכתובת, כדי שהמפתח לא יגיע לדפדפן.

## משתני סביבה

| משתנה | חובה | ברירת מחדל | תיאור |
|---|---|---|---|
| `TOKEN` | כן | – | הטוקן של בוט הטלגרם (מ-BotFather). בלעדיו הבוט לא עולה. |
| `ALIEXPRESS_APP_KEY` | כן | – | App Key של AliExpress Open Platform |
| `ALIEXPRESS_APP_SECRET` | כן | – | App Secret של AliExpress Open Platform |
| `ALI_TRACKING_ID` | מומלץ | – | Tracking ID של חשבון השותף. נשלח כ-`tracking_id` כדי לשייך את `promotion_link` לחשבון, ונדרש כדי ליצור קישורי שותפים למוצרים שחזרו בלי קישור. |
| `ALI_MIN_RATING` | לא | `85` | דירוג מינימלי באחוזים. מוצרים מתחת לזה מסוננים, כל עוד נשארים לפחות 5. |
| `GEMINI_API_KEY` | לא | – | מפתח Gemini API (יש מסלול חינמי) לסינון התוצאות, ולתרגום כש-Google Translate חסום. בלעדיו הבוט מדלג על Gemini. |
| `GEMINI_MODEL` | לא | `gemini-3.1-flash-lite` | המודל של Gemini |
| `TRANSLATION_PROVIDER` | לא | `google` | ספק התרגום המועדף (`google` / `gemini` / `mymemory`). שאר הספקים משמשים רק אם הוא נכשל. |
| `TRANSLATION_COMPARE_DEBUG` | לא | `0` | `1`: מריץ את כל ספקי התרגום על השאילתה ומכניס את ההשוואה ללוג |
| `ALI_TARGET_LANGUAGE` | לא | `EN` | שפת התוצאות מה-API |
| `ALI_TARGET_CURRENCY` | לא | `USD` | המטבע שמבקשים מ-AliExpress. המחירים מוצגים תמיד בשקלים. `ILS` לא מופיע ברשימת המטבעות המתועדת של ה-API |
| `ALI_SHIP_TO_COUNTRY` | לא | `US` | מדינת משלוח |
| `ALI_SORT_BY` | לא | – | מיון בחיפוש רגיל (למשל `LAST_VOLUME_DESC`) |
| `ALI_SEARCH_MODE` | לא | `hybrid` | `smartmatch`, `query`, או `hybrid` (איחוד של product.query ושל product.query לפי מכירות) |
| `ALI_HOTPRODUCT_SORT` | לא | `LAST_VOLUME_DESC` | מיון במוצרים חמים |
| `ALI_PLATFORM_PRODUCT_TYPE` | לא | `ALL` | סוג מוצר במוצרים חמים |
| `ALI_CATEGORY_SHOES` | לא | – | מזהה קטגוריה לכפתור "נעליים" |
| `ALI_CATEGORY_SMARTWATCH` | לא | – | מזהה קטגוריה לכפתור "שעון חכם" |
| `ALI_CATEGORY_PHONE_ACCESSORIES` | לא | – | מזהה קטגוריה לכפתור "אקססוריז טלפון" |
| `ALI_COMPARE_SEARCH_DEBUG` | לא | `0` | `1`: מריץ גם smartmatch וגם product.query ומכניס את ההשוואה ללוג |
| `OWNER_TELEGRAM_ID` | לא | – | מספר הטלגרם של בעל הבוט, היחיד שמקבל תשובה ל-`/stats` |
| `STATS_API_TOKEN` | לא | – | המפתח לכתובת `/stats`. בלעדיו הכתובת לא נפתחת. |
| `PORT` | לא | `8080` | הפורט של כתובת הסטטיסטיקות. Railway מגדיר אותו לבד. |
| `STATS_DB_PATH` | לא | `stats.db` ב-Volume, ובלעדיו בתיקיית הבוט | קובץ הסטטיסטיקות |
| `SEARCH_LOG_TO_FILE` | לא | `0` | `1`: כותב כל חיפוש גם לקובץ `search_log.txt`, בלי התשובה הגולמית מה-API |
