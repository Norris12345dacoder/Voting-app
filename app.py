from __future__ import annotations

import json
import os
import re
import csv
from datetime import datetime
from functools import wraps
from io import StringIO
from urllib import error as urllib_error
from urllib import request as urllib_request

import mysql.connector
from dotenv import load_dotenv
from flask import Flask, Response, jsonify, redirect, render_template, request, send_from_directory, session, url_for
from mysql.connector import Error as MySQLError
from openai import OpenAI
from werkzeug.security import check_password_hash


load_dotenv(override=True)


app = Flask(__name__)
# For production, set SECRET_KEY as an environment variable.
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "change-this-secret-key")

IMAGES_DIR = os.path.join(app.root_path, "images")
SUPPORTED_IMAGE_EXTENSIONS = ("png", "jpg", "jpeg", "webp", "gif")
PLAN_IMAGE_PATTERN = re.compile(r"c(?P<candidate>\d+)\D*(?P<page>\d+)", flags=re.IGNORECASE)

DB_CONFIG = {
    "host": os.environ.get("DB_HOST", "127.0.0.1"),
    "port": int(os.environ.get("DB_PORT", "3306")),
    "database": os.environ.get("DB_NAME", "voting_app"),
    "user": os.environ.get("DB_USER", "voting_user"),
    "password": os.environ.get("DB_PASSWORD", "voting_pass"),
}

OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "")
OPENROUTER_API_BASE = os.environ.get("OPENROUTER_API_BASE", "https://openrouter.ai/api/v1").rstrip("/")
OPENROUTER_ESSAY_MODEL = os.environ.get("OPENROUTER_ESSAY_MODEL", "mistralai/mistral-large")
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
OPENAI_BASE_URL = os.environ.get("OPENAI_BASE_URL", "").rstrip("/")
AI_SQL_MODEL = os.environ.get("AI_SQL_MODEL", "gpt-4.1-mini")
AI_SQL_API_KEY = OPENAI_API_KEY or OPENROUTER_API_KEY
AI_SQL_BASE_URL = OPENAI_BASE_URL or (OPENROUTER_API_BASE if OPENROUTER_API_KEY else "")
if not OPENAI_API_KEY and OPENROUTER_API_KEY and AI_SQL_MODEL == "gpt-4.1-mini":
    AI_SQL_MODEL = os.environ.get("OPENROUTER_SQL_MODEL", OPENROUTER_ESSAY_MODEL)


def candidate_number_from_cid(cid: str) -> int:
    """Extract candidate number from CID values like C001, C002, C003."""
    match = re.search(r"(\d+)$", cid or "")
    if not match:
        return 0
    return int(match.group(1).lstrip("0") or "0")


def parse_plan_image_filename(filename: str) -> tuple[int, int] | None:
    """Parse candidate and page numbers from names like img-c1-2.png."""
    stem = os.path.splitext(filename)[0]
    match = PLAN_IMAGE_PATTERN.search(stem)
    if not match:
        return None
    return int(match.group("candidate")), int(match.group("page"))


def get_plan_image_urls(candidate_id: str) -> list[str]:
    """Build sorted plan image URLs for a specific candidate."""
    candidate_number = candidate_number_from_cid(candidate_id)
    if candidate_number <= 0 or not os.path.isdir(IMAGES_DIR):
        return []

    matches: list[tuple[int, str]] = []
    for filename in os.listdir(IMAGES_DIR):
        extension = os.path.splitext(filename)[1].lower().lstrip(".")
        if extension not in SUPPORTED_IMAGE_EXTENSIONS:
            continue

        parsed = parse_plan_image_filename(filename)
        if not parsed:
            continue

        mapped_candidate, page = parsed
        if mapped_candidate == candidate_number:
            matches.append((page, filename))

    matches.sort(key=lambda item: (item[0], item[1]))
    return [url_for("candidate_image", filename=filename) for _, filename in matches]


def get_profile_image_url(candidate_id: str) -> str | None:
    """Resolve profile images named like img-chair1.png by candidate number."""
    candidate_number = candidate_number_from_cid(candidate_id)
    if candidate_number <= 0:
        return None

    for extension in SUPPORTED_IMAGE_EXTENSIONS:
        filename = f"img-chair{candidate_number}.{extension}"
        if os.path.isfile(os.path.join(IMAGES_DIR, filename)):
            return url_for("candidate_image", filename=filename)
    return None


