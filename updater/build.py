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
    # прогнози за Х по мачове: записват се преди мача и се оценяват след него
    try:
        pl = json.loads((DATA / "pred_log.json").read_text(encoding="utf-8"))
    except Exception:
        pl = {}
    nowi = now.astimezone(TZ).strftime("%Y-%m-%dT%H:%M")
    lim8 = (now.astimezone(TZ) + timedelta(days=8)).strftime("%Y-%m-%dT%H:%M")
    for t, lst in upc.items():
        for e in lst:
            if e[1] == 1 and e[3] is not None and nowi < e[0] < lim8:
                pl[f"{t}|{e[2]}|{e[0][:10]}"] = [e[0], T[t]["league"], t, e[2], e[3], (pl.get(f"{t}|{e[2]}|{e[0][:10]}") or [0] * 7)[5], (pl.get(f"{t}|{e[2]}|{e[0][:10]}") or [0] * 7)[6]]
    fin = {}
    for m in ms:
        if m["status"] == "FINISHED" and m.get("hg") is not None and m.get("ag") is not None:
            fin.setdefault((m["home"], m["away"]), []).append((local(m["date"]).strftime("%Y-%m-%d"), m["hg"], m["ag"]))
    flag = DATA / "pred_retro.flag"
    if not flag.exists():
        # еднократно: ретроспективна оценка за последните 21 дни (само история + голове, без коефициенти)
        by_day = {}
        for m in ms:
            if m["status"] == "FINISHED" and m.get("hg") is not None and now_d - 21 <= m["date"] <= now_d:
                by_day.setdefault(int(m["date"]), []).append(m)
        for dd, lst in by_day.items():
            T0 = calc.build_teams([x for x in ms if x["date"] < dd])
            for m in lst:
                h, a_ = m["home"], m["away"]
                k = f"{h}|{a_}|{local(m['date']).strftime('%Y-%m-%d')}"
                if k in pl or h not in T0:
                    continue
                try:
                    p = calc.team_view(T0, h, a_ if a_ in T0 else None)["potential"]
                except Exception:
                    p = None
                if p is not None:
                    pl[k] = [local(m["date"]).strftime("%Y-%m-%dT%H:%M"), m["league"], h, a_, r3(p), "X" if m["hg"] == m["ag"] else "N", f'{m["hg"]}:{m["ag"]}', "R"]
        flag.write_text("done", encoding="utf-8")
    cut = (now.astimezone(TZ) - timedelta(days=60)).strftime("%Y-%m-%d")
    cut4 = (now.astimezone(TZ) - timedelta(days=4)).strftime("%Y-%m-%d")
    for k in list(pl):
        e = pl[k]
        if e[5] in (0, None, ""):
            d0 = datetime.strptime(e[0][:10], "%Y-%m-%d")
            r = next((x for x in fin.get((e[2], e[3]), []) if abs((datetime.strptime(x[0], "%Y-%m-%d") - d0).days) <= 2), None)
            if r:
                e[5] = "X" if r[1] == r[2] else "N"; e[6] = f"{r[1]}:{r[2]}"
            else:
                e[5] = None; e[6] = None
        if e[0][:10] < cut or (e[5] is None and e[0][:10] < cut4):
            del pl[k]
    (DATA / "pred_log.json").write_text(json.dumps(pl, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    pred = sorted(pl.values(), key=lambda e: e[0])
    # прогнози за изхода (1-Х-2, голове) по Poisson модел + коефициенти на букмейкърите
    from math import exp, factorial
    def stats(msl):
        LGx, TMx = {}, {}
        for m in msl:
            if m["status"] == "FINISHED" and m.get("hg") is not None and m.get("ag") is not None:
                L = LGx.setdefault(m["league"], [0, 0, 0]); L[0] += m["hg"]; L[1] += m["ag"]; L[2] += 1
                for t, f, g in ((m["home"], m["hg"], m["ag"]), (m["away"], m["ag"], m["hg"])):
                    x = TMx.setdefault(t, [0, 0, 0]); x[0] += f; x[1] += g; x[2] += 1
        return LGx, TMx
    def pois(l, k):
        return exp(-l) * l ** k / factorial(k)
    def model(LGx, TMx, lg_, t, opp):
        L = LGx.get(lg_)
        if not L or L[2] < 20 or t not in TMx or opp not in TMx:
            return None
        avg = (L[0] + L[1]) / (2 * L[2]); h_avg, a_avg = L[0] / L[2], L[1] / L[2]; K = 12
        att = lambda x: (TMx[x][0] + K * avg) / ((TMx[x][2] + K) * avg)
        dfn = lambda x: (TMx[x][1] + K * avg) / ((TMx[x][2] + K) * avg)
        lh = h_avg * att(t) * dfn(opp); la = a_avg * att(opp) * dfn(t)
        ph = [[pois(lh, i) * pois(la, j) for j in range(9)] for i in range(9)]
        z = sum(map(sum, ph)); ph = [[v / z for v in r] for r in ph]
        m1 = sum(ph[i][j] for i in range(9) for j in range(9) if i > j); mx = sum(ph[i][i] for i in range(9))
        ov = sum(ph[i][j] for i in range(9) for j in range(9) if i + j > 2); bt = sum(ph[i][j] for i in range(1, 9) for j in range(1, 9))
        sc = sorted(((f"{i}:{j}", ph[i][j]) for i in range(9) for j in range(9)), key=lambda q: -q[1])[:3]
        o15 = sum(ph[i][j] for i in range(9) for j in range(9) if i + j > 1); o35 = sum(ph[i][j] for i in range(9) for j in range(9) if i + j > 3)
        h15 = sum(ph[i][j] for i in range(2, 9) for j in range(9)); a15 = sum(ph[i][j] for i in range(9) for j in range(2, 9))
        x = [round(v, 3) for v in (o15, o35, h15, a15, lh, la)]
        return m1, mx, 1 - m1 - mx, ov, bt, sc, x
    LG, TM = stats(ms)
    try:
        ml = json.loads((DATA / "mp_log.json").read_text(encoding="utf-8"))
    except Exception:
        ml = {}
    mp = []; mxs = {}
    for t, d in T.items():
        for u in d["upcoming"]:
            if not u[1] or not (u[0] > now_d - 3 / 24 and u[0] < now_d + 8):
                continue
            opp = u[2]; lg_ = d["league"]; r = model(LG, TM, lg_, t, opp)
            if not r:
                continue
            m1, mx, m2, ov, bt, sc, xx = r
            od = u[3].get("odds") or {}; bk = None
            if od.get("h") and od.get("d") and od.get("a"):
                q = [1 / od["h"], 1 / od["d"], 1 / od["a"]]; sq = sum(q); bk = [v / sq for v in q]
            bl = [(m1 + bk[0]) / 2, (mx + bk[1]) / 2, (m2 + bk[2]) / 2] if bk else [m1, mx, m2]
            e = [local(u[0]).strftime("%Y-%m-%dT%H:%M"), lg_, t, opp, [round(v, 3) for v in bl], [round(v, 3) for v in (m1, mx, m2)],
                 [round(v, 3) for v in bk] if bk else None, round(ov, 3), round(bt, 3), [[a_, round(b_, 3)] for a_, b_ in sc]]
            mp.append(e); mxs[f"{t}|{opp}|{e[0][:10]}"] = xx
            k = f"{t}|{opp}|{e[0][:10]}"
            old = ml.get(k)
            if u[0] > now_d or not old:               # започнал мач не се презаписва
                ml[k] = e + [old[10] if old else None, old[11] if old else None, None, xx[:2]]
    mp.sort(key=lambda e: e[0])
    flag2 = DATA / "mp_retro.flag"
    if not flag2.exists():
        by_day = {}
        for m in ms:
            if m["status"] == "FINISHED" and m.get("hg") is not None and now_d - 21 <= m["date"] <= now_d:
                by_day.setdefault(int(m["date"]), []).append(m)
        for dd, lst in by_day.items():
            LG0, TM0 = stats([x for x in ms if x["date"] < dd])
            for m in lst:
                k = f"{m['home']}|{m['away']}|{local(m['date']).strftime('%Y-%m-%d')}"
                if k in ml:
                    continue
                r = model(LG0, TM0, m["league"], m["home"], m["away"])
                if not r:
                    continue
                m1, mx, m2, ov, bt, sc = r[:6]; v = [round(m1, 3), round(mx, 3), round(m2, 3)]
                ml[k] = [local(m["date"]).strftime("%Y-%m-%dT%H:%M"), m["league"], m["home"], m["away"], v, v, None, round(ov, 3), round(bt, 3),
                         [[a_, round(b_, 3)] for a_, b_ in sc], "1" if m["hg"] > m["ag"] else "X" if m["hg"] == m["ag"] else "2", f'{m["hg"]}:{m["ag"]}', "R", r[6][:2] if len(r) > 6 else None]
        flag2.write_text("done", encoding="utf-8")
    cutm = (now.astimezone(TZ) - timedelta(days=60)).strftime("%Y-%m-%d"); cutm4 = (now.astimezone(TZ) - timedelta(days=4)).strftime("%Y-%m-%d")
    for k in list(ml):
        e = ml[k]
        if not e[10]:
            d0 = datetime.strptime(e[0][:10], "%Y-%m-%d")
            r = next((x for x in fin.get((e[2], e[3]), []) if abs((datetime.strptime(x[0], "%Y-%m-%d") - d0).days) <= 2), None)
            if r:
                e[10] = "1" if r[1] > r[2] else "X" if r[1] == r[2] else "2"; e[11] = f"{r[1]}:{r[2]}"
        if e[0][:10] < cutm or (not e[10] and e[0][:10] < cutm4):
            del ml[k]
    (DATA / "mp_log.json").write_text(json.dumps(ml, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    mph = sorted(([e[0], e[1], e[2], e[3], e[4], e[7], e[8], e[10], e[11], e[12] if len(e) > 12 else "", e[9], e[5], e[6], e[13] if len(e) > 13 else None] for e in ml.values() if e[10]), key=lambda e: e[0])
    broken = [[local(date).strftime("%Y-%m-%dT00:00"), t, lg, n, local(first).strftime("%Y-%m-%d")] for date, t, lg, n, first in calc.broken_streaks(ms, 5)][:500]
    starts = calc.streak_starts(ms)
    for row in stat:
        st0 = starts.get(row[0])
        row.append(local(st0).strftime("%Y-%m-%d") if st0 is not None else None)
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
                stat=stat, teams=teams, broken=broken, last5=last5, leagues=leagues, recent=recent, recent_x=recent_x, games=games, upc=upc, hist=hist, ph=ph, pred=pred, mp=mp, mph=mph, mx=mxs)
    (DATA / "site.json").write_text(json.dumps(site, ensure_ascii=False, separators=(",", ":")))
    print("site.json:", len(stat), "отбора,", len(broken), "счупени серии")

if __name__ == "__main__":
    main()
