import base64
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.dirname(os.path.abspath(__file__))]
import numpy as np
import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import make_sample
from app import behind, data, passes, phases, pitch, schedule, store, timeline

APP = os.path.join(ROOT, "streamlit_app.py")
PAGES = ["Start here", "Comparison overview", "Compare", "Pitch", "Formations", "Possession", "Pass direction", "Phases of play", "Space behind", "Fixture load", "Game by game", "Squad minutes",
         "Availability", "Glossary", "Add a match"]


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    make_sample.write(tmp_path)
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("APP_PASSWORD", "correct horse")
    st.cache_data.clear()
    return tmp_path


def page(name=None):
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state["in"] = True
    if name:
        at.session_state["page"] = name
    at.run()
    assert not at.exception, at.exception
    return at


def press(at, label):
    next(b for b in at.button if b.label == label).click().run()
    assert not at.exception, at.exception


def saved(folder):
    return pd.read_csv(os.path.join(folder, "fixtures.csv"), dtype=str)


def test_locked_until_the_password_is_right():
    at = AppTest.from_file(APP, default_timeout=60).run()
    seen = lambda: " ".join(str(x.value) for x in list(at.title) + list(at.markdown) + list(at.caption))
    assert "Example Town" not in seen() and not at.sidebar.radio and not at.metric
    at.text_input[0].set_value("wrong")
    press(at, "Open")
    assert at.error and not at.metric
    at.text_input[0].set_value("correct horse")
    press(at, "Open")
    assert at.metric


@pytest.mark.parametrize("gone", ["APP_PASSWORD", "DATA_DIR"])
def test_missing_settings_keep_it_locked(monkeypatch, gone):
    monkeypatch.delenv(gone)
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert at.info and not at.metric and not at.text_input
    assert not (gone == "APP_PASSWORD" and store.password_ok(""))


@pytest.mark.parametrize("name", PAGES)
def test_pages(name):
    page(name)


@pytest.mark.parametrize("name", ["Start here", "Compare", "Pitch", "Formations", "Possession", "Game by game"])
@pytest.mark.parametrize("comps,venue", [(["Cup"], "All"), (["Cup"], "Home"), ([], "All"), (["League", "Cup"], "Away")])
def test_filters(name, comps, venue):
    at = page(name)
    at.sidebar.multiselect(key="comps").set_value(comps)
    at.sidebar.radio(key="venue").set_value(venue)
    at.run()
    assert not at.exception, at.exception


def test_other_congestion_rule():
    at = page("Fixture load")
    at.radio(key="defn").set_value("8d").run()
    assert not at.exception


def test_congestion_rules():
    f = pd.DataFrame({"date": pd.to_datetime(["2030-01-01", "2030-01-05", "2030-01-08", "2030-01-20"]), "kickoff": "15:00",
                      "opponent": list("abcd")})
    assert schedule.flags(f)["congested"].tolist() == [False, False, True, False]
    assert schedule.flags(f, "8d")["congested"].tolist() == [False, False, True, False]
    assert schedule.runs(schedule.flags(f, "8d"))["games"].tolist() == [3]


def test_typed_result_is_saved(folder):
    at = page("Add a match")
    at.number_input[0].set_value(2)
    at.number_input[1].set_value(1)
    at.text_input[0].set_value("4-2-3-1")
    press(at, "Add this match")
    assert at.success and saved(folder)["score"].notna().sum() == 21
    page()  # a new visitor sees it


def test_half_time_check(folder):
    at = page("Add a match")
    at.number_input[2].set_value(3)
    at.number_input[3].set_value(0)
    press(at, "Add this match")
    assert at.error and saved(folder)["score"].notna().sum() == 20


@pytest.mark.parametrize("kind", ["csv", "xlsx"])
def test_upload_becomes_a_measure(folder, kind, tmp_path):
    d = saved(folder)["date"].tolist()
    u = pd.DataFrame({"date": d[:3] + ["2001-01-01"], "ppda": [11.2, 14.5, 9.8, 1]})
    f = tmp_path / f"up.{kind}"
    u.to_csv(f, index=False) if kind == "csv" else u.to_excel(f, index=False)
    at = page("Add a match")
    at.file_uploader[0].upload(f"m.{kind}", f.read_bytes(), "application/octet-stream").run()
    assert not at.exception and at.warning
    press(at, "Add these columns")
    at = page("Compare")
    assert "PPDA" in at.dataframe[0].value["Measure"].tolist()
    at.selectbox(key="over").set_value("ppda").run()
    assert not at.exception