class DBConnection:
    """Small helper that preserves the app's simple execute/fetch style."""

    def __init__(self, connection):
        self.connection = connection

    def cursor(self, *args, **kwargs):
        return self.connection.cursor(*args, **kwargs)

    def execute(self, query, params=None):
        cursor = self.connection.cursor(dictionary=True)
        cursor.execute(query, params or ())
        return cursor

    def commit(self):
        self.connection.commit()

    def rollback(self):
        self.connection.rollback()

    def close(self):
        self.connection.close()


def get_db():
    """Create a MariaDB connection with dictionary-style rows."""
    return DBConnection(mysql.connector.connect(**DB_CONFIG))


def database_is_available() -> bool:
    """Check whether MariaDB can be reached with the current settings."""
    try:
        connection = mysql.connector.connect(**DB_CONFIG)
        connection.close()
        return True
    except MySQLError:
        return False


def init_db() -> None:
    """Create tables and the minimal default rows needed by the app."""
    connection = get_db()
    cursor = connection.cursor(dictionary=True)

    # Keep schema creation idempotent so the app can restart safely.
    schema_statements = [
        """
        CREATE TABLE IF NOT EXISTS voters (
            sid VARCHAR(32) PRIMARY KEY,
            password_hash VARCHAR(255) NOT NULL,
            name VARCHAR(255) NOT NULL,
            class CHAR(2) NOT NULL,
            class_no VARCHAR(100) NOT NULL,
            has_voted TINYINT(1) NOT NULL DEFAULT 0
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS candidates (
            cid VARCHAR(32) PRIMARY KEY,
            c_name VARCHAR(255) NOT NULL,
            c_chair VARCHAR(100) NOT NULL,
            slogan VARCHAR(255) NOT NULL,
            logo_url VARCHAR(255) NOT NULL,
            plan_url VARCHAR(255) NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS committee_members (
            member_id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
            cid VARCHAR(32) NOT NULL,
            student_name VARCHAR(255) NOT NULL,
            role VARCHAR(100) NOT NULL,
            FOREIGN KEY (cid) REFERENCES candidates (cid) ON DELETE CASCADE
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS chair_academics (
            acad_id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
            cid VARCHAR(32) NOT NULL,
            subject VARCHAR(255) NOT NULL,
            score VARCHAR(50) NOT NULL,
            FOREIGN KEY (cid) REFERENCES candidates (cid) ON DELETE CASCADE
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS chair_achievement (
            achieve_id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
            cid VARCHAR(32) NOT NULL,
            achievement VARCHAR(255) NOT NULL,
            FOREIGN KEY (cid) REFERENCES candidates (cid) ON DELETE CASCADE
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS ballots (
            ballot_id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
            voted_cid VARCHAR(32) NOT NULL,
            timestamp DATETIME NOT NULL,
            FOREIGN KEY (voted_cid) REFERENCES candidates (cid) ON DELETE RESTRICT
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS election_settings (
            id INT PRIMARY KEY,
            voting_open TINYINT(1) NOT NULL DEFAULT 1
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS admins (
            admin_id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
            username VARCHAR(255) NOT NULL UNIQUE,
            password_hash VARCHAR(255) NOT NULL
        )
        """,
    ]

    for statement in schema_statements:
        cursor.execute(statement)

    cursor.execute("ALTER TABLE voters MODIFY COLUMN class CHAR(2) NOT NULL")

    cursor.execute("SELECT COUNT(*) AS count FROM election_settings")
    setting_count = cursor.fetchone()["count"]
    if setting_count == 0:
        # Start with voting open for the first run.
        cursor.execute("INSERT INTO election_settings (id, voting_open) VALUES (1, 1)")

    connection.commit()
    cursor.close()
    connection.close()


