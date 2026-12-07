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
from flask import Flask, Response, abort, flash, jsonify, redirect, render_template, request, send_from_directory, session, url_for
from mysql.connector import Error as MySQLError
from openai import APIConnectionError, APIError, APIStatusError, APITimeoutError, OpenAI
from werkzeug.security import check_password_hash


load_dotenv(override=True)


## how flask works
## cookies
## API
## How SQL in this app works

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
OPENROUTER_ESSAY_MODEL = os.environ.get("OPENROUTER_ESSAY_MODEL", "mistralai/mistral-large-2512")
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


def resolve_image_slot(candidate_id: str, configured_slot: int | None = None) -> int:
    """Resolve candidate image slot from DB mapping, with CID-number fallback."""
    if configured_slot and configured_slot > 0:
        return configured_slot
    return candidate_number_from_cid(candidate_id)


def parse_plan_image_filename(filename: str) -> tuple[int, int] | None:
    """Parse candidate and page numbers from names like img-c1-2.png."""
    stem = os.path.splitext(filename)[0]
    match = PLAN_IMAGE_PATTERN.search(stem)
    if not match:
        return None
    return int(match.group("candidate")), int(match.group("page"))


def get_plan_image_urls(candidate_id: str, configured_slot: int | None = None) -> list[str]:
    """Build sorted plan image URLs for a specific candidate."""
    candidate_number = resolve_image_slot(candidate_id, configured_slot)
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


def get_profile_image_url(candidate_id: str, configured_slot: int | None = None) -> str | None:
    """Resolve profile images named like img-chair1.png by candidate number."""
    candidate_number = resolve_image_slot(candidate_id, configured_slot)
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
            voted_cid VARCHAR(32) NULL,
            timestamp DATETIME NOT NULL,
            is_blank TINYINT(1) NOT NULL DEFAULT 0,
            FOREIGN KEY (voted_cid) REFERENCES candidates (cid) ON DELETE RESTRICT
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS vote_rankings (
            id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
            vote_id INT NOT NULL,
            candidate_id VARCHAR(32) NOT NULL,
            `rank` INT NOT NULL,
            FOREIGN KEY (vote_id) REFERENCES ballots (ballot_id) ON DELETE CASCADE,
            FOREIGN KEY (candidate_id) REFERENCES candidates (cid) ON DELETE RESTRICT,
            UNIQUE KEY uq_vote_rank (vote_id, `rank`)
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
        """
        CREATE TABLE IF NOT EXISTS candidate_image_slots (
            cid VARCHAR(32) PRIMARY KEY,
            slot_number INT NOT NULL,
            FOREIGN KEY (cid) REFERENCES candidates (cid) ON DELETE CASCADE
        )
        """,
    ]

    for statement in schema_statements:
        cursor.execute(statement)

    cursor.execute("ALTER TABLE voters MODIFY COLUMN class CHAR(2) NOT NULL")
    cursor.execute("ALTER TABLE ballots MODIFY COLUMN voted_cid VARCHAR(32) NULL")
    cursor.execute(
        """
        SELECT COUNT(*) AS count
        FROM information_schema.statistics
        WHERE table_schema = %s AND table_name = 'vote_rankings' AND index_name = 'uq_vote_candidate'
        """,
        (DB_CONFIG["database"],),
    )
    if cursor.fetchone()["count"] > 0:
        cursor.execute("ALTER TABLE vote_rankings DROP INDEX uq_vote_candidate")

    cursor.execute(
        """
        SELECT COUNT(*) AS count
        FROM information_schema.columns
        WHERE table_schema = %s AND table_name = 'ballots' AND column_name = 'is_blank'
        """,
        (DB_CONFIG["database"],),
    )
    if cursor.fetchone()["count"] == 0:
        cursor.execute("ALTER TABLE ballots ADD COLUMN is_blank TINYINT(1) NOT NULL DEFAULT 0")

    cursor.execute("SELECT COUNT(*) AS count FROM election_settings")
    setting_count = cursor.fetchone()["count"]
    if setting_count == 0:
        # Start with voting open for the first run.
        cursor.execute("INSERT INTO election_settings (id, voting_open) VALUES (1, 1)")

    connection.commit()
    cursor.close()
    connection.close()
    migrate_elections()


