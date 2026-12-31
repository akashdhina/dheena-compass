import unittest
from unittest.mock import patch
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


    def test_district_project_walk_in_roles_are_discovered(self):
        self.assertTrue(discovery.is_relevant_notice(
            "tn-district-coimbatore",
            "Walk-in interview for Project Technical Support-II",
        ))
        self.assertTrue(discovery.is_relevant_notice(
            "tn-district-tiruppur",
            "Recruitment of Project Assistant and Field Worker on contractual basis",
        ))
        self.assertFalse(discovery.is_relevant_notice(
            "tn-district-coimbatore",
            "Press release regarding district-level review meeting",
        ))

    @patch("scripts.discover_recruitment.requests.get")
    def test_robots_check_uses_bounded_request_without_retrying_blocked_hosts(self, mock_get):
        root = "https://robots-test.example"
        discovery._robots_cache.pop(root, None)
        response = mock_get.return_value
        response.status_code = 404
        response.ok = False
        allowed, _ = discovery.robots_check(root + "/jobs")
        self.assertTrue(allowed)
        mock_get.assert_called_once_with(
            root + "/robots.txt",
            headers={"User-Agent": discovery.USER_AGENT},
            timeout=(4, 6),
            allow_redirects=True,
        )
        discovery._robots_cache.pop(root, None)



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
        self.assertIn("qualification", reason.lower())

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


    def test_document_checklist_fragments_are_not_qualifications(self):
        self.assertFalse(verifier.is_substantive_qualification(
            "accompanied by self-attested copies of documents on educational qualifications, research"
        ))
        self.assertFalse(verifier.is_substantive_qualification(
            "5 Educational Qualification 6 Total Marks obtained in the qualifying examination with"
        ))
        self.assertTrue(verifier.is_substantive_qualification(
            "M.Sc. in Wildlife Biology, Botany, Zoology or Ecology with at least 60% marks."
        ))

    def test_document_checklist_fragment_is_not_an_organisation(self):
        self.assertFalse(verifier.is_credible_organisation(
            "birth, mark sheets of all examinations, community certificate"
        ))
        self.assertTrue(verifier.is_credible_organisation(
            "District Health Society, Salem"
        ))

    def test_existing_publication_quality_gate_rejects_corrupted_record(self):
        record = {
            "title": "Recruitment Notification – District Forest Office, Perambalur",
            "organisation": "birth, mark sheets of all examinations, community certificate",
            "qualification": "accompanied by self-attested copies of documents on educational qualifications",
            "applicationEnd": "2027-01-06",
            "officialNotificationUrl": "https://cdn.s3waas.gov.in/s3test/notice.pdf",
            "verificationMethod": "Automated check of issuing-organisation notification",
        }
        valid, reason = verifier.publication_record_quality(record)
        self.assertFalse(valid)
        self.assertIn("organisation", reason)

    def test_new_institutional_official_sources_are_configured(self):
        import json
        from pathlib import Path
        config = json.loads((Path(__file__).resolve().parents[1] / "data" / "recruitment-sources.json").read_text(encoding="utf-8"))
        source_ids = {source["id"] for source in config["sources"] if source.get("enabled")}
        self.assertTrue({
            "tn-state-archaeology-recruitment",
            "tnjfu-careers",
            "cmrl-job-notifications",
            "anna-university-recruitments",
            "nlc-current-openings",
            "sbi-current-openings", "sebi-vacancies",
            "tnpdcl-recruitment", "tanuvas-vacancies",
            "iitm-icsr-careers", "nitt-job-opportunities", "iimtrichy-careers", "aiims-madurai-vacancies", "tn-coop-srb-notifications", "hpcl-job-openings", "ntpc-jobs", "iocl-job-openings", "bhel-careers" ,
            "csir-cecri-opportunities", "csir-clri-careers", "icmr-nie-careers", "indian-bank-careers", "canara-bank-recruitment", "union-bank-recruitment", "rbi-vacancies", "bank-of-baroda-opportunities", "uco-bank-job-opportunities", "tnpl-work-with-us"
        }.issubset(source_ids))


    def test_tanuvas_vacancy_table_detects_project_posts_and_cutoff_date(self):
        html = """
        <table>
          <tr><th>Job Details/ Description</th><th>Application Cut-Off Date</th>
              <th>Screening Date/ Interview Date</th><th>For Details</th></tr>
          <tr><td>Walk-In-Interview for the Post of Project Associate-I and Project Associate-II and Field Worker in Clinics-MVC-Chennai</td>
              <td>31 - 12 - 2026</td><td>31 - 12 - 2026</td>
              <td><a href="/admin/uploads/vacancies/project-notice.pdf">More</a></td></tr>
        </table>
        """
        source = {"id": "tanuvas-vacancies",
                  "name": "Tamil Nadu Veterinary and Animal Sciences University",
                  "region": "Tamil Nadu", "url": "https://www.tanuvas.ac.in/vacancies.php",
                  "source_type": "official"}
        notices = discovery.extract_notices(html, source, source["url"], "2026-12-30T00:00:00Z")
        self.assertEqual(len(notices), 1)
        self.assertEqual(notices[0]["source_last_date"], "2026-12-31")
        self.assertIn("Project Associate", notices[0]["title"])
        self.assertTrue(notices[0]["official_url"].endswith("project-notice.pdf"))

    def test_date_parsing_accepts_spaced_numeric_date_formats(self):
        self.assertEqual(discovery.parse_date_value("31 - 12 - 2026"), "2026-12-31")
        self.assertEqual(verifier.parse_date("31 - 12 - 2026"), "2026-12-31")

    def test_added_official_recruiter_hosts_and_batch_capacity(self):
        self.assertTrue(verifier.looks_like_recruiter_host("sbi.bank.in"))
        self.assertTrue(verifier.looks_like_recruiter_host("www.tnpdcl.org"))
        for host in ("cecri.res.in", "www.clri.org", "indianbank.bank.in", "canarabank.bank.in", "unionbankofindia.bank.in", "opportunities.rbi.org.in", "bankofbaroda.bank.in", "uco.bank.in", "www.tnpl.com"):
            self.assertTrue(verifier.looks_like_recruiter_host(host), host)
        for host in ("nitt.edu", "www.annauniv.edu", "tncoopsrb.in", "hindustanpetroleum.com", "ntpc.co.in", "careers.bhel.in"):
            self.assertTrue(verifier.looks_like_recruiter_host(host), host)
        self.assertGreaterEqual(verifier.MAX_LEADS_PER_RUN, 100)
        self.assertGreaterEqual(verifier.MAX_CANDIDATES_PER_LEAD, 8)


