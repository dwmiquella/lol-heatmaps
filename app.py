"""Run with: python -m streamlit run app.py."""

import contextlib
import io
import os
import threading

import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from heatmap import analysis, benchmark, insights, interactive, keys, plots, report, zones
from heatmap.config import KINDS, QUEUE_NAMES, ROLE_NAMES, ROLES, ROUTES, SERVER_NAMES
from heatmap.demo import demo_games
from heatmap.riot_client import Riot, RiotError, RiotKeyError, collect, progress_text, requests_needed

load_dotenv()
st.set_page_config(page_title="LoL Heatmaps", page_icon="🗺️", layout="wide")
ss = st.session_state

VIEWS = ["Your heatmap", "Compare", "Matchup", "Macro", "Champions"]
FILTERS = ("champ", "role", "result", "side", "window", "mirror", "sigma", "interpolate")
METRICS = [
    ("Games", "{:.0f}", False),
    ("Win rate %", "{:.0f}%", False),
    ("KDA", "{:.2f}", True),
    ("CS/min", "{:.1f}", True),
    ("Vision/min", "{:.2f}", True),
    ("Kill part. %", "{:.0f}%", False),
]
MAX_PLAYERS = 6
PLOT_CONFIG = {"displaylogo": False, "modeBarButtonsToRemove": ["select2d", "lasso2d"]}


def layer_name(kind):
    return KINDS[kind][0]


# --------------------------------------------------------------------------- #
# Static export
# --------------------------------------------------------------------------- #
@st.cache_resource
def plot_lock():
    return threading.RLock()


def to_png(fig):
    output = io.BytesIO()
    fig.savefig(output, format="png", dpi=150, facecolor="white")
    plt.close(fig)
    return output.getvalue()


@st.cache_data(show_spinner=False, max_entries=32)
def render_chart(mode, games, kind, lo, hi, mirror, sigma, interpolate, champion="", role=""):
    with plot_lock():
        if mode == "compare":
            fig = plots.fig_compare_pre(games, benchmark.bench_entry(champion, role), kind, lo, hi, sigma)
        elif mode == "grid":
            fig = plots.fig_grid(games, lo, hi, mirror, sigma, interpolate=interpolate)
        else:
            fig = plots.fig_single(games, kind, lo, hi, mirror, sigma, interpolate)
        return to_png(fig)


# --------------------------------------------------------------------------- #
# Loading players
# --------------------------------------------------------------------------- #
def reset_filters():
    for name in FILTERS:
        ss.pop(name, None)


def remember(games, name, platform, queue):
    """Keep recently loaded players available for Matchup."""
    players = ss.setdefault("players", {})
    label = f"{name} · {SERVER_NAMES[platform]} · {QUEUE_NAMES[queue]}"
    players.pop(label, None)
    players[label] = games
    while len(players) > MAX_PLAYERS:
        players.pop(next(iter(players)))
    return label


def activate(games, name, platform, queue, demo=False, warnings=None):
    ss.games = games
    ss.context = {"name": name, "platform": platform, "queue": queue, "demo": demo}
    ss.context["label"] = remember(games, name, platform, queue)
    ss.load_warnings = warnings or []
    reset_filters()
    for key in ("compare_champ", "compare_role", "compare_window", "match_mode", "match_other"):
        ss.pop(key, None)


def server_api_key():
    key = os.environ.get("RIOT_API_KEY", "")
    if not key:
        with contextlib.suppress(FileNotFoundError):
            key = st.secrets.get("RIOT_API_KEY", "")
    return key


def fetch_player(key, rid, platform, queue, count):
    """Look up a player and load their matches, reporting cache use and time left."""
    with st.status("Looking up player…", expanded=True) as status:
        bar, note = st.progress(0.0), st.empty()
        try:
            client = Riot(key, platform, status=note.warning, objectives=True)
            puuid = client.puuid(rid)
            status.update(label="Listing recent matches…")
            ids = client.match_ids(puuid, count, queue)
            needed = requests_needed(ids, objectives=True)
            status.update(label=f"Loading {len(ids)} matches for {rid.strip()}")

            def tick(fraction, _text):
                note.empty()
                bar.progress(fraction, progress_text(needed, round(fraction * len(ids))))

            warnings = []
            games = collect(client, puuid, ids, tick=tick, warnings=warnings)
        except RiotError:
            status.update(label="Loading stopped", state="error")
            raise
        status.update(label=f"Loaded {len(games)} usable games", state="complete", expanded=False)
    return games, warnings


