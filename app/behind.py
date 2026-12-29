"""The space behind the wide defenders: where they are when the ball is lost, and how often opponents run in behind.

Reads one match of SkillCorner-style files: match details (JSON), dynamic events (CSV) and tracking (JSONL, one frame a line). Written from
scratch. The question comes from Yiannis Kastritis's full-back recovery project, but the rules here are simpler and differ from his:

  loss      the other team wins the ball in open play and still has it 5 seconds later
  line      the average depth of the centre-backs on the pitch, so it means the same thing for a back three and a back four
  gap       how far a full-back or wing-back is ahead of that line, in metres. Below zero means he's behind it
  in behind an opponent's off-ball run that the data supplier has labelled "behind"
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd

GAPS = ["date", "half", "score", "side", "gap_loss", "gap_5s"]
RUNS = ["date", "half", "score", "runs", "shots", "minutes"]
SAVED = ["date", "half", "score", "what", "side", "gap_loss", "gap_5s", "runs", "shots", "minutes"]  # what = gap or runs
WIDE = {"LB": "Left", "LWB": "Left", "RB": "Right", "RWB": "Right"}
CENTRAL = {"CB", "LCB", "RCB"}
NEED = ["event_type", "event_subtype", "frame_start", "frame_end", "period", "team_id", "team_score", "opponent_team_score",
        "game_interruption_before", "game_interruption_after", "lead_to_shot"]
WAIT = 5  # seconds
FPS = 10  # frames a second in this format


class Unreadable(ValueError):
    """A message that is safe to show on the page."""


def details(raw: bytes) -> dict:
    """The match details, checked."""
    try:
        m = json.loads(raw)
        teams = {int(m[k]["id"]): str(m[k]["short_name"]) for k in ("home_team", "away_team")}
        roles = {int(p["id"]): (int(p["team_id"]), p["player_role"]["acronym"]) for p in m["players"]}
        first = {"left_to_right": 1, "right_to_left": -1}
        turn = [first[s] for s in m["home_team_side"]]
        home = int(m["home_team"]["id"])
    except (ValueError, KeyError, TypeError):
        raise Unreadable("The match details file isn't in the expected format.") from None
    return {"teams": teams, "roles": roles, "home": home, "turn": turn}


def spells(e: pd.DataFrame) -> pd.DataFrame:
    """Unbroken possession by one team: who, when, the score from that team's side, and whether it was won in open play."""
    p = e[(e["event_type"] == "player_possession") & e["period"].isin([1, 2])].sort_values("frame_start")
    out, now, stopped = [], None, True
    for r in p.itertuples(index=False):
        restart = pd.notna(r.game_interruption_before) or stopped
        same = now is not None and now["period"] == r.period and now["team"] == r.team_id and not restart
        if not same:
            won = now is not None and now["period"] == r.period and now["team"] != r.team_id and not restart
            now = {"team": r.team_id, "period": int(r.period), "start": int(r.frame_start), "end": int(r.frame_end),
                   "lead": r.team_score - r.opponent_team_score, "won": won}
            out.append(now)
        now["end"] = max(now["end"], int(r.frame_end))
        stopped = pd.notna(r.game_interruption_after)
    return pd.DataFrame(out, columns=["team", "period", "start", "end", "lead", "won"])


def _frames(tracking, want: set[int]) -> dict[int, dict[int, float]]:
    """frame -> player -> x, for the frames we need. Reads a line at a time, because these files are large."""
    out = {}
    for line in tracking:
        head = line[:40].decode("utf-8", "ignore") if isinstance(line, bytes) else line[:40]
        try:
            n = int(head.split(":", 1)[1].split(",", 1)[0])
        except (IndexError, ValueError):
            if head.strip():
                raise Unreadable("The tracking file isn't in the expected format.") from None
            continue
        if n in want:
            try:
                out[n] = {int(p["player_id"]): float(p["x"]) for p in json.loads(line)["player_data"] if p.get("x") is not None}
            except (ValueError, KeyError, TypeError):
                raise Unreadable("The tracking file isn't in the expected format.") from None
            if len(out) == len(want):
                break
    return out


def state(lead) -> str:
    return "Ahead" if lead > 0 else "Behind" if lead < 0 else "Level"


