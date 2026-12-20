"""Абонати на Telegram бота: всеки пише на бота свой списък отбори (/teams А|Б|В) и получава известия само за тях.
Списъкът се пази КРИПТИРАН в data/subs.enc (ключ: тайната SUBS_KEY), защото хранилището е публично.
Само stdlib: PBKDF2 + HMAC-SHA256 в режим CTR + HMAC таг (encrypt-then-MAC)."""
import base64, difflib, hashlib, hmac, json, os, sys, urllib.parse, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import push

FILE = os.environ.get("SUBS_FILE", "data/subs.enc")
MAXT = 80

def _keys(pw, salt):
    k = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 100000, 64)
    return k[:32], k[32:]

def _ks(ek, nonce, n):
    out = b""; i = 0
    while len(out) < n:
        out += hmac.new(ek, nonce + i.to_bytes(8, "big"), hashlib.sha256).digest(); i += 1
    return out[:n]

def enc(obj, pw):
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()
    salt, nonce = os.urandom(16), os.urandom(16)
    ek, mk = _keys(pw, salt)
    ct = bytes(a ^ b for a, b in zip(raw, _ks(ek, nonce, len(raw))))
    tag = hmac.new(mk, salt + nonce + ct, hashlib.sha256).digest()
    return base64.b64encode(salt + nonce + ct + tag).decode()

def dec(txt, pw):
    b = base64.b64decode(txt)
    salt, nonce, ct, tag = b[:16], b[16:32], b[32:-32], b[-32:]
    ek, mk = _keys(pw, salt)
    if not hmac.compare_digest(tag, hmac.new(mk, salt + nonce + ct, hashlib.sha256).digest()):
        raise ValueError("грешен ключ или повреден файл")
    return json.loads(bytes(a ^ b for a, b in zip(ct, _ks(ek, nonce, len(ct)))).decode())

def key():
    return os.environ.get("SUBS_KEY", "").strip()

def load():
    try:
        return dec(open(FILE, encoding="utf-8").read().strip(), key())
    except FileNotFoundError:
        return {"off": 0, "u": {}}

def save(d):
    open(FILE, "w", encoding="utf-8").write(enc(d, key()))

def users():
    """{chat_id: {lower-case teams set}} без собствениците (те ползват NTFY_TEAMS)."""
    try:
        d = load()
    except Exception as e:
        print("абонати – не мога да прочета:", e); return {}
    own = set(push.owner_chats())
    return {c: v for c, v in d["u"].items() if c not in own and v.get("t")}

def tkey(chat, text):
    """Ключ за „вече изпратено“ без чат ID и отбор в явен вид (pre_sent.json е публичен)."""
    return hashlib.sha256((key() + "|" + chat + "|" + text).encode()).hexdigest()[:16]

HELP = ("Как работи:\n"
        "• /teams Отбор1~120|Отбор2~35.5 – записвам отборите (заменям стария списък); числото след ~ е колко е заложено на отбора (по желание)\n"
        "• /info – кога играят следващите ти срещи (серия, потенциал, коефициент, заложено)\n"
        "• /kandidati – отбори със серия без Х над 10 и техния следващ мач (/kandidati 12 за друг праг)\n"
        "• /teams – показвам списъка ти\n"
        "• /add Отбор – добавям; /remove Отбор – махам (спечелен отбор)\n"
        "• /stop – спирам известията\n\n"
        "Най-лесно: в приложението Моето → Моите залози → „Отбори за бота“ копира готовото съобщение. Постави го тук.\n"
        "Отговорът идва до ~30 мин. Ще получаваш известия за мачове на твоите отбори (около час преди мача), сутрешен списък и общите кандидати със серия над 10.")

def known():
    try:
        s = json.load(open("data/site.json", encoding="utf-8"))
    except Exception:
        return {}
    names = set(s.get("upc", {}).keys()) | {x[0] for x in s.get("stat", [])}
    return {n.lower(): n for n in names}

