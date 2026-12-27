"""The starting list: curated Wikipedia articles, plus the biggest events region by region."""

from __future__ import annotations

from . import prompts
from .config import FIRST_YEAR, LAST_YEAR, REGIONS
from .llm import ask, ask_all
from .wiki import vital_titles

TITLES_PER_CALL = 200
REGION_SPAN = 15


def from_vital_articles() -> list[str]:
    titles = vital_titles()
    batches = [titles[i : i + TITLES_PER_CALL] for i in range(0, len(titles), TITLES_PER_CALL)]

    def pick(batch: list[str]) -> list[str]:
        text = "\n".join(f"{i}. {t}" for i, t in enumerate(batch, 1))
        keep = ask(prompts.FILTER.format(titles=text), prompts.FILTER_SCHEMA, effort="low")["keep"]
        return [batch[i - 1] for i in keep if 1 <= i <= len(batch)]

    return sorted({t for _, got in ask_all(batches, pick, "vital articles") for t in got})


def from_regions() -> list[str]:
    spans = [(y, y + REGION_SPAN - 1) for y in range(FIRST_YEAR, LAST_YEAR, REGION_SPAN)]
    spans[-1] = (spans[-1][0], LAST_YEAR)
    asks = [(region, start, end) for region in REGIONS for start, end in spans]

    def listed(q: tuple[str, int, int]) -> list[str]:
        region, start, end = q
        prompt = prompts.REGION.format(region=region, start=start, end=end)
        return [item["name"] for item in ask(prompt, prompts.REGION_SCHEMA)["items"]]

    return sorted({n for _, got in ask_all(asks, listed, "regions") for n in got})


def seed_names() -> list[str]:
    vital, regional = from_vital_articles(), from_regions()
    print(f"  {len(vital)} from vital articles, {len(regional)} from regions", flush=True)
    return sorted({*vital, *regional})
