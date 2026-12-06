# Student Election App Architecture

## System architecture

```mermaid
flowchart TB
    Student["Student browser"]
    Admin["Admin browser"]

    subgraph Host["Host machine"]
        Flask["Flask application<br/>Python 3.11<br/>app.py"]
        Templates["Jinja templates"]
        Static["Static assets<br/>CSS + jQuery"]
        Images["Local candidate images"]
        Sessions["Flask signed session cookie"]
    end

    subgraph Docker["Docker Compose network"]
        MariaDB["MariaDB 11.4<br/>database: voting_app<br/>host port 3306"]
        phpMyAdmin["phpMyAdmin 5<br/>web port 8080"]
    end

    OpenRouter["OpenRouter API<br/>candidate essays"]
    SQLAI["OpenAI-compatible AI API<br/>admin SQL assistant"]

    Student -->|"HTTP pages and JSON requests"| Flask
    Admin -->|"HTTP pages and JSON requests"| Flask
    Flask -->|"render HTML"| Templates
    Flask -->|"serve CSS and client scripts"| Static
    Flask -->|"serve candidate assets"| Images
    Flask <-->|"create/read/update SQL"| MariaDB
    phpMyAdmin -->|"database administration"| MariaDB
    Admin -->|"optional browser access"| phpMyAdmin
    Flask -->|"candidate profile prompt"| OpenRouter
    OpenRouter -->|"three-paragraph essay"| Flask
    Flask -->|"natural-language prompt"| SQLAI
    SQLAI -->|"generated SQL"| Flask
    Flask -->|"validated read-only SELECT"| MariaDB
    Flask -->|"store voter/admin identity"| Sessions
```

## Request flows

```mermaid
sequenceDiagram
    participant Browser
    participant Flask
    participant MariaDB
    participant AI as External AI API

    Browser->>Flask: GET / or login page
    Flask->>MariaDB: Check database availability
    Flask->>Browser: Login form or database error page
    Browser->>Flask: SID and password
    Flask->>MariaDB: Look up voter and verify password hash
    Flask-->>Browser: Flask signed session cookie

    Browser->>Flask: GET /candidates
    Flask->>MariaDB: Load candidate list
    Browser->>Flask: GET /api/candidate/C001
    Flask->>MariaDB: Load profile, committee, academics and achievements
    Browser->>Flask: GET /api/candidate-essay/C001
    Flask->>MariaDB: Load candidate profile
    Flask->>AI: Send profile and essay instructions
    AI-->>Flask: Generated essay
    Flask-->>Browser: Candidate JSON and essay JSON

    Browser->>Flask: POST /vote
    Flask->>MariaDB: START TRANSACTION
    alt Ranked vote
        Flask->>MariaDB: Insert ballot
        Flask->>MariaDB: Insert ordered vote_rankings rows
    else Blank vote
        Flask->>MariaDB: Insert blank ballot
    end
    Flask->>MariaDB: Set voter has_voted=1
    Flask->>MariaDB: COMMIT
    Flask-->>Browser: Success or validation error

    Browser->>Flask: GET /admin/results
    Flask->>MariaDB: Load voters, ballots and rankings
    Flask->>Flask: Calculate round-by-round IRV
    Flask-->>Browser: Results dashboard
```

## Ranked-choice and IRV flow

```mermaid
flowchart TD
    Start["Submitted ranked ballot"] --> Blank{"Blank ballot?"}
    Blank -->|"Yes"| BlankRow["Insert ballot is_blank=1"]
    Blank -->|"No"| RankedRow["Insert ballot is_blank=0"]
    RankedRow --> Ranks["Insert one ranking row per candidate and rank"]
    BlankRow --> Voted["Set voter.has_voted=1"]
    Ranks --> Voted
    Voted --> Results["Read all non-blank rankings"]

    Results --> Round["For each IRV round"]
    Round --> First["Find the highest active-ranked candidate for every ballot"]
    First --> Total["Count active votes"]
    Total --> Majority{"Candidate reaches floor(active_votes/2)+1?"}
    Majority -->|"Yes"| Winner["Declare winner"]
    Majority -->|"No"| Sole{"Only one candidate remains?"}
    Sole -->|"Yes"| Winner
    Sole -->|"No"| Lowest["Eliminate the lowest-tally candidate"]
    Lowest --> Transfer["Transfer that candidate's ballots to their next active preference"]
    Transfer --> Round
```

## Database schema

```mermaid
erDiagram
    VOTERS {
        string SID PK
        string PASSWORD_HASH
        string NAME
        string CLASS
        string CLASS_NO
        boolean HAS_VOTED
    }

    ADMINS {
        int ADMIN_ID PK
        string USERNAME
        string PASSWORD_HASH
    }

    CANDIDATES {
        string CID PK
        string C_NAME
        string C_CHAIR
        string SLOGAN
        string LOGO_URL
        string PLAN_URL
    }

    COMMITTEE_MEMBERS {
        int MEMBER_ID PK
        string CID FK
        string STUDENT_NAME
        string ROLE
    }

    CHAIR_ACADEMICS {
        int ACAD_ID PK
        string CID FK
        string SUBJECT
        string SCORE
    }

    CHAIR_ACHIEVEMENT {
        int ACHIEVE_ID PK
        string CID FK
        string ACHIEVEMENT
    }

    CANDIDATE_IMAGE_SLOTS {
        string CID PK,FK
        int SLOT_NUMBER
    }

    BALLOTS {
        int BALLOT_ID PK
        string VOTED_CID FK "nullable legacy field"
        datetime TIMESTAMP
        boolean IS_BLANK
    }

    VOTE_RANKINGS {
        int ID PK
        int VOTE_ID FK
        string CANDIDATE_ID FK
        int RANK
    }

    ELECTION_SETTINGS {
        int ID PK
        boolean VOTING_OPEN
    }

    CANDIDATES ||--o{ COMMITTEE_MEMBERS : "has"
    CANDIDATES ||--o{ CHAIR_ACADEMICS : "has"
    CANDIDATES ||--o{ CHAIR_ACHIEVEMENT : "has"
    CANDIDATES ||--o| CANDIDATE_IMAGE_SLOTS : "uses"
    CANDIDATES o|--o{ BALLOTS : "legacy direct vote"
    BALLOTS ||--o{ VOTE_RANKINGS : "contains"
    CANDIDATES ||--o{ VOTE_RANKINGS : "is ranked in"
```

## Component responsibilities

- **Browser/UI:** HTML forms and Jinja-rendered pages for login, candidates, voting and administration. jQuery makes JSON calls and updates candidate/assistant sections.
- **Flask application:** Central routing, authentication, session guards, database access, voting transactions, IRV calculation, CSV export and AI integration.
- **MariaDB:** Persistent source of truth for voters, candidates, ballots, rankings, settings and admin accounts.
- **Docker Compose:** Starts MariaDB and phpMyAdmin and preserves MariaDB data in the `mariadb_data` named volume.
- **Candidate images:** Stored locally under `images/` and served through Flask; profile and plan images are resolved by candidate number or `candidate_image_slots`.
- **OpenRouter:** Generates candidate essays from stored candidate profile data.
- **OpenAI-compatible API:** Generates SQL for the admin assistant. The app rejects SQL unless it contains exactly one read-only `SELECT` or `WITH` statement.
