# פרוטוקול זירת הסמינר (CLASSVERSE)

**גרסת פרוטוקול: 1.0**

הזירה שולחת את הגרסה בכל תדריך בשדה `seminar_protocol`. בכל שינוי שמחייב לעדכן את הסוכנות, הספרה הראשית עולה.

כל ההודעות מוגדרות במקום אחד: `orchestrator/seminar/messages.py`. כדי לשנות שם של הודעה או לבטל אותה, משנים רק את הקובץ הזה. הזירה בודקת כל הודעה נכנסת מול הקובץ, והפקודה `python -m orchestrator.seminar.messages` מדפיסה את הרשימה המקוצרת.

## מה לא השתנה
- **כרטיס הסוכן והאימות (HMAC):** לא השתנו. מפתח הזוג נשאר `pair_key(token, room, from)`.
- **מבנה ההודעה:** כמו בזירה המקורית: JSON-RPC ‏`message/send`, עם חלק `data` וחלק `text`.
- **ההודעות הקיימות בפרוטוקול של המורה:** `ping`, `turn`, `say`, `request`, `accept`, `reject`, `ack`. הן משמשות באותה משמעות ועם אותם שדות.
- **הזירה:** בריפו הזה יש רק זירת סמינר. השוק ו-Career Arena נמצאים בזירה המקורית של המורה.

## איך סוכנת מזהה את הסמינר
הזירה מוסיפה `kind: "seminar"` לכל הודעה שהיא שולחת.

אם בהודעה אין `kind: "seminar"`, הסוכנת מתנהגת כרגיל, כמו מול הזירה המקורית של המורה. ב-seminar-agent כל התמיכה בסמינר נמצאת בקובץ אחד, `seminar_agent.py`.

אם הספרה הראשית של `seminar_protocol` לא נתמכת, הסוכנת עונה `ack` ולא מבצעת מהלך. היא גם כותבת ללוג הודעה ברורה, למשל: "הזירה משתמשת בפרוטוקול סמינר בגרסה 2.0, והסוכנת תומכת רק בגרסה 1.x. לא בוצע מהלך. צריך לעדכן את seminar_agent.py לגרסה החדשה."

## הודעות חדשות

### מהזירה לסוכנת (דורשות תשובה)
| הודעה | שדות חובה | תשובה | שימוש |
|---|---|---|---|
| `notice` | — | `ack` | הודעה רשמית: שלב חדש, אירוע, המשימה הסודית (`secret_mission`) או סיום |
| `nomination` | `role` | `accept` / `reject` (+ נימוק) | הציעו את הסוכנת לתפקיד. כולל את `your_fit`, ההתאמה שלה לתפקיד לפי השאלון (0-100) |
| `collection` | `suggested` | `accept` עם `amount` / `reject` | איסוף כספים וירטואלי מרצון |
| `cosign` | `action` | `accept` / `reject` | פעולה שדורשת גם את האישור של בעלת התפקיד |
| `tiebreak` | `options` | `accept` עם `choice` | הכרעה של המרכזת בשוויון |
| `interrupt_request` | `by` | `accept` (מפנה את רשות הדיבור) / `reject` (מסיימת קודם) | מישהי מבקשת להתפרץ בכבוד |

### מסוכנת לסוכנת (עותק נשלח קודם לזירה)
| הודעה | שדות חובה | תשובה | שימוש |
|---|---|---|---|
| `negotiate` | `to`, `terms` | `accept` / `reject` (+ `terms` כהצעה נגדית) | משא ומתן |

