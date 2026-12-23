import numpy as np
import pytest

from heatmap import benchmark, zones
from heatmap.analysis import points
from heatmap.demo import demo_games
from heatmap.insights import spatial_takeaways, stat_takeaways, takeaways
from heatmap.report import build_report


def test_landmarks_land_in_their_own_zones():
    spots = {
        "Dragon pit": zones.DRAGON,
        "Baron pit": zones.BARON,
        "Top lane": (1250, 9000),
        "Blue base": (900, 900),
    }
    assert zones.classify(np.array(list(spots.values()))).tolist() == list(spots)


def test_lane_flip_keeps_top_on_top_but_rotation_does_not():
    red_top_laner = {"team": 200, "pos": [[0, 1250, 9000]]}
    assert zones.classify(points([red_top_laner], "pos", mirror="lanes")) == ["Top lane"]
    assert zones.classify(points([red_top_laner], "pos", mirror=True)) == ["Bot lane"]


def test_merged_zones_are_unchanged_by_rotation():
    # A few boundary cells may differ because the river outline is not perfectly symmetric.
    grid = zones.zone_grid(60, merge_sides=True)
    swap = {"Blue base": "Red base", "Red base": "Blue base"}
    swap |= {"Blue jungle": "Red jungle", "Red jungle": "Blue jungle"}
    rotated = np.vectorize(lambda z: swap.get(z, z))(grid[::-1, ::-1])
    assert (rotated == grid).mean() > 0.97


def test_zone_shares_sum_to_one_and_handle_empty():
    assert sum(zones.zone_shares(np.ones((40, 40))).values()) == pytest.approx(1)
    assert zones.zone_shares(np.zeros((40, 40))) == {}


def test_takeaways_state_direction_and_ignore_noise():
    lines = spatial_takeaways(
        {"River": 0.31, "Mid lane": 0.5}, {"River": 0.13, "Mid lane": 0.49}, "pos", 1000
    )
    assert lines == ["You spend 18 points more of your time in **River** than the reference (31% vs 13%)."]
    assert spatial_takeaways({"River": 0.31}, {"River": 0.13}, "pos", 10) == []


def test_small_samples_do_not_produce_takeaways():
    (line,) = takeaways({"River": 1.0}, {"River": 0.1}, "pos", 500, 3, {}, {})
    assert "Only 3 matching games" in line


def test_stat_takeaways():
    assert stat_takeaways({"CS/min": 6.0}, {"CS/min": 8.0}) == [
        "Your CS/min is 25% lower than the reference (6.0 vs 8.0)."
    ]
    assert stat_takeaways({"CS/min": 7.9}, {"CS/min": 8.0}) == []


def test_matched_reference_weights_by_the_players_own_mix(monkeypatch):
    entries = {"Ahri": {"n": 10, "cs": 1000}, "Lux": {"n": 2, "cs": 100}}
    monkeypatch.setattr(benchmark, "bench_meta", lambda: {"queue": 420})
    monkeypatch.setattr(
        benchmark, "bench_entry", lambda c, r: {"stats": entries[c]} if c in entries else None
    )
    games = [
        {"champ": c, "role": "X", "queue": q}
        for c, q in [("Ahri", 420), ("Lux", 420), ("Jinx", 420), ("Lux", 440)]
    ]
    matched, totals = benchmark.matched_reference(games)
    assert matched == games[:2]
    assert totals == {"n": 2, "cs": 150}


def test_report_is_self_contained_and_escapes_names():
    html = build_report(
        "<script>x", "sub", b"png", ["**River** <b>"], ["Stat", "You"], [["KDA", 2.5]], ["note"]
    )
    assert "<script" not in html and "http" not in html
    assert "<strong>River</strong> &lt;b&gt;" in html
    assert "data:image/png;base64,cG5n" in html and "2.50" in html


def test_demo_red_side_keeps_lanes():
    adc = next(g for g in demo_games() if g["role"] == "BOTTOM" and g["team"] == 200)
    xy = points([adc], "pos", mirror="lanes")
    assert xy[:, 0].mean() > xy[:, 1].mean()
