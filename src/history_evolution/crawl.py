"""Grow the graph: score events, ask the important ones for parents and children, repeat.

It stops when no event above the cutoff is left unasked.
State is one JSON file, saved after every round; model answers are cached, so it can be resumed.
"""

from __future__ import annotations

import hashlib
import json
import re
from calendar import isleap
from datetime import date
from statistics import median
from typing import Any

from . import llm, prompts
from .config import (
    CRAWL_CUTOFF,
    FIRST_YEAR,
    INHERIT,
    INHERIT_MOST,
    INSPIRING,
    LAST_YEAR,
    STATE,
    lived_during,
    window,
)
from .llm import ask, ask_all
from .seeds import seed_names
from .wiki import Resolver

BATCH = 10
SCORE_RUNS = 1  # Sonnet repeats itself almost exactly; a less steady model needs the median of 3
# What to look up: how many were struck, or how many it reached.
TOLL_KINDS = {"famine", "epidemic", "natural disaster", "genocide or repression", "migration"}
MAX_ROUNDS = 12
# Kinds of event that arrive in the world, where articles overlap most.
ARRIVALS = {
    "invention or discovery", "slow change in how people live", "social or economic system",
    "economic change",
}  # fmt: skip
TIDY_WINDOW, TIDY_OVERLAP, TIDY_BIGGEST = 100, 40, 400
TWINS_BATCH = 15
# Kinds that are a claim about society rather than something on record.
CLAIMED = {"slow change in how people live", "economic change"}
AGREED_BATCH = 15
# Kinds that are often a name for many events, which the chart holds too.
BROAD = {"social or economic system", "economic change", "religion or idea"}
TRIM_BATCH = 6
# Which scoring rule the saved scores follow. When the rule changes, everything is scored again.
SCALE = hashlib.sha256(prompts.SCORE.encode()).hexdigest()[:12]


def to_year(text: str, *, end: bool = False) -> float | None:
    """'1914-07-28' -> 1914.57. A bare year means its start, or its last day when `end`.

    '1970s' and '16th century' mean their first year, or their last day when `end`.
    """
    text = (text or "").strip()
    if m := re.fullmatch(r"(-?\d{1,4}0)s", text):
        return int(m[1]) + (9.999 if end else 0.0)
    if m := re.fullmatch(r"(\d{1,2})(?:st|nd|rd|th) century", text):
        return 100 * int(m[1]) - (0.001 if end else 99.0)
    if m := re.fullmatch(r"(\d{1,5}) BCE?", text):
        text = "-" + m[1]
    m = re.fullmatch(r"\s*(-?\d{1,5})(?:-(\d{1,2}))?(?:-(\d{1,2}))?\s*", text or "")
    if not m:
        return None
    year, month, day = int(m[1]), m[2], m[3]
    if month is None or year < 1:
        return year + (0.999 if end else 0.0)
    try:
        when = date(year, int(month), int(day) if day else (28 if end else 1))
    except ValueError:
        return float(year)
    return round(year + (when.timetuple().tm_yday - 1) / (366 if isleap(year) else 365), 4)


def precision(text: str) -> float:
    """How far off a date may be, in years, given how precisely it is written."""
    parts = (text or "").strip().lstrip("-").count("-")
    year = to_year(text)
    if parts == 0 and year is not None and year < 1000:
        return max(1.0, (1000 - year) / 40)  # old dates are rarely known to the year
    return {0: 1.0, 1: 1 / 12}.get(parts, 0.0)


def _years(event: dict) -> str:
    start, end = window(event)
    return f"{int(start)} to {int(end)}"


def _lived(event: dict) -> str:
    return f"{round(lived_during(*window(event)), -6):,.0f}"


def _chunks(items: list, size: int) -> list[list]:
    return [items[i : i + size] for i in range(0, len(items), size)]


def _passed_on(link: dict) -> float:
    """The part of a consequence's importance that its cause inherits."""
    if "weight" in link:
        return INHERIT_MOST * link["weight"] ** 2
    return INHERIT[link["strength"]]


def _by_number(answer: dict, batch: list) -> list[tuple[Any, dict]]:
    return [(batch[r["n"] - 1], r) for r in answer["items"] if 1 <= r["n"] <= len(batch)]


