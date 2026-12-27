"""The starting list: curated Wikipedia articles, plus the biggest events region by region."""

from __future__ import annotations

from . import prompts
from .config import CLASS_OF, FIRST_YEAR, FULL, LAST_YEAR, REGIONS
from .llm import ask, ask_all
from .wiki import vital_titles

TITLES_PER_CALL = 200
REGION_SPAN = 15
# Longer spans where less is known. Each is asked for its biggest events, per region and per type.
FULL_SPANS = [
    -10000, -4000, -2000, -1000, -500, -250, 1, 250, 500, 700, 900, 1050, 1200, 1300, 1400, 1500,
    1560, 1620, 1680, 1740, 1780, 1810, 1840, 1865, 1890, 1905, 1914, 1925, 1939, 1950, 1965, 1980,
    1995, 2010, 2026,
]  # fmt: skip


def spans() -> list[tuple[int, int]]:
    if FULL:
        return [(a, b - 1) for a, b in zip(FULL_SPANS, FULL_SPANS[1:])]
    out = [(y, y + REGION_SPAN - 1) for y in range(FIRST_YEAR, LAST_YEAR, REGION_SPAN)]
    return [*out[:-1], (out[-1][0], LAST_YEAR)]


def from_vital_articles() -> list[str]:
    titles = vital_titles()
    batches = [titles[i : i + TITLES_PER_CALL] for i in range(0, len(titles), TITLES_PER_CALL)]

    def pick(batch: list[str]) -> list[str]:
        text = "\n".join(f"{i}. {t}" for i, t in enumerate(batch, 1))
        keep = ask(prompts.FILTER.format(titles=text), prompts.FILTER_SCHEMA, effort="low")["keep"]
        return [batch[i - 1] for i in keep if 1 <= i <= len(batch)]

    return sorted({t for _, got in ask_all(batches, pick, "vital articles") for t in got})


def from_regions() -> list[str]:
    asks = [(region, start, end) for region in REGIONS for start, end in spans()]

    def listed(q: tuple[str, int, int]) -> list[str]:
        region, start, end = q
        prompt = prompts.REGION.format(region=region, start=start, end=end)
        return [item["name"] for item in ask(prompt, prompts.REGION_SCHEMA)["items"]]

    return sorted({n for _, got in ask_all(asks, listed, "regions") for n in got})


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
    if not FULL:
        return sorted({*vital, *regional})
    typed = from_types()
    print(f"  {len(typed)} from types of event", flush=True)
    return sorted({*vital, *regional, *typed})
