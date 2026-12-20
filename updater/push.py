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

def _tg(title, body):
    tok = os.environ["TELEGRAM_BOT_TOKEN"].strip()
    text = f"{title}\n{body}"[:4000]
    for cid in [c.strip() for c in os.environ["TELEGRAM_CHAT_ID"].split(",") if c.strip()]:
        data = urllib.parse.urlencode({"chat_id": cid, "text": text, "disable_web_page_preview": "true"}).encode()
        try:
            urllib.request.urlopen(urllib.request.Request(f"https://api.telegram.org/bot{tok}/sendMessage", data=data), timeout=20).read()
        except urllib.error.HTTPError as e:            # без URL в изхода (съдържа токена)
            print("Telegram грешка:", e.code, "- провери токена и чата")
        except Exception as e:
            print("Telegram грешка:", type(e).__name__)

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