def migrate_elections() -> None:
    """Add multi-election tables and preserve the original election's data."""
    connection = get_db()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS elections (
                election_id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
                title VARCHAR(255) NOT NULL,
                voting_open TINYINT(1) NOT NULL DEFAULT 0
            )
        """)
        cursor.execute("""
            INSERT INTO elections (election_id, title, voting_open)
            SELECT 1, 'Chairperson Election', voting_open
            FROM election_settings WHERE id = 1
            ON DUPLICATE KEY UPDATE election_id = VALUES(election_id)
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS election_voters (
                election_id INT NOT NULL,
                sid VARCHAR(32) NOT NULL,
                has_voted TINYINT(1) NOT NULL DEFAULT 0,
                PRIMARY KEY (election_id, sid),
                FOREIGN KEY (election_id) REFERENCES elections (election_id),
                FOREIGN KEY (sid) REFERENCES voters (sid)
            )
        """)
        for table in ("candidates", "ballots", "vote_rankings"):
            cursor.execute("""
                SELECT COUNT(*) AS count FROM information_schema.columns
                WHERE table_schema = %s AND table_name = %s AND column_name = 'election_id'
            """, (DB_CONFIG["database"], table))
            if not cursor.fetchone()["count"]:
                cursor.execute(f"ALTER TABLE {table} ADD COLUMN election_id INT NOT NULL DEFAULT 1")

        for table, index, columns in (
            ("candidates", "uq_candidate_election", "cid, election_id"),
            ("ballots", "uq_ballot_election", "ballot_id, election_id"),
        ):
            cursor.execute("""
                SELECT COUNT(*) AS count FROM information_schema.statistics
                WHERE table_schema = %s AND table_name = %s AND index_name = %s
            """, (DB_CONFIG["database"], table, index))
            if not cursor.fetchone()["count"]:
                cursor.execute(f"ALTER TABLE {table} ADD UNIQUE KEY {index} ({columns})")

        constraints = (
            ("candidates", "fk_candidate_election",
             "FOREIGN KEY (election_id) REFERENCES elections (election_id)"),
            ("ballots", "fk_ballot_election",
             "FOREIGN KEY (election_id) REFERENCES elections (election_id)"),
            ("vote_rankings", "fk_ranking_ballot_election",
             "FOREIGN KEY (vote_id, election_id) REFERENCES ballots (ballot_id, election_id) ON DELETE CASCADE"),
            ("vote_rankings", "fk_ranking_candidate_election",
             "FOREIGN KEY (candidate_id, election_id) REFERENCES candidates (cid, election_id)"),
        )
        for table, name, definition in constraints:
            cursor.execute("""
                SELECT COUNT(*) AS count FROM information_schema.table_constraints
                WHERE constraint_schema = %s AND table_name = %s AND constraint_name = %s
            """, (DB_CONFIG["database"], table, name))
            if not cursor.fetchone()["count"]:
                cursor.execute(f"ALTER TABLE {table} ADD CONSTRAINT {name} {definition}")

        cursor.execute("""
            INSERT INTO election_voters (election_id, sid, has_voted)
            SELECT 1, sid, has_voted FROM voters
            ON DUPLICATE KEY UPDATE has_voted = election_voters.has_voted
        """)
        cursor.execute("""
            INSERT INTO election_voters (election_id, sid, has_voted)
            SELECT e.election_id, v.sid, 0 FROM elections e CROSS JOIN voters v
            WHERE 1
            ON DUPLICATE KEY UPDATE has_voted = election_voters.has_voted
        """)
        cursor.execute("""
            INSERT INTO vote_rankings (vote_id, election_id, candidate_id, `rank`)
            SELECT b.ballot_id, b.election_id, b.voted_cid, 1 FROM ballots b
            WHERE b.voted_cid IS NOT NULL AND COALESCE(b.is_blank, 0) = 0
              AND NOT EXISTS (SELECT 1 FROM vote_rankings vr WHERE vr.vote_id = b.ballot_id)
        """)
        connection.commit()
    finally:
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
    statement = sql.strip()
    if statement.endswith(";"):
        statement = statement[:-1].rstrip()
    if not statement:
        return False
    if ";" in statement:
        return False
    if not re.match(r"^(select|with)\b", statement, flags=re.IGNORECASE):
        return False
    forbidden = r"\b(insert|update|delete|drop|alter|truncate|create|grant|revoke|replace|call|set)\b"
    return re.search(forbidden, statement, flags=re.IGNORECASE) is None


def generate_sql_with_ai(prompt: str, election_id: int) -> str:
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
                    "Each election is for one position and has its own candidates, voters and ballots. "
                    "Table elections: election_id (PK), title, voting_open (0/1). "
                    "Table voters: sid (PK), password_hash, name, class, class_no; has_voted is a deprecated legacy column. "
                    "Table election_voters: election_id, sid (composite PK), has_voted (0/1). All students are eligible, and missing status rows mean not voted. "
                    "Table candidates: cid (PK), election_id (FK), c_name, c_chair, slogan, logo_url, plan_url. "
                    "Table ballots: ballot_id (PK), election_id (FK), voted_cid (deprecated legacy field), timestamp, is_blank (0/1). "
                    "Table vote_rankings: id (PK), election_id, vote_id, candidate_id, rank (integer; lower means higher preference). "
                    "Table committee_members: member_id (PK), cid (FK to candidates.cid), student_name, role. This stores campaign team members for each candidate. "
                    "Table chair_academics: acad_id (PK), cid (FK to candidates.cid), subject, score. This stores academic records for each candidate's chairperson profile. "
                    "Table chair_achievement: achieve_id (PK), cid (FK to candidates.cid), achievement. This stores achievements for each candidate's chairperson profile. "
                    "Table admins: admin_id (PK), username, password_hash. "
                    "Join election_voters to voters by sid and elections by election_id. "
                    "Join rankings to ballots and candidates using both their IDs and election_id. Ballots do not store sid. "
                    "election_settings and voters.has_voted are legacy and must not be used for current voting status. "
                    "For first-preference totals, join candidates to vote_rankings filtered at rank=1 and then to ballots with is_blank=0. "
                    f"The selected election_id is {election_id}. Scope election-specific questions to it unless the user asks otherwise. "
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


def parse_ranked_choices(raw: str) -> list[str]:
    """Parse ranked candidate IDs from a comma-separated hidden form field."""
    return [item.strip() for item in (raw or "").split(",") if item.strip()]


def build_irv_summary(connection: DBConnection, election_id: int) -> dict:
    """Compute round-by-round Instant-Runoff Voting results from ranked ballots."""
    candidate_rows = connection.execute(
        "SELECT cid, c_name FROM candidates WHERE election_id = %s ORDER BY c_name ASC",
        (election_id,),
    ).fetchall()
    candidate_ids = [row["cid"] for row in candidate_rows]
    candidate_name_by_id = {row["cid"]: row["c_name"] for row in candidate_rows}

    ranking_rows = connection.execute(
        """
        SELECT vr.vote_id, vr.candidate_id, vr.`rank`
        FROM vote_rankings vr
        JOIN ballots b ON b.ballot_id = vr.vote_id
        WHERE b.election_id = %s AND COALESCE(b.is_blank, 0) = 0
        ORDER BY vr.vote_id ASC, vr.`rank` ASC
        """,
        (election_id,),
    ).fetchall()

    ballots_by_id: dict[int, list[str]] = {}
    for row in ranking_rows:
        ballots_by_id.setdefault(int(row["vote_id"]), []).append(row["candidate_id"])

    blank_ballots = connection.execute(
        "SELECT COUNT(*) AS count FROM ballots WHERE election_id = %s AND COALESCE(is_blank, 0) = 1",
        (election_id,),
    ).fetchone()["count"]

    active_candidates = set(candidate_ids)
    rounds: list[dict] = []
    winner_cid = None
    winner_votes = 0
    final_active_votes = 0
    round_number = 1

    while active_candidates:
        tally = {cid: 0 for cid in active_candidates}
        allocated_candidate_by_vote: dict[int, str] = {}
        exhausted_ballots = 0

        for vote_id, preferences in ballots_by_id.items():
            selected = next((cid for cid in preferences if cid in active_candidates), None)
            if selected is None:
                exhausted_ballots += 1
                continue
            tally[selected] += 1
            allocated_candidate_by_vote[vote_id] = selected

        active_votes = sum(tally.values())
        final_active_votes = active_votes
        threshold = (active_votes // 2) + 1 if active_votes > 0 else 1

        round_totals = [
            {
                "cid": cid,
                "name": candidate_name_by_id[cid],
                "votes": tally.get(cid, 0),
            }
            for cid in candidate_ids
        ]

        ordered_active = sorted(active_candidates, key=lambda cid: (-tally[cid], cid))
        leading_cid = ordered_active[0] if ordered_active else None
        leading_votes = tally[leading_cid] if leading_cid else 0

        if leading_cid and leading_votes >= threshold:
            winner_cid = leading_cid
            winner_votes = leading_votes
            rounds.append(
                {
                    "round": round_number,
                    "totals": round_totals,
                    "eliminated_cid": None,
                    "eliminated_name": None,
                    "transferred_votes": 0,
                    "exhausted_ballots": exhausted_ballots,
                    "active_votes": active_votes,
                    "majority_threshold": threshold,
                    "winner_cid": winner_cid,
                }
            )
            break

        if len(active_candidates) == 1:
            winner_cid = leading_cid
            winner_votes = leading_votes
            rounds.append(
                {
                    "round": round_number,
                    "totals": round_totals,
                    "eliminated_cid": None,
                    "eliminated_name": None,
                    "transferred_votes": 0,
                    "exhausted_ballots": exhausted_ballots,
                    "active_votes": active_votes,
                    "majority_threshold": threshold,
                    "winner_cid": winner_cid,
                }
            )
            break

        lowest_votes = min(tally[cid] for cid in active_candidates) if active_candidates else 0
        lowest_candidates = sorted([cid for cid in active_candidates if tally[cid] == lowest_votes])
        eliminated_cid = lowest_candidates[0]
        next_active = set(active_candidates)
        next_active.remove(eliminated_cid)

        transferred_votes = 0
        for vote_id, preferences in ballots_by_id.items():
            current_choice = allocated_candidate_by_vote.get(vote_id)
            if current_choice != eliminated_cid:
                continue
            next_choice = next((cid for cid in preferences if cid in next_active), None)
            if next_choice is not None:
                transferred_votes += 1

        rounds.append(
            {
                "round": round_number,
                "totals": round_totals,
                "eliminated_cid": eliminated_cid,
                "eliminated_name": candidate_name_by_id[eliminated_cid],
                "transferred_votes": transferred_votes,
                "exhausted_ballots": exhausted_ballots,
                "active_votes": active_votes,
                "majority_threshold": threshold,
                "winner_cid": None,
            }
        )

        active_candidates = next_active
        round_number += 1

    winner_name = candidate_name_by_id[winner_cid] if winner_cid else None
    winner_percentage = round((winner_votes / final_active_votes) * 100, 1) if final_active_votes else 0.0

    return {
        "rounds": rounds,
        "winner_cid": winner_cid,
        "winner_name": winner_name,
        "winner_votes": winner_votes,
        "winner_percentage": winner_percentage,
        "total_rounds": len(rounds),
        "blank_ballots": int(blank_ballots),
        "ranked_ballots": len(ballots_by_id),
        "total_ballots": int(blank_ballots) + len(ballots_by_id),
    }


def fetch_candidate_profile(candidate_id: str) -> dict:
    """Load the candidate profile, committee, academics, and achievements."""
    connection = mysql.connector.connect(**DB_CONFIG)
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
        "Paragraph 2 must introduce the candidate using the academic, committee, and achievement information. "
        "Paragraph 3 must explain why students should vote for the candidate. "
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
    except urllib_error.HTTPError as exc:
        reasons = {
            401: "Check that the OpenRouter API key is valid.",
            402: "Check the OpenRouter account balance and credits.",
            403: "Check the OpenRouter account and model access permissions.",
            404: "Check the OpenRouter API base URL and model name.",
            429: "The service is rate limited; try again later.",
        }
        reason = reasons.get(exc.code, "Check the OpenRouter service and model configuration.")
        raise ValueError(f"OpenRouter returned HTTP {exc.code}. {reason}") from exc
    except (urllib_error.URLError, TimeoutError) as exc:
        raise ValueError("Could not connect to OpenRouter. Check the network connection and API base URL.") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("OpenRouter returned an invalid response.") from exc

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
    if request.endpoint in {None, "static", "database_status", "favicon"}:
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


def selected_election(connection):
    elections = connection.execute(
        "SELECT election_id, title, voting_open FROM elections ORDER BY election_id"
    ).fetchall()
    if not elections:
        abort(503, description="No elections are configured.")
    election = next(
        (item for item in elections if item["election_id"] == session.get("election_id")),
        elections[0],
    )
    session["election_id"] = election["election_id"]
    return election, elections


@app.route("/select-election", methods=["POST"])
def select_election():
    if "voter_sid" not in session and not session.get("admin_logged_in"):
        return redirect(url_for("login"))
    election_id = request.form.get("election_id", type=int)
    connection = get_db()
    election = connection.execute(
        "SELECT election_id FROM elections WHERE election_id = %s", (election_id,)
    ).fetchone()
    connection.close()
    if not election:
        abort(404)
    session["election_id"] = election_id
    allowed = {"home", "candidates", "vote"} if "voter_sid" in session else {"admin_results"}
    destination = request.form.get("destination")
    if destination not in allowed:
        destination = "home" if "voter_sid" in session else "admin_results"
    return redirect(url_for(destination))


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


@app.route("/favicon.png")
def favicon():
    return send_from_directory(IMAGES_DIR, "favicon.png")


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
    election, elections = selected_election(connection)
    voter = connection.execute("SELECT * FROM voters WHERE sid = %s", (session["voter_sid"],)).fetchone()
    connection.close()
    return render_template("home.html", voter=voter, election=election, elections=elections,
                           election_open=bool(election["voting_open"]))


@app.route("/candidates")
@login_required
def candidates():
    # Candidate list used by the jQuery dropdown selector.
    connection = get_db()
    election, elections = selected_election(connection)
    candidates = connection.execute(
        "SELECT cid, c_name FROM candidates WHERE election_id = %s ORDER BY c_name ASC",
        (election["election_id"],),
    ).fetchall()
    connection.close()
    return render_template("candidates.html", candidates=candidates, election=election, elections=elections)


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
    slot_row = connection.execute(
        "SELECT slot_number FROM candidate_image_slots WHERE cid = %s",
        (cid,),
    ).fetchone()
    connection.close()
    configured_slot = int(slot_row["slot_number"]) if slot_row else None
    profile_image_url = get_profile_image_url(cid, configured_slot)
    plan_images = get_plan_image_urls(cid, configured_slot)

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
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 404
    except MySQLError:
        app.logger.exception("Failed to load candidate profile")
        return jsonify({"error": "The candidate essay could not be generated right now."}), 502
    try:
        essay = generate_candidate_essay(profile)
        return jsonify({"cid": cid, "essay": essay})
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 502


@app.route("/vote", methods=["GET", "POST"])
@login_required
def vote():
    connection = get_db()
    election, elections = selected_election(connection)
    election_id = election["election_id"]
    voter = connection.execute("""
        SELECT v.sid, v.name, COALESCE(ev.has_voted, 0) AS has_voted
        FROM voters v LEFT JOIN election_voters ev
          ON ev.sid = v.sid AND ev.election_id = %s
        WHERE v.sid = %s
    """, (election_id, session["voter_sid"])).fetchone()
    if not voter:
        connection.close()
        session.clear()
        return redirect(url_for("login"))
    candidates = connection.execute(
        "SELECT cid, c_name FROM candidates WHERE election_id = %s ORDER BY c_name ASC",
        (election_id,),
    ).fetchall()
    election_open = bool(election["voting_open"])
    error = None
    success = None

    if request.method == "POST":
        submitted_election = request.form.get("election_id", type=int)
        cast_blank_vote = request.form.get("cast_blank_vote") == "1"
        ranked_choices = parse_ranked_choices(request.form.get("ranked_choices", ""))
        valid_candidate_ids = {row["cid"] for row in candidates}

        if submitted_election != election_id:
            error = "The selected election changed. Please review your ballot and try again."
        elif cast_blank_vote and ranked_choices:
            error = "Choose either a blank vote or ranked candidates, not both."
        elif not cast_blank_vote and not ranked_choices:
            error = "Please submit at least one ranked candidate or cast a blank vote."
        elif any(cid not in valid_candidate_ids for cid in ranked_choices):
            error = "Please submit valid ranked candidates."
        else:
            try:
                connection.execute("START TRANSACTION")
                locked_election = connection.execute(
                    "SELECT voting_open FROM elections WHERE election_id = %s FOR UPDATE",
                    (election_id,),
                ).fetchone()
                connection.execute("""
                    INSERT INTO election_voters (election_id, sid, has_voted)
                    VALUES (%s, %s, 0)
                    ON DUPLICATE KEY UPDATE sid = VALUES(sid)
                """, (election_id, session["voter_sid"]))
                status = connection.execute("""
                    SELECT has_voted FROM election_voters
                    WHERE election_id = %s AND sid = %s FOR UPDATE
                """, (election_id, session["voter_sid"])).fetchone()
                election_open = bool(locked_election["voting_open"])
                voter["has_voted"] = status["has_voted"]
                if not election_open:
                    error = "Voting is currently closed."
                elif voter["has_voted"]:
                    error = "You have already voted."
                else:
                    insert_cursor = connection.execute(
                        "INSERT INTO ballots (election_id, voted_cid, timestamp, is_blank) VALUES (%s, %s, %s, %s)",
                        (election_id, None, datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"), int(cast_blank_vote)),
                    )
                    vote_id = insert_cursor.lastrowid
                    for rank_value, cid in enumerate(ranked_choices, start=1):
                        connection.execute(
                            "INSERT INTO vote_rankings (vote_id, election_id, candidate_id, `rank`) VALUES (%s, %s, %s, %s)",
                            (vote_id, election_id, cid, rank_value),
                        )
                    connection.execute(
                        "UPDATE election_voters SET has_voted = 1 WHERE election_id = %s AND sid = %s",
                        (election_id, session["voter_sid"]),
                    )
                    connection.commit()
                    voter["has_voted"] = 1
                    success = ("Your blank vote has been submitted successfully." if cast_blank_vote
                               else "Your ranked ballot has been submitted successfully.")
                if error:
                    connection.rollback()
            except MySQLError:
                connection.rollback()
                app.logger.exception("Failed to submit ballot")
                error = "Unable to submit your vote right now."

    can_vote = election_open and not bool(voter["has_voted"])
    connection.close()
    return render_template(
        "vote.html",
        voter=voter,
        candidates=candidates,
        election=election,
        elections=elections,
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
    # Compute round-by-round IRV results for the admin dashboard.
    connection = get_db()
    election, elections = selected_election(connection)
    election_id = election["election_id"]
    total_voters = connection.execute("SELECT COUNT(*) AS count FROM voters").fetchone()["count"]
    voted_count = connection.execute(
        "SELECT COUNT(*) AS count FROM election_voters WHERE election_id = %s AND has_voted = 1",
        (election_id,),
    ).fetchone()["count"]
    irv_summary = build_irv_summary(connection, election_id)
    connection.close()

    final_round = irv_summary["rounds"][-1] if irv_summary["rounds"] else {"totals": []}
    results = sorted(
        [{"cid": row["cid"], "c_name": row["name"], "votes": row["votes"]} for row in final_round["totals"]],
        key=lambda row: (-int(row["votes"]), row["c_name"]),
    )
    max_votes = max((int(row["votes"]) for row in results), default=0)
    total_votes = sum(int(row["votes"]) for row in results)
    turnout = round((voted_count / total_voters) * 100, 1) if total_voters else 0.0

    return render_template(
        "admin_results.html",
        results=results,
        max_votes=max_votes,
        total_votes=total_votes,
        turnout=turnout,
        irv=irv_summary,
        voting_open=bool(election["voting_open"]),
        election=election,
        elections=elections,
        admin_username=session.get("admin_username", "admin"),
    )


@app.route("/admin/elections", methods=["POST"])
@admin_required
def create_election():
    title = request.form.get("title", "").strip()
    if not title or len(title) > 255:
        flash("Enter an election title of at most 255 characters.", "error")
        return redirect(url_for("admin_results"))
    connection = get_db()
    try:
        cursor = connection.execute(
            "INSERT INTO elections (title, voting_open) VALUES (%s, 0)", (title,)
        )
        election_id = cursor.lastrowid
        connection.execute(
            "INSERT INTO election_voters (election_id, sid) SELECT %s, sid FROM voters",
            (election_id,),
        )
        connection.commit()
        session["election_id"] = election_id
        flash("Election created. Add candidates before opening voting.", "success")
    except MySQLError:
        connection.rollback()
        app.logger.exception("Failed to create election")
        flash("Unable to create the election.", "error")
    finally:
        connection.close()
    return redirect(url_for("admin_results"))


@app.route("/admin/candidates", methods=["POST"])
@admin_required
def create_candidate():
    fields = {
        "cid": request.form.get("cid", "").strip(),
        "c_name": request.form.get("c_name", "").strip(),
        "c_chair": request.form.get("c_chair", "").strip(),
        "slogan": request.form.get("slogan", "").strip(),
        "logo_url": request.form.get("logo_url", "").strip(),
        "plan_url": request.form.get("plan_url", "").strip(),
    }
    limits = {"cid": 32, "c_name": 255, "c_chair": 100, "slogan": 255, "logo_url": 255, "plan_url": 255}
    if any(not value or len(value) > limits[key] for key, value in fields.items()):
        flash("Complete all candidate fields within their length limits.", "error")
        return redirect(url_for("admin_results"))
    connection = get_db()
    election, _ = selected_election(connection)
    if request.form.get("election_id", type=int) != election["election_id"]:
        connection.close()
        abort(400, description="The selected election changed. Please try again.")
    try:
        connection.execute("START TRANSACTION")
        connection.execute(
            "SELECT election_id FROM elections WHERE election_id = %s FOR UPDATE",
            (election["election_id"],),
        ).fetchone()
        ballot_count = connection.execute(
            "SELECT COUNT(*) AS count FROM ballots WHERE election_id = %s",
            (election["election_id"],),
        ).fetchone()["count"]
        if ballot_count:
            connection.rollback()
            flash("Candidates cannot be added after voting has started.", "error")
        else:
            connection.execute("""
                INSERT INTO candidates (cid, election_id, c_name, c_chair, slogan, logo_url, plan_url)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
            """, (fields["cid"], election["election_id"], fields["c_name"], fields["c_chair"],
                  fields["slogan"], fields["logo_url"], fields["plan_url"]))
            connection.commit()
            flash("Candidate added.", "success")
    except MySQLError:
        connection.rollback()
        app.logger.exception("Failed to add candidate")
        flash("Unable to add the candidate. Candidate IDs must be unique.", "error")
    finally:
        connection.close()
    return redirect(url_for("admin_results"))


@app.route("/admin/export-results")
@admin_required
def export_results():
    # Download the current IRV results as a CSV file for evidence and reporting.
    connection = get_db()
    election, _ = selected_election(connection)
    election_id = election["election_id"]
    total_voters = connection.execute("SELECT COUNT(*) AS count FROM voters").fetchone()["count"]
    voted_count = connection.execute(
        "SELECT COUNT(*) AS count FROM election_voters WHERE election_id = %s AND has_voted = 1",
        (election_id,),
    ).fetchone()["count"]
    irv_summary = build_irv_summary(connection, election_id)
    connection.close()

    final_round = irv_summary["rounds"][-1] if irv_summary["rounds"] else {"totals": []}
    results = sorted(
        [{"cid": row["cid"], "c_name": row["name"], "votes": row["votes"]} for row in final_round["totals"]],
        key=lambda row: (-int(row["votes"]), row["c_name"]),
    )
    total_votes = sum(int(row["votes"]) for row in results)
    turnout = round((voted_count / total_voters) * 100, 1) if total_voters else 0.0

    buffer = StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["election", election["title"]])
    writer.writerow(["generated_at", datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")])
    writer.writerow(["voting_open", "yes" if election["voting_open"] else "no"])
    writer.writerow(["total_voters", total_voters])
    writer.writerow(["voted_count", voted_count])
    writer.writerow(["turnout_percent", turnout])
    writer.writerow(["total_rounds", irv_summary["total_rounds"]])
    writer.writerow(["winner", irv_summary["winner_name"] or "No winner"])
    writer.writerow(["winner_votes", irv_summary["winner_votes"]])
    writer.writerow(["winner_percentage", irv_summary["winner_percentage"]])
    writer.writerow(["blank_ballots", irv_summary["blank_ballots"]])
    writer.writerow(["ranked_ballots", irv_summary["ranked_ballots"]])
    writer.writerow(["total_votes", total_votes])
    writer.writerow([])
    writer.writerow(["cid", "candidate", "votes", "percentage_final_round"])

    for row in results:
        votes = int(row["votes"])
        percentage = round((votes / total_votes) * 100, 1) if total_votes else 0.0
        writer.writerow([row["cid"], row["c_name"], votes, percentage])

    writer.writerow([])
    writer.writerow(["round", "candidate", "votes", "eliminated", "transferred_votes", "exhausted_ballots", "majority_threshold"])
    for round_data in irv_summary["rounds"]:
        eliminated = round_data["eliminated_name"] or ""
        for total in round_data["totals"]:
            writer.writerow(
                [
                    round_data["round"],
                    total["name"],
                    total["votes"],
                    eliminated,
                    round_data["transferred_votes"],
                    round_data["exhausted_ballots"],
                    round_data["majority_threshold"],
                ]
            )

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
    election, _ = selected_election(connection)
    submitted_id = request.form.get("election_id", type=int)
    if submitted_id != election["election_id"]:
        connection.close()
        abort(400, description="The selected election changed. Please try again.")
    connection.execute(
        "UPDATE elections SET voting_open = 1 - voting_open WHERE election_id = %s",
        (submitted_id,),
    )
    connection.commit()
    connection.close()
    return redirect(url_for("admin_results"))


@app.route("/api/results")
@admin_required
def api_results():
    # JSON results endpoint returns latest-round IRV totals.
    connection = get_db()
    election, _ = selected_election(connection)
    irv_summary = build_irv_summary(connection, election["election_id"])
    connection.close()
    final_round = irv_summary["rounds"][-1] if irv_summary["rounds"] else {"totals": []}
    rows = [{"cid": row["cid"], "c_name": row["name"], "votes": row["votes"]} for row in final_round["totals"]]
    return jsonify(rows)


@app.route("/admin/query-assistant", methods=["POST"])
@admin_required
def admin_query_assistant():
    # Translate a natural-language question into a read-only SQL query and run it.
    payload = request.get_json(silent=True) or request.form
    prompt = payload.get("prompt", "").strip()

    try:
        connection = get_db()
        election, _ = selected_election(connection)
        connection.close()
        sql = generate_sql_with_ai(prompt, election["election_id"])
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
    except APIStatusError as exc:
        reasons = {
            401: "Check that the API key is valid.",
            402: "Check the account balance and credits.",
            403: "Check the account and model access permissions.",
            404: "Check the API base URL and SQL model name.",
            429: "The service is rate limited; try again later.",
        }
        reason = reasons.get(exc.status_code, "Check the AI service and SQL model configuration.")
        return jsonify({"error": f"AI provider returned HTTP {exc.status_code}. {reason}"}), 502
    except APITimeoutError:
        return jsonify({"error": "The AI provider timed out. Please try again."}), 502
    except APIConnectionError:
        return jsonify({"error": "Could not connect to the AI provider. Check the network and API base URL."}), 502
    except APIError:
        return jsonify({"error": "The AI provider returned an invalid response."}), 502


if __name__ == "__main__":
    try:
        init_db()
    except MySQLError as exc:
        if database_is_available():
            raise
        print(f"MariaDB is not available yet: {exc}")
    app.run(debug=True, host="127.0.0.1", port=int(os.environ.get("PORT", "5000")))
