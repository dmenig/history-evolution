"""From the raw crawl to the published graph: check links, keep the biggest events, place them."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from . import llm, prompts
from .borders import affected_states, write_year_files
from .config import (
    CAMPAIGN_CUTOFF,
    CLASS_OF,
    CRAWL_CUTOFF,
    FIRST_YEAR,
    LAST_YEAR,
    REGIONS,
    TARGET_EVENTS,
)
from .crawl import Graph, _by_number, _chunks, precision
from .llm import ask, ask_all

OUT = Path("docs/data.js")
VALUE = {"minor": 1, "mid": 2, "major": 3}
NAME = {v: k for k, v in VALUE.items()}
RECHECK = 40


def merge_same(g: Graph) -> dict[str, str]:
    """{dropped: kept} for events that are one happening under two articles."""
    # Only events that could end up on the page: by themselves, or for what they set off.
    value = g.importance()
    titles = sorted(
        (t for t, v in value.items() if v >= CRAWL_CUTOFF / 2), key=lambda t: g.events[t]["t0"]
    )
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
    for page in g.names.known.values():
        while page and page["title"] in same:
            page["title"] = same[page["title"]]
    return same


def connect(g: Graph) -> None:
    """Show each important event all the others, and let it pick its causes and consequences.

    The crawl asks from memory, so an event can forget a cause that is already on the page.
    """
    value = g.importance()
    titles = sorted(
        (t for t in value if deserves_bubble(g, t, value)), key=lambda t: (g.events[t]["t0"], t)
    )
    listing = "\n".join(f"{i}. {t} ({g.events[t]['start']})" for i, t in enumerate(titles, 1))

    def pick(title: str) -> dict:
        e = g.events[title]
        dates = f"{e['start']} to {e['end'] or 'later'}"
        prompt = prompts.CONNECT.format(
            listing=listing, title=title, dates=dates, description=e["description"]
        )
        return ask(prompt, prompts.CONNECT_SCHEMA)

    for title, answer in ask_all(titles, pick, "connect"):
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


def _link(pair: tuple[str, str], strength: str, why: str, *, both: bool) -> dict:
    return {"parent": pair[0], "child": pair[1], "strength": strength, "why": why, "both": both}


def _panel_event(g: Graph, title: str) -> dict:
    e = g.events[title]
    return {"name": e["label"], "title": title, "year": int(e["t0"] // 1)}


def finalize(target: int = TARGET_EVENTS) -> dict:
    g = Graph()
    merge_same(g)
    connect(g)
    links = check_links(g, merge_links(g))

    # A stronger model re-scores the biggest events, where an error would show most.
    value = g.importance(links)
    biggest = sorted(value, key=lambda t: -g.events[t].get("impact", 0))[:RECHECK]
    g.score(biggest, model=llm.SONNET)

    value = g.importance(links)
    ranked = sorted((t for t in value if deserves_bubble(g, t, value)), key=lambda t: -value[t])
    kept = ranked[:target]
    keep = set(kept)
    cutoff = value[kept[-1]]
    print(f"  {len(ranked)} above the crawl cutoff; {len(kept)} kept, down to {cutoff:.3f}%")

    parents, children = defaultdict(list), defaultdict(list)
    outside_in, outside_out = defaultdict(list), defaultdict(list)
    for link in links:
        a, b = link["parent"], link["child"]
        info = {"strength": link["strength"], "why": link["why"], "both": link["both"]}
        if a in keep and b in keep:
            parents[b].append({"id": a, **info})
            children[a].append({"id": b, **info})
        elif b in keep and g.events[a]["status"] == "outside":
            outside_in[b].append({**_panel_event(g, a), **info})
        elif a in keep and g.events[b]["status"] == "outside":
            outside_out[a].append({**_panel_event(g, b), **info})

    parts = defaultdict(list)
    for t, v in value.items():
        whole = g.whole_of(t)
        if whole in keep and t not in keep:
            parts[whole].append((v, t))

    states = affected_states([g.events[t] for t in kept])
    nodes = []
    for t in kept:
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
                "range": [round(x, 4) for x in e["impact_range"]],
                "small": e["impact"] < cutoff,
                "part_of": whole if whole in keep else None,
                "parts": [_panel_event(g, p) for _, p in sorted(parts[t], reverse=True)[:10]],
                "parents": sorted(parents[t], key=lambda x: -VALUE[x["strength"]]),
                "children": sorted(children[t], key=lambda x: -VALUE[x["strength"]]),
                "before": outside_in[t],
                "after": outside_out[t],
                "map": states.get(t),
            }
        )
    payload = {
        "first": FIRST_YEAR,
        "last": LAST_YEAR,
        "regions": REGIONS,
        "events": sorted(nodes, key=lambda n: n["t0"]),
    }
    OUT.write_text("window.HISTORY = " + json.dumps(payload, ensure_ascii=False) + ";\n")
    write_year_files({n["map"]["year"] for n in nodes if n["map"]})
    n_links = sum(len(n["parents"]) for n in nodes)
    print(f"[finalize] {len(nodes)} events, {n_links} links -> {OUT}\n[usage] {llm.stats}")
    return payload


if __name__ == "__main__":
    finalize()