def strip_code_fences(text: str) -> str:
    """Remove markdown fences that AI tools sometimes wrap around SQL."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:sql)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def is_read_only_sql(sql: str) -> bool:
    """Allow only a single read-only SQL statement."""
    statement = sql.strip().rstrip(";")
    if not statement:
        return False
    if ";" in statement:
        return False
    if not re.match(r"^(select|with)\b", statement, flags=re.IGNORECASE):
        return False
    forbidden = r"\b(insert|update|delete|drop|alter|truncate|create|grant|revoke|replace|call|set)\b"
    return re.search(forbidden, statement, flags=re.IGNORECASE) is None


def generate_sql_with_ai(prompt: str) -> str:
    """Generate a read-only SQL statement from an admin question using an external AI model."""
    prompt = prompt.strip()
    if not prompt:
        raise ValueError("Please enter a question for the database assistant.")
    if not AI_SQL_API_KEY:
        raise ValueError("AI SQL is not configured. Set OPENAI_API_KEY or OPENROUTER_API_KEY in your environment.")

    client_kwargs = {"api_key": AI_SQL_API_KEY}
    if AI_SQL_BASE_URL:
        client_kwargs["base_url"] = AI_SQL_BASE_URL
    client = OpenAI(**client_kwargs)

    completion = client.chat.completions.create(
        model=AI_SQL_MODEL,
        temperature=0,
        messages=[
            {
                "role": "system",
                "content": (
                    "You are a SQL assistant for a school election platform using MariaDB. "
                    "Generate exactly one read-only SQL query and output SQL only with no markdown, no comments, and no explanation. "
                    "If the user's request is unrelated to this database or cannot be answered from this schema, output exactly: unrelated "
                    "Use only SELECT or WITH. Never output INSERT, UPDATE, DELETE, DROP, ALTER, TRUNCATE, CREATE, GRANT, REVOKE, REPLACE, CALL, SET, or multiple statements. "
                    "Domain semantics: The election is single-position for student association chairperson. In user language, chairman, chairmen, and chairperson mean the same role. "
                    "Each record in candidates represents one candidate running for this single chairperson position. "
                    "Table voters: sid (PK), password_hash, name, class (CHAR(2), e.g. 4A), class_no, has_voted (0/1). "
                    "Table candidates: cid (PK), c_name (candidate name), c_chair (position label, usually Chairperson), slogan, logo_url, plan_url. "
                    "Table ballots: ballot_id (PK), voted_cid (FK to candidates.cid), timestamp (vote time). Each ballot is one submitted vote. "
                    "Table committee_members: member_id (PK), cid (FK to candidates.cid), student_name, role. This stores campaign team members for each candidate. "
                    "Table chair_academics: acad_id (PK), cid (FK to candidates.cid), subject, score. This stores academic records for each candidate's chairperson profile. "
                    "Table chair_achievement: achieve_id (PK), cid (FK to candidates.cid), achievement. This stores achievements for each candidate's chairperson profile. "
                    "Table election_settings: id (PK, single row id=1), voting_open (0/1). "
                    "Table admins: admin_id (PK), username, password_hash. "
                    "Relationship summary: candidates 1-to-many committee_members, chair_academics, chair_achievement, and ballots. ballots.voted_cid joins to candidates.cid. "
                    "voters.has_voted indicates whether that voter has cast a ballot, but ballots does not store sid. "
                    "When asked for results, ranking, winners, or vote counts, aggregate ballots by candidate and include candidates with zero votes using LEFT JOIN from candidates to ballots. "
                    "Prefer stable output ordering with ORDER BY for lists."
                ),
            },
            {"role": "user", "content": prompt},
        ],
    )

    content = completion.choices[0].message.content if completion.choices else ""
    cleaned = strip_code_fences(content or "")
    if not cleaned:
        raise ValueError("AI did not return a SQL query. Please try again.")
    return cleaned


def execute_read_only_sql(sql: str):
    """Execute a validated read-only SQL query and return rows plus column names."""
    connection = get_db()
    cursor = connection.execute(sql.strip().rstrip(";"))
    rows = cursor.fetchall()
    columns = [column[0] for column in cursor.description] if cursor.description else []
    connection.close()
    return columns, [dict(row) for row in rows]


def get_candidate_db_connection():
    """Create a plain MariaDB connection for candidate essay generation."""
    return mysql.connector.connect(**DB_CONFIG)


def fetch_candidate_profile(candidate_id: str) -> dict:
    """Load the candidate profile, committee, academics, and achievements."""
    connection = get_candidate_db_connection()
    cursor = connection.cursor(dictionary=True)

    cursor.execute("SELECT * FROM candidates WHERE cid = %s", (candidate_id,))
    candidate = cursor.fetchone()
    if candidate is None:
        cursor.close()
        connection.close()
        raise ValueError(f"Candidate '{candidate_id}' was not found.")

    cursor.execute(
        "SELECT student_name, role FROM committee_members WHERE cid = %s ORDER BY member_id ASC",
        (candidate_id,),
    )
    committee_members = cursor.fetchall()

    cursor.execute(
        "SELECT subject, score FROM chair_academics WHERE cid = %s ORDER BY acad_id ASC",
        (candidate_id,),
    )
    academics = cursor.fetchall()

    cursor.execute(
        "SELECT achievement FROM chair_achievement WHERE cid = %s ORDER BY achieve_id ASC",
        (candidate_id,),
    )
    achievements = cursor.fetchall()

    cursor.close()
    connection.close()

    return {
        "candidate": candidate,
        "committee_members": committee_members,
        "academics": academics,
        "achievements": achievements,
    }


def join_with_and(items: list[str]) -> str:
    """Join short phrases into a natural language list."""
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return f"{items[0]} and {items[1]}"
    return ", ".join(items[:-1]) + f", and {items[-1]}"


def build_candidate_essay_prompt(profile: dict) -> str:
    """Build the user prompt for candidate essay generation."""
    candidate = profile["candidate"]
    committee_members = profile["committee_members"]
    academics = profile["academics"]
    achievements = profile["achievements"]

    committee_summary = join_with_and(
        [f"{member['student_name']} as {member['role']}" for member in committee_members[:3]]
    )
    academic_summary = join_with_and(
        [f"{record['subject']} ({record['score']})" for record in academics[:3]]
    )
    achievement_summary = join_with_and(
        [item["achievement"] for item in achievements[:3]]
    )

    return (
        f"Candidate name: {candidate['c_name']}. Position: {candidate['c_chair']}. Slogan: {candidate['slogan']}. "
        f"Committee summary: {committee_summary or 'No committee members listed'}. "
        f"Academic summary: {academic_summary or 'No academic records listed'}. "
        f"Achievement summary: {achievement_summary or 'No achievements listed'}."
    )


def generate_candidate_essay(profile: dict) -> str:
    """Generate a three-paragraph candidate essay with a hosted OpenRouter model."""
    if not OPENROUTER_API_KEY:
        raise ValueError("Candidate essay generation is not configured. Set OPENROUTER_API_KEY in your environment.")

    system_prompt = (
        "You are writing a persuasive school election essay. "
        "Return exactly three paragraphs and nothing else. "
        "Paragraph 1 must introduce the candidate. "
        "Paragraph 2 must introduce the chairperson himself using the academic, committee, and achievement information. "
        "Paragraph 3 must explain why students should vote for him. "
        "Use he/him pronouns. "
        "Do not use headings, bullets, numbering, or markdown."
    )
    user_prompt = build_candidate_essay_prompt(profile)
    request_body = {
        "model": OPENROUTER_ESSAY_MODEL,
        "temperature": 0.7,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    request_object = urllib_request.Request(
        f"{OPENROUTER_API_BASE}/chat/completions",
        data=json.dumps(request_body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        },
        method="POST",
    )

    try:
        with urllib_request.urlopen(request_object, timeout=60) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib_error.URLError, TimeoutError, ValueError) as exc:
        raise ValueError(
            f"Candidate essay generation failed. Check that OPENROUTER_API_KEY is valid and that the model '{OPENROUTER_ESSAY_MODEL}' is available on {OPENROUTER_API_BASE}."
        ) from exc

    choices = payload.get("choices", []) if isinstance(payload, dict) else []
    essay = ""
    if choices and isinstance(choices[0], dict):
        message = choices[0].get("message", {})
        if isinstance(message, dict):
            essay = message.get("content", "") or ""
    essay = essay.strip()
    if not essay:
        raise ValueError("The essay model returned no text.")
    return essay


@app.before_request
def block_requests_when_database_is_down():
    # Keep the Flask server reachable and show a friendly message if MariaDB is offline.
    if request.endpoint in {None, "static", "database_status"}:
        return None
    if not database_is_available():
        return (
            render_template(
                "database_error.html",
                db_host=DB_CONFIG["host"],
                db_port=DB_CONFIG["port"],
                db_name=DB_CONFIG["database"],
            ),
            503,
        )
    return None


def login_required(view):
    """Allow access only when a voter session exists."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        if "voter_sid" not in session:
            return redirect(url_for("login"))
        return view(*args, **kwargs)

    return wrapper


