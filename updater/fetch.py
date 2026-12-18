"""Тегли резултати и коефициенти, както макросът RefreshEPL в Excel.

Източници (по листа „Лиги“):
  9 големи лиги: резултати от football-data.org (ключ), коефициенти от The Odds API (ключ)
  29 лиги: football-data.co.uk (без ключ), коефициентите са от следващия кръг
Записва data/matches.json, data/odds.json и data/fetch_report.json.
Само стандартна библиотека на Python."""
import csv, io, json, os, re, sys, time, unicodedata, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

DATA = Path(__file__).resolve().parent.parent / "data"
UA = {"User-Agent": "Mozilla/5.0 (serii-bez-x updater)"}

FD_ORG = {"Premier League": "PL", "Championship": "ELC", "La Liga": "PD", "Bundesliga": "BL1", "Serie A": "SA",
          "Ligue 1": "FL1", "Eredivisie": "DED", "Primeira Liga": "PPL", "Brasileirao": "BSA"}
ODDS_API = {"Premier League": "soccer_epl", "Championship": "soccer_efl_champ", "La Liga": "soccer_spain_la_liga",
            "Bundesliga": "soccer_germany_bundesliga", "Serie A": "soccer_italy_serie_a",
            "Ligue 1": "soccer_france_ligue_one", "Eredivisie": "soccer_netherlands_eredivisie",
            "Primeira Liga": "soccer_portugal_primeira_liga", "Brasileirao": "soccer_brazil_campeonato"}
CO_UK_MAIN = {"E2": "League One", "E3": "League Two", "EC": "National League", "SC0": "Scotland Premiership",
              "SC1": "Scotland Championship", "SC2": "Scotland League One", "SC3": "Scotland League Two",
              "D2": "2. Bundesliga", "I2": "Serie B", "SP2": "La Liga 2", "F2": "Ligue 2", "B1": "Belgium Pro League",
              "T1": "Turkey Super Lig", "G1": "Greece Super League"}
CO_UK_NEW = {"AUT": "Austria Bundesliga", "ARG": "Argentina Liga Profesional", "CHN": "China Super League",
             "DNK": "Denmark Superliga", "FIN": "Finland Veikkausliiga", "IRL": "Ireland Premier Division",
             "JPN": "Japan J1 League", "MEX": "Mexico Liga MX", "NOR": "Norway Eliteserien",
             "POL": "Poland Ekstraklasa", "ROU": "Romania Liga 1", "RUS": "Russia Premier League",
             "SWE": "Sweden Allsvenskan", "SWZ": "Switzerland Super League", "USA": "USA MLS"}

def get(url, headers=None, tries=2, timeout=20):
    last = None; t0 = time.time()
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={**UA, **(headers or {})})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = r.read(); print(f"  {time.time()-t0:5.1f}s ok  {url.split('?')[0]}", flush=True); return data
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (400, 401, 403, 404):   # няма смисъл да се повтаря
                break
            time.sleep(5 * (i + 1))
        except Exception as e:                    # мрежова грешка
            last = e; time.sleep(3)
    print(f"  {time.time()-t0:5.1f}s ГРЕШКА {url.split('?')[0]}: {last}", flush=True)
    raise RuntimeError(f"{url.split('?')[0]}: {last}")

def to_float(v):
    try:
        x = float(str(v).replace(",", "."))
        return x if x > 1 else None
    except Exception:
        return None

def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

# ---------- football-data.org ----------
def parse_fd_org(js, league):
    out = []
    for m in js.get("matches", []):
        st = m.get("status")
        if st == "FINISHED":
            ft = (m.get("score") or {}).get("fullTime") or {}
            if ft.get("home") is None or ft.get("away") is None:
                continue
            status, up = "FINISHED", False
        elif st in ("SCHEDULED", "TIMED"):
            ft, status, up = {}, "SCHEDULED", True
        else:
            continue          # отложени, прекратени и т.н.
        out.append(dict(date=m["utcDate"], home=m["homeTeam"]["name"], away=m["awayTeam"]["name"],
                        hg=ft.get("home"), ag=ft.get("away"), status=status, upcoming=up, league=league))
    return out

def fetch_fd_org(key, report):
    res = []
    for league, code in FD_ORG.items():
        try:
            js = json.loads(get(f"https://api.football-data.org/v4/competitions/{code}/matches", {"X-Auth-Token": key}))
            rows = parse_fd_org(js, league); res += rows
            report[league] = f"ОК: {len(rows)} мача (football-data.org)"
        except Exception as e:
            report[league] = f"ГРЕШКА: {e}"
        time.sleep(7)         # безплатният план е до 10 заявки в минута
    return res