def connect_panel():
    # Never put the server's secret into a browser widget.
    server_key = server_api_key()
    rejected = ss.get("key_rejected", False)
    local = keys.is_local(st.context.ip_address, st.context.headers)
    # Saving only helps if .env is where the key comes from.
    can_save = local and (not server_key or server_key == keys.saved_key())

    if error := ss.pop("load_error", None):
        st.error(error)
        if "games" in ss:
            st.info("Your previous results are still shown below.")

    with st.expander("Player lookup", expanded="games" not in ss or rejected):
        with st.form("player_search", border=False):
            col1, col2, col3 = st.columns([2, 1, 1])
            rid = col1.text_input("Riot ID", placeholder="Name#TAG")
            platform = col2.selectbox(
                "Server", list(ROUTES), format_func=SERVER_NAMES.get, key="server", bind="query-params"
            )
            queue = col3.selectbox(
                "Queue", list(QUEUE_NAMES), format_func=QUEUE_NAMES.get, key="queue", bind="query-params"
            )
            count = st.slider(
                "Recent matches to check", 10, 100, 30, step=10, key="matches", bind="query-params"
            )
            user_key, save = "", False
            if not server_key or rejected:
                st.markdown(
                    "**Riot API key needed.** Sign in at "
                    "[developer.riotgames.com](https://developer.riotgames.com), copy your development "
                    "key and paste it here. Development keys expire after 24 hours."
                )
                user_key = st.text_input("Riot API key", type="password", placeholder="RGAPI-…")
                if can_save:
                    save = st.checkbox(
                        "Remember this key on this computer (saves it to .env once Riot accepts it)"
                    )
            else:
                st.caption("API access is configured by the app host.")
            go = st.form_submit_button("Analyze player", type="primary")
        st.caption(
            "Server, queue, match count and view are kept in the page address, so you can bookmark them."
        )

    if not go:
        return
    key = user_key.strip() or server_key
    if not key or "#" not in rid:
        st.error("Enter a Riot ID in Name#TAG format and configure an API key.")
        return
    try:
        games, warnings = fetch_player(key, rid, platform, queue, count)
    except RiotKeyError:
        ss.key_rejected = True
        ss.load_error = (
            "Riot rejected the API key: it is invalid or has expired. Get a new one at "
            "developer.riotgames.com and paste it below."
        )
        st.rerun()
    except RiotError as exc:
        st.error(str(exc))
        if "games" in ss:
            st.info("Your previous results are still shown below.")
        return
    ss.key_rejected = False
    if save and user_key:
        try:
            keys.save_key(user_key)
        except (OSError, ValueError) as exc:
            warnings.append(f"The key worked but was not saved: {exc}")
    activate(games, rid.strip(), platform, queue, warnings=warnings)
    st.rerun()


# --------------------------------------------------------------------------- #
# Shared pieces
# --------------------------------------------------------------------------- #
def show_map(fig, key, landmarks=(), merge_sides=False, relative=True):
    interactive.add_landmarks(fig, list(landmarks), merge_sides, relative)
    st.plotly_chart(fig, width="stretch", theme=None, key=key, config=PLOT_CONFIG)


def metric_cards(games, show_delta):
    stats = analysis.summarize(games)
    matched, totals = benchmark.matched_reference(games) if show_delta else ([], {})
    reference = analysis.summarize_sums(totals) if matched else {}
    basis = analysis.summarize(matched)
    for col, (name, fmt, compared) in zip(st.columns(len(METRICS)), METRICS, strict=True):
        delta = f"{basis[name] - reference[name]:+.2f} vs ref" if compared and reference else None
        col.metric(name.rstrip(" %"), fmt.format(stats[name]), delta, border=True)
    if reference:
        st.caption(
            f"Deltas compare {len(matched)} of {len(games)} games with the high-elo reference for the same "
            "champion, role and queue."
        )


def takeaway_card(lines):
    with st.container(border=True):
        st.markdown("**Key takeaways**")
        st.markdown("\n".join(f"- {line}" for line in lines))
        st.caption("Differences describe habits. They are not proof that a habit is good or bad.")


