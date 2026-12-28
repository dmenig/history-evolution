"""The starting list: curated Wikipedia articles, plus the biggest events region by region."""

from __future__ import annotations

from . import prompts
from .config import CLASS_OF, REGIONS
from .llm import ask, ask_all
from .wiki import vital_titles

TITLES_PER_CALL = 200
# Longer spans where less is known. Each is asked for its biggest events, per region and per type.
SPANS = [
    -10000, -4000, -2000, -1000, -500, -250, 1, 250, 500, 700, 900, 1050, 1200, 1300, 1400, 1500,
    1560, 1620, 1680, 1740, 1780, 1810, 1840, 1865, 1890, 1905, 1914, 1925, 1939, 1950, 1965, 1980,
    1995, 2010, 2027,
]  # fmt: skip


def spans() -> list[tuple[int, int]]:
    return [(a, b - 1) for a, b in zip(SPANS, SPANS[1:])]


def from_vital_articles() -> list[str]:
    titles = vital_titles()
    batches = [titles[i : i + TITLES_PER_CALL] for i in range(0, len(titles), TITLES_PER_CALL)]

    def pick(batch: list[str]) -> list[str]:
        text = "\n".join(f"{i}. {t}" for i, t in enumerate(batch, 1))
        keep = ask(prompts.FILTER.format(titles=text), prompts.FILTER_SCHEMA, effort="low")["keep"]
        return [batch[i - 1] for i in keep if 1 <= i <= len(batch)]

    return sorted({t for _, got in ask_all(batches, pick, "vital articles") for t in got})


def from_regions() -> list[str]:
    return _by_region(prompts.REGION, "regions")


def from_changes() -> list[str]:
    """Slow changes, which a question about events never brings up."""
    return _by_region(prompts.CHANGES, "slow changes")


def from_ideas() -> list[str]:
    """Ideas, books and systems. Asked for apart, and by what they inspired: judged by the lives they
    touched themselves, no book would make a list. Their weight is worked out later, from the links."""
    return _by_region(prompts.IDEAS, "ideas")


FIELDS = [
    "sociology", "political science", "economics", "history", "anthropology", "psychology", "demography",
    "geography and urban studies", "media studies", "philosophy", "public health", "religious studies",
]  # fmt: skip
WORKS_SPANS = [(1750, 1899), (1900, 1949), (1950, 1979), (1980, 1999), (2000, 2026)]


def from_works() -> list[str]:
    """The changes that well-known books are about. This finds what people have noticed and argued for,
    without us having to name any of it."""
    asks = [(field, start, end) for field in FIELDS for start, end in WORKS_SPANS]

    def listed(q: tuple[str, int, int]) -> list[str]:
        field, start, end = q
        prompt = prompts.WORKS.format(field=field, start=start, end=end)
        return [item["change"] for item in ask(prompt, prompts.WORKS_SCHEMA)["items"]]

    return sorted({n for _, got in ask_all(asks, listed, "works") for n in got})


def _by_region(question: str, label: str) -> list[str]:
    asks = [(region, start, end) for region in REGIONS for start, end in spans()]

    def listed(q: tuple[str, int, int]) -> list[str]:
        region, start, end = q
        prompt = question.format(region=region, start=start, end=end)
        return [item["name"] for item in ask(prompt, prompts.REGION_SCHEMA)["items"]]

    return sorted({n for _, got in ask_all(asks, listed, label) for n in got})


def from_types() -> list[str]:
    """Inventions, laws and ideas get lost among wars when a region is asked for everything."""
    asks = [(kind, start, end) for kind in CLASS_OF for start, end in spans()]

    def listed(q: tuple[str, int, int]) -> list[str]:
        kind, start, end = q
        prompt = prompts.TOPIC.format(topic=kind, start=start, end=end)
        return [item["name"] for item in ask(prompt, prompts.REGION_SCHEMA)["items"]]

    return sorted({n for _, got in ask_all(asks, listed, "types") for n in got})


def seed_names() -> list[str]:
    vital, regional = from_vital_articles(), from_regions()
    print(f"  {len(vital)} from vital articles, {len(regional)} from regions", flush=True)
    typed = from_types()
    print(f"  {len(typed)} from types of event", flush=True)
    ideas = from_ideas()
    print(f"  {len(ideas)} ideas, books and systems", flush=True)
    changes = from_changes()
    print(f"  {len(changes)} slow changes", flush=True)
    works = from_works()
    print(f"  {len(works)} changes that well-known books are about", flush=True)
    return sorted({*vital, *regional, *typed, *ideas, *changes, *works})
