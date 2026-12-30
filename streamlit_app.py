"""Match analysis: shape, possession, rest and results. The code is public; the data and team details are not."""

from __future__ import annotations

import html
import io
import os

import altair as alt
import pandas as pd
import streamlit as st
import yaml

from app import behind, data, look, passes, phases, pitch, schedule, store, timeline
from app.look import T

st.set_page_config(page_title="Match analysis", page_icon="⚽", layout="wide")
look.use(None)
look.css()
store.gate()
try:
    SETTINGS = yaml.safe_load(store.text("settings.yaml")[0]) or {}
    RAW, VERSION = store.table("fixtures.csv")
except store.StoreError as e:
    st.error(str(e))
    st.stop()
TEAM = SETTINGS.get("team") or "The team"
NORMAL = SETTINGS.get("normal") or {}  # optional: late_share, late_games and source, measured from past seasons of the league
look.use(SETTINGS.get("colours"))
look.css()
THREE, FOUR = T("one"), T("two")
BACK = alt.Scale(domain=["Back three", "Back four"], range=[THREE, FOUR])


# ---------------------------------------------------------------- helpers
def cfg(ch):
    return (ch.configure(background=T("bg")).configure_view(strokeWidth=0)
            .configure_axis(labelColor=T("muted"), titleColor=T("muted"), gridColor=T("grid"), domainColor=T("grid"),
                            tickColor=T("grid"), labelFontSize=12, titleFontSize=12)
            .configure_legend(labelColor=T("ink"), titleColor=T("muted"), labelFontSize=12, orient="top")
            .configure_title(color=T("ink"), fontSize=15, anchor="start"))


def note(text: str, title: str = "How to read this"):
    with st.expander(title):
        st.markdown(text)


def table(df: pd.DataFrame):
    st.dataframe(df, hide_index=True, width="stretch", column_config={
        c: st.column_config.NumberColumn(format="%.2f") for c in df.columns if c.endswith("a game")} | {
        "Possession %": st.column_config.NumberColumn(format="%.0f")})


def certainty(g: pd.DataFrame, by: str, a: str, b: str):
    """One line on how surprising each gap would be if the split made no difference."""
    x, y = g[g[by] == a], g[g[by] == b]
    pts, ga = data.shuffle_test(x["points"], y["points"]), data.shuffle_test(x["ga"], y["ga"])
    st.markdown(f"**How sure can we be?** If this split made no difference, a gap this big in points would turn up "
                f"{data.odds(pts)}, and in goals conceded {data.odds(ga)}. The app checks several splits, which makes "
                "a chance finding more likely than those figures suggest.")


def go(page: str):
    st.session_state["page"] = page


def record(g):
    c = g["result"].value_counts()
    return f"{c.get('Won', 0)}-{c.get('Drawn', 0)}-{c.get('Lost', 0)}"


def keep(df, name="fixtures.csv", version=VERSION, what="Update match data"):
    try:
        store.save(name, df.replace("", None).reset_index(drop=True), version, what)
    except store.Conflict:
        st.error("Not saved: someone else saved a change first. Press Refresh, then add yours again.")
        return
    except store.StoreError as e:
        st.error(str(e))
        return
    st.session_state["saved"] = True
    st.rerun()


def halves_table(m: pd.DataFrame, lead: list[str]):
    """Half-by-half numbers with readable headings. lead = the columns that say which row it is."""
    cols = [c for c in data.HALF_COLUMNS if c in m and m[c].notna().any()]
    t = m[lead + cols].copy()
    t["half"] = t["half"].map({1: "First", 2: "Second"})
    t = t.rename(columns=data.HALF_COLUMNS | {"half": "Half", "game": "Game", "back": "Back line"})
    f2 = {c: st.column_config.NumberColumn(format="%.2f") for c in ("xG for", "xG against")}
    f1 = {c: st.column_config.NumberColumn(format="%.1f") for c in ("Field tilt %",)}
    st.dataframe(t, hide_index=True, width="stretch", column_config=f2 | f1 | (
        {"Game": st.column_config.TextColumn(pinned=True)} if "Game" in t else {}))


def half_bars(t: pd.DataFrame, value: str, title: str, tips: list):
    """One bar for each back line and half. Not split into panels, because those don't shrink to fit a phone."""
    t = t.assign(row=t["Back line"] + ", " + t["Half"].str.lower() + " half")
    st.altair_chart(cfg(alt.Chart(t).mark_bar(cornerRadiusEnd=3).encode(
        x=alt.X(f"{value}:Q", title=title, axis=alt.Axis(tickCount=5)),
        y=alt.Y("row:N", title=None, sort=list(t["row"]), axis=alt.Axis(labelColor=T("ink"), labelLimit=200)),
        color=alt.Color("Back line:N", title=None, scale=BACK, legend=None),
        tooltip=["Back line", "Half"] + tips).properties(height=48 * len(t) + 40)), width="stretch")


def show_notes(n: pd.DataFrame):
    """Written notes, findings first. They are the team's own words, so no HTML is allowed through."""
    for kind, mark in (("Finding", ""), ("Caution", "Be careful: "), ("Question", "Still open: "), ("Next step", "Next: ")):
        for _, q in n[n["kind"] == kind].iterrows():
            st.markdown(f"**{mark}{q['title']}**  \n{q['note']}")


def footer():
    if SETTINGS.get("disclaimer"):
        st.divider()
        st.caption(SETTINGS["disclaimer"])


# ---------------------------------------------------------------- data and sidebar
EXTRAS = data.extra_columns(RAW)
ALL = data.add_measures(data.prepare(RAW), EXTRAS)
_f = schedule.flags(ALL)
ALL["days_rest"] = _f["days_rest"].to_numpy()
ALL["rest"] = ALL["days_rest"].map(lambda d: None if pd.isna(d) else "4 days or fewer" if d <= 4 else "5 days or more")

st.sidebar.title("Match analysis")
PAGES = ["Start here", "Comparison overview", "Add a match", "Timeline", "Compare", "Pitch", "Formations", "Possession", "Pass direction", "Phases of play",
         "Space behind", "Fixture load", "Game by game",
         "Squad minutes", "Availability",
         "Glossary"]
page = st.sidebar.radio("Page", PAGES, key="page")

GAME_PAGES = ("Start here", "Timeline", "Compare", "Pitch", "Formations", "Possession", "Pass direction", "Phases of play", "Space behind", "Game by game")
if page in GAME_PAGES:
    comps = list(dict.fromkeys(ALL.loc[ALL["result"].notna(), "competition"]))
    pick = st.sidebar.multiselect("Competitions", comps, default=["League One"] if "League One" in comps else comps,
                                  key="comps")
    venue = st.sidebar.radio("Venue", ["All", "Home", "Away"], horizontal=True, key="venue")
else:
    pick, venue = None, "All"
G = ALL[ALL["result"].notna()].copy()
if pick is not None:
    G = G[G["competition"].isin(pick)]
if venue != "All":
    G = G[G["venue"] == venue.lower()]
used = [t for t in data.TAGS if G["tags"].map(lambda v: t in data.tag_list(v)).any()]
if used and page in GAME_PAGES + ("Comparison overview",):
    skip = st.sidebar.multiselect("Leave out games tagged", used, key="skip", help="See whether a pattern holds without unusual games")
    before = len(G)
    G = G[~G["tags"].map(lambda v: bool(set(skip) & set(data.tag_list(v))))]
    if skip:
        st.sidebar.caption(f"{before - len(G)} games left out.")
SHAPED = G[G["back"].notna()]
c = st.sidebar.columns(2)
if c[0].button("Refresh", width="stretch", help="Load changes your teammates have saved"):
    store.refresh()
    st.rerun()
if c[1].button("Lock", width="stretch"):
    st.session_state.clear()
    st.rerun()

if page in GAME_PAGES and G.empty:
    st.title(page)
    st.info("No games match these filters. Add a competition or change the venue in the sidebar.")
    footer()
    st.stop()


def results_chart(d: pd.DataFrame, height=330):
    """Every game: possession across, result down, coloured by back line. Same-spot games are nudged apart."""
    d = d[d["possession_pct"].notna() & d["back"].notna()].sort_values("possession_pct").copy()
    d["game"] = d["opponent"] + " " + d["score"]
    d["day"] = d["date"].dt.strftime("%d %b %Y")
    lane = {"Won": 3, "Drawn": 2, "Lost": 1}
    d["y"] = d["result"].map(lane) + d.groupby("result").cumcount().mod(3).map({0: 0, 1: .2, 2: -.2})
    tip = [alt.Tooltip("game", title="Game"), alt.Tooltip("day", title="Date"), "venue", "formation",
           alt.Tooltip("opponent_formation", title="opponent formation"), alt.Tooltip("possession_pct", title="possession %")]
    lo, hi = min(20, d["possession_pct"].min() - 3), max(80, d["possession_pct"].max() + 3)
    x = lambda f: alt.X(f, title=f"{TEAM} possession (%)", scale=alt.Scale(domain=[lo, hi], zero=False),
                        axis=alt.Axis(grid=False, values=list(range(0, 101, 10))))
    y = alt.Y("y:Q", title=None, scale=alt.Scale(domain=[.5, 3.5]), axis=alt.Axis(
        values=[1, 2, 3], labelExpr="datum.value == 3 ? 'Won' : datum.value == 2 ? 'Drawn' : 'Lost'",
        labelColor=T("ink"), labelFontSize=14, ticks=False, domain=False))
    rule = alt.Chart(pd.DataFrame({"x": [50]})).mark_rule(color=T("muted"), strokeDash=[4, 4]).encode(x=x("x:Q"))
    pts = alt.Chart(d).mark_point(size=210, filled=True, opacity=1).encode(
        x=x("possession_pct:Q"), y=y, tooltip=tip,
        color=alt.Color("back:N", title=None, scale=BACK), shape=alt.Shape("back:N", title=None, scale=alt.Scale(
            domain=["Back three", "Back four"], range=["triangle-up", "circle"])))
    st.altair_chart(cfg((rule + pts).properties(height=height)), width="stretch")
    st.caption("Each marker is one game. Tap or hover to see which. The dashed line is half the ball.")


# ---------------------------------------------------------------- pages
if page == "Start here":
    look.banner(SETTINGS.get("banner") or TEAM)
    st.title(SETTINGS.get("title") or "What goes with the results?")
    st.markdown("This app puts each game's shape, possession and rest next to the result. It uses public match data, "
                "so it raises questions for the video and the staff. It doesn't give final answers.")
    last = G.iloc[-1]
    k = st.columns(4)
    k[0].metric("Games", len(G))
    k[1].metric("Won-drawn-lost", record(G))
    k[2].metric("Points a game", f"{G['points'].mean():.2f}")
    k[3].metric(f"Latest: {last['opponent']}", last["score"], help=f"{TEAM} score first")
    three, four = (SHAPED[SHAPED["back"] == b] for b in ("Back three", "Back four"))
    if len(three) and len(four):
        st.subheader("Shape is the clearest split" if data.shuffle_test(three["points"], four["points"]) is not None and
                     abs(three["points"].mean() - four["points"].mean()) >= 0.75 else "Back three and back four")
        st.markdown(f"With a back four, {TEAM} took **{four['points'].mean():.2f} points a game** and conceded "
                    f"{four['ga'].mean():.2f} ({len(four)} games). With a back three it was "
                    f"**{three['points'].mean():.2f}** and {three['ga'].mean():.2f} ({len(three)} games).")
        results_chart(SHAPED)
    nxt = ALL[ALL["result"].isna()]
    if len(nxt):
        st.subheader("Next up")
        f = schedule.flags(ALL)
        u = f[f["result"].isna()].head(5)
        table(pd.DataFrame({"Date": u["date"].dt.strftime("%a %d %b"), "Opponent": u["opponent"],
                            "Venue": u["venue"].str.title(), "Competition": u["competition"],
                            "Days since last match": u["days_rest"].astype("Int64")}))
    st.subheader("Where to go next")
    tiles = [("Comparison overview", "The games side by side, with the team's written notes."),
             ("Compare", "Put any two games, or two groups of games, side by side."),
             ("Pitch", "Starting shapes, regular line-ups and shots, drawn on a pitch."),
             ("Add a match", "Type in a result, or upload a file with your own measures."),
             ("Formations", "Back three against back four, with rest taken into account."),
             ("Possession", "Results with more of the ball, and with less."),
             ("Fixture load", "Busy runs so far, and the ones still to come."),
             ("Squad minutes", "Who has carried the league minutes.")]
    cols = st.columns(2)
    for i, (t, body) in enumerate(tiles):
        with cols[i % 2]:
            st.markdown(f"<div style='background:{T('panel')};border-radius:8px;padding:14px 16px;margin-bottom:8px'>"
                        f"<b style='color:{T('ink')}'>{html.escape(t)}</b><br><span style='color:{T('muted')};"
                        f"font-size:14px'>{html.escape(body)}</span></div>", unsafe_allow_html=True)
            st.button(f"Open {t}", key=f"go_{i}", on_click=go, args=(t,), width="stretch")