# ---------- The Odds API ----------
def parse_odds_api(js, league):
    out = []
    for ev in js:
        h, a = ev["home_team"], ev["away_team"]; best = {"H": 0, "D": 0, "A": 0}; bm = ""
        for b in ev.get("bookmakers", []):
            for mk in b.get("markets", []):
                if mk.get("key") != "h2h":
                    continue
                for o in mk.get("outcomes", []):
                    k = "H" if o["name"] == h else "A" if o["name"] == a else "D" if o["name"] == "Draw" else None
                    if k and o["price"] > best[k]:
                        best[k] = o["price"]
                        if k == "D": bm = b.get("title", "")
        if all(best.values()):
            out.append(dict(date=ev["commence_time"], home=h, away=a, league=league, h=best["H"], d=best["D"],
                            a=best["A"], nodraw=round(1 / (1 / best["H"] + 1 / best["A"]), 3), book=bm))
    return out

def fetch_odds_api(key, report, regions="eu,uk"):
    res = []
    for league, sport in ODDS_API.items():
        try:
            q = urllib.parse.urlencode({"apiKey": key, "regions": regions, "markets": "h2h", "oddsFormat": "decimal"})
            res += parse_odds_api(json.loads(get(f"https://api.the-odds-api.com/v4/sports/{sport}/odds?{q}")), league)
        except Exception as e:
            report["odds:" + league] = f"ГРЕШКА: {e}"
    return res

# ---------- football-data.co.uk ----------
def season_code(today=None):
    t = today or datetime.now(timezone.utc); y = t.year if t.month >= 7 else t.year - 1
    return f"{y % 100:02d}{(y + 1) % 100:02d}"

def parse_date(d, t, tz):
    d = d.strip(); t = (t or "").strip() or "12:00"
    for f in ("%d/%m/%Y", "%d/%m/%y"):
        try:
            dd = datetime.strptime(d, f); break
        except ValueError:
            dd = None
    if dd is None:
        return None
    try:
        hh, mm = [int(x) for x in t.split(":")[:2]]
    except Exception:
        hh, mm = 12, 0
    return dd.replace(hour=hh, minute=mm, tzinfo=ZoneInfo(tz))

def read_csv(raw):
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig", "replace"))))

def pick(r, *names):
    for n in names:
        v = to_float(r.get(n))
        if v: return v
    return None

def row_odds(r):
    return (pick(r, "MaxH", "PSCH", "PSH", "B365H", "AvgH", "PH"), pick(r, "MaxD", "PSCD", "PSD", "B365D", "AvgD", "PD"),
            pick(r, "MaxA", "PSCA", "PSA", "B365A", "AvgA", "PA"))

def parse_co_uk(rows, league, tz, fixture=False, home="HomeTeam", away="AwayTeam", hg="FTHG", ag="FTAG"):
    out = []
    for r in rows:
        dt = parse_date(r.get("Date", ""), r.get("Time", ""), tz)
        if not dt or not r.get(home):
            continue
        played = str(r.get(hg, "")).strip() != "" and str(r.get(ag, "")).strip() != ""
        o = row_odds(r)
        if fixture or not played:
            m = dict(date=iso(dt), home=r[home].strip(), away=r[away].strip(), hg=None, ag=None, status="SCHEDULED",
                     upcoming=True, league=league)
            if all(o): m["odds"] = dict(h=o[0], d=o[1], a=o[2], nodraw=round(1 / (1 / o[0] + 1 / o[2]), 3), book="football-data.co.uk")
        else:
            m = dict(date=iso(dt), home=r[home].strip(), away=r[away].strip(), hg=int(float(r[hg])), ag=int(float(r[ag])),
                     status="FINISHED", upcoming=False, league=league)
        out.append(m)
    return out

