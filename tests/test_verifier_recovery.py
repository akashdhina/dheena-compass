import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import verify_recruitment as verifier


class VerificationRecoveryTests(unittest.TestCase):
    def test_recovers_official_links_from_trusted_aggregator_article(self):
        item = {
            "source_type": "aggregator",
            "source_article_url": "https://www.tamilanjobs.com/example-recruitment",
        }
        expected = [{"url": "https://example.gov.in/recruitment/notice.pdf", "label": "Official notification"}]
        with patch.object(verifier, "robots_check", return_value=(True, "robots.txt checked")), \
             patch.object(verifier, "fetch_limited", return_value=("<html></html>".encode(), item["source_article_url"], "text/html")), \
             patch.object(verifier, "extract_article_candidates", return_value=(expected, None)):
            candidates, error = verifier.recover_article_candidates(item)
        self.assertEqual(candidates, expected)
        self.assertIsNone(error)

    def test_does_not_fetch_untrusted_article_host(self):
        item = {
            "source_type": "aggregator",
            "source_article_url": "https://example.com/fake-recruitment",
        }
        with patch.object(verifier, "fetch_limited") as fetch:
            candidates, error = verifier.recover_article_candidates(item)
        self.assertEqual(candidates, [])
        self.assertIn("trusted aggregator", error)
        fetch.assert_not_called()

    def test_respects_robots_denial_during_article_recovery(self):
        item = {
            "source_type": "aggregator",
            "source_article_url": "https://www.tamilanjobs.com/example-recruitment",
        }
        with patch.object(verifier, "robots_check", return_value=(False, "robots.txt returned HTTP 403")), \
             patch.object(verifier, "fetch_limited") as fetch:
            candidates, error = verifier.recover_article_candidates(item)
        self.assertEqual(candidates, [])
        self.assertIn("not permitted", error)
        fetch.assert_not_called()

    def test_queue_includes_records_without_pre_extracted_candidates(self):
        leads = [
            {
                "id": f"lead-{index}",
                "title": f"Recruitment notice {index}",
                "notice_type": "Recruitment notice",
                "source_type": "aggregator",
                "source_article_url": f"https://www.tamilanjobs.com/notice-{index}",
                "detected_at": f"2026-12-{29-index:02d}T00:00:00Z",
            }
            for index in range(1, 5)
        ]
        with tempfile.TemporaryDirectory() as directory:
            verified_path = Path(directory) / "verified.json"
            review_path = Path(directory) / "review.json"
            with patch.object(verifier, "load_json", side_effect=[
                {"notices": leads},
                {"vacancies": []},
                {"entries": []},
            ]), patch.object(verifier, "evaluate_lead", side_effect=[
                (None, {"id": lead["id"], "status": "pending_review", "candidateChecks": []})
                for lead in leads[:2]
            ]) as evaluate, patch.object(verifier, "MAX_LEADS_PER_RUN", 2), \
                 patch.object(verifier, "VERIFIED_FILE", verified_path), \
                 patch.object(verifier, "REVIEW_FILE", review_path):
                result = verifier.main()

            self.assertEqual(result, 0)
            self.assertEqual(evaluate.call_count, 2)
            output = json.loads(review_path.read_text(encoding="utf-8"))
            self.assertEqual(output["summary"]["leads_checked"], 2)
            self.assertEqual(output["summary"]["queued_not_checked"], 2)
            self.assertEqual(len(output["entries"]), 4)
            self.assertEqual(
                sum("Verification queue limit reached" in entry.get("reason", "") for entry in output["entries"]),
                2,
            )


if __name__ == "__main__":
    unittest.main()
