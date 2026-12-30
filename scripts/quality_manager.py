#!/usr/bin/env python3
"""Field-level publication quality controls for Dheena's Compass.

This module deliberately separates discovery from publication. A recruitment
lead is publishable only when each displayed field has traceable evidence and
the values are internally consistent. Uncertain records belong in review.
"""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
VERIFIED_FILE = ROOT / "data" / "verified-vacancies.json"

DISTRICTS = {
    "ariyalur": "Ariyalur", "chengalpattu": "Chengalpattu", "chennai": "Chennai",
    "coimbatore": "Coimbatore", "cuddalore": "Cuddalore", "dharmapuri": "Dharmapuri",
    "dindigul": "Dindigul", "erode": "Erode", "kallakurichi": "Kallakurichi",
    "kancheepuram": "Kancheepuram", "kanchipuram": "Kancheepuram",
    "kanniyakumari": "Kanniyakumari", "kanyakumari": "Kanniyakumari",
    "karur": "Karur", "krishnagiri": "Krishnagiri", "madurai": "Madurai",
    "mayiladuthurai": "Mayiladuthurai", "nagapattinam": "Nagapattinam",
    "namakkal": "Namakkal", "nilgiris": "Nilgiris", "the nilgiris": "Nilgiris",
    "perambalur": "Perambalur", "pudukkottai": "Pudukkottai",
    "ramanathapuram": "Ramanathapuram", "ranipet": "Ranipet", "salem": "Salem",
    "sivaganga": "Sivaganga", "tenkasi": "Tenkasi", "thanjavur": "Thanjavur",
    "theni": "Theni", "thoothukudi": "Thoothukudi", "tuticorin": "Thoothukudi",
    "tiruchirappalli": "Tiruchirappalli", "trichy": "Tiruchirappalli",
    "tirunelveli": "Tirunelveli", "tiruppur": "Tiruppur", "tirupathur": "Tirupathur",
    "tiruvallur": "Tiruvallur", "tiruvannamalai": "Tiruvannamalai",
    "tiruvarur": "Tiruvarur", "vellore": "Vellore", "viluppuram": "Villupuram",
    "villupuram": "Villupuram", "virudhunagar": "Virudhunagar",
}

BAD_QUALIFICATION_RE = re.compile(
    r"(self[- ]attested copies|copies of (?:all )?(?:educational|qualification)|"
    r"mark sheets of all examinations|marksheets? of all examinations|"
    r"birth[, ]+mark sheets|community certificate\s*\(if|accompanied by|"
    r"filled[- ]in applications?|total marks obtained in the qualifying examination|"
    r"state your educational qualifications|documents on educational qualifications|"
    r"educational qualifications,\s*research|any other courses completed|"
    r"enclose the copy|attach the copy|attach a copy|upload.*certificates|"
    r"please fill|to be filled by|name of the candidate|signature of the candidate)",
    re.I,
)
QUALIFICATION_SIGNAL_RE = re.compile(
    r"(\bdegree\b|\bdiploma\b|\biti\b|\bsslc\b|\bhsc\b|\b8th\b|\b10th\b|\b12th\b|"
    r"\bgraduate\b|\bpost[- ]?graduate\b|\bbachelor\b|\bmaster\b|\bm\.?\s?sc\b|"
    r"\bb\.?\s?sc\b|\bb\.?\s?e\b|\bmba\b|\bmbbs\b|\bbds\b|\bnursing\b|"
    r"\bengineering\b|\bsocial work\b|\bsociology\b|\bpsychology\b|\bbotany\b|"
    r"\bzoology\b|\bforestry\b|\bwildlife\b|\becology\b|\bscience\b|\bcommerce\b|"
    r"\blaw\b|\bpharmacy\b|\bfisheries\b|\baccountancy\b|\bcomputer applications?\b|"
    r"\bcomputer science\b|\bpassed\b|\bclass\s*(?:VIII|X|12|10|8)\b|"
    r"\brecognised university\b|\brecognized university\b|பட்டம்|படிப்பு|தேர்ச்சி|கல்வித்தகுதி)",
    re.I,
)
BAD_ORGANISATION_RE = re.compile(
    r"(birth|mark sheets|community certificate|self[- ]attested|accompanied by|"
    r"total marks obtained|educational qualifications|date of birth|"
    r"filled[- ]in application|supporting documents|application form|"
    r"guidelines? issued by|issued by the department|as per the guidelines)",
    re.I,
)
FORM_FIELD_RE = re.compile(
    r"\b(name of applicant|candidate.?s name|date of birth|permanent address|"
    r"present address|father.?s name|mother.?s name|signature of applicant|"
    r"affix (?:a )?recent|passport size photograph|declaration by applicant)\b",
    re.I,
)