def three_maps(raw_a, raw_b, kind, sigma, names, key, landmarks, merge_sides):
    a, b = plots.smooth(raw_a, sigma), plots.smooth(raw_b, sigma)
    vmax = max(float(a.max()), float(b.max())) or None
    figures = [
        interactive.density_map(
            grid,
            raw,
            kind,
            name,
            vmax,
            merge_sides,
            height=440,
        )
        for grid, raw, name in ((a, raw_a, names[0]), (b, raw_b, names[1]))
    ]
    figures.append(interactive.difference_map(a, b, raw_a, raw_b, names, merge_sides, height=440))
    for i, (col, fig) in enumerate(zip(st.columns(3), figures, strict=True)):
        with col:
            show_map(fig, f"{key}_{i}", landmarks, merge_sides)


def window_text(start, stop):
    return f"{start}–{stop} minutes" if stop != "End" else f"{start} minutes to the end"


def window_picker(label, key):
    """Return (start, stop, end_time), or None after warning about an empty window."""
    start, stop = st.select_slider(label, options=[*range(0, 45, 5), "End"], value=(0, "End"), key=key)
    if start == "End" or (stop != "End" and stop <= start):
        st.warning("Choose an end time later than the start time.")
        return None
    return start, stop, float("inf") if stop == "End" else stop


# --------------------------------------------------------------------------- #
# Views
# --------------------------------------------------------------------------- #
def heatmap_view(filtered, options):
    lo, hi = options["lo"], options["hi"]
    if hi <= lo:
        st.warning("Choose an end time later than the start time.")
        return
    c1, c2, c3 = st.columns([2, 2, 1], vertical_alignment="bottom")
    kind = c1.selectbox("Map layer", list(KINDS), format_func=layer_name)
    shown = c2.pills(
        "Exact event markers",
        list(interactive.MARKERS),
        format_func=lambda k: interactive.MARKERS[k][0] + "s",
        selection_mode="multi",
        help="Hover over a marker for champion, result and game time.",
    )
    overview = c3.checkbox("Show all four maps")
    mirror, sigma, interpolate = options["mirror"], options["sigma"], options["interpolate"]

    def one_map(layer, height):
        pts = analysis.points(filtered, layer, lo, hi, mirror, interpolate=interpolate)
        raw = plots.histogram(pts, 100)
        title = f"{layer_name(layer)} · {plots.sample_label(layer, len(pts), interpolate)}"
        fig = interactive.density_map(
            plots.smooth(raw, sigma), raw, layer, title, relative=bool(mirror), height=height
        )
        for event in shown:
            interactive.add_events(fig, event, analysis.event_rows(filtered, event, lo, hi, mirror))
        show_map(fig, f"map_{layer}", options["landmarks"], relative=bool(mirror))

    if overview:
        for pair in (list(KINDS)[:2], list(KINDS)[2:]):
            for col, layer in zip(st.columns(2), pair, strict=True):
                with col:
                    one_map(layer, 480)
    else:
        one_map(kind, 680)
    st.caption(
        "Hover for coordinates and zone shares. Positions are recorded about once per minute. "
        "Colors show relative density, not a continuous route. "
        + (
            "Interpolation is enabled: paths are approximate."
            if interpolate
            else "Showing recorded positions only."
        )
    )
    mode = "grid" if overview else "single"
    st.download_button(
        "Download heatmap (PNG)",
        lambda: render_chart(mode, filtered, kind, lo, hi, mirror, sigma, interpolate),
        "heatmap.png",
        "image/png",
    )


def champions_view(filtered):
    rows = [
        {"Champion": c, **analysis.summarize([g for g in filtered if g["champ"] == c])}
        for c in sorted({g["champ"] for g in filtered})
    ]
    frame = pd.DataFrame(rows).sort_values("Games", ascending=False).round(2)
    st.dataframe(frame, hide_index=True, width="stretch")
    st.download_button(
        "Download statistics (CSV)", frame.to_csv(index=False), "champion-stats.csv", "text/csv"
    )


