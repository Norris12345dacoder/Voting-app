import unittest

import mysql.connector


import app


class SQLTests(unittest.TestCase):
    def setUp(self):
        self.connection = mysql.connector.connect(**app.DB_CONFIG)
        self.addCleanup(self.connection.close)
        self.cursor = self.connection.cursor(dictionary=True)
        self.addCleanup(self.cursor.close)

        # A temporary table uses the real schema without changing real voters.
        self.cursor.execute("CREATE TEMPORARY TABLE test_voters LIKE voters")
        self.cursor.execute("SET SESSION sql_mode = 'STRICT_ALL_TABLES'")
        self.cursor.execute(
            "INSERT INTO test_voters (sid, password_hash, name, class, class_no) "
            "VALUES (%s, %s, %s, %s, %s)",
            ("S001", "test_hash", "Alex", "4A", "1"),
        )

    def tearDown(self):
        self.cursor.fetchall()
        self.connection.commit()
        with self.connection.cursor(dictionary=True) as cursor:
            cursor.execute("DROP TEMPORARY TABLE IF EXISTS test_voters")
        self.connection.commit()
        self.connection.close()

    def test_select_voter(self):
        self.cursor.execute(
            "SELECT name, has_voted FROM test_voters WHERE sid = %s", ("S001",)
        )
        result = self.cursor.fetchone()
        self.assertEqual(result["name"], "Alex")
        self.assertEqual(result["has_voted"], 0)

        self.cursor.execute(
            "SELECT name, has_voted FROM test_voters WHERE sid = %s", ("S999",)
        )
        self.assertFalse(self.cursor.fetchone())

    def test_update_voter(self):
        self.cursor.execute(
            "UPDATE test_voters SET has_voted = %s WHERE sid = %s", (1, "S001")
        )
        self.cursor.execute("SELECT has_voted FROM test_voters WHERE sid = %s", ("S001",))
        self.assertEqual(self.cursor.fetchone()["has_voted"], 1)

        self.cursor.execute(
            "UPDATE test_voters SET has_voted = %s WHERE sid = %s", (1, "S999")
        )
        self.assertFalse(self.cursor.rowcount)

    def test_primary_key(self):
        self.cursor.execute(
            "INSERT INTO test_voters (sid, password_hash, name, class, class_no) "
            "VALUES (%s, %s, %s, %s, %s)",
            ("S002", "test_hash", "Sam", "5A", "2"),
        )
        self.cursor.execute("SELECT name FROM test_voters WHERE sid = %s", ("S002",))
        self.assertEqual(self.cursor.fetchone()["name"], "Sam")

        with self.assertRaises(mysql.connector.IntegrityError):
            self.cursor.execute(
                "INSERT INTO test_voters (sid, password_hash, name, class, class_no) "
                "VALUES (%s, %s, %s, %s, %s)",
                ("S001", "another_hash", "Sam", "5A", "2"),
            )

    def test_required_name(self):
        self.cursor.execute(
            "INSERT INTO test_voters (sid, password_hash, name, class, class_no) "
            "VALUES (%s, %s, %s, %s, %s)",
            ("S002", "test_hash", "Sam", "4A", "2"),
        )
        self.cursor.execute("SELECT name FROM test_voters WHERE sid = %s", ("S002",))
        self.assertEqual(self.cursor.fetchone()["name"], "Sam")

        with self.assertRaises(mysql.connector.IntegrityError):
            self.cursor.execute(
                "INSERT INTO test_voters (sid, password_hash, name, class, class_no) "
                "VALUES (%s, %s, %s, %s, %s)",
                ("S003", "test_hash", None, "4A", "3"),
            )

    def test_number_data_type(self):
        self.cursor.execute(
            "UPDATE test_voters SET has_voted = %s WHERE sid = %s", (1, "S001")
        )
        self.cursor.execute("SELECT has_voted FROM test_voters WHERE sid = %s", ("S001",))
        self.assertEqual(self.cursor.fetchone()["has_voted"], 1)

        with self.assertRaises(mysql.connector.DataError):
            self.cursor.execute(
                "UPDATE test_voters SET has_voted = %s WHERE sid = %s",
                ("not a number", "S001"),
            )

    def test_sql_spelling(self):
        self.cursor.execute("SELECT name FROM test_voters")
        result = self.cursor.fetchone()
        self.assertEqual(result["name"], "Alex")

        with self.assertRaises(mysql.connector.ProgrammingError):
            self.cursor.execute("SELEC name FROM test_voters")

    def test_elections_table_creation(self):
        self.cursor.execute("""
            SELECT election_id, title, voting_open FROM elections LIMIT 1
        """)
        result = self.cursor.fetchone()
        self.assertIsNotNone(result)
        self.assertEqual(result["election_id"], 1)
        self.assertEqual(result["title"], "Chairperson Election")

    def test_elections_insert_new_election(self):
        self.cursor.execute("""
            INSERT INTO elections (title, voting_open) VALUES (%s, %s)
        """, ("Vice Chair Election", 0))
        self.connection.commit()
        self.cursor.execute("""
            SELECT title FROM elections WHERE title = %s
        """, ("Vice Chair Election",))
        result = self.cursor.fetchone()
        self.assertEqual(result["title"], "Vice Chair Election")

    def test_elections_reject_missing_title(self):
        with self.assertRaises(mysql.connector.IntegrityError):
            self.cursor.execute(
                "INSERT INTO elections (title) VALUES (%s)",
                (None,),
            )

    def test_elections_update_voting_status(self):
        self.cursor.execute("""
            UPDATE elections SET voting_open = 1 WHERE election_id = 1
        """)
        self.connection.commit()
        self.cursor.execute("""
            SELECT voting_open FROM elections WHERE election_id = 1
        """)
        self.assertEqual(self.cursor.fetchone()["voting_open"], 1)

    def test_election_voters_insert(self):
        self.cursor.execute("""
            INSERT INTO election_voters (election_id, sid, has_voted)
            VALUES (%s, %s, %s)
            ON DUPLICATE KEY UPDATE has_voted = VALUES(has_voted)
        """, (1, "S1001", 0))
        self.connection.commit()
        self.cursor.execute("""
            SELECT has_voted FROM election_voters
            WHERE election_id = %s AND sid = %s
        """, (1, "S1001"))
        self.assertEqual(self.cursor.fetchone()["has_voted"], 0)

    def test_election_voters_update_status(self):
        self.cursor.execute("""
            INSERT INTO election_voters (election_id, sid, has_voted)
            VALUES (%s, %s, %s)
            ON DUPLICATE KEY UPDATE has_voted = VALUES(has_voted)
        """, (1, "S1002", 0))
        self.connection.commit()
        self.cursor.execute("""
            UPDATE election_voters SET has_voted = 1
            WHERE election_id = %s AND sid = %s
        """, (1, "S1002"))
        self.connection.commit()
        self.cursor.execute("""
            SELECT has_voted FROM election_voters
            WHERE election_id = %s AND sid = %s
        """, (1, "S1002"))
        self.assertEqual(self.cursor.fetchone()["has_voted"], 1)

    def test_election_voters_composite_key(self):
        self.cursor.execute("""
            DELETE FROM election_voters WHERE election_id = 2 AND sid = 'S1001'
        """)
        self.connection.commit()
        self.cursor.execute("""
            INSERT INTO election_voters (election_id, sid, has_voted)
            VALUES (%s, %s, %s)
        """, (2, "S1001", 0))
        self.connection.commit()
        with self.assertRaises(mysql.connector.IntegrityError):
            self.cursor.execute("""
                INSERT INTO election_voters (election_id, sid, has_voted)
                VALUES (%s, %s, %s)
            """, (2, "S1001", 0))
            self.connection.commit()

    def test_candidates_table_exists(self):
        self.cursor.execute("""
            SELECT COUNT(*) AS count FROM candidates
        """)
        result = self.cursor.fetchone()
        self.assertIsNotNone(result["count"])

    def test_ballots_table_basic_query(self):
        self.cursor.execute("""
            SELECT COUNT(*) AS count FROM ballots
        """)
        result = self.cursor.fetchone()
        self.assertIsNotNone(result["count"])

    def test_ballots_insert_blank_vote(self):
        self.cursor.execute("""
            INSERT INTO ballots (election_id, voted_cid, timestamp, is_blank)
            VALUES (%s, %s, %s, %s)
        """, (1, None, "2024-01-01 10:00:00", 1))
        self.connection.commit()
        self.cursor.execute("""
            SELECT is_blank FROM ballots WHERE is_blank = 1
        """)
        result = self.cursor.fetchone()
        self.assertEqual(result["is_blank"], 1)

    def test_ballots_insert_ranked_vote(self):
        self.cursor.execute("""
            INSERT INTO ballots (election_id, voted_cid, timestamp, is_blank)
            VALUES (%s, %s, %s, %s)
        """, (1, None, "2024-01-01 10:00:00", 0))
        self.connection.commit()
        self.cursor.execute("""
            SELECT ballot_id FROM ballots ORDER BY ballot_id DESC LIMIT 1
        """)
        ballot_id = self.cursor.fetchone()["ballot_id"]
        self.assertGreater(ballot_id, 0)

    def test_vote_rankings_table_exists(self):
        self.cursor.execute("""
            SELECT COUNT(*) AS count FROM vote_rankings
        """)
        result = self.cursor.fetchone()
        self.assertIsNotNone(result["count"])

    def test_election_voters_multiple_elections(self):
        self.cursor.execute("""
            INSERT INTO elections (title, voting_open) VALUES (%s, %s)
        """, ("Treasurer Election", 0))
        self.connection.commit()
        self.cursor.execute("""
            INSERT INTO election_voters (election_id, sid, has_voted)
            VALUES (%s, %s, %s)
            ON DUPLICATE KEY UPDATE has_voted = VALUES(has_voted)
        """, (2, "S1001", 0))
        self.connection.commit()
        self.cursor.execute("""
            SELECT COUNT(*) AS count FROM election_voters
            WHERE sid = %s
        """, ("S1001",))
        result = self.cursor.fetchone()
        self.assertGreaterEqual(result["count"], 1)

    def test_elections_default_voting_open(self):
        self.cursor.execute("""
            INSERT INTO elections (title) VALUES (%s)
        """, ("Secretary Election",))
        self.connection.commit()
        self.cursor.execute("""
            SELECT voting_open FROM elections WHERE title = %s
        """, ("Secretary Election",))
        result = self.cursor.fetchone()
        self.assertEqual(result["voting_open"], 0)

    def test_admins_table_insert(self):
        import time
        unique_name = f"admin_{int(time.time())}"
        self.cursor.execute("""
            INSERT INTO admins (username, password_hash) VALUES (%s, %s)
        """, (unique_name, "hashed_password_123"))
        self.connection.commit()
        self.cursor.execute("""
            SELECT username, password_hash FROM admins WHERE username = %s
        """, (unique_name,))
        result = self.cursor.fetchone()
        self.assertEqual(result["username"], unique_name)
        self.assertEqual(result["password_hash"], "hashed_password_123")


if __name__ == "__main__":
    unittest.main()