def clean(value: object) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()

def is_complete_qualification(value: object) -> bool:
    """Reject OCR/extraction fragments that end mid-qualification."""
    text = clean(value)
    if not text or text.count("(") != text.count(")") or text.count("[") != text.count("]"):
        return False
    if re.search(
        r"(?:\\b(?:and|or|of|with|in|to|for|the|at|from|by|as|under|possess|"
        r"possessing|including|minimum|at least)\\s*|[,;:/—–-])$",
        text,
        re.I,
    ):
        return False
    return True


def parse_iso_date(value: object) -> bool:
    raw = clean(value)
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        return False
    try:
        date.fromisoformat(raw)
        return True
    except ValueError:
        return False

def parse_count_token(value: str) -> str | None:
    try:
        count = int(value.replace(",", ""))
    except (TypeError, ValueError):
        return None
    return str(count) if 0 < count <= 1000000 else None

def extract_vacancy_count(*values: object) -> str | None:
    """Read a total only when wording makes the number unambiguous.

    Explicit total labels take precedence. If a document lists multiple
    individual post counts without a stated total, return None instead of
    treating the first row as the overall vacancy count.
    """
    total_patterns = (
        r"\b(?:total\s+)?(?:number|no\.?)\s+of\s+(?:vacancies|posts?|positions?)\s*[:=\-]?\s*([\d,]+)\b",
        r"\btotal\s+(?:vacanc(?:y|ies)|posts?|positions?)\s*[:=\-]?\s*([\d,]+)\b",
    )
    individual_patterns = (
        r"\b([\d,]+)\s+(?:vacanc(?:y|ies)|posts?|positions?|openings?)\b",
        r"\b(?:vacanc(?:y|ies)|posts?|positions?)\s*[:=\-]\s*([\d,]+)\b",
        r"\b(?:recruitment|notification)\s+for\s+([\d,]+)\s+(?:vacanc(?:y|ies)|posts?|positions?)\b",
    )
    for value in values:
        text = clean(value)
        for pattern in total_patterns:
            match = re.search(pattern, text, re.I)
            if match:
                return parse_count_token(match.group(1))
    for value in values:
        text = clean(value)
        found: set[str] = set()
        for pattern in individual_patterns:
            for match in re.finditer(pattern, text, re.I):
                count = parse_count_token(match.group(1))
                if count:
                    found.add(count)
        if len(found) == 1:
            return next(iter(found))
        if len(found) > 1:
            return None
    return None

def infer_tn_district(item: dict, document_text: str = "") -> str | None:
    """Use a district-source slug first, then explicit named district evidence."""
    source_id = clean(item.get("source_id") or item.get("sourceDiscoveryId")).lower()
    prefix = "tn-district-"
    if source_id.startswith(prefix):
        slug = source_id[len(prefix):].replace("_", "-")
        compact = slug.replace("-", "")
        for key, name in DISTRICTS.items():
            if key.replace(" ", "").replace("-", "") == compact:
                return name
    # For non-district sources, infer only from the listing identity/context.
    # A statewide PDF may mention many districts as exam centres or posting options.
    corpus = " ".join((
        clean(item.get("title")), clean(item.get("source_context")),
        clean(item.get("source_name")),
    )).lower()
    # Longest names first avoids matching a shorter alias inside another name.
    for key, name in sorted(DISTRICTS.items(), key=lambda pair: len(pair[0]), reverse=True):
        if re.search(r"(?<![a-z])" + re.escape(key) + r"(?![a-z])", corpus):
            return name
    return None

def has_location_evidence(region: str, district: str | None, document_text: str) -> bool:
    text = clean(document_text).lower()
    if district:
        aliases = {
            "Kancheepuram": ("kancheepuram", "kanchipuram"),
            "Kanniyakumari": ("kanniyakumari", "kanyakumari"),
            "Thoothukudi": ("thoothukudi", "tuticorin"),
            "Tiruchirappalli": ("tiruchirappalli", "trichy"),
            "Villupuram": ("villupuram", "viluppuram"),
            "Nilgiris": ("nilgiris", "the nilgiris"),
        }
        names = aliases.get(district, (district.lower(),))
        return any(re.search(r"(?<![a-z])" + re.escape(name) + r"(?![a-z])", text) for name in names)
    if region == "Tamil Nadu":
        return bool(re.search(r"\btamil\s*nadu\b|தமிழ்நாடு|தமிழக", text, re.I))
    if region == "All India":
        return bool(re.search(r"\ball india\b|\bpan india\b|\bacross india\b|\bcentral government\b", text, re.I))
    return False