def admin_required(view):
    """Allow access only when an admin session exists."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not session.get("admin_logged_in"):
            return redirect(url_for("admin_login"))
        return view(*args, **kwargs)

    return wrapper


def election_is_open() -> bool:
    """Read current election status from settings table."""
    connection = get_db()
    setting = connection.execute("SELECT voting_open FROM election_settings WHERE id = 1").fetchone()
    connection.close()
    return bool(setting["voting_open"]) if setting else False


@app.route("/")
def index():
    # Route users directly to the correct landing page based on session.
    if session.get("admin_logged_in"):
        return redirect(url_for("admin_results"))
    if session.get("voter_sid"):
        return redirect(url_for("home"))
    return redirect(url_for("login"))


@app.route("/database-status")
def database_status():
    # Simple page for checking whether MariaDB is reachable.
    return render_template(
        "database_error.html",
        db_host=DB_CONFIG["host"],
        db_port=DB_CONFIG["port"],
        db_name=DB_CONFIG["database"],
        db_available=database_is_available(),
    )


@app.route("/login", methods=["GET", "POST"])
def login():
    # Student login using SID + password hash verification.
    error = None
    if request.method == "POST":
        sid = request.form.get("sid", "").strip()
        password = request.form.get("password", "")
        connection = get_db()
        voter = connection.execute("SELECT * FROM voters WHERE sid = %s", (sid,)).fetchone()
        connection.close()

        if voter and check_password_hash(voter["password_hash"], password):
            session.clear()
            session["voter_sid"] = voter["sid"]
            session["voter_name"] = voter["name"]
            return redirect(url_for("home"))

        error = "Invalid ID or password."

    return render_template("login.html", error=error)


@app.route("/logout")
def logout():
    # Clear both student and admin sessions.
    session.clear()
    return redirect(url_for("login"))


@app.route("/home")
@login_required
def home():
    # Home page shows intro text and election status.
    connection = get_db()
    voter = connection.execute("SELECT * FROM voters WHERE sid = %s", (session["voter_sid"],)).fetchone()
    connection.close()
    return render_template("home.html", voter=voter, election_open=election_is_open())


@app.route("/candidates")
@login_required
def candidates():
    # Candidate list used by the jQuery dropdown selector.
    connection = get_db()
    candidates = connection.execute("SELECT cid, c_name FROM candidates ORDER BY c_name ASC").fetchall()
    connection.close()
    return render_template("candidates.html", candidates=candidates)


@app.route("/images/<path:filename>")
@login_required
def candidate_image(filename: str):
    """Serve candidate assets from the local images folder."""
    return send_from_directory(IMAGES_DIR, filename)


@app.route("/api/candidate/<cid>")
@login_required
def candidate_api(cid: str):
    # JSON endpoint for candidate details, loaded dynamically by jQuery.
    connection = get_db()
    candidate = connection.execute("SELECT * FROM candidates WHERE cid = %s", (cid,)).fetchone()
    if candidate is None:
        connection.close()
        return jsonify({"error": "Candidate not found"}), 404

    committee = connection.execute(
        "SELECT student_name, role FROM committee_members WHERE cid = %s ORDER BY member_id ASC",
        (cid,),
    ).fetchall()
    academics = connection.execute(
        "SELECT subject, score FROM chair_academics WHERE cid = %s ORDER BY acad_id ASC",
        (cid,),
    ).fetchall()
    achievements = connection.execute(
        "SELECT achievement FROM chair_achievement WHERE cid = %s ORDER BY achieve_id ASC",
        (cid,),
    ).fetchall()
    connection.close()
    profile_image_url = get_profile_image_url(cid)
    plan_images = get_plan_image_urls(cid)

    return jsonify(
        {
            "cid": candidate["cid"],
            "c_name": candidate["c_name"],
            "c_chair": candidate["c_chair"],
            "slogan": candidate["slogan"],
            "logo_url": candidate["logo_url"],
            "plan_url": candidate["plan_url"],
            "profile_image_url": profile_image_url,
            "plan_images": plan_images,
            "committee": [dict(row) for row in committee],
            "academics": [dict(row) for row in academics],
            "achievements": [dict(row) for row in achievements],
        }
    )


@app.route("/api/candidate-essay/<cid>")
@login_required
def candidate_essay_api(cid: str):
    # Generate a 3-paragraph essay from the candidate profile using the external AI model.
    try:
        profile = fetch_candidate_profile(cid)
        essay = generate_candidate_essay(profile)
        return jsonify({"cid": cid, "essay": essay})
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 404
    except MySQLError:
        return jsonify({"error": "The candidate essay could not be generated right now."}), 502
    except Exception:
        return jsonify({"error": "The candidate essay could not be generated right now."}), 502


@app.route("/vote", methods=["GET", "POST"])
@login_required
def vote():
    # Voting route enforces one vote per student.
    connection = get_db()
    voter = connection.execute("SELECT * FROM voters WHERE sid = %s", (session["voter_sid"],)).fetchone()
    candidates = connection.execute("SELECT cid, c_name FROM candidates ORDER BY c_name ASC").fetchall()
    election_open = election_is_open()
    error = None
    success = None

    if request.method == "POST":
        selected_cid = request.form.get("candidate_id", "").strip()
        if not election_open:
            error = "Voting is currently closed."
        elif voter["has_voted"]:
            error = "You have already voted."
        else:
            selected_candidate = connection.execute("SELECT cid FROM candidates WHERE cid = %s", (selected_cid,)).fetchone()
            if selected_candidate is None:
                error = "Please select a valid candidate."
            else:
                try:
                    # Transaction keeps ballot insert and voter status update in sync.
                    connection.execute("START TRANSACTION")
                    connection.execute(
                        "INSERT INTO ballots (voted_cid, timestamp) VALUES (%s, %s)",
                        (selected_cid, datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")),
                    )
                    connection.execute("UPDATE voters SET has_voted = 1 WHERE sid = %s", (session["voter_sid"],))
                    connection.commit()
                    success = "Your vote has been submitted successfully."
                    voter = connection.execute("SELECT * FROM voters WHERE sid = %s", (session["voter_sid"],)).fetchone()
                except MySQLError:
                    connection.rollback()
                    error = "Unable to submit your vote right now."

    can_vote = election_open and not bool(voter["has_voted"])
    connection.close()
    return render_template(
        "vote.html",
        voter=voter,
        candidates=candidates,
        election_open=election_open,
        can_vote=can_vote,
        error=error,
        success=success,
    )


@app.route("/admin", methods=["GET", "POST"])
def admin_login():
    # Admin login is separate from student login.
    error = None
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        connection = get_db()
        admin = connection.execute("SELECT * FROM admins WHERE username = %s", (username,)).fetchone()
        connection.close()

        if admin and check_password_hash(admin["password_hash"], password):
            session.clear()
            session["admin_logged_in"] = True
            session["admin_username"] = admin["username"]
            return redirect(url_for("admin_results"))

        error = "Invalid admin credentials."

    return render_template("admin_login.html", error=error)


@app.route("/admin/results")
@admin_required
def admin_results():
    # Aggregate live totals per candidate for the admin dashboard.
    connection = get_db()
    results = connection.execute(
        """
        SELECT c.cid, c.c_name, COUNT(b.ballot_id) AS votes
        FROM candidates c
        LEFT JOIN ballots b ON c.cid = b.voted_cid
        GROUP BY c.cid, c.c_name
        ORDER BY votes DESC, c.c_name ASC
        """
    ).fetchall()
    total_voters = connection.execute("SELECT COUNT(*) AS count FROM voters").fetchone()["count"]
    voted_count = connection.execute("SELECT COUNT(*) AS count FROM voters WHERE has_voted = 1").fetchone()["count"]
    connection.close()
    max_votes = max((int(row["votes"]) for row in results), default=0)
    total_votes = sum(int(row["votes"]) for row in results)
    turnout = round((voted_count / total_voters) * 100, 1) if total_voters else 0.0
    return render_template(
        "admin_results.html",
        results=results,
        max_votes=max_votes,
        total_votes=total_votes,
        turnout=turnout,
        voting_open=election_is_open(),
        admin_username=session.get("admin_username", "admin"),
    )


@app.route("/admin/export-results")
@admin_required
def export_results():
    # Download the current results as a CSV file for evidence and reporting.
    connection = get_db()
    results = connection.execute(
        """
        SELECT c.cid, c.c_name, COUNT(b.ballot_id) AS votes
        FROM candidates c
        LEFT JOIN ballots b ON c.cid = b.voted_cid
        GROUP BY c.cid, c.c_name
        ORDER BY votes DESC, c.c_name ASC
        """
    ).fetchall()
    total_voters = connection.execute("SELECT COUNT(*) AS count FROM voters").fetchone()["count"]
    voted_count = connection.execute("SELECT COUNT(*) AS count FROM voters WHERE has_voted = 1").fetchone()["count"]
    connection.close()

    total_votes = sum(int(row["votes"]) for row in results)
    turnout = round((voted_count / total_voters) * 100, 1) if total_voters else 0.0

    buffer = StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["generated_at", datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")])
    writer.writerow(["voting_open", "yes" if election_is_open() else "no"])
    writer.writerow(["total_voters", total_voters])
    writer.writerow(["voted_count", voted_count])
    writer.writerow(["turnout_percent", turnout])
    writer.writerow(["total_votes", total_votes])
    writer.writerow([])
    writer.writerow(["cid", "candidate", "votes", "percentage"])

    for row in results:
        votes = int(row["votes"])
        percentage = round((votes / total_votes) * 100, 1) if total_votes else 0.0
        writer.writerow([row["cid"], row["c_name"], votes, percentage])

    csv_content = buffer.getvalue()
    buffer.close()

    response = Response(csv_content, mimetype="text/csv")
    response.headers["Content-Disposition"] = 'attachment; filename="election_results.csv"'
    return response


@app.route("/admin/toggle-voting", methods=["POST"])
@admin_required
def toggle_voting():
    # Simple open/close switch for voting.
    connection = get_db()
    current = connection.execute("SELECT voting_open FROM election_settings WHERE id = 1").fetchone()["voting_open"]
    connection.execute("UPDATE election_settings SET voting_open = %s WHERE id = 1", (0 if current else 1,))
    connection.commit()
    connection.close()
    return redirect(url_for("admin_results"))


@app.route("/api/results")
@admin_required
def api_results():
    # JSON results endpoint (useful for optional auto-refresh in frontend).
    connection = get_db()
    rows = connection.execute(
        """
        SELECT c.cid, c.c_name, COUNT(b.ballot_id) AS votes
        FROM candidates c
        LEFT JOIN ballots b ON c.cid = b.voted_cid
        GROUP BY c.cid, c.c_name
        ORDER BY votes DESC, c.c_name ASC
        """
    ).fetchall()
    connection.close()
    return jsonify([dict(row) for row in rows])


@app.route("/admin/query-assistant", methods=["POST"])
@admin_required
def admin_query_assistant():
    # Translate a natural-language question into a read-only SQL query and run it.
    payload = request.get_json(silent=True) or request.form
    prompt = payload.get("prompt", "").strip()

    try:
        sql = generate_sql_with_ai(prompt)
        if sql.strip().lower() == "unrelated":
            return jsonify({"error": "unrelated"}), 400
        if not is_read_only_sql(sql):
            return jsonify({"error": "Only a single read-only SELECT query is allowed."}), 400

        print(f"[AI SQL] {sql}")

        columns, rows = execute_read_only_sql(sql)
        return jsonify(
            {
                "columns": columns,
                "rows": rows,
                "row_count": len(rows),
                "source": "ai",
            }
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except MySQLError:
        return jsonify({"error": "The generated SQL could not be executed."}), 400
    except Exception:
        return jsonify({"error": "Unable to generate SQL from the AI model right now."}), 502


if __name__ == "__main__":
    try:
        init_db()
    except MySQLError as exc:
        print(f"MariaDB is not available yet: {exc}")
    app.run(debug=True, host="127.0.0.1", port=int(os.environ.get("PORT", "5000")))
