"""Управление на залозите от Telegram (само за собственика). Работи върху криптираното синхронизирано копие
sync/<хеш>.json – същото, което ползва приложението (AES-GCM, PBKDF2-SHA256 150000). Парола: тайната SYNC_PASS.
Приложението вижда промяната при следващата синхронизация. Преди запис старата версия се пази в sync/<хеш>.prev.json."""
import base64, hashlib, json, os, sys, time, urllib.error, urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

WON, LOST, WAIT = "Спечелен", "Загубен", "Чака"

def api():
    return os.environ.get("GH_API", "https://api.github.com")

def repo():
    return os.environ.get("GITHUB_REPOSITORY", "footyradar/serii-bez-x")

def passw():
    return os.environ.get("SYNC_PASS", "")

def enabled():
    return bool(passw() and os.environ.get("GITHUB_TOKEN"))

def path(p=None):
    h = hashlib.sha256(("serii:" + (p or passw())).encode()).hexdigest()[:16]
    return f"sync/{h}.json"

def _key(salt):
    return PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=150000).derive(passw().encode())

def dec(doc):
    return json.loads(AESGCM(_key(base64.b64decode(doc["s"]))).decrypt(base64.b64decode(doc["i"]), base64.b64decode(doc["c"]), None).decode())

def enc(obj):
    salt, iv = os.urandom(16), os.urandom(12)
    ct = AESGCM(_key(salt)).encrypt(iv, json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode(), None)
    b = lambda x: base64.b64encode(x).decode()
    return json.dumps({"v": 1, "ts": obj["ts"], "s": b(salt), "i": b(iv), "c": b(ct)}, separators=(",", ":"))

def _req(method, p, body=None):
    r = urllib.request.Request(f"{api()}/repos/{repo()}/contents/{p}", method=method,
                               data=json.dumps(body).encode() if body else None,
                               headers={"Authorization": "Bearer " + os.environ["GITHUB_TOKEN"], "Accept": "application/vnd.github+json"})
    return json.loads(urllib.request.urlopen(r, timeout=30).read())

def get():
    try:
        j = _req("GET", path())
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    txt = base64.b64decode(j["content"]).decode()
    return j["sha"], txt, json.loads(txt)

def put(p, txt, sha, msg):
    b = {"message": msg, "content": base64.b64encode(txt.encode()).decode()}
    if sha: b["sha"] = sha
    _req("PUT", p, b)

def today():
    return datetime.now(ZoneInfo("Europe/Vienna")).strftime("%Y-%m-%d")

def r2(n):
    return round(n * 100 + 1e-9) / 100

def eur(v):
    return f"{v:,.2f}".replace(",", " ").replace(".", ",") + " €"

# ---- логика, огледална на приложението (index.html) ----
def next_stake(s, x):
    return r2(x[3] * (s.get("mult") or 1.8))

def log_set(s, t, st):
    for e in reversed(s.get("log") or []):
        if e[1] == t:
            e[5] = st; break

def log_add(s, t, a, o, k):
    if s.get("log") is None:
        s["log"] = [["", x[0], x[3], x[4], x[9] or 1, x[8]] for x in s["bets"] if x[8] != WON]
    s["log"].append([today(), t, a, o, k, WAIT])

def ser_start(s, t, end, k):
    es = [l for l in (s.get("log") or []) if l[1] == t and (not l[0] or not end or l[0] <= end)][-max(1, k or 1):]
    z = sorted(l[0] for l in es if l[0])
    return z[0] if z else ""

def set_status(s, x, st):
    was = x[8]
    if st == WON and was != WON:
        s.setdefault("hist", []).append([x[0], today(), r2(x[7]), r2(x[3] * x[4] - x[7]), x[9] or 1, ser_start(s, x[0], today(), x[9] or 1), x[3]])
    if was == WON and st != WON:
        h = s.get("hist") or []
        for k in range(len(h) - 1, -1, -1):
            if h[k][0] == x[0]:
                del h[k]; break
    x[8] = st
    log_set(s, x[0], st)
    x[11] = next_stake(s, x) if st == LOST else None

def place_bet(s, name, league, streak, a, o):
    x = next((z for z in s["bets"] if z[0].lower() == name.lower()), None)
    if x:
        if x[8] == WON:
            r = s.setdefault("real", {"st": 0, "pf": 0})
            r["st"] = r2(r["st"] + x[7]); r["pf"] = r2(r["pf"] + x[3] * x[4] - x[7])
            x[2] = a; x[9] = 1
        else:
            x[2] = r2(x[2] + a); x[9] = (x[9] or 0) + 1
        x[7] = x[2]; x[3] = a; x[4] = o; x[8] = WAIT; x[11] = None
        log_add(s, x[0], a, o, x[9])
    else:
        s["bets"].append([name, league, a, a, o, None, None, a, WAIT, 1, streak, None, None])
        log_add(s, name, a, o, 1)

# ---- команди ----
def find(s, q):
    q = q.strip().lower()
    ex = [x for x in s["bets"] if x[0].lower() == q]
    if ex: return ex[0], None
    part = [x for x in s["bets"] if q and q in x[0].lower()]
    if len(part) == 1: return part[0], None
    if len(part) > 1: return None, "Кой от тях: " + ", ".join(x[0] for x in part[:6])
    return None, f"Нямам такъв отбор в залозите: {q}"