def is_application_form_document(url: str = "", label: str = "",
                                 page_title: str = "", text: str = "") -> bool:
    """Detect stand-alone forms; do not reject a notice merely because an
    application form is appended later in the same multi-page PDF.
    """
    url_label = (clean(url) + " " + clean(label) + " " + clean(page_title)).lower()
    if re.search(r"(?:^|[/_\-\s])(application[-_\s]?form|appilication|application)(?:[/_.\-\s]|$)", url_label):
        if not re.search(r"notification|recruitment|advertisement", url_label):
            return True
    first_page_text = clean(text)[:3500]
    form_signals = len(FORM_FIELD_RE.findall(first_page_text))
    opening = first_page_text[:900].lower()
    form_heading = bool(re.search(r"\b(application form|format of application|bio[- ]data of applicant)\b", opening))
    notice_heading = bool(re.search(r"\b(recruitment notification|advertisement|notification no\.?|applications are invited)\b", opening))
    return form_heading and form_signals >= 2 and not notice_heading

def _evidence(source_type: str, source_url: str, section: str,
              excerpt: str = "", status: str = "confirmed",
              value: object = None) -> dict:
    return {
        "status": status,
        "sourceType": source_type,
        "sourceUrl": source_url or None,
        "section": section,
        "value": value,
        "excerpt": clean(excerpt)[:240] or None,
    }

def find_count_excerpt(text: str, count: str | None) -> str:
    if not count:
        return ""
    flat = clean(text)
    patterns = (
        r"\b(?:total\s+)?(?:number|no\.?)\s+of\s+(?:vacancies|posts?|positions?)\s*[:=\-]?\s*" + re.escape(count) + r"\b",
        r"\b" + re.escape(count) + r"\s+(?:vacanc(?:y|ies)|posts?|positions?|openings?)\b",
    )
    for pattern in patterns:
        match = re.search(pattern, flat, re.I)
        if match:
            return flat[max(0, match.start() - 90):min(len(flat), match.end() + 90)][:240]
    return ""

def find_title_excerpt(document_text: str, title: str) -> str:
    flat = clean(document_text)
    tokens = [
        token for token in re.findall(r"[a-z0-9]{3,}", title.lower())
        if token not in {"recruitment", "notification", "vacancy", "vacancies", "posts", "post", "apply", "online"}
    ]
    positions = [flat.lower().find(token) for token in tokens if flat.lower().find(token) >= 0]
    if not positions:
        return flat[:240]
    first = min(positions)
    return flat[max(0, first - 80):min(len(flat), first + 240)][:240]

def build_field_evidence(*, item: dict, document_text: str, document_url: str,
                         title: str, organisation: str, location: str,
                         qualification: str, vacancy_count: str | None,
                         application_end: str, date_source: str,
                         district: str | None) -> dict:
    listing_url = clean(item.get("source_page") or item.get("discoverySourceUrl"))
    context = clean(item.get("source_context"))
    official_listing = item.get("source_type") == "official"
    listing_source = "official_district_listing" if official_listing else "official_notification"
    title_url = listing_url if official_listing and listing_url else document_url
    title_excerpt = title if official_listing else find_title_excerpt(document_text, title)

    document_count = extract_vacancy_count(document_text)
    title_count = extract_vacancy_count(title) if official_listing else None
    context_count = extract_vacancy_count(context) if official_listing else None
    listing_count = extract_vacancy_count(" ".join((title, context))) if official_listing else None
    count_from_document = bool(document_count and document_count == vacancy_count)
    count_source = document_url if count_from_document or not official_listing else (listing_url or document_url)
    count_section = "Vacancy details" if count_from_document else "Official recruitment listing/title"
    listing_excerpt = (
        context if context_count == vacancy_count else
        title if title_count == vacancy_count else
        context if listing_count == vacancy_count else ""
    )
    count_excerpt = (
        find_count_excerpt(document_text, document_count) if count_from_document else ""
    ) or (listing_excerpt if official_listing else "")
    if vacancy_count is None:
        count_evidence = _evidence(
            "official_notification_checked", document_url, "Vacancy details",
            "No explicit total count found in the official notification.",
            "not_stated", value=None,
        )
    else:
        count_evidence = _evidence(
            "official_notification" if count_from_document else listing_source,
            count_source, count_section, count_excerpt, value=vacancy_count,
        )

    location_source = listing_source if official_listing and district else "official_notification"
    location_url = (listing_url or document_url) if official_listing and district else document_url
    return {
        "title": _evidence(
            listing_source, title_url,
            "Official recruitment listing/title" if official_listing else "Notification heading / post identity",
            title_excerpt, value=title,
        ),
        "organisation": _evidence(
            "official_notification", document_url, "Issuing authority",
            organisation, value=organisation,
        ),
        "location": _evidence(
            location_source, location_url,
            "District recruitment listing" if official_listing and district else "Recruitment scope",
            location, value=location,
        ),
        "vacancyCount": count_evidence,
        "qualification": _evidence(
            "official_notification", document_url,
            "Eligibility / educational qualification", qualification,
            value=qualification,
        ),
        "applicationEnd": _evidence(
            "official_district_listing" if "district_listing" in date_source else ("official_notification_and_listing" if "listing" in date_source else "official_notification"),
            (listing_url or document_url) if "listing" in date_source else document_url,
            "Application closing date", application_end, value=application_end,
        ),
        "officialNotificationUrl": _evidence(
            "official_notification", document_url, "Recruitment notification document",
            document_url, value=document_url,
        ),
    }

