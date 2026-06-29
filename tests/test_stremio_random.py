from pathlib import Path
import tempfile
import unittest

from stremio_random import (
    EpisodeSelectorError,
    build_stremio_link,
    find_imdb_id,
    get_episodes,
    load_series_list,
    parse_series_entry,
    pick_random_episode,
)


class PickFirst:
    def choice(self, items):
        return list(items)[0]


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


class FakeHttpClient:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    def get(self, url, timeout):
        self.calls.append((url, timeout))
        return FakeResponse(self.payload)


class StremioRandomTests(unittest.TestCase):
    def test_pick_random_episode_uses_pinned_id(self):
        client = FakeHttpClient(
            {"meta": {"videos": [{"season": 1, "number": 2, "title": "Second"}]}},
        )

        result = pick_random_episode(
            [{"Example Show": {"imdb_id": "tt1234567"}}],
            rng=PickFirst(),
            http_client=client,
        )

        self.assertEqual(result["show"], "Example Show")
        self.assertEqual(result["title"], "Second")
        self.assertEqual(result["imdb_id"], "tt1234567")
        self.assertEqual(len(client.calls), 1)
        self.assertIn("/meta/series/tt1234567.json", client.calls[0][0])

    def test_exact_series_match_is_preferred(self):
        client = FakeHttpClient(
            {
                "metas": [
                    {"id": "tt100", "name": "Example Show", "type": "movie"},
                    {"id": "tt200", "name": "Example Show: Again", "type": "series"},
                    {"id": "tt300", "name": "Example Show", "type": "series"},
                ],
            },
        )

        self.assertEqual(find_imdb_id("Example Show", http_client=client), "tt300")
        self.assertIn("search=Example%20Show.json", client.calls[0][0])

    def test_duplicate_episode_records_count_once_and_keep_title(self):
        episodes = get_episodes(
            "tt1234567",
            http_client=FakeHttpClient(
                {
                    "meta": {
                        "videos": [
                            {"season": 1, "number": 1},
                            {"season": 1, "number": 1, "title": "Pilot"},
                            {"season": 1, "number": 2, "title": "Second"},
                        ],
                    },
                },
            ),
        )

        self.assertEqual([(episode["season"], episode["episode"]) for episode in episodes], [(1, 1), (1, 2)])
        self.assertEqual(episodes[0]["title"], "Pilot")

    def test_season_filter_and_extra_episode_are_combined(self):
        episodes = get_episodes(
            "tt1234567",
            seasons=[2, 2],
            extras=[{"season": 5, "episode": 9, "title": "Bonus"}],
            http_client=FakeHttpClient(
                {
                    "meta": {
                        "videos": [
                            {"season": 1, "number": 1, "title": "Too early"},
                            {"season": 2, "number": 3, "title": "Allowed"},
                            {"season": 3, "number": 1, "title": "Too late"},
                        ],
                    },
                },
            ),
        )

        self.assertEqual([(episode["season"], episode["episode"]) for episode in episodes], [(2, 3), (5, 9)])

    def test_entire_list_is_validated_before_random_choice(self):
        with self.assertRaisesRegex(EpisodeSelectorError, "Invalid show entry 2"):
            pick_random_episode(["Valid Show", {}], rng=PickFirst())

    def test_empty_list_is_reported(self):
        with self.assertRaisesRegex(EpisodeSelectorError, "at least one series"):
            pick_random_episode([])

    def test_invalid_imdb_id_is_reported(self):
        with self.assertRaisesRegex(EpisodeSelectorError, "tt1234567"):
            parse_series_entry({"Example Show": {"imdb_id": "wrong"}})

    def test_missing_catalog_result_is_reported(self):
        with self.assertRaisesRegex(EpisodeSelectorError, "Could not find"):
            find_imdb_id("Missing Show", http_client=FakeHttpClient({"metas": []}))

    def test_invalid_episode_response_is_reported(self):
        with self.assertRaisesRegex(EpisodeSelectorError, "invalid episode list"):
            get_episodes("tt1234567", http_client=FakeHttpClient({"meta": None}))

    def test_series_file_is_validated(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "list.yaml"
            path.write_text("series:\n  - Valid Show\n  - {}\n", encoding="utf-8")

            with self.assertRaisesRegex(EpisodeSelectorError, "Invalid show entry 2"):
                load_series_list(path)

    def test_web_link_encodes_episode_reference(self):
        self.assertEqual(
            build_stremio_link("tt1234567", 4, 12),
            "https://web.stremio.com/#/detail/series/tt1234567/tt1234567%3A4%3A12",
        )


if __name__ == "__main__":
    unittest.main()
