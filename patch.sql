-- Multi-election database changes, shown as a one-time MariaDB migration.
--
-- The app already applies these changes automatically at startup. Do not run
-- this file against an already-migrated database: ALTER statements will fail.
-- Before any manual migration, stop the app and back up the database.
-- Select the database in the SQL client before running this file.
--
-- This patch assumes the previous app schema already exists, including
-- voters.has_voted, ballots.is_blank, vote_rankings, and election_settings
-- with its original row id = 1. MariaDB DDL commits separately; a failure may
-- leave a partially migrated database. The app's migration checks for existing
-- columns and constraints before adding them so it can be retried.

-- Create the default election, preserving the old open/closed setting.
CREATE TABLE IF NOT EXISTS elections (
    election_id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    title VARCHAR(255) NOT NULL,
    voting_open TINYINT(1) NOT NULL DEFAULT 0
);

INSERT INTO elections (election_id, title, voting_open)
SELECT 1, 'Chairperson Election', voting_open
FROM election_settings WHERE id = 1
ON DUPLICATE KEY UPDATE election_id = VALUES(election_id);

-- Track voting status separately for each student and election.
CREATE TABLE IF NOT EXISTS election_voters (
    election_id INT NOT NULL,
    sid VARCHAR(32) NOT NULL,
    has_voted TINYINT(1) NOT NULL DEFAULT 0,
    PRIMARY KEY (election_id, sid),
    FOREIGN KEY (election_id) REFERENCES elections (election_id),
    FOREIGN KEY (sid) REFERENCES voters (sid)
);

-- Existing candidates, ballots and rankings belong to election 1.
ALTER TABLE candidates ADD COLUMN election_id INT NOT NULL DEFAULT 1;
ALTER TABLE ballots ADD COLUMN election_id INT NOT NULL DEFAULT 1;
ALTER TABLE vote_rankings ADD COLUMN election_id INT NOT NULL DEFAULT 1;

-- Composite unique keys allow rankings to reference an ID and its election.
ALTER TABLE candidates ADD UNIQUE KEY uq_candidate_election (cid, election_id);
ALTER TABLE ballots ADD UNIQUE KEY uq_ballot_election (ballot_id, election_id);

ALTER TABLE candidates
    ADD CONSTRAINT fk_candidate_election
    FOREIGN KEY (election_id) REFERENCES elections (election_id);

ALTER TABLE ballots
    ADD CONSTRAINT fk_ballot_election
    FOREIGN KEY (election_id) REFERENCES elections (election_id);

-- A ranking's ballot and candidate must belong to the same election.
ALTER TABLE vote_rankings
    ADD CONSTRAINT fk_ranking_ballot_election
    FOREIGN KEY (vote_id, election_id)
    REFERENCES ballots (ballot_id, election_id) ON DELETE CASCADE;

ALTER TABLE vote_rankings
    ADD CONSTRAINT fk_ranking_candidate_election
    FOREIGN KEY (candidate_id, election_id)
    REFERENCES candidates (cid, election_id);

-- Copy existing voter statuses without overwriting an existing status.
INSERT INTO election_voters (election_id, sid, has_voted)
SELECT 1, sid, has_voted FROM voters
ON DUPLICATE KEY UPDATE has_voted = election_voters.has_voted;

-- Every student is eligible for every election.
INSERT INTO election_voters (election_id, sid, has_voted)
SELECT e.election_id, v.sid, 0 FROM elections e CROSS JOIN voters v
WHERE 1
ON DUPLICATE KEY UPDATE has_voted = election_voters.has_voted;

-- Convert an old direct vote to a first preference if it has no rankings.
INSERT INTO vote_rankings (vote_id, election_id, candidate_id, `rank`)
SELECT b.ballot_id, b.election_id, b.voted_cid, 1 FROM ballots b
WHERE b.voted_cid IS NOT NULL AND COALESCE(b.is_blank, 0) = 0
  AND NOT EXISTS (SELECT 1 FROM vote_rankings vr WHERE vr.vote_id = b.ballot_id);

COMMIT;

-- Legacy voters.has_voted, ballots.voted_cid and election_settings are kept;
-- current election status is stored in elections and election_voters.
