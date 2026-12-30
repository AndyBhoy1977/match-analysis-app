# Match analysis

A password-protected Streamlit app for comparing football matches: shape, possession, rest, results and pitch diagrams.

This repository holds code only. Match data, team details and passwords live elsewhere and should never be added here.

## Set it up

You need two GitHub repositories: this one (public is fine) and a **private** one for the data.

1. **Data repository.** Make a new private repository and add `fixtures.csv`, `players.csv`, `availability.csv`, `lineups.csv`,
   `shots.csv` and `settings.yaml` at the top level.
2. **Access token.** In GitHub, go to Settings > Developer settings > Fine-grained tokens. Give it access to the data repository
   only, with **Contents: Read and write**.
3. **Deploy.** On share.streamlit.io choose Create app, pick this repository and `streamlit_app.py`. Under Advanced settings,
   paste these secrets with your own values:

```toml
APP_PASSWORD = "a long password you share with your team"
DATA_REPO = "your-name/match-data"
GITHUB_TOKEN = "github_pat_..."
```

Nothing loads until the password is right. If a setting is missing, the app stays locked.
Anyone with write access to this repository can manage the deployed app, so keep that to people you trust.

## Update the data

Use **Add a match** in the app. You can type in a result, upload an Excel or CSV file, add shot locations or edit the tables.
For field tilt, add `final_third_passes` and `opp_final_third_passes`, and the app works out the percentage.
Any measure saved as `name` and `opp_name` shows under Match stats in Game by game. An optional `player_match.csv` adds average
positions and player numbers (columns: `date, team, number, player, on, off, across, up`, then any numbers you like).
An optional `notes.csv` (columns: `date, kind, title, note, written`) shows your written notes on the Comparison overview page.
A note with the kind `Next step` and no date becomes the last line of the three-line story at the top of that page.
An optional `tags` column in `fixtures.csv` marks unusual games (the allowed tags are listed in `app/data.py`). The sidebar can leave them out.
An optional `normal:` section in `settings.yaml` holds what's usual in your league: `late_share` (share of goals scored after half-time),
`late_games` (share of games in which a team concedes after half-time) and `source`.
An optional `halves.csv` (columns: `date, half`, then any of `possession_pct, xg, opp_xg, shots, opp_shots, big_chances,
opp_big_chances, final_third_passes, opp_final_third_passes`) adds first half against second half tables.
An optional `passes.csv` (columns: `date, half, up, across, end_up, end_across`, positions 0 to 100, attacking up) fills the
Pass direction page.
`phases.csv` (columns: `date, half, score, team, phase, seconds, times`) holds the counts behind Phases of play. Start it with just
the heading row; the page fills it from an uploaded event file, which is never saved.
`timeline.csv` (columns: `date, half, minute, added, team, kind, outside_box`) holds the shot and goal times behind Timeline. Start it with just
the heading row. The rules are at the top of `app/timeline.py`.
`behind.csv` (columns: `date, half, score, what, side, gap_loss, gap_5s, runs, shots, minutes`) holds the distances and counts behind Space
behind. Start it with just the heading row; the page fills it from SkillCorner-format files, which are never saved. Until then the page
shows an example worked out from [SkillCorner Open Data](https://github.com/SkillCorner/opendata) (see `app/example_behind_LICENCE.txt`).
Changes save to the private repository straight away, and each save is kept in its history.
If two people save at once, the second is asked to refresh rather than overwriting the first.

## Run it on your computer

```bash
pip install -r requirements.txt
APP_PASSWORD=test DATA_DIR=/path/to/data streamlit run streamlit_app.py
```

Run the tests with `pip install pytest` and `pytest`. They use made-up data.
