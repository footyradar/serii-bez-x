"""Седмично обобщение (неделя вечер, 17-20 ч. във Виена, само при планирано пускане): спечелени отбори, залози,
нето и какво предстои. Чете криптираното синхронизирано копие (SYNC_PASS). NTFY_WEEKLY=false го изключва."""
import json, os, sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import push

def week_text(s, today):
    bets, hist, log = s.get("bets", []), s.get("hist") or [], s.get("log") or []
    lo = (datetime.strptime(today, "%Y-%m-%d") - timedelta(days=6)).strftime("%Y-%m-%d")
    won = [h for h in hist if lo <= (h[1] or "") <= today]
    steps = [l for l in log if l[0] and lo <= l[0] <= today]
    net = sum(h[3] for h in won)
    act = [x for x in bets if x[8] != "Спечелен"]
    lost = [x for x in act if x[8] == "Загубен"]
    out = ["Обобщение за седмицата (" + lo[8:] + "." + lo[5:7] + " – " + today[8:] + "." + today[5:7] + ")", ""]
    out.append(f"Спечелени отбори: {len(won)}" + (f" · нето {push.eur(net)}" if won else ""))
    for h in won[:8]:
        out.append(f"  • {h[0]} – {h[4]} стъпки, заложено {push.eur(h[2])}, нето {push.eur(h[3])}")
    out.append(f"Нови залози тази седмица: {len(steps)} на обща стойност {push.eur(sum((l[2] or 0) for l in steps))}")
    out += ["", f"Активни отбори: {len(act)} (загубени {len(lost)}, чакат {len(act) - len(lost)})",
            f"Заложено в тях: {push.eur(sum(x[7] or 0 for x in act))}"]
    need = sum((x[11] or 0) for x in lost)
    if lost:
        out.append(f"Нужни за следващите залози на загубените: {push.eur(need)}")
    return "\n".join(out)

if __name__ == "__main__":
    now = datetime.now(ZoneInfo("Europe/Vienna"))
    force = os.environ.get("WEEKLY_FORCE") == "true"
    if not force and (os.environ.get("GITHUB_EVENT_NAME") != "schedule" or now.weekday() != 6 or not 17 <= now.hour <= 20):
        sys.exit(0)
    if os.environ.get("NTFY_WEEKLY", "true") == "false" or not push.configured():
        sys.exit(0)
    try:
        import botstate
        f = botstate.path()
        s = botstate.dec(json.load(open(f, encoding="utf-8")))
    except Exception as e:
        print("седмично обобщение: няма достъп до синхронизираното копие (%s)" % type(e).__name__); sys.exit(0)
    txt = week_text(s, now.strftime("%Y-%m-%d"))
    push.send("Footy Radar – седмица", txt)
    print("седмичното обобщение е изпратено")