@pytest.mark.parametrize("table", ["Squad minutes", "Availability", "Line-ups"])
def test_other_tables_open(table):
    at = page("Add a match")
    at.selectbox(key="which_table").set_value(table).run()
    assert not at.exception and not at.warning


def test_two_people_saving(folder):
    df, version = store.table("fixtures.csv")
    store.save("fixtures.csv", df.assign(note="first"), version, "")
    with pytest.raises(store.Conflict):
        store.save("fixtures.csv", df.assign(note="second"), version, "")
    assert (saved(folder)["note"] == "first").all()


def test_field_tilt_maths_and_checks(folder):
    f = saved(folder).head(4).assign(final_third_passes=["60", "", "0", "10"], opp_final_third_passes=["40", "", "0", ""],
                                     field_tilt=["", "35", "", ""])
    g = data.prepare(f)
    assert g["field_tilt"].tolist()[:2] == [60, 35] and g["field_tilt"].isna().tolist()[2:] == [True, True]
    assert len(data.problems(f)) == 2


def test_field_tilt_absent_then_uploaded(folder, tmp_path):
    at = page("Possession")
    assert any("No field tilt" in i.value for i in at.info)
    d = saved(folder)["date"].tolist()[:20]
    u = pd.DataFrame({"date": d, "final_third_passes": range(40, 60), "opp_final_third_passes": [50] * 20, "xg": [None] * 20})
    at = page("Add a match")
    at.file_uploader[0].upload("t.csv", u.to_csv(index=False).encode(), "text/csv").run()
    assert not at.warning
    press(at, "Add these columns")
    at = page("Possession")
    assert not any("No field tilt" in i.value for i in at.info)
    assert "Average field tilt" in [m.label for m in at.metric]
    at = page("Compare")
    assert "Field tilt %" in at.dataframe[0].value["Measure"].tolist()
    at.selectbox(key="split").set_value("Field tilt").run()
    assert not at.exception
    page("Game by game")


def test_field_tilt_typed(folder):
    at = page("Add a match")
    at.number_input(key="ftf").set_value(80)
    press(at, "Add this match")
    assert at.error
    at.number_input(key="fta").set_value(20)
    press(at, "Add this match")
    assert at.success and data.prepare(saved(folder))["field_tilt"].dropna().tolist() == [80]


def test_names_and_pairs():
    assert [data.nice(c) for c in ("xg", "opp_xg", "opp_long_balls", "sprints")] == ["xG", "Opponent xG", "Opponent long balls", "Sprints"]
    assert [p[1:] for p in data.pairs(["shots", "opp_shots", "xg", "opp_xg", "ppda"])] == [("xg", "opp_xg"), ("shots", "opp_shots")]


def test_player_match(folder):
    f = saved(folder)
    last = f[f["score"].notna()].index[-1]
    f.loc[last, ["shots", "opp_shots"]] = ["8", "12"]
    f.to_csv(folder / "fixtures.csv", index=False)
    assert "Players" not in [h.value for h in page("Game by game").subheader]
    rows = [{"date": f.loc[last, "date"], "team": t, "number": i, "player": f"P{i}", "on": 0 if i < 12 else 60,
             "off": 60 if i == 11 else 90, "across": 5 * i, "up": 6 * i, "distance_km": "" if i == 1 else 9}
            for t in ("us", "them") for i in range(1, 13)]
    pm = pd.DataFrame(rows)
    pm.to_csv(folder / "player_match.csv", index=False)
    st.cache_data.clear()
    assert not data.table_problems("player_match.csv", pd.read_csv(folder / "player_match.csv", dtype=str))
    assert not data.table_problems("player_match.csv", pm.assign(off=""))
    assert len(data.table_problems("player_match.csv", pm.assign(team="x", up=300, on=95))) == 3
    at = page("Game by game")
    assert {"Players", "Match stats"} <= {h.value for h in at.subheader}
    at.radio(key="pm_who").set_value("Finishing team").run()
    at.radio(key="pm_team").set_value("them").run()
    assert not at.exception
    at = page("Add a match")
    at.selectbox(key="which_table").set_value("Player match stats").run()
    assert not at.exception


