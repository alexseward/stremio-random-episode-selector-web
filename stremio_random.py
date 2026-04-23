"""
Core logic for Stremio Random Episode Selector.
Finds shows, fetches episode data, and picks random episodes.
Uses the Cinemeta API for both search and episode metadata.
"""

import random
import requests
import yaml

CINEMETA_BASE = "https://v3-cinemeta.strem.io"
REQUEST_TIMEOUT = 15

# In-memory cache for IMDb ID lookups (persist across calls)
_imdb_cache: dict[str, str] = {}


def load_series_list(yaml_path: str = "list.yaml") -> list:
    """Load the series list from a YAML file."""
    with open(yaml_path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return data.get("series", [])


def parse_series_entry(entry) -> dict:
    """
    Parse a YAML series entry into a standardised dict.
    Supports simple strings and dicts with season/extra filters.
    """
    if isinstance(entry, str):
        return {"name": entry, "seasons": None, "imdb_id": None}

    if isinstance(entry, dict):
        name = list(entry.keys())[0]
        opts = entry[name] or {}
        return {
            "name": name,
            "seasons": opts.get("seasons"),
            "imdb_id": opts.get("imdb_id"),
        }

    raise ValueError(f"Invalid series entry: {entry}")


def find_imdb_id(name: str, known_id: str | None = None) -> str:
    """
    Resolve a show name to an IMDb ID via the Cinemeta catalog search.
    Uses optional known_id first, then an in-memory cache.
    """
    if known_id:
        return known_id

    cache_key = name.strip().lower()
    if cache_key in _imdb_cache:
        return _imdb_cache[cache_key]

    url = f"{CINEMETA_BASE}/catalog/series/top/search={requests.utils.quote(name)}.json"
    resp = requests.get(url, timeout=REQUEST_TIMEOUT)
    resp.raise_for_status()
    results = resp.json().get("metas", [])

    if not results:
        raise ValueError(f"Could not find '{name}' on Cinemeta")

    # Prefer exact name match, otherwise take first result
    for r in results:
        if r.get("name", "").lower() == cache_key:
            imdb_id = r["imdb_id"]
            _imdb_cache[cache_key] = imdb_id
            return imdb_id

    imdb_id = results[0]["imdb_id"]
    _imdb_cache[cache_key] = imdb_id
    return imdb_id


def get_episodes(imdb_id: str, seasons: list | None = None) -> list[dict]:
    """
    Fetch episode list from the Cinemeta API.
    Optionally filter to a season range [start, end] inclusive.
    Returns a list of episode dicts with season, number, and title.
    """
    url = f"{CINEMETA_BASE}/meta/series/{imdb_id}.json"
    resp = requests.get(url, timeout=REQUEST_TIMEOUT)
    resp.raise_for_status()
    data = resp.json()

    episodes = []
    for ep in data.get("meta", {}).get("videos", []):
        s = ep.get("season")
        n = ep.get("number") or ep.get("episode")
        if s is None or n is None or s < 1:
            continue
        if seasons and s not in range(seasons[0], seasons[1] + 1):
            continue
        episodes.append({
            "season": s,
            "episode": n,
            "title": ep.get("title") or ep.get("name", "Unknown"),
        })

    return episodes


def build_stremio_link(imdb_id: str, season: int, episode: int) -> str:
    """Build a Stremio Web deep link for a specific episode."""
    return (
        f"https://web.stremio.com/#/detail/series/{imdb_id}"
        f"/{imdb_id}%3A{season}%3A{episode}"
    )


def pick_random_episode(series_list: list) -> dict:
    """
    Pick a random show from the list, then a random episode.
    Returns a dict with show, season, episode, title, link, imdb_id.
    Raises ValueError if no valid episodes are found.
    """
    if not series_list:
        raise ValueError("Show list is empty")

    entry = random.choice(series_list)
    info = parse_series_entry(entry)

    imdb_id = find_imdb_id(info["name"], info.get("imdb_id"))
    episodes = get_episodes(imdb_id, info["seasons"])

    if not episodes:
        raise ValueError(
            f"No episodes found for '{info['name']}'"
            + (f" (seasons {info['seasons']})" if info["seasons"] else "")
        )

    chosen = random.choice(episodes)
    link = build_stremio_link(imdb_id, chosen["season"], chosen["episode"])

    return {
        "show": info["name"],
        "season": chosen["season"],
        "episode": chosen["episode"],
        "title": chosen["title"],
        "link": link,
        "imdb_id": imdb_id,
    }
