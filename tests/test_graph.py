import json
import re
from types import SimpleNamespace

import numpy as np
import pytest

from history_evolution import crawl, finalize, llm, places, prompts
from history_evolution.colours import GREY, colours, kinship
from history_evolution.config import INHERIT, INHERIT_MOST, lived_during, window, world_population


def event(title, t0, impact=0.0, start=None, part_of="", status="in"):
    return {
        "title": title,
        "label": title,
        "status": status,
        "t0": t0,
        "start": start or str(int(t0)),
        "end": "",
        "description": "",
        "region": "",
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
    assert crawl.to_year("1970s") == 1970
    assert 1979 < crawl.to_year("1970s", end=True) < 1980
    assert crawl.to_year("16th century") == 1501
    assert crawl.to_year("1400 BCE") == -1400


def test_world_population_is_interpolated_and_bounded():
    assert world_population(1905) == pytest.approx(1.7e9, rel=0.01)
    with pytest.raises(ValueError):
        world_population(-20000)


def test_an_event_counts_people_over_the_years_it_lasts():
    def years(kind, t0, end, t1):
        return window({"kind": kind, "t0": t0, "end": end, "t1": t1})

    assert years("war", 1914.0, "1918", 1918.9) == (1914.0, 1918.9)
    assert years("war", 2014.0, "", 2014.0) == (2014.0, 2026)  # still going on
    assert years("invention or discovery", 1440.0, "1440", 1440.9) == (1440.0, 1540.0)
    assert years("invention or discovery", 1969.0, "1969", 1969.9) == (1969.0, 2026)
    assert years("law or reform", 1920.0, "1933", 1933.9) == (1920.0, 1933.9)  # repealed
    assert years("religion or idea", 30.0, "", 30.0) == (30.0, 130.0)
    assert years("treaty or new state", 1947.6, "1947", 1947.7) == (1947.6, 1947.7)
    assert years("economic change", 1526.0, "1867", 1867.9) == (1526.0, 1867.9)


def test_everyone_who_lived_during_an_event_includes_those_born_meanwhile():
    assert lived_during(1900, 1900) == world_population(1900)
    assert lived_during(1900, 1901) == pytest.approx(1.04 * world_population(1900), rel=0.01)
    assert lived_during(1526, 1867) > 5 * world_population(1867)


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
    for e in g.events.values():
        e["kind"] = "war"

    def ask(prompt, schema):
        if schema is prompts.TWINS_SCHEMA:  # whichever comes first, the civil war is the one to keep
            return {"items": [{"n": 1, "verdict": re.search(r"([AB]): civil war", prompt)[1]}]}
        n = {m[2]: int(m[1]) for m in re.finditer(r"^(\d+)\. (.+?) \(", prompt, re.M)}
        both = "revolution" in n and "civil war" in n
        rows = [{"n": n["revolution"], "verdict": "same", "of": n["civil war"]}] if both else []
        return {"items": rows + [{"n": n["battle"], "verdict": "subject", "of": 0}]}

    monkeypatch.setattr(crawl, "ask", ask)
    g.events["battle"]["settled"] = True  # decided in an earlier round, so it stays
    g.tidy(list(g.events))
    assert g.events["revolution"]["status"] == "same"
    assert g.events["battle"]["status"] == "in"
    assert "revolution" not in g.importance()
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
    for e in g.events.values():
        e["intensity"] = 30
    own = {t: e["impact"] for t, e in g.events.items()}
    kept = finalize.ranking(g, set(own), own, target=0)
    assert set(kept) == {"war", "great front", "genocide", "flood"}
    # Pearl Harbor is one battle, but what it led to earns it a place.
    kept = finalize.ranking(g, set(own), own | {"small front": 9.0}, target=5)
    assert "small front" in kept


def test_three_ways_to_get_on_the_page(graph):
    names = ["huge", "book", "small genocide"] + [f"dull {i}" for i in range(9)]
    g = graph([event(t, 1900.0, 0.2) for t in names])
    for t, e in g.events.items():
        e |= {"kind": "law or reform", "intensity": 90 if "genocide" in t else 5}
    g.events["huge"]["impact"], g.events["book"]["impact"] = 9.0, 0.001
    g.events["small genocide"]["impact"] = 0.1
    value = {t: e["impact"] for t, e in g.events.items()} | {"book": 3.0}
    g.events["huge"]["intensity"] = 0.5
    assert set(finalize.ranking(g, set(value), value, target=3)[:3]) == {"huge", "book", "small genocide"}


def test_weight_is_how_much_less_likely_it_was_without_the_cause(graph, monkeypatch):
    g = graph([event("war", 1914.6), event("speech", 1918.0), event("treaty", 1919.5)])
    links = [link("war", "treaty"), link("speech", "treaty")]
    runs = {0: (2, 97), 1: (3, 99), 2: (40, 80)}  # speech is listed first, then war

    def ask(prompt, schema, run=0):
        war, speech = runs[run]
        return {"items": [{"n": 1, "anyway": speech}, {"n": 2, "anyway": war}]}

    monkeypatch.setattr(finalize, "ask", ask)
    # The median counts, and a cause that hardly changed the odds is dropped.
    assert [(x["parent"], x["weight"]) for x in finalize.weigh(g, links, runs=3)] == [("war", 0.97)]


def test_a_weighted_link_passes_importance_on_with_its_square(graph):
    g = graph([event("war", 1914.6, 10), event("shot", 1914.5), event("plan", 1914.4)])
    links = [link("shot", "war") | {"weight": 0.5}, link("plan", "war") | {"weight": 1.0}]
    value = g.importance(links)
    assert value["plan"] == pytest.approx(10 * INHERIT_MOST)
    assert value["shot"] == pytest.approx(10 * INHERIT_MOST / 4)


def test_consequences_add_up_in_proportion_to_what_they_owe():
    order = ("shot", "war", "flu", "flood")
    pairs = [("shot", "war", 0.8), ("war", "flu", 0.5)]
    total = finalize.with_consequences(order, pairs, [0.0, 10.0, 6.0, 1.0])
    assert total == pytest.approx([0.8 * 10 + 0.4 * 6, 10 + 0.5 * 6, 6, 1])


def test_a_book_earns_its_place_through_what_it_inspired(graph):
    g = graph([event("book", 1762.0, 0.001), event("revolution", 1789.5, 4.0), event("fair", 1790.0, 0.1)])
    got = finalize.standing(g, [link("book", "revolution") | {"weight": 0.5}])
    assert got["book"] == pytest.approx(0.001 + INHERIT_MOST * 2)
    assert got["book"] > got["fair"] == pytest.approx(0.1)


def test_small_ideas_are_explored_when_they_touch_something_big(graph):
    g = graph(
        [event("book", 1762.0, 0.001), event("pamphlet", 1763.0, 0.001), event("riot", 1764.0, 0.001),
         event("revolution", 1789.5, 4.0)],
        [link("book", "revolution", "minor"), link("riot", "revolution", "minor")],
    )  # fmt: skip
    for t, e in g.events.items():
        e["kind"] = "book or text" if t in ("book", "pamphlet") else "revolution or uprising"
    assert sorted(g.worth_asking()) == ["book", "revolution"]
    g.events["pamphlet"]["seed"] = True
    assert "pamphlet" in g.worth_asking()


def test_an_event_is_shown_its_neighbours_and_the_big_events_of_its_past(graph, monkeypatch):
    monkeypatch.setattr(finalize, "NEARBY", 12)
    many = [event(f"e{i}", 1000.0 + i, 0.03) | {"region": "Europe"} for i in range(200)]
    many[5]["impact"] = 20
    g = graph(many)
    value = g.importance()
    listed = finalize.around(g, "e150", value, finalize.by_date(g, set(value)))
    assert "e150" not in listed
    assert {"e149", "e148", "e151", "e5"} <= set(listed)
    assert len(listed) <= 14


def test_kinship_multiplies_along_chains_and_reaches_siblings():
    weights = np.zeros((4, 4))
    weights[0, 1], weights[1, 2], weights[0, 3] = 0.8, 0.5, 0.6
    kin = kinship(weights)
    assert kin[0, 2] == pytest.approx(0.4)
    assert kin[1, 3] == pytest.approx(0.48)


def test_colours_bring_families_together_and_leave_loners_grey():
    links = [("a", "a1", 0.9), ("a", "a2", 0.9), ("b", "b1", 0.9), ("b", "b2", 0.9)]
    got = colours(["a", "a1", "a2", "b", "b1", "b2", "alone"], links)
    assert got["alone"] == GREY

    def spot(t):
        light, chroma, hue = map(float, got[t][6:-1].split())
        return np.array([light, *(chroma * np.array([np.cos(h := np.radians(hue)), np.sin(h)]))])

    def gap(s, t):
        return np.linalg.norm(spot(s) - spot(t))

    assert max(gap("a", "a1"), gap("b", "b2")) < min(gap("a", "b"), gap("a1", "b1")) / 2


def test_descent_follows_the_strongest_cause_without_circles(graph):
    g = graph([event("x", 1930.0), event("y", 1930.0), event("old", 1920.0)])
    parents = {
        "x": [{"id": "y", "weight": 0.9}],
        "y": [{"id": "x", "weight": 0.8}, {"id": "old", "weight": 0.3}],
    }
    assert finalize.descent(g, parents) == {"x": "y", "y": "old"}


def test_scoring_sees_the_figures_found_online(graph, monkeypatch):
    g = graph([event("flood", 1900.0, 1.0), event("quake", 1900.0, 1.0)])
    for e in g.events.values():
        e |= {"region": "Europe", "kind": "natural disaster", "end": "1900", "t1": 1900.0}
    asked = []

    def ask(prompt, schema, web=False, **k):
        asked.append(prompt)
        if web:
            return {"facts": "Two million homeless, says a census.", "url": "https://x.org"}
        return {"items": [{"n": 1, "people": 9e9, "intensity": 50}]}

    monkeypatch.setattr(crawl, "ask", ask)
    g.look_up(["flood"])
    assert g.events["flood"]["source"]["url"] == "https://x.org"
    g.score(["flood"], runs=1)
    assert "Found online: Two million homeless" in asked[-1]
    assert g.events["flood"]["people"] == round(world_population(1900))  # never more than everyone
    g.score(["quake"], runs=1)
    assert "ound online" not in asked[-1]


def test_studying_causes_adds_the_missed_ones_and_informs_the_weighing(graph, monkeypatch):
    g = graph([event("crisis", 1911.5), event("war", 1914.6)])
    for e in g.events.values():
        e["region"] = "Europe"
    missed = {"name": "crisis", "year": 1911, "strength": "mid", "why": "It hardened the blocs."}
    asked = []

    def ask(prompt, schema, web=False, **k):
        asked.append(prompt)
        if web:
            return {"notes": "Clark blames the alliances.", "missing": [missed], "url": "x"}
        return {"items": [{"n": 1, "anyway": 40}]}

    monkeypatch.setattr(crawl, "ask", ask)
    monkeypatch.setattr(finalize, "ask", ask)
    monkeypatch.setattr(g, "to_articles", lambda wanted: {name: name for name in wanted})
    g.study_causes(["war"], {})
    assert [(k["parent"], k["child"]) for k in g.links] == [("crisis", "war")]
    assert finalize.weigh(g, g.links)[0]["weight"] == 0.6
    assert "Clark blames the alliances." in asked[-1]


def test_unknown_countries_are_left_out_and_lost_events_are_asked_again(monkeypatch):
    def ask(prompt, schema):
        if "flood" in prompt and "quake" in prompt:
            return {"items": [{"n": 1, "main": ["IN", "ZZ"], "also": ["IN", "BD"]}]}
        return {"items": [{"n": 1, "main": ["JP"], "also": []}]}

    monkeypatch.setattr(places, "ask", ask)
    events = [event("flood", 1900.0) | {"region": ""}, event("quake", 1923.0) | {"region": ""}]
    assert places.touched_countries(events) == {
        "flood": {"main": ["IN"], "also": ["BD"]},
        "quake": {"main": ["JP"], "also": []},
    }


def test_what_set_a_war_off_is_its_cause_and_not_a_part_of_it(graph):
    g = graph(
        [event("war", 2001.67), event("attack", 2001.69, part_of="war"), event("battle", 2003.0, part_of="war")],
        [link("attack", "war"), link("battle", "war")],
    )
    assert g.whole_of("attack") is None
    assert g.whole_of("battle") == "war"
    assert ("attack", "war") in finalize.merge_links(g)


def test_consequences_are_compared_among_events_of_the_same_time(graph):
    g = graph([event(f"old {i}", -1000.0 + i, 0.1) for i in range(60)] + [event(f"new {i}", 1950.0 + i, 0.1) for i in range(60)])
    for e in g.events.values():
        e |= {"kind": "law or reform", "intensity": 5}
    value = {t: 100.0 if "old" in t else 0.2 for t in g.events} | {"new 30": 2.0}
    assert "new 30" in finalize.ranking(g, set(value), value, target=60)[:20]


def test_questions_that_look_for_events_never_name_one():
    """An example in the question comes back as an answer, so the graph would only find what we put in."""
    asked = [llm.SYSTEM, prompts.FILTER, prompts.REGION, prompts.TOPIC, prompts.IDEAS, prompts.CHANGES]
    asked += [prompts.DESCRIBE, prompts.EXPAND, prompts.WORKS]
    named = "bowling|community life|capitalis|liberalis|feudal|serfdom|urbani|birth rates|trump|populis|mein kampf"
    for question in asked:
        assert not re.search(named, question, re.I), question[:80]
    # Nor do the questions that size or sort them give away the size of a real one.
    assert not re.search(named + "|world war|black death|influenza|holocaust|qin|titanic", prompts.SCORE, re.I)


def test_a_run_waits_for_an_account_instead_of_leaving_holes(monkeypatch, tmp_path):
    said = [{"is_error": True, "result": "You've hit your weekly limit"}, {"structured_output": {"ok": 1}}]
    monkeypatch.setattr(llm, "CACHE", tmp_path)
    monkeypatch.setattr(llm, "WAIT", True)
    monkeypatch.setattr(llm, "_checked", {"at": 0.0})
    monkeypatch.setattr(llm, "_binary", lambda: "claude")
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    use = [0.5, None, 0.99, 0.02]  # then: logged out, still full, another account
    monkeypatch.setattr(llm, "used_so_far", lambda: use.pop(0))
    reply = lambda *a, **k: type("Done", (), {"stdout": json.dumps(said.pop(0))})
    monkeypatch.setattr(llm.subprocess, "run", reply)
    assert llm.ask("question", {}) == {"ok": 1}
    assert not use


def test_a_change_specialists_dispute_stays_out(graph, monkeypatch):
    g = graph([event("shift", 1950.0, 1), event("thesis", 1960.0, 1)])
    verdicts = [{"n": 1, "verdict": "mostly", "why": "surveys"}, {"n": 2, "verdict": "disputed", "why": "no trend"}]
    online = {"verdict": "disputed", "why": "no trend", "url": ""}
    monkeypatch.setattr(crawl, "ask", lambda prompt, schema, web=False: online if web else {"items": verdicts})
    g.check_agreed(["shift", "thesis"])
    assert [g.events[t]["status"] for t in ("shift", "thesis")] == ["in", "disputed"]
    assert "thesis" not in g.importance()


def test_the_limit_is_read_only_from_what_the_account_says(monkeypatch):
    def reads(*events):
        out = "\n".join(e if isinstance(e, str) else json.dumps(e) for e in events)
        monkeypatch.setattr(llm.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=out))
        return llm.used_so_far()

    def limit(week, hours, paid=False):
        windows = {"seven_day": {"utilization": week}, "five_hour": {"utilization": hours}}
        info = {"isUsingOverage": paid, "unifiedWindows": windows}
        return {"type": "rate_limit_event", "rate_limit_info": info}

    done = {"type": "result", "is_error": False}
    odd = {"type": "assistant", "message": {"rate_limit_info": None}}
    assert reads(limit(0.19, 0.11), done) == 0.19
    assert reads(odd, "not json", limit(0.1, 0.3), done) == 0.3
    assert reads(limit(0.1, 0.1, paid=True), done) == 1.0
    # Nothing said about the limit, or no answer: it cannot tell that there is room.
    assert reads(odd, done) is None
    assert reads(limit(0.1, 0.1), {"type": "result", "is_error": True}) is None