elif page == "Comparison overview":
    st.title("Comparison overview")
    if st.session_state.pop("saved", None):
        st.success("Saved. Your team will see it when they refresh.")
    st.caption("Every game with detailed stats, in all competitions. The tables update when you add a game. The notes "
               "don't, so check them against the tables as games come in.")
    D = G[G["field_tilt"].notna()].iloc[::-1]
    NOTES = data.clean_notes(store.optional("notes.csv"))
    league = G["competition"].mode().get(0)
    S = data.story(G[G["competition"] == league])
    if S:
        a_, b_ = S["Back three"], S["Back four"]
        st.subheader("The story in three lines")
        st.markdown(f"**What happened:** {TEAM} conceded after half-time in {a_['hit']} of {a_['games']} {league} games they started with a "
                    f"back three, and {b_['hit']} of {b_['games']} with a back four.")
        st.markdown(f"**Why it matters:** back-three games brought {a_['points']:.2f} points a game, against {b_['points']:.2f} with a back "
                    f"four. In the back-three games, {a_['first']} goals went in before half-time and {a_['second']} after.")
        if NORMAL.get("late_games"):
            nm = NORMAL["late_games"]
            st.markdown(f"**What's normal:** a team concedes after half-time in about {100 * nm:.0f}% of games. That would be about "
                        f"{nm * a_['games']:.0f} of the {a_['games']} back-three games and {nm * b_['games']:.0f} of the {b_['games']} "
                        f"back-four games. Source: {NORMAL.get('source', 'not given')}.")
        nx = NOTES[(NOTES["kind"] == "Next step") & (NOTES["date"] == "")]
        st.markdown("**What to try next:** " + (nx.iloc[-1]["note"] if len(nx) else "nothing written yet. Add a note with the type Next step."))
        few = [b.lower() for b in S if data.sample(S[b]["games"])]
        st.caption(("Few games with a " + " and a ".join(few) + ", so be careful. " if few else "") +
                   "The first two lines update with each result. This is the starting shape, and a pattern isn't a cause.")
    st.subheader("Side by side")
    if D.empty:
        st.info("No detailed stats yet. Add final-third passes and your other measures under Add a match.")
    else:
        num = lambda k: pd.to_numeric(D[k], errors="coerce") if k in D else pd.Series(float("nan"), index=D.index)
        t = pd.DataFrame({"Game": D["opponent"] + D["venue"].map({"home": " (h)", "away": " (a)"}).fillna(""),
                          "Score": D["score"], "Date": D["date"].dt.strftime("%d %b"),
                          "Back line": D["back"], "Possession %": num("possession_pct"), "Field tilt %": num("field_tilt"),
                          "xG for": num("xg"), "xG against": num("opp_xg"),
                          "xG per shot": num("xg") / num("shots").where(num("shots") > 0),
                          "Shots": num("shots"), "Shots against": num("opp_shots"),
                          "Distance (km)": num("distance_km"), "Sprints": num("sprints"),
                          "Competition": D["competition"], "Tags": D["tags"].replace("", None)})
        t = t.dropna(axis=1, how="all")
        two = {c: st.column_config.NumberColumn(format="%.2f") for c in ("xG for", "xG against", "xG per shot")}
        one = {c: st.column_config.NumberColumn(format="%.1f") for c in ("Field tilt %", "Distance (km)")}
        st.dataframe(t, hide_index=True, width="stretch", height=36 * len(t) + 40, column_config=two | one | {
            "Game": st.column_config.TextColumn(pinned=True), "Possession %": st.column_config.NumberColumn(format="%.0f")})
        st.caption(f"{len(D)} games so far. Blank means the source didn't give it. Swipe sideways for more columns.")
    HV = data.clean_halves(store.optional("halves.csv"), G)
    if len(HV):
        st.subheader("First half against second half")
        HV["game"] = HV["opponent"] + HV["venue"].map({"home": " (h)", "away": " (a)"}).fillna("")
        halves_table(HV, ["game", "back", "half"])
        by = data.halves_by_shape(HV)
        n_ = by.groupby("back")["Games"].max()
        if HV["date"].nunique() > 1:
            st.markdown("**Averages by back line**")
            by = data.flag_few(by.round(2), by["Games"])
            halves_table(by, ["back", "half", "Games"] + (["Sample"] if "Sample" in by else []))
        st.caption(f"Half-by-half stats so far: {n_.get('Back three', 0)} back-three and {n_.get('Back four', 0)} back-four games. "
                   "Goals change how both teams play, so check the score at half-time before reading a drop as a cause.")
    odds = data.half_luck(G[G["competition"] == league], NORMAL.get("late_share", .55))
    if odds:
        st.subheader("Could the second-half goals be luck?")
        t = data.flag_few(pd.DataFrame([{"Back line": o["back"], "Games": o["games"], "Conceded, first half": o["first"],
                           "Conceded, second half": o["second"],
                           "Extra after half-time, per game": f"{o['extra']:+.1f} ({o['range'][0]:+.1f} to {o['range'][1]:+.1f})",
                           "Luck alone": "less than 1 in 100" if o["p"] < .01 else f"about {100 * o['p']:.0f} in 100"} for o in odds]), [o["games"] for o in odds])
        st.dataframe(t, hide_index=True, width="stretch")
        w_ = {o["back"]: o["late"] for o in odds}
        if len(w_) == 2:
            a_, b_ = w_["Back three"], w_["Back four"]
            lo_, hi_ = data._spread(a_, b_)
            st.markdown(f"After half-time, back-three games have {a_.mean() - b_.mean():+.1f} goals conceded a game compared with back-four "
                        f"games (likely range {lo_:+.1f} to {hi_:+.1f}).")
        note(f"This uses every {league} game with a half-time score. The brackets show the likely range (95%), found by resampling whole "
             "games.\n\n**Luck alone** is how often a gap at least this big would turn up if nothing special were happening. It works "
             "game by game, because goals in the same game affect each other. It assumes the half with more goals conceded is the "
             f"second one {100 * NORMAL.get('late_share', .55):.1f}% of the time. " +
             (f"That's the share of goals scored after half-time in {NORMAL['source']}.\n\n" if NORMAL.get("late_share") and NORMAL.get("source")
              else "That's an assumption, so check it against your league.\n\n") +
             "Treat a low number as a reason to look closer, not as proof. The pattern was spotted first and tested afterwards, and "
             "it doesn't say why it happens. Opponents, venue and score aren't accounted for.", "How this works, and its limits")
    st.subheader("What the games say together")
    whole = NOTES[(NOTES["date"] == "") & (NOTES["kind"] != "Next step")]
    if whole.empty:
        st.info("No notes yet.")
    show_notes(whole)
    PM = store.optional("player_match.csv")
    mins = data.minutes_table(PM)
    if len(mins):
        st.subheader("Minutes across these games")
        names = ALL.assign(d=ALL["date"].dt.strftime("%Y-%m-%d")).drop_duplicates("d").set_index("d")["opponent"]
        cols_ = {c: f"{pd.Timestamp(c):%d %b} {names.get(c, '')}".strip() for c in mins.columns if c not in ("Player", "Total")}
        st.dataframe(mins.rename(columns=cols_), hide_index=True, width="stretch", height=36 * min(len(mins), 12) + 40,
                     column_config={"Player": st.column_config.TextColumn(pinned=True)})
        st.caption("Only games with player data, so this isn't a player's whole workload. Minutes show who played, not who was tired.")
    st.subheader("Game notes")
    for i in G.index[::-1]:
        q = NOTES[NOTES["date"] == f"{G.loc[i, 'date']:%Y-%m-%d}"]
        if len(q):
            with st.expander(f"{G.loc[i, 'opponent']} ({G.loc[i, 'venue']}) · {G.loc[i, 'score']} · {G.loc[i, 'date']:%d %b}", expanded=True):
                show_notes(q)
    if len(G):
        with st.expander("Tag a game"):
            st.markdown("Mark anything that could make a game's numbers unusual. No tag means nobody has marked one, not that it's been checked.")
            names_ = {i: f"{G.loc[i, 'opponent']} · {G.loc[i, 'date']:%d %b} · {G.loc[i, 'score']}" for i in G.index[::-1]}
            i_ = st.selectbox("Game", list(names_), format_func=names_.get, key="tag_game")
            now = [t for t in data.tag_list(G.loc[i_, "tags"]) if t in data.TAGS]
            got = st.multiselect("Tags", data.TAGS, default=now, key=f"tags_{i_}")
            if st.button("Save tags", type="primary", width="stretch", disabled=got == now):
                df = RAW.copy()
                if "tags" not in df:
                    df["tags"] = None
                at = (pd.to_datetime(df["date"], errors="coerce") == G.loc[i_, "date"]) & (df["opponent"] == G.loc[i_, "opponent"])
                df["tags"] = df["tags"].astype(object)
                df.loc[at, "tags"] = "; ".join(got)
                keep(df, what="Tag a game")
    if len(NOTES):
        st.caption(f"Notes last written {pd.to_datetime(NOTES['written'], errors='coerce').max():%d %b %Y}.")
        with st.expander("Add a note"):
            with st.form("note", border=False, clear_on_submit=False):
                about = {"All the games together": ""} | {
                    f"{G.loc[i, 'opponent']} · {G.loc[i, 'date']:%d %b}": f"{G.loc[i, 'date']:%Y-%m-%d}" for i in G.index[::-1]}
                a_ = st.selectbox("About", list(about), key="note_about")
                k_ = st.selectbox("Type", data.NOTE_KINDS, key="note_kind")
                h_ = st.text_input("Heading", key="note_title")
                b_ = st.text_area("Note", key="note_body")
                sent = st.form_submit_button("Save note", type="primary", width="stretch")
            if sent:
                if not h_.strip() or not b_.strip():
                    st.error("Add a heading and a note.")
                else:
                    old, v = store.table("notes.csv")
                    new = {"date": about[a_], "kind": k_, "title": h_.strip(), "note": " ".join(b_.split()),
                           "written": f"{pd.Timestamp.now():%Y-%m-%d}"}
                    keep(pd.concat([old, pd.DataFrame([new])], ignore_index=True), "notes.csv", v, "Add a note")
        st.caption("To change or delete a note, go to Add a match, then Edit the tables, then Notes.")

