import unittest
from datetime import date
from scripts import discover_recruitment as discovery
from scripts import verify_recruitment as verifier


class TamilNaduDistrictSourceTests(unittest.TestCase):
    def test_extracts_official_district_notice_and_application_dates(self):
        html = """
        <table><thead><tr><th>Title</th><th>Description</th><th>Start Date</th><th>End Date</th><th>File</th></tr></thead>
        <tbody><tr>
        <td>Department of Children Welfare and Special Services – Recruitment</td>
        <td>Applications are invited for eligible candidates for district posts.</td>
        <td>21/12/2026</td><td>19/01/2027</td>
        <td><a href="https://cdn.s3waas.gov.in/s3test/uploads/2026/12/notice.pdf">View (894 KB)</a>
        <a href="https://cdn.s3waas.gov.in/s3test/uploads/2026/12/form.pdf">Application Form</a></td>
        </tr></tbody></table>
        """
        source = {"id": "tn-district-tiruppur", "name": "Tiruppur District — Recruitment",
                  "url": "https://tiruppur.nic.in/notice_category/recruitment/",
                  "region": "Tamil Nadu", "source_type": "official"}
        notices = discovery.extract_notices(html, source, source["url"], "2026-12-30T00:00:00Z")
        self.assertEqual(len(notices), 1)
        notice = notices[0]
        self.assertEqual(notice["source_opening_date"], "2026-12-21")
        self.assertEqual(notice["source_last_date"], "2027-01-19")
        self.assertIn("notice.pdf", notice["official_url"])
        self.assertEqual(notice["region"], "Tamil Nadu")

    def test_notification_link_is_preferred_over_generic_view_form_link(self):
        html = """
        <table><thead><tr><th>Title</th><th>Description</th><th>Start Date</th><th>End Date</th><th>File</th></tr></thead>
        <tbody><tr>
        <td>District Health Society Recruitment</td><td>Applications invited for posts</td>
        <td>15/12/2026</td><td>30/12/2026</td>
        <td><a href="https://cdn.s3waas.gov.in/s3test/0001.pdf">View (221 KB)</a>
        <a href="https://cdn.s3waas.gov.in/s3test/0002.pdf">Medical College Notification</a></td>
        </tr></tbody></table>
        """
        source = {"id": "tn-district-tiruppur", "name": "Tiruppur District",
                  "url": "https://tiruppur.nic.in/notice_category/recruitment/",
                  "region": "Tamil Nadu", "source_type": "official"}
        notice = discovery.extract_notices(html, source, source["url"], "2026-12-30T00:00:00Z")[0]
        self.assertIn("0002.pdf", notice["official_url"])

    def test_old_district_notices_are_archived_by_official_deadline(self):
        item = {"source_id": "tn-district-salem", "source_type": "official", "source_last_date": "2026-12-12"}
        self.assertEqual(discovery.discovery_archive_state(item, date(2026, 12, 30))[0], "archive")


class VerificationPolicyTests(unittest.TestCase):
    def test_official_district_title_can_identify_recruitment_wording(self):
        item = {"id": "district-case-worker", "title": "Case Worker Recruitment",
                "source_type": "official", "region": "Tamil Nadu",
                "source_context": "Applications are invited to fill one vacant Case Worker post."}
        document = (
            "District Child Protection Unit, Coimbatore. Case Worker. "
            "Educational Qualification: 12th passed from a recognised Board. "
            "Last date for receipt of applications: 09.01.2027."
        )
        vacancy, reason = verifier.validate_document(item, document, "https://cdn.s3waas.gov.in/test/case-worker.pdf")
        self.assertIsNotNone(vacancy, reason)

    def test_verified_notice_can_have_unstated_opening_date(self):
        item = {"id": "district-support-person-1",
                "title": "Department of Children Welfare and Special Services Recruitment",
                "source_type": "official", "region": "Tamil Nadu"}
        document = ("Department of Children Welfare and Special Services. Recruitment notification. "
                    "Applications are invited for eligible candidates. "
                    "Educational Qualification: Any Degree from a recognised university. "
                    "Last date for receipt of applications: 19.01.2027.")
        vacancy, reason = verifier.validate_document(item, document, "https://cdn.s3waas.gov.in/test/notice.pdf")
        self.assertIsNotNone(vacancy, reason)
        self.assertIsNone(vacancy["applicationStart"])
        self.assertEqual(vacancy["applicationEnd"], "2027-01-19")

    def test_official_district_listing_can_supply_dates_when_pdf_omits_them(self):
        item = {"id": "district-child-welfare-1",
                "title": "Department of Children Welfare and Special Services Recruitment",
                "source_type": "official", "region": "Tamil Nadu",
                "source_opening_date": "2026-12-21", "source_last_date": "2027-01-19"}
        document = ("Department of Children Welfare and Special Services. Recruitment notification. "
                    "Applications are invited for eligible candidates. "
                    "Educational Qualification: Any Degree from a recognised university.")
        vacancy, reason = verifier.validate_document(item, document, "https://cdn.s3waas.gov.in/test/notice.pdf")
        self.assertIsNotNone(vacancy, reason)
        self.assertEqual(vacancy["applicationStart"], "2026-12-21")
        self.assertEqual(vacancy["applicationEnd"], "2027-01-19")
        self.assertEqual(vacancy["verificationEvidence"]["applicationDatesSource"], "official_district_listing")

    def test_application_form_field_is_not_accepted_as_qualification(self):
        item = {"id": "district-support-person", "title": "Support Person Recruitment",
                "source_type": "official", "region": "Tamil Nadu"}
        document = (
            "District Child Protection Unit. Support Person recruitment notification. "
            "Educational Qualification (Enclose the copy of supporting documents). "
            "Last date for receipt of applications: 08.01.2027."
        )
        vacancy, reason = verifier.validate_document(
            item, document, "https://cdn.s3waas.gov.in/test/application-form.pdf"
        )
        self.assertIsNone(vacancy)
        self.assertIn("application-form field", reason)

    def test_queued_placeholder_does_not_count_as_a_previous_check(self):
        leads = [
            {"id": "checked", "region": "Tamil Nadu", "source_type": "official", "detected_at": "2026-12-01"},
            {"id": "queued", "region": "Tamil Nadu", "source_type": "official", "detected_at": "2026-12-02"},
            {"id": "new", "region": "Tamil Nadu", "source_type": "official", "detected_at": "2026-12-03"},
        ]
        previous = [
            {"id": "checked", "status": "pending_review", "checkedAt": "2026-12-29T16:00:00Z"},
            {"id": "queued", "status": "queued", "queuedAt": "2026-12-29T16:00:00Z"},
        ]
        selected, remaining = verifier.select_leads_for_verification(leads, previous, 2)
        self.assertEqual({item["id"] for item in selected}, {"queued", "new"})
        self.assertEqual([item["id"] for item in remaining], ["checked"])


if __name__ == "__main__":
    unittest.main()
