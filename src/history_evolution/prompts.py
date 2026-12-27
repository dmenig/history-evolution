from __future__ import annotations

from .config import CLASS_OF, FIRST_YEAR, FULL, LAST_YEAR, REGIONS

STR, INT, NUM, BOOL = ({"type": t} for t in ("string", "integer", "number", "boolean"))
STRENGTH = {"enum": ["minor", "mid", "major"]}


def obj(**props: dict) -> dict:
    return {
        "type": "object",
        "properties": props,
        "required": list(props),
        "additionalProperties": False,
    }


def rows(**props: dict) -> dict:
    return obj(items={"type": "array", "items": obj(**props)})


NUMBERS = {"type": "array", "items": INT}
WINDOW = f"{FIRST_YEAR}-{LAST_YEAR}"

# What only matters once history goes back further than the last two centuries.
SMALL_WORLD = " (or, before 1500, one person in a thousand alive at the time)" if FULL else ""
MINUS = "\n- Years BCE are negative, in the same form: -0221, -3100, -10000." if FULL else ""
FILTER_SCHEMA = obj(keep=NUMBERS)
FILTER = f"""Below are numbered Wikipedia article titles. Return the numbers of those that are:
- a datable event or change (war, epidemic, famine, disaster, invention, law, treaty, revolution,
  movement, mass migration, economic shock, founding of a religion or state), AND
- began between {FIRST_YEAR} and {LAST_YEAR}, AND
- directly changed the lives of at least about 300,000 people{SMALL_WORLD}, anywhere in the world.
For an invention, use the year it was invented or first put to use. Leave out people, places, states
as such, organisations, periods, concepts, academic fields and "History of ..." overviews.

{{titles}}"""

REGION_SCHEMA = rows(name=STR, year=INT)
TOPIC = """List the events of this type that began between {start} and {end} and directly changed the most
lives, anywhere in the world: {topic}. Up to 25, biggest first, counting people affected times how hard it hit
them. Look at every continent. Name each as its English Wikipedia article is titled. Years BCE are negative."""
REGION = """List the events that began between {start} and {end} and directly changed the most lives in
this region: {region}. Up to 20, biggest first, counting people affected times how hard it hit them.
Use a broad idea of event: wars, repression, epidemics, famines, disasters, laws and reforms, inventions
taken up there, migrations, economic shocks, new states, religious and social movements. Name each as
its English Wikipedia article is titled."""

DESCRIBE_SCHEMA = rows(
    n=INT,
    is_event=BOOL,
    label=STR,
    start=STR,
    end=STR,
    kind={"enum": list(CLASS_OF)},
    region={"enum": REGIONS},
    part_of=STR,
    description=STR,
)
DESCRIBE = """For each numbered Wikipedia article, describe the event it covers.

- is_event: use a BROAD idea of event: any datable change in people's lives. When the article is about a
  thing that arrived and changed lives (an invention, drug, vaccine, crop, law, policy, public programme,
  system of camps or segregation, colonial rule or occupation, regime, religion, movement), the event is its
  start or first wide use: answer true, and describe that. False only for a person, a place, an ethnic
  group, an organisation or party as such, a state with no particular change, a field of study, or a list or
  "History of ..." overview.
- label: the event's name for a chart, at most 32 characters, sentence case, clear on its own.
- start, end: YYYY, YYYY-MM or YYYY-MM-DD, as precise as is firmly known. For an invention, idea or
  law, end = start. end = "" only if still going on.{minus}
- region: where most of the people directly affected lived; "Worldwide" only if several continents were
  hit about equally.
- part_of: the title of the ONE larger event this is a component of (a battle -> its war), otherwise "".
  Being caused by something is not being part of it.
- description: one or two plain sentences, at most 230 characters: what happened and to whom.

{items}"""