elif page == "Compare":
    st.title("Compare")
    M = data.measures(G, EXTRAS)
    t1, t2, t3, t4 = st.tabs(["Two games", "Two groups", "Any two measures", "Over the season"])
    label = lambda j: f"{G.loc[j, 'date']:%d %b %Y} · {G.loc[j, 'opponent']} ({G.loc[j, 'venue']}) · {G.loc[j, 'score']}"
    fmt = lambda v: "Not recorded" if pd.isna(v) else f"{v:.2f}".rstrip("0").rstrip(".")
    with t1:
        if len(G) < 2:
            st.info("You need at least two games. Change the filters in the sidebar.")
        else:
            opts = list(G.index[::-1])
            c = st.columns(2)
            a = c[0].selectbox("Game A", opts, format_func=label, key="game_a")
            b = c[1].selectbox("Game B", opts, index=1, format_func=label, key="game_b")
            A, B = G.loc[a], G.loc[b]
            na, nb = f"A: {A['opponent']}", f"B: {B['opponent']}"
            avg = G[list(M)].mean().where(G[list(M)].count() > 1)
            text = lambda v: "Not recorded" if v is None or pd.isna(v) or v == "" else str(v)
            rows = [{"Measure": n, na: text(A[k]), nb: text(B[k]), "Average": ""} for n, k in (
                ("Result", "result"), ("Score", "score"), ("Venue", "venue"), ("Shape", "formation"),
                ("Opponent shape", "opponent_formation"))]
            rows += [{"Measure": n, na: fmt(A[k]), nb: fmt(B[k]), "Average": "" if pd.isna(avg[k]) else fmt(avg[k])} for k, n in M.items()]
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", height=36 * len(rows) + 40)
            st.caption(f"Average = every game with that measure, out of {len(G)} in the current filters. Blank if only one game has it.")
            st.subheader("Against the season's range")
            pos = []
            for k, n in M.items():
                if G[k].count() < 5:
                    continue
                lo, hi = G[k].min(), G[k].max()
                for who, r in ((na, A), (nb, B)):
                    if pd.notna(r[k]) and hi > lo:
                        pos.append({"Measure": n, "Game": who, "at": (r[k] - lo) / (hi - lo), "Value": fmt(r[k]),
                                    "Lowest": fmt(lo), "Highest": fmt(hi)})
            if pos:
                order = list(dict.fromkeys(x["Measure"] for x in pos))
                y = alt.Y("Measure:N", sort=order, title=None, axis=alt.Axis(labelColor=T("ink"), labelLimit=220, grid=True))
                ch = alt.Chart(pd.DataFrame(pos)).mark_point(size=170, filled=True, opacity=.9).encode(
                    y=y, x=alt.X("at:Q", title=None, scale=alt.Scale(domain=[0, 1]), axis=alt.Axis(
                        values=[0, 1], labelExpr="datum.value == 0 ? 'season low' : 'season high'", grid=False)),
                    color=alt.Color("Game:N", title=None, scale=alt.Scale(domain=[na, nb], range=[THREE, FOUR])),
                    shape=alt.Shape("Game:N", title=None, scale=alt.Scale(domain=[na, nb], range=["triangle-up", "circle"])),
                    tooltip=["Game", "Measure", "Value", "Lowest", "Highest"])
                st.altair_chart(cfg(ch.properties(height=34 * len(order) + 60)), width="stretch")
                st.caption("Each marker shows where that game sits between the lowest and highest value. Higher isn't always better. "
                           "Measures with fewer than five games are left out.")
    with t2:
        SPLITS = {"Back line": "back", "Formation": "formation", "Opponent formation": "opponent_formation", "Venue": "venue",
                  "Days since last match": "rest", "Possession": "ball", "Field tilt": "territory", "Result": "result", "Competition": "competition"}
        ok = {n: k for n, k in SPLITS.items() if G[k].nunique() > 1}
        if not ok:
            st.info("These games can't be split into two groups. Change the filters in the sidebar.")
        else:
            by = ok[st.selectbox("Split the games by", list(ok), key="split")]
            vals = list(G[by].value_counts().index)
            c = st.columns(2)
            ga = c[0].selectbox("Group A", vals, key=f"ga_{by}")
            gb = c[1].selectbox("Group B", [v for v in vals if v != ga], key=f"gb_{by}")
            X, Y = G[G[by] == ga], G[G[by] == gb]
            rows = [{"Measure": n, ga: fmt(X[k].mean()), gb: fmt(Y[k].mean()),
                     "Difference (A minus B)": "" if pd.isna(X[k].mean() - Y[k].mean()) else f"{X[k].mean() - Y[k].mean():+.2f}",
                     "Games with data": f"{X[k].count()} v {Y[k].count()}",
                     "Sample": data.sample(min(X[k].count(), Y[k].count()))} for k, n in M.items()]
            st.markdown(f"**{ga}:** {len(X)} games, {record(X)}. **{gb}:** {len(Y)} games, {record(Y)}.")
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", height=36 * len(rows) + 40)
            st.caption(f"Averages per game. Won-drawn-lost is shown above the table. Few games = under {data.FEW} in either group.")
            m = st.selectbox("Show every game for", list(M), format_func=M.get, key="gm",
                             index=list(M).index("ga") if "ga" in M else 0)
            d = pd.concat([X, Y]).dropna(subset=[m]).copy()
            if len(d):
                d["game"], d["n"] = d["opponent"] + " " + d["score"], d.groupby([by, m]).cumcount()
                whole = bool((d[m] % 1 == 0).all())
                ax = alt.Axis(format="d", tickMinStep=1) if whole else alt.Axis()
                for g_, colour in ((ga, THREE), (gb, FOUR)):
                    q = d[d[by] == g_]
                    if q.empty:
                        continue
                    ch = alt.Chart(q).mark_circle(size=120, opacity=1, color=colour).encode(
                        x=alt.X(f"{m}:Q", title=M[m], axis=ax, scale=alt.Scale(
                            domain=[float(d[m].min()), float(d[m].max()) + (0 if d[m].nunique() > 1 else 1)], padding=16)),
                        y=alt.Y("n:Q", title=None, axis=None, scale=alt.Scale(domain=[-1, max(4, int(d["n"].max()) + 1)])),
                        tooltip=[alt.Tooltip("game", title="Game"), alt.Tooltip(m, title=M[m]), "formation", "venue"])
                    st.altair_chart(cfg(ch.properties(height=240, title=f"{g_}: average {fmt(q[m].mean())}")), width="stretch")
                p = data.shuffle_test(X[m].dropna(), Y[m].dropna())
                st.markdown("**How sure can we be?** " + ("There are too few games in one group to check." if p is None else
                            f"If the split made no difference, a gap this big would turn up {data.odds(p)}. "
                            "The more splits you try, the more likely one looks interesting by chance."))
    with t3:
        keys = list(M)
        if len(keys) < 2:
            st.info("You need at least two measures with data.")
        else:
            c = st.columns(3)
            xk = c[0].selectbox("Across", keys, format_func=M.get, key="xk", index=keys.index("possession_pct") if "possession_pct" in keys else 0)
            yk = c[1].selectbox("Up", [k for k in keys if k != xk], format_func=M.get, key="yk")
            cn = c[2].selectbox("Colour by", ["Back line", "Result", "Venue", "Days since last match"], key="ck")
            ck = {"Back line": "back", "Result": "result", "Venue": "venue", "Days since last match": "rest"}[cn]
            d = G.dropna(subset=[xk, yk]).copy()
            if d.empty:
                st.info("No game has both of these measures.")
            else:
                d["game"], d[ck] = d["opponent"] + " " + d["score"], d[ck].fillna("Not recorded")
                axis = lambda c_: alt.Axis(format="d", tickMinStep=1) if (d[c_] % 1 == 0).all() else alt.Axis()
                scale = BACK if ck == "back" and d[ck].isin(BACK.domain).all() else alt.Scale(range=[THREE, FOUR, "#E07A6A", "#9AA0A6"])
                ch = alt.Chart(d).mark_circle(size=170, opacity=.9).encode(
                    x=alt.X(f"{xk}:Q", title=M[xk], axis=axis(xk), scale=alt.Scale(zero=False, padding=16)),
                    y=alt.Y(f"{yk}:Q", title=M[yk], axis=axis(yk), scale=alt.Scale(zero=False, padding=16)),
                    color=alt.Color(f"{ck}:N", title=None, scale=scale),
                    tooltip=[alt.Tooltip("game", title="Game"), alt.Tooltip(xk, title=M[xk]), alt.Tooltip(yk, title=M[yk]), "formation"])
                st.altair_chart(cfg(ch.properties(height=380)), width="stretch")
                st.caption(f"{len(d)} of {len(G)} games have both measures. Games with the same values sit on top of each other.")

    with t4:
        c = st.columns(2)
        k_ = c[0].selectbox("Measure", list(M), format_func=M.get, key="over")
        n_ = c[1].slider("Games in the rolling average", 2, 10, 5, key="roll")
        d = G.dropna(subset=[k_]).sort_values("date").copy()
        d["game"], d["avg"] = d["opponent"] + " " + d["score"], d[k_].rolling(n_).mean()
        d["back"] = d["back"].fillna("Not recorded")
        xs = alt.X("date:T", title=None, axis=alt.Axis(format="%d %b", grid=False))
        pts = alt.Chart(d).mark_circle(size=130, opacity=.9).encode(
            x=xs, y=alt.Y(f"{k_}:Q", title=M[k_], scale=alt.Scale(zero=False, padding=14)),
            color=alt.Color("back:N", title=None, scale=alt.Scale(domain=["Back three", "Back four", "Not recorded"],
                                                                  range=[THREE, FOUR, "#9AA0A6"])),
            tooltip=[alt.Tooltip("game", title="Game"), alt.Tooltip(k_, title=M[k_]), "formation"])
        ln = alt.Chart(d.dropna(subset=["avg"])).mark_line(color=T("ink"), strokeWidth=2.5).encode(x=xs, y="avg:Q")
        st.altair_chart(cfg((ln + pts).properties(height=360)), width="stretch")
        st.caption(f"Dots are games. The line is the average of the last {n_} games with this measure.")

