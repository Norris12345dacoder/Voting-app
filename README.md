# Student Election Web App

This project is a Flask + MariaDB school election system with Ranked-Choice Voting (RCV / IRV), admin analytics, and AI-assisted admin tools.

## Features

- Student login with SID and password
- Candidate profile API (committee, academics, achievements, images)
- Candidate essay generation from OpenRouter
- Ranked ballot submission (multiple ordered choices)
- Optional blank vote submission
- Multiple elections, with one vote per student per election
- Admin creation of elections and candidates
- Admin login with protected dashboard
- Live IRV round computation and current standings
- CSV export of election results and IRV round data
- Admin SQL assistant (AI-generated read-only SQL)
- Friendly database-offline status handling

## Tech Stack

- Python 3.11
- Flask
- MariaDB
- OpenAI Python SDK (for AI SQL via OpenAI-compatible endpoint)
- OpenRouter API (candidate essay generation)
- HTML, CSS, jQuery
- Docker Compose (MariaDB + phpMyAdmin)

## Project Files

- `app.py`: Main Flask application logic
- `seed_data.sql`: Optional demo rows for local testing
- `patch.sql`: Reference SQL for the multi-election migration
- `templates/`: Jinja HTML templates
- `images/favicon.png`: Shared website favicon
- `static/style.css`: App styling
- `docker-compose.yml`: MariaDB and phpMyAdmin services
- `.env.example`: Environment variable template
- `diagram.md`: Current and legacy schema diagrams
- `APP_PY_LINE_BY_LINE.md`: Beginner-focused line-by-line explanation of app.py

## How It Works

### 1) Authentication

- Students use `/login`.
- Admins use `/admin`.
- Flask signed session cookies are used by route guards.

### 2) Candidate Data

- Students select an election; `/candidates` shows its candidates.
- `/api/candidate/<cid>` returns full candidate details.
- `/images/<filename>` serves candidate assets.
- `/api/candidate-essay/<cid>` generates a 3-paragraph candidate essay through OpenRouter.

### 3) Voting (Ranked Choice)

- Students submit ordered candidate preferences.
- Students may cast a blank vote.
- Every student is eligible for every election.
- The app checks whether the selected election is open and whether the student
  has already voted in it.
- Ballot insert and per-election voter status update happen in one DB
  transaction. Ballots do not store voter IDs.

### 4) Admin Results

- Admin dashboard computes IRV rounds from stored rankings.
- Admins can create elections, add candidates before the first ballot, and
  open or close voting separately for each election. New elections start closed.
- Current standings come from the latest IRV round.
- `/api/results` returns final-round totals as JSON.
- `/admin/export-results` exports election and per-round IRV data as CSV.

### 5) Admin SQL Assistant

- Admin asks a natural-language question.
- The AI produces one SQL query.
- The app accepts only a single read-only `SELECT` / `WITH` statement.
- Query executes against MariaDB and returns tabular JSON.
- Provider errors show the HTTP status or connection problem without exposing
  the API key or provider response.

## Environment Variables

Database:

- `DB_HOST`
- `DB_PORT`
- `DB_NAME`
- `DB_USER`
- `DB_PASSWORD`

Flask:

- `SECRET_KEY`
- `PORT`

AI SQL:

- `OPENAI_API_KEY` (or `OPENROUTER_API_KEY`)
- `OPENAI_BASE_URL` (optional)
- `AI_SQL_MODEL`
- `OPENROUTER_SQL_MODEL` (optional model override when using OpenRouter for SQL)

Candidate essay:

- `OPENROUTER_API_KEY`
- `OPENROUTER_API_BASE` (optional)
- `OPENROUTER_ESSAY_MODEL` (default: `mistralai/mistral-large-2512`)

Essay errors report the OpenRouter HTTP status without exposing the API key.
For example, 401 indicates an authentication problem, 402 points to credits,
and 429 indicates rate limiting. Network errors are reported separately.

## Setup

1. Start infra:

```bash
docker compose up -d
```

2. Create a Python 3.11 virtual environment:

```bash
python3.11 -m venv .venv
```

3. Install dependencies:

```bash
.venv/bin/python -m pip install -r requirements.txt
```

4. Create `.env` from `.env.example` and set secrets locally.

5. Start the app once to create or migrate the tables:

```bash
.venv/bin/python app.py
```

6. Optionally import demo data into an empty database:

```bash
mysql -h 127.0.0.1 -P 3306 -u voting_user -p voting_app < seed_data.sql
```

If port 5000 is occupied on macOS, run on 5001:

```bash
PORT=5001 .venv/bin/python app.py
```

7. Open in browser:

- App: `http://127.0.0.1:5000` (or `http://127.0.0.1:5001`)
- DB status page: `http://127.0.0.1:5000/database-status`
- phpMyAdmin: `http://127.0.0.1:8080`

phpMyAdmin login:

- Server: `mariadb`
- Username: `voting_user`
- Password: `voting_pass`

## Upgrading an existing database

Back up the database before starting the updated app, for example by exporting
it in phpMyAdmin. Startup creates the default **Chairperson Election**, carries
over the existing candidates, ballots, rankings, voting-open setting and voter
statuses, and adds multi-election constraints. Existing records are not deleted.
The old `voters.has_voted`, `ballots.voted_cid` and `election_settings` remain
for compatibility but are no longer used for current voting; do not edit them
to control an election.

MariaDB schema changes commit separately. If a migration fails, the app reports
the error instead of starting against a partially migrated database. Correct
the issue and restart to retry, or restore the backup. Stop other app instances
while upgrading.

`patch.sql` documents the SQL behind this automatic migration. It is a
one-time reference for the previous schema, not a script to rerun on an
already-migrated database.

## Tests

The workspace is configured to discover `unittest` tests in VS Code:

1. Select the project's `.venv` with **Python: Select Interpreter**.
2. Open **Testing** in the Activity Bar and select **Refresh Tests**.
3. Use **Run All Tests** or run an individual test from the Test Explorer.

If tests are not discovered, select **Python: Configure Tests** from the Command
Palette, choose **unittest**, the project root, and the `test_*.py` pattern.
Check the Python output panel for discovery errors.

The SQL tests require MariaDB to be running with the app's tables already
created. They use a temporary copy of the `voters` table and strict SQL mode,
so they do not change the stored election data. Database connection settings
come from the app's environment configuration.

## Demo Accounts

Import `seed_data.sql` first.

Student password: `student123`

- `S1001` - Amina Yusuf
- `S1002` - Brian Otieno
- `S1003` - Cynthia Wanjiku

Admin:

- Username: `admin`
- Password: `admin123`

## Notes

- Tables are auto-created by `init_db()` when app starts.
- If MariaDB is down, app serves a friendly status page instead of crashing every route.
- Ballots support ranked choices and blank votes.
- SQL assistant is intentionally restricted to read-only queries.
- Never commit `.env` with real API keys.
        

