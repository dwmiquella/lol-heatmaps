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


def _cached(kind: str, match_id: str, fetch: Callable[[], Any], slim: Callable[[Any], dict]) -> dict | None:
    """Return the cached slim payload, or fetch, slim and store it.

    Writes go to a temporary file first and are moved into place with ``os.replace``,
    so an interrupted write can never leave a half-written JSON file behind.
    Unreadable files, and match files from before queue metadata existed, are fetched again.
    """
    path = CACHE / kind / f"{match_id}.json"
    if path.exists():
        try:
            data = json.loads(path.read_text())
            if kind != "matches" or "queue" in data:
                return data
        except (OSError, ValueError):
            pass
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


def slim_timeline(timeline: dict) -> dict:
    """Keep per-minute positions by participant id and champion-kill events."""
    positions, events = {}, []
    for frame in timeline["info"]["frames"]:
        for pid, participant in frame.get("participantFrames", {}).items():
            if "position" in participant:
                positions.setdefault(pid, []).append(
                    [frame["timestamp"], participant["position"]["x"], participant["position"]["y"]]
                )
        for event in frame.get("events", []):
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
    return {"pos": positions, "ev": events}
