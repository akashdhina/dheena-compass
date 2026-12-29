import unittest

from scripts.discover_recruitment import classify_notice, extract_notices


class DiscoveryTests(unittest.TestCase):
    def test_notice_classification_preserves_updates(self):
        self.assertEqual(classify_notice("Corrigendum to recruitment notification"), "Correction / addendum")
        self.assertEqual(classify_notice("Final result and selection list"), "Result / selection update")
        self.assertEqual(classify_notice("Admit card download and exam date"), "Exam-stage update")
        self.assertEqual(classify_notice("Direct recruitment to Assistant Professor posts"), "Recruitment notice")
        self.assertEqual(classify_notice("Combined Civil Services Examination notification"), "Examination notice")

    def test_extracts_official_link_with_table_context(self):
        html = """
        <table><tr>
          <td>1</td><td>14/2026</td>
          <td><a href="/files/notification-14-2026.pdf">Combined Technical Services Examination (Non-Interview Posts)</a></td>
          <td>08/12/2026</td><td>06/01/2027</td>
        </tr></table>
        """
        source = {
            "id": "test-source",
            "name": "Test Commission",
            "region": "Tamil Nadu",
            "url": "https://example.gov.in/notices",
        }
        results = extract_notices(html, source, source["url"], "2026-12-29T00:00:00Z")
        self.assertEqual(len(results), 1)
        self.assertIn("Combined Technical Services", results[0]["title"])
        self.assertEqual(results[0]["notice_type"], "Examination notice")
        self.assertEqual(results[0]["verification_status"], "unverified")
        self.assertEqual(results[0]["official_url"], "https://example.gov.in/files/notification-14-2026.pdf")

    def test_ignores_off_domain_links(self):
        html = '<a href="https://fake.example/jobs">Government Recruitment Notification</a>'
        source = {"id": "test", "name": "Test", "region": "India", "url": "https://example.gov.in"}
        self.assertEqual(extract_notices(html, source, source["url"], "2026-12-29T00:00:00Z"), [])


if __name__ == "__main__":
    unittest.main()
