# Student Election Web App

This project is a Flask + MariaDB school election system with Ranked-Choice Voting (RCV / IRV), admin analytics, and AI-assisted admin tools.

## Features

- Student login with SID and password
- Candidate profile API (committee, academics, achievements, images)
- Candidate essay generation from OpenRouter
- Ranked ballot submission (multiple ordered choices)
- Optional blank vote submission
- One-vote-per-student enforcement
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
- `templates/`: Jinja HTML templates
- `static/style.css`: App styling
- `docker-compose.yml`: MariaDB and phpMyAdmin services
- `.env.example`: Environment variable template
- `diagram.md`: Original schema reference
- `APP_PY_LINE_BY_LINE.md`: Beginner-focused line-by-line explanation of app.py

## How It Works

### 1) Authentication

- Students use `/login`.
- Admins use `/admin`.
- Sessions are stored server-side and used by route guards.

### 2) Candidate Data

- `/candidates` shows candidate list.
- `/api/candidate/<cid>` returns full candidate details.
- `/images/<filename>` serves candidate assets.
- `/api/candidate-essay/<cid>` generates a 3-paragraph candidate essay through OpenRouter.

### 3) Voting (Ranked Choice)

- Students submit ordered candidate preferences.
- Students may cast a blank vote.
- The app verifies election-open state and one-vote-only rule.
- Ballot insert and voter status update happen in one DB transaction.

### 4) Admin Results

- Admin dashboard computes IRV rounds from stored rankings.
- Current standings come from the latest IRV round.
- `/api/results` returns final-round totals as JSON.
- `/admin/export-results` exports election and per-round IRV data as CSV.

### 5) Admin SQL Assistant

- Admin asks a natural-language question.
- The AI produces one SQL query.
- The app accepts only a single read-only `SELECT` / `WITH` statement.
- Query executes against MariaDB and returns tabular JSON.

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

Candidate essay:

- `OPENROUTER_API_KEY`
- `OPENROUTER_API_BASE` (optional)
- `OPENROUTER_ESSAY_MODEL` (default: `mistralai/mistral-large`)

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

5. Optionally import demo data:

```bash
mysql -h 127.0.0.1 -P 3306 -u voting_user -p voting_app < seed_data.sql
```

6. Run app:

```bash
.venv/bin/python app.py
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
        

