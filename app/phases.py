"""Phases of play counted from timed on-ball events.

The rules follow Jerome et al. (2024), Eur J Sport Sci 24:1627-1638, doi 10.1002/ejsc.12209, as closely as event data allows. They had
ball tracking. Here the ball is assumed to move in a straight line between one touch and the next, so times are estimates.

  fast attack   the ball goes more than 45 m up the pitch in under 8 s, with 2 or more touches in the opponent's half in that time.
                It lasts until 7 s after the 45 m, or until the ball is lost or goes out
  transition    the first 6 s after winning the ball in open play
  otherwise     by ball position: own half = build-up, next quarter = progression, last quarter = chance creation
Fast attacks take priority over transitions, and transitions over the rest. The other team is in the matching defensive phase.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

NEED = ["date", "half", "second", "team", "up", "kind"]
KINDS = ["pass", "control", "shot", "restart", "out", "goal"]
SAVED = ["date", "half", "score", "team", "phase", "seconds", "times"]
PHASES = ["Build-up", "Progression", "Chance creation", "Transition", "Fast attack"]
DEFENDING = {"Build-up": "High block", "Progression": "Mid block", "Chance creation": "Low block",
             "Transition": "Defensive transition", "Fast attack": "Fast defence"}
STEP, LENGTH = .5, 105


def problems(e: pd.DataFrame) -> list[str]:
    miss = [c for c in NEED if c not in e]
    if miss:
        return ["Missing columns: " + ", ".join(miss) + "."]
    out = []
    if pd.to_datetime(e["date"], errors="coerce", format="%Y-%m-%d").isna().any():
        out.append("Every date should look like 2026-08-15.")
    if not pd.to_numeric(e["half"], errors="coerce").isin([1, 2]).all():
        out.append("Half should be 1 or 2 in every row. Leave extra time out.")
    s = pd.to_numeric(e["second"], errors="coerce")
    if not ((s >= 0) & (s < 4500)).all():
        out.append("Second should count from the start of each half, so it begins again at 0 for the second half.")
    if not pd.to_numeric(e["up"], errors="coerce").between(0, 100).all():
        out.append("Up should run from 0 (that team's own goal) to 100 (the goal it's attacking).")
    if not e["team"].isin(["us", "them"]).all():
        out.append("Team should be us or them in every row.")
    if not e["kind"].isin(KINDS).all():
        out.append("Kind should be one of: " + ", ".join(KINDS) + ".")
    return out


def _spells(h: pd.DataFrame) -> list[dict]:
    """Unbroken spells of possession in one half: team, times, positions, and whether each was won in open play."""
    out, now, live, last = [], None, False, None
    for r in h.itertuples(index=False):
        if r.kind == "goal":
            now, live = None, False
            continue
        if r.kind == "out":
            if now:
                now["t"].append(r.second)
                now["up"].append(r.up if r.team == now["team"] else 100 - r.up)
            now, live = None, False
            continue
        fresh = r.kind == "restart" or now is None or r.team != now["team"] or r.second - now["t"][-1] > 15
        if fresh:
            won = live and r.kind != "restart" and last is not None and r.team != last
            if won and now and r.second - now["t"][-1] <= 15:
                # the old spell runs until the ball is taken
                now["t"].append(r.second)
                now["up"].append(100 - r.up)
            now = {"team": r.team, "t": [], "up": [], "touch": [], "won": won}
            out.append(now)
        now["t"].append(r.second)
        now["up"].append(r.up)
        if r.kind in ("pass", "control", "restart"):
            now["touch"].append((r.second, r.up))
        live, last = True, r.team
    return out


def _label(s: dict) -> tuple[np.ndarray, list[str], int]:
    """Half-second times, the phase at each, and the number of separate fast attacks."""
    t, up = np.array(s["t"], float), np.array(s["up"], float)
    end = t[-1] if t[-1] > t[0] else t[0] + STEP
    g = np.arange(t[0], end, STEP)
    p = np.interp(g, t, up)
    lab = np.where(p < 50, "Build-up", np.where(p < 75, "Progression", "Chance creation")).astype(object)
    if s["won"]:
        lab[g < t[0] + 6] = "Transition"
    n, i, reach = 0, 0, int(8 / STEP) - 1
    full = np.append(p, up[-1])
    clock = np.append(g, end)
    while i < len(g):
        ahead = np.flatnonzero((full[i:i + reach + 1] - full[i]) * LENGTH / 100 > 45)
        if len(ahead) and full[i + 1] > full[i]:
            touches = sum(clock[i] <= x < clock[i] + 8 and u > 50 for x, u in s["touch"])
            if touches >= 2:
                stop = clock[i + ahead[0]] + 7
                lab[(g >= g[i]) & (g < stop)] = "Fast attack"
                n += 1
                i = int(np.searchsorted(g, stop))
                continue
        i += 1
    return g, list(lab), n


def count(e: pd.DataFrame) -> pd.DataFrame:
    """Seconds and number of times for each phase, by game, half, score at the time (from our side) and team with the ball."""
    e = e[NEED].copy()
    e["order"] = range(len(e))
    for c in ("half", "second", "up"):
        e[c] = pd.to_numeric(e[c])
    rows = []
    for date, m in e.groupby("date"):
        lead = 0
        for half, h in m.sort_values(["half", "second", "order"]).groupby("half"):
            goals = [(r.second, 1 if r.team == "us" else -1) for r in h.itertuples() if r.kind == "goal"]
            for s in _spells(h):
                gap = lead + sum(v for t, v in goals if t <= s["t"][0])
                score = "Ahead" if gap > 0 else "Behind" if gap < 0 else "Level"
                _, lab, n = _label(s)
                for ph in set(lab):
                    times = n if ph == "Fast attack" else 1 if ph == "Transition" else 0
                    rows.append((date, half, score, s["team"], ph, lab.count(ph) * STEP, times))
                if s["won"] and "Transition" not in lab:  # a fast attack straight from the turnover
                    rows.append((date, half, score, s["team"], "Transition", 0, 1))
            lead += sum(v for _, v in goals)
    out = pd.DataFrame(rows, columns=SAVED)
    return out.groupby(SAVED[:5], as_index=False)[["seconds", "times"]].sum()


def compare(c: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    """One row per group: how much ball-in-play time there was, and how often we faced fast attacks and turnovers.
    Rates are per 30 minutes with the ball in play, about one half of football."""
    rows = []
    for k, g in c.groupby(by, sort=False):
        k = k if isinstance(k, tuple) else (k,)
        live = g["seconds"].sum() / 60
        if live <= 0:
            continue
        us, them = g[g["team"] == "us"], g[g["team"] == "them"]
        rate = lambda d, ph: 30 * d.loc[d["phase"] == ph, "times"].sum() / live
        rows.append(dict(zip(by, k)) | {
            "Games": g["date"].nunique(), "Ball in play (min)": live,
            "Fast defences": int(them.loc[them["phase"] == "Fast attack", "times"].sum()),
            "Fast defences per 30": rate(them, "Fast attack"), "Defensive transitions per 30": rate(them, "Transition"),
            "Fast attacks per 30": rate(us, "Fast attack"), "Our share of the ball %": 100 * us["seconds"].sum() / 60 / live})
    return pd.DataFrame(rows)
