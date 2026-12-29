import unittest

from scripts.discover_recruitment import classify_notice, extract_notices, notice_date_from_title


class DiscoveryTests(unittest.TestCase):
    def test_notice_classification_preserves_updates(self):
        self.assertEqual(classify_notice("Corrigendum to recruitment notification"), "Correction / addendum")
        self.assertEqual(classify_notice("Final result and selection list"), "Result / selection update")
        self.assertEqual(classify_notice("Admit card download and exam date"), "Exam-stage update")
        self.assertEqual(classify_notice("Direct recruitment to Assistant Professor posts"), "Recruitment notice")
        self.assertEqual(classify_notice("Combined Civil Services Examination notification"), "Examination notice")
        self.assertEqual(classify_notice("23 Dec 26 Updated Vacancies as on 23.12.2026"), "Recruitment notice")
        self.assertEqual(classify_notice("23 Dec 26 Scores of Online Preliminary Examination"), "Exam-stage update")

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

    def test_ibps_ignores_static_navigation_and_classifies_individual_notices(self):
        html = """
        <main>
          <nav><a href="/index.php/recruitment/">RECRUITMENT EXAMS</a>
          <a href="/index.php/services">Personnel Selection Services for Recruitment, Promotion and Placement</a>
          <a href="/index.php/specialist-officers">CRP Specialist Officer</a></nav>
          <table>
            <tr><td><a href="/notice/1">24 Dec 26 Corrigendum dated 24.12.2026 in connection with CRP-PO/MTs-XVI</a></td></tr>
            <tr><td><a href="/notice/2">23 Dec 26 Updated Vacancies as on 23.12.2026 for CRP-CSA-XVI</a></td></tr>
            <tr><td><a href="/notice/3">23 Dec 26 Scores of Online Preliminary Examination for CRP-CSA-XVI</a></td></tr>
          </table>
        </main>
        """
        source = {"id": "ibps-recent-updates", "name": "IBPS", "region": "All India", "url": "https://www.ibps.in/index.php/crp-updates/"}
        results = extract_notices(html, source, source["url"], "2026-12-29T00:00:00Z")
        self.assertEqual(len(results), 3)
        self.assertEqual(results[0]["notice_type"], "Correction / addendum")
        self.assertEqual(results[1]["notice_type"], "Recruitment notice")
        self.assertEqual(results[2]["notice_type"], "Exam-stage update")
        self.assertEqual(results[0]["notice_date"], "2026-12-24")

    def test_parses_date_from_ibps_notice_title(self):
        self.assertEqual(notice_date_from_title("24 Dec 26 Corrigendum"), "2026-12-24")
        self.assertIsNone(notice_date_from_title("Corrigendum without a date"))


if __name__ == "__main__":
    unittest.main()
