# TYPING RACE ARENA

**Association Championship 2026** — a Flask + Flask-SocketIO multiplayer typing race for a college LAN. The server owns registration, race state, timers, attempts, scoring, and ranking. Browser animation is only a display of validated server progress.

## Current implementation

- Flask, Flask-SocketIO (threading transport), Flask-SQLAlchemy, and SQLite.
- Player registration with duplicate-name/registration-number checks, 50-player default cap, private registration numbers, and visual-only car selection.
- Password-hashed admin login and role-checked HTTP and Socket.IO controls; no default administrator is created.
- Balanced non-empty race grouping, concurrent isolated group rooms, 3-2-1 synchronized countdown, 1–600 second round timers, pause/resume/extension, manual round end, and reconnect-safe persisted progress.
- A fixed 40-word challenge per heat by default. Every submitted word is stored. A wrong word permanently adds one mistake, consumes that word, and applies the configured penalty. The input blocks paste/drop while allowing normal edits before submit.
- Default points: +10 correct, −5 incorrect, +10 every fifth consecutive correct word, +20 finish, +25 clean finish. Points do not decide official rank.
- Official ordering: completed racers first, then fewest mistakes, lowest server-measured completion milliseconds, highest accuracy, highest WPM. Incomplete racers have no completion time and rank below all finishers.
- Nitro visuals trigger after five consecutive correct words. It does not alter official time or ranking.
- Admin-reviewed qualification, persisted per-stage results, live leaderboard, and winner podium. Advancing to another stage requires explicit admin action.
- Optional legacy coding-MCQ checkpoints can be enabled with `ENABLE_RACE_MCQS=True`; they are disabled in the normal competition configuration and do not count as typing mistakes.
- Six visual car styles with equal performance; lightweight original CSS car artwork and generated Web Audio feedback (no paid API or remote game assets).

The **30-minute Quick** and **60-minute Championship** mode values are stored on a tournament; the schedule is an event target, not an automatic race cutoff. Group-by-group director operation and administrative waiting time remain manual so results are not discarded. Current timer defaults are practice 2 min, qualifying 3 min, semi-final 4 min, and final 5 min. Admin can configure each round from 1 to 10 minutes.

## Requirements