def test_overview_notes(folder):
    f = saved(folder)
    done = f[f["score"].notna()].index
    f.loc[done[-2:], ["final_third_passes", "opp_final_third_passes"]] = ["60", "40"]
    f.to_csv(folder / "fixtures.csv", index=False)
    n = pd.DataFrame([{"date": "", "kind": "Finding", "title": "All", "note": "Together", "written": "2030-11-01"},
                      {"date": f.loc[done[-1], "date"], "kind": "Caution", "title": "One", "note": "Single", "written": "2030-11-01"}])
    n.to_csv(folder / "notes.csv", index=False)
    assert not data.table_problems("notes.csv", n) and len(data.table_problems("notes.csv", n.assign(kind="x", note="", date="1/2"))) == 3
    at = page("Comparison overview")
    assert len(at.dataframe[0].value) == 2
    assert sum("Together" in m.value or "Single" in m.value for m in at.markdown) == 2
    press(at, "Save note")
    assert at.error
    at.text_input(key="note_title").set_value("New")
    at.text_area(key="note_body").set_value("Line one\nline two")
    press(at, "Save note")
    assert at.success and pd.read_csv(folder / "notes.csv")["note"].tolist()[-1] == "Line one line two"
    assert any("Single" in m.value for m in page("Game by game").markdown)
    at = page("Add a match")
    at.selectbox(key="which_table").set_value("Notes").run()
    assert not at.exception


def test_minutes_table():
    pm = pd.DataFrame({"date": ["a", "b", "b"], "team": ["us", "us", "them"], "number": [1, 1, 1], "player": ["X", "X", "Y"],
                       "on": [0, 60, 0], "off": [90, 90, 90], "across": 50, "up": 50})
    assert data.minutes_table(pm).to_dict("records") == [{"Player": "X", "a": 90, "b": 30, "Total": 120}]
    assert data.minutes_table(pd.DataFrame()).empty


def test_halves(folder):
    f = saved(folder)
    done = f[f["score"].notna()]
    rows = [{"date": d, "half": h, "xg": .5 * h, "opp_xg": .2, "possession_pct": 50, "final_third_passes": 30, "opp_final_third_passes": 10}
            for d in done["date"].tail(6) for h in (1, 2)]
    h = pd.DataFrame(rows)
    h.to_csv(folder / "halves.csv", index=False)
    m = data.clean_halves(h, data.prepare(f))
    g = data.prepare(f).set_index("date")
    assert len(m) == 12 and (m["field_tilt"] == 75).all()
    assert all(m[m["date"] == d]["opp_goals"].sum() == g.loc[d, "ga"] for d in m["date"].unique())
    assert not data.table_problems("halves.csv", h)
    assert len(data.table_problems("halves.csv", pd.concat([h, h]).assign(xg=-1))) == 2
    assert "First half against second half" in [x.value for x in page("Comparison overview").subheader]
    assert "First half and second half" in [x.value for x in page("Game by game").subheader]
    at = page("Add a match")
    at.selectbox(key="which_table").set_value("Half-by-half stats").run()
    assert not at.exception


def test_pass_directions(folder):
    rng = np.random.default_rng(1)
    d = saved(folder)
    d = d[d["score"].notna()]["date"].tail(4).tolist()
    n = 800
    up, across = rng.uniform(5, 80, n), rng.uniform(5, 95, n)
    p = pd.DataFrame({"date": rng.choice(d, n), "half": rng.integers(1, 3, n), "up": up, "across": across,
                      "end_up": up + 10, "end_across": across - (across - 50) * .2})
    got = passes.cells(passes.clean(p))
    drawn = [q for q in got if q["forward"] is not None]
    assert sum(q["n"] for q in got) == n and len(drawn) > 40
    # every pass goes 10% up the pitch and 20% of the way in towards the middle, so the fit should find exactly that
    assert all(abs(q["forward"] - 10.5) < .01 and abs(q["sideways"] + (q["across"] - 50) * .2 * .68) < .01 for q in drawn)
    assert passes.cells(passes.clean(p.head(10))) == []
    assert any("No pass data" in i.value for i in page("Pass direction").info)
    assert not data.table_problems("passes.csv", p) and data.table_problems("passes.csv", p.assign(up=200))
    p.to_csv(folder / "passes.csv", index=False)
    st.cache_data.clear()
    at = page("Pass direction")
    assert at.dataframe
    at.selectbox(key="flow_split").set_value("Back three and back four").run()
    assert not at.exception


