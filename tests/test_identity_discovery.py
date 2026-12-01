"""Regression tests for carrying identity-check leads into source discovery."""
import sqlite3
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app import db, research


class IdentityDiscoveryTest(unittest.TestCase):
    def setUp(self):
        self.case = {"id": 36, "name": "University of Denver SWAT Incident",
                     "location": "Denver County, Denver, CO", "date_text": "1/17/2026"}

    def test_query_phrase_length_uses_all_words(self):
        self.assertFalse(research.core_query(self.case).startswith('"'))
        self.assertTrue(research.core_query({**self.case, "name": "Marshall Fire"}).startswith('"Marshall Fire"'))

    def test_discovery_recovers_only_successful_identity_leads_for_current_job(self):
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        conn.row_factory = sqlite3.Row
        conn.executescript(db.SCHEMA)
        for query_id, case, job, purpose, status in [
            (1, 36, 1, "identity check", "ok"), (2, 36, 2, "identity check", "ok"),
            (3, 37, 1, "identity check", "ok"), (4, 36, 1, "identity check", "running"),
            (5, 36, 1, "media coverage", "ok"),
        ]:
            conn.execute("INSERT INTO search_queries(id, case_id, job_id, purpose, status) VALUES(?,?,?,?,?)",
                         (query_id, case, job, purpose, status))
            conn.execute("INSERT INTO search_results(query_id, url, title) VALUES(?,?,?)",
                         (query_id, f"https://example.org/{query_id}", self.case["name"]))
        ctx = SimpleNamespace(id=1, case=self.case, terms=research.case_terms(self.case),
                              provider=True, state={}, search_unit=0, stage=lambda *args: None)
        with patch.object(db, "_conn", conn), patch.object(research, "gather", return_value=[]), \
                patch.object(research, "expand_search", return_value=[]):
            results = research.stage_search(ctx)
        self.assertEqual([r["url"] for r in results], ["https://example.org/1"])
        self.assertEqual(results[0]["purpose"], "identity check")
        self.assertGreater(results[0]["identity_score"], 0)


if __name__ == "__main__":
    unittest.main()
