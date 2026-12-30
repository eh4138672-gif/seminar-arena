"""Content check before anything is shown (spec 3, 17): respectful speech only, no sensitive personal details.

A word list cannot catch everything, so the organizer can also hide a message from the dashboard."""
import re

MAX_TEXT = 600

# Short, deliberately conservative list of insults (Hebrew and English). Extend in data/blocklist.txt.
_BLOCK = ["מטומטמת", "מטומטם", "טיפשה", "אידיוטית", "אידיוט", "סתומה", "סתום", "דבילית", "מפגרת", "שתקי", "סתמי",
          "תסתמי", "שונאת אותך", "מכוערת", "חמורה", "idiot", "stupid", "shut up", "moron", "dumb"]

_PATTERNS = [
    (re.compile(r"(?<!\d)0\d{1,2}[- ]?\d{7}(?!\d)"), "מספר טלפון"),
    (re.compile(r"(?<!\d)\d{9}(?!\d)"), "מספר זהות"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "כתובת דוא\"ל"),
    (re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)"), "מספר כרטיס"),
    (re.compile(r"sk-ant-[A-Za-z0-9_-]{10,}|sk-[A-Za-z0-9]{20,}"), "מפתח API"),
]


def load_extra(path="data/blocklist.txt"):
    try:
        with open(path, encoding="utf-8") as f:
            _BLOCK.extend(w.strip() for w in f if w.strip())
    except OSError:
        pass


def check(text: str):
    """Return None if the text may be shown, else a Hebrew reason."""
    if not text:
        return None
    if len(text) > MAX_TEXT:
        return f"ההודעה ארוכה מדי (עד {MAX_TEXT} תווים)"
    low = text.casefold()
    for w in _BLOCK:
        if w.casefold() in low:
            return "תוכן שאינו מכבד נחסם. אפשר לנסח מחדש בכבוד."
    for rx, what in _PATTERNS:
        if rx.search(text):
            return f"נחסם: נראה שההודעה כוללת {what}. אין לשתף פרטים אישיים או מפתחות."
    return None


def clean(text) -> str:
    return " ".join(str(text or "").split())[:MAX_TEXT]