elif page == "Pitch":
    st.title("Pitch")
    t1, t2, t3, t4 = st.tabs(["Game shapes", "Back three v back four", "Regular line-ups", "Shot map"])
    with t1:
        D = G[G["back"].notna()]
        if D.empty:
            st.info("No shapes recorded for these games. Change the filters in the sidebar.")
        else:
            j = st.selectbox("Game", list(D.index[::-1]), key="pitch_game", format_func=lambda j:
                             f"{G.loc[j, 'date']:%d %b %Y} · {G.loc[j, 'opponent']} ({G.loc[j, 'venue']}) · {G.loc[j, 'score']}")
            r = D.loc[j]
            theirs = r["opponent_formation"] if isinstance(r["opponent_formation"], str) else "shape not recorded"
            a, b = st.columns([3, 2])
            with a:
                if not pitch.matchup(r["formation"], r["opponent_formation"], TEAM, r["opponent"]):
                    st.info("This shape can't be drawn. It needs to add up to ten outfield players, such as 4-2-3-1.")
            with b:
                st.markdown(f"<span style='color:{THREE}'>●</span> **{html.escape(TEAM)}** {html.escape(str(r['formation']))}, attacking up  \n"
                            f"<span style='color:{FOUR}'>■</span> **{html.escape(str(r['opponent']))}** {html.escape(theirs)}, attacking down",
                            unsafe_allow_html=True)
                st.metric("Score", r["score"], f"{r['ht_score']} at half-time" if isinstance(r["ht_score"], str) else None,
                          delta_color="off", delta_arrow="off")
                st.metric("Possession", "Not recorded" if pd.isna(r["possession_pct"]) else f"{r['possession_pct']:.0f}%")
            st.caption("Textbook positions for each starting shape. They don't show where players stood or how the shape moved.")
    with t2:
        M2 = data.measures(G, EXTRAS)
        c = st.columns(2)
        for col, back, key in ((c[0], "Back three", "one"), (c[1], "Back four", "two")):
            d = SHAPED[SHAPED["back"] == back]
            with col:
                st.subheader(back)
                if d.empty:
                    st.info("No games in the current filters.")
                    continue
                top = d["formation"].value_counts().index[0]
                pitch.shape(top, key, f"{back}, most often {top}")
                st.markdown(f"**{len(d)} games, {record(d)}.** Most often a {top}.")
                m = st.columns(2)
                m[0].metric("Points a game", f"{d['points'].mean():.2f}")
                m[1].metric("Conceded a game", f"{d['ga'].mean():.2f}")
                if d["ht_ga"].notna().any():
                    m[0].metric("Conceded, first half", int(d["ht_ga"].sum()))
                    m[1].metric("Conceded, second half", int(d["sh_ga"].sum()))
        q = SHAPED.assign(opp=SHAPED["opponent_formation"].map(data.back_line)).dropna(subset=["opp"])
        if len(q):
            st.subheader("Shape against shape")
            h = q.groupby(["back", "opp"]).agg(games=("points", "size"), pts=("points", "mean"), ga=("ga", "mean")).reset_index()
            h["label"] = h.apply(lambda v: f"{v.pts:.2f} pts · {v.games} game{'' if v.games == 1 else 's'}", axis=1)
            e = alt.Chart(h).encode(x=alt.X("opp:N", title="opponent", axis=alt.Axis(labelAngle=0, labelColor=T("ink"), orient="top")),
                                    y=alt.Y("back:N", title=TEAM, axis=alt.Axis(labelColor=T("ink"))))
            box = e.mark_rect(cornerRadius=6, stroke=T("bg"), strokeWidth=6).encode(
                color=alt.Color("pts:Q", legend=None, scale=alt.Scale(domain=[0, 3], range=[T("panel"), T("accent")])),
                tooltip=[alt.Tooltip("games", title="Games"), alt.Tooltip("pts", title="Points a game", format=".2f"),
                         alt.Tooltip("ga", title="Conceded a game", format=".2f")])
            txt = e.mark_text(fontSize=15, fontWeight=600).encode(text="label:N", color=alt.condition(
                "datum.pts > 1.6", alt.value(T("bg")), alt.value(T("ink"))))
            st.altair_chart(cfg((box + txt).properties(height=230)), width="stretch")
            st.caption("Points a game for each pairing of back lines. Check the number of games before reading much into one box.")
    with t3:
        try:
            lu = store.table("lineups.csv")[0]
        except store.StoreError:
            lu = pd.DataFrame()
        if lu.empty:
            st.info("No line-ups saved yet. Add one under Add a match, in Edit the tables.")
        else:
            c = st.columns(min(2, lu["lineup"].nunique()))
            for n, (name, d) in enumerate(lu.groupby("lineup", sort=False)):
                d = d.assign(order=pd.to_numeric(d["order"], errors="coerce")).sort_values("order")
                with c[n % len(c)]:
                    st.subheader(name)
                    st.markdown(f"Main shape: {d['shape'].iloc[0]}")
                    ps = [{"name": x.player, "starts": pd.to_numeric(x.starts, errors="coerce"),
                           "out_of": pd.to_numeric(x.out_of, errors="coerce"), "gone": x.left_club == "yes"} for x in d.itertuples()]
                    if not pitch.lineup(d["shape"].iloc[0], ps, f"{name}: " + ", ".join(p["name"] for p in ps)):
                        st.info("This line-up can't be drawn. It needs 11 players and a shape such as 4-2-3-1.")
            st.caption("The number is games started, and the ring shows it as a share of the matches. Grey players have left the club. "
                       "All competitions, so periods can reach into last season.")
    with t4:
        try:
            sh_ = data.clean_shots(store.table("shots.csv")[0])[0]
        except store.StoreError:
            sh_ = pd.DataFrame(columns=["date", "team", "x", "y", "xg", "goal"])
        sh_ = sh_[sh_["date"].isin(set(G["date"].dt.strftime("%Y-%m-%d")))] if len(sh_) else sh_
        if sh_.empty:
            st.info("No shot locations yet. When you have event data, upload a shots file under Add a match and the map appears here.")
        else:
            opp_ = dict(zip(G["date"].dt.strftime("%Y-%m-%d"), G["opponent"]))
            c = st.columns(2)
            who = c[0].radio("Shots by", ["us", "them"], horizontal=True, format_func={"us": TEAM, "them": "Opponents"}.get, key="who")
            pickd = c[1].selectbox("Games", ["All"] + sorted(sh_["date"].unique(), reverse=True), key="shot_game",
                                   format_func=lambda v: "All games" if v == "All" else f"{v} · {opp_.get(v, '')}")
            d = sh_[(sh_["team"] == who) & ((pickd == "All") | (sh_["date"] == pickd))]
            pitch.shots([{"x": v.x, "y": v.y, "xg": None if pd.isna(v.xg) else v.xg, "goal": v.goal == "yes"} for v in d.itertuples()],
                        f"{len(d)} shots, {int((d['goal'] == 'yes').sum())} goals")
            k = st.columns(3)
            k[0].metric("Shots", len(d))
            k[1].metric("Goals", int((d["goal"] == "yes").sum()))
            k[2].metric("xG", f"{d['xg'].sum():.2f}" if d["xg"].notna().any() else "Not recorded")
            st.caption("Filled = goal. A bigger circle is a better chance, where xG is recorded. Both teams are drawn attacking up the page.")

elif page == "Formations":
    st.title("Formations")
    st.caption("Starting shapes, and the results that came with them. Use the sidebar to change competition or venue.")
    if SHAPED.empty:
        st.info("No formations recorded for these games.")
    else:
        n = SHAPED["formation"].value_counts()
        k = st.columns(3)
        k[0].metric("Most used", n.index[0], f"{n.iloc[0]} of {len(SHAPED)} games", delta_color="off", delta_arrow="off")
        k[1].metric("Shapes used", len(n))
        k[2].metric("Changed from the game before", f"{int(SHAPED['formation'].ne(SHAPED['formation'].shift()).iloc[1:].sum())}"
                    f" of {len(SHAPED) - 1}")
        st.subheader("Back three or back four")
        table(data.summary(SHAPED, "back", ["Back four", "Back three"]))
        results_chart(SHAPED)
        if SHAPED["back"].nunique() == 2:
            certainty(SHAPED, "back", "Back three", "Back four")
        halves = SHAPED[SHAPED["ht_ga"].notna()].groupby("back")[["ht_ga", "sh_ga"]].mean().reindex(["Back four", "Back three"]).dropna()
        if len(halves) == 2:
            st.subheader("When are goals conceded?")
            n_ = SHAPED[SHAPED["ht_ga"].notna()]["back"].value_counts().reindex(halves.index)
            table(pd.DataFrame({"Group": halves.index, "Games": n_.to_numpy(), "First half, a game": halves["ht_ga"].round(2),
                                "Second half, a game": halves["sh_ga"].round(2)}))
            st.caption("Grouped by starting shape. It may have changed before the second-half goals.")
        st.subheader("Does rest explain it?")
        r = SHAPED.dropna(subset=["days_rest"]).copy()
        r["group"] = r["back"] + r["days_rest"].map(lambda d: ", 4 days or fewer" if d <= 4 else ", 5 days or more")
        table(data.summary(r, "group", [b + s for s in (", 4 days or fewer", ", 5 days or more")
                                        for b in ("Back four", "Back three")]))
        st.subheader("Each formation")
        table(data.summary(SHAPED, "formation", list(n.index)))
        note("- These are starting shapes. They don't show changes during a game.\n"
             "- The head coach picks a shape for a reason. A back three may be used against stronger opponents or when "
             "players are missing, and that could explain the results.\n"
             + (f"- {SETTINGS['shape_note']}\n" if SETTINGS.get("shape_note") else "") +
             "- Some groups hold only a few games. Check the Games column first.", "Before you blame the shape")

elif page == "Possession":
    st.title("Possession")
    st.caption(f"How results changed with {TEAM}'s share of the ball.")
    P = G[G["possession_pct"].notna()]
    if P.empty:
        st.info("No possession recorded for these games.")
    else:
        table(data.summary(P, "ball", ["Under 50%", "Exactly 50%", "Over 50%"]))
        results_chart(P)
        if {"Under 50%", "Over 50%"} <= set(P["ball"]):
            certainty(P, "ball", "Under 50%", "Over 50%")
        st.subheader("Shape and possession together")
        s = P[P["back"].notna()].copy()
        s["group"] = s["back"] + s["possession_pct"].map(lambda p: ", under half the ball" if p < 50 else ", half or more")
        table(data.summary(s, "group", [b + x for x in (", under half the ball", ", half or more")
                                        for b in ("Back four", "Back three")]))
        note("Low possession doesn't cause wins. A team that is losing often gets more of the ball because the opponent "
             "sits deeper, so the score can drive possession as well as the other way round. Testing this properly "
             "needs possession while the score was level.")
    st.subheader("Field tilt")
    st.markdown(f"Field tilt is {TEAM}'s share of all final-third passes in a game. Possession shows who had the ball. "
                "Field tilt shows who had it near the other team's goal.")
    F = G[G["field_tilt"].notna()].copy()
    if F.empty:
        st.info("No field tilt yet. Add final-third passes for both teams under Add a match, and it's worked out for you.")
    else:
        k = st.columns(3)
        k[0].metric("Average field tilt", f"{F['field_tilt'].mean():.1f}%")
        k[1].metric("Average possession, same games", "Not recorded" if F["possession_pct"].isna().all() else f"{F['possession_pct'].mean():.0f}%")
        k[2].metric("Games with field tilt", f"{len(F)} of {len(G)}")
        if len(F) < 10:
            st.caption("Too few games to read a pattern from yet.")
        table(data.summary(F, "territory", ["Tilt under 50%", "Exactly 50%", "Tilt over 50%"]))
        if {"Tilt under 50%", "Tilt over 50%"} <= set(F["territory"]):
            certainty(F, "territory", "Tilt under 50%", "Tilt over 50%")
        by = F[F["back"].notna()].groupby("back")["field_tilt"].agg(["mean", "size"])
        if len(by) == 2:
            st.markdown("**By starting shape:** " + ", ".join(
                f"{b.lower()} {by.loc[b, 'mean']:.1f}% ({by.loc[b, 'size']} game{'' if by.loc[b, 'size'] == 1 else 's'})"
                for b in ("Back four", "Back three")) + ".")
        d = F[F["possession_pct"].notna()].copy()
        if len(d):
            d["game"], d["shape"] = d["opponent"] + " " + d["score"], d["back"].fillna("Not recorded")
            lo = max(0, min(20, d[["possession_pct", "field_tilt"]].min().min() - 5))
            hi = min(100, max(80, d[["possession_pct", "field_tilt"]].max().max() + 5))
            ax = lambda f_, t_, C: C(f_, title=t_, scale=alt.Scale(domain=[lo, hi], zero=False), axis=alt.Axis(grid=False))
            same = alt.Chart(pd.DataFrame({"a": [lo, hi]})).mark_line(color=T("muted"), strokeDash=[4, 4]).encode(
                x=ax("a:Q", "possession (%)", alt.X), y=ax("a:Q", "field tilt (%)", alt.Y))
            pts = alt.Chart(d).mark_circle(size=170, opacity=.95).encode(
                x=ax("possession_pct:Q", "possession (%)", alt.X), y=ax("field_tilt:Q", "field tilt (%)", alt.Y),
                color=alt.Color("shape:N", title=None, scale=alt.Scale(domain=["Back three", "Back four", "Not recorded"],
                                                                       range=[THREE, FOUR, "#9AA0A6"])),
                tooltip=[alt.Tooltip("game", title="Game"), alt.Tooltip("possession_pct", title="Possession %"),
                         alt.Tooltip("field_tilt", title="Field tilt %", format=".1f"), "formation"])
            st.altair_chart(cfg((same + pts).properties(height=380)), width="stretch")
            st.caption(f"Above the dashed line, {TEAM} had more of the final-third passing than their possession suggests. "
                       "Below it, more of their possession was away from the opponent's goal.")
        note("Field tilt shows territory, not chances. Teams that are losing often push forward, so a high tilt can follow "
             "from the score. Use one data source for every game, because sources mark out the final third differently.",
             "Field tilt limits")

