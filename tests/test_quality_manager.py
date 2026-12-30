import unittest

from scripts import quality_manager as quality
from scripts import verify_recruitment as verifier


class QualityManagerTests(unittest.TestCase):
    def test_kancheepuram_source_slug_resolves_district_name(self):
        item = {
            "id": "notice-1",
            "source_id": "tn-district-kancheepuram",
            "title": "Kanchipuram DCPU Support Persons under POCSO Act — 6 Vacancies",
            "source_name": "Kancheepuram District — Recruitment",
            "source_context": "District Child Protection Unit recruitment",
        }
        self.assertEqual(quality.infer_tn_district(item), "Kancheepuram")

    def test_count_is_extracted_from_notice_title(self):
        self.assertEqual(
            quality.extract_vacancy_count(
                "Kanchipuram, District Child Protection Unit – Support Persons under POCSO Act – Notification for 6 Vacancies"
            ),
            "6",
        )

    def test_multiple_post_rows_without_total_do_not_invent_total(self):
        document = (
            "Junior Transcriptor — 113 posts; Transport Assistant — 25 posts; "
            "Photocopier Operator — 4 posts; Bearer — 1 post."
        )
        self.assertIsNone(quality.extract_vacancy_count(document))

    def test_explicit_total_takes_precedence_over_post_breakdown(self):
        document = (
            "Total number of posts: 143. Junior Transcriptor — 113 posts; "
            "Transport Assistant — 25 posts; Photocopier Operator — 4 posts; Bearer — 1 post."
        )
        self.assertEqual(quality.extract_vacancy_count(document), "143")

    def test_application_form_link_is_not_a_notification_candidate(self):
        self.assertTrue(quality.is_application_form_document(
            "https://cdn.s3waas.gov.in/sample/form.pdf",
            "Appilication (526 KB)",
        ))
        self.assertFalse(quality.is_application_form_document(
            "https://cdn.s3waas.gov.in/sample/notification.pdf",
            "View notification",
        ))

    def test_aggregator_qualification_cannot_replace_missing_official_eligibility(self):
        item = {
            "id": "aggregator-lead",
            "source_type": "aggregator",
            "title": "Support Person Recruitment",
            "region": "Tamil Nadu",
            "aggregator_qualification": "Postgraduate degree in Social Work or Psychology from a recognised university.",
        }
        document = (
            "District Child Protection Unit. Support Person recruitment notification. "
            "Applications are invited for eligible candidates. "
            "Last date for receipt of applications: 08.01.2027."
        )
        vacancy, reason = verifier.validate_document(
            item, document, "https://cdn.s3waas.gov.in/sample/support-person-notification.pdf"
        )
        self.assertIsNone(vacancy)
        self.assertIn("qualification", reason.lower())

    def test_standalone_application_form_text_is_rejected(self):
        text = (
            "APPLICATION FORM FOR SUPPORT PERSON. Name of Applicant: "
            "Date of Birth: Permanent Address: Signature of Applicant:"
        )
        self.assertTrue(quality.is_application_form_document(
            "https://cdn.s3waas.gov.in/sample/document.pdf", text=text
        ))

    def test_qualification_prompt_is_rejected(self):
        self.assertFalse(quality.QUALIFICATION_SIGNAL_RE.search("5. State your educational qualifications"))
        self.assertTrue(quality.BAD_QUALIFICATION_RE.search("5. State your educational qualifications"))

    def test_previously_published_leads_are_rechecked_before_backlog(self):
        leads = [
            {"id": "new-lead", "region": "Tamil Nadu", "source_type": "official",
             "official_url": "https://example.gov.in/new.pdf", "detected_at": "2026-12-30"},
            {"id": "published-lead", "region": "Tamil Nadu", "source_type": "official",
             "official_url": "https://example.gov.in/old.pdf", "detected_at": "2026-12-01"},
        ]
        selected, _ = verifier.select_leads_for_verification(
            leads, [], limit=1, priority_ids={"published-lead"}
        )
        self.assertEqual(selected[0]["id"], "published-lead")

    def test_manual_reviewed_legacy_record_gets_explicit_manual_provenance(self):
        record = {
            "id": "manual-legacy",
            "title": "Occupational Therapist — District Health Society, Tiruchirappalli",
            "organisation": "District Health Society, Tiruchirappalli",
            "location": "Tiruchirappalli, Tamil Nadu",
            "qualification": "Bachelor’s or Master’s Degree in Occupational Therapy from a recognised university.",
            "vacancyCount": "1",
            "applicationEnd": "2027-01-12",
            "officialNotificationUrl": "https://cdn.s3waas.gov.in/sample/notification.pdf",
            "verificationMethod": "Manual visual review of the official district recruitment notice",
        }
        upgraded = quality.backfill_manual_review_evidence(record)
        self.assertEqual(upgraded["qualityStatus"], "manual-approved")
        self.assertEqual(upgraded["fieldEvidence"]["qualification"]["status"], "manual_review")
        self.assertTrue(quality.validate_record(upgraded, require_evidence=True)[0])

    def test_legacy_record_without_field_evidence_is_quarantined(self):
        record = {
            "id": "legacy",
            "title": "Case Worker Recruitment",
            "organisation": "District Child Protection Unit, Coimbatore",
            "location": "Coimbatore, Tamil Nadu",
            "qualification": "12th pass from a recognised Board. Good communication skills.",
            "vacancyCount": "1",
            "applicationEnd": "2027-01-09",
            "officialNotificationUrl": "https://cdn.s3waas.gov.in/sample/notification.pdf",
            "sourceDiscoveryId": "district-case-worker",
        }
        valid, issues = quality.validate_record(record, require_evidence=True)
        self.assertFalse(valid)
        self.assertIn("field_evidence_missing:title", issues)

    def test_kc_support_person_record_passes_with_field_evidence(self):
        item = {
            "id": "kanchi-support-person",
            "source_id": "tn-district-kancheepuram",
            "source_type": "official",
            "source_page": "https://kancheepuram.nic.in/notice_category/recruitment/",
            "source_context": "Notification for 6 Vacancies",
            "title": "Kanchipuram District Child Protection Unit Support Persons under POCSO Act — Notification for 6 Vacancies",
            "source_name": "Kancheepuram District — Recruitment",
            "region": "Tamil Nadu",
            "source_opening_date": "2027-01-02",
            "source_last_date": "2027-01-16",
        }
        document = (
            "DISTRICT CHILD PROTECTION UNIT KANCHEEPURAM. RECRUITMENT NOTIFICATION. "
            "Applications are invited for six Support Person positions under the POCSO Act. "
            "Number of vacancies: 6. Educational Qualification: Postgraduate degree in "
            "Social Work, Sociology, Law, Psychology, Child Development, Health or Education; "
            "or a graduate with three years of experience in child protection. "
            "Last date for receipt of applications: 16.01.2027."
        )
        vacancy, reason = verifier.validate_document(
            item, document,
            "https://cdn.s3waas.gov.in/sample/kancheepuram-support-person-notification.pdf"
        )
        self.assertIsNotNone(vacancy, reason)
        self.assertEqual(vacancy["vacancyCount"], "6")
        self.assertEqual(vacancy["district"], "Kancheepuram")
        self.assertEqual(vacancy["location"], "Kancheepuram, Tamil Nadu")
        self.assertEqual(vacancy["organisation"], "District Child Protection Unit, Kancheepuram")
        self.assertEqual(vacancy["fieldEvidence"]["qualification"]["status"], "confirmed")
        self.assertTrue(quality.validate_record(vacancy, require_evidence=True)[0])

    def test_official_listing_and_pdf_date_conflict_goes_to_review(self):
        item = {
            "id": "date-conflict",
            "source_id": "tn-district-coimbatore",
            "source_type": "official",
            "source_page": "https://coimbatore.nic.in/notice_category/recruitment/",
            "source_context": "Case Worker recruitment",
            "title": "Case Worker Recruitment",
            "source_name": "Coimbatore District — Recruitment",
            "region": "Tamil Nadu",
            "source_last_date": "2027-01-09",
        }
        document = (
            "District Child Protection Unit Coimbatore. Recruitment notification. "
            "Case Worker. Educational Qualification: 12th pass from a recognised Board. "
            "Last date for receipt of applications: 10.01.2027."
        )
        vacancy, reason = verifier.validate_document(
            item, document, "https://cdn.s3waas.gov.in/sample/case-worker-notification.pdf"
        )
        self.assertIsNone(vacancy)
        self.assertIn("closing date conflicts", reason.lower())

    def test_district_source_cannot_publish_as_statewide_only(self):
        record = {
            "id": "district-record",
            "title": "Case Worker Recruitment",
            "organisation": "District Child Protection Unit, Coimbatore",
            "location": "Tamil Nadu",
            "qualification": "12th pass from a recognised Board.",
            "vacancyCount": "1",
            "applicationEnd": "2027-01-09",
            "officialNotificationUrl": "https://cdn.s3waas.gov.in/sample/notification.pdf",
            "sourceDiscoveryId": "tn-district-coimbatore-123456",
        }
        valid, issues = quality.validate_record(record, require_evidence=False)
        self.assertFalse(valid)
        self.assertIn("location_not_specific_for_district_recruitment", issues)

    def test_aggregator_vacancy_count_is_not_published_without_official_support(self):
        item = {
            "id": "aggregator-case-worker",
            "source_type": "aggregator",
            "title": "Coimbatore Case Worker Recruitment — 2 Vacancies",
            "region": "Tamil Nadu",
            "source_name": "Job update",
            "source_context": "2 Vacancies",
            "aggregator_qualification": "12th pass from a recognised Board.",
        }
        document = (
            "District Child Protection Unit, Coimbatore. Case Worker Recruitment Notification. "
            "Educational Qualification: 12th pass from a recognised Board. "
            "Last date for receipt of applications: 09.01.2027."
        )
        vacancy, reason = verifier.validate_document(
            item, document, "https://coimbatore.nic.in/sample/case-worker-notification.pdf"
        )
        self.assertIsNotNone(vacancy, reason)
        self.assertIsNone(vacancy["vacancyCount"])
        self.assertEqual(vacancy["fieldEvidence"]["vacancyCount"]["status"], "not_stated")
        self.assertTrue(quality.validate_record(vacancy, require_evidence=True)[0])

    def test_publication_gate_rejects_count_conflict(self):
        record = {
            "id": "conflict",
            "title": "Support Person Recruitment — 6 Vacancies",
            "organisation": "District Child Protection Unit, Kancheepuram",
            "location": "Kancheepuram, Tamil Nadu",
            "qualification": "Postgraduate degree in Social Work, Sociology or Psychology.",
            "vacancyCount": "5",
            "applicationEnd": "2027-01-16",
            "officialNotificationUrl": "https://cdn.s3waas.gov.in/sample/notification.pdf",
        }
        valid, issues = quality.validate_record(record, require_evidence=False)
        self.assertFalse(valid)
        self.assertIn("vacancy_count_conflicts_with_official_title_or_text", issues)


    def test_incomplete_ocr_qualification_fragments_are_rejected(self):
        self.assertFalse(quality.is_complete_qualification(
            "M.F.Sc. (Fishing Technology and Fisheries"
        ))
        self.assertFalse(quality.is_complete_qualification(
            "M.Sc. in Wildlife Biology / Botany / Zoology / Ecology / Biodiversity and"
        ))
        self.assertFalse(quality.is_complete_qualification(
            "B.F.Sc. (Bachelor of Fisheries Science). Alternate qualification: In the absence of"
        ))
        self.assertTrue(quality.is_complete_qualification(
            "M.F.Sc. (Fishing Technology and Fisheries Engineering / Fisheries Engineering and Technology / Fishing Technology and Engineering)"
        ))
        self.assertTrue(quality.is_complete_qualification(
            "B.F.Sc. (Bachelor of Fisheries Science). Alternate: M.Sc. in Marine Biology, Zoology or Life Science may be considered."
        ))

    def test_organisation_extraction_preamble_is_not_accepted_as_issuer(self):
        phrase = "guidelines issued by the Department of Environment and Climate Change"
        self.assertTrue(quality.BAD_ORGANISATION_RE.search(phrase))
        self.assertFalse(verifier.is_credible_organisation(phrase))



if __name__ == "__main__":
    unittest.main()