def test_half_luck():
    g = pd.DataFrame({"back": ["Back three"] * 2, "ga": [2, 1], "ht_ga": [0, 0]})
    o = data.half_luck(g, .5)[0]
    assert (o["first"], o["second"], round(o["p"], 3), o["extra"]) == (0, 3, .25, 1.5)


def events(date, *rows):
    return pd.DataFrame([(date, *r) for r in rows], columns=phases.NEED)


def test_phase_rules():
    e = events("2030-01-01",
               (1, 0, "us", 50, "restart"), (1, 4, "us", 40, "pass"),
               (1, 6, "them", 20, "control"), (1, 8, "them", 30, "pass"), (1, 11, "them", 72, "control"), (1, 12, "them", 80, "pass"),
               (1, 13, "them", 85, "shot"), (1, 13.5, "them", 100, "goal"),
               (1, 60, "us", 50, "restart"), (1, 80, "us", 50, "out"),
               (2, 0, "them", 50, "restart"), (2, 10, "them", 40, "out"))
    assert not phases.problems(e)
    c = phases.count(e)
    got = {(r.half, r.score, r.team, r.phase): (r.seconds, r.times) for r in c.itertuples()}
    assert got[1, "Level", "them", "Fast attack"][1] == 1 and got[1, "Level", "them", "Transition"][1] == 1
    assert {k[1] for k in got if k[0] == 2} == {"Behind"}
    assert sum(v[0] for k, v in got.items() if k[1] == "Behind" and k[0] == 1) == 20
    r = phases.compare(c, ["half"]).set_index("half")
    assert r.loc[1, "Fast defences"] == 1 and r.loc[2, "Fast defences"] == 0
    # a long clearance nobody controls isn't a fast attack, and neither is a slow move of the same length
    slow = events("2030-01-01", (1, 0, "them", 20, "restart"), (1, 6, "them", 45, "pass"), (1, 12, "them", 72, "control"), (1, 14, "them", 80, "pass"))
    clear = events("2030-01-01", (1, 0, "them", 20, "restart"), (1, 5, "them", 90, "out"))
    assert phases.count(slow)["times"].sum() == phases.count(clear)["times"].sum() == 0
    assert len(phases.problems(e.assign(half=3, up=200, second=9999, team="x", kind="y"))) == 5


def test_phase_page_uploads_counts_only(folder):
    d = saved(folder)
    d = d[d["score"].notna()]["date"].iloc[-1]
    pd.DataFrame(columns=phases.SAVED).to_csv(folder / "phases.csv", index=False)
    assert any("No event data" in i.value for i in page("Phases of play").info)
    e = events(d, (1, 0, "us", 50, "restart"), (1, 6, "them", 20, "control"), (1, 11, "them", 72, "control"), (1, 12, "them", 80, "pass"),
               (1, 20, "them", 90, "out"), (2, 0, "them", 50, "restart"), (2, 30, "them", 40, "out"))
    at = page("Phases of play")
    at.file_uploader[0].upload("e.csv", e.assign(date="1999-01-01").to_csv(index=False).encode(), "text/csv").run()
    press(at, "Count the phases")
    assert "No fixture" in at.error[0].value
    at.file_uploader[0].upload("e.csv", e.to_csv(index=False).encode(), "text/csv").run()
    press(at, "Count the phases")
    assert at.warning and at.dataframe[0].value["Fast defences"].sum() == 1
    press(at, "Save the counts")
    assert at.success and not at.warning
    kept = pd.read_csv(folder / "phases.csv")
    assert kept.columns.tolist() == phases.SAVED and kept["seconds"].sum() > 0
    at = page("Phases of play")
    at.radio(key="phase_score").set_value("Behind").run()
    assert not at.exception


def test_shapes():
    for s in ("4-2-3-1", "3-4-3", "4-1-4-1", "3-4-2-1", "5-4-1", "3-1-4-2"):
        p = pitch.spots(s)
        assert len(p) == 11 and len(set(p)) == 11 and all(0 < x < 100 and 0 < y < 100 for x, y in p)
    assert not pitch.spots("4-4-4") and not pitch.spots("") and not pitch.spots(None) and not pitch.spots("back four")


