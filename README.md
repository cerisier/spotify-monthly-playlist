# spotify-monthly-playlist

GitHub Action + Python script that, on the first day of each month, creates a Spotify playlist with songs you liked during the previous calendar month.

Playlist title format:
- `Month YYYY` (example: `January 2026`)
- If an unrelated playlist already has that name, it creates a suffixed name: `January 2026 (2)`, `January 2026 (3)`, ...

Safety rule implemented:
- Non-destructive only.
- Script never calls Spotify endpoints that remove, unfollow, overwrite, or delete anything.

## Local development

Set env vars:

```bash
export SPOTIFY_CLIENT_ID="..."
export SPOTIFY_CLIENT_SECRET="..."
# Required for OAuth bootstrap
export SPOTIFY_REDIRECT_URI="http://127.0.0.1:8080/callback"
# Recommended for non-interactive runs
export SPOTIFY_REFRESH_TOKEN="..."
```

Install + run:

```bash
python -m pip install -r requirements.txt
python -m src.monthly_playlist
```

## Renew Spotify authorization

Spotify refresh tokens expire 180 days after authorization. When Spotify reports
`invalid_grant`, register `http://127.0.0.1:8080/callback` under **Redirect URIs**
in the Spotify app dashboard. Export the client ID and secret locally, then run
this command from the checkout and approve access in your browser:

```bash
set -o pipefail
export SPOTIFY_REDIRECT_URI=http://127.0.0.1:8080/callback
token=$(python -m src.bootstrap_refresh_token) &&
  printf '%s' "$token" | gh secret set SPOTIFY_REFRESH_TOKEN
unset token
```

[Spotify refresh token lifetime](https://developer.spotify.com/documentation/web-api/tutorials/refreshing-tokens)

## Recover a missed month

Dispatch one run per **playlist month**. For example, the September 1 run covers
August. The backfill uses tracks still in Liked Songs with an August save date.

```bash
gh workflow run monthly-liked-to-playlist.yml -f month=2026-08
```

Retries verify the owned, generated playlist and append any missing suffix in
order. If the contents diverge, the run stops for review. Months with no saved
tracks produce no playlist.

## GitHub Secrets

Configure repository secrets:
- `SPOTIFY_CLIENT_ID`
- `SPOTIFY_CLIENT_SECRET`
- `SPOTIFY_REFRESH_TOKEN`
- `SPOTIFY_REDIRECT_URI` (optional; defaults to the loopback callback above)

Workflow file:
- `.github/workflows/monthly-liked-to-playlist.yml`

Schedule:
- Runs at `00:05 UTC` on day `1` of every month.

## Notes

Spotify does not expose playlist folders in Web API, so "move to Trash folder" cannot be automated.
