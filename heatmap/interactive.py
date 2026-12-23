"""Interactive Plotly maps. Static PNG figures for export live in ``plots``."""

import base64
from functools import lru_cache
from pathlib import Path

import matplotlib
import numpy as np
import plotly.graph_objects as go

from . import zones
from .config import KINDS, MAP
from .plots import DIVERGING

LANDMARKS = ["Lanes", "River", "Jungle", "Epic pits", "Turrets"]
# Distinct shapes as well as colors, so identity never depends on color alone.
MARKERS = {
    "k": ("Kill", "#338ced", "triangle-up"),
    "d": ("Death", "#e76624", "x"),
    "a": ("Assist", "#00a888", "diamond"),
}
INK = "#172235"
SURFACE = "#0b0f16"


@lru_cache(maxsize=1)
def _map_uri():
    path = Path(__file__).resolve().parent.parent / "assets" / "map11.png"
    return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode() if path.exists() else None


@lru_cache(maxsize=8)
def _colorscale(name: str, diverging: bool = False) -> list:
    """Matplotlib colormap as Plotly stops that fade to transparent where the value is zero."""
    cmap = DIVERGING if diverging else matplotlib.colormaps[name]
    stops = []
    for t in np.linspace(0, 1, 41):
        strength = abs(2 * t - 1) if diverging else t
        r, g, b, _ = cmap(t)
        alpha = min(1, strength / 0.2) * 0.82
        stops.append([float(t), f"rgba({r * 255:.0f},{g * 255:.0f},{b * 255:.0f},{alpha:.2f})"])
    return stops


def base_map(title: str, height: int = 620) -> go.Figure:
    fig = go.Figure()
    if _map_uri():
        fig.add_layout_image(
            source=_map_uri(),
            xref="x",
            yref="y",
            x=0,
            y=MAP,
            sizex=MAP,
            sizey=MAP,
            sizing="stretch",
            layer="below",
            opacity=0.5,
        )
    axis = {"range": [0, MAP], "visible": False, "constrain": "domain"}
    fig.update_layout(
        title={"text": title, "font": {"size": 15}, "y": 0.99, "yanchor": "top"},
        height=height,
        margin={"l": 0, "r": 0, "t": 56, "b": 0},
        xaxis=axis,
        yaxis={**axis, "scaleanchor": "x"},
        plot_bgcolor=SURFACE,
        paper_bgcolor="rgba(0,0,0,0)",
        font={"color": INK, "family": "sans-serif"},
        legend={"orientation": "h", "y": 1, "yanchor": "bottom", "x": 0.5, "xanchor": "center"},
        modebar={"bgcolor": "rgba(0,0,0,0)", "color": "#8793a8", "activecolor": INK},
        dragmode="pan",
    )
    return fig


def _empty(fig: go.Figure, text: str) -> go.Figure:
    return fig.add_annotation(
        text=text, x=MAP / 2, y=MAP / 2, showarrow=False, bgcolor="#18212e", font={"color": "white"}
    )


def _add_grid(fig, data, hover, colorscale, vmin, vmax, bar_title):
    centers = (np.arange(len(data)) + 0.5) * MAP / len(data)
    fig.add_heatmap(
        x=centers,
        y=centers,
        z=data.T,
        customdata=hover.T,
        colorscale=colorscale,
        zmin=vmin,
        zmax=vmax,
        zsmooth="best",
        hovertemplate="%{customdata}<br>x %{x:,.0f} · y %{y:,.0f}<br>This cell: %{z:.3%}<extra></extra>",
        colorbar={
            "title": {"text": bar_title, "side": "bottom", "font": {"size": 11}},
            "orientation": "h",
            "tickformat": ".2~%",
            "nticks": 5,
            "thickness": 10,
            "y": 0,
            "yanchor": "top",
            "ypad": 4,
        },
    )


def _zone_text(bins, merge_sides, relative, describe) -> np.ndarray:
    names = zones.zone_grid(bins, merge_sides, relative)
    lines = {str(z): f"<b>{z}</b><br>{describe(str(z))}" for z in np.unique(names)}
    return np.vectorize(lines.get, otypes=[object])(names)


def density_map(
    data: np.ndarray,
    raw: np.ndarray,
    kind: str,
    title: str,
    vmax: float | None = None,
    merge_sides: bool = False,
    relative: bool = True,
    height: int = 620,
) -> go.Figure:
    """Smoothed ``data`` with the share of unsmoothed ``raw`` samples per zone on hover."""
    fig = base_map(title, height)
    if not data.any():
        return _empty(fig, f"No {KINDS[kind][0].lower()} in this window")
    shares = zones.zone_shares(raw, merge_sides, relative)
    unit = "positions" if kind == "pos" else KINDS[kind][0].lower()
    hover = _zone_text(
        len(data), merge_sides, relative, lambda z: f"{shares.get(z, 0):.1%} of {unit} in this zone"
    )
    _add_grid(
        fig,
        data,
        hover,
        _colorscale(KINDS[kind][1]),
        0,
        vmax or float(data.max()),
        "Share of samples per cell",
    )
    return fig


