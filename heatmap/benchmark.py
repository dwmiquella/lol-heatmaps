import json
from functools import lru_cache
from pathlib import Path

import numpy as np

BENCH = Path(__file__).resolve().parent.parent / "data" / "benchmark.npz"


@lru_cache(maxsize=1)
def _bench():
    if not BENCH.exists():
        return None, {}
    z = np.load(BENCH)
    return z, json.loads(str(z["meta"]))


def bench_meta():
    return _bench()[1]


def bench_entry(champ, role):
    z, meta = _bench()
    key = f"{champ}_{role}"
    if z is None or key not in meta.get("stats", {}):
        return None
    return {"grid": z[key], "stats": meta["stats"][key]}


def matched_reference(games):
    """Reference totals weighted to the player's own champion/role mix.

    Returns ``(games that have a reference, totals)``. Each game contributes one average
    reference game for its champion and role, so a mixed pool is compared like for like.
    """
    queue = bench_meta().get("queue", 420)
    matched, totals = [], {}
    for game in games:
        entry = bench_entry(game["champ"], game["role"]) if game.get("queue") == queue else None
        if not entry:
            continue
        matched.append(game)
        for key, value in entry["stats"].items():
            totals[key] = totals.get(key, 0) + value / entry["stats"]["n"]
    return matched, totals
