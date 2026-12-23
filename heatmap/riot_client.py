import random
import time
from collections.abc import Callable
from urllib.parse import quote

import requests

from .analysis import build_game
from .cache import _cached, read_cached, slim_match, slim_timeline
from .config import INTERVAL, ROUTES, TIERS


class RiotError(Exception):
    pass


class RiotKeyError(RiotError):
    """The API key is invalid or expired."""


# --------------------------------------------------------------------------- #
# API client
# --------------------------------------------------------------------------- #
class Riot:
    def __init__(self, key, platform, status=None, objectives=False):
        # objectives: re-download timelines cached before objective events were stored.
        self.objectives = objectives
        self.platform, self.region = platform, ROUTES[platform]
        self.s = requests.Session()
        self.s.headers["X-Riot-Token"] = key.strip()
        self.last = 0.0
        self.status = status or (lambda message: None)

    def get(self, path, params=None, platform=False):
        """Throttled GET. Returns JSON, or None on 404."""
        url = f"https://{self.platform if platform else self.region}.api.riotgames.com{path}"
        for attempt in range(6):
            time.sleep(max(0, INTERVAL - (time.monotonic() - self.last)))
            self.last = time.monotonic()
            try:
                r = self.s.get(url, params=params, timeout=30)
            except requests.RequestException:
                time.sleep(2**attempt)
                continue
            if r.status_code == 200:
                return r.json()
            if r.status_code == 404:
                return None
            if r.status_code == 429:
                delay = float(r.headers.get("Retry-After", 10)) + 1
                self.status(f"Riot rate limit reached. Retrying in {delay:.0f} seconds…")
                time.sleep(delay)
                continue
            if r.status_code in (401, 403):
                raise RiotKeyError(
                    "API key rejected. Dev keys expire every 24h; "
                    "regenerate yours at developer.riotgames.com."
                )
            if r.status_code >= 500:
                time.sleep(2**attempt)
                continue
            raise RiotError(f"HTTP {r.status_code} from {url}")
        raise RiotError(f"Gave up on {url} after repeated failures")

    def puuid(self, riot_id):
        if "#" not in riot_id:
            raise RiotError('Riot ID must look like "Name#TAG".')
        name, tag = riot_id.rsplit("#", 1)
        if not name.strip() or not tag.strip():
            raise RiotError("Enter both the name and tag, for example Name#TAG.")
        d = self.get(
            f"/riot/account/v1/accounts/by-riot-id/{quote(name.strip(), safe='')}/{quote(tag.strip(), safe='')}"
        )
        if not d:
            raise RiotError(f"{riot_id} not found. Check the Riot ID and the server.")
        return d["puuid"]

    def match_ids(self, puuid, count, queue=420):
        ids, start = [], 0
        while len(ids) < count:
            n = min(100, count - len(ids))
            params = {"start": start, "count": n, **({"queue": queue} if queue else {})}
            page = self.get(f"/lol/match/v5/matches/by-puuid/{puuid}/ids", params) or []
            ids += page
            start += len(page)
            if len(page) < n:
                break
        return ids

    def high_elo(self, n=50, tiers=TIERS):
        """PUUIDs of n players sampled at random (fixed seed) from the apex tiers, default Master+."""
        entries = []
        for tier in tiers:
            d = self.get(f"/lol/league/v4/{tier}leagues/by-queue/RANKED_SOLO_5x5", platform=True)
            entries += (d or {}).get("entries", [])
        random.Random(0).shuffle(entries)
        out = []
        for e in entries[:n]:
            p = e.get("puuid")
            if not p and e.get("summonerId"):  # older response shape
                p = (self.get(f"/lol/summoner/v4/summoners/{e['summonerId']}", platform=True) or {}).get(
                    "puuid"
                )
            if p:
                out.append(p)
        return out

    def match(self, mid):
        return _cached("matches", mid, lambda: self.get(f"/lol/match/v5/matches/{mid}"), slim_match)

    def timeline(self, mid):
        return _cached(
            "timelines",
            mid,
            lambda: self.get(f"/lol/match/v5/matches/{mid}/timeline"),
            slim_timeline,
            self.objectives,
        )


SUMMONERS_RIFT = 11
MIN_GAME_SECONDS = 300  # shorter games are remakes


def playable(match: dict) -> bool:
    return match["map"] == SUMMONERS_RIFT and match["dur"] >= MIN_GAME_SECONDS


def requests_needed(ids: list[str], objectives: bool = False) -> list[int]:
    """Requests still required per match (0 means fully cached, 2 means nothing cached)."""
    needed = []
    for match_id in ids:
        match = read_cached("matches", match_id)
        skip_timeline = match and not playable(match)
        timeline = skip_timeline or read_cached("timelines", match_id, objectives) is not None
        needed.append((match is None) + (not timeline))
    return needed


def progress_text(needed: list[int], done: int) -> str:
    """Cached and downloaded counts so far, and the minimum time the rate limit allows."""
    cached = sum(n == 0 for n in needed[:done])
    seconds = sum(needed[done:]) * INTERVAL
    left = f"about {seconds / 60:.0f} min left" if seconds >= 90 else f"about {seconds:.0f} s left"
    return f"{done} of {len(needed)} matches · {cached} from cache · {done - cached} downloaded" + (
        f" · {left}" if seconds else ""
    )


def collect(
    client: "Riot",
    puuid: str,
    ids: list[str],
    champ: str | None = None,
    role: str | None = None,
    tick: Callable[[float, str], None] | None = None,
    warnings: list[str] | None = None,
) -> list[dict]:
    """Fetch one player's games (optionally only a champion/role). Skips remakes and non-SR maps.

    If a request fails after some games loaded, those games are kept and a message is
    appended to ``warnings``; if it fails before any loaded, the error is raised.
    """
    games = []
    for i, match_id in enumerate(ids):
        if tick:
            tick(i / max(len(ids), 1), f"Fetching games ({i}/{len(ids)})")
        try:
            match = client.match(match_id)
            if not match or not playable(match):
                continue
            player = next((x for x in match["players"] if x["puuid"] == puuid), None)
            if not player or (champ and player["champ"] != champ) or (role and player["role"] != role):
                continue
            timeline = client.timeline(match_id)
            game = build_game(match_id, match, timeline, puuid) if timeline else None
            if game:
                games.append(game)
        except RiotError as exc:
            if not games:
                raise
            if warnings is not None:
                warnings.append(f"Loaded {len(games)} games before the request failed: {exc}")
            break
        finally:
            if tick:
                tick(
                    (i + 1) / max(len(ids), 1),
                    f"Processed {i + 1} of {len(ids)} matches; {len(games)} usable games",
                )
    return games


def benchmark(client, champ, role, want, tick=None, players=50, per_player=20):
    """Collect `want` games of champ/role from players in matches of sampled Master+ accounts."""
    games, seen = [], set()
    pool = client.high_elo(players)
    for i, puuid in enumerate(pool):
        if len(games) >= want:
            break
        if tick:
            tick(
                max(i / len(pool), len(games) / want),
                f"Scanning high-elo players ({i + 1}/{len(pool)}) - {len(games)}/{want} games found",
            )
        ids = [x for x in client.match_ids(puuid, per_player) if x not in seen]
        seen.update(ids)
        games += collect(client, puuid, ids, champ, role)
    return games[:want]
