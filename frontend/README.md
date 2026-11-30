# Matchday frontend

React pages for browsing the football data API:

- `/` lists seasons and their match counts.
- `/seasons/:seasonId` shows a season's paginated match results.
- `/matches/:matchId` shows the score, metadata, and imported goal events.

## Run locally

Start Django from the repository root:

```powershell
uv run python manage.py runserver
```

In another PowerShell terminal:

```powershell
Set-Location frontend
npm.cmd install
npm.cmd run dev
```

Vite proxies `/api` requests to `http://127.0.0.1:8000`. Set
`VITE_API_BASE_URL` when deploying behind a different API origin; the default
is `/api/v1/football`.

The pages display records already in Django's database. They do not initiate
data ingestion.