class Graph:
    def __init__(self) -> None:
        saved = json.loads(STATE.read_text()) if STATE.exists() else {}
        self.events: dict[str, dict] = saved.get("events", {})
        self.links: list[dict] = saved.get("links", [])
        self.asked: set[str] = set(saved.get("asked", []))
        self.unmatched: dict[str, int] = saved.get("unmatched", {})
        self.scale: str = saved.get("scale", "")
        self._counted, self._pairs = -1, set()
        self.names = Resolver()
        self.names.same = {t: e["same_as"] for t, e in self.events.items() if "same_as" in e}

    def save(self) -> None:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "events": self.events,
            "links": self.links,
            "asked": sorted(self.asked),
            "unmatched": self.unmatched,
            "scale": self.scale,
        }
        STATE.write_text(json.dumps(data, ensure_ascii=False, indent=1))

    # --- names -> articles -------------------------------------------------

    def to_articles(self, wanted: dict[str, int | None]) -> dict[str, str]:
        """{name: year hint} -> {name: article title}. Names with no article are left out."""
        found = self.names.resolve(list(wanted))
        out = {n: page["title"] for n, page in found.items() if page}
        lost = [n for n, page in found.items() if not page and n not in self.unmatched]
        if lost:
            hints = self.other_titles(lost, wanted)
            pages = self.names.resolve(sorted({t for ts in hints.values() for t in ts}))
            hints = {n: [t for t in ts if pages.get(t)] for n, ts in hints.items()}
            self.unmatched |= {n: wanted[n] or 0 for n in lost if not hints.get(n)}
            lost = [n for n in lost if hints.get(n)]

            def match(batch: list[str]) -> list[tuple[str, str | None]]:
                blocks = []
                for i, name in enumerate(batch, 1):
                    lines = [f"{i}. {name} ({wanted[name] or 'year unknown'})"]
                    for j, title in enumerate(hints[name], 1):
                        lines.append(f"   {j}) {title}: {pages[title]['about']}")
                    blocks.append("\n".join(lines))
                prompt = prompts.MATCH.format(items="\n".join(blocks))
                answer = ask(prompt, prompts.MATCH_SCHEMA, effort="low")
                return [
                    (
                        name,
                        hints[name][r["choice"] - 1]
                        if 1 <= r["choice"] <= len(hints[name])
                        else None,
                    )
                    for name, r in _by_number(answer, batch)
                ]

            for _, pairs in ask_all(_chunks(lost, 15), match, "match names"):
                for name, title in pairs:
                    page = pages.get(title) if title else None
                    if page:
                        self.names.known[name] = page
                        out[name] = page["title"]
                    else:
                        self.unmatched[name] = wanted[name] or 0
        return out

    def other_titles(self, names: list[str], years: dict[str, int | None]) -> dict[str, list[str]]:
        def guess(batch: list[str]) -> list[tuple[str, dict]]:
            text = "\n".join(f"{i}. {n} ({years[n] or '?'})" for i, n in enumerate(batch, 1))
            prompt = prompts.TITLES.format(items=text)
            return _by_number(ask(prompt, prompts.TITLES_SCHEMA, effort="low"), batch)

        got = ask_all(_chunks(names, 25), guess, "other titles")
        return {name: r["titles"][:3] for _, pairs in got for name, r in pairs}

    # --- description and score --------------------------------------------

    def add(self, titles: set[str]) -> None:
        new = sorted(t for t in titles if t not in self.events)
        pages = self.names.resolve(new)

        def describe(batch: list[str]) -> list[tuple[str, dict]]:
            text = "\n".join(
                f"{i}. {t}: {pages[t]['about']}" for i, t in enumerate(batch, 1)
            )
            return _by_number(
                ask(prompts.DESCRIBE.format(items=text), prompts.DESCRIBE_SCHEMA), batch
            )

        fresh: list[str] = []
        for _, got in ask_all(_chunks(new, BATCH), describe, "describe"):
            for title, r in got:
                start = to_year(r["start"])
                ok = r["is_event"] and start is not None
                inside = ok and FIRST_YEAR <= start < LAST_YEAR + 1
                self.events[title] = {
                    "title": title,
                    "status": "in" if inside else ("outside" if ok else "not an event"),
                    "label": r["label"].strip() or title,
                    "start": r["start"],
                    "end": r["end"],
                    "t0": start,
                    "t1": max(to_year(r["end"], end=True) or start or 0, start or 0),
                    "kind": r["kind"],
                    "region": r["region"],
                    "part_of": r["part_of"],
                    "description": r["description"],
                }
                if inside:
                    fresh.append(title)
        self.check_agreed([t for t in fresh if self.events[t]["kind"] in CLAIMED])
        self.score([t for t in fresh if self.events[t]["status"] == "in"])

    def check_agreed(self, titles: list[str]) -> None:
        """Take out the changes that specialists do not agree happened.

        A war or a law is on record. A slow change is somebody's reading of the evidence, and a famous
        book is not enough. What a change caused may still be debated: that goes in the weight.
        """

        def judge(batch: list[str]) -> list[tuple[str, dict]]:
            text = "\n".join(
                f"{i}. {e['label']} ({e['start']}, {e['region']}): {e['description']}"
                for i, e in enumerate((self.events[t] for t in batch), 1)
            )
            return _by_number(ask(prompts.AGREED.format(items=text), prompts.AGREED_SCHEMA), batch)

        for _, got in ask_all(_chunks(titles, AGREED_BATCH), judge, "agreed on"):
            for title, r in got:
                self.events[title]["agreed"] = {"verdict": r["verdict"], "why": r["why"]}

        def search(title: str) -> dict:
            e = self.events[title]
            item = f"{e['label']} ({e['start']}, {e['region']}): {e['description']}"
            return ask(prompts.AGREED_ONLINE.format(item=item), prompts.AGREED_ONLINE_SCHEMA, web=True)

        # From memory the model may take a loud critic for a real dispute, so it reads before it drops one.
        def doubted() -> list[str]:
            return [t for t in titles if not self._is_agreed(t)]

        for title, r in ask_all(doubted(), search, "agreed on, online"):
            self.events[title]["agreed"] = r
        for title in doubted():
            self.events[title]["status"] = "disputed"

    def _is_agreed(self, title: str) -> bool:
        return self.events[title].get("agreed", {}).get("verdict", "settled") in ("settled", "mostly")

    def score(self, titles: list[str], runs: int = SCORE_RUNS) -> None:
        """Median of `runs` independent estimates."""
        guesses: dict[str, list[tuple[float, float]]] = {}
        # Events of the same period are judged together, against the same world population.
        batches = _chunks(sorted(titles, key=lambda t: (self.events[t]["t0"], t)), BATCH)

        def estimate(job: tuple[list[str], int]) -> list[tuple[str, dict]]:
            batch, run = job
            evs = [self.events[t] for t in batch]
            text = "\n".join(
                f"{i}. {e['title']} ({e['start']} to {e['end'] or 'later'}, {e['region']}): "
                f"{e['description']}\n   Count from {_years(e)}; {_lived(e)} people lived during it."
                + (f"\n   Found online: {e['source']['text']}" if "source" in e else "")
                for i, e in enumerate(evs, 1)
            )
            prompt = prompts.SCORE.format(items=text)
            if any("source" in e for e in evs):
                prompt += prompts.SCORE_WITH_FACTS
            return _by_number(ask(prompt, prompts.SCORE_SCHEMA, run=run), batch)

        jobs = [(b, run) for b in batches for run in range(runs)]
        for _, got in ask_all(jobs, estimate, "score"):
            for title, r in got:
                guesses.setdefault(title, []).append((r["people"], r["intensity"]))
        for title, pairs in guesses.items():
            e = self.events[title]
            world = lived_during(*window(e))
            shares = sorted(
                100 * min(p, world) / world * min(max(i, 0), 100) / 100 for p, i in pairs
            )
            e["people"] = round(min(median(p for p, _ in pairs), world))
            e["intensity"] = round(median(i for _, i in pairs), 1)
            e["impact"] = median(shares)
            e["impact_range"] = [shares[0], shares[-1]]

    def unscored(self) -> list[str]:
        """Events the model skipped when it scored their group."""
        return [t for t, e in self.events.items() if e["status"] == "in" and "impact" not in e]

    def look_up(self, titles: list[str]) -> None:
        """Find figures on the web for each event, for `score` to use and for readers to check.

        Finding and judging are apart on purpose: alone with one web page, the model takes the
        number it finds for the answer, and events stop being comparable.
        """

        def search(title: str) -> dict:
            e = self.events[title]
            item = f"{title} ({e['start']} to {e['end'] or 'later'}, {e['region']}): "
            wanted = prompts.TOLL if e["kind"] in TOLL_KINDS else prompts.REACH
            if e["kind"] in BROAD:
                wanted = prompts.FOLLOWED
            prompt = prompts.FACTS.format(item=item + e["description"], wanted=wanted)
            return ask(prompt, prompts.FACTS_SCHEMA, web=True)

        for title, r in ask_all(titles, search, "look up"):
            self.events[title]["source"] = {"text": r["facts"], "url": r["url"]}

    def study_causes(self, titles: list[str], causes: dict[str, list[str]]) -> None:
        """Read what historians say caused each event: notes for the weighing, and missed causes."""

        def search(title: str) -> dict:
            e = self.events[title]
            item = f"{title} ({e['start']}, {e['region']}): {e['description']}"
            listed = "; ".join(sorted(causes.get(title, []))) or "none"
            prompt = prompts.CAUSES.format(item=item, listed=listed)
            return ask(prompt, prompts.CAUSES_SCHEMA, web=True)

        answers = ask_all(titles, search, "study causes")
        for title, a in answers:
            self.events[title]["causes"] = {"text": a["notes"], "url": a["url"]}
        self._link_up([(title, {"parents": a["missing"], "children": []}) for title, a in answers])

    # --- one event once ----------------------------------------------------

    def tidy(self, titles: list[str]) -> None:
        """Take out general subjects, and merge the articles that are about one and the same event.

        Two events settled in an earlier round are not compared again.
        """
        titles = sorted(titles, key=lambda t: (self.events[t]["t0"], t))
        arrivals = [t for t in titles if self.events[t]["kind"] in ARRIVALS]
        others = [t for t in titles if self.events[t]["kind"] not in ARRIVALS]
        # Twins are neighbours in time, or share a name, or are both big.
        orders = [arrivals, others, sorted(titles)]
        biggest = sorted(arrivals, key=lambda t: -self.events[t].get("impact", 0))[:TIDY_BIGGEST]
        orders.append(sorted(biggest, key=lambda t: (self.events[t]["kind"], self.events[t]["t0"])))

        def judge(batch: list[str]) -> list[tuple[str, dict]]:
            text = "\n".join(
                f"{i}. {t} ({self.events[t]['start']}): {self.events[t]['description']}"
                for i, t in enumerate(batch, 1)
            )
            return _by_number(ask(prompts.TIDY.format(items=text), prompts.TIDY_SCHEMA), batch)

        fresh = {t for t in titles if not self.events[t].get("settled")}
        for order in orders:
            left = [t for t in order if self.events[t]["status"] == "in"]
            starts = range(0, max(1, len(left) - TIDY_OVERLAP), TIDY_WINDOW - TIDY_OVERLAP)
            windows = [w for i in starts if fresh.intersection(w := left[i : i + TIDY_WINDOW])]
            twins: dict[frozenset, tuple[str, str]] = {}
            for batch, got in ask_all(windows, judge, "tidy"):
                for title, r in got:
                    keep = batch[r["of"] - 1] if 1 <= r["of"] <= len(batch) else title
                    if r["verdict"] == "same" and title != keep and fresh & {title, keep}:
                        twins.setdefault(frozenset((title, keep)), (title, keep))
                    elif r["verdict"] == "subject" and title in fresh:
                        self.events[title]["status"] = "subject"
            self.merge(list(twins.values()))
        for t in fresh:
            self.events[t]["settled"] = True
        out = [self.events[t]["status"] for t in fresh]
        print(f"  {out.count('same')} merged, {out.count('subject')} general subjects out", flush=True)
        self.follow_merges()

    def follow_merges(self) -> None:
        """Give the links of a merged event to the one that stands for it."""
        for link in self.links:
            for side in ("parent", "child"):
                while link[side] in self.names.same:
                    link[side] = self.names.same[link[side]]
        self.links = [link for link in self.links if link["parent"] != link["child"]]

    def merge_broad(self, titles: list[str]) -> None:
        """Merge systems, ideas and economic changes that are one change under several names.

        `tidy` compares events of one kind or of the same years. The same turn in policy can be there
        once as an idea and once as an economic change, too far apart for it to see both.
        """
        order = sorted(titles, key=lambda t: (self.events[t]["t0"], t))
        starts = range(0, max(1, len(order) - TIDY_OVERLAP), TIDY_WINDOW - TIDY_OVERLAP)

        def judge(batch: list[str]) -> list[tuple[str, dict]]:
            text = "\n".join(
                f"{i}. {t} ({self.events[t]['start']}): {self.events[t]['description']}"
                for i, t in enumerate(batch, 1)
            )
            return _by_number(ask(prompts.TIDY.format(items=text), prompts.TIDY_SCHEMA), batch)

        twins: dict[frozenset, tuple[str, str]] = {}
        for batch, got in ask_all([order[i : i + TIDY_WINDOW] for i in starts], judge, "overlaps"):
            for title, r in got:
                if r["verdict"] == "same" and 1 <= r["of"] <= len(batch):
                    keep = batch[r["of"] - 1]
                    if keep != title:
                        twins.setdefault(frozenset((title, keep)), (title, keep))
        self.merge(list(twins.values()))
        self.follow_merges()

    def trim(self, titles: list[str], led_to: dict[str, list[str]]) -> None:
        """Count for a broad event only the people that the events it led to do not count.

        `led_to` holds, for each, the events on the chart that came of it, the strongest first.
        """
        batches = _chunks(sorted(titles, key=lambda t: (self.events[t]["t0"], t)), TRIM_BATCH)

        def estimate(batch: list[str]) -> list[tuple[str, dict]]:
            text = "\n".join(
                f"{i}. {t} ({e['start']} to {e['end'] or 'later'}, {e['region']}): {e['description']}\n"
                f"   First estimate: {e['people']:,} people, intensity {e['intensity']}\n"
                f"   It led to: {'; '.join(led_to.get(t, [])[:30]) or 'nothing on the chart'}"
                for i, t in enumerate(batch, 1)
                for e in [self.events[t]]
            )
            return _by_number(ask(prompts.TRIM.format(items=text), prompts.TRIM_SCHEMA), batch)

        for _, got in ask_all(batches, estimate, "trim"):
            for title, r in got:
                e = self.events[title]
                people = min(max(r["people"], 0), e["people"])
                intensity = min(max(r["intensity"], 0), 100)
                share = 100 * people / lived_during(*window(e)) * intensity / 100
                if share < e["impact"]:
                    e |= {"people": round(people), "intensity": round(intensity, 1), "impact": share}

    def merge(self, twins: list[tuple[str, str]]) -> None:
        """Look at each supposed pair by itself: is it one event, and which article stands for it?

        In a long list the model tends to keep a brand or one country's share over the whole.
        """

        def judge(batch: list[tuple[str, str]]) -> list[tuple[tuple[str, str], dict]]:
            lines = []
            for i, pair in enumerate(batch, 1):
                lines.append(f"{i}.")
                for letter, t in zip("AB", pair, strict=True):
                    e = self.events[t]
                    dates = f"{e['start']} to {e['end'] or 'now'}"
                    lines.append(f"   {letter}: {t} ({dates}, {e['region']}): {e['description']}")
            prompt = prompts.TWINS.format(items="\n".join(lines))
            return _by_number(ask(prompt, prompts.TWINS_SCHEMA), batch)

        # A twin can turn out to belong with an article that was itself merged: ask about that one.
        for _ in range(4):
            twins = sorted({
                (a, b) for a, b in twins
                if a != b and self.events[a]["status"] == self.events[b]["status"] == "in"
            })  # fmt: skip
            later = []
            for _, got in ask_all(_chunks(twins, TWINS_BATCH), judge, "one or two"):
                for (a, b), r in got:
                    if r["verdict"] == "two":
                        continue
                    out, keep = (b, a) if r["verdict"] == "A" else (a, b)
                    if self.events[out]["status"] == self.events[keep]["status"] == "in":
                        self.events[out] |= {"status": "same", "same_as": keep}
                        self.names.same[out] = keep
                    else:
                        while out in self.names.same:
                            out = self.names.same[out]
                        while keep in self.names.same:
                            keep = self.names.same[keep]
                        later.append((out, keep))
            twins = later
            if not twins:
                break

    # --- importance --------------------------------------------------------

    def importance(self, links: list[dict] | None = None) -> dict[str, float]:
        """Own impact, or what an event inherits from what it caused, whichever is larger."""
        links = self.links if links is None else links
        value = {t: e.get("impact", 0.0) for t, e in self.events.items() if e["status"] == "in"}
        # Children start after their parents, so going back in time settles each event once.
        below: dict[str, list[dict]] = {}
        for link in links:
            below.setdefault(link["parent"], []).append(link)
        for t in sorted(value, key=lambda t: -self.events[t]["t0"]):
            for link in below.get(t, []):
                child = link["child"]
                if child in value and not self.same_whole(t, child):
                    value[t] = max(value[t], value[child] * _passed_on(link))
        return value

    def whole_of(self, title: str) -> str | None:
        """The larger event this one is a component of, as an article title.

        What set the larger event off is its cause, even when it was also its first act: the
        September 11 attacks and the war on terror, the invasion of Poland and World War II.
        """
        name = self.events[title].get("part_of") if title in self.events else None
        page = self.names.get(name) if name else None
        if not page or page["title"] == title:
            return None
        whole = page["title"]
        if (title, whole) in self._major() and whole in self.events:
            start, began = self.events[title]["t0"], self.events[whole]["t0"]
            if start is not None and began is not None and start <= began + 0.1:
                return None
        return whole

    def _major(self) -> set[tuple[str, str]]:
        """The pairs where one event is said to have brought about the other."""
        if self._counted != len(self.links):
            self._counted = len(self.links)
            self._pairs = {
                (k["parent"], k["child"]) for k in self.links if k["strength"] == "major"
            }
        return self._pairs

    def same_whole(self, a: str, b: str) -> bool:
        return self.whole_of(a) == b or self.whole_of(b) == a

    def worth_asking(self) -> list[str]:
        """What the crawl explores: events big enough, and ideas that may have inspired some."""
        value = self.importance()
        big = {t for t, v in value.items() if v >= CRAWL_CUTOFF}
        near = {t for k in self.links if big & {k["parent"], k["child"]} for t in (k["parent"], k["child"])}
        return [
            t for t in value
            if t in big
            or self.events[t]["kind"] in INSPIRING and (t in near or self.events[t].get("seed"))
        ]  # fmt: skip

    # --- parents and children ----------------------------------------------

    def expand(self, titles: list[str]) -> None:
        def relatives(title: str) -> dict:
            e = self.events[title]
            dates = e["start"] + (f" to {e['end']}" if e["end"] not in ("", e["start"]) else "")
            return ask(
                prompts.EXPAND.format(
                    label=e["label"], title=title, dates=dates, description=e["description"]
                ),
                prompts.EXPAND_SCHEMA,
            )

        answers = ask_all(titles, relatives, "parents and children")
        self._link_up(answers)
        self.asked |= {title for title, _ in answers}

    def _link_up(self, answers: list[tuple[str, dict]]) -> None:
        """Trace the named parents and children to their articles, and add the links."""
        # Sorted, so that the same answers always lead to the same next questions.
        answers = sorted(answers, key=lambda a: a[0])
        wanted = {
            link["name"]: link["year"]
            for _, a in answers
            for link in a["parents"] + a["children"]
            if link["name"].strip()
        }
        article = self.to_articles(wanted)
        self.add(set(article.values()))
        for title, a in answers:
            for side in ("parents", "children"):
                for link in a[side]:
                    other = article.get(link["name"])
                    if not other or other == title:
                        continue
                    parent, child = (other, title) if side == "parents" else (title, other)
                    self.links.append(
                        {
                            "parent": parent,
                            "child": child,
                            "strength": link["strength"],
                            "why": link["why"],
                            "said_by": "child" if side == "parents" else "parent",
                        }
                    )

    def settle_wholes(self) -> None:
        """Make sure every 'part of' name points at an article we know about."""
        wanted = {
            e["part_of"]: None
            for e in self.events.values()
            if e.get("part_of") and e["status"] == "in" and e["part_of"] not in self.names.known
        }
        if wanted:
            self.to_articles(wanted)


def crawl(rounds: int = MAX_ROUNDS) -> Graph:
    g = Graph()
    if g.events and g.scale != SCALE:
        old = [t for t, e in g.events.items() if e["status"] == "in"]
        print(f"[score] the rule changed, scoring {len(old)} events again", flush=True)
        g.score(old)
        g.scale = SCALE
        g.save()
    g.scale = SCALE
    if not g.events:
        print("[seeds]", flush=True)
        g.add(set(g.to_articles(dict.fromkeys(seed_names())).values()))
        g.settle_wholes()
        for e in g.events.values():
            e["seed"] = True
        g.save()
    for n in range(1, rounds + 1):
        g.score(g.unscored())
        g.tidy(g.worth_asking())
        g.save()
        worth = g.worth_asking()
        todo = [t for t in worth if t not in g.asked]
        print(
            f"[round {n}] {len(g.events)} known, {len(worth)} worth asking, "
            f"{len(todo)} still to ask",
            flush=True,
        )
        if not todo:
            print("[done] nothing new is big enough", flush=True)
            break
        g.expand(todo)
        g.settle_wholes()
        g.save()
    print(f"[usage] {llm.stats}", flush=True)
    return g


if __name__ == "__main__":
    crawl()
