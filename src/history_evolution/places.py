"""Which of today's countries each event touched, to look at history from one place."""

from __future__ import annotations

from . import prompts
from .crawl import _by_number, _chunks
from .llm import ask, ask_all

# Today's countries (ISO 3166 codes) in the regions of the chart.
COUNTRIES = {
    "North America": "US CA GL",
    "Latin America": "MX GT BZ SV HN NI CR PA CU JM HT DO PR BS BB TT GY SR CO VE EC PE BO BR PY UY "
    "AR CL",
    "Europe": "GB IE FR BE NL LU DE CH AT IT MT ES PT DK NO SE FI IS EE LV LT PL CZ SK HU SI HR BA "
    "RS ME XK MK AL GR BG RO MD UA BY CY",
    "Russia and Central Asia": "RU KZ UZ TM KG TJ GE AM AZ",
    "Middle East and North Africa": "TR SY LB IL PS JO IQ IR KW SA BH QA AE OM YE EG LY TN DZ MA EH",
    "Sub-Saharan Africa": "MR ML NE TD SD SS ER ET DJ SO KE UG RW BI TZ SN GM GW GN SL LR CI GH TG "
    "BJ NG BF CM CF GQ GA CG CD AO ZM MW MZ ZW BW NA ZA LS SZ MG MU CV KM SC ST",
    "South Asia": "IN PK BD LK NP BT AF MV",
    "East Asia": "CN TW HK MO MN KP KR JP",
    "Southeast Asia and Pacific": "MM TH LA KH VN MY SG BN ID TL PH AU NZ PG FJ SB VU NC WS TO PF",
}
REGION_OF = {code: region for region, codes in COUNTRIES.items() for code in codes.split()}


def touched_countries(events: list[dict]) -> dict[str, dict[str, list[str]]]:
    """{event title: {main, also}} in codes of today's countries."""

    def locate(batch: list[dict]) -> list[tuple[dict, dict]]:
        items = "\n".join(
            f"{i}. {e['title']} ({e['start']} to {e['end'] or 'later'}, {e['region']}): "
            f"{e['description']}"
            for i, e in enumerate(batch, 1)
        )
        return _by_number(ask(prompts.PLACES.format(items=items), prompts.PLACES_SCHEMA), batch)

    out: dict[str, dict[str, list[str]]] = {}
    by_title = sorted(events, key=lambda e: e["title"])
    for size, label in ((8, "countries touched"), (1, "countries touched, again")):
        left = [e for e in by_title if e["title"] not in out]
        for _, got in ask_all(_chunks(left, size), locate, label):
            for e, r in got:
                main = [c for c in dict.fromkeys(r["main"]) if c in REGION_OF]
                also = [c for c in dict.fromkeys(r["also"]) if c in REGION_OF and c not in main]
                if main or also:
                    out[e["title"]] = {"main": main, "also": also}
    return out
