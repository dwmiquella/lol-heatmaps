"""Plain-English takeaways from zone shares and full-game statistics."""

import math

MIN_GAMES = 4
MIN_SAMPLES = {"pos": 60, "k": 15, "d": 15, "a": 15}
MIN_GAP = 0.03  # ignore differences under three percentage points
STAT_GAP = 0.10
VERBS = {
    "pos": "spend {gap:.0f} points {word} of your time",
    "k": "get {gap:.0f} points {word} of your kills",
    "d": "take {gap:.0f} points {word} of your deaths",
    "a": "get {gap:.0f} points {word} of your assists",
}


def spatial_takeaways(
    mine: dict[str, float],
    other: dict[str, float],
    kind: str,
    n: int,
    other_name: str = "the reference",
    other_n: int | None = None,
    limit: int = 3,
) -> list[str]:
    """Largest zone differences that exceed both ``MIN_GAP`` and two standard errors.

    ``n`` and ``other_n`` are recorded samples. Leave ``other_n`` out for a large reference.
    """
    if not mine or not other:
        return []
    found = []
    for zone in mine.keys() | other.keys():
        a, b = mine.get(zone, 0.0), other.get(zone, 0.0)
        variance = a * (1 - a) / max(n, 1) + (b * (1 - b) / max(other_n, 1) if other_n is not None else 0)
        if abs(a - b) >= max(MIN_GAP, 2 * math.sqrt(variance)):
            found.append((abs(a - b), zone, a, b))
    found.sort(key=lambda item: (-item[0], item[1]))
    return [
        f"You {VERBS[kind].format(gap=100 * gap, word='more' if a > b else 'less')} in **{zone}** "
        f"than {other_name} ({a:.0%} vs {b:.0%})."
        for gap, zone, a, b in found[:limit]
    ]


def stat_takeaways(mine: dict[str, float], other: dict[str, float], other_name: str = "the reference"):
    lines = []
    for key, label, digits in (("CS/min", "CS/min", 1), ("Vision/min", "vision/min", 2), ("KDA", "KDA", 2)):
        a, b = mine.get(key), other.get(key)
        if a is None or not b or abs(a / b - 1) < STAT_GAP:
            continue
        word = "higher" if a > b else "lower"
        lines.append(
            f"Your {label} is {abs(a / b - 1):.0%} {word} than {other_name} ({a:.{digits}f} vs {b:.{digits}f})."
        )
    return lines


def takeaways(
    mine_zones, other_zones, kind, n, games, mine_stats, other_stats, other_name="the reference", other_n=None
) -> list[str]:
    """Coaching summary, or a single explanation when the sample is too small."""
    if games < MIN_GAMES:
        return [f"Only {games} matching games. Load at least {MIN_GAMES} for takeaways."]
    needed = MIN_SAMPLES[kind]
    if n < needed or (other_n is not None and other_n < needed):
        spatial = ["Too few map samples in this window for location takeaways."]
    else:
        spatial = spatial_takeaways(mine_zones, other_zones, kind, n, other_name, other_n) or [
            f"No clear location difference from {other_name} in this window."
        ]
    return spatial + stat_takeaways(mine_stats, other_stats, other_name)
