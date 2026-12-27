# History evolution

A causal graph of the events that changed the most lives. This first version covers 1890–1950 with about 150 events. The reasoning behind it is in [PHILOSOPHY.md](PHILOSOPHY.md).

## Look at it

https://dmenig.github.io/history-evolution/

Or open `docs/index.html` in a browser. It needs no server.

## Rebuild it

```bash
uv sync
curl -L --create-dirs -o data/cliopatria/cliopatria.geojson.zip \
  https://raw.githubusercontent.com/Seshat-Global-History-Databank/cliopatria/main/cliopatria.geojson.zip
curl -L -o data/land-110m.geojson \
  https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_110m_land.geojson

uv run python -m history_evolution.crawl      # find, score and link events
uv run python -m history_evolution.finalize   # check links, pick the biggest, draw borders
uv run pytest
```

Both steps call Claude through the `claude` command and count towards your subscription. Answers are saved in `data/cache`, so a stopped run picks up where it left off, and rerunning costs nothing unless a question changed.

The period, the number of events and the cutoff are in `src/history_evolution/config.py`. The reference events that fix the scoring scale are in `prompts.py`.

## Credits

Borders: [Cliopatria](https://github.com/Seshat-Global-History-Databank/cliopatria) (Seshat Global History Databank), CC BY 4.0, simplified. Coastlines: Natural Earth. Event names: Wikipedia. Icons: [Lucide](https://lucide.dev), ISC licence.