def known_team(q):
    try:
        site = json.load(open("data/site.json", encoding="utf-8"))
    except Exception:
        return None
    rows = site.get("teams", [])
    ql = q.strip().lower()
    ex = [r for r in rows if r[0].lower() == ql] or [r for r in rows if ql and ql in r[0].lower()]
    return ex[0] if len(ex) == 1 else None

def num(t):
    return float(t.replace(",", "."))

def line(x):
    return f"{x[0]} · {x[8]} · стъпка {x[9] or 1} · заложено {eur(x[7])}" + (f" · следващ залог {eur(x[11])}" if x[8] == LOST and x[11] else "")

def command(s, cmd, arg):
    """-> (отговор, променено?)"""
    if cmd == "/zalozi":
        act = [x for x in s["bets"] if x[8] != WON]
        return ("Твоите залози (" + str(len(act)) + "):\n\n" + "\n\n".join(line(x) for x in act)) if act else "Няма активни залози.", False
    if cmd in ("/spechelen", "/zagubil", "/chaka"):
        x, err = find(s, arg)
        if err: return err, False
        st = {"/spechelen": WON, "/zagubil": LOST, "/chaka": WAIT}[cmd]
        if x[8] == st: return f"{x[0]} вече е „{st}“.", False
        set_status(s, x, st)
        extra = f"\nСледващ залог по множителя: {eur(x[11])}" if st == LOST else (f"\nЧиста печалба: {eur(x[3]*x[4]-x[7])}" if st == WON else "")
        return f"Готово: {line(x)}{extra}", True
    if cmd == "/iztrii":
        x, err = find(s, arg)
        if err: return err, False
        s["bets"].remove(x)
        return f"Изтрих {x[0]} от залозите.", True
    if cmd == "/zalog":
        tok = arg.split()
        nums = []
        while tok and len(nums) < 2:
            try: nums.insert(0, num(tok[-1])); tok.pop()
            except ValueError: break
        name = " ".join(tok).strip()
        if not name: return "Пример: /zalog Marseille 167 3.2 (отбор, сума, коефициент)", False
        x, _ = find(s, name)
        league, streak = "", None
        if x:
            name = x[0]
        else:
            k = known_team(name)
            if not k: return f"Не познавам отбора „{name}“. Пиши името както е на сайта.", False
            name, league, streak = k[0], k[1], k[2]
        if len(nums) == 2: a, o = nums
        elif len(nums) == 1 and x and x[8] == LOST: a, o = (x[11] or next_stake(s, x)), nums[0]
        elif not nums and x and x[8] == LOST: a, o = (x[11] or next_stake(s, x)), x[4]
        else: return "Пример: /zalog Marseille 167 3.2 (отбор, сума, коефициент)", False
        if not (a > 0 and o > 1): return "Сумата трябва да е над 0, а коефициентът над 1.", False
        place_bet(s, name, league, streak, r2(a), o)
        x = next(z for z in s["bets"] if z[0] == name)
        return f"Записах залог {eur(a)} при коеф. {o}.\n{line(x)}", True
    return "", False

def apply(cmd, arg, uid):
    """Прилага команда върху облачното копие. -> отговор за Telegram."""
    if not passw():
        return "Ботът не вижда тайната SYNC_PASS (празна е или липсва). Провери в GitHub: Settings → Secrets and variables → Actions → Repository secrets, име точно SYNC_PASS."
    if not os.environ.get("GITHUB_TOKEN"):
        return "Липсва GITHUB_TOKEN в задачата „Отговори на бота“."
    for attempt in range(3):
        try:
            g = get()
            if not g:
                return (f"Не намирам синхронизираното копие (търся {path()}).\n"
                        "Най-често паролата в SYNC_PASS не съвпада буква по буква с тази в приложението. "
                        "В приложението (Синхронизация) пише кой файл ползва: двата файла трябва да са еднакви.")
            sha, txt, doc = g
            s = dec(doc)
        except Exception as e:
            return "Не мога да прочета копието (проверявай SYNC_PASS)." if type(e).__name__ == "InvalidTag" else f"Грешка при четене: {type(e).__name__}"
        if uid and (s.get("botlast") or 0) >= uid:
            return ""                                           # вече приложена команда (повторна обработка)
        reply, changed = command(s, cmd, arg)
        if not changed:
            return reply
        s["ts"] = int(time.time() * 1000)
        if uid: s["botlast"] = uid
        try:
            put(path().replace(".json", ".prev.json"), txt, None if not _exists(path().replace(".json", ".prev.json")) else _exists(path().replace(".json", ".prev.json")), "sync: предишна версия")
            put(path(), enc(s), sha, "sync (бот)")
            return reply + "\nПриложението ще го покаже след синхронизация."
        except urllib.error.HTTPError as e:
            if e.code in (409, 422) and attempt < 2:
                time.sleep(2); continue
            return f"Не успях да запиша (GitHub {e.code}). Опитай пак."
        except Exception as e:
            return f"Не успях да запиша: {type(e).__name__}"
    return "Не успях да запиша, опитай пак."

def _exists(p):
    try:
        return _req("GET", p)["sha"]
    except Exception:
        return None