elif page == "Pass direction":
    st.title("Pass direction")
    st.markdown("Shading shows where passes start. Arrows show which way they usually go from there. The team attacks up the page.")
    P = passes.clean(store.optional("passes.csv"))
    P = P.merge(G.assign(date=G["date"].dt.normalize())[["date", "back", "opponent"]], on="date", how="inner")
    if P.empty:
        st.info("No pass data yet. This page needs the start and end point of every pass, in a file called passes.csv in the data repo.")
        note("One row for each of your team's passes, with these columns:\n\n"
             "- `date`: the match date, such as 2026-08-15\n- `half`: 1 or 2\n"
             "- `up`, `across`: where the pass started, from 0 to 100. Up runs from your own goal to the other goal. Across runs from the "
             "left touchline to the right\n- `end_up`, `end_across`: where it ended, on the same scales", "What the file needs")
    else:
        c = st.columns(2)
        split = c[0].selectbox("Compare", ["First half and second half", "Back three and back four"], key="flow_split")
        if split.startswith("First"):
            pick_ = c[1].selectbox("Games", ["All games"] + [b for b in ("Back three", "Back four") if (P["back"] == b).any()], key="flow_only")
            P = P if pick_ == "All games" else P[P["back"] == pick_]
            sides = [("First half", P[P["half"] == 1], "one"), ("Second half", P[P["half"] == 2], "one")]
        else:
            pick_ = c[1].selectbox("Half", ["Whole match", "First half", "Second half"], key="flow_only2")
            P = P if pick_ == "Whole match" else P[P["half"] == (1 if pick_ == "First half" else 2)]
            sides = [("Back three", P[P["back"] == "Back three"], "one"), ("Back four", P[P["back"] == "Back four"], "two")]
        maps = [passes.cells(d) for _, d, _ in sides]
        tops = [max((q["n"] / len(d) for q in m), default=0) for m, (_, d, _) in zip(maps, sides)]
        for col, m, (name_, d, colour) in zip(st.columns(2), maps, sides):
            with col:
                st.subheader(name_)
                if m:
                    pitch.flow(m, max(tops) * len(d), colour, f"{name_}: usual pass direction from each area")
                else:
                    st.info(f"Needs at least {passes.FEWEST} passes. There are {len(d)}.")
        t = pd.DataFrame({n_: passes.summary(d) for n_, d, _ in sides if len(d)})
        if len(t.columns):
            table(t.map(lambda v: f"{v:g}").rename_axis("Measure").reset_index())
        note("- **Arrows are averages.** If half the passes go left and half go right, the arrow points straight on.\n"
             "- **No arrow** means fewer than three passes started there.\n"
             "- **Shading is each map's share of its own passes,** so the two sides compare fairly.\n"
             "- **The score matters.** Teams that are behind usually play further forward.\n"
             "- The idea comes from David Sumpter's *Soccermatics*. This is a simple version of it.")

elif page == "Phases of play":
    st.title("Phases of play")
    st.markdown("How often the other team breaks quickly, and what happens each time the ball is lost. The aim is to see whether that "
                "changes after half-time, and whether it changes before or after a goal goes in.")
    if st.session_state.pop("saved", None):
        st.success("Saved. Your team will see it when they refresh.")
    C = store.optional("phases.csv").reindex(columns=phases.SAVED)
    held = st.session_state.get("phase_try")
    if held is not None:
        st.warning("Showing counts from the file you just uploaded, which aren't saved yet.")
        C = pd.concat([C[~C["date"].isin(held["date"])], held], ignore_index=True)
    for k_ in ("half", "seconds", "times"):
        C[k_] = pd.to_numeric(C[k_], errors="coerce")
    known = G.assign(date=G["date"].dt.strftime("%Y-%m-%d"))[["date", "back", "opponent"]]
    C = C.merge(known, on="date", how="inner")
    C = C[C["back"].notna()]
    if C.empty:
        st.info("No event data yet. This page needs a list of timed touches for both teams. Upload one below.")
    else:
        w = st.radio("Score at the time", ["Any score", "Level or ahead", "Behind"], horizontal=True, key="phase_score")
        X = C if w == "Any score" else C[C["score"] == "Behind"] if w == "Behind" else C[C["score"] != "Behind"]
        X = X.assign(Half=X["half"].map({1: "First", 2: "Second"})).rename(columns={"back": "Back line"}).sort_values(["Back line", "half"])
        cmp_ = phases.compare(X, ["Back line", "Half"])
        if cmp_.empty:
            st.info("No play at that score in these games.")
        else:
            st.subheader("Fast defences by half")
            half_bars(cmp_, "Fast defences per 30", "per 30 minutes of ball in play", [
                "Games", alt.Tooltip("Ball in play (min):Q", format=".0f"), "Fast defences", alt.Tooltip("Fast defences per 30:Q", format=".1f")])
            f1 = st.column_config.NumberColumn(format="%.1f")
            st.dataframe(cmp_, hide_index=True, width="stretch", column_config={c_: f1 for c_ in cmp_ if "per 30" in c_} | {
                c_: st.column_config.NumberColumn(format="%.0f") for c_ in ("Ball in play (min)", "Our share of the ball %")})
            if (cmp_["Ball in play (min)"] < 30).any():
                st.caption("Some rows have under 30 minutes of ball in play, so a single break moves the rate a lot.")
            st.subheader("Where the time went")
            q = X.assign(Phase=[p_ if t_ == "us" else phases.DEFENDING.get(p_, p_) for p_, t_ in zip(X["phase"], X["team"])])
            q = q.pivot_table(index="Phase", columns=["Back line", "Half"], values="seconds", aggfunc="sum", fill_value=0)
            q = (100 * q / q.sum()).round(1)
            q.columns = [f"{a_}, {b_.lower()} half %" for a_, b_ in q.columns]
            order_ = [p_ for p_ in phases.PHASES + list(phases.DEFENDING.values()) if p_ in q.index]
            st.dataframe(q.loc[order_].reset_index(), hide_index=True, width="stretch", height=36 * len(order_) + 40)
        note("- **Fast defence:** the other team moves the ball more than 45 m up the pitch in under 8 seconds, with at least two touches in "
             "your half.\n- **Defensive transition:** the first 6 seconds after losing the ball in open play.\n"
             "- **High, mid and low block:** the other team has the ball in its own half, the next quarter of the pitch, or the last quarter.\n"
             "- **Score at the time:** choose Level or ahead to see how games looked before the team was chasing. If fast defences rise "
             "there after half-time, chasing the game isn't the reason.\n"
             "- Times are estimates, because the ball is assumed to travel straight from one touch to the next.\n"
             "- The rules come from [Jerome and others, 2024](https://doi.org/10.1002/ejsc.12209). There's no agreed standard for phases. "
             "That study didn't compare formations.")
    with st.expander("Add event data", expanded=held is not None):
        st.markdown("Upload a CSV with one row for each touch by either team. **Only the counts are saved, never the file itself.**\n\n"
                    "- `date`: the match date, such as 2026-08-15\n- `half`: 1 or 2\n- `second`: seconds since that half kicked off\n"
                    "- `team`: us or them\n- `up`: how far up the pitch, from 0 (that team's own goal) to 100 (the goal it's attacking)\n"
                    "- `kind`: pass, control, shot, restart (any dead-ball kick or throw), out (ball leaves play or the game stops) or goal. "
                    "For an own goal, put the team that benefits.")
        up_ = st.file_uploader("Event file", type="csv", key="phase_file")
        if up_ is not None and st.button("Count the phases", width="stretch"):
            try:
                ev = pd.read_csv(up_, dtype=str)
            except Exception:
                ev = pd.DataFrame()
            bad = phases.problems(ev)
            gone = [] if bad else sorted(set(ev["date"]) - set(ALL["date"].dt.strftime("%Y-%m-%d")))
            if bad or ev.empty:
                st.error(" ".join(bad) or "That file couldn't be read as a CSV.")
            elif gone:
                st.error("No fixture on these dates: " + ", ".join(gone) + ".")
            else:
                st.session_state["phase_try"] = phases.count(ev)
                st.rerun()
        if held is not None:
            c = st.columns(2)
            if c[0].button("Save the counts", type="primary", width="stretch"):
                try:
                    old, v = store.table("phases.csv")
                except store.StoreError as e_:
                    st.error(str(e_))
                else:
                    del st.session_state["phase_try"]
                    keep(pd.concat([old[~old["date"].isin(held["date"])], held], ignore_index=True), "phases.csv", v, "Update phase counts")
                    st.session_state["phase_try"] = held  # only reached if saving failed
            if c[1].button("Discard", width="stretch"):
                del st.session_state["phase_try"]
                st.rerun()

