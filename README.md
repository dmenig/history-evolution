# History evolution

A causal graph of the events that changed the most lives. It covers everything from the first farmers to today with about 6,000 events: zoom in to see the smaller ones. The reasoning behind it is in [PHILOSOPHY.md](PHILOSOPHY.md).

## Look at it

https://dmenig.github.io/history-evolution/

One type of event has its own address, such as [#law](https://dmenig.github.io/history-evolution/#law) or [#war+treaty](https://dmenig.github.io/history-evolution/#war+treaty). So does one place, such as [#@IN](https://dmenig.github.io/history-evolution/#@IN) for India, and both together, such as [#war@europe](https://dmenig.github.io/history-evolution/#war@europe).

Or open `docs/index.html` in a browser. It needs no server.

## Rebuild it

```bash
uv sync
curl -L --create-dirs -o data/cliopatria/cliopatria.geojson.zip \
  https://raw.githubusercontent.com/Seshat-Global-History-Databank/cliopatria/main/cliopatria.geojson.zip
curl -L -o data/land-110m.geojson \
  https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_110m_land.geojson

uv run python -m history_evolution.crawl      # find, score and link events
uv run python -m history_evolution.finalize   # check and weigh links, pick the biggest, colour, draw borders
uv run pytest
```

Both steps call Claude through the `claude` command and count towards your subscription. Answers are saved in `data/cache`, so a stopped run picks up where it left off, and rerunning costs nothing unless a question changed.

The first version, 1890–1950 with 150 events, is the tag `v1`. A full rebuild takes several hours and about 50,000 calls. `HISTORY_STOP_AT=0.8` stops it once 80% of your weekly limit is used. With `HISTORY_WAIT=1` it waits there, and goes on by itself when the limit resets or when you log in with another account.

The number of events and the cutoff are in `src/history_evolution/config.py`. The reference events that fix the scoring scale are in `prompts.py`.

## Credits

Borders: [Cliopatria](https://github.com/Seshat-Global-History-Databank/cliopatria) (Seshat Global History Databank), CC BY 4.0, simplified. Coastlines: Natural Earth. Event names: Wikipedia. Icons: [Lucide](https://lucide.dev), ISC licence.
