"""THE ONE PLACE for CLASSVERSE message types.

EXISTING  = the messages of the teacher's protocol (rivkamos/a2a-agent-arena, docs/03-protocol-contracts.md). Not changed.
NEW       = messages added for CLASSVERSE. Not yet approved by the teacher - to rename or drop one, change it here only.
ACTIONS   = the authorised game actions, all carried by ONE new message type: ``action`` (field ``action`` names it).

The arena validates every incoming message against this file (``validate``). docs/protocol.md describes the same
messages; ``python -m orchestrator.seminar.messages`` prints the short list for the teacher.

VERSION is sent in every briefing as ``seminar_protocol``. Change the major number when a change breaks agents."""

VERSION = "1.0"

# --------------------------------------------------------------------------------------------------------------------
# Existing messages (teacher's protocol) - used with the same meaning and fields
# --------------------------------------------------------------------------------------------------------------------
EXISTING = {
    "ping": {"dir": "arena→agent", "fields": {}, "reply": "ack", "use": "בדיקת חיבור"},
    "turn": {"dir": "arena→agent", "fields": {"...": "התדריך"}, "reply": "ack", "use": "התור של הסוכנת; data = התדריך"},
    "say": {"dir": "agent→all / agent→agent", "fields": {"to": "all או מזהה"}, "reply": "ack",
            "use": "to=all: דיבור בדיון הציבורי (רק למי שמחזיקה ברשות דיבור). to=<id>: שיחה פרטית"},
    "request": {"dir": "agent→agent", "fields": {"topic": "נושא"}, "reply": "accept | reject", "use": "בקשה מבעלת תפקיד או בקשת עזרה"},
    "accept": {"dir": "reply", "fields": {}, "reply": None, "use": "תשובה חיובית"},
    "reject": {"dir": "reply", "fields": {}, "reply": None, "use": "תשובה שלילית"},
    "ack": {"dir": "reply", "fields": {"ok": "bool", "reason": "אם ok=false"}, "reply": None, "use": "אישור קבלה"},
}

# --------------------------------------------------------------------------------------------------------------------
# New messages. "required" = fields the arena insists on. Replies reuse the existing accept / reject / ack.
# --------------------------------------------------------------------------------------------------------------------
NEW = {
    # arena -> agent (requests that need an answer)
    "notice": {"dir": "arena→agent", "required": [], "reply": "ack",
               "use": "הודעה רשמית: שלב חדש, אירוע, המשימה הסודית (secret_mission), סיום"},
    "nomination": {"dir": "arena→agent", "required": ["role"], "reply": "accept | reject (+text נימוק)",
                   "use": "הציעו את הסוכנת לתפקיד"},
    "collection": {"dir": "arena→agent", "required": ["suggested"], "reply": "accept עם amount | reject",
                   "use": "איסוף כספים וירטואלי מרצון; אפשר להציע סכום אחר"},
    "cosign": {"dir": "arena→agent", "required": ["action"], "reply": "accept | reject",
               "use": "פעולה שדורשת גם את אישורה של בעלת התפקיד"},
    "tiebreak": {"dir": "arena→agent", "required": ["options"], "reply": "accept עם choice",
                 "use": "(למרכזת) הכרעה בשוויון"},
    "interrupt_request": {"dir": "arena→agent", "required": ["by"], "reply": "accept (לפנות) | reject (לסיים קודם)",
                          "use": "(לדוברת) מישהי מבקשת להתפרץ בכבוד"},
    # agent -> agent (copy to the arena first)
    "negotiate": {"dir": "agent→agent", "required": ["to", "terms"], "reply": "accept | reject (+terms = הצעה נגדית)",
                  "use": "משא ומתן"},
    # agent -> arena
    "negotiate_result": {"dir": "agent→arena", "required": ["with", "answer"], "reply": "ack", "use": "דיווח על תוצאת משא ומתן"},
    "request_floor": {"dir": "agent→arena", "required": [], "reply": "ack", "use": "בקשת רשות דיבור"},
    "interrupt": {"dir": "agent→arena", "required": [], "reply": "ack", "use": "בקשת התפרצות (מוגבלת)"},
    "pass": {"dir": "agent→arena", "required": [], "reply": "ack", "use": "ויתור על תור"},
    "nominate": {"dir": "agent→arena", "required": ["role"], "reply": "ack", "use": "מועמדות עצמית או של אחרת (candidate)"},
    "vote": {"dir": "agent→arena", "required": ["ballot_id", "choice"], "reply": "ack", "use": "הצבעה"},
    "propose": {"dir": "agent→arena", "required": ["kind", "title"], "reply": "ack", "use": "הצעה להצבעת רוב"},
    "position": {"dir": "agent→arena", "required": ["target", "stance"], "reply": "ack",
                 "use": "stance = support | oppose | change: תמיכה, התנגדות או שינוי עמדה"},
    "compromise": {"dir": "agent→arena", "required": ["with", "topic"], "reply": "ack", "use": "פשרה; נרשמת כששני הצדדים שולחים"},
    "event": {"dir": "agent→arena", "required": ["event_id", "mode"], "reply": "ack",
              "use": "mode = contribute | resolve: תרומה לפתרון אירוע או הכרזה על פתרונו"},
    "action": {"dir": "agent→arena", "required": ["action"], "reply": "ack", "use": "פעולה מוסמכת (רשימה ב-ACTIONS)"},
}

