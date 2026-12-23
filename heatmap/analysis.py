"""Game selection, statistics and point extraction, independent of the UI.

Data shapes (produced by ``cache.slim_match`` / ``cache.slim_timeline``):

- A *game* is one player's view of one match: the slim participant stats (``champ``,
  ``role``, ``team``, ``win``, ``k``/``d``/``a``, ``cs``, ``gold``, ``dmg``, ``vis``,
  ``kp``) plus ``id``, ``dur`` (seconds), ``queue``, ``patch``, ``pos`` (a list of
  ``[ms, x, y]`` samples) and ``ev`` (a list of ``[ms, x, y, kind]`` with kind
  ``"k"``/``"d"``/``"a"``), and ``obj``: ``[ms, x, y, type, team]`` objective takedowns by
  the team that took them, or None when the timeline was cached before they were stored.
"""

from typing import Any

import numpy as np

from .config import MAP

Game = dict[str, Any]
Totals = dict[str, float]

MS_PER_MINUTE = 60_000


def build_game(match_id: str, match: dict, timeline: dict, puuid: str) -> Game | None:
    """Combine a slim match and timeline into one player's game record."""
    player = next((x for x in match["players"] if x["puuid"] == puuid), None)
    if not player:
        return None
    pid, events = player["pid"], []
    for t, x, y, killer, victim, assists in timeline["ev"]:
        if killer == pid:
            kind = "k"
        elif victim == pid:
            kind = "d"
        elif pid in assists:
            kind = "a"
        else:
            continue
        events.append([t, x, y, kind])
    return {
        **player,
        "id": match_id,
        "dur": match["dur"],
        "queue": match.get("queue"),
        "patch": match.get("ver", ""),
        "pos": timeline["pos"].get(str(pid), []),
        "ev": events,
        "obj": timeline.get("obj"),
    }


SUM_KEYS = ["win", "k", "d", "a", "cs", "gold", "dmg", "vis", "dur"]


def sums(games: list[Game]) -> Totals:
    """Additive totals, so statistics can be stored and merged before averaging."""
    kill_participation = [g["kp"] for g in games if g.get("kp") is not None]
    return {
        **{key: sum(g[key] for g in games) for key in SUM_KEYS},
        "n": len(games),
        "kp": sum(kill_participation),
        "kpn": len(kill_participation),
    }


def summarize_sums(totals: Totals) -> dict[str, float]:
    """Turn additive totals into per-game and per-minute statistics."""
    n = totals["n"]
    if not n:
        return {}
    minutes = totals["dur"] / 60
    return {
        "Games": n,
        "Win rate %": 100 * totals["win"] / n,
        "KDA": (totals["k"] + totals["a"]) / max(totals["d"], 1),
        "Kills": totals["k"] / n,
        "Deaths": totals["d"] / n,
        "Assists": totals["a"] / n,
        "CS/min": totals["cs"] / minutes,
        "Gold/min": totals["gold"] / minutes,
        "Damage/min": totals["dmg"] / minutes,
        "Vision/min": totals["vis"] / minutes,
        "Kill part. %": 100 * totals["kp"] / totals["kpn"] if totals["kpn"] else float("nan"),
    }


def summarize(games: list[Game]) -> dict[str, float]:
    return summarize_sums(sums(games)) if games else {}


def orient(xy: np.ndarray, team: int, mirror: bool | str) -> np.ndarray:
    """Bring red-side coordinates onto blue side.

    ``True`` or ``"rotate"`` turns the map 180 degrees, which also swaps top and bottom lane.
    ``"lanes"`` reflects across the river instead, so top stays top and Dragon stays Dragon.
    """
    if not mirror or team != 200:
        return xy
    return MAP - xy[:, ::-1] if mirror == "lanes" else MAP - xy


def points(
    games: list[Game],
    kind: str,
    lo: float = 0,
    hi: float = 1e9,
    mirror: bool | str = False,
    step: float = 5,
    interpolate: bool = False,
) -> np.ndarray:
    """Map coordinates of ``kind`` ("pos", "k", "d" or "a") in the minute window [lo, hi).

    With ``interpolate``, positions are re-sampled every ``step`` seconds along straight
    lines between the recorded samples. With ``mirror``, red-side games are moved onto
    blue side so both halves of a match history share one orientation (see ``orient``).
    """
    if hi <= lo:
        return np.empty((0, 2))
    start_ms, end_ms = lo * MS_PER_MINUTE, hi * MS_PER_MINUTE
    out = []
    for game in games:
        if kind == "pos":
            samples = np.array(game["pos"], dtype=float)
            if len(samples) == 0:
                continue
            times = (
                np.arange(samples[0, 0], samples[-1, 0] + 1, step * 1000) if interpolate else samples[:, 0]
            )
            xy = np.column_stack(
                [
                    np.interp(times, samples[:, 0], samples[:, 1]),
                    np.interp(times, samples[:, 0], samples[:, 2]),
                ]
            )
            xy = xy[(times >= start_ms) & (times < end_ms)]
        else:
            xy = np.array(
                [[x, y] for t, x, y, k in game["ev"] if k == kind and start_ms <= t < end_ms], dtype=float
            ).reshape(-1, 2)
        out.append(orient(xy, game["team"], mirror))
    return np.vstack(out) if out else np.empty((0, 2))


