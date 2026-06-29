"""Core selection logic for the Stremio Random Episode Selector."""

from __future__ import annotations

from pathlib import Path
import random
import re
from typing import Any
from urllib.parse import quote

import requests
import yaml


CINEMETA_BASE = "https://v3-cinemeta.strem.io"
DEFAULT_LIST_PATH = Path(__file__).with_name("list.yaml")
REQUEST_TIMEOUT = 15

_imdb_cache: dict[str, str] = {}


class EpisodeSelectorError(Exception):
    """Raised when an episode cannot be selected safely."""


def load_series_list(yaml_path: str | Path = DEFAULT_LIST_PATH) -> list[Any]:
    """Load and validate the configured series list."""
    path = Path(yaml_path)
    try:
        with path.open(encoding="utf-8") as file:
            data = yaml.safe_load(file)
    except FileNotFoundError as exc:
        raise EpisodeSelectorError(f"Could not find show list: {path}") from exc
    except yaml.YAMLError as exc:
        raise EpisodeSelectorError(f"Could not read show list: {exc}") from exc

    series = data.get("series") if isinstance(data, dict) else None
    if not isinstance(series, list) or not series:
        raise EpisodeSelectorError("The show list must contain at least one series.")

    _parse_series_list(series)
    return series


def parse_series_entry(entry: Any) -> dict[str, Any]:
    """Normalise a plain or configured series entry."""
    if isinstance(entry, str):
        name = entry.strip()
        if not name:
            raise EpisodeSelectorError("Show names cannot be blank.")
        return {"name": name, "seasons": None, "imdb_id": None, "extras": []}

    if not isinstance(entry, dict) or len(entry) != 1:
        raise EpisodeSelectorError(f"Invalid show entry: {entry!r}")

    name, options = next(iter(entry.items()))
    if not isinstance(name, str) or not name.strip():
        raise EpisodeSelectorError(f"Invalid show name: {name!r}")
    if options is None:
        options = {}
    if not isinstance(options, dict):
        raise EpisodeSelectorError(f"Settings for {name!r} must be a mapping.")

    return {
        "name": name.strip(),
        "seasons": _parse_seasons(options.get("seasons")),
        "imdb_id": _parse_imdb_id(options.get("imdb_id"), name),
        "extras": _parse_extras(options.get("extra", options.get("extras", [])), name),
    }


def find_imdb_id(
    name: str,
    known_id: str | None = None,
    http_client: Any | None = None,
    timeout: int = REQUEST_TIMEOUT,
) -> str:
    """Resolve a show name to an IMDb ID through Cinemeta search."""
    if known_id:
        return _format_imdb_id(known_id, f"IMDb ID for {name!r}")

    cache_key = name.strip().casefold()
    if cache_key in _imdb_cache:
        return _imdb_cache[cache_key]

    url = f"{CINEMETA_BASE}/catalog/series/top/search={quote(name, safe='')}.json"
    data = _request_json(url, http_client, timeout, f"Could not search for {name!r}")
    results = data.get("metas") if isinstance(data, dict) else None
    if not isinstance(results, list) or not results:
        raise EpisodeSelectorError(f"Could not find {name!r} on Cinemeta.")

    result = max(
        enumerate(results),
        key=lambda indexed: _catalog_match_rank(name, indexed[1], indexed[0]),
    )[1]
    imdb_id = result.get("imdb_id") or result.get("id") if isinstance(result, dict) else None
    if not imdb_id:
        raise EpisodeSelectorError(f"Cinemeta did not return an IMDb ID for {name!r}.")

    formatted_id = _format_imdb_id(imdb_id, f"Cinemeta result for {name!r}")
    _imdb_cache[cache_key] = formatted_id
    return formatted_id


def get_episodes(
    imdb_id: str,
    seasons: list[int] | tuple[int, int] | None = None,
    extras: list[dict[str, Any]] | None = None,
    http_client: Any | None = None,
    timeout: int = REQUEST_TIMEOUT,
) -> list[dict[str, Any]]:
    """Fetch, filter, and de-duplicate a series episode list."""
    imdb_id = _format_imdb_id(imdb_id, "IMDb ID")
    season_range = _parse_seasons(seasons)
    extra_episodes = extras or []
    url = f"{CINEMETA_BASE}/meta/series/{imdb_id}.json"
    data = _request_json(url, http_client, timeout, f"Could not load episodes for {imdb_id}")

    meta = data.get("meta") if isinstance(data, dict) else None
    videos = meta.get("videos") if isinstance(meta, dict) else None
    if not isinstance(videos, list):
        raise EpisodeSelectorError("Cinemeta returned an invalid episode list.")

    pool: dict[tuple[int, int], dict[str, Any]] = {}
    known_titles: dict[tuple[int, int], str] = {}
    for video in videos:
        episode = _episode_from_mapping(video)
        if episode is None:
            continue

        key = (episode["season"], episode["episode"])
        if episode["title"] != "Unknown episode":
            known_titles[key] = episode["title"]
        if not _season_allowed(episode["season"], season_range):
            continue

        existing = pool.get(key)
        if existing is None or (
            existing["title"] == "Unknown episode" and episode["title"] != "Unknown episode"
        ):
            pool[key] = episode

    for extra in extra_episodes:
        episode = _episode_from_mapping(extra)
        if episode is None:
            raise EpisodeSelectorError(f"Invalid extra episode: {extra!r}")
        key = (episode["season"], episode["episode"])
        if key not in pool:
            if episode["title"] == "Unknown episode":
                episode["title"] = known_titles.get(key, episode["title"])
            pool[key] = episode

    return list(pool.values())


