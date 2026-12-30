import unittest
from datetime import date

from scripts.verify_recruitment import (
    extract_application_dates,
    extract_qualification,
    match_identity,
    validate_document,
    verification_candidates,
    relevant_official_links_from_html,
)

from scripts.discover_recruitment import (
    classify_notice,
    discovery_archive_state,
    infer_region,
    merge_notice_item,
    deduplicate_discovery_notices,
    expand_duplicate_listings,
    extract_notices,
    notice_date_from_title,
    same_official_host,
    extract_article_candidates,
    extract_rss_notices,
    extract_tamilanguide_telegram,
    extract_tamilanguide_tables,
    extract_tamilanjobs_pagination,
)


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
            "id": "test-source", "name": "Test Commission", "region": "Tamil Nadu",
            "url": "https://example.gov.in/notices",
        }
        results = extract_notices(html, source, source["url"], "2026-12-29T00:00:00Z")
        self.assertEqual(len(results), 1)
        self.assertIn("Combined Technical Services", results[0]["title"])
        self.assertEqual(results[0]["notice_type"], "Examination notice")
        self.assertEqual(results[0]["verification_status"], "unverified")
        self.assertEqual(results[0]["official_url"], "https://example.gov.in/files/notification-14-2026.pdf")

    def test_extracts_cmrl_employment_notification_post_and_iso_dates(self):
        html = """
        <table>
          <tr><th>Employment Notification No.</th><th>Post Name</th><th>Appl. Start Date</th><th>Appl. End Date</th><th>Details</th></tr>
          <tr><td>CMRL-HR-CON-DEP-11-2026</td><td>DGM/DM/AM (F&A)</td><td>2026-12-23</td><td>2027-01-20</td>
          <td><a href="/details/11">Job Details</a><a href="/apply/11">Apply Now</a></td></tr>
        </table>
        """
        source = {
            "id": "cmrl-job-notifications", "name": "Chennai Metro Rail Limited",
            "region": "Tamil Nadu", "url": "https://careers.chennaimetrorail.org/addCareer_tab.php",
        }
        notices = extract_notices(html, source, source["url"], "2026-12-30T00:00:00Z")
        self.assertEqual(len(notices), 1)
        self.assertEqual(notices[0]["title"], "DGM/DM/AM (F&A)")
        self.assertEqual(notices[0]["source_opening_date"], "2026-12-23")
        self.assertEqual(notices[0]["source_last_date"], "2027-01-20")
        self.assertTrue(notices[0]["official_url"].endswith("/details/11"))

    def test_extracts_tnjfu_vacancy_from_dated_career_card(self):
        html = """
        <div class="career-card">
          <h3>Farm Manager (Contractual), 1 post — TNJFU Headquarters</h3>
          <p>Last date 31.12.2026</p>
          <a href="/uploads/farm-manager-notification.pdf">Download Notification</a>
        </div>
        """
        source = {
            "id": "tnjfu-careers", "name": "Tamil Nadu Dr. J. Jayalalithaa Fisheries University",
            "region": "Tamil Nadu", "url": "https://tnjfu.ac.in/careers",
        }
        notices = extract_notices(html, source, source["url"], "2026-12-30T00:00:00Z")
        self.assertEqual(len(notices), 1)
        self.assertIn("Farm Manager", notices[0]["title"])
        self.assertEqual(notices[0]["source_last_date"], "2026-12-31")
        self.assertTrue(notices[0]["official_url"].endswith("farm-manager-notification.pdf"))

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

    def test_isro_uses_post_column_and_extracts_source_dates(self):
        html = """
        <table>
          <tr><th>Location</th><th>Post</th><th>Advertisement Number</th><th>Opening Date</th><th>Last Date of Submission</th><th>More Details</th></tr>
          <tr><td>Department of Space</td><td>Project Scientist-C and Junior Research Fellow</td>
          <td>NESAC/RMT/03/2026</td><td>December 15, 2026</td><td>January 15, 2027</td>
          <td><a href="/careers/nesac-2026.pdf">More Details</a></td></tr>
        </table>
        """
        source = {
            "id": "isro-current-opportunities", "name": "ISRO", "region": "All India",
            "url": "https://www.isro.gov.in/ViewAllOpportunities.html",
        }
        results = extract_notices(html, source, source["url"], "2026-12-29T00:00:00Z")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["title"], "Project Scientist-C and Junior Research Fellow")
        self.assertEqual(results[0]["notice_type"], "Recruitment notice")
        self.assertEqual(results[0]["notice_date"], "2026-12-15")
        self.assertEqual(results[0]["source_last_date"], "2027-01-15")

    def test_india_post_extracts_card_title_and_publication_date(self):
        html = """
        <div class="recruitment-card">
          <div>Title: Recruitment of 24 posts of Staff Car Driver in Tamilnadu Circle</div>
          <div>Published: 29-10-2026</div><div>Type/Size: 4.1 MB</div>
          <div class="action"><a href="/documents/staff-car.pdf">View</a></div>
        </div>
        """
        source = {
            "id": "indiapost-recruitments", "name": "India Post", "region": "India",
            "url": "https://www.indiapost.gov.in/vacancies/recruitments",
        }
        results = extract_notices(html, source, source["url"], "2026-12-29T00:00:00Z")
        self.assertEqual(len(results), 1)
        self.assertIn("Recruitment of 24 posts", results[0]["title"])
        self.assertEqual(results[0]["notice_type"], "Recruitment notice")
        self.assertEqual(results[0]["notice_date"], "2026-10-29")

    def test_mha_extracts_publish_and_last_dates(self):
        html = """
        <div class="vacancy-card">
          <div>Advertisement for filling up one post of Assistant Advisor (Information Technology) on deputation basis in NDMA.</div>
          <div>Publish Date 10.12.2026</div><div>Last Date 10.02.2027</div>
          <a href="/documents/assistant-advisor.pdf">Download 368 KB</a>
        </div>
        """
        source = {
            "id": "mha-vacancies", "name": "MHA", "region": "All India",
            "url": "https://www.mha.gov.in/vacancies?page=0",
        }
        results = extract_notices(html, source, source["url"], "2026-12-29T00:00:00Z")
        self.assertEqual(len(results), 1)
        self.assertIn("Assistant Advisor", results[0]["title"])
        self.assertEqual(results[0]["notice_type"], "Recruitment notice")
        self.assertEqual(results[0]["notice_date"], "2026-12-10")
        self.assertEqual(results[0]["source_last_date"], "2027-02-10")

    def test_same_official_organisation_subdomains_are_allowed(self):
        self.assertTrue(same_official_host("https://apps.isro.gov.in/careers/notice.pdf", "https://www.isro.gov.in/ViewAllOpportunities.html"))
        self.assertTrue(same_official_host("https://isro.gov.in/careers/notice.pdf", "https://www.isro.gov.in/ViewAllOpportunities.html"))
        self.assertFalse(same_official_host("https://fake-isro.gov.in/notice.pdf", "https://www.isro.gov.in/ViewAllOpportunities.html"))

    def test_india_post_navigation_links_are_not_recruitment_notices(self):
        html = """
        <nav><a href="/vacancies">Vacancies</a><a href="/documents/recruitmentrules">Recruitment Rules</a>
        <a href="/vacancies/online-gds">Online GDS Recruitment</a></nav>
        <div><a href="/documents/audit.pdf">Application Security Audit Report (PDF)</a></div>
        """
        source = {
            "id": "indiapost-recruitments", "name": "India Post", "region": "India",
            "url": "https://www.indiapost.gov.in/vacancies/recruitments",
        }
        self.assertEqual(extract_notices(html, source, source["url"], "2026-12-29T00:00:00Z"), [])


    def test_isro_parses_multiple_centre_tables_without_notice_links(self):
        html = """
        <table>
          <tr><th>Slno</th><th>Post</th><th>Advertisement Number</th><th>Opening Date</th><th>Last Date of Submission</th><th>More Details</th></tr>
          <tr><td>1</td><td>Recruitment to the post of Accounts Officer (Finance)</td><td>A.26012/1/2023-I (Vol.II)</td><td>October 26, 2026</td><td></td><td></td></tr>
          <tr><td>2</td><td>Recruitment to the posts of Technician B and Assistant</td><td>URSC:04:2026</td><td>Oct 24, 2026</td><td>Nov 13, 2026</td><td></td></tr>
        </table>
        """
        source = {
            "id": "isro-current-opportunities", "name": "ISRO — Current Opportunities",
            "region": "All India", "url": "https://www.isro.gov.in/CurrentOpportunities.html",
        }
        results = extract_notices(html, source, source["url"], "2026-12-29T00:00:00Z")
        self.assertEqual(len(results), 2)
        self.assertEqual(results[0]["notice_type"], "Recruitment notice")
        self.assertEqual(results[0]["source_opening_date"], "2026-10-26")
        self.assertEqual(results[1]["source_last_date"], "2026-11-13")

    def test_isro_finds_header_row_after_an_intro_row(self):
        html = """
        <table>
          <tr><td colspan="5">Centralised Recruitment (ICRB)</td></tr>
          <tr><th>Slno</th><th>Post</th><th>Advertisement Number</th><th>Opening Date</th><th>Last Date of Submission</th></tr>
          <tr><td>1</td><td>Recruitment to the post of Scientist/Engineer 'SC'</td><td>ISRO:ICRB:04:2026</td><td>Dec 15, 2026</td><td>Jan 15, 2027</td></tr>
        </table>
        """
        source = {
            "id": "isro-current-opportunities", "name": "ISRO — Current Opportunities",
            "region": "All India", "url": "https://www.isro.gov.in/CurrentOpportunities.html",
        }
        results = extract_notices(html, source, source["url"], "2026-12-29T00:00:00Z")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["source_last_date"], "2027-01-15")

    def test_india_post_card_without_anchor_still_creates_source_link(self):
        html = """
        <div class="recruitment-card">
          <div>Title: Recruitment of 24 posts of Staff Car Driver in Tamilnadu Circle English Version</div>
          <div>Published: 29-10-2026</div>
          <div>Type/Size: 4.1 MB</div>
        </div>
        """
        source = {
            "id": "indiapost-recruitments", "name": "India Post", "region": "India",
            "url": "https://www.indiapost.gov.in/vacancies/recruitments?hl=en-US",
        }
        results = extract_notices(html, source, source["url"], "2026-12-29T00:00:00Z")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["official_url"], source["url"])
        self.assertEqual(results[0]["source_published_date"], "2026-10-29")

    def test_drdo_parses_dated_vacancy_card(self):
        html = """
        <div class="vacancy-card">
          <h3>DRDE, Gwalior invites applications for paid internship scheme of DRDO</h3>
          <div>Advertisement No: DRDE/HRD/Paid Intern/2026/03</div>
          <div>Published Date: 18/10/2026</div>
          <div>Start Date: 18/10/2026</div>
          <div>End Date: 14/11/2026</div>
          <a href="/drdo/careers/internship.pdf">View More</a>
        </div>
        """
        source = {
            "id": "drdo-vacancies", "name": "DRDO — Vacancies", "region": "All India",
            "url": "https://drdo.gov.in/drdo/offerings/vacancies",
        }
        results = extract_notices(html, source, source["url"], "2026-12-29T00:00:00Z")
        self.assertEqual(len(results), 1)
        self.assertIn("paid internship", results[0]["title"])
        self.assertEqual(results[0]["notice_date"], "2026-10-18")
        self.assertEqual(results[0]["source_last_date"], "2026-11-14")

    def test_job_aggregator_links_are_discovery_only_not_official_notice_links(self):
        html = """
        <section>
          <h2>Latest Government Jobs</h2>
          <ul>
            <li><a href="/articles/rrb-group-d-recruitment-2027">RRB Group D Recruitment 2027 Notification, 35600 Posts</a><span>Today</span></li>
            <li><a href="/articles/tn-teacher-recruitment">Tamil Nadu Teacher Recruitment 2027 Notification</a><span>Yesterday</span></li>
            <li><a href="/articles/answer-key">SSC CGL Answer Key 2026 Released</a><span>Today</span></li>
          </ul>
        </section>
        """
        source = {
            "id": "agg-jagran-government-jobs",
            "name": "Jagran Josh — Government Jobs",
            "region": "All India",
            "url": "https://www.jagranjosh.com/government-jobs",
            "source_type": "aggregator",
        }
        results = extract_notices(html, source, source["url"], "2026-12-29T00:00:00Z")
        self.assertEqual(len(results), 3)
        recruitment = next(item for item in results if "RRB Group D" in item["title"])
        self.assertEqual(recruitment["source_type"], "aggregator")
        self.assertIsNone(recruitment["official_url"])
        self.assertEqual(
            recruitment["source_article_url"],
            "https://www.jagranjosh.com/articles/rrb-group-d-recruitment-2027",
        )
        self.assertEqual(recruitment["verification_status"], "unverified")
        answer = next(item for item in results if "Answer Key" in item["title"])
        self.assertEqual(answer["notice_type"], "Exam-stage update")

    def test_adda_style_table_card_is_collected_from_aggregator(self):
        html = """
        <table>
          <tr><th>Job Post Name</th><th>Vacancy</th><th>Qualification</th><th>Age Limit</th><th>Last Date</th></tr>
          <tr>
            <td><a href="/jobs/oicl-ao-recruitment">OICL AO Recruitment 2026</a></td>
            <td>596</td><td>Graduation</td><td>21 to 30 years</td><td>12/01/2027</td>
          </tr>
        </table>
        """
        source = {
            "id": "agg-adda-latest-government-jobs",
            "name": "Adda247 — Latest Government Jobs",
            "region": "All India",
            "url": "https://www.adda247.com/exams/government-jobs/",
            "source_type": "aggregator",
        }
        results = extract_notices(html, source, source["url"], "2026-12-29T00:00:00Z")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["title"], "OICL AO Recruitment 2026")
        self.assertEqual(results[0]["source_type"], "aggregator")
        self.assertEqual(results[0]["official_url"], None)
        self.assertEqual(results[0]["source_article_url"], "https://www.adda247.com/jobs/oicl-ao-recruitment")
        self.assertIn("Vacancy: 596", results[0]["source_context"])
        self.assertEqual(results[0]["source_last_date"], "2027-01-12")

    def test_aggregator_article_extracts_candidate_issuing_organisation_links_only(self):
        html = """
        <html>
          <head><meta property="article:published_time" content="2026-12-29T10:15:00+05:30"></head>
          <body>
            <a href="https://jkssb.nic.in/Notifications/15of2026.pdf">Official Notification PDF</a>
            <a href="https://jkssb.nic.in/">Official website</a>
            <a href="https://coimbatore.nic.in/">Website Link</a>
            <a href="https://www.jagranjosh.com/other-story">Related story</a>
            <a href="https://facebook.com/example">Share</a>
            <a href="http://jkssb.nic.in/old.pdf">HTTP link</a>
          </body>
        </html>
        """
        links, published = extract_article_candidates(
            html,
            "https://www.jagranjosh.com/articles/sample-recruitment",
        )
        self.assertEqual(len(links), 3)
        district_site = next(item for item in links if item["host"] == "coimbatore.nic.in")
        self.assertEqual(district_site["verification_status"], "unverified")
        pdf_link = next(item for item in links if item["url"].endswith(".pdf"))
        self.assertEqual(pdf_link["host"], "jkssb.nic.in")
        self.assertEqual(pdf_link["verification_status"], "unverified")
        self.assertEqual(published, "2026-12-29T10:15:00+05:30")

    def test_aggregator_article_can_find_known_public_sector_domains(self):
        html = """
        <html><body>
          <a href="https://ibpsonline.ibps.in/oiclao2026/">Apply Online</a>
          <a href="https://www.orientalinsurance.org.in/">Official website</a>
        </body></html>
        """
        links, _ = extract_article_candidates(
            html,
            "https://www.adda247.com/jobs/oicl-ao-recruitment/",
        )
        self.assertEqual(len(links), 2)
        self.assertTrue(all(item["verification_status"] == "unverified" for item in links))

    def test_rss_feed_items_become_unverified_aggregator_leads(self):
        xml = b"""<?xml version="1.0"?>
        <rss version="2.0"><channel>
          <item>
            <title>AIIMS Nagpur Bio Medical Engineer Recruitment 2026 - Apply Online</title>
            <link>https://www.freejobalert.com/articles/aiims-nagpur-engineer</link>
            <pubDate>Tue, 29 Dec 2026 10:30:00 +0530</pubDate>
          </item>
          <item>
            <title>SSC CGL Answer Key 2026 Released</title>
            <link>https://www.freejobalert.com/articles/ssc-cgl-answer-key</link>
            <pubDate>Tue, 29 Dec 2026 11:00:00 +0530</pubDate>
          </item>
          <item>
            <title>General Knowledge Daily Quiz</title>
            <link>https://www.freejobalert.com/articles/gk-quiz</link>
          </item>
        </channel></rss>"""
        source = {
            "id": "agg-freejobalert-home", "name": "FreeJobAlert RSS",
            "region": "All India", "url": "https://www.freejobalert.com/feed/",
            "source_type": "aggregator", "feed_format": "rss",
        }
        results = extract_rss_notices(xml, source, source["url"], "2026-12-29T00:00:00Z")
        self.assertEqual(len(results), 2)
        recruitment = next(item for item in results if "AIIMS Nagpur" in item["title"])
        self.assertEqual(recruitment["source_type"], "aggregator")
        self.assertIsNone(recruitment["official_url"])
        self.assertTrue(recruitment["source_article_url"].endswith("/aiims-nagpur-engineer"))
        self.assertEqual(recruitment["notice_date"], "2026-12-29")
        self.assertEqual(recruitment["verification_status"], "unverified")

    def test_atom_feed_entries_are_supported(self):
        xml = b"""<?xml version="1.0"?>
        <feed xmlns="http://www.w3.org/2005/Atom">
          <entry>
            <title>Madras High Court Recruitment 2026 Notification for 143 Posts</title>
            <link href="https://rojgarwithankit.com/madras-high-court-recruitment/"/>
            <updated>2026-12-29T09:00:00+05:30</updated>
          </entry>
        </feed>"""
        source = {
            "id": "agg-rojgarwithankit-sitemap", "name": "Rojgar With Ankit",
            "region": "All India", "url": "https://rojgarwithankit.com/feed/",
            "source_type": "aggregator", "feed_format": "rss",
        }
        results = extract_rss_notices(xml, source, source["url"], "2026-12-29T00:00:00Z")
        self.assertEqual(len(results), 1)
        self.assertIn("Madras High Court", results[0]["title"])
        self.assertEqual(results[0]["article_published_at"], "2026-12-29T09:00:00+05:30")

    def test_tamilanguide_telegram_extracts_vacancies_qualification_deadline_and_official_link(self):
        html = """
        <div class="tgme_widget_message">
          <div class="tgme_widget_message_text">
            ✅Coimbatore DHS Recruitment 2027
            <br/>✅காலி இடங்கள்: 99 Hospital Worker, Lab Technician Posts
            <br/>✅Apply Link:
            <a href="https://tamilanguide.in/coimbatore-dhs-recruitment-2027/">TamilanGuide Coimbatore DHS Recruitment</a>
            <br/>✅கல்வி தகுதி: 8th, ANM, DMLT, D.Pharm
            <br/>✅இறுதி நாள்: 27.12.2026
            <br/><a href="https://coimbatore.nic.in/">Website Link</a>
          </div>
          <div class="tgme_widget_message_date"><time datetime="2026-12-29T09:30:00+05:30"></time></div>
        </div>
        """
        source = {
            "id": "agg-tamilanguide-telegram",
            "name": "TamilanGuide — Public Telegram Jobs Alert",
            "region": "Tamil Nadu",
            "url": "https://t.me/s/ta453",
            "source_type": "aggregator",
        }
        results = extract_tamilanguide_telegram(
            html, source, source["url"], "2026-12-29T00:00:00Z"
        )
        self.assertEqual(len(results), 1)
        item = results[0]
        self.assertIn("coimbatore dhs recruitment", item["title"].lower())
        self.assertEqual(item["aggregator_vacancy_count"], "99")
        self.assertEqual(item["aggregator_qualification"], "8th, ANM, DMLT, D.Pharm")
        self.assertEqual(item["source_last_date"], "2026-12-27")
        self.assertIsNone(item["official_url"])
        self.assertEqual(item["source_type"], "aggregator")
        self.assertEqual(item["region"], "Tamil Nadu")
        self.assertEqual(item["notice_type"], "Recruitment notice")
        self.assertEqual(len(item["candidate_issuing_links"]), 1)
        self.assertEqual(item["candidate_issuing_links"][0]["host"], "coimbatore.nic.in")
        self.assertEqual(item["article_published_at"], "2026-12-29T09:30:00+05:30")


    def test_tamilanguide_telegram_candidate_links_stay_with_their_own_job_segment(self):
        html = """
        <div class="tgme_widget_message">
          <div class="tgme_widget_message_text">
            ✅Coimbatore DHS Recruitment 2027
            <br/>✅காலி இடங்கள்: 99
            <br/><a href="https://tamilanguide.in/coimbatore-dhs-recruitment-2027/">Coimbatore DHS Recruitment</a>
            <br/><a href="https://coimbatore.nic.in/">Official district website</a>
            <br/>---
            <br/>✅Virudhunagar DHS Recruitment 2027
            <br/>✅Vacancies: 15
            <br/><a href="https://tamilanguide.in/virudhunagar-dhs-recruitment-2027/">Virudhunagar DHS Recruitment</a>
            <br/><a href="https://virudhunagar.nic.in/">Official district website</a>
          </div>
        </div>
        """
        source = {
            "id": "agg-tamilanguide-telegram",
            "name": "TamilanGuide — Public Telegram Jobs Alert",
            "region": "Tamil Nadu",
            "url": "https://t.me/s/ta453",
            "source_type": "aggregator",
        }
        results = extract_tamilanguide_telegram(
            html, source, source["url"], "2026-12-29T00:00:00Z"
        )
        self.assertEqual(len(results), 2)
        coimbatore = next(x for x in results if "coimbatore" in x["source_article_url"])
        virudhunagar = next(x for x in results if "virudhunagar" in x["source_article_url"])
        self.assertEqual(
            [x["host"] for x in coimbatore["candidate_issuing_links"]],
            ["coimbatore.nic.in"],
        )
        self.assertEqual(
            [x["host"] for x in virudhunagar["candidate_issuing_links"]],
            ["virudhunagar.nic.in"],
        )


    def test_tamilanguide_tamil_nadu_table_extracts_district_job_fields(self):
        html = """
        <table>
          <tr><th>Exam</th><th>Post</th><th>Qualification</th><th>Last Date</th><th>Link</th></tr>
          <tr>
            <td>Coimbatore DCPU</td><td>1</td><td>12th</td><td>09.01.2027</td>
            <td><a href="/coimbatore-dcpu-recruitment-2027/">Link</a></td>
          </tr>
          <tr>
            <td>Tiruppur DHS</td><td>12</td><td>GNM / B.Sc Nursing, DMLT, B.Sc, BCA</td><td>30.12.2026</td>
            <td><a href="/tiruppur-dhs-recruitment-2027/">Link</a></td>
          </tr>
        </table>
        """
        source = {
            "id": "agg-tamilanguide-tn-jobs",
            "name": "TamilanGuide — Tamil Nadu Government Jobs",
            "region": "Tamil Nadu",
            "url": "https://tamilanguide.in/tn-gov-jobs-2019-2020/",
            "source_type": "aggregator",
        }
        results = extract_tamilanguide_tables(
            html, source, source["url"], "2026-12-29T00:00:00Z"
        )
        self.assertEqual(len(results), 2)
        coimbatore = next(item for item in results if "Coimbatore DCPU" in item["title"])
        self.assertEqual(coimbatore["title"], "Coimbatore DCPU — 1 vacancies")
        self.assertEqual(coimbatore["source_last_date"], "2027-01-09")
        self.assertEqual(coimbatore["aggregator_qualification"], "12th")
        self.assertIsNone(coimbatore["official_url"])
        self.assertEqual(coimbatore["source_type"], "aggregator")
        tiruppur = next(item for item in results if "Tiruppur DHS" in item["title"])
        self.assertEqual(tiruppur["aggregator_vacancy_count"], "12")
        self.assertEqual(tiruppur["source_last_date"], "2026-12-30")
        self.assertIn("GNM", tiruppur["source_context"])

    def test_tamilanguide_ignores_non_recruitment_and_result_tables(self):
        html = """
        <table>
          <tr><th>Exam</th><th>Post Name</th><th>Status</th><th>Link</th></tr>
          <tr><td>TNPSC Group 4</td><td>Various</td><td>Answer Key</td><td><a href="/answer-key/">Link</a></td></tr>
        </table>
        <table>
          <tr><th>Exam</th><th>Post</th><th>Qualification</th><th>Last Date</th><th>Link</th></tr>
          <tr><td>General Knowledge Quiz</td><td>1</td><td>Any</td><td>30.12.2026</td><td><a href="/quiz/">Link</a></td></tr>
        </table>
        """
        source = {
            "id": "agg-tamilanguide-latest", "name": "TamilanGuide",
            "region": "Tamil Nadu", "url": "https://tamilanguide.in/",
            "source_type": "aggregator",
        }
        results = extract_tamilanguide_tables(html, source, source["url"], "2026-12-29T00:00:00Z")
        self.assertEqual(results, [])

    def test_tamilanjobs_pagination_collects_first_three_extra_pages(self):
        html = """
        <a href="/jobs?page=2&sortBy=createdAt&sortOrder=desc">2</a>
        <a href="/jobs?page=3&sortBy=createdAt&sortOrder=desc">3</a>
        <a href="/jobs?page=4&sortBy=createdAt&sortOrder=desc">4</a>
        <a href="/jobs?page=5&sortBy=createdAt&sortOrder=desc">5</a>
        <a href="/jobs?page=6&sortBy=createdAt&sortOrder=desc">6</a>
        <a href="/news?page=2">News</a>
        <a href="https://example.com/jobs?page=2">External</a>
        """
        pages = extract_tamilanjobs_pagination(html, "https://www.tamilanjobs.com/jobs")
        self.assertEqual(len(pages), 3)
        self.assertIn("page=2", pages[0])
        self.assertIn("page=4", pages[-1])
        self.assertFalse(any("page=5" in page or "page=6" in page for page in pages))


    def test_tamilanguide_tamil_job_posts_are_classified_as_recruitment(self):
        self.assertEqual(
            classify_notice(
                "விருதுநகர் மாவட்ட சுகாதாரத்துறையில் வேலை;",
                "agg-tamilanguide-telegram",
                "காலி இடங்கள்: 29 | கல்வி தகுதி: 8th, 12th | இறுதி நாள்: 05.01.2027",
            ),
            "Recruitment notice",
        )
        self.assertEqual(
            classify_notice("Today Govt Jobs 2026", "agg-tamilanguide-telegram"),
            "Recruitment notice",
        )

    def test_aggregator_region_comes_from_notice_not_feed_default(self):
        self.assertEqual(
            infer_region("விருதுநகர் மாவட்ட சுகாதாரத்துறையில் வேலை;", "", "aggregator", "Tamil Nadu"),
            "Tamil Nadu",
        )
        self.assertEqual(
            infer_region("CRPF Recruitment 2027", "", "aggregator", "Tamil Nadu"),
            "All India",
        )
        self.assertEqual(
            infer_region("WBPRB Police Recruitment 2027", "", "aggregator", "Tamil Nadu"),
            "Other state",
        )
        self.assertEqual(
            infer_region("Recruitment Notification 2027", "", "aggregator", "Tamil Nadu"),
            "Not specified",
        )

    def test_optional_enrichment_fields_merge_without_keyerror_and_clear_stale_note(self):
        old = {
            "title": "SarkariJobs Recruitment 2027",
            "detail_fetch_status": "warning",
            "detail_fetch_note": "Previous timeout",
            "candidate_issuing_links": [{"url": "https://example.gov.in/notice"}],
        }
        new = {
            "title": "SarkariJobs Recruitment 2027",
            "detail_fetch_status": "checked",
            "candidate_issuing_links": [{"url": "https://example.gov.in/notice"}],
        }
        self.assertTrue(merge_notice_item(old, new))
        self.assertEqual(old["detail_fetch_status"], "checked")
        self.assertNotIn("detail_fetch_note", old)

        # When a limited scrape omits a field, preserve the previous known value.
        old["candidate_issuing_links"] = [{"url": "https://example.gov.in/notice"}]
        new = {"detail_fetch_status": "not_allowed"}
        self.assertTrue(merge_notice_item(old, new))
        self.assertEqual(len(old["candidate_issuing_links"]), 1)

    def test_official_india_region_is_normalised_for_filters(self):
        self.assertEqual(
            infer_region("India Post recruitment", "", "official", "India"),
            "All India",
        )

    def test_tamil_correction_notices_and_tnrd_region_are_recognised(self):
        self.assertEqual(
            classify_notice(
                "TNRD Panchayat Secretary 2026",
                "agg-tamilanguide-telegram",
                "விண்ணப்பத்தைத் திருத்துவதற்கான காலம்",
            ),
            "Correction / addendum",
        )
        self.assertEqual(
            infer_region(
                "TNRD Panchayat Secretary 2026",
                "",
                "aggregator",
                "Tamil Nadu",
                "https://tamilanguide.in/tnrd-panchayat-secretary-2026/",
            ),
            "Tamil Nadu",
        )

    def test_stale_aggregator_notices_are_archived_not_deleted(self):
        as_of = date(2026, 12, 29)
        self.assertEqual(
            discovery_archive_state(
                {"source_type": "aggregator", "title": "UPSC NDA 1 Recruitment Online Form 2020"},
                as_of,
            )[0],
            "archive",
        )
        self.assertEqual(
            discovery_archive_state(
                {"source_type": "aggregator", "title": "Virudhunagar DHS Recruitment 2027", "source_last_date": "2026-12-28"},
                as_of,
            )[0],
            "archive",
        )
        self.assertEqual(
            discovery_archive_state(
                {"source_type": "aggregator", "title": "Virudhunagar DHS Recruitment 2027", "source_last_date": "2027-01-05"},
                as_of,
            )[0],
            "recent",
        )


    def test_tamil_and_english_versions_of_same_recruitment_are_combined(self):
        notices = [
            {
                "id": "tg-tamil",
                "title": "விருதுநகர் மாவட்ட சுகாதாரத்துறையில் வேலை;",
                "notice_type": "Recruitment notice",
                "source_type": "aggregator",
                "source_id": "agg-tamilanguide-telegram",
                "source_name": "TamilanGuide Telegram",
                "region": "Tamil Nadu",
                "source_article_url": "https://tamilanguide.in/virudhunagar-dhs-recruitment-2026/",
                "source_last_date": "2027-01-05",
                "aggregator_vacancy_count": "29",
                "aggregator_qualification": "8th, 12th + Health Inspector, BDS",
                "candidate_issuing_links": [{"url": "https://virudhunagar.nic.in/notice.pdf", "host": "virudhunagar.nic.in"}],
                "article_published_at": "2026-12-27T14:45:53+00:00",
            },
            {
                "id": "tg-english",
                "title": "Virudhunagar DHS Recruitment 2027",
                "notice_type": "Recruitment notice",
                "source_type": "aggregator",
                "source_id": "agg-tamilanguide-telegram",
                "source_name": "TamilanGuide Telegram",
                "region": "Tamil Nadu",
                "source_article_url": "https://tamilanguide.in/virudhunagar-dhs-recruitment-2027/",
                "source_last_date": "2027-01-05",
                "aggregator_vacancy_count": "15",
                "aggregator_qualification": "8th Std, Diploma in Nursing Therapy",
                "candidate_issuing_links": [{"url": "https://virudhunagar.nic.in/health/recruitment.pdf", "host": "virudhunagar.nic.in"}],
                "article_published_at": "2026-12-28T16:03:34+00:00",
            },
        ]
        result = deduplicate_discovery_notices(notices)
        self.assertEqual(len(result), 1)
        combined = result[0]
        self.assertEqual(combined["listing_count"], 2)
        self.assertEqual(set(combined["reported_vacancy_counts"]), {"29", "15"})
        self.assertEqual(len(combined["duplicate_listings"]), 1)
        self.assertEqual(
            {x["url"] for x in combined["candidate_issuing_links"]},
            {
                "https://virudhunagar.nic.in/notice.pdf",
                "https://virudhunagar.nic.in/health/recruitment.pdf",
            },
        )
        self.assertEqual(
            len(combined["duplicate_listings"][0]["candidate_issuing_links"]),
            1,
        )

    def test_previous_combined_listings_are_restored_before_rescanning(self):
        stored = {
            "id": "group-4",
            "title": "TNPSC Group 4 Recruitment",
            "notice_type": "Recruitment notice",
            "source_type": "aggregator",
            "source_id": "agg-tamilanjobs-government-jobs",
            "source_name": "TamilanJobs — Government Jobs",
            "region": "Tamil Nadu",
            "source_article_url": "https://tamilanjobs.com/tamil-nadu-public-service-commission-group-4-exam-2025/",
            "listing_count": 2,
            "duplicate_listings": [
                {
                    "source_id": "agg-tamilanjobs-latest",
                    "source_name": "TamilanJobs — Latest Updates",
                    "title": "TNPSC Group 2 Recruitment",
                    "source_article_url": "https://tamilanjobs.com/tamil-nadu-public-service-commission-group-2-2a-exam-2026/",
                    "vacancy_count": "800",
                    "qualification": "Any Degree",
                    "last_date": "2027-01-10",
                    "candidate_issuing_links": [{"url": "https://tnpsc.gov.in/group2.pdf", "host": "tnpsc.gov.in"}],
                }
            ],
        }
        restored = expand_duplicate_listings(stored)
        self.assertEqual(len(restored), 2)
        self.assertEqual(restored[1]["title"], "TNPSC Group 2 Recruitment")
        self.assertEqual(restored[1]["candidate_issuing_links"][0]["url"], "https://tnpsc.gov.in/group2.pdf")
        self.assertNotIn("duplicate_listings", restored[1])
        self.assertEqual(len(deduplicate_discovery_notices(restored)), 2)

    def test_deduplication_preserves_exam_group_numbers(self):
        base = {
            "notice_type": "Recruitment notice",
            "source_type": "aggregator",
            "region": "Tamil Nadu",
            "source_name": "TamilanJobs",
        }
        records = [
            {
                **base,
                "id": "group-4",
                "title": "TNPSC Group 4 Recruitment",
                "source_article_url": "https://tamilanjobs.com/tamil-nadu-public-service-commission-group-4-exam-2025/",
            },
            {
                **base,
                "id": "group-2",
                "title": "TNPSC Group 2 Recruitment",
                "source_article_url": "https://tamilanjobs.com/tamil-nadu-public-service-commission-group-2-2a-exam-2026/",
            },
        ]
        self.assertEqual(len(deduplicate_discovery_notices(records)), 2)

    def test_tamil_and_english_exam_updates_are_also_deduplicated(self):
        notices = [
            {
                "id": "result-ta",
                "title": "TNPSC Group 4 Result",
                "notice_type": "Result / selection update",
                "source_type": "aggregator",
                "region": "Tamil Nadu",
                "source_article_url": "https://tamilanguide.in/tnpsc-group-4-result-2026/",
                "source_name": "TamilanGuide",
            },
            {
                "id": "result-en",
                "title": "TNPSC Group 4 Results 2027",
                "notice_type": "Result / selection update",
                "source_type": "aggregator",
                "region": "Tamil Nadu",
                "source_article_url": "https://tamilanguide.in/tnpsc-group-4-result-2027/",
                "source_name": "TamilanGuide",
            },
        ]
        combined = deduplicate_discovery_notices(notices)
        self.assertEqual(len(combined), 1)
        self.assertEqual(combined[0]["listing_count"], 2)

    def test_deduplication_does_not_merge_different_roles_or_deadlines(self):
        base = {
            "notice_type": "Recruitment notice",
            "source_type": "aggregator",
            "source_id": "agg-tamilanguide-telegram",
            "source_name": "TamilanGuide Telegram",
            "region": "Tamil Nadu",
            "source_last_date": "2027-01-05",
        }
        notices = [
            {
                **base, "id": "health-inspector",
                "title": "DHS Virudhunagar Health Inspector Recruitment 2027",
                "source_article_url": "https://tamilanguide.in/dhs-virudhunagar-health-inspector-recruitment-2027/",
            },
            {
                **base, "id": "hospital-assistant",
                "title": "DHS Virudhunagar Hospital Assistant Recruitment 2027",
                "source_article_url": "https://tamilanguide.in/dhs-virudhunagar-hospital-assistant-recruitment-2027/",
            },
            {
                **base, "id": "health-inspector-different-deadline",
                "title": "DHS Virudhunagar Health Inspector Recruitment 2027",
                "source_article_url": "https://another.example/virudhunagar-dhs-health-inspector-recruitment-2027/",
                "source_last_date": "2027-01-12",
            },
        ]
        self.assertEqual(len(deduplicate_discovery_notices(notices)), 3)

    def test_tamil_tnrd_correction_notice_is_not_classified_as_recruitment(self):
        self.assertEqual(
            classify_notice(
                "Tnrd Panchayat Secretary 2026",
                "agg-tamilanguide-telegram",
                "விண்ணப்பத்தைத் திருத்துவதற்கான காலம்",
            ),
            "Correction / addendum",
        )





    def test_official_landing_page_crawler_selects_only_same_host_relevant_notice_links(self):
        html = """
        <html><body>
          <table>
            <tr>
              <td>TNPSC Group 4 Combined Civil Services Examination</td>
              <td><a href="/documents/tnpsc-group-4-notification.pdf">Download Notification PDF</a></td>
            </tr>
            <tr>
              <td>TNPSC Group 2 Combined Civil Services Examination</td>
              <td><a href="/documents/tnpsc-group-2-notification.pdf">Download Notification PDF</a></td>
            </tr>
            <tr>
              <td>General recruitment page</td>
              <td><a href="https://unrelated.example/tnpsc-group-4-notification.pdf">External PDF</a></td>
            </tr>
          </table>
        </body></html>
        """
        item = {
            "title": "TNPSC Group 4 Recruitment 2026",
            "source_article_url": "https://tamilanjobs.com/tamil-nadu-public-service-commission-group-4-exam-2025",
        }
        links = relevant_official_links_from_html(
            html, "https://tnpsc.gov.in/careers/", item
        )
        urls = [x["url"] for x in links]
        self.assertIn("https://tnpsc.gov.in/documents/tnpsc-group-4-notification.pdf", urls)
        self.assertIn("https://tnpsc.gov.in/documents/tnpsc-group-2-notification.pdf", urls)
        self.assertFalse(any("unrelated.example" in x for x in urls))
        self.assertTrue(all(x["host"] == "tnpsc.gov.in" for x in links))

    def test_official_landing_page_crawler_skips_unrelated_same_host_links(self):
        html = """
        <html><body>
          <a href="/tenders/electrical-maintenance.pdf">Electrical Tender</a>
          <a href="/results/group4-result.pdf">Group 4 Result</a>
          <a href="/privacy-policy">Privacy Policy</a>
        </body></html>
        """
        item = {
            "title": "TNPSC Group 4 Recruitment 2026",
            "source_article_url": "https://tamilanjobs.com/tamil-nadu-public-service-commission-group-4-exam-2025",
        }
        links = relevant_official_links_from_html(
            html, "https://tnpsc.gov.in/", item
        )
        self.assertEqual(links, [])


    def test_verifier_uses_direct_official_notice_urls_without_aggregator_handoff(self):
        official = {
            "source_type": "official",
            "official_url": "https://tnpsc.gov.in/Document/english/group4.pdf",
        }
        aggregator = {
            "source_type": "aggregator",
            "official_url": None,
            "candidate_issuing_links": [],
        }
        self.assertEqual(
            verification_candidates(official)[0]["url"],
            "https://tnpsc.gov.in/Document/english/group4.pdf",
        )
        self.assertEqual(verification_candidates(aggregator), [])

    def test_verifier_extracts_both_official_application_dates(self):
        start, end = extract_application_dates(
            "Opening Date: 29 December 2026\n"
            "Last Date for Submission of Applications: 12 January 2027"
        )
        self.assertEqual(start, "2026-12-29")
        self.assertEqual(end, "2027-01-12")

    def test_verifier_requires_identity_and_does_not_confuse_group_numbers(self):
        item = {
            "title": "TNPSC Group 4 Recruitment 2026",
            "source_article_url": "https://tamilanjobs.com/tamil-nadu-public-service-commission-group-4-exam-2025",
        }
        valid, matches, reason = match_identity(
            item,
            "Tamil Nadu Public Service Commission Group 4 Services Recruitment Notification",
        )
        self.assertTrue(valid, reason)
        roman_valid, _, roman_reason = match_identity(
            item,
            "Tamil Nadu Public Service Commission Combined Civil Services Examination - IV Notification",
        )
        self.assertTrue(roman_valid, roman_reason)
        invalid, _, reason = match_identity(
            item,
            "Tamil Nadu Public Service Commission Group 2 Services Recruitment Notification",
        )
        self.assertFalse(invalid)
        self.assertIn("Group 4", reason)

    def test_verifier_promotes_only_when_qualification_and_dates_are_official(self):
        item = {
            "id": "test-lead",
            "title": "TNPSC Group 4 Recruitment 2026",
            "source_article_url": "https://tamilanjobs.com/tamil-nadu-public-service-commission-group-4-exam-2025",
            "region": "Tamil Nadu",
            "aggregator_qualification": None,
        }
        text = (
            "Tamil Nadu Public Service Commission\n"
            "Group 4 Services Recruitment Notification\n"
            "Opening Date: 29 December 2026\n"
            "Last Date for Submission of Applications: 12 January 2027\n"
            "Educational Qualification:\n"
            "Any Degree from a recognised university.\n"
            "Recruitment Notification No. 01/2026"
        )
        vacancy, reason = validate_document(
            item, text, "https://tnpsc.gov.in/notification/group4.pdf"
        )
        self.assertIsNotNone(vacancy, reason)
        self.assertEqual(vacancy["verificationStatus"], "verified")
        self.assertEqual(vacancy["applicationStart"], "2026-12-29")
        self.assertEqual(vacancy["applicationEnd"], "2027-01-12")
        self.assertEqual(vacancy["qualification"], "Any Degree from a recognised university.")

    def test_verifier_does_not_promote_without_official_qualification(self):
        item = {
            "id": "test-lead",
            "title": "TNPSC Group 4 Recruitment 2026",
            "source_article_url": "https://tamilanjobs.com/tamil-nadu-public-service-commission-group-4-exam-2025",
            "region": "Tamil Nadu",
        }
        text = (
            "Tamil Nadu Public Service Commission Group 4 Recruitment Notification\n"
            "Opening Date: 29 December 2026\n"
            "Last Date: 12 January 2027"
        )
        vacancy, reason = validate_document(
            item, text, "https://tnpsc.gov.in/notification/group4.pdf"
        )
        self.assertIsNone(vacancy)
        self.assertIn("Qualification", reason)


    def test_parses_date_from_ibps_notice_title(self):
        self.assertEqual(notice_date_from_title("24 Dec 26 Corrigendum"), "2026-12-24")
        self.assertIsNone(notice_date_from_title("Corrigendum without a date"))


if __name__ == "__main__":
    unittest.main()