SCORE_SCHEMA = rows(n=INT, people=NUM, intensity=NUM)
SCORE = """Estimate how many people each event directly affected, and how hard.

people = the number of different people whose own life was changed by the event itself, over the years given
for it. These years cover the whole event, or the first century of an invention, a law or an idea, so
count everyone it touched over that time, including people born meanwhile. Never exceed the number of people
who lived during those years, which is given too.

DIRECT effects only. When the event acted through another event (a war it triggered, a famine or a revolt that
followed, an empire, a movement or an invention it made possible), the people touched by that other event
are NOT counted here: they are counted there, and the link between the two is kept elsewhere. Ask of each
person: did this event itself reach them? Fame and historical importance do not count.
A change of regime, ruler, law or borders does reach everyone who lived under it, most of them lightly.

intensity = average change in life per person counted, 0 to 100: 1 a small inconvenience, 5 a noticeable
change in daily life, 15 a lasting change in work, rights or income, 35 livelihood or security badly
damaged, 60 displacement, imprisonment or loss of close family, 100 death.
Intensity is an AVERAGE: when many people are lightly touched and few are killed, it is low.

Reference events, to keep the scale fixed:
- World War I: people 800,000,000, intensity 30
- 1918 influenza pandemic: people 600,000,000, intensity 18
- Black Death (first wave): people 200,000,000, intensity 50
- Atlantic slave trade (1526-1867): people 40,000,000, intensity 75 (the enslaved, and the communities raided)
- Partition of India: people 60,000,000, intensity 45
- Haber process (first century): people 4,000,000,000, intensity 10 (those fed by its fertiliser)
- Printing press (first century): people 60,000,000, intensity 6 (readers, and those read to; NOT the
  Reformation)
- Women's suffrage in the United States (first century): people 200,000,000, intensity 6
- Qin unification of China: people 30,000,000, intensity 15
- 1923 Great Kanto earthquake: people 4,000,000, intensity 45
- Assassination of Franz Ferdinand: people 5,000, intensity 20 (NOT the war)
- Sinking of the Titanic: people 12,000, intensity 75

{items}"""

FACTS_SCHEMA = obj(facts=STR, url=STR)
TOLL = """the dead; the displaced, jailed or ruined; the people who lived where it struck."""
REACH = """the population of the country or lands where it changed how people lived, were ruled or could work,
  then; how many of them it applied to, or how many used it, for as long as it lasted (up to a century for an
  invention, a law or an idea). Those who fought, marched or voted come second."""
FACTS = """Find the figures that show how many people this event directly touched, and how hard:

{item}

Search the web and read a page or two. Wikipedia is fine, a historian's or an official count is better.
- facts: at most 300 characters, plain sentences for readers. Give the figures that exist among: {wanted}
  Say who gives each. Only what you found: no estimate of your own, no "I", no web address. When no figure exists,
  say so.
- url: the page where the main figure is."""

SCORE_WITH_FACTS = """

"Found online" gives figures for the event. Use them, with care: they often count only the dead or those who
took part. Count everyone whose own life the event changed, as broadly as the reference events do: when a
regime falls, those who lived under it. But a treaty, an alliance or a signature is not the war or the
growth that came later, and someone whose life went on as before does not count.
Often only part of the picture was found: one city, one country, the first months, or no count at all. That is
not the total. Then go by what you know of how far the event reached, above all for inventions and medicines."""

LINK = obj(name=STR, year=INT, strength=STRENGTH, why=STR)
EXPAND_SCHEMA = obj(
    parents={"type": "array", "items": LINK}, children={"type": "array", "items": LINK}
)
EXPAND = """Event: {label} (Wikipedia: "{title}"), {dates}. {description}

parents: up to 6 events that directly caused it or made it possible. One step back only.
children: up to 8 events that it directly caused or made possible. One step forward only.

Rules
- Each must be a specific, datable event that itself changed many lives or was a decisive trigger. Never a
  person, a state, an institution, a condition or a period.
- Look beyond politics and beyond the country: ideas, inventions, disease, trade, migration, reforms.
- NEVER list a component of the event (its battles, phases, sub-campaigns) or the larger event it belongs to.
  A part is not a consequence.
- A parent starts before the event it causes; a child starts after its cause started.
- name: exactly as its English Wikipedia article is titled. year: when it started.{minus}
- strength: major = without it, the other event would not have happened or would be unrecognisable;
  mid = clearly shaped it; minor = contributed.
- why: one plain sentence, at most 160 characters, saying HOW the one led to the other.
- Omit weak or disputed links. A few solid ones beat many."""

TITLES_SCHEMA = rows(n=INT, titles={"type": "array", "items": STR})
TITLES = """None of these events has an English Wikipedia article under exactly this name. For each, give up to 3
titles under which Wikipedia most likely covers the very same event, best first. Give none if it probably has
no article of its own.

{items}"""

PICK = obj(n=INT, strength=STRENGTH, why=STR)
CONNECT_SCHEMA = obj(
    parents={"type": "array", "items": PICK}, children={"type": "array", "items": PICK}
)
CONNECT = """Here is a list of events:
{listing}

Take this one: {title} ({dates}). {description}

From the list only, by number:
parents: the events that directly caused it or made it possible (at most 6).
children: the events it directly caused or made possible (at most 8).

Rules
- Direct links only: leave out an event that acted only through another one on the list.
- NEVER pick a component of the event or the larger event it belongs to. A part is not a consequence.
- A cause starts before what it causes.
- strength: major = without it, the other would not have happened or would be unrecognisable;
  mid = clearly shaped it; minor = contributed.
- why: one plain sentence, at most 160 characters, saying HOW the one led to the other.
- Only links historians broadly accept. Return empty lists rather than stretch."""

