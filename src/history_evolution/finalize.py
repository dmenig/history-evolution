"""From the raw crawl to the published graph: check links, keep the biggest events, place them."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from statistics import median

from . import llm, prompts
from .borders import affected_states, write_year_files
from .colours import colours
from .config import (
    CAMPAIGN_CUTOFF,
    CLASS_OF,
    CRAWL_CUTOFF,
    FIRST_YEAR,
    LAST_YEAR,
    LENS_EVENTS,
    LENS_FLOOR,
    MIN_WEIGHT,
    REGIONS,
    TARGET_EVENTS,
)
from .crawl import Graph, _by_number, _chunks, precision
from .llm import ask, ask_all
from .places import REGION_OF, touched_countries

OUT = Path("docs/data.js")
VALUE = {"minor": 1, "mid": 2, "major": 3}
NAME = {v: k for k, v in VALUE.items()}
RECHECK = 40
WEIGHT_RUNS = 3


def merge_same(
    g: Graph, groups: list[list[str]], settled: frozenset[str] = frozenset()
) -> dict[str, str]:
    """{dropped: kept} for events that are one happening under two articles.

    Two `settled` events were already told apart, and never disappear into a smaller one.
    """
    windows = []
    for group in groups:
        titles = sorted(group, key=lambda t: g.events[t]["t0"])
        # Overlapping windows, so that neighbours in time always meet in at least one list.
        windows += [titles[i : i + 60] for i in range(0, max(1, len(titles) - 20), 40)]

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
            if drop in settled:
                drop, keep = keep, drop
            if drop in settled:
                continue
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


def lens_pool(g: Graph, value: dict[str, float], size: int) -> dict[str, list[str]]:
    """The most important events of each class, whether or not they get a bubble in the full view."""
    pool = defaultdict(list)
    for t in sorted(value, key=lambda t: (-value[t], t)):
        members = pool[CLASS_OF[g.events[t]["kind"]]]
        if value[t] >= LENS_FLOOR and len(members) < size:
            members.append(t)
    return pool


def deserves_bubble(
    g: Graph, title: str, value: dict[str, float], floor: float = CRAWL_CUTOFF
) -> bool:
    """Important enough, and not just one more campaign of a war that is already there."""
    e = g.events[title]
    campaign = e["kind"] == "war" and g.whole_of(title) in value
    return value[title] >= floor and (not campaign or e["impact"] >= CAMPAIGN_CUTOFF)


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


def weigh(g: Graph, links: list[dict]) -> list[dict]:
    """Give each link its weight: how much less likely the consequence was without this cause.

    The model judges all the causes of one event together, several times, and the median counts.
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
    for _, got in ask_all([(c, r) for c in causes for r in range(WEIGHT_RUNS)], judge, "weigh"):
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