def fetch_co_uk(report, today=None):
    res = []; sc = season_code(today); fixtures = {}
    try:   # следващия кръг за основните лиги
        for r in read_csv(get("https://www.football-data.co.uk/fixtures.csv")):
            fixtures.setdefault(r.get("Div"), []).append(r)
        report["fixtures.csv"] = f"редове: {sum(len(v) for v in fixtures.values())}, по Div: " + ", ".join(f"{k}={len(v)}" for k, v in fixtures.items())
        print("fixtures.csv пример:", next(iter(fixtures.values()), [None])[0], flush=True)
    except Exception as e:
        report["fixtures.csv"] = f"ГРЕШКА: {e}"
    from concurrent.futures import ThreadPoolExecutor
    pool = ThreadPoolExecutor(max_workers=6)
    def _get(u):
        try: return get(u)
        except Exception as e: return e
    main_raw = {c: pool.submit(_get, f"https://www.football-data.co.uk/mmz4281/{sc}/{c}.csv") for c in CO_UK_MAIN}
    new_raw = {c: pool.submit(_get, f"https://www.football-data.co.uk/new/{c}.csv") for c in CO_UK_NEW}
    for code, league in CO_UK_MAIN.items():
        try:
            raw = main_raw[code].result()
            if isinstance(raw, Exception): raise raw
            rows = parse_co_uk(read_csv(raw), league, "Europe/London")
            fx = parse_co_uk(fixtures.get(code, []), league, "Europe/London", fixture=True)
            have = {(m["home"], m["away"], m["date"][:10]) for m in rows}
            rows += [m for m in fx if (m["home"], m["away"], m["date"][:10]) not in have]
            res += rows; report[league] = f"ОК: {sum(m['status']=='FINISHED' for m in rows)} мача, {sum(m['upcoming'] for m in rows)} предстоящи"
        except Exception as e:
            report[league] = f"ГРЕШКА: {e}"
    new_fx = []
    try:
        new_fx = read_csv(get("https://www.football-data.co.uk/new_league_fixtures.csv"))
        report["new_league_fixtures.csv"] = f"редове: {len(new_fx)}, лиги: " + ", ".join(sorted({(r.get('Country') or '') + '/' + (r.get('League') or '') for r in new_fx})[:40])
        print("new_league_fixtures.csv пример:", new_fx[:1], flush=True)
    except Exception as e:
        report["new_league_fixtures.csv"] = f"ГРЕШКА: {e}"
    for code, league in CO_UK_NEW.items():
        try:
            raw = new_raw[code].result()
            if isinstance(raw, Exception): raise raw
            rows = [r for r in read_csv(raw) if r.get("Date")]
            def dkey(r):
                d = parse_date(r["Date"], "12:00", "UTC"); return d or datetime.min.replace(tzinfo=timezone.utc)
            latest = max(rows, key=dkey).get("Season")           # само текущият сезон
            rows = [r for r in rows if r.get("Season") == latest]
            ms = parse_co_uk(rows, league, "UTC", home="Home", away="Away", hg="HG", ag="AG")
            fxs = [r for r in new_fx if (r.get("League") or "").strip() == (rows[0].get("League") or "").strip()
                   and (r.get("Country") or "").strip() == (rows[0].get("Country") or "").strip()] if rows else []
            ms += parse_co_uk(fxs, league, "UTC", fixture=True, home="Home", away="Away", hg="HG", ag="AG")
            res += ms; report[league] = f"ОК: {sum(m['status']=='FINISHED' for m in ms)} мача, {sum(m['upcoming'] for m in ms)} предстоящи"
        except Exception as e:
            report[league] = f"ГРЕШКА: {e}"
    cut = datetime.now(timezone.utc) - timedelta(hours=3)      # „предстоящ“ мач в миналото = още без резултат
    for m in res:
        if m["upcoming"] and datetime.fromisoformat(m["date"].replace("Z", "+00:00")) < cut:
            m["upcoming"] = False; m["status"] = "NO_RESULT"
    return res

# ---------- свързване на коефициенти с мачове ----------
STOP = {"and", "fc", "afc", "cf", "ac", "sc", "fk", "sk", "bk", "if", "cd", "ud", "rc", "ca", "sv", "fsv", "tsg", "ssc", "de", "da",
        "do", "di", "del", "la", "le", "los", "the", "club", "calcio", "futbol", "football"}
def norm(s):
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c)).lower().replace("&", " ")
    return [t for t in re.split(r"[^a-z0-9]+", s) if t and t not in STOP and not t.isdigit()]

ALIAS = {"intermilan": "internazionalemilano", "inter": "internazionalemilano", "bayernmunich": "bayernmunchen",
         "sportinglisbon": "sportingportugal", "sportingclubeportugal": "sportingportugal", "sportingcp": "sportingportugal", "rennes": "staderennais",
         "brest": "stadebrestois", "psg": "parissaintgermain", "parissg": "parissaintgermain",
         "manutd": "manchesterunited", "mancity": "manchestercity", "spurs": "tottenhamhotspur",
         "atletico": "atleticomadrid", "athleticbilbao": "athletic", "wolves": "wolverhamptonwanderers",
         "milan": "acmilan", "lyon": "olympiquelyonnais", "cologne": "koln", "monchengladbach": "borussiamonchengladbach", "gladbach": "borussiamonchengladbach"}

def _j(s):
    j = "".join(norm(s)); return ALIAS.get(j, j)