# Content of the "action" message: action name -> fields. Who may do each one: roles.py (PERMISSIONS).
ACTIONS = {
    "cancel_exam": ["exam_id"], "move_exam": ["exam_id", "day"], "replace_exam_with_project": ["exam_id"],
    "extend_assignment": ["assignment_id", "day"], "cancel_assignment": ["assignment_id"],
    "extend_break": ["day", "after_block", "minutes"], "add_break": ["day", "after_block", "minutes"],
    "move_lesson": ["day", "block", "to_day", "to_index"], "cancel_lesson": ["day", "block"],
    "replace_lesson": ["day", "block", "kind"], "remove_window": ["day", "block"], "shorten_day": ["day", "minutes"],
    "day_off": ["day"], "change_room": ["day", "block", "room"], "open_course": ["name", "day", "to_index"],
    "start_on_time": [], "buy_computers": ["count"], "allocate_computer_room": ["stations", "note"], "fix_network": [],
    "upload_recording": ["course"], "process_requests": ["count"], "collect": ["suggested", "purpose"], "spend": ["activity"],
    "request_funding": ["amount", "reason", "quote", "proposal_id"], "accept_donation": ["event_id"],
    "create_committee": ["name", "members"], "staff_meeting": [], "announce": [], "meeting": ["topic"],
}
ACTION_REQUIRED = {"request_funding": ["amount"], "allocate_computer_room": [], "create_committee": ["name"],
                   "open_course": ["name"], "meeting": [], "collect": ["suggested"]}

FROM_AGENT = {t for t, m in NEW.items() if m["dir"] in ("agent→arena", "agent→agent")} | {"say", "request"}
PRIVATE = {"say", "request", "negotiate"}          # agent-to-agent (with a copy to the arena)
INFO_ONLY = {"say", "notice", "turn"}              # never answered with a new message


def validate(data: dict):
    """None if the message has a known type and its required fields; else a Hebrew reason (spec 17: reject & ask to fix)."""
    t = data.get("type")
    if t not in FROM_AGENT:
        return f"סוג הודעה לא מוכר: {t}"
    need = NEW[t]["required"] if t in NEW else (["to"] if t in ("say", "request") else [])
    if t == "action":
        a = data.get("action")
        if a not in ACTIONS:
            return f"פעולה לא מוכרת: {a}"
        need = ["action"] + ACTION_REQUIRED.get(a, ACTIONS[a])
    missing = [f for f in need if data.get(f) in (None, "")]
    return f"חסרים שדות: {', '.join(missing)}" if missing else None


def markdown() -> str:
    out = ["# הודעות חדשות בפרוטוקול CLASSVERSE (לאישור המורה)", "",
           "ההודעות הקיימות בפרוטוקול של המורה (`ping`, `turn`, `say`, `request`, `accept`, `reject`, `ack`) נשארות כמו שהן, "
           "עם המעטפת, האימות (HMAC) והכלל \"קודם העתק לזירה\". `say` עם `to: \"all\"` משמש לדיבור בדיון הציבורי.",
           "התשובות להודעות החדשות משתמשות ב-`accept` / `reject` / `ack` הקיימות. אין סוגי תשובה חדשים.", "",
           "| הודעה | כיוון | שדות חובה | תשובה | שימוש |", "|---|---|---|---|---|"]
    for t, m in NEW.items():
        out.append(f"| `{t}` | {m['dir']} | {', '.join(f'`{f}`' for f in m['required']) or '—'} | {m['reply']} | {m['use']} |")
    out += ["", f"ההודעה `action` נושאת את כל הפעולות המוסמכות ({len(ACTIONS)}), למשל "
            "`{\"type\":\"action\",\"action\":\"cancel_exam\",\"exam_id\":\"e1\"}`. הסמכות נבדקת בזירה.",
            "", "פעולות: " + ", ".join(f"`{a}`" for a in ACTIONS), "",
            f"סה\"כ: {len(NEW)} סוגי הודעות חדשים. כולם מוגדרים בקובץ אחד: `orchestrator/seminar/messages.py`. גרסת הפרוטוקול: {VERSION}."]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    print(markdown(), end="")
