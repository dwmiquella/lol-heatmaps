import json

import pytest

from heatmap import cache, riot_client
from heatmap.analysis import event_rows, objective_presence, presence_table
from heatmap.cache import slim_timeline
from heatmap.config import MAP
from heatmap.riot_client import Riot, RiotKeyError, progress_text, requests_needed

AT = {"x": 9866, "y": 4414}


def test_slim_timeline_extracts_objectives_and_credits_the_right_team():
    monster = {"type": "ELITE_MONSTER_KILL", "position": AT}
    turret = {"type": "BUILDING_KILL", "buildingType": "TOWER_BUILDING", "position": AT}
    events = [
        {**monster, "timestamp": 1, "monsterType": "DRAGON", "killerTeamId": 200},
        {**monster, "timestamp": 2, "monsterType": "HORDE", "killerId": 3},
        {**monster, "timestamp": 3, "monsterType": "SOMETHING_NEW", "killerTeamId": 100},
        {**turret, "timestamp": 4, "teamId": 100},
        {**turret, "timestamp": 5, "teamId": 100, "buildingType": "INHIBITOR_BUILDING"},
    ]
    slim = slim_timeline({"info": {"frames": [{"timestamp": 0, "events": events}]}})
    assert [(t, kind, team) for t, _, _, kind, team in slim["obj"]] == [
        (1, "dragon", 200),
        (2, "grubs", 100),
        (4, "turret", 200),
    ]


def game(**changes):
    base = {"team": 100, "champ": "Ahri", "win": True, "ev": [], "pos": [[0, 0, 0], [60000, 9000, 4400]]}
    return {**base, "obj": [[90000, 9866, 4414, "dragon", 100]], **changes}


def test_presence_uses_last_sample_in_the_minute_before():
    (row,) = objective_presence([game()])
    assert row["near"] and row["ours"] and row["seconds"] == 30
    assert row["distance"] == pytest.approx(866, abs=1)


def test_presence_without_a_recent_sample_is_unknown_not_absent():
    late = game(obj=[[300000, 9866, 4414, "dragon", 200]])
    rows = objective_presence([late])
    assert rows[0]["near"] is None
    table = presence_table(rows)[0]
    assert table["Enemy's"] == 1
    assert table["Near enemy's %"] is None


def test_grub_kills_are_one_fight_and_legacy_games_are_skipped():
    grubs = [[t, 5007, 10471, "grubs", 100] for t in (60000, 65000, 70000)]
    assert len(objective_presence([game(obj=grubs), game(obj=None)])) == 1


def test_event_rows_window_and_flip():
    g = game(team=200, ev=[[300000, 1000, 2000, "k"], [600000, 1, 1, "k"]])
    (row,) = event_rows([g], "k", 5, 10, "lanes")
    assert (row["x"], row["y"], row["minute"]) == (MAP - 2000, MAP - 1000, 5)


def test_legacy_timeline_is_refetched_only_when_objectives_are_wanted(tmp_path, monkeypatch):
    monkeypatch.setattr(cache, "CACHE", tmp_path)
    monkeypatch.setattr(riot_client, "INTERVAL", 1.0)
    for kind, data in (
        ("matches", {"map": 11, "dur": 1800, "queue": 420}),
        ("timelines", {"pos": {}, "ev": []}),
    ):
        (tmp_path / kind).mkdir()
        (tmp_path / kind / "old.json").write_text(json.dumps(data))
    (tmp_path / "matches" / "aram.json").write_text(json.dumps({"map": 12, "dur": 1800, "queue": 450}))
    assert requests_needed(["old", "aram", "new"]) == [0, 0, 2]
    assert requests_needed(["old", "aram", "new"], objectives=True) == [1, 0, 2]
    assert Riot("k", "na1").timeline("old") == {"pos": {}, "ev": []}
    text = progress_text([0, 0, 2], 2)
    assert "2 from cache" in text and "0 downloaded" in text and "about 2 s left" in text


def test_expired_key_raises_a_specific_error(monkeypatch):
    client = Riot("k", "na1")
    monkeypatch.setattr(client.s, "get", lambda *a, **k: type("R", (), {"status_code": 403})())
    with pytest.raises(RiotKeyError):
        client.puuid("Name#TAG")