def test_shots_upload_and_map(folder):
    d = saved(folder)["date"].tolist()
    f = f"date,team,x,y,xg,goal\n{d[1]},us,90,50,0.4,yes\n{d[1]},them,80,30,,no\n".encode()
    at = page("Add a match")
    at.file_uploader(key="shots_up").upload("s.csv", f, "text/csv").run()
    press(at, "Save these shots")
    assert len(pd.read_csv(os.path.join(folder, "shots.csv"))) == 2
    at = page("Pitch")
    assert not [i for i in at.info if "No shot" in i.value]
    at.radio(key="who").set_value("them").run()
    assert not at.exception
    assert data.clean_shots(pd.DataFrame({"date": ["x"], "team": ["me"], "x": ["120"], "y": ["1"]}))[1]


class Reply:
    def __init__(self, code, body=None):
        self.status_code, self.body = code, body

    def json(self):
        return self.body


def test_github(monkeypatch):
    monkeypatch.delenv("DATA_DIR")
    monkeypatch.setenv("DATA_REPO", "me/data")
    monkeypatch.setenv("GITHUB_TOKEN", "tok")
    sent = {}
    monkeypatch.setattr(store.requests, "get", lambda url, **k: Reply(200, {"content": base64.b64encode(b"a\n1\n").decode(), "sha": "v1"}))
    df, v = store.table("fixtures.csv")
    assert v == "v1"
    monkeypatch.setattr(store.requests, "put", lambda url, **k: sent.update(k["json"], url=url) or Reply(200))
    store.save("fixtures.csv", df, v, "m")
    assert sent["sha"] == "v1" and base64.b64decode(sent["content"]) == b"a\n1\n" and "me/data" in sent["url"]
    monkeypatch.setattr(store.requests, "put", lambda url, **k: Reply(409))
    with pytest.raises(store.Conflict):
        store.save("fixtures.csv", df, v, "m")
    monkeypatch.setattr(store.requests, "get", lambda url, **k: Reply(401))
    with pytest.raises(store.StoreError, match="token") as e:
        store.table("fixtures.csv")
    assert "tok " not in str(e.value) and "me/data" not in str(e.value)


def test_story_and_sample():
    g = data.prepare(pd.DataFrame([dict(date=f"2030-08-0{i}", opponent="A", venue="home", competition="L", kickoff="", possession_pct="", shots="",
                                        opponent_formation="", match_ref="", note="", score=s, ht_score=h, formation=f)
                                   for i, s, h, f in ((1, "0-2", "0-1", "3-4-3"), (2, "1-1", "1-1", "3-4-3"), (3, "1-0", "0-0", "4-4-2"))]))
    s = data.story(g)
    assert s["Back three"] == {"games": 2, "hit": 1, "first": 2, "second": 1, "points": .5}
    assert s["Back four"]["hit"] == 0 and data.story(g[g["back"] == "Back four"]) is None
    assert data.sample(4) and not data.sample(5)
    assert list(data.summary(g, "back")["Sample"]) == ["Few games"] * 2
    assert "Sample" not in data.flag_few(pd.DataFrame({"a": [1]}), [5])


def test_tags(folder):
    at = page("Comparison overview")
    assert not [m for m in at.sidebar.multiselect if m.key == "skip"]
    before = saved(folder)
    game = at.selectbox(key="tag_game").value
    at.multiselect(key=f"tags_{game}").set_value(["Own goal", "Our red card"]).run()
    press(at, "Save tags")
    df = saved(folder)
    hit = df[df["tags"].notna()]
    assert len(hit) == 1 and set(data.tag_list(hit.iloc[0]["tags"])) == {"Own goal", "Our red card"}
    pd.testing.assert_frame_equal(df.drop(columns="tags"), before)
    assert "tags" not in data.extra_columns(df) and not data.problems(df.assign(match_ref=""))
    assert data.problems(df.assign(match_ref="", tags="Rainbow"))
    at = page("Compare")
    n = len(at.selectbox(key="game_a").options)
    at.multiselect(key="skip").set_value(["Own goal"]).run()
    assert not at.exception and len(at.selectbox(key="game_a").options) == n - 1
    at = page("Comparison overview")
    at.multiselect(key=f"tags_{game}").set_value([]).run()
    press(at, "Save tags")
    assert saved(folder)["tags"].isna().all()


