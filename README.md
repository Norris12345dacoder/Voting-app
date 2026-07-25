# Student Election Web App

This is a simple Flask web app for a school student association election.

## Features

- Student login with ID and password
- Home page with a short introduction
- Candidate information page with committee members, academic records, and achievements
- Voting page with a candidate drop-down list
- Admin login and live vote results
- Admin SQL assistant for natural-language database queries
- One-vote-per-student enforcement

## Tech Stack

- Python 3.11
- Flask
- MariaDB
- phpMyAdmin for database viewing
- HTML, CSS, and jQuery

## Project Files

- `app.py` - Flask application and backend logic
- `seed_data.sql` - optional demo data for manual import into MariaDB
- `templates/` - HTML pages rendered by Flask
- `static/style.css` - site styling
- `docker-compose.yml` - starts MariaDB and phpMyAdmin
- `.env.example` - environment variables for Flask and MariaDB
- `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `AI_SQL_MODEL` - external AI SQL assistant settings
- `OPENROUTER_API_KEY`, `OPENROUTER_API_BASE`, `OPENROUTER_ESSAY_MODEL` - OpenRouter settings for candidate essay generation
- `diagram.md` - original database structure reference

## How It Works

### Student login

Students log in with their SID and password. The app checks the `voters` table in MariaDB and stores the session server-side.

### Candidate information

The candidate page loads data from the database and shows:

- candidate name
- chairmanship position
- slogan
- committee members
- academic results
- achievements
- a three-paragraph candidate essay generated through OpenRouter with a non-OpenAI/Anthropic/Google model

### Voting

Students can select one candidate and submit a vote. The backend:

1. checks that voting is open
2. checks that the student has not voted yet
3. inserts a ballot
4. marks the student as having voted
5. commits both actions in one transaction

### Admin results

Admins log in separately and can see live vote totals. Results remain visible during and after voting.

The admin dashboard also includes an SQL assistant section. You can type a natural-language question, let the assistant generate a read-only SQL query, and run it against the database.

The SQL assistant uses an external AI model through the OpenAI Python SDK. Set `OPENAI_API_KEY` and `AI_SQL_MODEL` to enable it. If you are using a compatible hosted endpoint, set `OPENAI_BASE_URL` as well.

The candidate essay on the candidate information page uses OpenRouter with `mistralai/mistral-large` by default. Set `OPENROUTER_API_KEY` to enable it, and optionally override `OPENROUTER_API_BASE` or `OPENROUTER_ESSAY_MODEL`.

### Database tools

MariaDB is the main database server, and phpMyAdmin is used to inspect tables, rows, and live changes.

## Demo Accounts

The app does not store demo rows inside the Python code. If you want the sample voters, candidates, and admin account, import `seed_data.sql` into MariaDB after the tables are created.

### Student accounts

Password for all demo students: `student123`

- `S1001` - Amina Yusuf
- `S1002` - Brian Otieno
- `S1003` - Cynthia Wanjiku

### Admin account

- Username: `admin`
- Password: `admin123`

## Setup

1. Start MariaDB and phpMyAdmin:

```bash
docker compose up -d
```

2. Install dependencies:

```bash
pip install -r requirements.txt
```

3. Create a local `.env` file from `.env.example` if you want to override defaults.

Do not put real API keys in tracked source files. Put `OPENROUTER_API_KEY` and any other secrets only in your local `.env` file or in deployment platform secrets.

4. Optionally import the demo data:

```bash
mysql -h 127.0.0.1 -P 3306 -u voting_user -p voting_app < seed_data.sql
```

5. Run the app:

```bash
python app.py
```

If port 5000 is occupied on macOS (for example by Control Center / AirPlay Receiver), run the app on 5001 and forward local port 5000 to 5001:

```bash
PORT=5001 /Users/norris/Downloads/voting_app/.venv/bin/python app.py
```

In another terminal, enable local forwarding:

```bash
./scripts/enable_local_5000.sh
```

To remove forwarding later:

```bash
./scripts/disable_local_5000.sh
```

6. Open the app in your browser:

```text
http://127.0.0.1:5000
```

If the database is not ready yet, open this status page first:

```text
http://127.0.0.1:5000/database-status
```

7. Open phpMyAdmin in your browser:

```text
http://127.0.0.1:8080
```

Use these login details in phpMyAdmin:

- Server: `mariadb`
- Username: `voting_user`
- Password: `voting_pass`

## Notes

- The app creates the MariaDB tables automatically the first time it runs.
- Demo rows live in `seed_data.sql`, not in `app.py`.
- If MariaDB is down, the Flask app still opens and shows a database status page instead of refusing the connection.
- The election is single-position.
- The SQL assistant only allows read-only queries.
- The SQL assistant is external-model based and does not use local rule-based SQL generation.
- Keep `.env` out of version control so reviewers cannot see your API keys.
- Candidate information is pulled from the schema structure in `diagram.md`.
- You can edit the intro text and sample data later without changing the app flow.

## Suggested Next Improvements

- Replace demo accounts with real school data
- Add an explicit admin control for opening and closing voting
- Add CSV export for final results
- Add stronger password rules for production use