elif page == "Timeline":
    st.title("Timeline")
    st.markdown("When the shots and goals happen. This checks whether opponents create more after half-time, or just score more.")
    if st.session_state.pop("saved", None):
        st.success("Saved. Your team will see it when they refresh.")
    raw_ = store.optional("timeline.csv").reindex(columns=timeline.COLUMNS)
    t = timeline.prepare(raw_) if len(raw_) else pd.DataFrame()
    known = G.assign(date=G["date"].dt.strftime("%Y-%m-%d"))[["date", "back", "opponent", "score", "ht_score", "venue"]]
    t = t.merge(known, on="date", how="inner") if len(t) else t
    if t.empty:
        st.info("No timed events for these games yet. Upload some below.")
    else:
        t["Half"] = t["half"].map({1: "First", 2: "Second"})
        H = t[t["back"].notna()].rename(columns={"back": "Back line"}).sort_values(["Back line", "half", "date"], kind="stable")
        num = lambda f_, *c_: {k: st.column_config.NumberColumn(format=f_) for k in c_}
        if len(H):
            st.subheader("More shots, or more goals?")
            a_ = timeline.rates(H, ["Back line", "Half"])
            half_bars(a_, "Shots against per 45", "shots against per 45 minutes", ["Games", "Shots against", alt.Tooltip("Shots against per 45:Q", format=".1f")])
            half_bars(a_, "Goals against", "goals against", ["Games", "Goals against"])
            a_["Shots that went in %"] = 100 * a_["Scored from those shots"] / a_["Shots against"].where(a_["Shots against"] > 0)
            a_ = data.flag_few(a_, a_["Games"])
            st.dataframe(a_[["Back line", "Half", "Games"] + (["Sample"] if "Sample" in a_ else []) + ["Shots against", "Shots against per 45", "Goals against",
                         "Shots that went in %", "Shots for per 45"]], hide_index=True, width="stretch",
                         column_config=num("%.1f", "Shots against per 45", "Shots for per 45") | num("%.0f%%", "Shots that went in %"))
            st.caption("Goals against includes own goals, which aren't shots.")
            st.subheader("After half-time, by the score at the time")
            b_ = timeline.rates(H[H["half"] == 2], ["Back line", "state"]).rename(columns={"state": "Score at the time"})
            b_["o"] = b_["Score at the time"].map({k: i for i, k in enumerate(timeline.STATES)})
            b_ = b_.sort_values(["Back line", "o"])
            st.dataframe(b_[["Back line", "Score at the time", "Minutes", "Shots against per 45", "Goals against", "Goals for", "Games"]], hide_index=True,
                         width="stretch", column_config=num("%.1f", "Shots against per 45") | num("%.0f", "Minutes"))
            L_ = timeline.leads(H).merge(known[["date", "back", "score"]], on="date")
            for bk_, q in L_[L_["led"]].groupby("back"):
                won_ = sum(int(x.split("-")[0]) > int(x.split("-")[1]) for x in q["score"])
                st.markdown(f"**{bk_}:** led at some point after half-time in {len(q)} games, conceded while leading in {int(q['conceded'].sum())}, won {won_}.")
            st.subheader("When goals go in against us")
            z = H[H["scored"] & (H["team"] == "them")].groupby(["Back line", "spell"]).size().reindex(
                pd.MultiIndex.from_product([sorted(H["Back line"].unique()), timeline.SPELLS], names=["Back line", "spell"]), fill_value=0).rename("Goals").reset_index()
            st.altair_chart(cfg(alt.Chart(z).mark_bar(cornerRadiusEnd=3).encode(
                x=alt.X("spell:N", title="minute (stoppage time goes in 31-45 and 76-90)", sort=timeline.SPELLS, axis=alt.Axis(labelAngle=0)),
                xOffset=alt.XOffset("Back line:N"), y=alt.Y("Goals:Q", title="goals against", axis=alt.Axis(tickMinStep=1)),
                color=alt.Color("Back line:N", title=None, scale=BACK, legend=alt.Legend(orient="top")), tooltip=["Back line", "spell", "Goals"]).properties(height=240)),
                width="stretch")
            n_ = H.groupby("Back line")["date"].nunique()
            st.caption("Totals, not averages: " + ", ".join(f"{v} {k.lower()} games" for k, v in n_.items()) + ".")
        st.subheader("One game")
        names_ = {r_.date: f"{r_.opponent} ({'h' if r_.venue == 'home' else 'a'}) {r_.score} · {pd.Timestamp(r_.date):%d %b}"
                  for r_ in known.iloc[::-1].itertuples() if r_.date in set(t["date"])}
        d_ = st.selectbox("Game", list(names_), format_func=names_.get, key="tl_game", label_visibility="collapsed")
        q = t[(t["date"] == d_) & (t["shot"] | t["scored"] | (t["kind"] == "red card"))]
        q = q.assign(Team=q["team"].map({"us": TEAM, "them": names_[d_].split(" (")[0]}), Event=q["kind"].str.capitalize(),
                     Minute=q["minute"].astype(str) + q["clock"].sub(q["minute"]).map(lambda v: f"+{v}" if v else ""),
                     Type=q["kind"].map(lambda v: "Goal" if v in timeline.GOALS else "Red card" if v == "red card" else "Shot"))
        st.altair_chart(cfg(alt.Chart(q).mark_point(filled=True, opacity=.85).encode(
            x=alt.X("minute:Q", title="minute", scale=alt.Scale(domain=[0, 90]), axis=alt.Axis(values=[0, 15, 30, 45, 60, 75, 90])),
            y=alt.Y("Team:N", title=None, sort=[TEAM]), size=alt.Size("Type:N", scale=alt.Scale(domain=["Shot", "Goal", "Red card"], range=[60, 260, 200]), legend=None),
            shape=alt.Shape("Type:N", title=None, scale=alt.Scale(domain=["Shot", "Goal", "Red card"], range=["circle", "diamond", "square"]), legend=alt.Legend(orient="top")),
            color=alt.Color("Team:N", scale=alt.Scale(domain=[TEAM, names_[d_].split(" (")[0]], range=[T("one"), T("two")]), legend=None),
            tooltip=["Team", "Event", "Minute"]).properties(height=170)), width="stretch")
        st.caption("Stoppage time is shown at 45 and 90.")
        note("- **Shots that went in:** if shots against stay level but more go in, either the chances got better, the finishing or goalkeeping changed, "
             "or it's luck. Shot times can't tell you which. You'd need xG for each shot.\n"
             "- **Score at the time:** teams that are ahead usually face more shots, so compare back lines at the same score.\n"
             "- **Back line** is the shape at kick-off. It doesn't follow changes during the game.\n"
             "- Rates use the time played, including stoppage time.\n- The times come from match commentary, so they're to the minute.")
    with st.expander("Add timed events"):
        st.markdown("Upload a CSV with these columns: `date, half, minute, added, team, kind, outside_box`. Any game in the file replaces what's saved for that date.\n\n"
                    f"- `team`: us or them\n- `kind`: {', '.join(timeline.KINDS)}\n- For an own goal, put the team that benefits.\n"
                    "- Each half needs one `end` row, with stoppage time in `added`.\n\nGoals have to add up to the scores already in the app.")
        up_ = st.file_uploader("Timed events", type="csv", key="tl_file")
        if up_ is not None and st.button("Check and save", type="primary", width="stretch"):
            try:
                new = pd.read_csv(up_, dtype=str)
            except Exception:
                new = pd.DataFrame()
            ref = ALL.assign(date=ALL["date"].dt.strftime("%Y-%m-%d"))[["date", "score", "ht_score"]]
            bad = timeline.problems(new, ref) if len(new) else ["That file couldn't be read, or it's empty."]
            if bad:
                st.error(" ".join(bad[:5]))
            else:
                try:
                    old, v = store.table("timeline.csv")
                except store.StoreError as e_:
                    st.error(str(e_))
                else:
                    keep(pd.concat([old[~old["date"].isin(new["date"])], new[timeline.COLUMNS]]).sort_values("date", kind="stable"), "timeline.csv", v, "Update timeline")

elif page == "Space behind":
    st.title("Space behind")
    st.markdown("When the ball is lost, how far ahead of the centre-backs are the full-backs or wing-backs? And how often do opponents run in "
                "behind? The aim is to see whether either changes after half-time.")
    if st.session_state.pop("saved", None):
        st.success("Saved. Your team will see it when they refresh.")
    B = store.optional("behind.csv").reindex(columns=behind.SAVED)
    held = st.session_state.get("behind_try")
    if held is not None:
        st.warning("Showing a match you've just measured, which isn't saved yet.")
        B = pd.concat([B[~B["date"].isin(held["date"])], held], ignore_index=True)
    known = G.assign(date=G["date"].dt.strftime("%Y-%m-%d"))[["date", "back"]]
    demo = B.empty
    if demo:
        st.info(f"No tracking data for {TEAM} yet, so this shows an example from 20 open A-League matches. It says nothing about your team.")
        B = pd.read_csv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "app", "example_behind.csv"), dtype=str)
    else:
        B = B.merge(known, on="date", how="inner")
        B = B[B["back"].notna()]
    w = st.radio("Score at the time", ["Any score", "Level or ahead", "Behind"], horizontal=True, key="behind_score")
    X = B if w == "Any score" else B[B["score"] == "Behind"] if w == "Behind" else B[B["score"] != "Behind"]
    t = behind.compare(*behind.unpack(X)) if len(X) else pd.DataFrame()
    if t.empty:
        st.info("Nothing to show for these filters.")
    else:
        t["Half"] = t["half"].map({1: "First", 2: "Second"})
        t = t.rename(columns={"back": "Back line"})
        st.subheader("Distance ahead of the centre-backs when the ball is lost")
        half_bars(t.dropna(subset=["gap_loss"]), "gap_loss", "metres ahead (middle value)", [
            alt.Tooltip("gap_loss:Q", title="Metres ahead", format=".1f"), alt.Tooltip("moments:Q", title="Measurements")])
        st.subheader("Opponents' runs in behind")
        half_bars(t.dropna(subset=["runs_per_10"]), "runs_per_10", "per 10 minutes of their possession", [
            alt.Tooltip("runs_per_10:Q", title="Runs per 10 minutes", format=".1f"), alt.Tooltip("runs:Q", title="Runs")])
        show = data.flag_few(t, t["games"].fillna(0))
        show = show[["Back line", "Half", "games"] + (["Sample"] if "Sample" in show else []) +
                    ["gap_loss", "gap_5s", "moments", "runs_per_10", "runs", "shots", "minutes"]].rename(columns={
            "games": "Games", "gap_loss": "Ahead at the loss (m)", "gap_5s": "Ahead 5 s later (m)", "moments": "Measurements",
            "runs_per_10": "Runs in behind per 10", "runs": "Runs in behind", "shots": "Of those, led to a shot", "minutes": "Opponent possession (min)"})
        st.dataframe(show, hide_index=True, width="stretch", column_config={c_: st.column_config.NumberColumn(format="%.1f") for c_ in (
            "Ahead at the loss (m)", "Ahead 5 s later (m)", "Runs in behind per 10")} | {
            "Opponent possession (min)": st.column_config.NumberColumn(format="%.0f")})
        st.caption("Each loss is measured once for each wide defender. Measurements from one game are related, so look at the number of games first.")
    if demo:
        st.caption("Example worked out from [SkillCorner Open Data](https://github.com/SkillCorner/opendata) (MIT licence).")
    note("- **Loss:** the other team wins the ball in open play and still has it 5 seconds later. Quick scrambles are left out.\n"
         "- **Ahead of the centre-backs:** metres up the pitch from the average position of the centre-backs. Below zero means behind them. "
         "It's the middle value, so half were higher and half were lower.\n"
         "- **Runs in behind:** opponents' off-ball runs that the data supplier labels that way.\n"
         "- **High isn't wrong.** A wing-back may be high because he's been told to be, and someone may be covering.\n"
         "- **Playing roles** come from the data supplier and stay the same all game, so a change of shape won't show. Use tags for that.\n"
         "- Pick Level or ahead to leave out the time spent chasing the game.\n"
         "- The question comes from [Yiannis Kastritis's project](https://github.com/YIANNIS4/fullback-recovery-open-data). The rules here are "
         "simpler and aren't the same as his.")
    with st.expander("Add tracking data", expanded=held is not None):
        st.markdown("This reads **SkillCorner's format**: three files for each match. Another supplier's files will need converting first. "
                    "**Only distances and counts are saved, with no player names. The files aren't kept.** Check your data agreement allows "
                    "that, and allows uploading the files here.")
        c = st.columns(3)
        f1_ = c[0].file_uploader("Match details (.json)", type="json", key="b_meta")
        f2_ = c[1].file_uploader("Events (.csv)", type="csv", key="b_events")
        f3_ = c[2].file_uploader("Tracking (.jsonl)", type="jsonl", key="b_track")
        if f1_ is not None and f2_ is not None and f3_ is not None:
            try:
                M_ = behind.details(f1_.getvalue())
                played = {f"{r_.opponent} · {r_.date:%d %b %Y}": f"{r_.date:%Y-%m-%d}" for r_ in ALL[ALL["result"].notna()].iloc[::-1].itertuples()}
                c = st.columns(2)
                which_ = c[0].selectbox("Which game is this?", list(played), key="b_game")
                us_ = c[1].selectbox(f"Which team is {TEAM}?", list(M_["teams"]), format_func=M_["teams"].get, key="b_us")
                if st.button("Measure this match", width="stretch"):
                    try:
                        ev_ = pd.read_csv(f2_, low_memory=False)
                    except Exception:
                        raise behind.Unreadable("The events file couldn't be read as a CSV.") from None
                    f3_.seek(0)
                    with st.spinner("Reading the tracking file"):
                        a_, b_, n_ = behind.measure(M_, ev_, f3_, us_, played[which_])
                    if a_.empty and b_.empty:
                        raise behind.Unreadable("Nothing could be measured in this match.")
                    st.session_state["behind_try"] = behind.pack(a_, b_)
                    st.session_state["behind_tally"] = n_
                    st.rerun()
            except behind.Unreadable as e_:
                st.error(str(e_))
        if held is not None:
            n_ = st.session_state.get("behind_tally", {})
            st.markdown(f"**{n_.get('losses', 0)} losses found.** {n_.get('unusable', 0)} couldn't be measured, usually because fewer than two "
                        "centre-backs or no wide defender were labelled.")
            c = st.columns(2)
            if c[0].button("Save the measurements", type="primary", width="stretch"):
                try:
                    old, v = store.table("behind.csv")
                except store.StoreError as e_:
                    st.error(str(e_))
                else:
                    del st.session_state["behind_try"]
                    keep(pd.concat([old[~old["date"].isin(held["date"])], held], ignore_index=True), "behind.csv", v, "Update space behind")
                    st.session_state["behind_try"] = held  # only reached if saving failed
            if c[1].button("Discard", width="stretch"):
                del st.session_state["behind_try"]
                st.rerun()

