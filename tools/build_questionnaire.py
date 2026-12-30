"""Builds ui/seminar/questionnaire.html from orchestrator/seminar/questionnaire.json.
The page works offline (no network at all): it shows one question at a time, "שאלה 7 מתוך 25", cannot finish
until every question is answered, and at the end shows the code of letters to paste in the arena's join form.
Run after changing the questions:  python tools/build_questionnaire.py"""
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
Q = json.loads((ROOT / "orchestrator/seminar/questionnaire.json").read_text(encoding="utf-8"))
data = {"version": Q["version"], "questions": [{"topic": q["topic"], "text": q["text"], "options": [o["text"] for o in q["options"]]} for q in Q["questions"]]}
import base64
bg = ROOT / "ui/seminar/bg.jpg"                    # the background picture, embedded so the page works with no internet
bg_uri = "data:image/jpeg;base64," + base64.b64encode(bg.read_bytes()).decode() if bg.exists() else ""
html = (ROOT / "tools/questionnaire_template.html").read_text(encoding="utf-8").replace("__DATA__", json.dumps(data, ensure_ascii=False))
html = html.replace("__BG__", bg_uri)
(ROOT / "ui/seminar/questionnaire.html").write_text(html, encoding="utf-8")
print("built ui/seminar/questionnaire.html:", len(data["questions"]), "questions")
