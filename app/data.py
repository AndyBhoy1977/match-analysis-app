"""Loading and summarising the match data. No Streamlit here, so it can be tested on its own."""

from __future__ import annotations

import numpy as np
import pandas as pd

COLUMNS = ["date", "kickoff", "venue", "opponent", "competition", "score", "ht_score", "formation",
           "opponent_formation", "possession_pct", "shots", "match_ref", "note"]
# Final-third passes for each team give field tilt. A field_tilt column can be used instead when only the share is known.
TILT = ["final_third_passes", "opp_final_third_passes", "field_tilt"]
# Optional column: things about a game that could make its numbers unusual, separated by semicolons.
TAGS = ["Our red card", "Opponent red card", "Shape changed", "Changed team", "Own goal", "Bad weather or pitch"]
FEW = 5  # averages from fewer games than this get a warning


def _goals(s) -> tuple:
    """'2-1' -> (2, 1), your team first. (None, None) when it isn't a score."""
    try:
        a, b = (int(x) for x in str(s).replace("–", "-").split("-"))
        return a, b
    except (ValueError, TypeError):
        return None, None


def back_line(formation) -> str | None:
    """Back three or back four from the first number. Five at the back counts as a back three with wing-backs."""
    f = str(formation or "").strip()
    return {"3": "Back three", "5": "Back three", "4": "Back four"}.get(f[:1])


def tag_list(v) -> list[str]:
    """'Own goal; Shape changed' -> ['Own goal', 'Shape changed']."""
    return [] if v is None or v != v else [t.strip() for t in str(v).split(";") if t.strip()]


def sample(n) -> str:
    """A warning when an average rests on only a few games."""
    return "Few games" if n < FEW else ""


def flag_few(t: pd.DataFrame, n) -> pd.DataFrame:
    """The table with a Sample column, but only when at least one row needs the warning."""
    w = [sample(k) for k in n]
    return t.assign(Sample=w) if any(w) else t


def problems(raw: pd.DataFrame) -> list[str]:
    """Plain-English list of anything in an edited or uploaded table that would break or skew the app."""
    miss = [c for c in COLUMNS if c not in raw.columns]
    if miss:
        return ["Missing columns: " + ", ".join(miss)]
    out = []
    for i, r in raw.fillna("").astype(str).iterrows():
        who = f"Row {i + 1} ({r['opponent'] or 'no opponent'})"
        if pd.isna(pd.to_datetime(r["date"], errors="coerce")):
            out.append(f"{who}: the date isn't readable. Use YYYY-MM-DD.")
        for c in ("score", "ht_score"):
            if r[c].strip() and _goals(r[c])[0] is None:
                out.append(f"{who}: {c} should look like 2-1, your team first.")
        p = pd.to_numeric(r["possession_pct"], errors="coerce")
        if r["possession_pct"].strip() and not (0 <= p <= 100):
            out.append(f"{who}: possession should be between 0 and 100.")
        if r["formation"].strip() and back_line(r["formation"]) is None:
            out.append(f"{who}: formation should look like 4-2-3-1.")
        a, b, t = (r.get(c, "").strip() for c in TILT)
        if bool(a) != bool(b):
            out.append(f"{who}: field tilt needs final-third passes for both teams.")
        elif a:
            x, y = pd.to_numeric(a, errors="coerce"), pd.to_numeric(b, errors="coerce")
            if not (x >= 0 and y >= 0 and x + y > 0):
                out.append(f"{who}: final-third passes should be whole numbers, 0 or more, and not both 0.")
        odd = [x for x in tag_list(r.get("tags")) if x not in TAGS]
        if odd:
            out.append(f"{who}: tag not recognised: {', '.join(odd)}. Use {', '.join(TAGS)}, with semicolons between them.")
        if t and not 0 <= pd.to_numeric(t, errors="coerce") <= 100:
            out.append(f"{who}: field_tilt should be between 0 and 100.")
    return out


