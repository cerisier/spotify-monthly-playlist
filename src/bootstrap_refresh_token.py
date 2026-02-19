from __future__ import annotations

import os

from spotipy.oauth2 import SpotifyOAuth

SCOPE = "user-library-read playlist-modify-private playlist-modify-public"


def required_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def main() -> int:
    auth = SpotifyOAuth(
        client_id=required_env("SPOTIFY_CLIENT_ID"),
        client_secret=required_env("SPOTIFY_CLIENT_SECRET"),
        redirect_uri=os.getenv("SPOTIFY_REDIRECT_URI", "http://127.0.0.1:8080/callback"),
        scope=SCOPE,
        cache_path=None,
        open_browser=True,
    )

    token_info = auth.get_access_token(as_dict=True)
    refresh_token = token_info.get("refresh_token")
    if not refresh_token:
        raise RuntimeError("No refresh token returned by Spotify.")

    print(refresh_token)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
