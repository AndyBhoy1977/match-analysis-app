"""When shots and goals happened, from timed match commentary.

One row an event: date, half, minute, added (stoppage-time minutes, or blank), team (us, them), kind, outside_box (yes, no or blank).
Each half has one `end` row, which says how long it lasted. An own goal goes to the team that benefits and isn't counted as a shot.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

COLUMNS = ["date", "half", "minute", "added", "team", "kind", "outside_box"]
SHOTS = ["goal", "saved", "missed", "blocked", "woodwork"]
GOALS = ["goal", "own goal"]
KINDS = SHOTS + ["own goal", "red card", "end"]
SPELLS = ["0-15", "16-30", "31-45", "46-60", "61-75", "76-90"]
STATES = ["Ahead", "Level", "Behind"]


def problems(t: pd.DataFrame, games: pd.DataFrame) -> list[str]:
    """What's wrong with the table. `games` needs date, score and ht_score as text; goals must add up to both."""
    miss = [c for c in COLUMNS if c not in t]
    if miss:
        return ["Missing columns: " + ", ".join(miss) + "."]
    out = []
    n = t.assign(half=pd.to_numeric(t["half"], errors="coerce"), minute=pd.to_numeric(t["minute"], errors="coerce"))
    if not n["half"].isin([1, 2]).all():
        out.append("Half should be 1 or 2 in every row.")
    ok = n["minute"].between(1, 45) & (n["half"] == 1) | n["minute"].between(45, 90) & (n["half"] == 2)
    if not ok.all():
        out.append("Minutes should be 1 to 45 in the first half and 45 to 90 in the second, with stoppage time in the added column.")
    if (pd.to_numeric(t["added"].fillna("").replace("", 0), errors="coerce").isna()).any():
        out.append("Added should be a number or blank.")
    if not t["kind"].isin(KINDS).all():
        out.append("Kind should be one of: " + ", ".join(KINDS) + ".")
    if not t.loc[t["kind"] != "end", "team"].isin(["us", "them"]).all():
        out.append("Team should be us or them, except on end rows.")
    if out:
        return out
    known = games.dropna(subset=["score"]).set_index("date")
    for d, q in n.groupby("date"):
        if d not in known.index:
            out.append(f"No played game on {d}.")
            continue
        if sorted(q.loc[q["kind"] == "end", "half"]) != [1, 2]:
            out.append(f"{d}: each half needs one end row.")
        s = q[q["kind"].isin(GOALS)]
        tally = lambda x: "-".join(str(int((x["team"] == k).sum())) for k in ("us", "them"))
        if tally(s) != known.at[d, "score"]:
            out.append(f"{d}: the goals add up to {tally(s)}, but the score is {known.at[d, 'score']}.")
        elif isinstance(known.at[d, "ht_score"], str) and tally(s[s["half"] == 1]) != known.at[d, "ht_score"]:
            out.append(f"{d}: the first-half goals add up to {tally(s[s['half'] == 1])}, not {known.at[d, 'ht_score']}.")
    return out


def prepare(t: pd.DataFrame) -> pd.DataFrame:
    """Adds the clock, the 15-minute spell, the score at the time from our side, and the minutes since the last event."""
    t = t.copy()
    t["half"], t["minute"] = pd.to_numeric(t["half"]).astype(int), pd.to_numeric(t["minute"]).astype(int)
    t["clock"] = t["minute"] + pd.to_numeric(t["added"].fillna("").replace("", 0)).astype(int)
    t["last"] = t["kind"] == "end"
    t["order"] = range(len(t))
    t = t.sort_values(["date", "half", "last", "clock", "order"]).reset_index(drop=True)
    t["shot"] = t["kind"].isin(SHOTS)
    t["scored"] = t["kind"].isin(GOALS)
    t["spell"] = pd.cut(t["minute"], [0, 15, 30, 45, 60, 75, 90], labels=SPELLS).astype(str)
    t.loc[(t["half"] == 2) & (t["minute"] == 45), "spell"] = "46-60"
    state, gone, lead, now, prev = [], [], 0, None, 0
    for r in t.itertuples():
        if now is None or now[0] != r.date:
            lead = 0
        if now != (r.date, r.half):
            now, prev = (r.date, r.half), 45 * (r.half - 1)
        state.append("Ahead" if lead > 0 else "Behind" if lead < 0 else "Level")
        gone.append(max(r.clock - prev, 0))
        prev = max(prev, r.clock)
        lead += r.scored * (1 if r.team == "us" else -1)
    return t.assign(state=state, gone=gone)


def rates(t: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    """Shots and goals for each group, with rates per 45 minutes actually played."""
    rows = []
    for k, q in t.groupby(by, sort=False):
        k = k if isinstance(k, tuple) else (k,)
        them, us, m = q[q["team"] == "them"], q[q["team"] == "us"], q["gone"].sum()
        if m <= 0:
            continue
        rows.append(dict(zip(by, k)) | {
            "Games": q["date"].nunique(), "Minutes": m, "Shots against": int(them["shot"].sum()), "Goals against": int(them["scored"].sum()),
            "Shots against per 45": 45 * them["shot"].sum() / m, "Shots for per 45": 45 * us["shot"].sum() / m,
            "Scored from those shots": int((them["kind"] == "goal").sum()), "Goals for": int(us["scored"].sum())})
    return pd.DataFrame(rows)


def leads(t: pd.DataFrame) -> pd.DataFrame:
    """For each game: whether we led after half-time, and whether we then conceded while leading."""
    q = t[t["half"] == 2]
    return pd.DataFrame([{"date": d, "led": (x.loc[x["state"] == "Ahead", "gone"].sum() > 0),
                          "conceded": bool((x["scored"] & (x["team"] == "them") & (x["state"] == "Ahead")).any())} for d, x in q.groupby("date")])
