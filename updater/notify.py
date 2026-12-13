"""Изпраща известие през ntfy.sh за серии, които току-що са счупени с Х. Ползва NTFY_TOPIC (по желание)."""
import json, os, sys, urllib.request

def hdr(t):
    """Заглавие с кирилица в HTTP заглавка (RFC 2047)."""
    import base64
    return "=?UTF-8?B?" + base64.b64encode(t.encode("utf-8")).decode() + "?="

MIN = int(os.environ.get("NTFY_MIN", "7"))
topic = os.environ.get("NTFY_TOPIC", "").strip()
if not topic:
    print("NTFY_TOPIC не е зададен – без известия"); sys.exit(0)
if os.environ.get("NTFY_TEST") == "true":
    raw = os.environ.get("NTFY_TOPIC", "")
    print("диагностика: дължина на темата", len(topic), "(в секрета", len(raw), "знака); интервали/нови редове:", raw != raw.strip() or any(c.isspace() for c in raw),
          "; само малки латински букви, цифри и тире:", all(c.islower() or c.isdigit() or c == "-" for c in topic if c.isascii()) and topic.isascii())
    req = urllib.request.Request("https://ntfy.sh/" + topic, data="Тест: известията работят.".encode("utf-8"), headers={"Title": "Test", "Priority": "high"})
    r = urllib.request.urlopen(req, timeout=20); print("ntfy отговор:", r.status, r.read(120).decode("utf-8", "ignore")[:0]); print("пробното известие е изпратено"); sys.exit(0)
def digest():
    """Сутрешно известие (само при планираното пускане, между 7 и 9 ч. във Виена): кои твои отбори играят днес."""
    if os.environ.get("GITHUB_EVENT_NAME") != "schedule" or os.environ.get("NTFY_DAILY", "true") == "false":
        return
    from datetime import datetime
    from zoneinfo import ZoneInfo
    now = datetime.now(ZoneInfo("Europe/Vienna"))
    if not 7 <= now.hour <= 9:
        return
    own = {t.strip().lower() for t in os.environ.get("NTFY_TEAMS", "").split("|") if t.strip()}
    if not own:
        return
    site = json.load(open("data/site.json", encoding="utf-8"))
    today = now.strftime("%Y-%m-%d")
    st = {x[0]: x for x in site.get("stat", [])}
    rows = []
    for t, lst in site.get("upc", {}).items():
        if t.lower() in own and lst and lst[0][0][:10] == today:
            u = lst[0]; s = st.get(t) or []
            pot = f" · потенциал {round(u[3]*100)}%" if u[3] is not None else ""
            odd = f" · коеф. Х {s[5]}" if len(s) > 5 and s[5] else ""
            strk = f" · серия {s[2]}" if len(s) > 2 else ""
            hh = u[0][11:16]          # времената в site.json вече са австрийски
            rows.append((hh, f"{hh} {t} {'дома срещу' if u[1] else 'гостува на'} {u[2]}{strk}{pot}{odd}"))
    print("днес играят твои отбори:", len(rows))
    if rows:
        rows.sort()
        req = urllib.request.Request("https://ntfy.sh/" + topic, data="\n".join(r[1] for r in rows).encode("utf-8"),
                                     headers={"Title": hdr("Днес играят твои отбори"), "Priority": "default"})
        urllib.request.urlopen(req, timeout=20).read(); print("сутрешното известие е изпратено")
try:
    digest()
except Exception as e:
    print("сутрешно известие – грешка:", e)
try:
    old = json.load(open(sys.argv[1], encoding="utf-8"))
except Exception:
    print("няма стар файл – без известия (първо пускане)"); sys.exit(0)
new = json.load(open("data/site.json", encoding="utf-8"))
own = {t.strip().lower() for t in os.environ.get("NTFY_TEAMS", "").split("|") if t.strip()}
def reach():
    """Известие, когато серия без Х стигне праг: за твоите отбори 6/8/10/12, за останалите 10/12/15."""
    th_own = [int(v) for v in os.environ.get("NTFY_REACH", "6,8,10,12").split(",") if v.strip().isdigit()]
    th_all = [int(v) for v in os.environ.get("NTFY_REACH_ALL", "10,12,15").split(",") if v.strip().isdigit()]
    prev = {x[0]: x[2] for x in old.get("stat", [])}
    rows = []
    for x in new.get("stat", []):
        t, st_ = x[0], x[2]
        if t not in prev or st_ <= prev[t]:
            continue
        mine = t.lower() in own
        hit = [v for v in (th_own if mine else th_all) if prev[t] < v <= st_]
        if not hit:
            continue
        nxt = f" · следва {x[3][:10]} {x[4]} срещу {x[6]}" if len(x) > 6 and x[3] and x[6] else ""
        odd = f" · коеф. Х {x[5]}" if len(x) > 5 and x[5] else ""
        rows.append((not mine, -st_, ("★ " if mine else "") + f"{t} ({x[1]}): {st_} мача без Х{nxt}{odd}"))
    rows.sort()
    print("серии, стигнали праг:", len(rows))
    if rows:
        urllib.request.urlopen(urllib.request.Request("https://ntfy.sh/" + topic, data="\n".join(r[2] for r in rows[:15]).encode("utf-8"),
            headers={"Title": hdr("Серия без Х расте"), "Priority": "default"}), timeout=20).read()
try:
    reach()
except Exception as e:
    print("известие за праг – грешка:", e)
seen = {(x[1], x[3]) for x in old.get("broken", [])}      # отбор + дължина на серията (не зависи от датата/часовата зона)
own = {t.strip().lower() for t in os.environ.get("NTFY_TEAMS", "").split("|") if t.strip()}
fresh = [x for x in new.get("broken", []) if (x[1], x[3]) not in seen and (x[3] >= MIN or x[1].lower() in own)]
fresh.sort(key=lambda x: -x[3])
print("нови счупени серии:", len(fresh))
if not fresh:
    sys.exit(0)
body = "\n".join(("★ " if x[1].lower() in own else "") + f"{x[1]} ({x[2]}): Х след {x[3]} мача" for x in fresh[:15])
prio = "high" if any(x[1].lower() in own for x in fresh) else "default"
req = urllib.request.Request("https://ntfy.sh/" + topic, data=body.encode("utf-8"),
                             headers={"Title": "Draw streaks broken", "Priority": prio})
urllib.request.urlopen(req, timeout=20).read()
print("известието е изпратено")