def prepare(raw: pd.DataFrame) -> pd.DataFrame:
    f = raw.copy()
    f["date"] = pd.to_datetime(f["date"], errors="coerce")
    f = f[f["date"].notna()].sort_values("date").reset_index(drop=True)
    for c in ("possession_pct", "shots"):
        f[c] = pd.to_numeric(f[c], errors="coerce")
    for c in TILT:
        f[c] = pd.to_numeric(f[c], errors="coerce") if c in f else np.nan
    both = f["final_third_passes"] + f["opp_final_third_passes"]
    f["field_tilt"] = (100 * f["final_third_passes"] / both.where(both > 0)).fillna(f["field_tilt"])
    f["territory"] = np.where(f["field_tilt"].isna(), None, np.where(f["field_tilt"] > 50, "Tilt over 50%",
                              np.where(f["field_tilt"] < 50, "Tilt under 50%", "Exactly 50%")))
    for src, a, b in (("score", "gf", "ga"), ("ht_score", "ht_gf", "ht_ga")):
        g = f[src].map(_goals)
        f[a], f[b] = pd.to_numeric(pd.Series([x[0] for x in g])), pd.to_numeric(pd.Series([x[1] for x in g]))
    d = f["gf"] - f["ga"]
    f["result"] = np.where(d.isna(), None, np.where(d > 0, "Won", np.where(d == 0, "Drawn", "Lost")))
    f["points"] = f["result"].map({"Won": 3, "Drawn": 1, "Lost": 0})
    f["back"] = f["formation"].map(back_line)
    f["tags"] = f["tags"].map(lambda v: "; ".join(tag_list(v))) if "tags" in f else ""
    # set match_ref for played games as a key
    f["match_ref"] = [f"{x:%Y-%m-%d}" if r else None for x, r in zip(f["date"], f["result"])]
    f["ball"] = np.where(f["possession_pct"].isna(), None, np.where(f["possession_pct"] > 50, "Over 50%",
                         np.where(f["possession_pct"] < 50, "Under 50%", "Exactly 50%")))
    return f


def summary(g: pd.DataFrame, by: str, order=None) -> pd.DataFrame:
    """Played, won-drawn-lost, points and goals per game for each value of `by`."""
    rows = []
    keys = order or list(dict.fromkeys(g[by].dropna()))
    for k in keys:
        d = g[(g[by] == k) & g["result"].notna()]
        if d.empty:
            continue
        c = d["result"].value_counts()
        rows.append({"Group": k, "Games": len(d),
                     "Won-drawn-lost": f"{c.get('Won', 0)}-{c.get('Drawn', 0)}-{c.get('Lost', 0)}",
                     "Points a game": round(d["points"].mean(), 2), "Scored a game": round(d["gf"].mean(), 2),
                     "Conceded a game": round(d["ga"].mean(), 2),
                     "Possession %": round(d["possession_pct"].mean(), 0)})
    t = pd.DataFrame(rows)
    return flag_few(t, t["Games"]) if rows else t