def info_text(teams, amt):
    """Следващите срещи на списък отбори (по време), със серия, потенциал, коефициент и заложена сума."""
    try:
        site = json.load(open("data/site.json", encoding="utf-8"))
    except Exception:
        return "Нямам данни в момента, опитай по-късно."
    upc = {k.lower(): (k, v) for k, v in site.get("upc", {}).items()}
    st = {x[0].lower(): x for x in site.get("stat", [])}
    rows, nomatch = [], []
    for t in teams:
        k = t.lower()
        name, lst = upc.get(k, (t, []))
        s_ = st.get(k) or []
        base = []
        if len(s_) > 2: base.append(f"серия {s_[2]} без Х")
        if lst:
            u = lst[0]
            when = f"{u[0][8:10]}.{u[0][5:7]} {u[0][11:16]}"
            line = f"{when} {name} {'дома срещу' if u[1] else 'гостува на'} {u[2]}"
            if u[3] is not None: base.append(f"потенциал {round(u[3]*100)}%")
            if len(s_) > 5 and s_[5]: base.append(f"коеф. Х {s_[5]}")
            a = amt.get(k) or amt.get(name.lower())
            if a: base.append(f"заложено {push.eur(a)}")
            rows.append((u[0], line + (" · " + " · ".join(base) if base else "")))
        else:
            a = amt.get(k)
            if a: base.append(f"заложено {push.eur(a)}")
            nomatch.append(f"{name}: няма обявен мач" + (" · " + " · ".join(base) if base else ""))
    rows.sort()
    out = [r[1] for r in rows] + nomatch
    return ("Следващи срещи на твоите отбори:\n" + "\n\n".join(out)) if out else "Нямаш записани отбори. Пиши /teams Отбор1|Отбор2"

def cand_text(n):
    """Отбори със серия без Х над n и обявен мач, най-дългите най-отгоре."""
    try:
        site = json.load(open("data/site.json", encoding="utf-8"))
    except Exception:
        return "Нямам данни в момента, опитай по-късно."
    rows = []
    for x in site.get("stat", []):
        if len(x) > 6 and x[2] > n and x[3]:
            pot = f" · потенциал {round(x[7]*100)}%" if len(x) > 7 and x[7] is not None else ""
            odd = f" · коеф. Х {x[5]}" if x[5] else ""
            rows.append((-x[2], x[3], f"{x[0]} ({x[1]}): {x[2]} мача без Х\n{x[3][8:10]}.{x[3][5:7]} {x[3][11:16]} {x[4]} срещу {x[6]}{pot}{odd}"))
    rows.sort()
    if not rows:
        return f"Няма отбори със серия над {n} и обявен мач."
    return f"Кандидати: серия без Х над {n} ({len(rows)}):\n\n" + "\n\n".join(r[2] for r in rows[:15]) + (f"\n\n…и още {len(rows)-15}. Пиши /kandidati {n+2} за по-дълги серии." if len(rows) > 15 else "")

def parse(arg):
    """-> [(име, сума или None)]; сумата е по желание: Отбор~383.77"""
    out = []
    for t in arg.replace("\n", "|").split("|"):
        n, _, a = t.strip().partition("~")
        n = n.strip()
        if not n:
            continue
        try:
            v = float(a.strip().replace(",", ".")) if a.strip() else None
        except ValueError:
            v = None
        out.append((n, v))
    return out

def resolve(pairs, kn):
    ok, warn, am = [], [], {}
    for n, v in pairs:
        pre = len(ok)
        if n.lower() in kn:
            ok.append(kn[n.lower()])
        else:
            m = difflib.get_close_matches(n.lower(), list(kn), n=1, cutoff=0.85)
            if m:
                ok.append(kn[m[0]]); warn.append(f"„{n}“ → {kn[m[0]]}")
            else:
                ok.append(n); warn.append(f"„{n}“ не го познавам (провери изписването)")
        if v is not None:
            am[ok[-1]] = v
    return list(dict.fromkeys(ok)), warn, am

OWNER_CMDS = ("/zalozi", "/spechelen", "/zagubil", "/chaka", "/iztrii", "/zalog")
OWNER_HELP = ("\n\nЗалози (само за теб, пишат се в приложението след синхронизация):\n"
              "• /zalozi – активните ти залози\n"
              "• /zalog Отбор сума коеф – нов залог или следваща стъпка (/zalog Отбор коеф = следващият залог по множителя)\n"
              "• /spechelen Отбор · /zagubil Отбор · /chaka Отбор – смяна на статуса\n"
              "• /iztrii Отбор – маха отбора от залозите")