- Python 3.12 (the source also runs in the workspace's Python 3.14 environment).
- Google Chrome or Microsoft Edge, with client devices able to reach the host over the college LAN.
- No Node.js, paid service, or external API is required.

## Local setup (Windows PowerShell)

From the project directory, create and activate an isolated Python 3.12 environment, then install dependencies:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

If PowerShell blocks activation, use the environment's executable directly: `.\.venv\Scripts\python.exe`.

Create the initial admin using the CLI. Enter a unique username and a password of at least 12 characters when prompted; the password is stored only as a Werkzeug password hash.

```powershell
.\.venv\Scripts\python.exe -m flask --app app:create_app create-admin
```

Initialize the SQLite schema and start locally:

```powershell
.\.venv\Scripts\python.exe -c "from app import app; from extensions import db; app.app_context().push(); db.create_all()"
$env:HOST = "127.0.0.1"
.\.venv\Scripts\python.exe app.py
```

Open `http://127.0.0.1:5000`. The application creates `database/arena.db` and a random persistent session secret in `instance/secret_key` if absent. Both are local state and excluded from version control. Back up the database before a competition; protect the instance directory.

To reinitialize a brand-new database, stop the server and remove only `database/arena.db` before restarting. Do not delete it if it contains event results.

## LAN hosting

1. On the host machine, allow inbound TCP on the selected port (default 5000) in Windows Firewall, restricted to the lab network.
2. Set the server bind address and run the app:

```powershell
$env:HOST = "0.0.0.0"
$env:PORT = "5000"
.\.venv\Scripts\python.exe app.py
```

3. Find the host's private IPv4 address with `ipconfig`; students open `http://HOST-LAN-IP:5000` in Chrome or Edge. Do not expose the development server directly to the public internet.
4. Keep one server process for the competition. SQLite and in-process Socket.IO rooms are designed for a single host process; do not start multiple workers against the same SQLite file.
5. Verify each client can load the site and connect to `/socket.io/`. Make sure client firewalls/network isolation do not block the lab's host-to-client traffic.

No external fonts or runtime CDN assets are required. Sound is synthesized locally by the browser after interaction, and the game remains playable when muted.

## Admin operating manual

1. Visit `/admin/login` and sign in with the CLI-created account.
2. Select **New Quick** or **New Championship** to create a tournament and open registration. Registration is open on a newly created tournament.
3. Students register at `/register`; the dashboard shows private-safe display names and live online status. Use Open/Close to control registration. Maximum participants is configured by `MAX_PLAYERS` (default 50).
4. Choose a stage, group size (default 5), and timer, then create groups. Groups are balanced and non-empty; at least two students are required. The same stage can be rebuilt into additional heat numbers without deleting the previous data.
5. Select a heat and start it. The server sends the synchronized countdown and starts timing on GO. Different groups can run concurrently.
6. Pause/resume or extend the timer if required. **END ROUND & CONTINUE** is manual; it locks unfinished players and stores final elapsed display data without assigning them a finish time.
7. Review the performance table. Use **Review Qualifiers** for ended heats, check the returned list, select the next stage, then explicitly **Approve & Build Next Round**. The next heat still waits for the admin to start it.
8. After the final stage is ended, use **Announce Winners** and visit `/winners`. Only completed racers are shown on the podium. `/leaderboard` displays the latest available official stage.
9. Reset is destructive and requires confirmation. Back up `database/arena.db` first.

## Tournament organization

- 2–10 entrants: qualifying heats, then a manually approved final is a practical setup.
- 11–20 entrants: qualifying heats, manually approve a semi-final or final.
- 21–50 entrants: qualifying heats, then semi-final and grand finale as desired.
- Each qualifying heat has the same challenge length; stage rankings combine its ended heats using the official ranking order. Review and approve qualification before the next stage.
- The app does not auto-start rounds or advance when all participants finish. Finishers wait; the admin ends the heat and reviews results.
- Schedule targets: **Quick** — registration 3 min, practice 3, qualifying 10, semi-final 6, grand finale 5, awards 3. **Championship** — registration 5 min, practice 5, qualifying 20, semi-final 15, grand finale 10, awards 5. These are planning targets and do not force unfinished races to lose results.

## Automated tests

Install `requirements.txt`, then run:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

The test fixture uses an isolated temporary SQLite database and test-only admin credentials. It also keeps the repository's older optional MCQ integration test enabled with its historical penalty values; the normal tournament defaults remain −5 per typing mistake and MCQs disabled.

## Multi-computer rehearsal checklist

- Start with 5–10 separate computers and distinct student registrations.
- Open each waiting room and verify online/offline status and race assignment.
- Start two heats and check that one group's events never affect another group.
- Test a wrong word, ordinary in-word correction before submit, attempted paste, refresh/reconnect, and browser close/rejoin.
- Pause, resume, extend the timer, and end a round with one finisher and one unfinished player. Confirm the finisher waits and the unfinished player has no completion time.
- Compare leaderboard order manually: mistake count first, completion milliseconds second, accuracy third, WPM fourth.
- Increase to 50 virtual participants before event day. Verify firewall, browser compatibility, server memory, and network stability on the actual lab equipment.

## Configuration and deployment

Environment overrides: `SECRET_KEY`, `DATABASE_URL`, `HOST`, `PORT`, `MAX_PLAYERS`, `DEFAULT_GROUP_SIZE`, and `COOKIE_SECURE=1` for HTTPS-only cookies. For public hosting, use HTTPS, a strong secret from a secret manager, secure cookies, explicit Socket.IO origin allowlists, a production WSGI/Socket.IO server, rate limiting, database backups, and a shared Socket.IO message queue plus a production database before scaling beyond one process. The built-in server is intended for local development/LAN use only.

## Troubleshooting

- **Admin login fails:** create the account with `flask --app app:create_app create-admin`; verify the username and that the right database is configured.
- **Students cannot reach the site:** confirm `HOST=0.0.0.0`, the host's LAN address, Windows Firewall rule, and that lab network isolation permits host connections.
- **Race page stays disconnected:** verify `/socket.io/` is reachable on the same host and port, reload the browser, and check the server log. Polling is enabled as a fallback transport.
- **No player is assigned:** create race groups after at least two registrations; check the active tournament and registration count.
- **Timer does not advance during pause:** pause intentionally freezes both the server timer and elapsed race time; resume from the admin dashboard.
- **Lost DB or instance secret:** restore both from the same backup. Rotating the secret logs all browser sessions out; it does not alter game results.

## Project files

- `app.py`: Flask application factory, routes, authorization checks, tournament administration, and Socket.IO event authorization.
- `models/`: SQLAlchemy persistence models.
- `game/`: typing challenge, scoring, ranking, tournament grouping, and race timing helpers.
- `templates/`, `static/`: responsive vanilla HTML/CSS/JS interface.
- `tests/`: rule/unit tests and the existing Socket.IO race integration test.
