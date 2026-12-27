"""From the raw crawl to the published graph: check links, keep the biggest events, place them."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from statistics import median

import numpy as np

from . import llm, prompts
from .borders import affected_states, write_borders
from .colours import colours, owed
from .config import (
    CAMPAIGN_CUTOFF,
    CLASS_OF,
    CRAWL_CUTOFF,
    FIRST_YEAR,
    LAST_YEAR,
    LOOKED_UP,
    MIN_WEIGHT,
    REGIONS,
    TARGET_EVENTS,
    WEIGHED_OFTEN,
)
from .crawl import Graph, _by_number, _chunks, precision
from .llm import ask, ask_all
from .places import REGION_OF, touched_countries

OUT = Path("docs/data.js")
DETAILS = Path("docs/details")
PER_FILE = 60  # events in each file of details
VALUE = {"minor": 1, "mid": 2, "major": 3}
NAME = {v: k for k, v in VALUE.items()}
RECHECK = 40
WEIGHT_RUNS = 3
NEARBY = 120


def merge_same(g: Graph, titles: list[str]) -> dict[str, str]:
    """{dropped: kept} for events that are one happening under two articles."""
    titles = sorted(titles, key=lambda t: g.events[t]["t0"])
    # Overlapping windows, so that neighbours in time always meet in at least one list.
    windows = [titles[i : i + 60] for i in range(0, max(1, len(titles) - 20), 40)]

    def pairs(batch: list[str]) -> list[tuple[str, str]]:
        text = "\n".join(
            f"{i}. {t} ({g.events[t]['start']} to {g.events[t]['end']}): "
            f"{g.events[t]['description']}"
            for i, t in enumerate(batch, 1)
        )
        items = ask(prompts.SAME.format(items=text), prompts.SAME_SCHEMA)["items"]
        ok = range(1, len(batch) + 1)
        return [(batch[r["drop"] - 1], batch[r["keep"] - 1]) for r in items
                if r["keep"] in ok and r["drop"] in ok and r["keep"] != r["drop"]]  # fmt: skip

    same: dict[str, str] = {}
    for _, got in ask_all(windows, pairs, "same event twice"):
        for drop, keep in got:
            while keep in same:
                keep = same[keep]
            if drop != keep and drop not in same and not g.same_whole(drop, keep):
                same[drop] = keep
    for drop, keep in same.items():
        print(f"  merged: {drop} -> {keep}")
        del g.events[drop]
    for link in g.links:
        for side in ("parent", "child"):
            while link[side] in same:
                link[side] = same[link[side]]
    g.links = [link for link in g.links if link["parent"] != link["child"]]
    g.names.same |= same
    return same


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


def deserves_bubble(g: Graph, title: str, value: dict[str, float]) -> bool:
    """Important enough, and not just one more campaign of a war that is already there."""
    e = g.events[title]
    campaign = e["kind"] == "war" and g.whole_of(title) in value
    return value[title] >= CRAWL_CUTOFF and (not campaign or e["impact"] >= CAMPAIGN_CUTOFF)


def merge_links(g: Graph) -> dict[tuple[str, str], dict]:
    """One link per pair, with who said it. Parts, wrong order and non-events are left out."""
    merged: dict[tuple[str, str], dict] = {}
    for link in g.links:
        a, b = g.events.get(link["parent"]), g.events.get(link["child"])
        if not a or not b or "not an event" in (a["status"], b["status"]):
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


def weigh(g: Graph, links: list[dict], once: set[str] = frozenset()) -> list[dict]:
    """Give each link its weight: how much less likely the consequence was without this cause.

    The model judges all the causes of one event together, several times, and the median counts.
    The causes of events in `once` are judged a single time.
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
    jobs = [(c, r) for c in causes for r in range(1 if c in once else WEIGHT_RUNS)]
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


def finalize(target: int = TARGET_EVENTS) -> dict:
    g = Graph()
    g.score(g.unscored())
    # Only events that could end up on the page: by themselves, or for what they set off.
    merge_same(g, [t for t, v in g.importance().items() if v >= CRAWL_CUTOFF / 2])
    value = g.importance()
    worthy = by_date(g, {t for t in value if deserves_bubble(g, t, value)})
    connect(g, [(t, around(g, t, value, worthy)) for t in worthy])
    known = set(worthy)
    claims = {pair: m for pair, m in merge_links(g).items() if known.issuperset(pair)}
    checked = check_links(g, claims)
    value = g.importance(checked)
    once = set(sorted(value, key=lambda t: (-value[t], t))[WEIGHED_OFTEN:])
    links = weigh(g, checked, once)

    # The biggest events get their figures and their causes looked up. That changes which are the
    # biggest, so this goes on until nobody new comes in. A stronger model scores the very biggest,
    # where an error would show most.
    tried: set[str] = set()
    while True:
        value = g.importance(links)
        ranked = sorted(
            (t for t in value if deserves_bubble(g, t, value)), key=lambda t: (-value[t], t)
        )
        new = sorted(t for t in ranked[:LOOKED_UP] if t not in tried)
        if not new:
            break
        tried |= set(new)
        biggest = sorted(value, key=lambda t: -g.events[t].get("impact", 0))[:RECHECK]
        g.look_up(new)
        g.score([t for t in new if t in biggest], model=llm.SONNET)
        g.score([t for t in new if t not in biggest])
        causes = defaultdict(list)
        for link in checked:
            causes[link["child"]].append(link["parent"])
        g.study_causes(new, causes)
        now = merge_links(g)
        fresh = {p: m for p, m in now.items() if p not in claims and tried.intersection(p)}
        checked += check_links(g, fresh)
        claims |= fresh
        links = weigh(g, checked, once - tried)
    kept = ranked[:target]
    print(f"  {len(ranked)} big enough, {len(kept)} kept, down to {value[kept[-1]]:.3f}%")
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
        if t in main:
            node["main"] = place[main[t]]
        if t in countries:
            node["countries"] = [" ".join(countries[t][k]) for k in ("main", "also")]
        nodes.append(node)
        # What one event needs once it is opened or hovered.
        details.append(
            {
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
    n_links = sum(len(n["parents"]) for n in nodes)
    print(f"[finalize] {len(nodes)} events, {n_links} links -> {OUT}\n[usage] {llm.stats}")
    return payload


def _write_js(path: Path, name: str, data: object) -> None:
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    path.write_text(f"{name} = {text};\n")


if __name__ == "__main__":
    finalize()