def test_a_broad_idea_leaves_out_the_people_its_consequences_count(graph, monkeypatch):
    turn = event("turn", 1980.0, 4.0) | {"kind": "religion or idea", "people": 4_000_000_000, "intensity": 8}
    serfs = event("serfs", 1980.0, 1.0) | {"kind": "social or economic system", "people": 9_000_000, "intensity": 20}
    war = event("war", 1985.0, 5.0) | {"kind": "war"}
    g = graph([turn, serfs, war, event("sale", 1990.0, 1.0) | {"kind": "law or reform"}])
    assert finalize.broad(g, set(g.events)) == {"turn", "serfs"}
    asked = []

    def ask(prompt, schema):
        asked.append(prompt)
        return {"items": [{"n": 1, "people": 9_000_000, "intensity": 90}, {"n": 2, "people": 1e8, "intensity": 6}]}

    monkeypatch.setattr(crawl, "ask", ask)
    finalize.trim_broad(g, set(g.events), [{"parent": "turn", "child": "sale", "weight": 0.8}])
    assert "It led to: sale" in asked[0]
    assert g.events["turn"]["people"] == 100_000_000 and g.events["turn"]["impact"] < 0.2
    # It only ever takes away, and leaves the other kinds alone.
    assert g.events["serfs"]["impact"] <= 1.0 and g.events["war"]["impact"] == 5.0


