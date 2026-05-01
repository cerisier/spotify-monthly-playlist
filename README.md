# spotify-monthly-playlist

GitHub Action + Python script that, on the first day of each month, creates a Spotify playlist with songs you liked during the previous calendar month.

Playlist title format:
- `Month YYYY` (example: `January 2026`)
- If already present, it creates a suffixed name: `January 2026 (2)`, `January 2026 (3)`, ...

Safety rule implemented:
- Non-destructive only.
- Script never calls Spotify endpoints that remove, unfollow, overwrite, or delete anything.

## Local development

Set env vars:

```bash
export SPOTIFY_CLIENT_ID="..."
export SPOTIFY_CLIENT_SECRET="..."
# Required for OAuth bootstrap
export SPOTIFY_REDIRECT_URI="https://<your-tunnel-domain>/callback"
# Recommended for non-interactive runs
export SPOTIFY_REFRESH_TOKEN="..."
```

Install + run:

```bash
python -m pip install -r requirements.txt
python -m src.monthly_playlist
```

Bootstrap refresh token (one-time, local):

```bash
python -m src.bootstrap_refresh_token
```

### HTTPS Redirect URI for Spotify OAuth

Spotify may require an HTTPS redirect URI for OAuth apps. For local development, use a tunnel.

Option 1: `ngrok`

```bash
ngrok http 8080
```

Option 2: `cloudflared`

```bash
cloudflared tunnel --url http://127.0.0.1:8080
```

Then:
- Copy the HTTPS URL from the tunnel output (example: `https://abc123.ngrok-free.app`)
- Set Spotify app redirect URI to `https://<tunnel-domain>/callback`
- Export:
  - `SPOTIFY_REDIRECT_URI="https://<tunnel-domain>/callback"`
- Run `python -m src.bootstrap_refresh_token`

## GitHub Secrets

Configure repository secrets:
- `SPOTIFY_CLIENT_ID`
- `SPOTIFY_CLIENT_SECRET`
- `SPOTIFY_REFRESH_TOKEN`
- `SPOTIFY_REDIRECT_URI` (recommended; use your HTTPS tunnel callback URL)

Workflow file:
- `.github/workflows/monthly-liked-to-playlist.yml`

Schedule:
- Runs at `00:05 UTC` on day `1` of every month.

## Notes

Spotify does not expose playlist folders in Web API, so "move to Trash folder" cannot be automated.