def test_next_step_note(folder):
    pd.DataFrame([dict(date="", kind="Next step", title="Video", note="Watch the restarts.", written="2030-08-01")]).to_csv(
        os.path.join(folder, "notes.csv"), index=False)
    at = page("Comparison overview")
    said = [m.value for m in at.markdown if "Watch the restarts." in m.value]
    assert said == ["**What to try next:** Watch the restarts."]


def tracked(order=1):
    """One made-up match. Us = team 1 at home, attacking right in the first half. Left-back 12 m ahead of the centre-backs, then 4 m."""
    role = {1: (1, "GK"), 2: (1, "LCB"), 3: (1, "RCB"), 4: (1, "LB"), 9: (2, "CF")}
    meta = {"home_team": {"id": 1, "short_name": "Us"}, "away_team": {"id": 2, "short_name": "Them"},
            "home_team_side": ["left_to_right", "right_to_left"],
            "players": [{"id": k, "team_id": t, "player_role": {"acronym": a}} for k, (t, a) in role.items()]}
    base = dict(event_type="player_possession", event_subtype=None, team_score=0, opponent_team_score=0, game_interruption_before=None,
                game_interruption_after=None, lead_to_shot=False)
    ev = [base | dict(frame_start=a, frame_end=b, period=p, team_id=t) | x for a, b, p, t, x in (
        (10, 100, 1, 1, {}), (110, 200, 1, 2, {}),                               # a loss that counts
        (210, 220, 1, 1, {}), (225, 240, 1, 2, {}),                              # they lose it again too soon
        (250, 300, 1, 1, {"game_interruption_after": "throw_in_against"}), (400, 500, 1, 2, {"game_interruption_before": "throw_in_for"}),
        (1000, 1100, 2, 1, {"team_score": 1}), (1110, 1200, 2, 2, {"opponent_team_score": 1}))]
    ev.append(base | dict(event_type="off_ball_run", event_subtype="behind", frame_start=120, frame_end=130, period=1, team_id=2, lead_to_shot=True))
    ev.append(base | dict(event_type="off_ball_run", event_subtype="behind", frame_start=20, frame_end=30, period=1, team_id=1))
    ev.append(base | dict(event_type="off_ball_run", event_subtype="support", frame_start=120, frame_end=130, period=1, team_id=2))
    lines = []
    for f in range(1300):
        way = 1 if f < 900 else -1
        ahead = 12 if f in (110, 1110) else 4
        x = {1: -45, 2: -21, 3: -19, 4: -20 + ahead, 9: 0}
        lines.append(json.dumps({"frame": f, "player_data": [{"player_id": k, "x": way * v, "y": 0} for k, v in x.items()]}))
    return json.dumps(meta).encode(), pd.DataFrame(ev).to_csv(index=False).encode(), "\n".join(lines).encode()


def test_space_behind_rules():
    a, b, c = tracked()
    m, e = behind.details(a), pd.read_csv(io.BytesIO(b))
    g, r, n = behind.measure(m, e, io.BytesIO(c), 1, "2030-01-01")
    assert n == {"losses": 2, "unusable": 0}
    assert g[["half", "score", "side", "gap_loss", "gap_5s"]].values.tolist() == [[1, "Level", "Left", 12, 4], [2, "Ahead", "Left", 12, 4]]
    assert r[["half", "score", "runs", "shots"]].values.tolist() == [[1, "Level", 1, 1], [2, "Ahead", 0, 0]]
    back = behind.unpack(pd.read_csv(io.StringIO(behind.pack(g, r).to_csv(index=False)), dtype=str))
    assert back[0]["gap_loss"].tolist() == [12, 12] and back[1]["runs"].sum() == 1
    assert behind.measure(m, e, io.BytesIO(c), 2, "2030-01-01")[0].empty
    for bad in (b"{}", b"nope"):
        with pytest.raises(behind.Unreadable):
            behind.details(bad)
    with pytest.raises(behind.Unreadable):
        behind.measure(m, e.drop(columns="period"), io.BytesIO(c), 1, "x")
    with pytest.raises(behind.Unreadable):
        behind.measure(m, e, io.BytesIO(b"x,y\n1,2"), 1, "x")