def same_team(a, b):
    from difflib import SequenceMatcher
    ja, jb = _j(a), _j(b)
    if not ja or not jb: return False
    if ja == jb: return True
    if ja in ALIAS.values() or jb in ALIAS.values(): return False   # известни двойки – само точно съвпадение
    ta, tb = norm(a), norm(b)
    small, big = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    tokeq = lambda x, y: x == y
    if small and all(any(tokeq(x, y) for y in big) for x in small): return True   # „Real Betis“ ⊂ „Real Betis Balompié“
    if len(ta) >= 2 and len(tb) >= 2 and ta[0] == tb[0]:        # Manchester City и Manchester United не са един отбор
        return SequenceMatcher(None, "".join(ta[1:]), "".join(tb[1:])).ratio() >= 0.7
    if min(len(ja), len(jb)) >= 5 and (ja in jb or jb in ja): return True
    return SequenceMatcher(None, ja, jb).ratio() >= 0.72

def attach_odds(matches, odds):
    """Слага коефициент на предстоящите мачове на football-data.org (±12 часа, същите отбори)."""
    unmatched = []
    for o in odds:
        t = datetime.fromisoformat(o["date"].replace("Z", "+00:00")); hit = None
        for m in matches:
            if m["league"] != o["league"] or not m["upcoming"] or "odds" in m: continue
            if abs(datetime.fromisoformat(m["date"].replace("Z", "+00:00")) - t) > timedelta(hours=12): continue
            if same_team(m["home"], o["home"]) and same_team(m["away"], o["away"]):
                hit = m; break
        if hit: hit["odds"] = {k: o[k] for k in ("h", "d", "a", "nodraw", "book")}
        else: unmatched.append(f'{o["league"]}: {o["home"]} - {o["away"]}')
    return unmatched

def clean_key(raw, validator):
    """Ключът може да е поставен с интервали/нов ред или заедно с друг. Взима първия, който работи."""
    toks = [t for t in re.split(r"\s+", raw or "") if t]
    for t in toks:
        try:
            validator(t); return t
        except Exception as e:
            print(f"  ключ ({len(t)} знака) не върши работа: {e}", flush=True)
    return toks[0] if toks else ""

def main():
    report = {"_време": iso(datetime.now(timezone.utc))}; DATA.mkdir(exist_ok=True)
    matches = []
    raw_fd = os.environ.get("FOOTBALL_DATA_KEY", ""); raw_od = os.environ.get("ODDS_API_KEY", "")
    print(f"секрети: FOOTBALL_DATA_KEY {len(raw_fd.split())} част(и), ODDS_API_KEY {len(raw_od.split())} част(и)", flush=True)
    all_tokens = raw_fd + " " + raw_od
    key = clean_key(all_tokens, lambda t: get("https://api.football-data.org/v4/competitions/PL", {"X-Auth-Token": t}, tries=1))
    if key: matches += fetch_fd_org(key, report)
    else: report["football-data.org"] = "ГРЕШКА: липсва FOOTBALL_DATA_KEY"
    matches += fetch_co_uk(report)
    okey = clean_key(raw_od + " " + raw_fd, lambda t: get("https://api.the-odds-api.com/v4/sports?apiKey=" + t, tries=1))
    oddsf = DATA / "odds.json"; age = 1e9; tsf = DATA / "odds_ts.txt"
    # възрастта се чете от записано време, не от mtime: при checkout в Actions mtime винаги е "сега" и кешът никога не се обновяваше
    try: age = (time.time() - float(tsf.read_text().strip())) / 3600
    except Exception: age = 1e9
    if okey and age >= float(os.environ.get("ODDS_MIN_AGE_HOURS", "18")):
        odds = fetch_odds_api(okey, report); oddsf.write_text(json.dumps(odds, ensure_ascii=False)); tsf.write_text(str(time.time()))
        report["odds"] = f"The Odds API: {len(odds)} мача"
    else:
        odds = json.loads(oddsf.read_text()) if oddsf.exists() else []
        report["odds"] = f"от кеш: {len(odds)} мача" if odds else "няма коефициенти"
    un = attach_odds(matches, odds); report["несвързани_коефициенти"] = un[:40]
    (DATA / "matches.json").write_text(json.dumps(matches, ensure_ascii=False, separators=(",", ":")))
    (DATA / "fetch_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1))
    bad = [k for k, v in report.items() if str(v).startswith("ГРЕШКА")]
    print(json.dumps(report, ensure_ascii=False, indent=1)); print("мачове:", len(matches), "грешки:", len(bad))
    return 0 if matches else 1

if __name__ == "__main__":
    sys.exit(main())
