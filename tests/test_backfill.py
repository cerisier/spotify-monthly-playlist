import os
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from src import monthly_playlist as playlist


class BackfillTest(unittest.TestCase):
    def test_explicit_and_default_windows(self):
        now = datetime(2026, 12, 8, tzinfo=timezone.utc)
        for month, start, end in [
            ("", "2026-11-01", "2026-12-01"),
            ("2026-08", "2026-08-01", "2026-09-01"),
            ("2025-12", "2025-12-01", "2026-01-01"),
            ("2024-02", "2024-02-01", "2024-03-01"),
        ]:
            with self.subTest(month=month):
                window = playlist.selected_month_window(month, now)
                self.assertEqual(window.start.date().isoformat(), start)
                self.assertEqual(window.end.date().isoformat(), end)
        for month in ("2026-12", "2027-01", "2026-8", "2026-00"):
            with self.subTest(month=month), self.assertRaises(playlist.ConfigurationError):
                playlist.selected_month_window(month, now)

    @patch.dict(os.environ, PLAYLIST_MONTH="2026-08")
    @patch.object(playlist, "create_spotify_client", autospec=True)
    def test_backfill_resumes_verified_prefix(self, create_client):
        client = create_client.return_value
        uris = ["spotify:track:a", "spotify:track:b"]
        client.current_user.return_value = {"id": "owner"}
        client.current_user_saved_tracks.side_effect = lambda limit, offset: {
            "items": [] if offset else [
                {"added_at": "2026-08-15T00:00:00Z", "track": {"uri": uri}}
                for uri in uris
            ]
        }
        client.current_user_playlists.side_effect = lambda limit, offset: {
            "items": [] if offset else [{
                "id": "playlist",
                "owner": {"id": "owner"},
                "name": "August 2026",
                "description": "Auto-generated from Liked Songs for August 2026.",
            }]
        }
        stored = uris[:1]
        client.playlist_items.side_effect = lambda playlist_id: {
            "items": [{"item": {"uri": uri}} for uri in stored], "next": None,
        }
        client.playlist_add_items.side_effect = lambda playlist_id, items: stored.extend(items)
        self.assertEqual(playlist.main(), 0)
        self.assertEqual(playlist.main(), 0)
        self.assertEqual(stored, uris)
        stored.reverse()
        with self.assertRaisesRegex(RuntimeError, "differ"):
            playlist.main()
        client.playlist_add_items.assert_called_once_with(playlist_id="playlist", items=uris[1:])
        client.current_user_playlist_create.assert_not_called()
