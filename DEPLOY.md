# Deploy Typing Race Arena (Option 3 — Render free tier)

The game needs a live Python server (Flask + Socket.IO + database). TinyURL
only shortens links — it cannot run the game. Deploy first, TinyURL last.

## 1. Push this folder to GitHub

From this project folder (a local git repo is already initialised):

```powershell
git remote add origin https://github.com/<YOUR-USERNAME>/typing-race-arena.git
git push -u origin main
```

`.gitignore` already excludes `.venv/`, databases and `instance/secret_key`,
so no local data or secrets are uploaded.

## 2. Create the Render service

1. Sign up at <https://render.com> (free plan is enough).
2. **New + → Blueprint** (or **New → Web Service**) and connect the GitHub repo
   above. Render reads `render.yaml` in this repo automatically:
   - Build: `pip install -r requirements.txt`
   - Start: `python app.py` (binds `0.0.0.0:$PORT`)
3. When prompted, set **ADMIN_PASSWORD** (this becomes your admin login
   password — pick a strong one, ≥12 chars). `SECRET_KEY` is generated for you.
4. Click **Create / Deploy**. First deploy takes a few minutes.

## 3. Verify

- Open your service URL, e.g. `https://typing-race-arena.onrender.com`
- Admin login: `https://<your-app>.onrender.com/admin/login`
  with username `admin` and the ADMIN_PASSWORD you set.
- Register a player on one device, create a group + start the race as admin
  (use a second browser/incognito for the player), play a heat.

## 4. Share with players (TinyURL step)

Paste the Render URL into <https://tinyurl.com> → share the short
`tinyurl.com/xxxx` link. It simply redirects to the live game.

## Good to know

- **Free tier sleeps** after ~15 min idle; the first visit after that wakes
  it (~50s). Keep one admin/player page open during an event.
- **SQLite data is ephemeral on free Render**: players/results reset on
  redeploy/restart. For a permanent tournament, add a Render PostgreSQL
  database (free tier available) and set `DATABASE_URL` to its internal URL
  (the app also accepts legacy `postgres://` URLs), or a paid persistent disk
  mounted at `database/`.
- **Single instance only**: Socket.IO rooms/countdown timers live in process
  memory — keep instances/workers at 1 (the blueprint already does).
- Change the admin password later anytime via Render **Shell**:
  `flask --app app.py create-admin`.