def test_one_change_under_two_names_becomes_one(graph, monkeypatch):
    links = [{"parent": "wave", "child": "sale", "strength": "mid", "why": "", "said_by": "child"}]
    g = graph([event("turn", 1979.0, 4), event("wave", 1978.0, 5), event("sale", 1990.0, 1)], links)

    def ask(prompt, schema):
        if schema is prompts.TIDY_SCHEMA:  # in order of time: wave, turn
            return {"items": [{"n": 1, "verdict": "same", "of": 2}]}
        return {"items": [{"n": 1, "verdict": "B"}]}

    monkeypatch.setattr(crawl, "ask", ask)
    g.merge_broad(["turn", "wave"])
    assert g.events["wave"]["status"] == "same" and g.links[0]["parent"] == "turn"


def test_a_new_build_changes_the_addresses_of_the_scripts(tmp_path):
    (tmp_path / "details").mkdir()
    (tmp_path / "details/0.js").write_text("one")
    (tmp_path / "data.js").write_text("a")
    (tmp_path / "app.js").write_text("b")
    (tmp_path / "find.js").write_text("c")
    page = tmp_path / "index.html"
    page.write_text('<script src="vendor/d3.min.js"></script><script src="data.js"></script><script src="find.js"></script><script src="app.js"></script>')
    finalize.stamp(tmp_path)
    first = page.read_text()
    assert re.search(r'src="data\.js\?v=(\w{10})".*src="app\.js\?v=\1"', first) and 'src="vendor/d3.min.js"' in first
    finalize.stamp(tmp_path)
    assert page.read_text() == first
    (tmp_path / "details/0.js").write_text("two")
    finalize.stamp(tmp_path)
    assert page.read_text() != first and page.read_text().count("?v=") == 3


def test_ideas_of_every_side_are_looked_up_by_one_rule(graph, monkeypatch):
    kinds = {"left": "religion or idea", "right": "social or economic system", "plague": "epidemic", "law": "law or reform"}
    g = graph([event(t, 1900.0, 1.0) | {"kind": k} for t, k in kinds.items()])
    asked = {}

    def ask(prompt, schema, web=False):
        asked[next(t for t in kinds if f"\n\n{t} (" in prompt)] = prompt
        return {"facts": "", "url": ""}

    monkeypatch.setattr(crawl, "ask", ask)
    g.look_up(list(kinds))
    # The dead of a regime or a war are not laid at the door of an idea, whichever it is.
    assert [t for t in kinds if prompts.FOLLOWED in asked[t]] == ["left", "right"]
    assert not re.search("communis|capitalis|marx|liberal", prompts.FOLLOWED, re.I)


def test_a_merged_event_is_found_under_its_other_names(graph):
    g = graph([event(t, 1900.0) for t in ("war", "civil war", "its last phase", "gone", "elsewhere")])
    g.names.same = {"its last phase": "civil war", "civil war": "war", "gone": "elsewhere"}
    assert finalize.other_names(g, {"war"}) == {"war": ["civil war", "its last phase"]}
