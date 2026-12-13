"""Известие около час преди мач на твои отбори (пуска се на всеки 30 мин.). Ползва NTFY_TOPIC и NTFY_TEAMS."""
import json, os, sys, urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

def hdr(t):
    """Заглавие с кирилица в HTTP заглавка (RFC 2047)."""
    import base64
    return "=?UTF-8?B?" + base64.b64encode(t.encode("utf-8")).decode() + "?="

topic = os.environ.get("NTFY_TOPIC", "").strip()
own = {t.strip().lower() for t in os.environ.get("NTFY_TEAMS", "").split("|") if t.strip()}
if not topic or not own:
    print("няма NTFY_TOPIC или NTFY_TEAMS – нищо за правене"); sys.exit(0)
tz = ZoneInfo("Europe/Vienna")
now = datetime.fromisoformat(os.environ["PRE_NOW"]).replace(tzinfo=tz) if os.environ.get("PRE_NOW") else datetime.now(tz)
LO, HI = timedelta(minutes=40), timedelta(minutes=100)       # известие 40-100 мин. преди началото
site = json.load(open("data/site.json", encoding="utf-8"))
st = {x[0]: x for x in site.get("stat", [])}
mp = {(e[2], e[3], e[0][:10]): e for e in site.get("mp", [])}
try:
    sent = json.load(open("data/pre_sent.json", encoding="utf-8"))
except Exception:
    sent = {}
cut = (now - timedelta(days=3)).strftime("%Y-%m-%d")
sent = {k: v for k, v in sent.items() if v >= cut}
rows = []
for t, lst in site.get("upc", {}).items():
    if t.lower() not in own or not lst:
        continue
    u = lst[0]
    ko = datetime.fromisoformat(u[0]).replace(tzinfo=tz)
    key = f"{t}|{u[0]}"
    if not LO <= ko - now <= HI or key in sent:
        continue
    s = st.get(t) or []
    parts = [f"{u[0][11:16]} {t} {'дома срещу' if u[1] else 'гостува на'} {u[2]}"]
    if len(s) > 2: parts.append(f"серия {s[2]} без Х")
    if u[3] is not None: parts.append(f"потенциал {round(u[3] * 100)}%")
    if len(s) > 5 and s[5]: parts.append(f"коеф. Х {s[5]}")
    h, a = (t, u[2]) if u[1] else (u[2], t)
    e = mp.get((h, a, u[0][:10]))
    if e: parts.append(f"модел за Х {round(e[4][1] * 100)}%")
    rows.append((key, " · ".join(parts)))
print("известия:", len(rows))
if rows:
    body = "\n".join(r[1] for r in rows)
    if os.environ.get("PRE_DRY"):
        print(body)
    else:
        urllib.request.urlopen(urllib.request.Request("https://ntfy.sh/" + topic, data=body.encode("utf-8"),
            headers={"Title": hdr("Скоро мач на твой отбор"), "Priority": "high"}), timeout=20).read()
        print("изпратено")
    for k, _ in rows:
        sent[k] = now.strftime("%Y-%m-%d")
    json.dump(sent, open("data/pre_sent.json", "w", encoding="utf-8"), ensure_ascii=False, indent=0)
