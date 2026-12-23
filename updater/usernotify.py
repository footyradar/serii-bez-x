"""Известия за абонатите на бота (всеки със свои отбори). Пуска се след notify.py: python usernotify.py <стар site.json>.
Сутрин: мачове днес на твоите отбори + общите кандидати със серия над 10. Винаги: твоя серия стига праг / е счупена с Х."""
import json, os, sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import push, subs

if not (push.tg_token() and subs.key()):
    print("абонати: няма SUBS_KEY или токен"); sys.exit(0)
U = subs.users()
print("абонати с отбори:", len(U))
if not U:
    sys.exit(0)
dry = bool(os.environ.get("USR_DRY"))
def out(chat, title, body):
    if dry: print("->", subs.tkey(chat, "")[:4], title, "|", body.replace("\n", " // "))
    else: push.tg_send(chat, title + "\n" + body)
now = datetime.now(ZoneInfo("Europe/Vienna"))
new = json.load(open("data/site.json", encoding="utf-8"))
try:
    old = json.load(open(sys.argv[1], encoding="utf-8"))
except Exception:
    old = None
st = {x[0]: x for x in new.get("stat", [])}
morning = (os.environ.get("GITHUB_EVENT_NAME") == "schedule" or os.environ.get("USR_FORCE")) and 7 <= now.hour <= 9 or bool(os.environ.get("USR_FORCE"))
today = now.strftime("%Y-%m-%d")
th = [int(v) for v in os.environ.get("NTFY_REACH", "6,8,10,12").split(",") if v.strip().isdigit()]
mn = int(os.environ.get("NTFY_CAND_MIN", "11"))
cand = []
if morning and os.environ.get("NTFY_CAND", "true") != "false":
    days = {today, (now + timedelta(days=1)).strftime("%Y-%m-%d")}
    for x in new.get("stat", []):
        if len(x) > 6 and x[2] > mn and x[3] and x[3][:10] in days:
            pot = f" · потенциал {round(x[7]*100)}%" if len(x) > 7 and x[7] is not None else ""
            odd = f" · коеф. Х {x[5]}" if x[5] else ""
            d = "днес" if x[3][:10] == today else "утре"
            cand.append((-x[2], f"{x[0]} ({x[1]}): {x[2]} мача без Х · {d} {x[3][11:16]} {x[4]} срещу {x[6]}{pot}{odd}"))
    cand.sort()
prev = {x[0]: x[2] for x in (old or {}).get("stat", [])}
seen = {(x[1], x[3]) for x in (old or {}).get("broken", [])}
for chat, v in U.items():
    own = {t.lower() for t in v["t"]}
    amt = {k.lower(): a for k, a in v.get("a", {}).items()}
    if morning:
        rows = []
        for t, lst in new.get("upc", {}).items():
            if t.lower() in own and lst and lst[0][0][:10] == today:
                u = lst[0]; s = st.get(t) or []
                pot = f" · потенциал {round(u[3]*100)}%" if u[3] is not None else ""
                odd = f" · коеф. Х {s[5]}" if len(s) > 5 and s[5] else ""
                strk = f" · серия {s[2]}" if len(s) > 2 else ""
                rows.append((u[0][11:16], f"{u[0][11:16]} {t} {'дома срещу' if u[1] else 'гостува на'} {u[2]}{strk}{pot}{odd}{push.staked(amt, t)}"))
        if rows:
            rows.sort(); out(chat, "Днес играят твои отбори", "\n\n".join(r[1] for r in rows))
        if cand:
            out(chat, f"Кандидати: серия без Х над {mn}", "\n\n".join(r[1] for r in cand[:15]))
    if old is None:
        continue
    rr = []
    for x in new.get("stat", []):
        t, s_ = x[0], x[2]
        if t.lower() in own and t in prev and s_ > prev[t]:
            if [q for q in th if prev[t] < q <= s_]:
                nxt = f" · следва {x[3][:10]} {x[4]} срещу {x[6]}" if len(x) > 6 and x[3] and x[6] else ""
                odd = f" · коеф. Х {x[5]}" if len(x) > 5 and x[5] else ""
                rr.append(f"{t} ({x[1]}): {s_} мача без Х{nxt}{odd}{push.staked(amt, t)}")
    if rr:
        out(chat, "Серия на твой отбор расте", "\n\n".join(rr[:15]))
    br = [x for x in new.get("broken", []) if (x[1], x[3]) not in seen and x[1].lower() in own]
    if br:
        out(chat, "Счупени серии без Х", "\n\n".join(f"★ {x[1]} ({x[2]}): Х след {x[3]} мача" for x in br[:15]))
