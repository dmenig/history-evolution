"""What this version covers, and the numbers that decide which events get a bubble."""

from __future__ import annotations

FIRST_YEAR, LAST_YEAR = 1890, 1950
TARGET_EVENTS = 150

# Looking at one class only leaves room to go deeper: each class is filled up to this many events,
# as long as they reach the floor (in percent of humanity, like the cutoffs below).
LENS_EVENTS = 40
LENS_FLOOR = 0.005

# Share of humanity, in percent: people affected x intensity / people alive.
# The crawl explores everything above CRAWL_CUTOFF; finalize then keeps the top TARGET_EVENTS.
CRAWL_CUTOFF = 0.11

# A campaign inside a larger war must reach this by itself to get its own bubble. Otherwise the
# world wars would fill the picture with their own pieces.
CAMPAIGN_CUTOFF = 0.6

# A cause inherits this much of the impact of what it caused. "minor" passes on nothing,
# so importance fades at every step back in time and the crawl always ends.
INHERIT = {"major": 0.15, "mid": 0.03, "minor": 0.0}

# The published links carry a weight instead: how much less likely the consequence was without
# this cause, from 0 to 1. A cause then inherits INHERIT_MOST x weight squared, and a link that
# hardly changed the odds is dropped.
INHERIT_MOST = 0.15
MIN_WEIGHT = 0.1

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
    "epidemic": "calamity",
    "famine": "calamity",
    "natural disaster": "calamity",
    "economic crisis": "economy",
    "invention or discovery": "invention",
    "law or reform": "law",
    "treaty or new state": "treaty",
    "religion or idea": "ideas",
    "social movement": "ideas",
    "migration": "ideas",
    "economic change": "economy",
}

# Mid-year world population, millions (UN and US Census Bureau historical estimates, rounded).
POPULATION = {1850: 1260, 1900: 1650, 1910: 1750, 1920: 1860, 1930: 2070, 1940: 2300, 1950: 2500}


def world_population(year: float) -> float:
    years = sorted(POPULATION)
    if not years[0] <= year <= years[-1] + 1:
        raise ValueError(f"No world population for {year}: extend POPULATION.")
    for a, b in zip(years, years[1:]):
        if year <= b:
            t = (year - a) / (b - a)
            return 1e6 * (POPULATION[a] + t * (POPULATION[b] - POPULATION[a]))
    return 1e6 * POPULATION[years[-1]]
