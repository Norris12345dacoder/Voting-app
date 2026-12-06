import unittest

import mysql.connector

import app


class SQLTests(unittest.TestCase):
    def setUp(self):
        self.connection = mysql.connector.connect(**app.DB_CONFIG)
        self.addCleanup(self.connection.close)
        self.cursor = self.connection.cursor()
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
        with self.connection.cursor() as cursor:
            cursor.execute("DROP TEMPORARY TABLE IF EXISTS test_voters")
        self.connection.commit()
        self.connection.close()

    def test_select_voter(self):
        self.cursor.execute(
            "SELECT name, has_voted FROM test_voters WHERE sid = %s", ("S001",)
        )
        self.assertEqual(self.cursor.fetchone(), ("Alex", 0))

        self.cursor.execute(
            "SELECT name, has_voted FROM test_voters WHERE sid = %s", ("S999",)
        )
        self.assertFalse(self.cursor.fetchone())

    def test_update_voter(self):
        self.cursor.execute(
            "UPDATE test_voters SET has_voted = %s WHERE sid = %s", (1, "S001")
        )
        self.cursor.execute("SELECT has_voted FROM test_voters WHERE sid = %s", ("S001",))
        self.assertEqual(self.cursor.fetchone()[0], 1)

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
        self.assertEqual(self.cursor.fetchone()[0], "Sam")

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
        self.assertEqual(self.cursor.fetchone()[0], "Sam")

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
        self.assertEqual(self.cursor.fetchone()[0], 1)

        with self.assertRaises(mysql.connector.DataError):
            self.cursor.execute(
                "UPDATE test_voters SET has_voted = %s WHERE sid = %s",
                ("not a number", "S001"),
            )

    def test_sql_spelling(self):
        self.cursor.execute("SELECT name FROM test_voters")
        self.assertEqual(self.cursor.fetchone()[0], "Alex")

        with self.assertRaises(mysql.connector.ProgrammingError):
            self.cursor.execute("SELEC name FROM test_voters")


if __name__ == "__main__":
    unittest.main()
