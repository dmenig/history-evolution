"""Borders of the time, from Cliopatria (CC BY 4.0), and which states each event touched."""

from __future__ import annotations

import json
import zipfile
from functools import cache
from pathlib import Path

from shapely.geometry import box, mapping, shape
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

from . import prompts
from .config import FIRST_YEAR, LAST_YEAR
from .crawl import _by_number, _chunks
from .llm import ask, ask_all

ZIP = Path("data/cliopatria/cliopatria.geojson.zip")
LAND = Path("data/land-110m.geojson")
OUT = Path("docs/borders")
SIMPLIFY_DEG = 0.2

# Cliopatria's group names for scattered colonies are unclear on their own.
PLAIN_NAME = {
    "British Colonial Empire": "Other British dominions and colonies",
    "British Empire": "British Mediterranean and Aden",
    "Portuguese Colonies": "Portuguese colonies",
    "Rattanakosin Kingdom": "Siam",
    "Qajar Dynasty": "Persia (Qajar)",
    "Pahlavi Dynasty": "Iran (Pahlavi)",
    "Joseon": "Korea (Joseon)",
    "Sharifian Empire": "Morocco",
    "Éire": "Ireland",
}


@cache
def _rows() -> list[dict]:
    with zipfile.ZipFile(ZIP) as z, z.open("cliopatria.geojson") as f:
        features = json.load(f)["features"]
    return [
        f
        for f in features
        if f["properties"]["FromYear"] <= LAST_YEAR
        and f["properties"]["ToYear"] >= FIRST_YEAR
        # Names in parentheses are whole empires, drawn on top of their own members.
        and not f["properties"]["Name"].startswith("(")
    ]


def states_in(year: int) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for f in _rows():
        p = f["properties"]
        if p["FromYear"] <= year <= p["ToYear"]:
            out[PLAIN_NAME.get(p["Name"], p["Name"])] = f["geometry"]
    return dict(sorted(out.items()))


def affected_states(events: list[dict]) -> dict[str, dict]:
    """{event title: {year, main, also}}, choosing only among states that existed that year."""
    by_year: dict[int, list[dict]] = {}
    for e in events:
        by_year.setdefault(int(e["t0"]), []).append(e)
    jobs = [(year, part) for year, evs in sorted(by_year.items()) for part in _chunks(evs, 8)]
    names = {year: list(states_in(year)) for year in by_year}

    def locate(job: tuple[int, list[dict]]) -> list[tuple[dict, dict]]:
        year, batch = job
        prompt = prompts.MAP.format(
            year=year,
            states="\n".join(f"{i}. {n}" for i, n in enumerate(names[year], 1)),
            items="\n".join(
                f"{i}. {e['title']} ({e['start']}, {e['region']}): {e['description']}"
                for i, e in enumerate(batch, 1)
            ),
        )
        return _by_number(ask(prompt, prompts.MAP_SCHEMA), batch)

    out: dict[str, dict] = {}

    def collect(jobs: list[tuple[int, list[dict]]], label: str) -> None:
        for (year, _), got in ask_all(jobs, locate, label):
            known = names[year]
            for e, r in got:
                main = [known[i - 1] for i in r["main"] if 1 <= i <= len(known)]
                also = [known[i - 1] for i in r["also"] if 1 <= i <= len(known)]
                also = [s for s in also if s not in main]
                if main or also:
                    out[e["title"]] = {"year": year, "main": main, "also": also}

    collect(jobs, "states touched")
    # An event sometimes gets lost in a group: ask again for it alone.
    alone = [(int(e["t0"]), [e]) for e in events if e["title"] not in out]
    collect(alone, "states touched, again")
    return out


def _slim(geometry: dict) -> dict | None:
    """Simplified, rounded, and wound the way d3 expects (exterior rings clockwise)."""
    geom = shape(geometry).simplify(SIMPLIFY_DEG).buffer(0)
    polygons = [p for p in getattr(geom, "geoms", [geom]) if p.geom_type == "Polygon"]
    if not polygons:
        return None
    biggest = max(p.area for p in polygons)
    polygons = [p for p in polygons if p.area > 0.02 or p.area == biggest]
    rings = [
        [[[round(x, 1), round(y, 1)] for x, y in ring] for ring in mapping(p)["coordinates"]]
        for p in (orient(p, sign=-1.0) for p in polygons)
    ]
    return {"type": "MultiPolygon", "coordinates": rings}


def write_year_files(years: set[int]) -> None:
    """One small script per year, loaded only when an event of that year is opened."""
    OUT.mkdir(parents=True, exist_ok=True)
    land = unary_union(
        [shape(f["geometry"]).buffer(0) for f in json.loads(LAND.read_text())["features"]]
    )
    _write("land", _slim(mapping(land.intersection(box(-180, -57, 180, 84)))))  # no Antarctica
    for year in sorted(years):
        slim = {name: _slim(geometry) for name, geometry in states_in(year).items()}
        _write(str(year), {name: g for name, g in slim.items() if g})


def _write(name: str, data: object) -> None:
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    (OUT / f"{name}.js").write_text(f'window.BORDERS["{name}"] = {text};\n')