def macro_view(filtered, options):
    st.caption(
        "Your last recorded position in the 60 seconds before each objective fell. "
        "This measures takedowns, not spawn timers."
    )
    legacy = sum(g.get("obj") is None for g in filtered)
    if legacy:
        st.warning(f"{legacy} games have no objective data. Analyze the player again to download it.")
    rows = analysis.objective_presence(filtered)
    if not rows:
        st.info("No objective takedowns in these games.")
        return
    names = [n for n in analysis.OBJECTIVES.values() if any(r["objective"] == n for r in rows)]
    chosen = st.pills("Objectives", names, selection_mode="multi", default=names)
    rows = [r for r in rows if r["objective"] in chosen]
    if not rows:
        st.info("Choose at least one objective.")
        return
    left, right = st.columns(2)
    with left:
        fig = interactive.presence_map(rows, "Where you were before objectives fell")
        show_map(fig, "macro_map", options["landmarks"] or ["Epic pits"])
    with right:
        st.markdown("**Presence near objectives**")
        table = pd.DataFrame(analysis.presence_table(rows))
        st.dataframe(table.round(0), hide_index=True, width="stretch")
        st.caption(
            "Yours and Enemy's count takedowns by each team. Near % is how often you were within 3,000 units "
            "just before. Riot records one position per minute, so "
            "fights without a recent sample are left out of the percentages. The time window filter does "
            "not apply here."
        )


def compare_view(games, ctx, options):
    st.subheader("Compare a matching champion and role")
    meta = benchmark.bench_meta()
    if not meta:
        st.info("No benchmark installed. See the README for how to build one.")
        return
    c1, c2, c3 = st.columns(3)
    champion = c1.selectbox("Comparison champion", sorted({g["champ"] for g in games}), key="compare_champ")
    roles = sorted({g["role"] for g in games if g["champ"] == champion and g["role"] in ROLES})
    if not roles:
        st.info("No known roles for this champion in the loaded matches.")
        return
    if ss.get("compare_role") not in roles:
        ss.compare_role = roles[0]
    role = c2.selectbox("Comparison role", roles, format_func=ROLE_NAMES.get, key="compare_role")
    kind = c3.selectbox("Comparison layer", list(KINDS), format_func=layer_name)
    reference_queue = meta.get("queue", 420)
    mine = analysis.filter_games(games, champion, role, queue=reference_queue)
    entry = benchmark.bench_entry(champion, role)
    if not mine or not entry:
        st.info(
            "No matching reference or player games for this champion, role, and queue. "
            "Try another selection or rebuild the reference; no slow scan starts automatically."
        )
        return
    window = window_picker("Comparison window", "compare_window")
    if not window:
        return
    start, stop, end_time = window
    if min(len(mine), entry["stats"]["n"]) < 20:
        st.warning("Small sample: patterns can change substantially with more games.")

    queue_name = QUEUE_NAMES.get(reference_queue, str(reference_queue))
    summary = f"You: {len(mine)} games · Reference: {entry['stats']['n']} player-games · {queue_name}"
    st.markdown(summary)
    merge = meta.get("orientation", "rotate") == "rotate"
    raw_mine, raw_ref = plots.reference_histograms(mine, entry, kind, start, end_time)
    three_maps(
        raw_mine,
        raw_ref,
        kind,
        options["sigma"],
        ("You", "Reference"),
        "compare",
        options["landmarks"],
        merge,
    )

    stats, ref_stats = analysis.summarize(mine), analysis.summarize_sums(entry["stats"])
    _, lo_min, hi_min = analysis.time_buckets(start, end_time)
    lines = insights.takeaways(
        zones.zone_shares(raw_mine, merge, True),
        zones.zone_shares(raw_ref, merge, True),
        kind,
        len(analysis.points(mine, kind, lo_min, hi_min)),
        len(mine),
        stats,
        ref_stats,
    )
    left, right = st.columns([3, 2])
    with left:
        takeaway_card(lines)
    frame = pd.DataFrame({"You": stats, "Reference": ref_stats}).round(2)
    with right:
        st.markdown("**Full-game statistics**")
        st.dataframe(frame, width="stretch")

    method = meta.get("position_method", "interpolated")
    notes = [
        meta.get(
            "population",
            "Players in matches sampled from Master+ accounts; individual ranks were not verified",
        )
        + f". Built {meta['built']} · patches {', '.join(meta['patches'])}.",
        "Reference regions: "
        + (", ".join(meta["regions"]) if meta.get("regions") else "not recorded in this legacy bundle")
        + ". Patches and regions may differ from your games.",
        f"Window: {window_text(start, stop)} · positions: {method} on both sides · shared color scale. "
        "Orange means relatively more of your activity, blue means less.",
        "Longer games contribute more position samples. The window only changes the maps and location takeaways.",
    ]
    if merge:
        notes.append(
            "This reference rotated red side by 180 degrees, which mixes top and bottom lane. Zones are "
            "therefore merged (side lanes, river, epic pits). Rebuild the reference to separate them."
        )
    with st.expander("About this comparison"):
        st.markdown("\n".join(f"- {n}" for n in notes))
        st.markdown("- Uses all results and both sides. Match filters in the sidebar do not apply.")

    def png():
        return render_chart(
            "compare", mine, kind, start, end_time, True, options["sigma"], False, champion, role
        )

    def html():
        demo_note = ["Fictional demo matches, not real player performance."] if ctx["demo"] else []
        return report.build_report(
            f"{ctx['name']} · {champion} {ROLE_NAMES[role]}",
            f"{layer_name(kind)} · {window_text(start, stop)} · {summary}",
            png(),
            lines,
            ["Statistic", *frame.columns],
            [
                [name, *(int(v) if name == "Games" else float(v) for v in values)]
                for name, values in zip(frame.index, frame.to_numpy(), strict=True)
            ],
            demo_note + notes,
        )

    b1, b2 = st.columns(2)
    b1.download_button(
        "Export match report (HTML)", html, "match-report.html", "text/html", type="primary", width="stretch"
    )
    b2.download_button("Download comparison (PNG)", png, "comparison.png", "image/png", width="stretch")


