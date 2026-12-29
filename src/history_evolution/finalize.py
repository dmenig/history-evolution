"""From the raw crawl to the published graph: check links, keep the biggest events, place them."""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path
from statistics import median

import numpy as np

from . import llm, prompts
from .borders import affected_states, write_borders
from .colours import colours, owed
from .config import (
    CAMPAIGN_CUTOFF,
    CAMPAIGN_RANK,
    CLASS_OF,
    CRAWL_CUTOFF,
    FIRST_YEAR,
    INHERIT_MOST,
    LAST_YEAR,
    LOOKED_UP,
    MIN_WEIGHT,
    REGIONS,
    TARGET_EVENTS,
)
from .crawl import BROAD, Graph, _by_number, _chunks, precision
from .llm import ask, ask_all
from .places import REGION_OF, touched_countries

OUT = Path("docs/data.js")
DETAILS = Path("docs/details")
PER_FILE = 60  # events in each file of details
VALUE = {"minor": 1, "mid": 2, "major": 3}
NAME = {v: k for k, v in VALUE.items()}
WEIGHT_RUNS = 1  # like SCORE_RUNS
# The weight a link probably has, going by its strength, until it is weighed.
ROUGH = {"minor": 0.1, "mid": 0.3, "major": 0.65}
ERA = 0.05  # the events of the same time: this share of them all, on each side
SPARE = 1.35  # candidates per event on the page
NEARBY = 120
BROAD_CUTOFF = 0.1  # percent of humanity: a broad event above this is compared with what it led to


def connect(g: Graph, jobs: list[tuple[str, tuple[str, ...]]]) -> None:
    """Show an event a list of others, and let it pick its causes and consequences there.

    The crawl asks from memory, so an event can forget a cause that is already on the page.
    """

    def pick(job: tuple[str, tuple[str, ...]]) -> dict:
        title, titles = job
        e = g.events[title]
        listing = "\n".join(f"{i}. {t} ({g.events[t]['start']})" for i, t in enumerate(titles, 1))
        dates = f"{e['start']} to {e['end'] or 'later'}"
        prompt = prompts.CONNECT.format(
            listing=listing, title=title, dates=dates, description=e["description"]
        )
        return ask(prompt, prompts.CONNECT_SCHEMA)

    for (title, titles), answer in ask_all(jobs, pick, "connect"):
        for side in ("parents", "children"):
            for r in answer[side]:
                if not 1 <= r["n"] <= len(titles) or titles[r["n"] - 1] == title:
                    continue
                other = titles[r["n"] - 1]
                parent, child = (other, title) if side == "parents" else (title, other)
                said_by = "child" if side == "parents" else "parent"
                g.links.append(
                    {"parent": parent, "child": child, "strength": r["strength"], "why": r["why"],
                     "said_by": said_by}
                )  # fmt: skip


def by_date(g: Graph, titles: set[str]) -> tuple[str, ...]:
    return tuple(sorted(titles, key=lambda t: (g.events[t]["t0"], t)))


