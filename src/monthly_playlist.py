from __future__ import annotations

import calendar
import logging
import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import List

import requests
import spotipy
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from spotipy.cache_handler import MemoryCacheHandler
from spotipy.exceptions import SpotifyOauthError
from spotipy.oauth2 import SpotifyOAuth

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
LOGGER = logging.getLogger(__name__)

SCOPE = "playlist-read-private user-library-read playlist-modify-private playlist-modify-public"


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


def selected_month_window(month: str, now: datetime) -> MonthWindow:
    previous = previous_calendar_month_window(now)
    if not month:
        return previous
    if not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", month):
        raise ConfigurationError("Expected a completed UTC month in YYYY-MM format.")
    start = datetime.fromisoformat(f"{month}-01T00:00:00+00:00")
    if start >= previous.end:
        raise ConfigurationError("The selected UTC month is still open or in the future.")
    return MonthWindow(start, start + timedelta(days=calendar.monthrange(start.year, start.month)[1]))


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

    refresh_token = os.getenv("SPOTIFY_REFRESH_TOKEN")
    auth_manager = SpotifyOAuth(
        client_id=client_id,
        client_secret=client_secret,
        redirect_uri=redirect_uri,
        scope=SCOPE,
        cache_handler=MemoryCacheHandler() if refresh_token else None,
        open_browser=False,
    )

    if refresh_token:
        try:
            auth_manager.refresh_access_token(refresh_token)
        except SpotifyOauthError as exc:
            if exc.error != "invalid_grant":
                raise
            raise ConfigurationError(
                "Spotify authorization expired or was revoked. Renew SPOTIFY_REFRESH_TOKEN "
                "with src.bootstrap_refresh_token as described in the README."
            ) from exc
    else:
        LOGGER.warning(
            "SPOTIFY_REFRESH_TOKEN not set. Falling back to interactive OAuth flow."
        )

    # A playlist POST can succeed before a transient error reaches the caller.
    session = requests.Session()
    retry = Retry(total=5, allowed_methods={"GET"}, status_forcelist=(429, 500, 502, 503, 504), backoff_factor=0.3)
    session.mount("https://", HTTPAdapter(max_retries=retry))
    return spotipy.Spotify(auth_manager=auth_manager, requests_timeout=30, requests_session=session)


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


def existing_playlists(client: spotipy.Spotify) -> list[dict]:
    playlists = []
    limit = 50
    offset = 0
    while True:
        page = client.current_user_playlists(limit=limit, offset=offset)
        items = page.get("items", [])
        if not items:
            break
        playlists.extend(items)
        offset += len(items)
    return playlists


def next_available_name(base_name: str, existing: set[str]) -> str:
    if base_name not in existing:
        return base_name
    suffix = 2
    while True:
        candidate = f"{base_name} ({suffix})"
        if candidate not in existing:
            return candidate
        suffix += 1


def create_playlist(client: spotipy.Spotify, title: str, description: str) -> str:
    playlist = client.current_user_playlist_create(
        name=title,
        public=False,
        collaborative=False,
        description=description,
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


def playlist_track_uris(client: spotipy.Spotify, playlist_id: str) -> list[str]:
    uris = []
    page = client.playlist_items(playlist_id)
    while True:
        for entry in page["items"]:
            track = entry.get("item") or entry.get("track") or {}
            uris.append(track.get("uri"))
        if not page["next"]:
            return uris
        page = client.next(page)


def main() -> int:
    window = selected_month_window(os.getenv("PLAYLIST_MONTH", ""), utc_now())
    title = playlist_title_for_window(window)
    LOGGER.info("Building playlist for window %s to %s", window.start.isoformat(), window.end.isoformat())

    client = create_spotify_client()
    track_uris = collect_tracks_added_in_window(client, window)

    user_id = current_user_id(client)
    playlists = existing_playlists(client)
    description = f"Auto-generated from Liked Songs for {title}."
    legacy_description = "Auto-generated from Liked Songs for previous month."
    matches = [
        p for p in playlists
        if p["owner"]["id"] == user_id and (
            p.get("description") == description or (
                p.get("description") == legacy_description
                and re.fullmatch(rf"{re.escape(title)}(?: \([0-9]+\))?", p["name"])
            )
        )
    ]
    if len(matches) > 1:
        raise RuntimeError(f"Multiple generated playlists match {title}. Review them before retrying.")
    if matches:
        playlist_id = matches[0]["id"]
        existing = playlist_track_uris(client, playlist_id)
        if existing != track_uris[:len(existing)]:
            raise RuntimeError(f"The existing tracks for {title} differ from Liked Songs. Review before retrying.")
        remaining = track_uris[len(existing):]
    elif not track_uris:
        LOGGER.info("No saved tracks for %s. Nothing to create.", title)
        return 0
    else:
        final_title = next_available_name(title, {p["name"] for p in playlists})
        playlist_id = create_playlist(client, final_title, description)
        remaining = track_uris

    if remaining:
        add_tracks(client, playlist_id, remaining)
        if playlist_track_uris(client, playlist_id) != track_uris:
            raise RuntimeError(f"Playlist contents for {title} failed verification.")
    LOGGER.info("Verified %s with %d tracks (%d added)", title, len(track_uris), len(remaining))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