def handle(d, chat, text, kn, uid=0):
    u = d["u"].get(chat, {"t": []})
    t = text.strip()
    cmd, arg = "", t
    if t.startswith("/"):
        head, _, arg = t.partition(" ")
        if "\n" in head:
            head, _, rest = head.partition("\n"); arg = rest + ("\n" + arg if arg else "")
        cmd = head.split("@")[0].lower()
    elif "|" in t:
        cmd = "/teams"
    else:
        return HELP
    cur = u["t"]
    if cmd in OWNER_CMDS:
        if chat not in push.owner_chats():
            return "Тази команда е само за собственика на приложението."
        try:
            import botstate
            return botstate.apply(cmd, arg.strip(), uid)
        except ImportError:
            return "Липсва библиотеката за криптиране на сървъра."
    if cmd in ("/info", "/matches"):
        if cur:
            return info_text(cur, {k.lower(): a for k, a in u.get("a", {}).items()})
        if chat in push.owner_chats():
            names, amt = push.parse_teams(os.environ.get("NTFY_TEAMS", ""))
            return info_text(sorted(names), amt)
        return "Още нямаш записани отбори. Пиши /teams Отбор1|Отбор2"
    if cmd in ("/kandidati", "/candidates", "/k"):
        try:
            n = int(arg.strip()) if arg.strip() else int(os.environ.get("NTFY_CAND_MIN", "10"))
        except ValueError:
            n = 10
        return cand_text(max(0, min(n, 40)))
    if cmd in ("/start", "/help"):
        return "Здравей! Аз съм ботът на Footy Radar.\n\n" + HELP + (OWNER_HELP if chat in push.owner_chats() else "")
    if cmd == "/stop":
        d["u"].pop(chat, None)
        return "Спрях известията и изтрих списъка ти. За да ги пуснеш пак: /teams Отбор1|Отбор2"
    if cmd == "/teams" and not arg.strip():
        a = u.get("a", {})
        return ("Твоите отбори (" + str(len(cur)) + "):\n" + "\n".join(c + (f" · заложено {push.eur(a[c])}" if c in a else "") for c in cur)) if cur else "Още нямаш записани отбори. Пиши /teams Отбор1|Отбор2"
    if cmd in ("/teams", "/add", "/remove"):
        names, warn, am = resolve(parse(arg), kn)
        if not names:
            return "Не разпознах отбори. Пример: /teams Real Madrid CF|FC Barcelona"
        cura = dict(u.get("a", {}))
        if cmd == "/teams": new = names; cura = am
        elif cmd == "/add": new = list(dict.fromkeys(cur + names)); cura.update(am)
        else:
            rm = {n.lower() for n in names}; new = [x for x in cur if x.lower() not in rm]
            cura = {k: a for k, a in cura.items() if k.lower() not in rm}
        if len(new) > MAXT:
            return f"Най-много {MAXT} отбора."
        u["t"] = new; u["a"] = {k: a for k, a in cura.items() if k in new}
        d["u"][chat] = u
        if not new:
            d["u"].pop(chat, None)
        msg = f"Записах {len(new)} отбора." if cmd != "/remove" else f"Готово, остават {len(new)} отбора."
        if warn: msg += "\n⚠ " + "\n⚠ ".join(warn[:10])
        return msg
    return HELP

def poll():
    if not (key() and push.tg_token()):
        print("абонати: няма SUBS_KEY или Telegram токен – пропускам"); return False
    d = load(); before = json.dumps(d, sort_keys=True)
    url = f"{push.api()}/bot{push.tg_token()}/getUpdates?" + urllib.parse.urlencode({"offset": d.get("off", 0), "timeout": 0})
    try:
        r = json.loads(urllib.request.urlopen(url, timeout=25).read())
    except Exception as e:
        print("getUpdates грешка:", type(e).__name__); return False
    if d.get("cm") != 2:
        try:
            cmds = [("info", "Следващи срещи на моите отбори"), ("kandidati", "Отбори със серия без Х над 10"), ("teams", "Моите отбори"),
                    ("add", "Добави отбор"), ("remove", "Махни отбор"), ("stop", "Спри известията"), ("help", "Помощ")]
            own = [("zalozi", "Моите залози"), ("zalog", "Нов залог: отбор сума коеф"), ("spechelen", "Отборът е спечелен"),
                   ("zagubil", "Отборът е загубен"), ("chaka", "Отборът чака мач"), ("iztrii", "Изтрий отбор от залозите")]
            def setc(lst, scope=None):
                f = {"commands": json.dumps([{"command": c, "description": t} for c, t in lst], ensure_ascii=False)}
                if scope: f["scope"] = json.dumps(scope)
                urllib.request.urlopen(urllib.request.Request(f"{push.api()}/bot{push.tg_token()}/setMyCommands", data=urllib.parse.urlencode(f).encode()), timeout=20).read()
            setc(cmds)
            for c in push.owner_chats():
                setc(own + cmds, {"type": "chat", "chat_id": int(c)})
            d["cm"] = 2
        except Exception as e:
            print("setMyCommands грешка:", type(e).__name__)
    kn = known(); n = 0
    for up in r.get("result", []):
        d["off"] = max(d.get("off", 0), up["update_id"] + 1)
        m = up.get("message") or {}
        if not m.get("text") or (m.get("chat") or {}).get("type") != "private":
            continue
        chat = str(m["chat"]["id"]); n += 1
        reply = handle(d, chat, m["text"], kn, up["update_id"])
        if reply:
            push.tg_send(chat, reply, kb="owner" if chat in push.owner_chats() else True)
    print("съобщения към бота:", n, "· абонати:", len(d["u"]))
    if json.dumps(d, sort_keys=True) != before:
        save(d); return True
    return False

if __name__ == "__main__":
    poll()