def around(g: Graph, title: str, value: dict[str, float], order: tuple[str, ...]) -> tuple[str, ...]:
    """The events most likely to be a cause or a consequence: those close in time, and the big ones.

    A list of everything would be thousands long, and the model would no longer read it.
    """
    e, here = g.events[title], order.index(title)

    def likely(i: int) -> float:
        other = g.events[order[i]]
        near = other["region"] == e["region"] or "Worldwide" in (other["region"], e["region"])
        far = abs(here - i) if i < here else 2 * (i - here)  # more room for causes
        return (value[order[i]] + 0.02) ** 0.5 * (2 if near else 1) / (far + 25)

    # The most likely ones overall, but always the biggest of the region's past.
    picked = sorted((i for i in range(len(order)) if i != here), key=likely, reverse=True)[:NEARBY]
    past = [i for i in range(here) if g.events[order[i]]["region"] in (e["region"], "Worldwide")]
    picked += sorted(past, key=lambda i: -value[order[i]])[:NEARBY // 6]
    return tuple(order[i] for i in sorted(set(picked)))


def ranking(g: Graph, titles: set[str], value: dict[str, float], target: int) -> list[str]:
    """Who gets on the page first. `value` counts consequences too, see `standing`.

    There are three ways in, and an event's best place in them counts: how large a share of humanity
    it affected, how much it led to, and how hard it struck. With the first alone a book or an
    assassination never gets in, and without the third the genocide of a small people is missing.

    What it led to is compared with other events of its time: the wheel has had five thousand years
    to lead to things, the September 11 attacks twenty-five.
    """
    own = {t: g.events[t]["impact"] for t in titles}
    led = {t: value[t] - own[t] for t in titles}
    hard = {t: own[t] * g.events[t]["intensity"] for t in titles}

    def places(by: dict[str, float], among: set[str]) -> dict[str, int]:
        return {t: i for i, t in enumerate(sorted(among, key=lambda t: (-by[t], t)))}

    order = by_date(g, titles)
    amount, side = np.array([led[t] for t in order]), max(1, round(len(order) * ERA))
    consequential: dict[str, float] = {}
    for i, t in enumerate(order):
        first = max(0, min(i - side, len(order) - 2 * side - 1))
        peers = amount[first : first + 2 * side + 1]
        # Ties count against it, or an event that led to nothing would come first among others like it.
        consequential[t] = ((peers >= amount[i]).sum() - 1) / len(peers) * len(order)
    among = {
        t for t in titles
        if g.events[t]["kind"] != "war" or g.whole_of(t) not in value
        or own[t] >= CAMPAIGN_CUTOFF or consequential[t] < target / CAMPAIGN_RANK
    }  # fmt: skip
    lists = [places(own, among), consequential, places(hard, among)]
    return sorted(among, key=lambda t: (min(x[t] for x in lists), sum(x[t] for x in lists), t))


def merge_links(g: Graph) -> dict[tuple[str, str], dict]:
    """One link per pair, with who said it. Parts, wrong order and non-events are left out."""
    merged: dict[tuple[str, str], dict] = {}
    for link in g.links:
        a, b = g.events.get(link["parent"]), g.events.get(link["child"])
        if not a or not b or {a["status"], b["status"]} - {"in", "outside"}:
            continue
        if g.same_whole(a["title"], b["title"]):
            continue
        slack = max(precision(a["start"]), precision(b["start"]))
        if a["t0"] > b["t0"] + slack:
            continue
        m = merged.setdefault(
            (a["title"], b["title"]), {"said_by": set(), "values": [], "why": "", "best": 0}
        )
        m["said_by"].add(link["said_by"])
        m["values"].append(VALUE[link["strength"]])
        if VALUE[link["strength"]] > m["best"]:
            m["best"], m["why"] = VALUE[link["strength"]], link["why"]
    # Both directions claimed: keep the one that fits the dates, else the better supported one.
    for a, b in list(merged):
        if (b, a) in merged and (a, b) in merged:
            ta, tb = g.events[a]["t0"], g.events[b]["t0"]
            forward = (tb - ta, len(merged[a, b]["said_by"]), merged[a, b]["best"])
            backward = (ta - tb, len(merged[b, a]["said_by"]), merged[b, a]["best"])
            del merged[(b, a) if forward >= backward else (a, b)]
    return merged


def check_links(g: Graph, merged: dict[tuple[str, str], dict]) -> list[dict]:
    """Links both events name are trusted. The others are questioned one by one."""
    good: list[dict] = []
    doubtful: list[tuple[str, str]] = []
    for pair, m in merged.items():
        if len(m["said_by"]) == 2:
            strength = NAME[round(sum(m["values"]) / len(m["values"]))]
            good.append(_link(pair, strength, m["why"], both=True))
        else:
            doubtful.append(pair)

    def verify(batch: list[tuple[str, str]]) -> list[tuple[tuple[str, str], dict]]:
        text = "\n".join(
            f"{i}. A = {g.events[a]['title']} ({g.events[a]['start']}): "
            f"{g.events[a]['description']}\n"
            f"   B = {g.events[b]['title']} ({g.events[b]['start']}): "
            f"{g.events[b]['description']}\n"
            f"   Claim: {merged[a, b]['why']}"
            for i, (a, b) in enumerate(batch, 1)
        )
        return _by_number(ask(prompts.VERIFY.format(items=text), prompts.VERIFY_SCHEMA), batch)

    tally: dict[str, int] = defaultdict(int)
    for _, got in ask_all(_chunks(sorted(doubtful), 12), verify, "check links"):
        for pair, r in got:
            tally[r["verdict"]] += 1
            if r["verdict"] == "cause":
                good.append(_link(pair, r["strength"], merged[pair]["why"], both=False))
    print(f"  {len(good) - tally['cause']} named by both sides; one-sided: {dict(tally)}")
    return good


def weigh(g: Graph, links: list[dict], runs: int = WEIGHT_RUNS) -> list[dict]:
    """Give each link its weight: how much less likely the consequence was without this cause.

    The model judges all the causes of one event together, and the median of `runs` answers counts.
    """
    causes = defaultdict(list)
    for link in sorted(links, key=lambda k: (k["child"], k["parent"])):
        causes[link["child"]].append(link)

    def judge(job: tuple[str, int]) -> list[tuple[dict, dict]]:
        child, run = job
        e = g.events[child]
        items = "\n".join(
            f"{i}. {k['parent']} ({g.events[k['parent']]['start']}): "
            f"{g.events[k['parent']]['description']}"
            for i, k in enumerate(causes[child], 1)
        )
        prompt = prompts.WITHOUT.format(
            title=child, start=e["start"], description=e["description"], items=items
        )
        if "causes" in e:
            prompt += prompts.WEIGH_WITH_NOTES.format(notes=e["causes"]["text"])
        return _by_number(ask(prompt, prompts.WITHOUT_SCHEMA, run=run), causes[child])

    said = defaultdict(list)
    jobs = [(c, r) for c in causes for r in range(runs)]
    for _, got in ask_all(jobs, judge, "weigh"):
        for link, r in got:
            said[link["parent"], link["child"]].append(min(100, max(0, r["anyway"])))
    out = [
        link | {"weight": round(1 - median(said[pair]) / 100, 3)}
        for link in links
        if (pair := (link["parent"], link["child"])) in said
    ]
    strong = [link for link in out if link["weight"] >= MIN_WEIGHT]
    print(f"  {len(links)} links: {len(links) - len(out)} without an answer, "
          f"{len(out) - len(strong)} dropped because they hardly changed the odds")  # fmt: skip
    return strong


def _link(pair: tuple[str, str], strength: str, why: str, *, both: bool) -> dict:
    return {"parent": pair[0], "child": pair[1], "strength": strength, "why": why, "both": both}


def descent(g: Graph, parents: dict[str, list[dict]]) -> dict[str, str]:
    """{event: its strongest cause}, never going in circles."""
    main: dict[str, str] = {}
    for t in by_date(g, set(parents)):
        for p in sorted(parents[t], key=lambda p: (-p["weight"], -g.events[p["id"]]["t0"])):
            up: str | None = p["id"]
            while up is not None and up != t:
                up = main.get(up)
            if up is None:
                main[t] = p["id"]
                break
    return main


def with_consequences(
    order: tuple[str, ...], pairs: list[tuple[str, str, float]], impact: list[float]
) -> list[float]:
    """Each event's own impact, plus that of all it led to, in proportion to what they owe it."""
    place = {t: i for i, t in enumerate(order)}
    weights = np.zeros((len(order), len(order)), dtype=np.float32)
    for parent, child, weight in pairs:
        weights[place[parent], place[child]] = weight
    return (owed(weights) @ np.array(impact)).tolist()


def standing(g: Graph, links: list[dict]) -> dict[str, float]:
    """What decides who gets on the page: an event's own impact, and a part of what it led to."""
    order = by_date(g, {t for t, e in g.events.items() if e["status"] == "in"})
    linked = {t for k in links for t in (k["parent"], k["child"])} & set(order)
    inside = tuple(t for t in order if t in linked)
    own = {t: g.events[t].get("impact", 0.0) for t in order}
    pairs = [(k["parent"], k["child"], k["weight"]) for k in links if {k["parent"], k["child"]} <= linked]
    total = dict(zip(inside, with_consequences(inside, pairs, [own[t] for t in inside])))
    return {t: v + INHERIT_MOST * (total.get(t, v) - v) for t, v in own.items()}


def candidates(g: Graph, target: int) -> set[str]:
    """The events with a real chance of ending up on the page.

    Judged from the links of the crawl, before they are checked and weighed. Asking about every event
    explored would cost several times as much for the same page.
    """
    links = [
        {"parent": a, "child": b, "weight": ROUGH[NAME[m["best"]]]}
        for (a, b), m in merge_links(g).items()
        if g.events[a]["status"] == g.events[b]["status"] == "in"
    ]
    value = standing(g, links)
    return set(ranking(g, set(value), value, target)[: round(target * SPARE)])


def trim_broad(g: Graph, titles: set[str], links: list[dict]) -> None:
    """Take out of the broad events the people counted in what they led to."""
    led_to = defaultdict(list)
    for k in sorted(links, key=lambda k: (-k["weight"], k["child"])):
        if g.events[k["child"]]["status"] == "in":
            led_to[k["parent"]].append(k["child"])
    g.trim(sorted(broad(g, titles)), led_to)


def broad(g: Graph, titles: set[str]) -> set[str]:
    return {
        t for t in titles
        if g.events[t]["kind"] in BROAD and g.events[t]["impact"] >= BROAD_CUTOFF
    }  # fmt: skip


def finalize(target: int = TARGET_EVENTS) -> dict:
    g = Graph()
    g.score(g.unscored())
    # Only events that could end up on the page: by themselves, or for what they set off.
    g.tidy(g.worth_asking())
    value = g.importance()
    worthy = by_date(g, candidates(g, target))
    connect(g, [(t, around(g, t, value, worthy)) for t in worthy])
    known = set(worthy)
    claims = {pair: m for pair, m in merge_links(g).items() if known.issuperset(pair)}
    checked = check_links(g, claims)
    links = weigh(g, checked)

    g.merge_broad(sorted(broad(g, known)))
    known = {t for t in known if g.events[t]["status"] == "in"}
    now = {p: m for p, m in merge_links(g).items() if known.issuperset(p)}
    checked = [k for k in checked if (k["parent"], k["child"]) in now]
    fresh = {p: m for p, m in now.items() if p not in claims}
    checked += check_links(g, fresh)
    claims |= fresh
    links = weigh(g, checked)
    trim_broad(g, known, links)

    # The biggest events get their figures and their causes looked up. That changes which are the
    # biggest, so this goes on until nobody new comes in.
    tried: set[str] = set()
    while True:
        value = standing(g, links)
        ranked = ranking(g, known, value, target)
        new = sorted(t for t in ranked[:LOOKED_UP] if t not in tried)
        if not new:
            break
        tried |= set(new)
        g.look_up(new)
        g.score(new)
        causes = defaultdict(list)
        for link in checked:
            causes[link["child"]].append(link["parent"])
        g.study_causes(new, causes)
        now = merge_links(g)
        fresh = {p: m for p, m in now.items() if p not in claims and tried.intersection(p)}
        checked += check_links(g, fresh)
        claims |= fresh
        links = weigh(g, checked)
        trim_broad(g, set(new), links)
    kept = ranked[:target]
    print(f"  {len(ranked)} big enough, {len(kept)} kept, the last is {kept[-1]}")
    return publish(g, kept, links, value)


def publish(g: Graph, kept: list[str], links: list[dict], value: dict[str, float]) -> dict:
    """Colour the events, find where they happened, and write the files of the page."""
    keep = set(kept)
    parents, children = defaultdict(list), defaultdict(list)
    for link in sorted(links, key=lambda k: (-k["weight"], k["parent"], k["child"])):
        a, b = link["parent"], link["child"]
        if a in keep and b in keep:
            parents[b].append({"id": a, "weight": link["weight"], "why": link["why"]})
            children[a].append({"id": b, "why": link["why"]})
    main = descent(g, parents)
    order = by_date(g, keep)
    place = {t: i for i, t in enumerate(order)}
    pairs = [(p["id"], t, p["weight"]) for t in parents for p in parents[t]]
    colour = colours(list(order), sorted(pairs), {t: value[t] for t in kept})
    total = with_consequences(order, pairs, [g.events[t]["impact"] for t in order])

    parts = defaultdict(list)
    for t, v in value.items():
        whole = g.whole_of(t)
        if whole in keep and t not in keep:
            parts[whole].append((v, t))

    states = affected_states([g.events[t] for t in kept])
    countries = touched_countries([g.events[t] for t in kept])
    others = other_names(g, keep)
    nodes, details = [], []
    for t, sum_ in zip(order, total):
        e, whole = g.events[t], g.whole_of(t)
        # What the picture needs, loaded at once, so kept short.
        node = {
            "id": t,
            "name": e["label"],
            "start": e["start"],
            "end": e["end"],
            "t0": e["t0"],
            "class": CLASS_OF[e["kind"]],
            "region": REGIONS.index(e["region"]),
            "people": e["people"],
            "intensity": e["intensity"],
            "impact": float(f"{e['impact']:.3g}"),
            "total": float(f"{sum_:.3g}"),
            "color": colour[t],
            "parents": [[place[p["id"]], round(p["weight"], 2)] for p in parents[t]],
        }
        if t in others:
            node["also"] = others[t]
        if t in main:
            node["main"] = place[main[t]]
        if t in countries:
            node["countries"] = [" ".join(countries[t][k]) for k in ("main", "also")]
        nodes.append(node)
        # What one event needs once it is opened or hovered.
        details.append(
            {
                "id": t,  # so that the page never shows it for another event
                "kind": e["kind"],
                "description": e["description"],
                "source": e.get("source"),
                "causes": e.get("causes"),
                "small": e["impact"] < CRAWL_CUTOFF,
                "part_of": place.get(whole) if whole else None,
                "parts": [
                    [g.events[p]["label"], int(g.events[p]["t0"] // 1)]
                    for _, p in sorted(parts[t], reverse=True)[:10]
                ],
                "why": {place[k["id"]]: k["why"] for k in parents[t] + children[t]},
                "map": states.get(t),
            }
        )
    payload = {
        "first": FIRST_YEAR,
        "last": LAST_YEAR,
        "regions": REGIONS,
        "region_of": REGION_OF,
        "per_file": PER_FILE,
        "border_files": write_borders(),
        "events": nodes,
    }
    _write_js(OUT, "window.HISTORY", payload)
    DETAILS.mkdir(parents=True, exist_ok=True)
    for old in DETAILS.glob("*.js"):
        old.unlink()
    for n, part in enumerate(_chunks(details, PER_FILE)):
        _write_js(DETAILS / f"{n}.js", f"window.DETAILS[{n}]", part)
    stamp(OUT.parent)
    n_links = sum(len(n["parents"]) for n in nodes)
    print(f"[finalize] {len(nodes)} events, {n_links} links -> {OUT}\n[usage] {llm.stats}")
    return payload


def other_names(g: Graph, kept: set[str]) -> dict[str, list[str]]:
    """The articles merged into each event of the page, so that a search for them finds it."""
    others = defaultdict(list)
    for t in sorted(g.names.same):
        whole = t
        while whole in g.names.same:
            whole = g.names.same[whole]
        if whole in kept and t in g.events:
            others[whole].append(t)
    return others


def stamp(site: Path) -> None:
    """Put the build in the addresses of the scripts, or browsers mix old and new files."""
    files = [site / "data.js", site / "find.js", site / "app.js", *sorted((site / "details").glob("*.js"))]
    build = hashlib.sha256(b"".join(f.read_bytes() for f in files)).hexdigest()[:10]
    page = site / "index.html"
    page.write_text(re.sub(r'src="(data|find|app)\.js[^"]*"', rf'src="\1.js?v={build}"', page.read_text()))


def _write_js(path: Path, name: str, data: object) -> None:
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    path.write_text(f"{name} = {text};\n")


if __name__ == "__main__":
    finalize()
