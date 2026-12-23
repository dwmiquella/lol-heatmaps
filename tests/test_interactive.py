import numpy as np

from heatmap import interactive, plots
from heatmap.analysis import event_rows, objective_presence, points
from heatmap.demo import demo_games


def grids():
    games = demo_games()
    raw = plots.histogram(points(games, "pos", mirror="lanes"), 60)
    return games, raw, plots.smooth(raw, 2)


def test_density_hover_names_zone_and_share():
    _, raw, data = grids()
    heat = interactive.density_map(data, raw, "pos", "Title").data[0]
    assert heat.z.shape == heat.customdata.shape == (60, 60)
    assert "Own base" in heat.customdata[0, 0]
    # Plotly rows are y, so bottom-right (low y, high x) must be bot lane.
    assert "Bot lane" in heat.customdata[4, 45]


def test_difference_is_symmetric_and_reports_zone_delta():
    _, raw, data = grids()
    heat = interactive.difference_map(data, data[::-1], raw, raw[::-1]).data[0]
    assert heat.zmin == -heat.zmax
    assert "Zone delta" in heat.customdata[0, 0]


def test_empty_maps_explain_themselves():
    zero = np.zeros((60, 60))
    assert "No kills" in interactive.density_map(zero, zero, "k", "T").layout.annotations[0].text
    assert not interactive.difference_map(zero, zero, zero, zero).data


def test_overlays_and_markers():
    games, raw, data = grids()
    fig = interactive.density_map(data, raw, "pos", "T")
    interactive.add_landmarks(fig, interactive.LANDMARKS)
    interactive.add_events(fig, "k", event_rows(games, "k", mirror="lanes"))
    text = " ".join(a.text for a in fig.layout.annotations)
    assert "Dragon pit" in text and "Top lane" in text
    assert fig.data[-1].name.startswith("Kills (") and "Ahri" in " ".join(fig.data[-1].text)


def test_merged_landmarks_do_not_claim_a_side():
    fig = interactive.add_landmarks(interactive.base_map("T"), interactive.LANDMARKS, merge_sides=True)
    text = " ".join(a.text for a in fig.layout.annotations)
    assert not any(word in text for word in ("Dragon", "Baron", "Top", "Bot"))


def test_presence_map_splits_by_team():
    fig = interactive.presence_map(objective_presence(demo_games()), "T")
    assert len(fig.data) == 2