def build_stremio_link(imdb_id: str, season: int, episode: int) -> str:
    """Build a Stremio Web deep link for a specific episode."""
    imdb_id = _format_imdb_id(imdb_id, "IMDb ID")
    episode_ref = quote(f"{imdb_id}:{season}:{episode}", safe="")
    return f"https://web.stremio.com/#/detail/series/{imdb_id}/{episode_ref}"


def pick_random_episode(
    series_list: list[Any],
    rng: Any | None = None,
    http_client: Any | None = None,
    timeout: int = REQUEST_TIMEOUT,
) -> dict[str, Any]:
    """Choose a random show, then a random eligible episode."""
    parsed_series = _parse_series_list(series_list)
    chooser = rng or random
    info = chooser.choice(parsed_series)

    imdb_id = find_imdb_id(
        info["name"],
        info["imdb_id"],
        http_client=http_client,
        timeout=timeout,
    )
    episodes = get_episodes(
        imdb_id,
        info["seasons"],
        info["extras"],
        http_client=http_client,
        timeout=timeout,
    )
    if not episodes:
        season_note = f" in seasons {list(info['seasons'])}" if info["seasons"] else ""
        raise EpisodeSelectorError(f"No episodes found for {info['name']!r}{season_note}.")

    chosen = chooser.choice(episodes)
    return {
        "show": info["name"],
        "season": chosen["season"],
        "episode": chosen["episode"],
        "title": chosen["title"],
        "link": build_stremio_link(imdb_id, chosen["season"], chosen["episode"]),
        "imdb_id": imdb_id,
    }


def _parse_series_list(series_list: Any) -> list[dict[str, Any]]:
    if not isinstance(series_list, list) or not series_list:
        raise EpisodeSelectorError("The show list must contain at least one series.")

    parsed: list[dict[str, Any]] = []
    for index, entry in enumerate(series_list, start=1):
        try:
            parsed.append(parse_series_entry(entry))
        except EpisodeSelectorError as exc:
            raise EpisodeSelectorError(f"Invalid show entry {index}: {exc}") from exc
    return parsed


def _parse_seasons(value: Any) -> tuple[int, int] | None:
    if value is None:
        return None
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise EpisodeSelectorError("'seasons' must contain a start and end, such as [1, 4].")

    start = _positive_int(value[0], "Season start")
    end = _positive_int(value[1], "Season end")
    if end < start:
        raise EpisodeSelectorError("Season end must be greater than or equal to season start.")
    return start, end


def _parse_imdb_id(value: Any, show_name: str) -> str | None:
    if value is None:
        return None
    return _format_imdb_id(value, f"IMDb ID for {show_name!r}")


def _parse_extras(value: Any, show_name: str) -> list[dict[str, Any]]:
    if value in (None, []):
        return []
    if not isinstance(value, list):
        raise EpisodeSelectorError(f"Extra episodes for {show_name!r} must be a list.")

    extras: list[dict[str, Any]] = []
    for item in value:
        episode = _episode_from_mapping(item)
        if episode is None:
            raise EpisodeSelectorError(f"Invalid extra episode for {show_name!r}: {item!r}")
        extras.append(episode)
    return extras


def _episode_from_mapping(value: Any) -> dict[str, Any] | None:
    if not isinstance(value, dict) or "season" not in value:
        return None
    number = value.get("number", value.get("episode"))
    if number is None:
        return None

    try:
        season = _positive_int(value["season"], "Season")
        episode = _positive_int(number, "Episode")
    except EpisodeSelectorError:
        return None

    title = value.get("title") or value.get("name")
    return {
        "season": season,
        "episode": episode,
        "title": title.strip() if isinstance(title, str) and title.strip() else "Unknown episode",
    }


def _format_imdb_id(value: Any, label: str) -> str:
    imdb_id = str(value).strip()
    if imdb_id.isdigit():
        imdb_id = f"tt{imdb_id}"
    if not re.fullmatch(r"tt\d+", imdb_id, flags=re.IGNORECASE):
        raise EpisodeSelectorError(f"{label} must look like tt1234567.")
    return imdb_id.lower()


def _positive_int(value: Any, label: str) -> int:
    if isinstance(value, bool):
        raise EpisodeSelectorError(f"{label} must be a positive whole number.")
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise EpisodeSelectorError(f"{label} must be a positive whole number.") from exc
    if parsed <= 0:
        raise EpisodeSelectorError(f"{label} must be a positive whole number.")
    return parsed


def _season_allowed(season: int, seasons: tuple[int, int] | None) -> bool:
    return seasons is None or seasons[0] <= season <= seasons[1]


def _catalog_match_rank(name: str, result: Any, index: int) -> tuple[bool, bool, bool, int]:
    if not isinstance(result, dict):
        return False, False, False, -index
    title = result.get("name")
    media_type = result.get("type")
    exact = isinstance(title, str) and title.strip().casefold() == name.strip().casefold()
    is_series = isinstance(media_type, str) and media_type.casefold() == "series"
    return exact and is_series, exact, is_series, -index


def _request_json(url: str, http_client: Any | None, timeout: int, label: str) -> Any:
    client = http_client or requests
    try:
        response = client.get(url, timeout=timeout)
        response.raise_for_status()
        return response.json()
    except requests.RequestException as exc:
        raise EpisodeSelectorError(f"{label}: {exc}") from exc
    except ValueError as exc:
        raise EpisodeSelectorError(f"{label}: invalid response.") from exc
