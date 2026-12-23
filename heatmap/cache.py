"""Disk cache of slimmed Riot API responses.

Only the fields the app uses are stored, which keeps the cache small and avoids
keeping full match payloads (which include other players' details) on disk.
"""

import json
import os
import tempfile
from collections.abc import Callable
from typing import Any

from .config import CACHE


def read_cached(kind: str, match_id: str, objectives: bool = False) -> dict | None:
    """Return a usable cached payload, or None if it is missing, corrupt or outdated.

    Match files from before queue metadata are outdated. Timelines from before objective
    events are outdated only when ``objectives`` is requested, so benchmark builds, which do
    not use them, never re-download thousands of files.
    """
    try:
        data = json.loads((CACHE / kind / f"{match_id}.json").read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or (kind == "matches" and "queue" not in data):
        return None
    return None if objectives and kind == "timelines" and "obj" not in data else data


def _cached(
    kind: str,
    match_id: str,
    fetch: Callable[[], Any],
    slim: Callable[[Any], dict],
    objectives: bool = False,
) -> dict | None:
    """Return the cached slim payload, or fetch, slim and store it.

    Writes go to a temporary file first and are moved into place with ``os.replace``,
    so an interrupted write can never leave a half-written JSON file behind.
    Files that ``read_cached`` rejects are fetched again.
    """
    path = CACHE / kind / f"{match_id}.json"
    data = read_cached(kind, match_id, objectives)
    if data is not None:
        return data
    raw = fetch()
    if raw is None:
        return None
    data = slim(raw)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as f:
        tmp = f.name
        json.dump(data, f)
    try:
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return data


def slim_match(match: dict) -> dict:
    """Keep map, queue, duration, version and per-participant statistics."""
    info = match["info"]
    return {
        "map": info.get("mapId"),
        "queue": info.get("queueId"),
        "dur": info.get("gameDuration", 0),
        "ver": info.get("gameVersion", ""),
        "players": [
            {
                "puuid": p["puuid"],
                "pid": p["participantId"],
                "team": p["teamId"],
                "champ": p["championName"],
                "role": p.get("teamPosition", ""),
                "win": p["win"],
                "k": p["kills"],
                "d": p["deaths"],
                "a": p["assists"],
                "cs": p["totalMinionsKilled"] + p.get("neutralMinionsKilled", 0),
                "vis": p.get("visionScore", 0),
                "dmg": p["totalDamageDealtToChampions"],
                "gold": p["goldEarned"],
                "kp": p.get("challenges", {}).get("killParticipation"),
            }
            for p in info["participants"]
        ],
    }


MONSTERS = {
    "DRAGON": "dragon",
    "BARON_NASHOR": "baron",
    "RIFTHERALD": "herald",
    "HORDE": "grubs",
}


def slim_objective(event: dict) -> list | None:
    """``[ms, x, y, type, team that took it]`` for a tracked monster or turret, else None."""
    if "position" not in event:
        return None
    if event.get("type") == "ELITE_MONSTER_KILL":
        kind, team = MONSTERS.get(event.get("monsterType")), event.get("killerTeamId")
        if team not in (100, 200):  # older payloads only name the killer
            killer = event.get("killerId", 0)
            team = (100 if killer <= 5 else 200) if killer else None
    elif event.get("type") == "BUILDING_KILL" and event.get("buildingType") == "TOWER_BUILDING":
        # teamId is the team that lost the turret.
        kind, team = "turret", {100: 200, 200: 100}.get(event.get("teamId"))
    else:
        return None
    if not kind or not team:
        return None
    return [event["timestamp"], event["position"]["x"], event["position"]["y"], kind, team]


def slim_timeline(timeline: dict) -> dict:
    """Keep per-minute positions by participant id, champion kills and objective takedowns."""
    positions, events, objectives = {}, [], []
    for frame in timeline["info"]["frames"]:
        for pid, participant in frame.get("participantFrames", {}).items():
            if "position" in participant:
                positions.setdefault(pid, []).append(
                    [frame["timestamp"], participant["position"]["x"], participant["position"]["y"]]
                )
        for event in frame.get("events", []):
            objective = slim_objective(event)
            if objective:
                objectives.append(objective)
            if event.get("type") == "CHAMPION_KILL" and "position" in event:
                events.append(
                    [
                        event["timestamp"],
                        event["position"]["x"],
                        event["position"]["y"],
                        event.get("killerId", 0),
                        event.get("victimId", 0),
                        event.get("assistingParticipantIds", []),
                    ]
                )
    return {"pos": positions, "ev": events, "obj": objectives}
