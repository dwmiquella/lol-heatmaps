# LoL Heatmaps

Where do you actually spend your games on Summoner's Rift, and where do you die? This
Streamlit app pulls your recent League of Legends matches from the Riot API and draws
heatmaps of positions, kills, deaths and assists. It can also compare one champion and role
against a reference built from high-elo matches.

![Position heatmap generated from the fictional demo matches](docs/demo-heatmap.png)

**Try it without an API key:** run the app and click **Explore demo**. The demo contains 12
fictional, generated matches with no real player data.

## Features

- **Interactive heatmaps** for position density, kills, deaths and assists, filterable by
  champion, role, result, side and game-time window. Hover for coordinates and zone shares, and
  switch on landmarks or exact event markers.
- **Side normalization:** red-side games are reflected onto blue side, so both halves of your
  match history land on one map and top lane stays top lane.
- **Reference comparison:** your map, the reference map on a shared color scale, and a
  difference map, for the same champion, role, queue and time window.
- **Key takeaways:** plain-English location and statistic differences that are larger than
  sampling noise.
- **Matchup:** your wins against your losses, or two players loaded in the same session.
- **Macro:** where you were in the minute before dragons, Barons, Heralds, Voidgrubs and turrets fell.
- **Full-game statistics:** win rate, KDA, CS/min, vision/min and kill participation, with deltas
  against the reference for the same champion, role and queue.
- **Exports:** a self-contained HTML match report, heatmaps as PNG, champion statistics as CSV.
- **Bookmarkable settings:** server, queue, match count, view and landmarks live in the page address.
- **Resilient data collection:** cached API responses, retries that respect Riot's
  `Retry-After`, and partial results kept if a request fails mid-collection.

## How it works

```mermaid
flowchart LR
    A[Riot ID + server] --> B[riot_client.py<br/>throttled requests, retries]
    B --> C[cache.py<br/>slim JSON on disk]
    C --> D[analysis.py<br/>filter games, extract points]
    D --> E[plots.py<br/>2D histogram → Gaussian blur → normalize]
    R[(data/benchmark.npz<br/>prebuilt reference)] --> E
    E --> F[app.py<br/>Streamlit UI]
```

1. **Collect:** resolve the Riot ID to a PUUID, list recent match IDs, then fetch each
   match and its timeline. Non-Summoner's Rift games and games under five minutes are skipped.
2. **Slim and cache:** only the fields the app uses are stored (participant stats,
   per-minute positions, champion kills, objective takedowns), so repeat searches are fast and the cache stays small.
3. **Bin and smooth:** points are binned into a 100×100 grid over the map, blurred with a
   Gaussian filter and normalized to sum to 1. A cell's color is its *share* of the selected
   samples, which lets a 10-game history and a 2,000-game reference sit on one scale.
4. **Compare:** the difference map is `you − reference`. Orange means relatively more activity
   there and blue means less. It shows a difference in where you play, not whether you play better or worse.

## Run locally

Requires **Python 3.12**.

```bash
git clone https://github.com/dwmiquella/lol-heatmaps.git
cd lol-heatmaps
python -m venv .venv
source .venv/bin/activate          # Windows: .\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Streamlit prints a local URL, normally `http://localhost:8501`. If PowerShell blocks
activation, call `.\.venv\Scripts\python.exe` directly instead of `python`.

### Using your own matches

1. Get a development key at <https://developer.riotgames.com> (it expires every 24 hours).
2. Paste the key into the app. On your own computer you can tick **Remember this key**, which
   saves it to `.env` once Riot accepts it. The option is hidden on hosted deployments.
   You can also copy `.env.example` to `.env` and set `RIOT_API_KEY` yourself.
3. Enter your Riot ID (`Name#TAG`), server, queue and match count, then click **Analyze player**.

A first, uncached search can take several minutes because requests are spaced to stay
inside the development key's rate limit.

| Setting | Purpose | Default |
| --- | --- | --- |
| `RIOT_API_KEY` | Riot API key, read from the environment, `.env`, or `.streamlit/secrets.toml` | none |
| `LOLHEAT_CACHE` | Directory for cached API responses | `cache/` |
| `RIOT_MIN_INTERVAL` | Minimum seconds between requests per client | `1.25` |

## Reading the maps honestly