elif page == "Fixture load":
    st.title("Fixture load")
    st.caption("All competitions. A busy schedule is a fact about the fixture list, not about any one player.")
    d = st.radio("What counts as congested", ["96h", "8d"], horizontal=True, key="defn",
                 format_func={"96h": "Under 96 hours since the last kick-off", "8d": "Third game in 8 days"}.get)
    f = schedule.flags(ALL, d)
    f["status"] = f["congested"].map({True: "Congested", False: "Not congested"})
    f["when"] = f["result"].notna().map({True: "Played", False: "To come"})
    f["day"], f["rest"] = f["date"].dt.strftime("%a %d %b %Y"), f.apply(schedule.label, axis=1)
    f["shown"] = f["score"].fillna("to come")
    f["games_21d"] = [int(((f["date"] > x - pd.Timedelta(days=21)) & (f["date"] <= x)).sum()) for x in f["date"]]
    todo = f[f["result"].isna()]
    k = st.columns(3)
    k[0].metric("Congested so far", f"{int(f.loc[f['result'].notna(), 'congested'].sum())} of {int(f['result'].notna().sum())}")
    k[1].metric("Congested to come", f"{int(todo['congested'].sum())} of {len(todo)}")
    k[2].metric("Most games in 21 days", int(f["games_21d"].max()), f"to {f.loc[f['games_21d'].idxmax(), 'date']:%d %b}",
                delta_color="off", delta_arrow="off")
    x = alt.X("date:T", title=None, axis=alt.Axis(format="%b", tickCount="month"))
    enc = dict(x=x, y=alt.Y("competition:N", title=None, sort=["League One", "EFL Cup", "EFL Trophy", "FA Cup"]),
               color=alt.Color("status:N", title=None, scale=alt.Scale(domain=["Congested", "Not congested"],
                                                                        range=[THREE, FOUR])),
               tooltip=[alt.Tooltip("day", title="Date"), "opponent", "venue", alt.Tooltip("shown", title="Score"),
                        "rest", alt.Tooltip("games_21d", title="Games in 21 days")])
    ch = alt.Chart(f[f["result"].notna()]).mark_point(size=140, filled=True, opacity=1).encode(**enc) + \
        alt.Chart(todo).mark_point(size=140, filled=False, strokeWidth=2.2).encode(**enc)
    st.altair_chart(cfg(ch.properties(height=250)), width="stretch")
    st.caption("Filled = played. Hollow = to come.")
    st.subheader("Games in the last 21 days")
    line = alt.Chart(f).mark_line(color=T("muted"), interpolate="step-after").encode(x=x, y=alt.Y(
        "games_21d:Q", title="games in 21 days", axis=alt.Axis(format="d", tickMinStep=1)))
    pt = alt.Chart(f).mark_point(size=70, filled=True, opacity=1).encode(x=x, y="games_21d:Q", color=enc["color"],
                                                                          tooltip=enc["tooltip"])
    st.altair_chart(cfg((line + pt).properties(height=230)), width="stretch")
    st.subheader("League results")
    lg = f[(f["competition"] == "League One") & f["result"].notna()]
    table(data.summary(lg, "status", ["Congested", "Not congested"]))
    if lg["status"].nunique() == 2:
        certainty(lg, "status", "Congested", "Not congested")
    b = schedule.runs(f)
    if len(b):
        st.subheader("Congested runs")
        b = b.sort_values("start", ascending=False)
        table(pd.DataFrame({"Dates": b["start"].dt.strftime("%d %b") + " to " + b["end"].dt.strftime("%d %b"),
                            "Games": b["games"], "Days": b["days"], "Opponents": b["opponents"]}))
    note("The **96-hour** rule follows Bridle & Bishop (2026). The **third game in 8 days** rule follows Allen et al. "
         "(2025). Some kick-off times are assumed to be 15:00 at weekends and 19:45 in midweek. There is no running "
         "data in this app, so it can't show whether a busy run changed physical output.", "Definitions and limits")

elif page == "Game by game":
    st.title("Game by game")
    opts = list(G.index[::-1])
    i = st.selectbox("Game", opts, format_func=lambda j: f"{G.loc[j, 'date']:%d %b %Y} · {G.loc[j, 'opponent']} "
                     f"({G.loc[j, 'venue']}) · {G.loc[j, 'score']}")
    r = G.loc[i]
    f = schedule.flags(ALL).set_index("match_ref").loc[r["match_ref"]]
    show = lambda v, s="": "Not recorded" if pd.isna(v) or v == "" else f"{v:.0f}{s}" if isinstance(v, float) else f"{v}{s}"
    k = st.columns(4)
    k[0].metric("Score", r["score"], f"{show(r['ht_score'])} at half-time", delta_color="off", delta_arrow="off")
    k[1].metric("Shape", show(r["formation"]), f"v {show(r['opponent_formation'])}", delta_color="off", delta_arrow="off")
    k[2].metric("Possession", show(r["possession_pct"], "%"),
                None if pd.isna(r["field_tilt"]) else f"{r['field_tilt']:.1f}% field tilt", delta_color="off", delta_arrow="off")
    k[3].metric("Days since last match", show(f["days_rest"]))
    if r["tags"]:
        st.markdown(f"**Tags:** {r['tags'].replace(';', ',')}")
    if isinstance(r["note"], str) and r["note"]:
        st.info(r["note"])
    q = data.clean_notes(store.optional("notes.csv"))
    q = q[q["date"] == f"{r['date']:%Y-%m-%d}"]
    if len(q):
        st.subheader("Notes")
        show_notes(q)
    both = [(n, a, b) for n, a, b in data.pairs(RAW.columns) if pd.notna(pd.to_numeric(r[a], errors="coerce"))
            and pd.notna(pd.to_numeric(r[b], errors="coerce"))]
    if both:
        st.subheader("Match stats")
        num = lambda v: f"{float(v):.2f}".rstrip("0").rstrip(".")
        t = pd.DataFrame([{"Measure": n, TEAM: num(r[a]), r["opponent"]: num(r[b])} for n, a, b in both])
        half = (len(t) + 1) // 2 if len(t) > 8 else len(t)
        for col, part in zip(st.columns(2 if len(t) > 8 else 1), (t.iloc[:half], t.iloc[half:])):
            with col:
                table(part)
    hv = data.clean_halves(store.optional("halves.csv"), G.loc[[i]])
    if len(hv):
        st.subheader("First half and second half")
        halves_table(hv, ["half"])
    PM = data.players_in(store.optional("player_match.csv"), r["date"])
    if len(PM):
        st.subheader("Players")
        c = st.columns(2)
        side = c[0].radio("Team", ["us", "them"], horizontal=True, key="pm_team",
                          format_func=lambda v: TEAM if v == "us" else r["opponent"])
        who = c[1].radio("Show on the pitch", ["Starters", "Finishing team"], horizontal=True, key="pm_who")
        P = PM[PM["team"] == side].copy()
        on_pitch = P[P["on"] == 0] if who == "Starters" else P[P["off"] >= 90]
        spot = on_pitch.dropna(subset=["across", "up", "number"])
        a, b = st.columns([2, 3])
        with a:
            if len(spot):
                pitch.positions([{"number": q["number"], "across": q["across"], "up": q["up"], "sub": q["on"] > 0}
                                 for _, q in spot.iterrows()], "one" if side == "us" else "two",
                                f"Average positions, {TEAM if side == 'us' else r['opponent']}, {who.lower()}")
                st.caption("Average position for the match, attacking up the page. Outlined = came on as a substitute.")
            else:
                st.info("No average positions for this team.")
        with b:
            t = P.sort_values(["on", "up"])
            out = pd.DataFrame({"No.": t["number"], "Player": t["player"], "Minutes": t["minutes"]})
            if "distance_km" in t and t["distance_km"].notna().any():
                out["Distance (km)"] = t["distance_km"]
                out["Metres a minute"] = (t["distance_km"] * 1000 / t["minutes"].where(t["minutes"] > 0)).round()
            for k_ in t.columns:
                if k_ not in data.PLAYER_COLUMNS + ["minutes", "distance_km"] and t[k_].notna().any():
                    out[data.nice(k_)] = t[k_]
            st.dataframe(out, hide_index=True, width="stretch", height=36 * len(out) + 40)
        if P["off"].isna().any():
            st.caption("Players with no minutes were substituted, but the time isn't recorded. They're left out of the finishing team.")
        if P["across"].isna().any():
            st.caption("Average positions aren't recorded for every player.")
        note("- An average position is one point for the whole time a player was on. It hides movement, side switches and "
             "changes in shape.\n- Minutes ignore added time, so metres a minute run slightly high, most of all for late "
             "substitutes.\n- Distance depends on role, score and possession. One game can't show anyone's fitness.",
             "How to read the player numbers")
    H = G[G["ht_gf"].notna()]
    st.subheader("Before and after half-time")
    table(pd.DataFrame({"Goals": ["Scored", "Conceded"], "First half": [int(H["ht_gf"].sum()), int(H["ht_ga"].sum())],
                        "Second half": [int((H["gf"] - H["ht_gf"]).sum()), int((H["ga"] - H["ht_ga"]).sum())]}))
    st.caption(f"All {len(H)} games in the current filters.")
    st.subheader("All games")
    t = G.iloc[::-1]
    table(pd.DataFrame({"Date": t["date"].dt.strftime("%d %b"), "Opponent": t["opponent"], "Venue": t["venue"].str.title(),
                        "Score": t["score"], "Half-time": t["ht_score"], "Shape": t["formation"],
                        "Opponent shape": t["opponent_formation"], "Possession %": t["possession_pct"]}))

elif page == "Squad minutes":
    st.title("Squad minutes")
    st.caption(SETTINGS.get("minutes_note") or "Update these under Add a match, in Edit the tables.")
    p = store.table("players.csv")[0]
    for k_ in ("appearances", "starts", "minutes", "goals"):
        p[k_] = pd.to_numeric(p[k_], errors="coerce").fillna(0)
    avail = p["minutes"].sum() / 11
    p["share"], p["subs"] = p["minutes"] / avail, p["appearances"] - p["starts"]
    k = st.columns(3)
    k[0].metric("Players used", len(p))
    k[1].metric("Over 75% of minutes", int((p["share"] > .75).sum()))
    top = p.sort_values("subs", ascending=False).iloc[0]
    k[2].metric("Most sub appearances", int(top["subs"]), top["player"], delta_color="off", delta_arrow="off")
    ch = alt.Chart(p).mark_bar(color=THREE, cornerRadius=3).encode(
        y=alt.Y("player:N", sort="-x", title=None, axis=alt.Axis(labelLimit=200, labelColor=T("ink"))),
        x=alt.X("share:Q", title="share of league minutes", axis=alt.Axis(format="%"), scale=alt.Scale(domain=[0, 1])),
        tooltip=["player", "position", "minutes", "starts", alt.Tooltip("subs", title="sub appearances"), "goals"])
    st.altair_chart(cfg(ch.properties(height=24 * len(p) + 50)), width="stretch")
    note("Minutes show who has carried the load in games. They don't show training load, running or fitness, so don't "
         "read tiredness from this chart.")

elif page == "Availability":
    st.title("Availability")
    st.caption("Injury problems reported in public, by type. Players aren't named here.")
    a = store.table("availability.csv")[0]
    a["count"] = pd.to_numeric(a["count"], errors="coerce").fillna(0)
    a["Status"] = a["confirmed"].map({"yes": "Reported", "no": "Suspected"})
    ch = alt.Chart(a).mark_bar(cornerRadius=3).encode(
        y=alt.Y("problem:N", sort="-x", title=None, axis=alt.Axis(labelColor=T("ink"))),
        x=alt.X("sum(count):Q", title="problems reported", axis=alt.Axis(format="d", tickMinStep=1)),
        color=alt.Color("season:N", title=None, scale=alt.Scale(range=[FOUR, THREE])),
        tooltip=["season", "problem", "Status", "count"])
    st.altair_chart(cfg(ch.properties(height=210)), width="stretch")
    ham, tot = int(a.loc[a["problem"] == "Hamstring", "count"].sum()), int(a["count"].sum())
    st.markdown(f"**{ham} of {tot} reported problems were hamstrings.** {int(a.loc[a['confirmed'] == 'no', 'count'].sum())} of the {tot} are suspected, not confirmed.")
    note("- Clubs don't announce every injury, so this list is incomplete. Hamstrings may just be reported more often.\n"
         "- There are no exposure hours here, so injury rates can't be worked out.\n"
         "- A proper audit needs each problem's date, type, cause, days lost and recurrence, with training and match hours.",
         "What this can't tell you")

