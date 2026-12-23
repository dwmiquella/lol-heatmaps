from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / "app.py")


def demo():
    app = AppTest.from_file(APP, default_timeout=30).run()
    assert not app.exception
    next(b for b in app.button if b.label == "Explore demo").click().run()
    assert not app.exception
    return app


def view(app, name):
    next(r for r in app.radio if r.label == "View").set_value(name).run()
    assert not app.exception


def test_demo_filters_champions_and_reset():
    app = demo()
    app.selectbox(key="champ").set_value("Ahri").run()
    view(app, "Champions")
    assert app.dataframe[0].value["Champion"].tolist() == ["Ahri"]
    assert app.dataframe[0].value["Games"].sum() == 4
    next(b for b in app.button if b.label == "Reset filters").click().run()
    assert app.dataframe[0].value["Games"].sum() == 12


def test_comparison_is_independent_of_explore_filters_and_handles_equal_bounds():
    app = demo()
    app.radio(key="result").set_value("Win").run()
    view(app, "Compare")
    assert app.dataframe[0].value.loc["Games", "You"] == 4
    app.select_slider(key="compare_window").set_value((5, 5)).run()
    assert not app.exception
    assert any("end time" in w.value for w in app.warning)


def test_invalid_explore_window_shows_warning():
    app = demo()
    app.slider(key="window").set_value((5, 5)).run()
    assert not app.exception
    assert any("end time" in w.value for w in app.warning)


def test_host_secret_is_not_sent_to_a_widget(monkeypatch):
    monkeypatch.setenv("RIOT_API_KEY", "test-host-secret")
    app = AppTest.from_file(APP).run()
    assert not app.exception
    assert all(w.label != "Riot API key" for w in app.text_input)


def test_every_view_renders_and_matchup_supports_two_players():
    app = demo()
    for name in ("Macro", "Matchup", "Compare", "Champions"):
        view(app, name)
    view(app, "Matchup")
    app.button_group(key="match_mode").set_value("Another player").run()
    assert not app.exception
    assert app.selectbox(key="match_other").value.startswith("Demo rival")
    assert app.dataframe[0].value.columns.tolist() == ["Demo player", "Demo rival"]


def test_deltas_are_hidden_when_only_wins_are_selected():
    app = demo()
    kda = lambda: next(m for m in app.metric if m.label == "KDA").delta  # noqa: E731
    assert "vs ref" in kda()
    app.radio(key="result").set_value("Win").run()
    assert not kda()


def test_settings_are_restored_from_the_address():
    app = AppTest.from_file(APP, default_timeout=30)
    app.query_params["matches"] = "50"
    app.run()
    assert not app.exception
    assert app.slider(key="matches").value == 50


def test_rejected_key_offers_replacement_without_losing_results(monkeypatch):
    from heatmap.riot_client import Riot, RiotKeyError

    def reject(self, rid):
        raise RiotKeyError("expired")

    monkeypatch.setattr(Riot, "puuid", reject)
    monkeypatch.setenv("RIOT_API_KEY", "test-host-secret")
    app = demo()
    next(t for t in app.text_input if t.label == "Riot ID").set_value("Name#TAG")
    next(b for b in app.button if b.label == "Analyze player").click().run()
    assert not app.exception
    assert any("expired" in e.value for e in app.error)
    field = next(t for t in app.text_input if t.label == "Riot API key")
    assert not field.value
    assert any("Demo player" in s.value for s in app.subheader)