def _panel_event(g: Graph, title: str) -> dict:
    e = g.events[title]
    return {"name": e["label"], "title": title, "year": int(e["t0"] // 1)}


def lens_only(g: Graph, value: dict[str, float], kept: list[str]) -> list[str]:
    """Events too small for the full view, that fill each class up to LENS_EVENTS."""
    room = defaultdict(lambda: LENS_EVENTS)
    for t in kept:
        room[CLASS_OF[g.events[t]["kind"]]] -= 1
    extra = []
    for c, members in lens_pool(g, {t: v for t, v in value.items() if t not in kept}, 999).items():
        extra += members[: max(0, room[c])]
    return extra


def descent(g: Graph, parents: dict[str, list[dict]], kept: set[str]) -> dict[str, str]:
    """{event: its strongest cause}, never going in circles. Big events descend from big ones."""
    main: dict[str, str] = {}
    for t in by_date(g, set(parents)):
        causes = [p for p in parents[t] if t not in kept or p["id"] in kept]
        for p in sorted(causes, key=lambda p: (-p["weight"], -g.events[p["id"]]["t0"])):
            up: str | None = p["id"]
            while up is not None and up != t:
                up = main.get(up)
            if up is None:
                main[t] = p["id"]
                break
    return main


def finalize(target: int = TARGET_EVENTS) -> dict:
    g = Graph()
    # Only events that could end up on the page: by themselves, or for what they set off.
    merge_same(g, [[t for t, v in g.importance().items() if v >= CRAWL_CUTOFF / 2]])
    value = g.importance()
    core = by_date(g, {t for t in value if deserves_bubble(g, t, value)})
    connect(g, [(t, core) for t in core])

    # The smaller events that only show when one class is looked at get the same care.
    pool = lens_pool(g, g.importance(), LENS_EVENTS + 10)
    merge_same(g, [pool[c] for c in sorted(pool)], frozenset(core))
    jobs = []
    for c in sorted(pool):
        members = set(pool[c]) & set(g.events)
        listing = by_date(g, members | set(core))
        jobs += [(t, listing) for t in by_date(g, members - set(core))]
    connect(g, jobs)
    claims = merge_links(g)
    checked = check_links(g, claims)
    links = weigh(g, checked)

    # Every event on the page gets its figures and its causes looked up. That moves some events in
    # or out, so this goes on until nobody new comes in. A stronger model scores the biggest ones,
    # where an error would show most.
    tried: set[str] = set()
    while True:
        value = g.importance(links)
        worthy = (t for t in value if deserves_bubble(g, t, value, LENS_FLOOR))
        ranked = sorted(worthy, key=lambda t: (-value[t], t))
        kept = ranked[:target]
        extra = lens_only(g, value, kept)
        shown = kept + extra
        new = sorted(t for t in shown if t not in tried)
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
        checked += check_links(g, {pair: m for pair, m in now.items() if pair not in claims})
        claims |= now
        links = weigh(g, checked)
    cutoff = value[kept[-1]]
    print(f"  {len(kept)} in the full view, down to {cutoff:.3f}%")
    print(f"  {len(extra)} more for the views of one class")
    keep = set(shown)

    parents, children = defaultdict(list), defaultdict(list)
    outside_in, outside_out = defaultdict(list), defaultdict(list)
    for link in sorted(links, key=lambda k: (-k["weight"], k["parent"], k["child"])):
        a, b = link["parent"], link["child"]
        info = {"weight": link["weight"], "why": link["why"]}
        if a in keep and b in keep:
            parents[b].append({"id": a, **info})
            children[a].append({"id": b, **info})
        elif b in keep and g.events[a]["status"] == "outside":
            outside_in[b].append({**_panel_event(g, a), **info})
        elif a in keep and g.events[b]["status"] == "outside":
            outside_out[a].append({**_panel_event(g, b), **info})

    main = descent(g, parents, set(kept))
    pairs = [(p["id"], t, p["weight"]) for t in parents for p in parents[t]]
    colour = colours(sorted(shown), sorted(pairs), minor=set(extra))

    parts = defaultdict(list)
    for t, v in value.items():
        whole = g.whole_of(t)
        if whole in keep and t not in kept:
            parts[whole].append((v, t))

    # Asked apart, so that a change among the small events does not ask again about the big ones.
    states = affected_states([g.events[t] for t in kept])
    states |= affected_states([g.events[t] for t in extra])
    countries = touched_countries([g.events[t] for t in shown])
    nodes = []
    for t in shown:
        e = g.events[t]
        whole = g.whole_of(t)
        nodes.append(
            {
                "id": t,
                "name": e["label"],
                "start": e["start"],
                "end": e["end"],
                "t0": e["t0"],
                "t1": e["t1"],
                "kind": e["kind"],
                "class": CLASS_OF[e["kind"]],
                "region": e["region"],
                "description": e["description"],
                "people": e["people"],
                "intensity": e["intensity"],
                "impact": round(e["impact"], 4),
                "source": e.get("source"),
                "causes": e.get("causes"),
                "small": t in kept and e["impact"] < cutoff,
                "extra": t in extra,
                "part_of": whole if whole in keep else None,
                "parts": [
                    {"id": p, **_panel_event(g, p)} for _, p in sorted(parts[t], reverse=True)[:10]
                ],
                "color": colour[t],
                "main": main.get(t),
                "parents": parents[t],
                "children": children[t],
                "before": outside_in[t],
                "after": outside_out[t],
                "map": states.get(t),
                "countries": countries.get(t),
            }
        )
    payload = {
        "first": FIRST_YEAR,
        "last": LAST_YEAR,
        "regions": REGIONS,
        "region_of": REGION_OF,
        "events": sorted(nodes, key=lambda n: n["t0"]),
    }
    OUT.write_text("window.HISTORY = " + json.dumps(payload, ensure_ascii=False) + ";\n")
    write_year_files({n["map"]["year"] for n in nodes if n["map"]})
    n_links = sum(len(n["parents"]) for n in nodes)
    print(f"[finalize] {len(nodes)} events, {n_links} links -> {OUT}\n[usage] {llm.stats}")
    return payload


if __name__ == "__main__":
    finalize()
