"""Wikipedia access: candidate titles, and turning any name into one canonical article.

Redirects do the de-duplication: "3 June Plan" and "Mountbatten Plan" reach the same page.
"""

from __future__ import annotations

import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://en.wikipedia.org/w/api.php"
HEADERS = {"User-Agent": "history-evolution/0.1"}
CACHE = Path("data/cache")
PER_REQUEST = 50  # the most Wikipedia allows; it throttles many small requests
LIST_PREFIX = "Vital articles/Level 5/"
VITAL_TOPICS = (
    "History",
    "Technology",
    "Philosophy and religion",
    "Society and social sciences",
    "Biology and health sciences/Health",
)


_turn = threading.Lock()


def api(**params: str) -> dict:
    """One request at a time, waiting as long as Wikipedia asks when it throttles."""
    with _turn:
        return _api(params)


def _api(params: dict[str, str]) -> dict:
    params |= {"format": "json", "formatversion": "2", "maxlag": "5"}
    url = API + "?" + urllib.parse.urlencode(params)
    for attempt in range(10):
        try:
            with urllib.request.urlopen(
                urllib.request.Request(url, headers=HEADERS), timeout=30
            ) as r:
                data = json.load(r)
            if data.get("error", {}).get("code") != "maxlag":
                time.sleep(1)
                return data
            wait = 5
        except urllib.error.HTTPError as exc:
            if exc.code not in (429, 500, 502, 503, 504):
                raise
            wait = int(exc.headers.get("retry-after") or 2**attempt) + 1
            print(f"  [wikipedia] asked us to wait {wait}s", flush=True)
        except (urllib.error.URLError, TimeoutError):
            wait = 2**attempt
        time.sleep(wait)
    raise RuntimeError(f"Wikipedia kept refusing: {params}")


def vital_titles() -> list[str]:
    """Titles on Wikipedia's curated 'vital' lists, for the topics where events live."""
    cache = CACHE / "vital_titles.json"
    if not cache.exists():
        found: dict[str, list[str]] = {}
        cont: dict[str, str] = {}
        while True:
            data = api(
                action="query",
                generator="allpages",
                gapnamespace="4",
                gapprefix=LIST_PREFIX,
                gapfilterredir="nonredirects",
                gaplimit="50",
                prop="revisions",
                rvprop="content",
                rvslots="main",
                **cont,
            )
            for page in data["query"]["pages"]:
                topic = page["title"].split("Level 5/")[1]
                if topic.startswith(VITAL_TOPICS) and "revisions" in page:
                    text = page["revisions"][0]["slots"]["main"]["content"]
                    found[topic] = re.findall(r"^[#*:]+.*?\[\[([^\]|#]+)", text, re.M)
            if "continue" not in data:
                break
            cont = data["continue"]
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(found, ensure_ascii=False, indent=1))
    found = json.loads(cache.read_text())
    chosen = [titles for topic, titles in found.items() if topic.startswith(VITAL_TOPICS)]
    return sorted({t for titles in chosen for t in titles if ":" not in t[:12]})


def _resolve_batch(names: list[str]) -> dict[str, dict | None]:
    data = api(
        action="query",
        titles="|".join(names),
        redirects="1",
        prop="pageprops",
        ppprop="disambiguation|wikibase_item|wikibase-shortdesc",
    )["query"]
    hop = {h["from"]: h["to"] for k in ("normalized", "redirects") for h in data.get(k, [])}
    pages = {p["title"]: p for p in data.get("pages", [])}
    out: dict[str, dict | None] = {}
    for name in names:
        title, seen = name, set()
        while title in hop and title not in seen:
            seen.add(title)
            title = hop[title]
        page = pages.get(title)
        props = (page or {}).get("pageprops", {})
        if not page or page.get("missing") or page.get("invalid") or "disambiguation" in props:
            out[name] = None
        else:
            out[name] = {
                "title": title,
                "qid": props.get("wikibase_item"),
                "about": props.get("wikibase-shortdesc", ""),
            }
    return out


class Resolver:
    """name -> article (title, short description), remembered on disk."""

    def __init__(self, path: Path = CACHE / "resolved.json") -> None:
        self.path = path
        self.known: dict[str, dict | None] = json.loads(path.read_text()) if path.exists() else {}
        # Articles found to be one event with another. Never saved: the next run decides afresh.
        self.same: dict[str, str] = {}

    def get(self, name: str) -> dict | None:
        page = self.known.get(name)
        while page and page["title"] in self.same:
            page = page | {"title": self.same[page["title"]]}
        return page

    def resolve(self, names: list[str]) -> dict[str, dict | None]:
        clean = {n: " ".join(n.replace("|", " ").replace("_", " ").split()) for n in names}
        todo = sorted({c for c in clean.values() if c and c not in self.known})
        for i in range(0, len(todo), PER_REQUEST):
            self.known.update(_resolve_batch(todo[i : i + PER_REQUEST]))
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.known, ensure_ascii=False, indent=1))
        return {n: self.get(c) for n, c in clean.items()}
