from __future__ import annotations

import calendar
import logging
import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import List

import spotipy
from spotipy.oauth2 import SpotifyOAuth

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
LOGGER = logging.getLogger(__name__)

SCOPE = "user-library-read playlist-modify-private playlist-modify-public"


@dataclass(frozen=True)
class MonthWindow:
    start: datetime
    end: datetime


class ConfigurationError(RuntimeError):
    pass


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def previous_calendar_month_window(now: datetime) -> MonthWindow:
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")

    first_of_current_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    end = first_of_current_month
    last_of_previous_month = first_of_current_month - timedelta(days=1)
    start = last_of_previous_month.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return MonthWindow(start=start, end=end)


def playlist_title_for_window(window: MonthWindow) -> str:
    return f"{calendar.month_name[window.start.month]} {window.start.year}"


def required_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise ConfigurationError(f"Missing required environment variable: {name}")
    return value


def create_spotify_client() -> spotipy.Spotify:
    client_id = required_env("SPOTIFY_CLIENT_ID")
    client_secret = required_env("SPOTIFY_CLIENT_SECRET")
    redirect_uri = os.getenv("SPOTIFY_REDIRECT_URI", "http://127.0.0.1:8080/callback")

    auth_manager = SpotifyOAuth(
        client_id=client_id,
        client_secret=client_secret,
        redirect_uri=redirect_uri,
        scope=SCOPE,
        cache_path=None,
        open_browser=False,
    )

    refresh_token = os.getenv("SPOTIFY_REFRESH_TOKEN")
    if refresh_token:
        token_info = auth_manager.refresh_access_token(refresh_token)
        auth_manager.validate_token(token_info)
    else:
        LOGGER.warning(
            "SPOTIFY_REFRESH_TOKEN not set. Falling back to interactive OAuth flow."
        )

    return spotipy.Spotify(auth_manager=auth_manager, requests_timeout=30, retries=5)


def collect_tracks_added_in_window(client: spotipy.Spotify, window: MonthWindow) -> List[str]:
    # Saved tracks are returned newest-first. Stop once we reach items older than the window.
    uris: List[str] = []
    limit = 50
    offset = 0
    done = False

    while not done:
        page = client.current_user_saved_tracks(limit=limit, offset=offset)
        items = page.get("items", [])
        if not items:
            break

        for item in items:
            added_at_raw = item.get("added_at")
            track = item.get("track")
            if not added_at_raw or not track:
                continue

            added_at = datetime.fromisoformat(added_at_raw.replace("Z", "+00:00"))
            if added_at < window.start:
                done = True
                break
            if window.start <= added_at < window.end:
                uri = track.get("uri")
                if uri:
                    uris.append(uri)

        offset += len(items)
    return uris


def current_user_id(client: spotipy.Spotify) -> str:
    profile = client.current_user()
    user_id = profile.get("id")
    if not user_id:
        raise RuntimeError("Could not determine Spotify user id")
    return user_id


def existing_playlist_names(client: spotipy.Spotify) -> set[str]:
    names: set[str] = set()
    limit = 50
    offset = 0
    while True:
        page = client.current_user_playlists(limit=limit, offset=offset)
        items = page.get("items", [])
        if not items:
            break
        for p in items:
            name = p.get("name")
            if name:
                names.add(name)
        offset += len(items)
    return names


def next_available_name(base_name: str, existing: set[str]) -> str:
    if base_name not in existing:
        return base_name
    suffix = 2
    while True:
        candidate = f"{base_name} ({suffix})"
        if candidate not in existing:
            return candidate
        suffix += 1


def create_playlist(client: spotipy.Spotify, user_id: str, title: str) -> str:
    playlist = client.user_playlist_create(
        user=user_id,
        name=title,
        public=False,
        collaborative=False,
        description="Auto-generated from Liked Songs for previous month.",
    )
    playlist_id = playlist.get("id")
    if not playlist_id:
        raise RuntimeError("Playlist created without id")
    return playlist_id


def add_tracks(client: spotipy.Spotify, playlist_id: str, track_uris: List[str]) -> None:
    chunk_size = 100
    for i in range(0, len(track_uris), chunk_size):
        chunk = track_uris[i : i + chunk_size]
        client.playlist_add_items(playlist_id=playlist_id, items=chunk)


def main() -> int:
    window = previous_calendar_month_window(utc_now())
    title = playlist_title_for_window(window)
    LOGGER.info("Building playlist for window %s to %s", window.start.isoformat(), window.end.isoformat())

    client = create_spotify_client()
    track_uris = collect_tracks_added_in_window(client, window)

    if not track_uris:
        LOGGER.info("No tracks liked in previous month. Nothing to create.")
        return 0

    user_id = current_user_id(client)
    existing_names = existing_playlist_names(client)
    final_title = next_available_name(title, existing_names)
    if final_title != title:
        LOGGER.info("Playlist name collision. Using: %s", final_title)

    playlist_id = create_playlist(client, user_id, final_title)
    add_tracks(client, playlist_id, track_uris)
    LOGGER.info("Created playlist '%s' with %d tracks", final_title, len(track_uris))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