def backfill_manual_review_evidence(record: dict) -> dict:
    """Represent previously recorded human review without claiming OCR excerpts.

    The evidence is explicitly labelled manual_review and points to the
    notification URL already recorded by the reviewer.
    """
    if not clean(record.get("verificationMethod")).lower().startswith("manual"):
        return record
    if isinstance(record.get("fieldEvidence"), dict):
        return record
    url = clean(record.get("officialNotificationUrl"))
    fields = {
        "title": record.get("title"),
        "organisation": record.get("organisation"),
        "location": record.get("location"),
        "qualification": record.get("qualification"),
        "applicationEnd": record.get("applicationEnd"),
        "officialNotificationUrl": record.get("officialNotificationUrl"),
    }
    evidence = {}
    for field, value in fields.items():
        evidence[field] = _evidence(
            "manual_review", url,
            "Manually reviewed against the official notification",
            "Human-reviewed record value: " + clean(value),
            status="manual_review", value=value,
        )
    count = parse_count_token(clean(record.get("vacancyCount")))
    evidence["vacancyCount"] = (
        _evidence(
            "manual_review", url,
            "Manually reviewed vacancy count",
            "Total number of posts: " + count,
            status="manual_review", value=count,
        ) if count else _evidence(
            "official_notification_checked", url,
            "Vacancy details",
            "No stated total recorded during manual review.",
            "not_stated", value=None,
        )
    )
    record["fieldEvidence"] = evidence
    record["qualityStatus"] = "manual-approved"
    return record