def difference_map(
    a: np.ndarray,
    b: np.ndarray,
    raw_a: np.ndarray,
    raw_b: np.ndarray,
    names: tuple[str, str] = ("You", "Reference"),
    merge_sides: bool = False,
    height: int = 620,
) -> go.Figure:
    fig = base_map(f"{names[0]} minus {names[1]}", height)
    if not a.any() or not b.any():
        return _empty(fig, "Both groups need samples")
    sa, sb = (zones.zone_shares(raw, merge_sides, True) for raw in (raw_a, raw_b))

    def describe(zone):
        x, y = sa.get(zone, 0), sb.get(zone, 0)
        return f"{names[0]}: {x:.1%} · {names[1]}: {y:.1%}<br>Zone delta: {100 * (x - y):+.1f} points"

    delta = a - b
    vmax = float(np.abs(delta).max()) or 1.0
    hover = _zone_text(len(a), merge_sides, True, describe)
    _add_grid(
        fig,
        delta,
        hover,
        _colorscale("", True),
        -vmax,
        vmax,
        f"Orange: more {names[0]} · Blue: more {names[1]}",
    )
    return fig


def add_landmarks(
    fig: go.Figure, selected: list[str], merge_sides: bool = False, relative: bool = True
) -> go.Figure:
    def side(name):
        return name.replace("Blue", "Own").replace("Red", "Enemy") if relative else name

    def label(text, at):
        fig.add_annotation(
            text=text,
            x=at[0],
            y=at[1],
            showarrow=False,
            font={"color": "white", "size": 11},
            bgcolor="rgba(11,15,22,0.7)",
        )

    def path(points, dash):
        x, y = zip(*points, strict=True)
        fig.add_scatter(
            x=x,
            y=y,
            mode="lines",
            line={"color": "rgba(255,255,255,0.75)", "width": 2, "dash": dash},
            hoverinfo="skip",
            showlegend=False,
        )

    if "Lanes" in selected:
        side_lanes = ("Side lane", "Side lane") if merge_sides else ("Top lane", "Bot lane")
        for points, name, at in (
            (zones.TOP_LANE, side_lanes[0], (2300, 12900)),
            (zones.MID_LANE, "Mid lane", (7435, 7435)),
            (zones.BOT_LANE, side_lanes[1], (12600, 1900)),
        ):
            path(points, "dash")
            label(name, at)
    if "River" in selected:
        path(zones.RIVER, "dot")
        label("River", (3700, 11500))
        label("River", (11200, 3400))
    if "Jungle" in selected:
        for name, at in zones.JUNGLE_LABELS.items():
            label(side(zones.MERGED[name] if merge_sides else name), at)
    if "Epic pits" in selected:
        for name, (x, y) in (("Dragon pit", zones.DRAGON), ("Baron pit", zones.BARON)):
            fig.add_shape(
                type="circle",
                x0=x - 900,
                x1=x + 900,
                y0=y - 900,
                y1=y + 900,
                line={"color": "white", "width": 2},
            )
            label("Epic pit" if merge_sides else name, (x, y))
    if "Turrets" in selected:
        for team, color in (("Blue", "#6db3ff"), ("Red", "#ff8a8a")):
            spots = zones.TURRETS[team]
            text = [name.split(" ", 1) if merge_sides else ["", name] for name in spots]
            fig.add_scatter(
                x=[p[0] for p in spots.values()],
                y=[p[1] for p in spots.values()],
                mode="markers",
                marker={
                    "symbol": "square",
                    "size": 10,
                    "color": color,
                    "line": {"color": "white", "width": 1.5},
                },
                text=[f"{side(team)} {t[1]} turret" for t in text],
                hovertemplate="%{text}<extra></extra>",
                showlegend=False,
            )
    return fig


def add_events(fig: go.Figure, kind: str, rows: list[dict]) -> go.Figure:
    """Exact kill, death or assist markers with champion, result and time on hover."""
    name, color, symbol = MARKERS[kind]
    return fig.add_scatter(
        x=[r["x"] for r in rows],
        y=[r["y"] for r in rows],
        mode="markers",
        name=f"{name}s ({len(rows)})",
        marker={"symbol": symbol, "size": 10, "color": color, "line": {"color": "white", "width": 1.5}},
        text=[f"{r['champ']} · {'Win' if r['win'] else 'Loss'} · {_clock(r['minute'])}" for r in rows],
        hovertemplate=f"<b>{name}</b><br>%{{text}}<br>x %{{x:,.0f}} · y %{{y:,.0f}}<extra></extra>",
        showlegend=True,
    )


def presence_map(rows: list[dict], title: str) -> go.Figure:
    """Last recorded position before each objective, by which team took it."""
    fig = base_map(title)
    sampled = [r for r in rows if r["near"] is not None]
    if not sampled:
        return _empty(fig, "No recorded positions before these objectives")
    for ours, name, color, symbol in (
        (True, "Your team took it", "#338ced", "circle"),
        (False, "Enemy took it", "#e76624", "x"),
    ):
        group = [r for r in sampled if r["ours"] == ours]
        fig.add_scatter(
            x=[r["x"] for r in group],
            y=[r["y"] for r in group],
            mode="markers",
            name=f"{name} ({len(group)})",
            marker={"symbol": symbol, "size": 11, "color": color, "line": {"color": "white", "width": 1.5}},
            text=[
                f"<b>{r['objective']}</b> at {_clock(r['minute'])}<br>{r['champ']} · "
                f"{'Win' if r['win'] else 'Loss'}<br>You were {r['distance']:,.0f} units away, "
                f"{r['seconds']:.0f} s before"
                for r in group
            ],
            hovertemplate="%{text}<extra></extra>",
            showlegend=True,
        )
    return fig


def _clock(minutes: float) -> str:
    seconds = int(minutes * 60)
    return f"{seconds // 60}:{seconds % 60:02d}"
