"""Rest and fixture congestion, worked out from the full fixture list."""

from __future__ import annotations

import pandas as pd


def flags(fixtures: pd.DataFrame, rule: str = "96h") -> pd.DataFrame:
    """Add days_rest, congested and run. rule: '96h' (under 96 hours since the last kick-off) or '8d'
    (third game inside eight days, plus any game within three days of a congested one)."""
    f = fixtures.sort_values("date").reset_index(drop=True).copy()
    ko = f["kickoff"].fillna("").astype(str).where(lambda s: s.str.match(r"^\d{1,2}:\d{2}$"), "15:00")
    start = f["date"] + pd.to_timedelta(ko + ":00")
    f["days_rest"] = f["date"].diff().dt.days
    if rule == "96h":
        f["congested"] = start.diff() < pd.Timedelta(hours=96)
    else:
        out = []
        for i, d in enumerate(f["date"]):
            busy = ((f["date"] > d - pd.Timedelta(days=8)) & (f["date"] <= d)).sum() >= 3
            out.append(bool(busy or (i and out[-1] and f.loc[i, "days_rest"] <= 3)))
        f["congested"] = out
    # A run is each congested game plus the games that led into it.
    member = f["congested"].copy()
    for i in f.index[f["congested"]]:
        if rule == "96h":
            member[i - 1] = True
        else:
            member |= (f["date"] > f.loc[i, "date"] - pd.Timedelta(days=8)) & (f["date"] <= f.loc[i, "date"])
    begins = member & (~member.shift(fill_value=False) | (f["days_rest"] > 4))
    f["run"] = begins.cumsum().where(member, 0)
    return f


def runs(f: pd.DataFrame) -> pd.DataFrame:
    rows = [{"start": g["date"].min(), "end": g["date"].max(), "games": len(g),
             "days": (g["date"].max() - g["date"].min()).days + 1, "opponents": ", ".join(g["opponent"])}
            for r, g in f[f["run"] > 0].groupby("run")]
    return pd.DataFrame(rows)


def label(r) -> str:
    if pd.isna(r["days_rest"]):
        return "first game"
    n = int(r["days_rest"])
    return f"{n} day{'' if n == 1 else 's'} since last match"