if __name__ == "__main__":
    unittest.main()


class InstitutionalSourceQualityTests(unittest.TestCase):
    def test_university_and_institute_sources_reject_navigation_noise(self):
        source_ids = (
            "university-of-madras-appointments", "tnjfu-careers",
            "anna-university-recruitments", "csir-clri-careers",
        )
        irrelevant_titles = (
            "e-Sanad portal for online certificate verification",
            "Wi-Fi registration for students",
            "Vision 2030 and institutional mission",
            "National Conference on Fisheries Research",
            "Pensioner life certificate registration",
        )
        for source_id in source_ids:
            for title in irrelevant_titles:
                self.assertFalse(discovery.is_relevant_notice(source_id, title), (source_id, title))

    def test_institutional_sources_keep_specific_recruitment_titles(self):
        self.assertTrue(discovery.is_relevant_notice(
            "university-of-madras-appointments",
            "Recruitment of Project Associate-I on contractual basis",
        ))
        self.assertTrue(discovery.is_relevant_notice(
            "tnjfu-careers",
            "Walk-in interview for Project Technical Support-II",
        ))
        self.assertTrue(discovery.is_relevant_notice(
            "anna-university-recruitments",
            "Advertisement for the post of Assistant Professor",
        ))

    def test_expired_official_deadlines_are_archived_for_non_district_sources(self):
        item = {"source_id": "tnjfu-careers", "source_type": "official",
                "notice_type": "Recruitment notice", "source_last_date": "2026-12-30"}
        status, reason = discovery.discovery_archive_state(item, date(2026, 12, 31))
        self.assertEqual(status, "archive")
        self.assertIn("Official source deadline", reason)
