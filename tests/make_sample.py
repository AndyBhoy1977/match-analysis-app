"""Writes made-up data for the tests. None of it is real."""
import os
import random

import pandas as pd


def write(folder):
    r = random.Random(4)
    rows = []
    for i, d in enumerate(pd.date_range("2030-08-03", periods=26, freq="5D")):
        a, b = r.randint(0, 3), r.randint(0, 3)
        done = i < 20
        rows.append({"date": f"{d:%Y-%m-%d}", "kickoff": "15:00", "venue": r.choice(["home", "away"]), "opponent": f"Team {i + 1}",
                     "competition": "League" if i % 5 else "Cup", "score": f"{a}-{b}" if done else "",
                     "ht_score": f"{r.randint(0, a)}-{r.randint(0, b)}" if done else "",
                     "formation": r.choice(["3-4-3", "4-2-3-1", "4-4-2"]) if done else "",
                     "opponent_formation": r.choice(["3-5-2", "4-3-3"]) if done else "",
                     "possession_pct": r.randint(30, 70) if done else "", "shots": r.randint(5, 20) if done and i > 8 else "",
                     "match_ref": "", "note": ""})
    pd.DataFrame(rows).to_csv(os.path.join(folder, "fixtures.csv"), index=False)
    pd.DataFrame([{"player": f"Player {i}", "position": "MF", "appearances": 16, "starts": 14, "minutes": 1200, "goals": 1}
                  for i in range(12)]).to_csv(os.path.join(folder, "players.csv"), index=False)
    pd.DataFrame([{"season": "2030/31", "problem": "Hamstring", "confirmed": "yes", "count": 2},
                  {"season": "2030/31", "problem": "Calf", "confirmed": "no", "count": 1}]).to_csv(
        os.path.join(folder, "availability.csv"), index=False)
    pd.DataFrame([{"lineup": "Last 5", "shape": "4-2-3-1", "order": i, "player": f"Player {i}", "starts": 3, "out_of": 5,
                   "left_club": "no"} for i in range(1, 12)]).to_csv(os.path.join(folder, "lineups.csv"), index=False)
    pd.DataFrame(columns=["date", "team", "x", "y", "xg", "goal"]).to_csv(os.path.join(folder, "shots.csv"), index=False)
    with open(os.path.join(folder, "settings.yaml"), "w") as f:
        f.write("team: Example Town\n")