def measure(m: dict, e: pd.DataFrame, tracking, us: int, date: str) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """(gaps, runs, tally) for one match, from our side. No player names are kept."""
    miss = [c for c in NEED if c not in e]
    if miss:
        raise Unreadable("The events file is missing these columns: " + ", ".join(miss) + ".")
    e = e.copy()
    for c in ("frame_start", "frame_end", "period", "team_id", "team_score", "opponent_team_score"):
        e[c] = pd.to_numeric(e[c], errors="coerce")
    e = e.dropna(subset=["frame_start", "frame_end", "period", "team_id"])
    if not set(m["teams"]) & set(e["team_id"]):
        raise Unreadable("The events and match details look like different matches.")
    s = spells(e)
    theirs = s[s["team"] != us]
    lost = theirs[theirs["won"] & (theirs["end"] - theirs["start"] >= WAIT * FPS)]
    want = {f for t in lost["start"] for f in (t, t + WAIT * FPS)}
    F = _frames(tracking, want) if want else {}
    ours = {k: r for k, (t, r) in m["roles"].items() if t == us}
    rows, unusable = [], 0
    for r in lost.itertuples(index=False):
        way = m["turn"][r.period - 1] * (1 if us == m["home"] else -1)
        seen = []
        for f in (r.start, r.start + WAIT * FPS):
            x = {k: way * v for k, v in F.get(f, {}).items() if k in ours}
            cb = [v for k, v in x.items() if ours[k] in CENTRAL]
            seen.append({k: v - np.mean(cb) for k, v in x.items() if ours[k] in WIDE} if len(cb) >= 2 else {})
        both = set(seen[0]) & set(seen[1])
        unusable += not both
        rows += [(date, r.period, state(-r.lead), WIDE[ours[k]], round(seen[0][k], 1), round(seen[1][k], 1)) for k in sorted(both)]
    gaps = pd.DataFrame(rows, columns=GAPS)
    t = theirs.assign(score=(-theirs["lead"]).map(state), minutes=(theirs["end"] - theirs["start"]) / FPS / 60)
    t = t.groupby(["period", "score"], as_index=False)["minutes"].sum()
    q = e[(e["event_type"] == "off_ball_run") & (e["event_subtype"] == "behind") & (e["team_id"] != us) & e["period"].isin([1, 2])]
    q = q.assign(score=(q["opponent_team_score"] - q["team_score"]).map(state), shots=q["lead_to_shot"].astype(str).str.lower().eq("true"))
    q = q.groupby(["period", "score"], as_index=False).agg(runs=("shots", "size"), shots=("shots", "sum"))
    runs = t.merge(q, on=["period", "score"], how="outer").fillna(0).rename(columns={"period": "half"}).assign(date=date)[RUNS]
    runs = runs.astype({"half": int, "runs": int, "shots": int}).round({"minutes": 2})
    return gaps, runs, {"losses": len(lost), "unusable": unusable}


def pack(gaps: pd.DataFrame, runs: pd.DataFrame) -> pd.DataFrame:
    """Both tables in one, so they're saved together or not at all."""
    t = pd.concat([gaps.assign(what="gap").astype(object), runs.assign(what="runs").astype(object)], ignore_index=True)
    return t.reindex(columns=SAVED)


def unpack(t: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    t = t.copy()
    for c in ("half", "gap_loss", "gap_5s", "runs", "shots", "minutes"):
        t[c] = pd.to_numeric(t[c], errors="coerce")
    return t[t["what"] == "gap"], t[t["what"] == "runs"]


def compare(g: pd.DataFrame, r: pd.DataFrame) -> pd.DataFrame:
    """One row for each back line and half. Expects a `back` column on both tables."""
    a = g.groupby(["back", "half"]).agg(moments=("gap_loss", "size"), gap_games=("date", "nunique"), gap_loss=("gap_loss", "median"),
                                         gap_5s=("gap_5s", "median"))
    b = r.groupby(["back", "half"]).agg(games=("date", "nunique"), runs=("runs", "sum"), shots=("shots", "sum"), minutes=("minutes", "sum"))
    t = b.join(a, how="outer").reset_index()
    t["runs_per_10"] = 10 * t["runs"] / t["minutes"].where(t["minutes"] > 0)
    return t