def test_space_behind_page(folder):
    at = page("Space behind")
    assert "example" in at.info[0].value and len(at.dataframe[0].value) == 4
    pd.DataFrame(columns=behind.SAVED).to_csv(folder / "behind.csv", index=False)
    files = tracked()
    for w, (n, t) in enumerate((("m.json", "application/json"), ("e.csv", "text/csv"), ("t.jsonl", "application/jsonl"))):
        at.file_uploader[w].upload(n, files[w], t)
    at.run()
    assert not at.exception
    press(at, "Measure this match")
    assert at.warning and not at.info
    press(at, "Save the measurements")
    assert at.success and not at.warning
    kept = pd.read_csv(folder / "behind.csv")
    assert kept.columns.tolist() == behind.SAVED and (kept["what"] == "gap").sum() == 2
    at.radio(key="behind_score").set_value("Behind").run()
    assert not at.exception


def test_normal_benchmark(folder):
    assert not [m for m in page("Comparison overview").markdown if "What's normal" in m.value]
    with open(folder / "settings.yaml", "a") as f:
        f.write("\nnormal:\n  late_share: 0.6\n  late_games: 0.5\n  source: made-up seasons\n")
    store.refresh()
    at = page("Comparison overview")
    said = [m.value for m in at.markdown if "What's normal" in m.value]
    assert len(said) == 1 and "50% of games" in said[0] and "made-up seasons" in said[0]
    assert [m for m in at.markdown if "60.0% of the time" in m.value]


def timed(date="2030-01-01"):
    rows = [(1, 10, "", "us", "goal"), (1, 40, "", "them", "saved"), (1, 45, 2, "", "end"), (2, 45, "", "them", "missed"), (2, 60, "", "them", "goal"),
            (2, 70, "", "them", "own goal"), (2, 90, 3, "us", "blocked"), (2, 90, 5, "", "end")]
    return pd.DataFrame([(date, h, m, a, t, k, "") for h, m, a, t, k in rows], columns=timeline.COLUMNS).astype(str)


def test_timeline_rules():
    t = timed()
    ref = pd.DataFrame([dict(date="2030-01-01", score="1-2", ht_score="1-0")])
    assert not timeline.problems(t, ref)
    assert timeline.problems(t, ref.assign(score="1-1")) and timeline.problems(t, ref.assign(ht_score="0-0"))
    assert timeline.problems(t, ref.assign(date="2030-01-02")) and timeline.problems(t[t["kind"] != "end"], ref)
    assert len(timeline.problems(t.assign(half="3", minute="200", kind="x", team="y"), ref)) == 4
    p = timeline.prepare(t)
    assert p["state"].tolist() == ["Level", "Ahead", "Ahead", "Ahead", "Ahead", "Level", "Behind", "Behind"]
    assert p.groupby("half")["gone"].sum().to_dict() == {1: 47, 2: 50} and p["spell"].iloc[3] == "46-60"
    r = timeline.rates(p, ["half"]).set_index("half")
    assert r.at[2, "Shots against"] == 2 and r.at[2, "Goals against"] == 2 and r.at[2, "Scored from those shots"] == 1
    assert timeline.leads(p).iloc[0][["led", "conceded"]].tolist() == [True, True]


def test_timeline_page(folder):
    d = saved(folder)
    d = d[d["score"].notna() & (d["competition"] == "League")] if (d["competition"] == "League").any() else d[d["score"].notna()]
    game = d.iloc[-1]
    pd.DataFrame(columns=timeline.COLUMNS).to_csv(folder / "timeline.csv", index=False)
    at = page("Timeline")
    assert any("No timed events" in i.value for i in at.info)
    a, b = map(int, game["score"].split("-"))
    x, y = map(int, game["ht_score"].split("-"))
    rows = [(1, 20, "us")] * x + [(1, 30, "them")] * y + [(2, 60, "us")] * (a - x) + [(2, 70, "them")] * (b - y)
    f = pd.DataFrame([(game["date"], h, m, "", t, "goal", "") for h, m, t in rows] + [(game["date"], 1, 45, 1, "", "end", ""), (game["date"], 2, 90, 4, "", "end", "")],
                     columns=timeline.COLUMNS)
    at.file_uploader[0].upload("t.csv", f.iloc[:-1].to_csv(index=False).encode(), "text/csv").run()
    press(at, "Check and save")
    assert "end row" in at.error[0].value
    at.file_uploader[0].upload("t.csv", f.to_csv(index=False).encode(), "text/csv").run()
    press(at, "Check and save")
    assert at.success and not at.exception and len(pd.read_csv(folder / "timeline.csv")) == len(f)
