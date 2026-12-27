import pytest

from history_evolution import crawl, finalize
from history_evolution.config import INHERIT, world_population


def event(title, t0, impact=0.0, start=None, part_of="", status="in"):
    return {
        "title": title,
        "label": title,
        "status": status,
        "t0": t0,
        "start": start or str(int(t0)),
        "end": "",
        "description": "",
        "impact": impact,
        "part_of": part_of,
    }


def link(parent, child, strength="major", said_by="child", why="because"):
    return locals()


@pytest.fixture
def graph(tmp_path, monkeypatch):
    monkeypatch.setattr(crawl, "STATE", tmp_path / "state.json")
    g = crawl.Graph()
    g.names.known = {}

    def fill(events, links=()):
        g.events = {e["title"]: e for e in events}
        g.links = list(links)
        g.names.known = {t: {"title": t, "about": ""} for t in g.events}
        return g

    return fill


def test_dates():
    assert crawl.to_year("1914") == 1914
    assert crawl.to_year("1914-07-28") == pytest.approx(1914.57, abs=0.01)
    assert 1918 < crawl.to_year("1918", end=True) < 1919
    assert crawl.to_year("") is None
    assert crawl.to_year("unknown") is None
    assert crawl.to_year("-0044-03") == -44


def test_world_population_is_interpolated_and_bounded():
    assert world_population(1905) == pytest.approx(1.7e9)
    with pytest.raises(ValueError):
        world_population(1500)


def test_trigger_inherits_importance_and_it_fades(graph):
    g = graph(
        [event("war", 1914.6, 10), event("shot", 1914.5, 0.0), event("plot", 1914.1, 0.0)],
        [link("shot", "war"), link("plot", "shot")],
    )
    value = g.importance()
    assert value["shot"] == pytest.approx(10 * INHERIT["major"])
    assert value["plot"] == pytest.approx(10 * INHERIT["major"] ** 2)


def test_a_part_inherits_nothing_from_its_whole(graph):
    g = graph(
        [event("war", 1914.6, 10), event("battle", 1914.7, 0.1, part_of="war")],
        [link("battle", "war")],
    )
    assert g.importance()["battle"] == pytest.approx(0.1)
    assert finalize.merge_links(g) == {}


def test_links_must_follow_time_but_same_year_is_allowed(graph):
    g = graph(
        [
            event("a", 1914.0, start="1914"),
            event("b", 1914.5, start="1914-07-01"),
            event("c", 1920.0),
        ],
        [link("b", "a"), link("c", "a"), link("a", "c")],
    )
    assert set(finalize.merge_links(g)) == {("b", "a"), ("a", "c")}


def test_precise_dates_order_events_within_a_year(graph):
    g = graph(
        [event("shot", 1914.48, start="1914-06-28"), event("war", 1914.57, start="1914-07-28")],
        [link("war", "shot"), link("shot", "war")],
    )
    assert set(finalize.merge_links(g)) == {("shot", "war")}


def test_contradictory_links_keep_one_direction(graph):
    g = graph(
        [event("a", 1930.0), event("b", 1930.0)],
        [link("a", "b"), link("b", "a"), link("a", "b", said_by="parent")],
    )
    merged = finalize.merge_links(g)
    assert set(merged) == {("a", "b")}
    assert merged["a", "b"]["said_by"] == {"child", "parent"}


def test_merging_duplicates_moves_their_links_and_parts(graph, monkeypatch):
    g = graph(
        [
            event("cause", 1920.0, 1),
            event("civil war", 1927.0, 5),
            event("revolution", 1927.0, 5),
            event("battle", 1930.0, 0.01, part_of="revolution"),
        ],
        [link("cause", "revolution"), link("cause", "civil war"), link("civil war", "revolution")],
    )
    # Shown in order of date: cause, civil war, revolution.
    answer = {"items": [{"keep": 2, "drop": 3}]}
    monkeypatch.setattr(finalize, "ask", lambda *a, **k: answer)
    assert finalize.merge_same(g) == {"revolution": "civil war"}
    assert "revolution" not in g.events
    assert {(x["parent"], x["child"]) for x in g.links} == {("cause", "civil war")}
    assert g.whole_of("battle") == "civil war"


def test_a_campaign_needs_more_weight_than_an_event_of_its_own(graph):
    g = graph(
        [
            event("war", 1939.7, 18) | {"kind": "war"},
            event("small front", 1940.0, 0.3, part_of="war") | {"kind": "war"},
            event("great front", 1941.5, 4, part_of="war") | {"kind": "war"},
            event("genocide", 1941.5, 0.3, part_of="war") | {"kind": "genocide or repression"},
            event("flood", 1931.0, 0.3) | {"kind": "natural disaster"},
        ]
    )
    value = g.importance()
    kept = {t for t in value if finalize.deserves_bubble(g, t, value)}
    assert kept == {"war", "great front", "genocide", "flood"}