SAME_SCHEMA = rows(keep=INT, drop=INT)
SAME = """These events may include the same happening listed twice, under two names or two ways of framing it
(a civil war and "the revolution" fought as that war; a conference and the agreement it signed; a series of
plans and its first plan; a surrender and the day that marks it). List such pairs only: keep = the
number of the better known, more specific one; drop = the other. A part and its whole, a cause and its
consequence, or two events of the same kind are NOT the same. Most lists have none or very few.

{items}"""

MATCH_SCHEMA = rows(n=INT, choice=INT)
MATCH = """Each numbered event has no Wikipedia article under that exact name. Pick the candidate article that is
about the very same event, by its number. Answer 0 when none is: a related topic, a broader period, a person
or a place is NOT the same event.

{items}"""

VERIFY_SCHEMA = rows(n=INT, verdict={"enum": ["cause", "part", "none"]}, strength=STRENGTH)
VERIFY = """For each numbered pair, judge whether A directly led to B.

verdict: "cause" = historians broadly accept that A directly caused B, triggered it or made it possible.
"part" = one is a component of the other (a battle of a war, a phase of a campaign). "none" = coincidence,
an indirect link through other events, wrong order, or disputed.
strength (for "cause"): major = without A, B would not have happened or would be unrecognisable;
mid = clearly shaped B; minor = contributed.
Be strict: a wrong link is worse than a missing one.

{items}"""

WITHOUT_SCHEMA = rows(n=INT, anyway=NUM)
WITHOUT = """B = {title} ({start}): {description}

Each numbered event is one of the causes of B. For each, imagine that this one event never happened and that
everything before it stayed the same. How likely is it that B, or something of the same kind and similar
scale, would STILL have happened, at about the same time (within 5 years for a sudden event, 10 for a slow
one)?

anyway = that probability, 0 to 100. 0: B was impossible or meaningless without it. 25: B probably needed it.
50: a coin toss. 75: B was coming anyway, and this only helped or sped it up. 95: it made almost no difference.
- Judge each cause alone, all the other causes still being there. They need not add up to 100.
- Look for what could have taken its place: other triggers, pressures already building, others working on it.
- A spark in a tense situation is often replaceable. A thing B is made from, or a response to, is not.
- Use the whole scale, and any whole number.

{items}"""

CAUSES_SCHEMA = obj(
    notes=STR,
    missing={"type": "array", "items": obj(name=STR, year=INT, strength=STRENGTH, why=STR)},
    url=STR,
)
CAUSES = """Find what historians say caused this event:

{item}

Causes already listed: {listed}

Search the web and read a page or two: a "Causes" or "Background" section, an encyclopedia, a historian's
review.
- notes: at most 400 characters, plain sentences for readers. Which causes historians hold essential, which
  they call secondary or a mere trigger, and where they disagree. Name who says it. Only what you found: no
  opinion of your own, no "I", and nothing about a cause you found no view on.
- missing: up to 3 specific, datable events that historians name as a main cause and that are not listed,
  under their English Wikipedia title. Never a part of the event, a condition, a person or a period. Often none.
  strength: major = without it, the event would not have happened; mid = clearly shaped it; minor = contributed.
  why: one plain sentence, at most 160 characters, saying HOW it led to the event.
- url: the page that helped most."""

WEIGH_WITH_NOTES = """

What historians say, found online: {notes}
Use it where it bears on the question. It is one source among others, and its silence on a cause proves
nothing."""

MAP_SCHEMA = rows(n=INT, main=NUMBERS, also=NUMBERS)
MAP = """These states and territories existed in {year}:
{states}

For each numbered event, give the numbers of the states whose people were directly affected at the time.
main = hit hardest, or where it mostly took place. also = clearly affected too. Colonies are separate entries:
name them when their people were affected. Use broad entries (such as "British Africa") when that is the only
one covering the place. Leave both empty rather than guess.

{items}"""

CODES = {"type": "array", "items": STR}
PLACES_SCHEMA = rows(n=INT, main=CODES, also=CODES)
PLACES = """For each numbered event, say in which of TODAY'S countries people were directly affected at the time.
Use two-letter ISO 3166 codes (GB for the United Kingdom, XK for Kosovo).

main = where most of the people affected lived or it hit hardest. also = where people were clearly affected
too, in numbers that matter.
- Go by where people lived, in today's borders: an event across the British Raj gives IN, PK and BD, but one
  in Bengal gives BD and IN only; one in Austrian Galicia gives PL and UA, not AT.
- A country that only decided, signed or paid from afar is left out, unless its own people's lives changed.
- For an event that touched the whole world, main = the countries hit hardest (up to 15), also = every other
  country clearly affected (up to 60).

{items}"""

# Filled in here, so that the text of the 1890-1950 edition, and its saved answers, stay the same.
DESCRIBE = DESCRIBE.replace("{minus}", MINUS)
EXPAND = EXPAND.replace("{minus}", MINUS)
