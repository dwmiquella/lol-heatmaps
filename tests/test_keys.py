import os

import pytest

from heatmap import keys

KEY = "RGAPI-00000000-0000-0000-0000-000000000000"


def test_save_key_keeps_other_settings_and_is_private(tmp_path, monkeypatch):
    monkeypatch.setenv("RIOT_API_KEY", "")
    path = tmp_path / ".env"
    path.write_text("LOLHEAT_CACHE=elsewhere\nRIOT_API_KEY=old\n")
    keys.save_key(f" {KEY} ", path)
    assert keys.saved_key(path) == KEY == os.environ["RIOT_API_KEY"]
    assert "LOLHEAT_CACHE=elsewhere" in path.read_text()
    if os.name == "posix":
        assert path.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize("bad", ["", "hello", KEY + "\nLOLHEAT_CACHE=/tmp"])
def test_malformed_keys_never_touch_the_file(tmp_path, bad):
    with pytest.raises(ValueError):
        keys.save_key(bad, tmp_path / ".env")
    assert not (tmp_path / ".env").exists()


@pytest.mark.parametrize(
    "ip,headers,expected",
    [
        (None, {"Host": "localhost:8501"}, True),
        (None, {"Host": "[::1]:8501"}, True),
        (None, {"Host": "example.com"}, False),
        (None, {}, False),
        ("203.0.113.5", {"Host": "localhost:8501"}, False),
        (None, {"Host": "localhost", "X-Forwarded-For": "203.0.113.5"}, False),
    ],
)
def test_only_direct_localhost_visits_may_save(ip, headers, expected):
    assert keys.is_local(ip, headers) is expected
