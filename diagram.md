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
    
    CANDIDATE {
        string CID PK
        string C_NAME
        string C_CHAIR
        string SLOGAN
        string LOGO_URL
        string PLAN_URL
    }

    COMMITTEE_MEMBERS {
        string MEMBER_ID PK
        string CID FK
        string STUDENT_NAME
        string ROLE
    }
    
    CHAIR_ACADEMICS {
        string ACAD_ID PK
        string CID FK
        string SUBJECT
        string SCORE
    }
    
    CHAIR_ACHIVEMENT {
        string ACHIEVE_ID PK
        string CID FK
        string ACHIEVEMENT
    }

    BALLOTS {
        string BALLOT_ID PK
        string VOTED_CID FK
        datetime TIMESTAMP
    }

    CANDIDATE ||--|{ COMMITTEE_MEMBERS : "has"
    CANDIDATE ||--|{ CHAIR_ACADEMICS : "has academic records"
    CANDIDATE ||--|{ CHAIR_ACHIVEMENT : "has achievements"
    CANDIDATE ||--|{ BALLOTS : "receives votes"
```