def matchup_view(games, ctx, options):
    st.subheader("Side-by-side matchup")
    others = [p for p in ss.get("players", {}) if p != ctx["label"]]
    c1, c2 = st.columns(2)
    mode = (
        c1.segmented_control(
            "Compare",
            ["Wins vs losses", "Another player"],
            default="Wins vs losses",
            key="match_mode",
        )
        or "Wins vs losses"
    )
    if mode == "Another player":
        if not others:
            st.info(
                "Load a second player with Player lookup, then come back here. "
                f"Up to {MAX_PLAYERS} players stay available until you reload the page."
            )
            return
        other = c2.selectbox("Other player", others, key="match_other")
        names, groups = (ctx["name"], other.split(" · ")[0]), (games, ss.players[other])
        if names[0] == names[1]:
            names = (ctx["label"], other)
    else:
        names = ("Wins", "Losses")
        groups = tuple(analysis.filter_games(games, result=r) for r in ("Win", "Loss"))

    c1, c2, c3 = st.columns(3)
    champions = sorted({g["champ"] for group in groups for g in group})
    champion = c1.selectbox("Matchup champion", ["All", *champions])
    role = c2.selectbox("Matchup role", ["All", *ROLES], format_func=ROLE_NAMES.get)
    kind = c3.selectbox("Matchup layer", list(KINDS), format_func=layer_name)
    window = window_picker("Matchup window", "match_window")
    if not window:
        return
    lo, _, hi = window
    groups = [analysis.filter_games(g, champion, role) for g in groups]
    if not all(groups):
        st.info(
            f"Both sides need games: {names[0]} has {len(groups[0])}, {names[1]} has {len(groups[1])}. "
            "Try a wider selection."
        )
        return
    raw = [plots.histogram(analysis.points(g, kind, lo, hi, "lanes"), 100) for g in groups]
    three_maps(*raw, kind, options["sigma"], names, "matchup", options["landmarks"], False)
    stats = [analysis.summarize(g) for g in groups]
    lines = insights.takeaways(
        *(zones.zone_shares(r, relative=True) for r in raw),
        kind,
        int(raw[0].sum()),
        min(map(len, groups)),
        *stats,
        other_name="in losses" if mode == "Wins vs losses" else names[1],
        other_n=int(raw[1].sum()),
    )
    if mode == "Wins vs losses":
        lines = [
            line.replace("You ", "In wins you ", 1).replace("Your ", "In wins your ", 1) for line in lines
        ]
    left, right = st.columns([3, 2])
    with left:
        takeaway_card(lines)
    with right:
        st.markdown("**Full-game statistics**")
        st.dataframe(pd.DataFrame(dict(zip(names, stats, strict=True))).round(2), width="stretch")
    st.caption(
        "Match filters in the sidebar do not apply here. Orange means more activity for the left group."
    )