def shuffle_test(a, b, n: int = 20000, seed: int = 1) -> float | None:
    """How often random relabelling of the games gives a gap in means at least this big."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    if len(a) < 3 or len(b) < 3:
        return None
    x, k = np.concatenate([a, b]), len(a)
    gap = abs(a.mean() - b.mean())
    r = np.random.default_rng(seed)
    s = x[np.argsort(r.random((n, len(x))), axis=1)[:, :k]].sum(axis=1)
    return float((np.abs(s / k - (x.sum() - s) / len(b)) >= gap - 1e-9).mean())


def odds(p: float | None) -> str:
    if p is None:
        return "too few games to say"
    if p < 0.001:
        return "fewer than 1 time in 1,000"
    if p > 0.4:
        return f"about {p:.0%} of the time"
    return f"about 1 time in {round(1 / p)}"


# ---------------------------------------------------------------- measures: built in, plus any the user adds
BUILT_IN = {"points": "Points", "gf": "Goals scored", "ga": "Goals conceded", "ht_gf": "First-half goals scored",
            "ht_ga": "First-half goals conceded", "sh_gf": "Second-half goals scored",
            "sh_ga": "Second-half goals conceded", "possession_pct": "Possession %", "field_tilt": "Field tilt %",
            "shots": "Shots", "final_third_passes": "Final-third passes",
            "opp_final_third_passes": "Opponent final-third passes", "days_rest": "Days since last match"}


NAMES = {"xg": "xG", "xa": "xA", "xgot": "xGOT", "ppda": "PPDA", "distance_km": "Distance (km)", "box_touches": "Touches in opposition box"}


def nice(c) -> str:
    """xg -> xG, opp_long_balls -> Opponent long balls."""
    c = str(c).strip()
    if c.startswith("opp_") and len(c) > 4:
        w = nice(c[4:])
        return "Opponent " + (w if w[:2] in ("xG", "xA", "PP") else w[0].lower() + w[1:])
    w = c.replace("_", " ")
    return NAMES.get(c.lower(), w[:1].upper() + w[1:])


def pairs(raw_columns) -> list[tuple[str, str, str]]:
    """(label, our column, opponent column) for every measure recorded for both teams."""
    cols = list(raw_columns)
    first = [c for c in ("xg", "shots", "shots_on_target") if c in cols]
    return [(BUILT_IN.get(c, nice(c)), c, "opp_" + c) for c in dict.fromkeys(first + cols) if "opp_" + c in cols]


PLAYER_COLUMNS = ["date", "team", "number", "player", "on", "off", "across", "up"]


def players_in(pm: pd.DataFrame, date) -> pd.DataFrame:
    """Every player row for one match, with numbers converted and minutes worked out."""
    if any(c not in pm for c in PLAYER_COLUMNS):
        return pd.DataFrame()
    q = pm[pd.to_datetime(pm["date"], errors="coerce") == pd.Timestamp(date).normalize()].copy()
    for c in q.columns.difference(["date", "team", "player"]):
        q[c] = pd.to_numeric(q[c], errors="coerce")
    q["minutes"] = q["off"] - q["on"]
    return q


def extra_columns(raw: pd.DataFrame) -> list[str]:
    """Columns the user has added that hold numbers, such as xg, ppda or distance_km."""
    out = []
    for c in raw.columns:
        if c in COLUMNS or c in BUILT_IN or c == "tags" or not str(c).strip() or str(c).startswith("Unnamed"):
            continue
        filled = raw[c].dropna().astype(str).str.strip()
        filled = filled[filled != ""]
        if len(filled) and pd.to_numeric(filled, errors="coerce").notna().all():
            out.append(c)
    return out


def add_measures(f: pd.DataFrame, extras: list[str]) -> pd.DataFrame:
    f = f.copy()
    f["sh_gf"], f["sh_ga"] = f["gf"] - f["ht_gf"], f["ga"] - f["ht_ga"]
    for c in extras:
        f[c] = pd.to_numeric(f[c], errors="coerce")
    return f


def measures(g: pd.DataFrame, extras: list[str]) -> dict:
    """Column -> label for every measure with at least one value in these games."""
    lab = BUILT_IN | {c: nice(c) for c in extras}
    return {c: v for c, v in lab.items() if c in g and g[c].notna().any()}


NOTE_COLUMNS = ["date", "kind", "title", "note", "written"]
NOTE_KINDS = ["Finding", "Caution", "Question", "Next step"]


def clean_notes(n: pd.DataFrame) -> pd.DataFrame:
    """The team's notes with no gaps. Empty, with the right columns, if there aren't any."""
    n = n.reindex(columns=NOTE_COLUMNS).fillna("").astype(str)
    return n[n["note"].str.strip() != ""].reset_index(drop=True)


def clean_halves(h: pd.DataFrame, g: pd.DataFrame) -> pd.DataFrame:
    """One row per half: the saved half stats joined to each game's goals, shape and opponent, newest game first."""
    if "date" not in h or "half" not in h:
        return pd.DataFrame()
    h = h.copy()
    h["date"] = pd.to_datetime(h["date"], errors="coerce")
    for c in h.columns.drop("date"):
        h[c] = pd.to_numeric(h[c], errors="coerce")
    h = h[h["half"].isin([1, 2])]
    m = h.merge(g[["date", "opponent", "venue", "back", "gf", "ga", "ht_gf", "ht_ga"]], on="date", how="inner", suffixes=("", "_g"))
    first = m["half"] == 1
    m["goals"] = m["ht_gf"].where(first, m["gf"] - m["ht_gf"])
    m["opp_goals"] = m["ht_ga"].where(first, m["ga"] - m["ht_ga"])
    if {"final_third_passes", "opp_final_third_passes"} <= set(m):
        t = m["final_third_passes"] + m["opp_final_third_passes"]
        m["field_tilt"] = 100 * m["final_third_passes"] / t.where(t > 0)
    return m.sort_values(["date", "half"], ascending=[False, True]).reset_index(drop=True)


HALF_COLUMNS = {"goals": "Goals", "opp_goals": "Conceded", "possession_pct": "Possession %", "field_tilt": "Field tilt %",
                "xg": "xG for", "opp_xg": "xG against", "shots": "Shots", "opp_shots": "Shots against",
                "big_chances": "Big chances", "opp_big_chances": "Big chances against"}


def halves_by_shape(m: pd.DataFrame) -> pd.DataFrame:
    """Average of each measure by back line and half."""
    cols = [c for c in HALF_COLUMNS if c in m and m[c].notna().any()]
    w = m[m["back"].notna()].groupby(["back", "half"])
    out = w[cols].mean()
    out.insert(0, "Games", w.size())
    return out.reset_index()


