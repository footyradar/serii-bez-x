"""Изпраща известие по ntfy (NTFY_TOPIC) и/или Telegram (TELEGRAM_BOT_TOKEN + TELEGRAM_CHAT_ID, може няколко чата със запетая)."""
import base64, json, os, urllib.error, urllib.parse, urllib.request

def _hdr(t):
    return "=?UTF-8?B?" + base64.b64encode(t.encode("utf-8")).decode() + "?="

def ntfy_on():
    return bool(os.environ.get("NTFY_TOPIC", "").strip())

def tg_on():
    return bool(os.environ.get("TELEGRAM_BOT_TOKEN", "").strip() and os.environ.get("TELEGRAM_CHAT_ID", "").strip())

def configured():
    return ntfy_on() or tg_on()

def _ntfy(title, body, prio):
    req = urllib.request.Request("https://ntfy.sh/" + os.environ["NTFY_TOPIC"].strip(), data=body.encode("utf-8"),
                                 headers={"Title": _hdr(title), "Priority": prio})
    urllib.request.urlopen(req, timeout=20).read()

def api():
    return os.environ.get("TG_API", "https://api.telegram.org")

def tg_token():
    return os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()

def owner_chats():
    return [c.strip() for c in os.environ.get("TELEGRAM_CHAT_ID", "").split(",") if c.strip()]

KEYBOARD = {"keyboard": [[{"text": "/info"}, {"text": "/kandidati"}], [{"text": "/teams"}, {"text": "/help"}]],
            "resize_keyboard": True, "is_persistent": True}

KEYBOARD_OWNER = {"keyboard": [[{"text": "/zalozi"}, {"text": "/info"}, {"text": "/kandidati"}], [{"text": "/teams"}, {"text": "/help"}]],
                  "resize_keyboard": True, "is_persistent": True}

def tg_send(chat, text, kb=False):
    """Едно съобщение до един чат (kb=True: постоянни бутони под полето за писане). Грешките се печатат без URL (съдържа токена)."""
    f = {"chat_id": chat, "text": text[:4000], "disable_web_page_preview": "true"}
    if kb:
        f["reply_markup"] = json.dumps(KEYBOARD_OWNER if kb == "owner" else KEYBOARD)
    data = urllib.parse.urlencode(f).encode()
    try:
        urllib.request.urlopen(urllib.request.Request(f"{api()}/bot{tg_token()}/sendMessage", data=data), timeout=20).read()
        return True
    except urllib.error.HTTPError as e:
        print("Telegram грешка:", e.code, "- провери токена и чата")
    except Exception as e:
        print("Telegram грешка:", type(e).__name__)
    return False

def _tg(title, body):
    for cid in owner_chats():
        tg_send(cid, f"{title}\n{body}")

def send(title, body, prio="default"):
    sent = False
    if ntfy_on():
        try:
            _ntfy(title, body, prio); sent = True
        except Exception as e:
            print("ntfy грешка:", type(e).__name__)
    if tg_on():
        _tg(title, body); sent = True
    return sent

def parse_teams(raw):
    """"Отбор~383.77|Друг" -> ({малки букви}, {малки букви: заложена сума}). Сумата е по желание."""
    names, amt = set(), {}
    for t in str(raw).replace("\n", "|").split("|"):
        t = t.strip()
        if not t:
            continue
        n, _, a = t.partition("~")
        n = n.strip()
        if not n:
            continue
        names.add(n.lower())
        try:
            if a.strip():
                amt[n.lower()] = float(a.strip().replace(",", "."))
        except ValueError:
            pass
    return names, amt

def eur(v):
    return f"{v:,.2f}".replace(",", " ").replace(".", ",") + " €"

def staked(amt, team):
    v = amt.get(team.lower())
    return f" · заложено {eur(v)}" if v else ""


_OT = None

def owner_teams():
    """Отборите на собственика: от криптираното синхронизирано копие sync/<хеш>.json (парола SYNC_PASS),
    а ако това не стане – от тайната NTFY_TEAMS. Връща (малки букви, {малки букви: заложена сума})."""
    global _OT
    if _OT is not None:
        return _OT
    res = None
    if os.environ.get("SYNC_PASS"):
        try:
            import botstate
            f = botstate.path()
            if os.path.exists(f):
                s = botstate.dec(json.load(open(f, encoding="utf-8")))
                names, amt = set(), {}
                for x in s.get("bets", []):
                    if x[8] != botstate.WON:
                        names.add(x[0].lower())
                        if x[7]:
                            amt[x[0].lower()] = float(x[7])
                if names:
                    res = (names, amt)
                    print("отбори на собственика: от синхронизираното копие (%d)" % len(names))
        except Exception as e:
            print("синхронизираното копие не се чете (%s) – ползвам NTFY_TEAMS" % type(e).__name__)
    _OT = res or parse_teams(os.environ.get("NTFY_TEAMS", ""))
    return _OT
