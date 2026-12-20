"""Известие около час преди мач на твои отбори (пуска се на всеки 30 мин.). Ползва NTFY_TOPIC и NTFY_TEAMS."""
import json, os, sys, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import push
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

def hdr(t):
    """Заглавие с кирилица в HTTP заглавка (RFC 2047)."""
    import base64
    return "=?UTF-8?B?" + base64.b64encode(t.encode("utf-8")).decode() + "?="

own, amt = push.parse_teams(os.environ.get("NTFY_TEAMS", ""))
tz = ZoneInfo("Europe/Vienna")
now = datetime.fromisoformat(os.environ["PRE_NOW"]).replace(tzinfo=tz) if os.environ.get("PRE_NOW") else datetime.now(tz)
LO, HI = timedelta(minutes=40), timedelta(minutes=100)       # известие 40-100 мин. преди началото
try:
    import subs                                              # списъците се обновяват от botpoll.yml (на ~10 мин.)
except Exception as e:
    print("абонати – грешка:", type(e).__name__, e)
site = json.load(open("data/site.json", encoding="utf-8"))
st = {x[0]: x for x in site.get("stat", [])}
mp = {(e[2], e[3], e[0][:10]): e for e in site.get("mp", [])}
try:
    sent = json.load(open("data/pre_sent.json", encoding="utf-8"))
except Exception:
    sent = {}
cut = (now - timedelta(days=3)).strftime("%Y-%m-%d")
sent = {k: v for k, v in sent.items() if v >= cut}

def rows_for(teams, who="", amt={}):
    rows = []
    for t, lst in site.get("upc", {}).items():
        if t.lower() not in teams or not lst:
            continue
        u = lst[0]
        ko = datetime.fromisoformat(u[0]).replace(tzinfo=tz)
        key = subs.tkey(who, f"{t}|{u[0]}") if who else f"{t}|{u[0]}"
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
        parts_s = " · ".join(parts) + push.staked(amt, t)
        rows.append((key, parts_s))
    return rows

dry = bool(os.environ.get("PRE_DRY"))
stamp = now.strftime("%Y-%m-%d")
if push.configured() and own:
    rows = rows_for(own, "", amt)
    print("известия:", len(rows))
    if rows:
        body = "\n\n".join(r[1] for r in rows)
        if dry:
            print(body)
        else:
            push.send("Скоро мач на твой отбор", body, "high"); print("изпратено")
        for k, _ in rows:
            sent[k] = stamp
else:
    print("собственик: няма канал или NTFY_TEAMS")
try:
    if push.tg_token():
        for chat, v in subs.users().items():
            rows = rows_for({x.lower() for x in v["t"]}, chat, {k.lower(): a for k, a in v.get("a", {}).items()})
            if not rows:
                continue
            body = "\n\n".join(r[1] for r in rows)
            if dry:
                print("абонат", subs.tkey(chat, "")[:4], "->", body)
            else:
                push.tg_send(chat, "Скоро мач на твой отбор\n" + body)
            for k, _ in rows:
                sent[k] = stamp
except Exception as e:
    print("известия за абонати – грешка:", type(e).__name__)
json.dump(sent, open("data/pre_sent.json", "w", encoding="utf-8"), ensure_ascii=False, indent=0)
