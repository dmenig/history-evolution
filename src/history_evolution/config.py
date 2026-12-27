"""What this version covers, and the numbers that decide which events get a bubble."""

from __future__ import annotations

from pathlib import Path

# Everything since farming began.
FIRST_YEAR, LAST_YEAR = -10000, 2026
STATE = Path("data/full/state.json")

# Share of humanity, in percent: people affected x intensity / everyone who lived during the event.
# The crawl explores everything above CRAWL_CUTOFF; finalize then keeps the top TARGET_EVENTS.
CRAWL_CUTOFF = 0.04

# These act mostly through what they inspire, so by their own size alone they would never be asked
# about. The crawl explores them whatever their size, as long as they were on the starting list or
# are linked to an event above the cutoff.
INSPIRING = {
    "religion or idea", "book or text", "election or change of power", "social movement",
    "social or economic system",
}  # fmt: skip
TARGET_EVENTS = 6000

# The biggest events get more care: their figures and causes are looked up on the web.
LOOKED_UP = 300

# A campaign inside a larger war gets its own bubble only if it reaches this by itself, or if it is
# among the events that led to the most: one in CAMPAIGN_RANK of the page. Otherwise the world wars
# would fill the picture with their own pieces.
CAMPAIGN_RANK = 2
CAMPAIGN_CUTOFF = 0.6

# A cause inherits this much of the impact of what it caused. "minor" passes on nothing,
# so importance fades at every step back in time and the crawl always ends.
INHERIT = {"major": 0.15, "mid": 0.03, "minor": 0.0}

# The published links carry a weight instead: how much less likely the consequence was without
# this cause, from 0 to 1. A cause then inherits INHERIT_MOST x weight squared, and a link that
# hardly changed the odds is dropped.
INHERIT_MOST = 0.15
MIN_WEIGHT = 0.05

REGIONS = [
    "North America",
    "Latin America",
    "Europe",
    "Russia and Central Asia",
    "Middle East and North Africa",
    "Sub-Saharan Africa",
    "South Asia",
    "East Asia",
    "Southeast Asia and Pacific",
    "Worldwide",
]
# The kinds the model chooses from, and the class each is shown as.
CLASS_OF = {
    "war": "war",
    "genocide or repression": "repression",
    "revolution or uprising": "uprising",
    "occupation or regime": "rule",
    "election or change of power": "rule",
    "epidemic": "calamity",
    "famine": "calamity",
    "natural disaster": "calamity",
    "economic crisis": "economy",
    "invention or discovery": "invention",
    "law or reform": "law",
    "treaty or new state": "treaty",
    "religion or idea": "ideas",
    "book or text": "ideas",
    "social or economic system": "ideas",
    "social movement": "society",
    "migration": "society",
    "slow change in how people live": "society",
    "economic change": "economy",
}

# World population, millions.
# Our World in Data, "Population" (HYDE, Gapminder, UN), CC BY 4.0, rounded.
POPULATION = {
    -10000: 4.5, -8000: 7.3, -6000: 13.3, -5000: 19.2, -4000: 28.9, -3000: 44.6, -2000: 72.7,
    -1000: 110.5, 0: 232.3, 200: 240.8, 500: 253.4, 600: 271.6, 800: 285.9, 1000: 323.5,
    1100: 397.9, 1200: 444.7, 1300: 456.2, 1400: 442.3, 1500: 503.1, 1600: 516.1, 1700: 595.5,
    1750: 753.3, 1800: 983.1, 1850: 1275.6, 1900: 1627.3, 1910: 1767.4, 1920: 1895.4,
    1930: 2071.8, 1940: 2292.0, 1950: 2493.1, 1960: 3015.5, 1970: 3694.7, 1980: 4447.6,
    1990: 5327.8, 2000: 6171.7, 2010: 7021.7, 2020: 7887.0, 2025: 8230.0, 2026: 8300.0,
}  # fmt: skip


# Births per year for 1,000 people alive: about 40 through most of history, falling since 1950.
BIRTHS = {-10000: 40, 1950: 37, 1970: 33, 1990: 26, 2010: 20, 2025: 16}

# An invention, a law or an idea often has no end date. It then counts everyone it touched for this
# long. One known to have lasted a while (a trade, a movement, an age) counts over its own years.
LASTING_YEARS = 100
LASTING_KINDS = {
    "invention or discovery", "law or reform", "religion or idea", "social movement",
    "economic change", "book or text", "social or economic system",
    "slow change in how people live",
}  # fmt: skip
NOW = 2026


def _between(table: dict[int, float], year: float) -> float:
    years = sorted(table)
    for a, b in zip(years, years[1:]):
        if year <= b:
            return table[a] + (year - a) / (b - a) * (table[b] - table[a])
    return table[years[-1]]


def world_population(year: float) -> float:
    if not min(POPULATION) <= year <= max(POPULATION) + 1:
        raise ValueError(f"No world population for {year}: extend POPULATION.")
    return 1e6 * _between(POPULATION, year)


def window(event: dict) -> tuple[float, float]:
    """The years over which an event counts the people it touched."""
    start = event["t0"]
    end = NOW if event["end"] == "" else event["t1"]
    if event["kind"] == "invention or discovery":
        end = start + LASTING_YEARS
    elif event["kind"] in LASTING_KINDS and (event["end"] == "" or end - start < 1):
        end = start + LASTING_YEARS
    return start, max(start, min(end, NOW))


def lived_during(start: float, end: float) -> float:
    """Everyone alive at some point between two dates: those there at the start, then the births.

    An event that lasts for centuries touches more people than are alive on any one day, so its
    share of humanity has to be a share of all of them.
    """
    total, year = world_population(start), start
    while year < end:
        step = min(10.0, end - year)
        middle = year + step / 2
        total += step * world_population(middle) * _between(BIRTHS, middle) / 1000
        year += step
    return total