def filter_games(
    games: list[Game],
    champ: str = "All",
    role: str = "All",
    result: str = "All",
    side: str = "All",
    queue: int | None = None,
) -> list[Game]:
    return [
        g
        for g in games
        if (champ == "All" or g["champ"] == champ)
        and (role == "All" or g["role"] == role)
        and (result == "All" or g["win"] == (result == "Win"))
        and (side == "All" or g["team"] == (100 if side == "Blue" else 200))
        and (queue is None or g.get("queue") == queue)
    ]


def time_buckets(lo: float, hi: float) -> tuple[list[int], int, float]:
    """Return overlapping half-open 5-minute buckets; bucket 8 covers 40+ minutes."""
    if lo < 0 or hi <= lo:
        raise ValueError("Choose an end time later than the start time.")
    buckets = [b for b in range(9) if (float("inf") if b == 8 else (b + 1) * 5) > lo and b * 5 < hi]
    return buckets, buckets[0] * 5, float("inf") if buckets[-1] == 8 else (buckets[-1] + 1) * 5


def event_rows(
    games: list[Game], kind: str, lo: float = 0, hi: float = 1e9, mirror: bool | str = False
) -> list[dict[str, Any]]:
    """One row per kill, death or assist, for exact markers."""
    rows = []
    for game in games:
        for t, x, y, event in game["ev"]:
            if event == kind and lo * MS_PER_MINUTE <= t < hi * MS_PER_MINUTE:
                px, py = orient(np.array([[x, y]], float), game["team"], mirror)[0]
                rows.append(
                    {
                        "x": float(px),
                        "y": float(py),
                        "minute": t / MS_PER_MINUTE,
                        "champ": game["champ"],
                        "win": game["win"],
                    }
                )
    return rows


OBJECTIVES = {
    "dragon": "Dragon",
    "baron": "Baron",
    "herald": "Rift Herald",
    "grubs": "Voidgrubs",
    "turret": "Turret",
}
FIGHT_GAP_MS = 60_000


def objective_presence(
    games: list[Game], lead_seconds: float = 60, radius: float = 3000, mirror: bool | str = "lanes"
) -> list[dict[str, Any]]:
    """Where the player was shortly before each objective fell.

    Uses the last recorded position in the ``lead_seconds`` before the takedown. Riot records
    about one position per minute, so a fight without a sample is returned with ``near`` None.
    Voidgrubs taken by one team within a minute count as one fight.
    """
    rows = []
    for game in games:
        last_grubs: dict[int, float] = {}
        for t, x, y, kind, team in sorted(game.get("obj") or [], key=lambda e: e[0]):
            if kind not in OBJECTIVES:
                continue
            if kind == "grubs":
                previous, last_grubs[team] = last_grubs.get(team), t
                if previous is not None and t - previous <= FIGHT_GAP_MS:
                    continue
            row = {
                "objective": OBJECTIVES[kind],
                "minute": t / MS_PER_MINUTE,
                "ours": team == game["team"],
                "champ": game["champ"],
                "win": game["win"],
                "near": None,
            }
            before = [p for p in game["pos"] if t - lead_seconds * 1000 <= p[0] <= t]
            if before:
                sample = max(before, key=lambda p: p[0])
                distance = float(np.hypot(sample[1] - x, sample[2] - y))
                px, py = orient(np.array([sample[1:3]], float), game["team"], mirror)[0]
                row |= {
                    "x": float(px),
                    "y": float(py),
                    "distance": distance,
                    "seconds": (t - sample[0]) / 1000,
                    "near": distance <= radius,
                }
            rows.append(row)
    return rows


def presence_table(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Presence rate per objective, split by which team took it."""

    def rate(items):
        sampled = [r for r in items if r["near"] is not None]
        return 100 * sum(r["near"] for r in sampled) / len(sampled) if sampled else None

    table = []
    for name in OBJECTIVES.values():
        group = [r for r in rows if r["objective"] == name]
        if group:
            ours, theirs = [r for r in group if r["ours"]], [r for r in group if not r["ours"]]
            table.append(
                {
                    "Objective": name,
                    "Yours": len(ours),
                    "Near yours %": rate(ours),
                    "Enemy's": len(theirs),
                    "Near enemy's %": rate(theirs),
                    "Sampled": sum(r["near"] is not None for r in group),
                }
            )
    return table
