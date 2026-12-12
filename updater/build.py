"""Събира data/matches.json в data/site.json – всичко, което показва страницата."""
import json, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
sys.path.insert(0, str(Path(__file__).resolve().parent))
import calc

DATA = Path(__file__).resolve().parent.parent / "data"
TZ = ZoneInfo("Europe/Vienna")         # австрийско време (зимно UTC+1, лятно UTC+2)
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)

def days(iso): return (datetime.fromisoformat(iso.replace("Z", "+00:00")) - EPOCH).total_seconds() / 86400
def from_days(d): return EPOCH + timedelta(days=d)
def local(d): return from_days(d).astimezone(TZ)
def r3(x): return None if x is None else round(x, 4)

def main(now=None):
    raw = json.loads((DATA / "matches.json").read_text())
    now = now or datetime.now(timezone.utc)
    ms = []
    for m in raw:
        if m["status"] not in ("FINISHED", "SCHEDULED"):
            continue
        ms.append({**m, "date": days(m["date"])})
    T = calc.build_teams(ms)
    now_d = (now - EPOCH).total_seconds() / 86400
    rec = {}
    for m in ms:
        if m["status"] == "FINISHED" and m.get("hg") is not None and m.get("ag") is not None:
            for t, f, g in ((m["home"], m["hg"], m["ag"]), (m["away"], m["ag"], m["hg"])):
                r = rec.setdefault(t, [0, 0, 0, 0])      # победи, загуби, вкарани, допуснати
                r[0] += f > g; r[1] += f < g; r[2] += f; r[3] += g
    stat, teams, last5, upc = [], [], {}, {}
    for t, d in sorted(T.items()):
        nxt = next((u for u in d["upcoming"] if u[0] > now_d - 2 / 24), None)     # [0] = дата
        if nxt:
            date, home, opp, mraw = nxt
            od = mraw.get("odds") or {}
            v = calc.team_view(T, t, opp if opp in T else None, (od.get("h"), od.get("d"), od.get("a")) if od else None)
            row = [t, d["league"], d["streak"], local(date).strftime("%Y-%m-%dT%H:%M"), "Дома" if home else "Гости",
                   od.get("d"), opp, r3(v["potential"]), r3(d["fair_odds"])]
        else:
            v = calc.team_view(T, t)
            row = [t, d["league"], d["streak"], None, "", None, "", r3(v["potential"]), r3(d["fair_odds"])]
        def pot(u):
            o = u[3].get("odds") or {}
            vv = calc.team_view(T, t, u[2] if u[2] in T else None, (o.get("h"), o.get("d"), o.get("a")) if o else None)
            return r3(vv["potential"])
        upc[t] = [[local(u[0]).strftime("%Y-%m-%dT%H:%M"), 1 if u[1] else 0, u[2], pot(u)]
                  for u in sorted(d["upcoming"], key=lambda u: u[0]) if u[0] > now_d - 2 / 24][:40]
        stat.append(row); teams.append([t, d["league"], d["streak"], d["played"], d["draws"]] + rec.get(t, [0, 0, 0, 0]))
        l5 = []
        for date, gf, ga, home, opp in reversed(d["last5"]):
            l5.append(f'{local(date).strftime("%d.%m")} {"Д" if home else "Г"} {opp} {gf}:{ga}' + (" [Х]" if gf == ga else ""))
        last5[t] = l5
    # запис на потенциала преди всеки мач (за да се вижда след като мачът е изигран)
    try:
        ph = json.loads((DATA / "pot_hist.json").read_text(encoding="utf-8"))
    except Exception:
        ph = {}
    for t, d in T.items():
        nu = next((u for u in sorted(d["upcoming"], key=lambda u: u[0]) if u[0] > now_d), None)
        if nu and upc.get(t):
            k = local(nu[0]).strftime("%Y-%m-%dT%H:%M")
            e = next((x for x in upc[t] if x[0] == k), None)
            if e and e[3] is not None:
                h = ph.setdefault(t, {})
                h[k] = [e[2], e[1], e[3]]
                for old in sorted(h)[:-3]:
                    del h[old]
    (DATA / "pot_hist.json").write_text(json.dumps(ph, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    broken = [[local(date).strftime("%Y-%m-%dT00:00"), t, lg, n] for date, t, lg, n in calc.broken_streaks(ms, 5)][:500]
    lg = {}
    for m in raw:
        r = lg.setdefault(m["league"], dict(n=0, d=0, g=0, fr="9", to="0", up=0, tm=set()))
        r["tm"].add(m["home"]); r["tm"].add(m["away"])
        if m["status"] == "FINISHED" and m.get("hg") is not None and m.get("ag") is not None:
            r["n"] += 1; r["d"] += m["hg"] == m["ag"]; r["g"] += m["hg"] + m["ag"]
            r["fr"] = min(r["fr"], m["date"][:10]); r["to"] = max(r["to"], m["date"][:10])
        elif m.get("upcoming") and m["status"] not in ("NO_RESULT",):
            r["up"] += 1
    leagues = sorted(([k, v["n"], v["d"], round(100 * v["d"] / v["n"], 1), v["fr"], v["to"], v["up"], len(v["tm"]), round(v["g"] / v["n"], 2)]
                      for k, v in lg.items() if v["n"]), key=lambda x: -x[3])
    fin = [m for m in raw if m["status"] == "FINISHED" and m.get("hg") is not None and m.get("ag") is not None]
    fin.sort(key=lambda m: m["date"], reverse=True)
    recent = [[datetime.fromisoformat(m["date"].replace("Z", "+00:00")).astimezone(TZ).strftime("%Y-%m-%dT%H:%M"), m["league"], m["home"], m["away"], m["hg"], m["ag"]] for m in fin[:50]]
    recent_x = [[datetime.fromisoformat(m["date"].replace("Z", "+00:00")).astimezone(TZ).strftime("%Y-%m-%dT%H:%M"), m["league"], m["home"], m["away"], m["hg"], m["ag"]] for m in [q for q in fin if q["hg"] == q["ag"]][:50]]
    games = {}
    for m in sorted(fin, key=lambda m: m["date"]):
        d = datetime.fromisoformat(m["date"].replace("Z", "+00:00")).astimezone(TZ).strftime("%Y-%m-%d")
        games.setdefault(m["home"], []).append([d, 1, m["away"], m["hg"], m["ag"]])
        games.setdefault(m["away"], []).append([d, 0, m["home"], m["ag"], m["hg"]])
    games = {t: g[-50:][::-1] for t, g in games.items()}
    hist = None
    try:
        h = json.loads((DATA / "history.json").read_text(encoding="utf-8"))
        hist = dict(upd=h["upd"], seasons=h["seasons"], rows=h["rows"]) if h.get("rows") else None
    except Exception:
        pass
    site = dict(meta=dict(upd=now.astimezone(TZ).strftime("%d.%m.%Y %H:%M"), matches=len(ms), teams=len(T)),
                stat=stat, teams=teams, broken=broken, last5=last5, leagues=leagues, recent=recent, recent_x=recent_x, games=games, upc=upc, hist=hist, ph=ph)
    (DATA / "site.json").write_text(json.dumps(site, ensure_ascii=False, separators=(",", ":")))
    print("site.json:", len(stat), "отбора,", len(broken), "счупени серии")

if __name__ == "__main__":
    main()