elif page == "Glossary":
    st.title("Glossary")
    st.markdown("""
- **Back three:** any starting shape listed with three (or five) defenders, such as 3-4-3.
- **Back four:** any starting shape listed with four defenders, such as 4-2-3-1.
- **Possession:** your team's share of the ball, as a percentage.
- **Field tilt:** your team's share of all final-third passes in a game, as a percentage. Over 50% means more of the
  final-third passing was yours.
- **Points a game:** three for a win, one for a draw, divided by games played.
- **Congested (96 hours):** a game that kicks off less than 96 hours after the last one.
- **Congested (8 days):** the third game inside eight days, plus any game within three days of a congested one.
- **Timeline:** when each shot and goal happened, and the score at the time.
- **Space behind:** how far full-backs or wing-backs are ahead of the centre-backs when the ball is lost.
- **Few games:** an average from fewer than five games. Five is a rule of thumb, and more games are always better.
- **Tags:** marks for games with a red card, a change of shape or anything else unusual. You can leave tagged games out in the sidebar.
- **How sure can we be?** The app shuffles the results between the two groups 20,000 times and counts how often chance
  alone gives a gap as big as the real one. The rarer that is, the less likely it is to be luck. It says nothing about the cause.
""")

else:
    st.title("Add a match")
    raw = RAW
    if st.session_state.pop("saved", None):
        st.success("Saved. Your team will see it when they refresh.")
    t1, t2, t4, t3 = st.tabs(["Type in a result", "Upload a file", "Shot locations", "Edit the tables"])

    with t1:
        todo = ALL[ALL["result"].isna()]
        names = {f"{r.date:%a %d %b} · {r.opponent} ({r.venue})": r for r in todo.itertuples()}
        which = st.selectbox("Match", list(names) + ["A match that isn't listed"], key="which")
        r = names.get(which)
        with st.form("add", border=False):
            if r is None:
                c = st.columns(4)
                day, opp = c[0].date_input("Date"), c[1].text_input("Opponent")
                ven = c[2].selectbox("Venue", ["home", "away"])
                comp = c[3].selectbox("Competition", ["League One", "FA Cup", "EFL Cup", "EFL Trophy", "Friendly"])
            c = st.columns(4)
            gf, ga = c[0].number_input(f"{TEAM} goals", 0, 20), c[1].number_input("Opponent goals", 0, 20)
            hf = c[2].number_input(f"{TEAM} at half-time", 0, 20, value=None)
            ha = c[3].number_input("Opponent at half-time", 0, 20, value=None)
            c = st.columns(4)
            form = c[0].text_input(f"{TEAM} shape", placeholder="4-2-3-1")
            oform = c[1].text_input("Opponent shape", placeholder="3-4-3")
            pos = c[2].number_input("Possession %", 0, 100, value=None)
            sh = c[3].number_input("Shots", 0, 60, value=None)
            st.markdown("**Field tilt** (optional). Use the same data source for every game.")
            c = st.columns(2)
            ftf = c[0].number_input(f"{TEAM} final-third passes", 0, 2000, value=None, key="ftf")
            fta = c[1].number_input("Opponent final-third passes", 0, 2000, value=None, key="fta")
            more = {}
            if EXTRAS:
                c = st.expander(f"Other match stats ({len(EXTRAS)}, all optional)").columns(4)
                for i, k in enumerate(EXTRAS):
                    more[k] = c[i % 4].number_input(data.nice(k), value=None, key=f"x_{k}")
            tg = st.multiselect("Tags (optional)", data.TAGS, key="new_tags", help="Anything that could make this game's numbers unusual")
            go_ = st.form_submit_button("Add this match", type="primary", width="stretch")
        if go_:
            wrong = []
            if r is None and not opp.strip():
                wrong.append("Enter the opponent.")
            for v, n in ((form, TEAM), (oform, "Opponent")):
                if v.strip() and data.back_line(v) is None:
                    wrong.append(f"{n} shape should look like 4-2-3-1.")
            if (hf is None) != (ha is None):
                wrong.append("Enter both half-time scores, or neither.")
            if hf is not None and ha is not None and (hf > gf or ha > ga):
                wrong.append("The half-time score can't be higher than the final score.")
            if (ftf is None) != (fta is None) or (ftf == 0 and fta == 0):
                wrong.append("Enter final-third passes for both teams, or leave both blank.")
            if wrong:
                st.error(" ".join(wrong))
            else:
                txt = lambda v: "" if v is None else f"{v:g}"
                new = {"score": f"{gf}-{ga}", "ht_score": "" if hf is None else f"{hf}-{ha}", "formation": form.strip(),
                       "opponent_formation": oform.strip(), "possession_pct": txt(pos), "shots": txt(sh),
                       "final_third_passes": txt(ftf), "opp_final_third_passes": txt(fta), "tags": "; ".join(tg)} | \
                      {k: txt(v) for k, v in more.items()}
                df = raw.copy()
                if r is None:
                    df = pd.concat([df, pd.DataFrame([new | {"date": f"{day:%Y-%m-%d}", "opponent": opp.strip(), "venue": ven,
                                                             "competition": comp}])], ignore_index=True)
                else:
                    at = (pd.to_datetime(df["date"], errors="coerce") == r.date) & (df["opponent"] == r.opponent)
                    for k, v in new.items():
                        df.loc[at, k] = v
                keep(df)
    with t2:
        st.markdown("Upload an Excel or CSV file with a `date` column (YYYY-MM-DD). It's matched to the fixtures by date.\n\n"
                    "**Any extra column of numbers becomes a measure** in Compare. Try `xg`, `opp_xg` or `ppda` now, and "
                    "`distance_km` or `sprints` when you have physical data.\n\n"
                    "For **field tilt**, fill in `final_third_passes` and `opp_final_third_passes`. If you only have the "
                    "percentage, add a `field_tilt` column instead. The template lists every game played so far.")
        eg = raw.loc[raw["score"].notna(), ["date", "opponent"]].assign(
            final_third_passes="", opp_final_third_passes="", xg="", opp_xg="", ppda="")
        st.download_button("Download a template", eg.to_csv(index=False), "match_measures.csv", "text/csv")
        up = st.file_uploader("Your file", type=["csv", "xlsx"])
        if up is not None:
            try:
                u = pd.read_excel(up, dtype=str) if up.name.lower().endswith(".xlsx") else pd.read_csv(up, dtype=str)
                u.columns = [str(c).strip() for c in u.columns]
            except Exception:
                u = None
            if u is None or "date" not in u.columns:
                st.error("That file couldn't be used. It needs a column called date.")
            else:
                u["date"] = pd.to_datetime(u["date"], errors="coerce").dt.strftime("%Y-%m-%d")
                key = pd.to_datetime(raw["date"], errors="coerce").dt.strftime("%Y-%m-%d")
                hit = u["date"].isin(set(key))
                new = [c for c in u.columns if c not in ("date", "opponent", "match_ref")]
                bad = u.loc[~hit, "date"].fillna("unreadable date").tolist()
                if u["date"].dropna().duplicated().any():
                    st.error("Some dates appear more than once. Keep one row per match.")
                elif not hit.any() or not new:
                    st.error("Nothing to add. Check that the dates match the fixtures and there's at least one extra column.")
                else:
                    st.markdown(f"**{int(hit.sum())} matches found.** Columns to add: {', '.join(new)}.")
                    if bad:
                        st.warning("These rows don't match a fixture and will be skipped: " + ", ".join(bad[:8]))
                    st.dataframe(u[hit], hide_index=True, width="stretch")
                    df, src = raw.copy(), u[hit].set_index("date")
                    for c in new:
                        got = key.map(src[c])
                        df[c] = got.where(got.notna(), df[c] if c in df else None)
                    err = data.problems(df)
                    text_cols = [c for c in new if c not in data.COLUMNS + data.TILT and c not in data.extra_columns(df)
                                 and df[c].notna().any()]
                    if text_cols:
                        st.warning("These columns aren't all numbers, so they won't be compared: " + ", ".join(text_cols))
                    if err:
                        st.error("Fix these first:\n\n" + "\n".join(f"- {b}" for b in err[:8]))
                    elif st.button("Add these columns", type="primary", width="stretch"):
                        keep(df)
    with t4:
        st.markdown("Upload an Excel or CSV file with one row per shot.\n\n"
                    "- `date`: YYYY-MM-DD\n- `team`: us or them\n"
                    "- `x`: 0 to 100, from the shooting team's own goal line to the goal they're attacking\n"
                    "- `y`: 0 to 100, from the shooting team's left to right\n- `xg` and `goal` (yes or no) are optional")
        up2 = st.file_uploader("Shots file", type=["csv", "xlsx"], key="shots_up")
        if up2 is not None:
            try:
                raw2 = pd.read_excel(up2, dtype=str) if up2.name.lower().endswith(".xlsx") else pd.read_csv(up2, dtype=str)
            except Exception:
                raw2 = None
            if raw2 is None or raw2.empty:
                st.error("That file couldn't be read, or it has no rows.")
            else:
                new2, bad2 = data.clean_shots(raw2)
                if bad2:
                    st.error("Fix these first:\n\n" + "\n".join(f"- {b}" for b in bad2))
                else:
                    st.markdown(f"**{len(new2)} shots from {new2['date'].nunique()} matches.** Any shots already saved for those dates are replaced.")
                    if st.button("Save these shots", type="primary", width="stretch"):
                        old2, v2 = store.table("shots.csv")
                        keep(pd.concat([old2[~old2["date"].isin(new2["date"])], new2], ignore_index=True), "shots.csv", v2, "Update shots")
    with t3:
        what = st.selectbox("Table", ["Matches", "Squad minutes", "Availability", "Line-ups"]
                            + (["Player match stats"] if len(store.optional("player_match.csv")) else [])
                            + (["Notes"] if "note" in store.optional("notes.csv") else [])
                            + (["Half-by-half stats"] if len(store.optional("halves.csv")) else []), key="which_table")
        name = {"Matches": "fixtures.csv", "Squad minutes": "players.csv", "Availability": "availability.csv",
                "Line-ups": "lineups.csv", "Player match stats": "player_match.csv", "Notes": "notes.csv",
                "Half-by-half stats": "halves.csv"}[what]
        base, ver = store.table(name)
        if name == "fixtures.csv":
            base = base.assign(**{c_: None for c_ in data.TILT[:2] + ["tags"] if c_ not in base})
        if name == "lineups.csv":
            st.caption("Eleven rows per line-up. Order runs from 1 for the goalkeeper, then back to front and left to right.")
        if name == "player_match.csv":
            st.caption("Team is us or them. Across runs 0 to 100 from left to right, and up from 0 at the team's own goal to 100.")
        if name == "notes.csv":
            st.caption("Leave the date blank for a note about all the games. Kind is Finding, Caution, Question or Next step.")
        if name == "availability.csv":
            st.caption("Injury types only. Leave out player names and anything from club medical records.")
        ed = st.data_editor(base.drop(columns=["match_ref"], errors="ignore").fillna(""), num_rows="dynamic", hide_index=True,
                            width="stretch", key=f"ed_{name}_{ver}")
        ed = ed.fillna("")
        bad = data.problems(ed.assign(match_ref="")) if name == "fixtures.csv" else data.table_problems(name, ed)
        if bad:
            st.warning("Fix these first:\n\n" + "\n".join(f"- {b}" for b in bad[:8]))
        if st.button("Save these changes", type="primary", disabled=bool(bad), width="stretch"):
            keep(ed, name, ver, f"Update {what.lower()}")
    st.divider()
    buf = io.StringIO()
    raw.to_csv(buf, index=False)
    st.download_button("Download a backup of the match data", buf.getvalue(), "fixtures.csv", "text/csv")
footer()
