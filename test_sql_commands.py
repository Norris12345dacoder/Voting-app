import unittest
from unittest.mock import patch

import app


class ReadOnlySQLValidationTests(unittest.TestCase):
    def test_accepts_select_and_with_queries(self):
        queries = [
            "SELECT cid, c_name FROM candidates ORDER BY c_name",
            (
                "WITH first_choices AS ("
                "SELECT candidate_id FROM vote_rankings WHERE `rank` = 1"
                ") SELECT candidate_id FROM first_choices"
            ),
        ]

        for query in queries:
            with self.subTest(query=query):
                self.assertTrue(app.is_read_only_sql(query))

    def test_accepts_case_insensitive_keywords_and_one_trailing_semicolon(self):
        self.assertTrue(app.is_read_only_sql("  select 1;  "))
        self.assertTrue(app.is_read_only_sql("WITH results AS (SELECT 1) SELECT * FROM results"))

    def test_rejects_empty_or_non_query_statements(self):
        for query in ("", "   ", "INSERT INTO voters (sid) VALUES ('S1')", "SHOW TABLES"):
            with self.subTest(query=query):
                self.assertFalse(app.is_read_only_sql(query))

    def test_rejects_mutating_commands(self):
        queries = [
            "SELECT * FROM voters; DELETE FROM voters",
            "SELECT * FROM candidates; DROP TABLE candidates",
            "WITH changed AS (UPDATE voters SET has_voted = 1) SELECT * FROM changed",
        ]

        for query in queries:
            with self.subTest(query=query):
                self.assertFalse(app.is_read_only_sql(query))

    def test_rejects_more_than_one_statement_terminator(self):
        self.assertFalse(app.is_read_only_sql("SELECT 1;;"))


class SQLFormattingTests(unittest.TestCase):
    def test_strips_sql_markdown_fences(self):
        self.assertEqual(app.strip_code_fences("```sql\nSELECT 1;\n```"), "SELECT 1;")

    def test_strips_plain_markdown_fences(self):
        self.assertEqual(app.strip_code_fences("```\nSELECT 1\n```"), "SELECT 1")


class SQLExecutionTests(unittest.TestCase):
    def test_returns_column_names_and_rows_and_closes_connection(self):
        class FakeCursor:
            description = [("cid",), ("votes",)]

            def fetchall(self):
                return [{"cid": "C001", "votes": 3}]

        class FakeConnection:
            def __init__(self):
                self.executed_query = None
                self.closed = False

            def execute(self, query):
                self.executed_query = query
                return FakeCursor()

            def close(self):
                self.closed = True

        connection = FakeConnection()
        with patch("app.get_db", return_value=connection):
            columns, rows = app.execute_read_only_sql("  SELECT cid, votes FROM results;  ")

        self.assertEqual(connection.executed_query, "SELECT cid, votes FROM results")
        self.assertEqual(columns, ["cid", "votes"])
        self.assertEqual(rows, [{"cid": "C001", "votes": 3}])
        self.assertTrue(connection.closed)


if __name__ == "__main__":
    unittest.main()
