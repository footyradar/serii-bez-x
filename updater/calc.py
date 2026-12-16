"""Пренос на изчисленията от листа Calc (Excel) в Python.
Вход: списък мачове [(дата, домакин, гост, голове_дом, голове_гост, статус, лига)],
      настройки (праг, тежест на лигата), коефициенти по мач.
Изход: по една редица за отбор: серия без Х, дял Х, потенциал и т.н."""
import math
from collections import defaultdict

LEAGUE_WEIGHT = 10  # Настройки!B8 „Тежест на лигата (мачове)“

def build_teams(matches, weight=LEAGUE_WEIGHT, now=None):
    """matches: dict с ключове date(float дни или datetime), home, away, hg, ag, status, league."""
    games = defaultdict(list)          # отбор -> изиграни мачове по дата
    upcoming = defaultdict(list)       # отбор -> предстоящи [(дата, дом?, съперник, мач)]
    league_of = {}
    for m in matches:
        league_of.setdefault(m["home"], m["league"]); league_of.setdefault(m["away"], m["league"])
        if m["status"] == "FINISHED":
            hg, ag = m["hg"] or 0, m["ag"] or 0
            for team, opp, gf, ga, home in ((m["home"], m["away"], hg, ag, True), (m["away"], m["home"], ag, hg, False)):
                games[team].append((m["date"], gf, ga, home, opp))
        elif m.get("upcoming"):
            upcoming[m["home"]].append((m["date"], True, m["away"], m))
            upcoming[m["away"]].append((m["date"], False, m["home"], m))
    teams = {}
    for t, lg in league_of.items():
        g = sorted(games[t])
        n = len(g); draws = [x for x in g if x[1] == x[2]]
        last_x = draws[-1][0] if draws else 0
        streak = sum(1 for x in g if x[0] > last_x)
        goals = sum(x[1] + x[2] for x in g)
        teams[t] = dict(team=t, league=lg, played=n, draws=len(draws), streak=streak, goals=goals,
                        last_draw=last_x, home_n=sum(1 for x in g if x[3]), home_d=sum(1 for x in draws if x[3]),
                        away_n=sum(1 for x in g if not x[3]), away_d=sum(1 for x in draws if not x[3]),
                        last5=g[-5:], upcoming=sorted(upcoming[t], key=lambda z: z[0]))
    byl = defaultdict(lambda: [0, 0, 0])
    for d in teams.values():
        b = byl[d["league"]]; b[0] += d["played"]; b[1] += d["draws"]; b[2] += d["goals"]
    for d in teams.values():
        n, x = d["played"], d["draws"]; b = byl[d["league"]]
        d["share"] = x / n if n else None                      # V: дял Х на отбора
        d["share_league"] = b[1] / b[0] if b[0] else None      # W: дял Х в лигата
        d["blend"] = ((x + d["share_league"] * weight) / (n + weight)) if (n and d["share_league"] is not None) else None  # X
        d["fair_odds"] = (1 / d["blend"]) if d["blend"] else None                                          # Y
        d["gpm"] = d["goals"] / n if n else None                # AJ: голове/мач
        d["gpm_league"] = (b[2] / b[0]) if b[0] else None       # AK
    return teams

def draw_prob_goals(lam):
    """AN: P(Х) при Поасон: сума по k на P(k)^2, където λ на отбор = lam/2."""
    h = lam / 2
    return math.exp(-lam) * sum((h ** k / math.factorial(k)) ** 2 for k in range(11))

def team_view(teams, t, opp=None, odds=None):
    """Показатели за следващия мач на отбора: потенциал = средно от (история, букмейкър, голове)."""
    d = teams[t]
    hist = d["blend"]
    if opp is not None and teams[opp]["blend"] is not None and hist is not None:
        hist = (hist + teams[opp]["blend"]) / 2                 # AD: Вер.Х история
    book = None
    if odds and all(odds):                                      # AC: вер. Х от коефициентите без маржа
        o1, ox, o2 = odds; book = (1 / ox) / (1 / o1 + 1 / ox + 1 / o2)
    lam = None
    if d["gpm"] is not None:
        lam = d["gpm"] if (opp is None or teams[opp]["gpm"] is None) else (d["gpm"] + teams[opp]["gpm"]) / 2   # AM
    goals_p = draw_prob_goals(lam) if lam is not None else None # AN
    parts = [p for p in (hist, book, goals_p) if p is not None]
    return dict(hist=hist, book=book, goals=goals_p, potential=sum(parts) / len(parts) if parts else None)


def broken_streaks(matches, min_streak=5):
    """Листът „Счупени серии“: всяко равенство, преди което отборът е имал поне min_streak мача без Х.
    Връща [(дата_на_Х, отбор, лига, серия)], най-новите първи."""
    games = defaultdict(list)
    for m in matches:
        if m["status"] != "FINISHED":
            continue
        for t in (m["home"], m["away"]):
            games[t].append((m["date"], m["hg"] == m["ag"], m["league"]))
    out = []
    for t, g in games.items():
        run, first = 0, None
        for date, draw, lg in sorted(g):
            if draw:
                if run >= min_streak:
                    out.append((date, t, lg, run, first))
                run, first = 0, None
            else:
                if run == 0:
                    first = date
                run += 1
    out.sort(key=lambda x: (-x[0], x[1]))
    return out


def streak_starts(matches):
    """За всеки отбор: датата на първия мач от текущата серия без Х (None, ако няма серия)."""
    games = defaultdict(list)
    for m in matches:
        if m["status"] != "FINISHED":
            continue
        for t in (m["home"], m["away"]):
            games[t].append((m["date"], m["hg"] == m["ag"]))
    out = {}
    for t, g in games.items():
        first = None
        for date, draw in sorted(g):
            if draw:
                first = None
            elif first is None:
                first = date
        out[t] = first
    return out