- Riot timelines record a position about **once per minute**. The default map uses only
  those samples. Optional interpolation draws straight lines between them, which can cross
  walls and cannot represent recalls or teleports.
- Longer games contribute more position samples, and repeated games from one player are not
  independent. Treat small samples as exploratory.
- Macro uses the last recorded position in the 60 seconds before a takedown. It does not track
  spawn timers, and fights without a recent sample are left out.
- Zones and landmarks are approximate outlines, not Riot's exact geometry.
- Statistics always describe full games; the time window changes only the maps.

## The reference dataset

`data/benchmark.npz` stores pre-binned grids per champion and role, built offline by
`build_benchmark.py` on 2026-10-03 from 2,960 ranked solo matches (patches 16.18–16.19).
Matches were sampled from the match histories of Master+ accounts, and **every participant in
those matches** was counted. Not every participant is a verified Master+ player. This bundle
used interpolated positions, so comparisons interpolate your games too, which keeps both
sides built the same way.

The bundled reference also rotated red side by 180 degrees. That swaps top and bottom lane, so
comparisons against it merge those zones (side lanes, river, epic pits). `build_benchmark.py` now
uses the lane-preserving reflection; rebuild the bundle to compare top and bottom separately.

Rebuild it with your own key:

```bash
python build_benchmark.py --platform na1 --platform euw1 --platform kr --matches 2000
```

Useful flags: `--top-only` counts only the sampled apex-tier accounts, `--tiers challenger,grandmaster`
narrows sampling, and `--queue`, `--players`, `--per-player` and `--min-games` control the sample.
Run `python build_benchmark.py --help` for the full list. New bundles record patch counts,
regions, sampling parameters and unique-player counts in their metadata.

## Project structure

| Path | Responsibility |
| --- | --- |
| `app.py` | Streamlit UI: forms, session state, filters, chart caching |
| `heatmap/riot_client.py` | Riot API requests, rate limiting, retries, match collection |
| `heatmap/cache.py` | Slimming API payloads, atomic disk cache, corrupt-file recovery |
| `heatmap/analysis.py` | Game filtering, statistics, point extraction, time windows |
| `heatmap/plots.py` | Density grids, static PNG figures, shared color scales |
| `heatmap/interactive.py` | Interactive maps, landmarks and event markers |
| `heatmap/zones.py` | Map zones and landmark coordinates |
| `heatmap/insights.py` | Plain-English takeaways |
| `heatmap/report.py` | HTML match report |
| `heatmap/keys.py` | Saving a key to a local `.env` |
| `heatmap/benchmark.py` | Loading the reference bundle, matched reference statistics |
| `heatmap/demo.py` | Deterministic fictional demo data |
| `build_benchmark.py` | Offline reference builder (CLI) |
| `lolheat.py` | Backward-compatible imports for older scripts |

## Development

```bash
python -m pip install -r requirements-dev.txt
python -m ruff check .
python -m ruff format --check .
python -m pytest -q
```

GitHub Actions runs the same checks on every push and pull request. Dependencies are pinned
with pip-tools: edit `requirements.in` / `requirements-dev.in`, then regenerate:

```bash
python -m piptools compile --strip-extras -o requirements.txt requirements.in
python -m piptools compile --strip-extras -o requirements-dev.txt requirements-dev.in
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for conventions.

## Limitations and next steps

- Designed for local or small-scale use. A public multi-user deployment would need a shared
  rate limiter or job queue, because the current spacing is per client, not a global quota.
- Position data is coarse (one sample per minute), so routes and jungle pathing can't be
  reconstructed reliably.
- The comparison is descriptive. It does not control for patch, region, rank at match time
  or game length.
- Possible next steps: a hosted demo-only deployment, a rebuilt
  lane-preserving reference, and per-patch reference bundles.

## License and credits

The code is released under the [MIT License](LICENSE).

The map image (`assets/map11.png`) is a Riot Games asset from Data Dragon, bundled so demo mode
works offline. It is not covered by the MIT License and remains subject to Riot's terms.

LoL Heatmaps isn't endorsed by Riot Games and doesn't reflect the views or opinions of Riot
Games or anyone officially involved in producing or managing Riot Games properties. Riot Games
and all associated properties are trademarks or registered trademarks of Riot Games, Inc.