def _spread(x: np.ndarray, y: np.ndarray | None = None) -> tuple[float, float]:
    """95% bootstrap range for the average of x, or for average x minus average y. Whole games are resampled."""
    r = np.random.default_rng(7)
    m = x[r.integers(0, len(x), (20000, len(x)))].mean(axis=1)
    if y is not None:
        m = m - y[r.integers(0, len(y), (20000, len(y)))].mean(axis=1)
    return tuple(np.percentile(m, [2.5, 97.5]).round(1))


def half_luck(g: pd.DataFrame, share: float = .55) -> list[dict]:
    """For each back line: goals conceded by half, the extra conceded after half-time in a typical game with its 95% range, and how
    often luck alone would give at least that much. Goals in one game affect each other, so games are the unit, not goals: each
    game keeps its two halves, and the one with more goals conceded has the chance `share` of being the second."""
    out = []
    for b, q in g[g["ht_ga"].notna() & g["back"].notna()].groupby("back"):
        first = q["ht_ga"].to_numpy(int)
        late = q["ga"].to_numpy(int) - first
        gap = late - first
        odds = {0: 1.0}
        for d in np.abs(gap[gap != 0]):
            new = {}
            for k, v in odds.items():
                new[k + d] = new.get(k + d, 0) + v * share
                new[k - d] = new.get(k - d, 0) + v * (1 - share)
            odds = new
        out.append({"back": b, "games": len(q), "first": int(first.sum()), "second": int(late.sum()), "late": late,
                    "extra": gap.mean(), "range": _spread(gap), "p": sum(v for k, v in odds.items() if k >= gap.sum())})
    return out


def story(g: pd.DataFrame) -> dict | None:
    """The numbers behind the headline: how often each back line conceded after half-time, and what the games brought."""
    q = g[g["ht_ga"].notna() & g["back"].notna()]
    out = {}
    for b in ("Back three", "Back four"):
        d = q[q["back"] == b]
        if d.empty:
            return None
        late = d["ga"] - d["ht_ga"]
        out[b] = {"games": len(d), "hit": int((late > 0).sum()), "first": int(d["ht_ga"].sum()), "second": int(late.sum()),
                  "points": d["points"].mean()}
    return out


def minutes_table(pm: pd.DataFrame) -> pd.DataFrame:
    """Our players' minutes in each game with player data, one column a game, most minutes first."""
    if any(c not in pm for c in PLAYER_COLUMNS):
        return pd.DataFrame()
    q = pm[pm["team"] == "us"].copy()
    q["m"] = pd.to_numeric(q["off"], errors="coerce") - pd.to_numeric(q["on"], errors="coerce")
    if q["m"].notna().sum() == 0:
        return pd.DataFrame()
    w = q.pivot_table(index="player", columns="date", values="m", aggfunc="sum", fill_value=0).astype(int)
    w["Total"] = w.sum(axis=1)
    w = w.sort_values("Total", ascending=False, kind="stable").reset_index().rename(columns={"player": "Player"})
    w.columns.name = None
    return w


