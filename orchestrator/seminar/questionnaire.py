"""The character questionnaire (spec, section 5): 25 multiple-choice questions, answered in an offline HTML file.
The file shows a CODE of letters with all the answers: one version letter, one letter (A-D) per question, two check
letters. The student pastes the code in the arena's join form. From the answers the arena computes, the same way
every time (no LLM), how well the agent fits each role; the elections combine that with the votes (settings.json)."""
import json
import pathlib

Q = json.loads((pathlib.Path(__file__).parent / "questionnaire.json").read_text(encoding="utf-8"))
QUESTIONS = Q["questions"]
N = len(QUESTIONS)
LETTERS = "ABCD"
ABC = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def _check(version, answers):
    v = [LETTERS.index(a) for a in answers]
    s1 = (ABC.index(version) + sum((i + 1) * x for i, x in enumerate(v))) % 26
    s2 = (sum((x + 1) * (i % 7 + 3) for i, x in enumerate(v)) * 5 + 11) % 26
    return ABC[s1] + ABC[s2]


def encode(answers):
    """answers: 25 letters A-D. Returns the code, in groups of 4 letters for easy copying."""
    raw = Q["version"] + "".join(answers) + _check(Q["version"], answers)
    return "-".join(raw[i:i + 4] for i in range(0, len(raw), 4))


def decode(code):
    """Returns (answers, None) or (None, a Hebrew reason)."""
    raw = "".join(ch for ch in str(code or "").upper() if ch.isalpha())
    if not raw:
        return None, "חסר קוד שאלון. ממלאים את השאלון ומעתיקים את הקוד שמוצג בסופו."
    if len(raw) != N + 3:
        return None, f"קוד השאלון לא שלם: צריך {N + 3} אותיות, והתקבלו {len(raw)}. העתיקי את כל הקוד."
    version, answers, check = raw[0], raw[1:N + 1], raw[N + 1:]
    if version != Q["version"]:
        return None, "הקוד נוצר בגרסה אחרת של השאלון. מלאי את השאלון העדכני."
    if any(a not in LETTERS for a in answers):
        return None, "קוד השאלון לא תקין: יש בו אות שאינה תשובה. העתיקי אותו שוב."
    if _check(version, answers) != check:
        return None, "קוד השאלון לא תקין (אות אחת לפחות שגויה). העתיקי אותו שוב בדיוק."
    return list(answers), None


def _max_points():
    best = {t: 0 for t in Q["traits"]}
    for q in QUESTIONS:
        for t in Q["traits"]:
            best[t] += max(o["traits"].get(t, 0) for o in q["options"])
    return best


MAX = _max_points()


def traits(answers):
    """Each trait 0..1: the points the answers gave it, out of the most it could get."""
    got = {t: 0 for t in Q["traits"]}
    for q, a in zip(QUESTIONS, answers):
        for t, p in q["options"][LETTERS.index(a)]["traits"].items():
            got[t] += p
    return {t: round(got[t] / MAX[t], 4) if MAX[t] else 0 for t in got}


def fit(answers, role):
    """0..1: how well the character fits the role (weights in questionnaire.json)."""
    w = Q["role_weights"].get(role)
    if not w or not answers:
        return 0.0
    tr = traits(answers)
    return round(sum(k * tr[t] for t, k in w.items()) / sum(w.values()), 4)


def fits(answers):
    return {r: fit(answers, r) for r in Q["role_weights"]}


def personality(answers):
    """The chosen answers as plain sentences, for the agent's briefing (its own character)."""
    return [f"{q['topic']}: {q['text']} {q['options'][LETTERS.index(a)]['text']}" for q, a in zip(QUESTIONS, answers)]
