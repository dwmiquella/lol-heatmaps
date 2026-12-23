"""Named Summoner's Rift zones and landmarks, in game coordinates (approximate).

Zones describe a map where blue base is bottom-left. ``merge_sides`` collapses top/bottom
pairs, for data whose red side was rotated 180 degrees: that rotation swaps top and bottom
lane, so only zones that survive the swap can be compared.
"""

from functools import lru_cache

import numpy as np

from .config import MAP

DRAGON, BARON = (9866, 4414), (5007, 10471)
TOP_LANE = [(1250, 4800), (1250, 11600), (1900, 12980), (3300, 13650), (10000, 13650)]
BOT_LANE = [(y, x) for x, y in TOP_LANE]
MID_LANE = [(3900, 3900), (11000, 11000)]
RIVER = [
    (2760, 12110),
    (3630, 10080),
    (5520, 8920),
    (7120, 7610),
    (8420, 6590),
    (10750, 5430),
    (11620, 3540),
    (12200, 2960),
]
JUNGLE_LABELS = {
    "Blue top jungle": (3300, 7600),
    "Blue bot jungle": (7500, 3200),
    "Red top jungle": (7400, 11700),
    "Red bot jungle": (11500, 7300),
}
_BLUE_TURRETS = {
    "top outer": (981, 10441),
    "top inner": (1512, 6699),
    "top inhibitor": (1169, 4287),
    "mid outer": (5846, 6396),
    "mid inner": (5048, 4812),
    "mid inhibitor": (3651, 3696),
    "bot outer": (10504, 1029),
    "bot inner": (6919, 1483),
    "bot inhibitor": (4281, 1253),
}
_RED_TURRETS = {
    "top outer": (4318, 13875),
    "top inner": (7943, 13411),
    "top inhibitor": (10481, 13650),
    "mid outer": (8955, 8510),
    "mid inner": (9767, 10113),
    "mid inhibitor": (11134, 11207),
    "bot outer": (13866, 4505),
    "bot inner": (13327, 8226),
    "bot inhibitor": (13624, 10572),
}
TURRETS = {"Blue": _BLUE_TURRETS, "Red": _RED_TURRETS}

ZONES = [
    "Blue base",
    "Red base",
    "Dragon pit",
    "Baron pit",
    "Top lane",
    "Mid lane",
    "Bot lane",
    "Top-side river",
    "Bot-side river",
    *JUNGLE_LABELS,
]
MERGED = {
    "Dragon pit": "Epic monster pits",
    "Baron pit": "Epic monster pits",
    "Top lane": "Side lanes",
    "Bot lane": "Side lanes",
    "Top-side river": "River",
    "Bot-side river": "River",
    "Blue top jungle": "Blue jungle",
    "Blue bot jungle": "Blue jungle",
    "Red top jungle": "Red jungle",
    "Red bot jungle": "Red jungle",
}


def _distance(xy: np.ndarray, path: list[tuple[float, float]]) -> np.ndarray:
    """Distance from each point to the nearest segment of ``path``."""
    best = np.full(len(xy), np.inf)
    for start, end in zip(path, path[1:], strict=False):
        a, d = np.array(start, float), np.subtract(end, start, dtype=float)
        t = np.clip((xy - a) @ d / (d @ d), 0, 1)
        best = np.minimum(best, np.linalg.norm(xy - (a + t[:, None] * d), axis=1))
    return best


def classify(xy: np.ndarray, merge_sides: bool = False, relative: bool = False) -> np.ndarray:
    """Zone name per point. ``relative`` says Own/Enemy instead of Blue/Red."""
    xy = np.asarray(xy, float).reshape(-1, 2)
    x, y = xy.T
    top, blue = y > x, x + y < MAP
    conditions = [
        np.hypot(x, y) < 4900,
        np.hypot(MAP - x, MAP - y) < 4900,
        np.linalg.norm(xy - DRAGON, axis=1) < 900,
        np.linalg.norm(xy - BARON, axis=1) < 900,
        _distance(xy, TOP_LANE) < 900,
        _distance(xy, MID_LANE) < 800,
        _distance(xy, BOT_LANE) < 900,
        (_distance(xy, RIVER) < 800) & top,
        _distance(xy, RIVER) < 800,
        blue & top,
        blue,
        top,
    ]
    names = [MERGED.get(z, z) if merge_sides else z for z in ZONES]
    if relative:
        names = [z.replace("Blue ", "Own ").replace("Red ", "Enemy ") for z in names]
    return np.select(conditions, names[:-1], default=names[-1])


@lru_cache(maxsize=16)
def zone_grid(bins: int, merge_sides: bool = False, relative: bool = False) -> np.ndarray:
    """Zone name at the center of each [x, y] histogram cell."""
    centers = (np.arange(bins) + 0.5) * MAP / bins
    x, y = np.meshgrid(centers, centers, indexing="ij")
    return classify(np.column_stack([x.ravel(), y.ravel()]), merge_sides, relative).reshape(bins, bins)


def zone_shares(hist: np.ndarray, merge_sides: bool = False, relative: bool = False) -> dict[str, float]:
    """Fraction of a square histogram's total in each zone (empty input gives an empty dict)."""
    total = float(hist.sum())
    if not total:
        return {}
    names = zone_grid(len(hist), merge_sides, relative)
    return {str(z): float(hist[names == z].sum()) / total for z in np.unique(names)}