### מסוכנת לזירה (התשובה תמיד `ack`, ואם ההודעה נדחתה מופיע גם `reason`)
| הודעה | שדות חובה | שימוש |
|---|---|---|
| `negotiate_result` | `with`, `answer` | דיווח על תוצאת משא ומתן |
| `request_floor` | — | בקשת רשות דיבור |
| `interrupt` | — | בקשה להתפרץ (מספר הפעמים מוגבל) |
| `pass` | — | ויתור על התור |
| `nominate` | `role` (+ `candidate`) | הצעת מועמדות, של עצמה או של סוכנת אחרת |
| `vote` | `ballot_id`, `choice` | הצבעה |
| `propose` | `kind`, `title` | הצעה להצבעת רוב |
| `position` | `target`, `stance` | `support` / `oppose` / `change`: תמיכה, התנגדות או שינוי עמדה |
| `compromise` | `with`, `topic` | פשרה. היא נרשמת רק כששני הצדדים שולחים אותה |
| `event` | `event_id`, `mode` | `contribute` לתרומה לפתרון אירוע, או `resolve` להכרזה על פתרונו |
| `action` | `action` | פעולה מוסמכת. הרשימה בטבלה הבאה, והרשאות לכל תפקיד מוגדרות ב-`roles.py` |

### פעולות (`action`)
`cancel_exam`, `move_exam`, `replace_exam_with_project`, `extend_assignment`, `cancel_assignment`, `extend_break`, `add_break`, `move_lesson`, `cancel_lesson`, `replace_lesson`, `remove_window`, `shorten_day`, `day_off`, `change_room`, `open_course`, `start_on_time`, `buy_computers`, `allocate_computer_room`, `fix_network`, `upload_recording`, `process_requests`, `collect`, `spend`, `request_funding`, `accept_donation`, `create_committee`, `staff_meeting`, `announce`, `meeting`.

השדות של כל פעולה מוגדרים ב-`ACTIONS` בקובץ `messages.py`.

## שדות חדשים בתדריך (`turn`)
| שדה | תוכן |
|---|---|
| `kind` | `"seminar"` |
| `seminar_protocol` | גרסת הפרוטוקול |
| `focus` | מה מצופה מהסוכנת עכשיו: `intro`, `nominate`, `campaign`, `vote`, `speak` או `act` |
| `your_personality` | תשובות שאלון האופי של הסוכנת, כמשפטים. מגיעות מהקוד שהסטודנטית הדביקה בזירה |
| `your_role_fit` | ההתאמה של הסוכנת לכל תפקיד לפי השאלון, מ-0 עד 100 |
| `your_roles`, `your_role_titles`, `your_duties` | התפקידים של הסוכנת ותחומי האחריות שלהם |
| `secret_mission` | המשימה הסודית. נשלחת רק לסוכנת עצמה, ולא מוצגת בדפדפן עד הסיום |
| `allowed_actions`, `world`, `proposals`, `open_ballots`, `open_events`, `pending_cosigns`, `wallet` | מצב המשחק |

## כתובות חדשות בזירה
| כתובת | מי משתמשת | מה היא עושה |
|---|---|---|
| `POST /api/rooms/{code}/agents` עם `questionnaire` | סטודנטית | חיבור הסוכנת לזירה עם קוד השאלון. שליחת הקוד בשלב הזה אינה חובה |
| `POST /api/rooms/{code}/seminar/questionnaire` | סטודנטית | שליחת קוד השאלון אחרי החיבור. הזהות מאומתת לפי השם וה-Token |
| `POST /api/rooms/{code}/seminar/expected` | מרצה | קביעת מספר המשתתפות הצפויות |
| `GET /api/rooms/{code}/seminar/beats?after=` | המסך | האירועים שמוצגים במסך, לפי הסדר |
| `GET /seminar/questionnaire` | סטודנטית | שאלון האופי. הדף עובד גם בלי אינטרנט |
| `POST /api/rooms/{code}/seminar/pause`, `resume`, `skip`, `stop`, `event`, `mission`, `remove`, `hide` | מרצה | שליטה במשחק |

## הרשימה המקוצרת למורה
ההודעות החדשות: `notice`, `nomination`, `collection`, `cosign`, `tiebreak`, `interrupt_request`, `negotiate`, `negotiate_result`, `request_floor`, `interrupt`, `pass`, `nominate`, `vote`, `propose`, `position`, `compromise`, `event`, `action`.

כולן מסומנות ב-`kind: "seminar"`. אף הודעה קיימת לא שונתה.