def table_problems(name: str, df: pd.DataFrame) -> list[str]:
    """Checks for the squad minutes and availability tables."""
    if name == "player_match.csv":
        miss = [c for c in PLAYER_COLUMNS if c not in df.columns]
        if miss:
            return ["Missing columns: " + ", ".join(miss)]
        out = []
        if pd.to_datetime(df["date"], errors="coerce", format="%Y-%m-%d").isna().any():
            out.append("Every date should look like 2026-08-15.")
        if not df["team"].isin(["us", "them"]).all():
            out.append("The team column should say us or them in every row.")
        on, off = (pd.to_numeric(df[c], errors="coerce") for c in ("on", "off"))
        blank = df["off"].fillna("").astype(str).str.strip().eq("")
        if not ((on >= 0) & (blank | ((off >= on) & (off <= 130)))).all():
            out.append("On and off should be match minutes, with off after on. Leave off blank if it isn't known.")
        for c in ("across", "up"):
            t = df[c].fillna("").astype(str).str.strip()
            if not (t.eq("") | pd.to_numeric(t, errors="coerce").between(0, 100)).all():
                out.append(f"The {c} column should be between 0 and 100, or blank.")
        return out
    if name == "passes.csv":
        from .passes import NEED, clean
        miss = [c for c in NEED if c not in df.columns]
        if miss:
            return ["Missing columns: " + ", ".join(miss)]
        bad = len(df) - len(clean(df))
        return [f"{bad} rows have a missing or impossible value."] if bad else []
    if name == "halves.csv":
        miss = [c for c in ("date", "half") if c not in df.columns]
        if miss:
            return ["Missing columns: " + ", ".join(miss)]
        t, out = df.fillna("").astype(str), []
        if pd.to_datetime(t["date"], errors="coerce", format="%Y-%m-%d").isna().any():
            out.append("Every date should look like 2026-08-15.")
        if not t["half"].isin(["1", "2"]).all():
            out.append("Half should be 1 or 2 in every row.")
        if t.duplicated(["date", "half"]).any():
            out.append("Each half of a game should appear once.")
        for c in t.columns.difference(["date", "half"]):
            if not (t[c].str.strip().eq("") | (pd.to_numeric(t[c], errors="coerce") >= 0)).all():
                out.append(f"The {c} column should hold numbers, 0 or more, or be blank.")
        return out
    if name == "notes.csv":
        miss = [c for c in NOTE_COLUMNS if c not in df.columns]
        if miss:
            return ["Missing columns: " + ", ".join(miss)]
        t, out = df.fillna("").astype(str), []
        if not t["kind"].isin(NOTE_KINDS).all():
            out.append("Kind should be Finding, Caution, Question or Next step in every row.")
        if (t["title"].str.strip().eq("") | t["note"].str.strip().eq("")).any():
            out.append("Every row needs a title and a note.")
        for c in ("date", "written"):
            if not (t[c].eq("") | pd.to_datetime(t[c], errors="coerce", format="%Y-%m-%d").notna()).all():
                out.append(f"The {c} column should look like 2026-08-15, or be blank.")
        return out
    need = {"players.csv": (["player", "position", "appearances", "starts", "minutes", "goals"], ["appearances", "starts", "minutes", "goals"]),
            "availability.csv": (["season", "problem", "confirmed", "count"], ["count"]),
            "lineups.csv": (["lineup", "shape", "order", "player", "starts", "out_of", "left_club"], ["order", "starts", "out_of"])}[name]
    miss = [c for c in need[0] if c not in df.columns]
    if miss:
        return ["Missing columns: " + ", ".join(miss)]
    out = [f"The {c} column needs a whole number, 0 or more, in every row." for c in need[1]
           if not df[c].fillna("").astype(str).str.fullmatch(r"\d+").all()]
    if df[need[0][0]].fillna("").astype(str).str.strip().eq("").any():
        out.append(f"Every row needs a {need[0][0]}.")
    if name == "availability.csv" and not df["confirmed"].isin(["yes", "no"]).all():
        out.append("The confirmed column should be yes or no.")
    if name == "lineups.csv" and not out:
        for k, d in df.groupby("lineup"):
            if len(d) != 11 or d["shape"].nunique() != 1 or sorted(d["order"].astype(int)) != list(range(1, 12)):
                out.append(f"{k} needs 11 players, one shape, and an order from 1 to 11.")
    return out


def clean_shots(raw: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Check an uploaded shots file. Returns the tidy table and a list of problems."""
    df = raw.rename(columns=lambda c: str(c).strip().lower())
    miss = [c for c in ("date", "team", "x", "y") if c not in df]
    if miss:
        return df, ["Missing columns: " + ", ".join(miss)]
    for c in ("xg", "goal"):
        if c not in df:
            df[c] = None
    df = df[["date", "team", "x", "y", "xg", "goal"]].copy()
    d = pd.to_datetime(df["date"], errors="coerce")
    df["date"] = d.dt.strftime("%Y-%m-%d")
    df["team"] = df["team"].astype(str).str.strip().str.lower()
    out = []
    if d.isna().any():
        out.append("Some dates aren't readable. Use YYYY-MM-DD.")
    if not df["team"].isin(["us", "them"]).all():
        out.append("The team column should be us or them.")
    for c, hi in (("x", 100), ("y", 100), ("xg", 1)):
        v = pd.to_numeric(df[c], errors="coerce")
        blank = df[c].isna() | df[c].astype(str).str.strip().eq("")
        if not (v.between(0, hi) | (blank & (c == "xg"))).all():
            out.append(f"{c} should be between 0 and {hi}.")
        df[c] = v
    g = df["goal"].fillna("").astype(str).str.strip().str.lower()
    if not g.isin(["yes", "no", "1", "0", "1.0", "0.0", "true", "false", ""]).all():
        out.append("The goal column should be yes or no.")
    df["goal"] = g.isin(["yes", "1", "1.0", "true"]).map({True: "yes", False: "no"})
    return df, out