def sidebar(games):
    with st.sidebar:
        st.header("Match filters")
        st.caption("For Your heatmap, Macro and Champions.")
        champ = st.selectbox("Champion", ["All"] + sorted({g["champ"] for g in games}), key="champ")
        role = st.selectbox("Role", ["All"] + ROLES, format_func=ROLE_NAMES.get, key="role")
        result = st.radio("Result", ["All", "Win", "Loss"], horizontal=True, key="result")
        side = st.radio("Side", ["All", "Blue", "Red"], horizontal=True, key="side")
        lo, end = st.slider(
            "Game window (minutes)",
            0,
            60,
            (0, 60),
            key="window",
            help="60 means through the end of the game. Applies to Your heatmap only.",
        )
        st.button("Reset filters", on_click=reset_filters, width="stretch")
        st.header("Map display")
        landmarks = st.pills(
            "Landmarks",
            interactive.LANDMARKS,
            selection_mode="multi",
            key="landmarks",
            bind="query-params",
            help="Positions are approximate.",
        )
        with st.expander("Advanced"):
            sigma = st.slider("Smoothing", 1.0, 5.0, 2.0, 0.5, key="sigma")
            mirror = st.checkbox(
                "Flip red side onto blue",
                True,
                key="mirror",
                help="Reflects red-side games across the river: your base is bottom-left and top lane "
                "stays top lane.",
            )
            interpolate = st.checkbox(
                "Estimate positions between samples",
                False,
                key="interpolate",
                help="Straight-line estimates can cross terrain, recalls, and teleports.",
            )
    filtered = analysis.filter_games(games, champ, role, result, side)
    return filtered, {
        "lo": lo,
        "hi": float("inf") if end == 60 else end,
        "landmarks": landmarks or [],
        "sigma": sigma,
        "mirror": "lanes" if mirror else False,
        "interpolate": interpolate,
        "result": result,
        "text": f"{champ} · {ROLE_NAMES[role]} · {result} results · {side} side",
    }


def main():
    title, demo = st.columns([4, 1], vertical_alignment="bottom")
    title.title("LoL Heatmaps")
    if demo.button(
        "Explore demo",
        help="Fictional matches. No API key needed.",
        type="secondary" if "games" in ss else "primary",
        width="stretch",
    ):
        remember(demo_games(7), "Demo rival", "na1", 420)
        activate(demo_games(), "Demo player", "na1", 420, demo=True)
    st.write(
        "See where you play, where fights happen, and how your patterns compare with a high-elo reference."
    )
    connect_panel()

    if "games" not in ss:
        st.info("Analyze your recent matches or choose Explore demo to try the app immediately.")
        st.markdown(
            "**1. Load matches** · **2. Explore your map** · **3. Compare the same champion and role**"
        )
        return
    games, ctx = ss.games, ss.context
    st.subheader(ctx["name"])
    st.caption(
        f"Loaded results · {SERVER_NAMES[ctx['platform']]} · {QUEUE_NAMES[ctx['queue']]} · {len(games)} games"
    )
    if ctx["demo"]:
        st.info(
            "Demo mode: these matches are fictional and illustrate the interface, not real player performance."
        )
    for warning in ss.load_warnings:
        st.warning(warning)
    if not games:
        st.warning("No eligible Summoner’s Rift games found. Try another queue or check more recent matches.")
        return

    filtered, options = sidebar(games)
    view = st.radio(
        "View", VIEWS, horizontal=True, label_visibility="collapsed", key="view", bind="query-params"
    )
    if view == "Compare":
        compare_view(games, ctx, options)
        return
    if view == "Matchup":
        matchup_view(games, ctx, options)
        return
    st.caption(f"{len(filtered)} of {len(games)} games · {options['text']}")
    if not filtered:
        st.warning("No games match these filters. Use Reset filters to start again.")
        return
    # The reference mixes wins and losses, so a wins-only delta would be misleading.
    metric_cards(filtered, show_delta=options["result"] == "All")
    if view == "Champions":
        champions_view(filtered)
    elif view == "Macro":
        macro_view(filtered, options)
    else:
        heatmap_view(filtered, options)


main()
st.caption("Unofficial fan project. Not endorsed by Riot Games.")