def validate_record(record: dict, *, require_evidence: bool = True) -> tuple[bool, list[str]]:
    """Return a publication decision and all reasons, not just the first error."""
    issues: list[str] = []
    title = clean(record.get("title"))
    organisation = clean(record.get("organisation"))
    location = clean(record.get("location"))
    qualification = clean(record.get("qualification"))
    end_date = record.get("applicationEnd")
    notification_url = clean(record.get("officialNotificationUrl"))
    evidence = record.get("fieldEvidence") if isinstance(record.get("fieldEvidence"), dict) else {}

    if len(title) < 10 or re.search(r"\b(application form|state your educational qualifications)\b", title, re.I):
        issues.append("title_missing_or_not_a_recruitment_title")
    if len(organisation) < 5 or len(organisation) > 180 or BAD_ORGANISATION_RE.search(organisation):
        issues.append("organisation_missing_or_corrupted")
    if not location or (location.lower() in {"india", "not specified", "tamil nadu"} and clean(record.get("sourceDiscoveryId")).startswith("tn-district-")):
        issues.append("location_not_specific_for_district_recruitment")
    if len(qualification) < 15 or len(qualification) > 900 or BAD_QUALIFICATION_RE.search(qualification) or not QUALIFICATION_SIGNAL_RE.search(qualification) or not is_complete_qualification(qualification):
        issues.append("qualification_missing_or_not_eligibility_text")
    if not parse_iso_date(end_date):
        issues.append("application_closing_date_missing_or_invalid")
    parsed = urlparse(notification_url)
    if parsed.scheme != "https" or not parsed.hostname:
        issues.append("official_notification_url_missing_or_invalid")
    if is_application_form_document(notification_url):
        issues.append("official_notification_url_points_to_application_form")

    title_proof = evidence.get("title") if isinstance(evidence.get("title"), dict) else {}
    title_is_official_listing = title_proof.get("sourceType") in {"official_district_listing", "official_listing"}
    title_count = extract_vacancy_count(title) if (not require_evidence or title_is_official_listing) else None
    context_count = extract_vacancy_count(record.get("sourceContext")) if not require_evidence or title_is_official_listing else None
    count_proof = evidence.get("vacancyCount") if isinstance(evidence.get("vacancyCount"), dict) else {}
    official_count = extract_vacancy_count(record.get("notificationText"), count_proof.get("excerpt"))
    displayed_count = parse_count_token(clean(record.get("vacancyCount")))
    expected_count = official_count or title_count or context_count
    if expected_count and displayed_count and expected_count != displayed_count:
        issues.append("vacancy_count_conflicts_with_official_title_or_text")
    if expected_count and not displayed_count:
        issues.append("vacancy_count_missing_despite_count_in_title_or_evidence")
    if record.get("vacancyCount") not in (None, "") and not displayed_count:
        issues.append("vacancy_count_is_not_a_positive_integer")

    if require_evidence:
        required = ("title", "organisation", "location", "vacancyCount",
                    "qualification", "applicationEnd", "officialNotificationUrl")
        for field in required:
            proof = evidence.get(field)
            if not isinstance(proof, dict):
                issues.append("field_evidence_missing:" + field)
                continue
            status = clean(proof.get("status"))
            if status not in {"confirmed", "manual_review", "not_stated"}:
                issues.append("field_evidence_status_invalid:" + field)
            if status in {"confirmed", "manual_review"}:
                source_url = clean(proof.get("sourceUrl"))
                source_parsed = urlparse(source_url)
                if source_parsed.scheme != "https" or not source_parsed.hostname:
                    issues.append("field_evidence_source_missing_or_invalid:" + field)
                if not clean(proof.get("excerpt")):
                    issues.append("field_evidence_excerpt_missing:" + field)
                if status == "manual_review" and not clean(record.get("verificationMethod")).lower().startswith("manual"):
                    issues.append("manual_evidence_without_manual_review_method:" + field)
                expected_values = {
                    "title": "title",
                    "organisation": "organisation",
                    "location": "location",
                    "qualification": "qualification",
                    "applicationEnd": "applicationEnd",
                    "officialNotificationUrl": "officialNotificationUrl",
                }
                record_key = expected_values.get(field)
                if record_key and clean(proof.get("value")) != clean(record.get(record_key)):
                    issues.append("field_evidence_value_mismatch:" + field)
            if field == "vacancyCount":
                if displayed_count and status not in {"confirmed", "manual_review"}:
                    issues.append("vacancy_count_evidence_not_confirmed")
                if displayed_count and clean(count_proof.get("value")) != displayed_count:
                    issues.append("vacancy_count_evidence_value_mismatch")
                if displayed_count and extract_vacancy_count(count_proof.get("excerpt")) != displayed_count:
                    issues.append("vacancy_count_evidence_excerpt_mismatch")
                if not displayed_count and status != "not_stated":
                    issues.append("vacancy_count_must_be_explicitly_not_stated")
            elif status == "not_stated":
                issues.append("mandatory_field_marked_not_stated:" + field)

    return not issues, issues

def summarize_record(record: dict) -> dict:
    passed, issues = validate_record(record, require_evidence=True)
    return {
        "id": record.get("id"),
        "title": record.get("title"),
        "status": "passed" if passed else "quarantined",
        "issues": issues,
    }

def audit_feed() -> dict:
    if not VERIFIED_FILE.exists():
        return {"checked": 0, "passed": 0, "quarantined": 0, "records": []}
    data = json.loads(VERIFIED_FILE.read_text(encoding="utf-8"))
    records = data.get("vacancies", [])
    results = [summarize_record(record) for record in records]
    return {
        "checked": len(results),
        "passed": sum(result["status"] == "passed" for result in results),
        "quarantined": sum(result["status"] == "quarantined" for result in results),
        "records": results,
    }

if __name__ == "__main__":
    print(json.dumps(audit_feed(), ensure_ascii=False, indent=2))
