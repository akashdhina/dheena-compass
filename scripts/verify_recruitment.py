#!/usr/bin/env python3
"""Conservative automated verification of recruitment leads against official notices.

Only readable, matching, robots-permitted issuing-organisation notices with
explicit application dates and corroborated qualification may be published.
Everything else remains in data/verification-review.json.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from urllib.parse import urljoin, urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import requests
from bs4 import BeautifulSoup
from pypdf import PdfReader

from scripts.quality_manager import (
    build_field_evidence,
    backfill_manual_review_evidence,
    extract_vacancy_count as quality_extract_vacancy_count,
    infer_tn_district,
    is_application_form_document,
    is_complete_qualification,
    has_location_evidence,
    validate_record as validate_quality_record,
)

from scripts.discover_recruitment import (
    AGGREGATOR_HOSTS,
    MAX_RESPONSE_BYTES,
    SESSION,
    clean_text,
    extract_article_candidates,
    looks_like_recruiter_host,
    official_host_root,
    robots_check,
    same_official_host,
)

DISCOVERED_FILE = ROOT / "data" / "discovered-notices.json"
VERIFIED_FILE = ROOT / "data" / "verified-vacancies.json"
REVIEW_FILE = ROOT / "data" / "verification-review.json"
MAX_LEADS_PER_RUN = 100
MAX_CANDIDATES_PER_LEAD = 8
MAX_PDF_PAGES = 30
MAX_OCR_PAGES = 12
REQUEST_DELAY_SECONDS = 0.35
TIMEOUT = 15

STOPWORDS = {
    "recruitment", "notification", "advertisement", "vacancy", "vacancies",
    "government", "govt", "jobs", "job", "apply", "online", "form", "posts",
    "post", "official", "career", "careers", "application", "applications",
    "announced", "announcement", "latest", "now", "more", "and", "for", "the",
    "of", "in", "to", "at", "with", "2020", "2021", "2022", "2023", "2024",
    "2025", "2026", "2027", "2028", "2029",
}

RECRUITMENT_DOC_RE = re.compile(
    r"\b(recruitment|advertisement|notification|applications?(?:\s+are)?\s+invited|"
    r"invites?\s+applications|appointment to the post|engagement of|vacant posts?)\b",
    re.I,
)
QUALIFICATION_RE = re.compile(
    r"(?:educational|education|essential|minimum|prescribed)\s+qualification"
    r"|qualification\s* required|academic qualification"
    r"|கல்வித்?\s*தகுதி|கல்வி\s*தகுதி|கல்வித்தகுதி",
    re.I,
)
ORG_PATTERNS = [
    (re.compile(r"\bTNPSC\b|Tamil Nadu Public Service Commission", re.I), "Tamil Nadu Public Service Commission"),
    (re.compile(r"\bRRB\b|Railway Recruitment Board|Indian Railways", re.I), "Railway Recruitment Board / Indian Railways"),
    (re.compile(r"\bHAL\b|Hindustan Aeronautics Limited", re.I), "Hindustan Aeronautics Limited"),
    (re.compile(r"\bIBPS\b|Institute of Banking Personnel Selection", re.I), "Institute of Banking Personnel Selection"),
    (re.compile(r"IISER\s+Bhopal|Indian Institute of Science Education and Research\s*,?\s*Bhopal", re.I), "Indian Institute of Science Education and Research Bhopal"),
    (re.compile(r"\bSJHIFM\b|State Institute of Health and Family Welfare", re.I), "State Institute of Health and Family Welfare"),
    (re.compile(r"\bTNJFU\b|Tamil Nadu Dr\.?\s*J\.?\s*Jayalalithaa Fisheries University", re.I), "Tamil Nadu Dr. J. Jayalalithaa Fisheries University"),
    (re.compile(r"\bGUDM\b|Gujarat Urban Development Mission", re.I), "Gujarat Urban Development Mission"),
    (re.compile(r"\bNCS\b|National Career Service", re.I), "National Career Service"),
    (re.compile(r"\bCMO\b|Chief Medical Officer", re.I), "Chief Medical Officer / District Health Office"),
    (re.compile(r"\bCRPF\b|Central Reserve Police Force", re.I), "Central Reserve Police Force"),
    (re.compile(r"\bSEBI\b|Securities and Exchange Board of India", re.I), "Securities and Exchange Board of India"),
    (re.compile(r"\bNABARD\b|National Bank for Agriculture and Rural Development", re.I), "National Bank for Agriculture and Rural Development"),
    (re.compile(r"\bNPCIL\b|Nuclear Power Corporation of India", re.I), "Nuclear Power Corporation of India"),
    (re.compile(r"\bNLC\b|Neyveli Lignite Corporation", re.I), "NLC India Limited"),
    (re.compile(r"\bBHEL\b|Bharat Heavy Electricals Limited", re.I), "Bharat Heavy Electricals Limited"),
    (re.compile(r"\bPGIMER\b|Postgraduate Institute of Medical Education", re.I), "Postgraduate Institute of Medical Education and Research"),
    (re.compile(r"District Health Society(?:,? [A-Za-z ]+)?", re.I), "District Health Society"),
    (re.compile(r"District Child Protection Unit|\bDCPU\b", re.I), "District Child Protection Unit"),
    (re.compile(r"Department of Children Welfare and Special Services", re.I), "Department of Children Welfare and Special Services"),
    (re.compile(r"Tamil Nadu Medical Services Recruitment Board|\bMRB\b", re.I), "Tamil Nadu Medical Services Recruitment Board"),
    (re.compile(r"Tamil Nadu Uniformed Services Recruitment Board|\bTNUSRB\b", re.I), "Tamil Nadu Uniformed Services Recruitment Board"),
    (re.compile(r"Tamil Nadu Forest Department", re.I), "Tamil Nadu Forest Department"),
    (re.compile(r"One Stop Centre|District Social Welfare Office", re.I), "Social Welfare Department / One Stop Centre"),
]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_date(value: str | None) -> str | None:
    if not value:
        return None
    value = clean_text(value)
    iso = re.search(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b", value)
    if iso:
        year, month, day = map(int, iso.groups())
        try:
            return date(year, month, day).isoformat()
        except ValueError:
            return None
    numeric = re.search(r"\b(\d{1,2})\s*[./-]\s*(\d{1,2})\s*[./-]\s*(\d{4})\b", value)
    if numeric:
        day, month, year = map(int, numeric.groups())
        try:
            return date(year, month, day).isoformat()
        except ValueError:
            return None
    month_pattern = r"(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Sept|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
    patterns = [
        rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+{month_pattern}\.?[,]?\s+(\d{{4}})\b",
        rf"\b{month_pattern}\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?[,]?\s+(\d{{4}})\b",
    ]
    for index, pattern in enumerate(patterns):
        match = re.search(pattern, value, re.I)
        if not match:
            continue
        try:
            day, month_name, year = match.groups() if index == 0 else (match.group(2), match.group(1), match.group(3))
            month = datetime.strptime(month_name[:3].title(), "%b").month
            return date(int(year), month, int(day)).isoformat()
        except (ValueError, TypeError):
            continue
    return None


def labelled_date(text: str, labels: str) -> str | None:
    date_token = (
        r"(\d{1,2}[./-]\d{1,2}[./-]\d{4}|"
        r"\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?,?\s+\d{4}|"
        r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2},?\s+\d{4})"
    )
    match = re.search(rf"(?:{labels})\s*(?:is|:|-|on)?\s*{date_token}", text, re.I)
    return parse_date(match.group(1)) if match else None


def extract_application_dates(text: str) -> tuple[str | None, str | None]:
    start_labels = (
        r"opening date|application start date|start date(?: for online applications?)?|"
        r"date of commencement(?: of (?:online )?applications?)?|"
        r"commencement of (?:online )?application(?:s)?|"
        r"online application(?:s)? start(?:s)?|online registration start(?:s)?|"
        r"registration commences|applications? open from|commencement of submission|"
        r"application form available from"
    )
    end_labels = (
        r"last date(?: for (?:submission|receipt|online submission|registration) of applications?)?|"
        r"last date of (?:receipt|submission) of applications?|closing date|application end date|"
        r"end date(?: for applications?)?|date of closure|last date for applying|"
        r"applications? close(?: on)?|last date of submission|last date for online registration|"
        r"deadline for submission|apply on or before|applications? must be submitted by|"
        r"application should reach on or before"
    )
    start = labelled_date(text, start_labels)
    end = labelled_date(text, end_labels)
    date_token = (
        r"(\d{1,2}[./-]\d{1,2}[./-]\d{4}|"
        r"\d{1,2}(?:st|nd|rd|th)?\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?[,]?\s+\d{4}|"
        r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2}(?:st|nd|rd|th)?[,]?\s+\d{4})"
    )
    if not start or not end:
        range_match = re.search(
            rf"(?:applications?|online applications?|online registration|submission of applications?).{{0,100}}?from\s*{date_token}\s*(?:to|through|until|upto|up to|[-–])\s*{date_token}",
            text, re.I
        )
        if range_match:
            start = start or parse_date(range_match.group(1))
            end = end or parse_date(range_match.group(2))
    return start, end


def identity_tokens(item: dict) -> list[str]:
    combined = " ".join((item.get("title") or "", item.get("source_article_url") or "")).lower()
    tokens = re.findall(r"[a-z]{3,}|[a-z]+\d+|\d+[a-z]+", combined)
    result = []
    for token in tokens:
        if token in STOPWORDS or token.isdigit() or token in result:
            continue
        result.append(token)
    return result[:14]


def match_identity(item: dict, official_text: str) -> tuple[bool, list[str], str]:
    text = clean_text(official_text).lower()
    tokens = identity_tokens(item)
    matched = [token for token in tokens if token in text]
    if len(tokens) <= 1:
        required = 1
    else:
        required = max(2, (len(tokens) + 2) // 3)
    # Keep numbered examination identifiers intact (e.g. Group 2 vs Group 4).
    title = (item.get("title") or "").lower()
    group_match = re.search(r"\b(group|tier|level)\s*[-/]?\s*(\d+)\b", title)
    if group_match:
        kind = group_match.group(1)
        number = int(group_match.group(2))
        roman = {1: "i", 2: "ii", 3: "iii", 4: "iv", 5: "v", 6: "vi", 7: "vii", 8: "viii", 9: "ix", 10: "x"}.get(number)
        numeric_present = bool(re.search(rf"\b{kind}\s*[-/]?\s*{number}\b", text))
        roman_present = bool(roman and re.search(rf"\b{kind}\s*[-/]?\s*{roman}\b", text))
        tnpsc_group_four_present = (
            number == 4
            and "tnpsc" in title
            and bool(re.search(r"combined civil services examination\s*[-–:]?\s*iv\b", text))
        )
        if not (numeric_present or roman_present or tnpsc_group_four_present):
            phrase = f"{kind.title()} {number}"
            return False, matched, f"Official notice does not confirm the identifier {phrase}."
    if len(matched) < required:
        return False, matched, "Official document does not sufficiently match the discovered post/organisation."
    return True, matched, "Official document identity matched."


def extract_organisation(text: str, host: str, item: dict) -> str | None:
    for pattern, organisation in ORG_PATTERNS:
        if pattern.search(text):
            return organisation

    source_organisations = {
        "tnjfu-careers": "Tamil Nadu Dr. J. Jayalalithaa Fisheries University",
        "tanuvas-vacancies": "Tamil Nadu Veterinary and Animal Sciences University",
        "sbi-current-openings": "State Bank of India",
        "sebi-vacancies": "Securities and Exchange Board of India",
        "tnpdcl-recruitment": "Tamil Nadu Power Distribution Corporation Limited",
        "iitm-icsr-careers": "Indian Institute of Technology Madras",
        "nitt-job-opportunities": "National Institute of Technology Tiruchirappalli",
        "iimtrichy-careers": "Indian Institute of Management Tiruchirappalli",
        "aiims-madurai-vacancies": "All India Institute of Medical Sciences Madurai",
        "tn-coop-srb-notifications": "Tamil Nadu State Recruitment Bureau for Cooperative Institutions",
        "hpcl-job-openings": "Hindustan Petroleum Corporation Limited",
        "ntpc-jobs": "NTPC Limited",
        "iocl-job-openings": "Indian Oil Corporation Limited",
        "bhel-careers": "Bharat Heavy Electricals Limited",
        "csir-cecri-opportunities": "CSIR-Central Electrochemical Research Institute",
        "csir-clri-careers": "CSIR-Central Leather Research Institute",
        "icmr-nie-careers": "ICMR-National Institute of Epidemiology",
        "indian-bank-careers": "Indian Bank",
        "canara-bank-recruitment": "Canara Bank",
        "union-bank-recruitment": "Union Bank of India",
        "rbi-vacancies": "Reserve Bank of India",
        "bank-of-baroda-opportunities": "Bank of Baroda",
        "uco-bank-job-opportunities": "UCO Bank",
        "tnpl-work-with-us": "Tamil Nadu Newsprint and Papers Limited",
        "cmrl-job-notifications": "Chennai Metro Rail Limited",
        "anna-university-recruitments": "Anna University",
        "tn-state-archaeology-recruitment": "Tamil Nadu Department of Archaeology",
        "nlc-current-openings": "NLC India Limited",
        "bharathidasan-university-opportunities": "Bharathidasan University",
        "university-of-madras-appointments": "University of Madras",
    }
    source_id = item.get("source_id") or ""
    if source_id in source_organisations:
        return source_organisations[source_id]

    host = (host or "").lower().removeprefix("www.")
    host_organisations = (
        ("chennaimetrorail.org", "Chennai Metro Rail Limited"),
        ("tnjfu.ac.in", "Tamil Nadu Dr. J. Jayalalithaa Fisheries University"),
        ("tnarch.tn.gov.in", "Tamil Nadu Department of Archaeology"),
        ("annauniv.edu", "Anna University"),
        ("nlcindia.in", "NLC India Limited"),
        ("bdu.ac.in", "Bharathidasan University"),
        ("unom.ac.in", "University of Madras"),
    )
    for domain, organisation in host_organisations:
        if host == domain or host.endswith("." + domain):
            return organisation

    # Fallback only when the line itself names a credible issuing institution.
    bad_org_re = re.compile(
        r"(birth|mark sheets|marksheets|community certificate|self[- ]attested|"
        r"accompanied by|total marks obtained|educational qualifications|"
        r"date of birth|filled[- ]in application|supporting documents|application form|"
        r"guidelines? issued by|issued by the department|as per the guidelines)",
        re.I,
    )
    org_signal_re = re.compile(
        r"(department|commission|board|university|institute|corporation|authority|"
        r"office|mission|society|unit|directorate|court|metro|bank|hospital|"
        r"government|government of india|government of tamil nadu)",
        re.I,
    )
    for line in text.splitlines()[:80]:
        candidate = clean_text(line)
        if (
            8 <= len(candidate) <= 150
            and org_signal_re.search(candidate)
            and not bad_org_re.search(candidate)
        ):
            return candidate
    return None
BAD_QUALIFICATION_RE = re.compile(
    r"(self[- ]attested copies|copies of (?:all )?(?:educational|qualification)|"
    r"mark sheets of all examinations|marksheets? of all examinations|"
    r"birth[, ]+mark sheets|community certificate\s*\(if|accompanied by|"
    r"filled[- ]in applications?|total marks obtained in the qualifying examination|"
    r"state your educational qualifications|documents on educational qualifications|"
    r"educational qualifications, research|any other courses completed|"
    r"enclose the copy|attach the copy|attach a copy|upload.*certificates)",
    re.I,
)
QUALIFICATION_SIGNAL_RE = re.compile(
    r"(\bdegree\b|\bdiploma\b|\biti\b|\bsslc\b|\bhsc\b|\b8th\b|\b10th\b|\b12th\b|"
    r"\bgraduate\b|\bpost[- ]?graduate\b|\bbachelor\b|\bmaster\b|\bm\.?sc\b|\bb\.?sc\b|"
    r"\bb\.?e\b|\bm\.?e\b|\bmba\b|\bmbbs\b|\bbds\b|\bnursing\b|\bengineering\b|"
    r"\bsocial work\b|\bsociology\b|\bpsychology\b|\bbotany\b|\bzoology\b|\bforestry\b|"
    r"\bwildlife\b|\becology\b|\bscience\b|\bcommerce\b|\barts\b|\blaw\b|\bpharmacy\b|"
    r"\bfisheries\b|\baccountancy\b|\bcomputer applications?\b|\bcomputer science\b|"
    r"\bpass(?:ed)?\b|\bclass\s*(?:VIII|X|12|10|8)\b|\brecognized university\b|\brecognised university\b|"
    r"பட்டம்|படிப்பு|தேர்ச்சி|கல்வித்தகுதி)",
    re.I,
)

def is_substantive_qualification(value: str | None, allow_manual_general: bool = False) -> bool:
    value = clean_text(value or "")
    if len(value) < 15 or len(value) > 900 or BAD_QUALIFICATION_RE.search(value) or not is_complete_qualification(value):
        return False
    return allow_manual_general or bool(QUALIFICATION_SIGNAL_RE.search(value))

def is_credible_organisation(value: str | None) -> bool:
    value = clean_text(value or "")
    if not (5 <= len(value) <= 180):
        return False
    return not bool(re.search(
        r"(birth|mark sheets|marksheets|community certificate|self[- ]attested|"
        r"accompanied by|total marks obtained|educational qualifications|"
        r"date of birth|filled[- ]in application|supporting documents|application form|"
        r"guidelines? issued by|issued by the department|as per the guidelines)",
        value, re.I,
    ))

def extract_qualification(text: str, aggregator_qualification: str | None = None) -> str | None:
    lines = [clean_text(line) for line in text.splitlines() if clean_text(line)]
    heading_only_re = re.compile(
        r"^(?:(?:educational|education|essential|minimum|prescribed)\s+)?qualifications?\s*[:\-]?$",
        re.I,
    )
    tamil_heading_re = re.compile(r"கல்வித்?\s*தகுதி|கல்வி\s*தகுதி|கல்வித்தகுதி", re.I)
    stop_heading_re = re.compile(
        r"^(?:mode of appointment|selection process|salary|consolidated pay|"
        r"application mode|how to apply|last date|age limit|remuneration)\b",
        re.I,
    )
    qualification_detail_re = re.compile(
        r"(diploma|degree|b\.?\s?sc|bachelor|master|8th|10th|12th|nursing|"
        r"social work|sociology|psychology|engineering|computer application|"
        r"recognised|recognized|தகுதி|பட்டம்|கல்வி|சமூகப்பணி|முதுகலை|இளங்கலை)",
        re.I,
    )

    for index, line in enumerate(lines):
        if not QUALIFICATION_RE.search(line):
            continue

        value = line.split(":", 1)[1].strip() if ":" in line else line
        if heading_only_re.fullmatch(line) or tamil_heading_re.search(line) and len(value) < 35:
            following = []
            for candidate in lines[index + 1:index + 9]:
                if stop_heading_re.search(candidate):
                    break
                if qualification_detail_re.search(candidate):
                    following.append(candidate)
                if len(" ".join(following)) >= 320:
                    break
            value = " ".join(following[:4])
        elif len(value) < 35:
            value = " ".join([value, *lines[index + 1:index + 3]]).strip()

        value = clean_text(value)
        if is_substantive_qualification(value):
            return value[:520]

    if aggregator_qualification:
        # Aggregator wording is only used when its material qualification terms
        # are corroborated in the issuing organisation's document.
        tokens = [
            token.lower() for token in re.findall(r"[A-Za-z][A-Za-z0-9.+/-]{1,}", aggregator_qualification)
            if token.lower() not in {"and", "or", "in", "of", "any"}
        ]
        haystack = clean_text(text).lower()
        meaningful = [token for token in tokens if len(token) >= 3]
        if meaningful and sum(token in haystack for token in meaningful) / len(meaningful) >= 0.6 and is_substantive_qualification(aggregator_qualification):
            return clean_text(aggregator_qualification)[:260]
    return None


def extract_vacancy_count(text: str) -> str | None:
    return quality_extract_vacancy_count(text)


def extract_notification_number(text: str) -> str | None:
    match = re.search(
        r"(?:notification|advertisement|advt\.?|employment)\s*(?:no\.?|number|#)?\s*[:\-]?\s*([A-Z0-9][A-Z0-9./()_-]{2,35})",
        text,
        re.I,
    )
    return match.group(1).strip(" .") if match else None


def classify_sector(text: str, region: str) -> str:
    lower = text.lower()
    if re.search(r"teacher|assistant professor|professor|lecturer|school education|university", lower):
        return "Teaching"
    if re.search(r"\bbank\b|\bibps\b|insurance|probationary officer", lower):
        return "Banking"
    if re.search(r"police|constable|crpf|army|navy|air force|cisf|bsf", lower):
        return "Uniformed Services"
    return "State Government" if region == "Tamil Nadu" else "Central Government"


def fetch_limited(url: str) -> tuple[bytes, str, str]:
    response = SESSION.get(url, timeout=TIMEOUT, allow_redirects=True, stream=True)
    response.raise_for_status()
    content_type = response.headers.get("Content-Type", "").lower()
    chunks = []
    total = 0
    for chunk in response.iter_content(chunk_size=65536):
        if not chunk:
            continue
        total += len(chunk)
        if total > MAX_RESPONSE_BYTES:
            raise ValueError("Official document exceeded 8 MiB size limit.")
        chunks.append(chunk)
    return b"".join(chunks), response.url, content_type


def ocr_pdf_text(raw: bytes) -> tuple[str, str]:
    """OCR scanned official PDFs when native text extraction is insufficient."""
    try:
        import pymupdf
        import pytesseract
        from PIL import Image
    except ImportError as exc:
        raise ValueError("Scanned PDF needs OCR support; manual review required.") from exc

    document = pymupdf.open(stream=raw, filetype="pdf")
    fragments = []
    language_used = "eng+tam"
    for page in document[:MAX_OCR_PAGES]:
        pixmap = page.get_pixmap(
            matrix=pymupdf.Matrix(1.8, 1.8),
            colorspace=pymupdf.csGRAY,
            alpha=False,
        )
        image = Image.frombytes("L", (pixmap.width, pixmap.height), pixmap.samples)
        try:
            page_text = pytesseract.image_to_string(image, lang="eng+tam", config="--psm 6")
        except Exception:
            # English OCR is still better than discarding a readable bilingual notice.
            language_used = "eng"
            page_text = pytesseract.image_to_string(image, lang="eng", config="--psm 6")
        if page_text:
            fragments.append(page_text)
    document.close()
    text = "\n".join(fragments)
    if len(clean_text(text)) < 220:
        raise ValueError("PDF text extraction and OCR both returned insufficient text; manual review required.")
    return text, language_used


def pdf_text(raw: bytes) -> tuple[str, str | None, str]:
    reader = PdfReader(io.BytesIO(raw), strict=False)
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception as exc:
            raise ValueError("Official PDF is encrypted and cannot be read automatically.") from exc
    page_text = []
    for page in reader.pages[:MAX_PDF_PAGES]:
        page_text.append(page.extract_text() or "")
    text = "\n".join(page_text)
    extraction_method = "pypdf_text"
    if len(clean_text(text)) < 220:
        text, language_used = ocr_pdf_text(raw)
        extraction_method = f"tesseract_ocr_{language_used.replace('+', '_')}"
    title = None
    try:
        title = clean_text(reader.metadata.title or "") or None
    except Exception:
        pass
    return text[:180000], title, extraction_method


def extract_official_document(url: str) -> tuple[str, str, str, str | None, str | None]:
    """Return readable text, final notification URL, method, apply URL, page title."""
    allowed, note = robots_check(url)
    if not allowed:
        raise PermissionError(note)
    raw, final_url, content_type = fetch_limited(url)
    if not looks_like_recruiter_host(urlparse(final_url).hostname or ""):
        raise ValueError("Redirect left an approved public-sector issuing domain.")

    if "pdf" in content_type or final_url.lower().endswith(".pdf") or raw.startswith(b"%PDF"):
        text, title, extraction_method = pdf_text(raw)
        method = "official_pdf" if extraction_method == "pypdf_text" else "official_pdf_ocr"
        return text, final_url, method, None, title

    if "html" not in content_type and "xhtml" not in content_type:
        raise ValueError(f"Unsupported official content type: {content_type or 'unknown'}.")

    soup = BeautifulSoup(raw, "html.parser")
    for node in soup(["script", "style", "nav", "footer", "header"]):
        node.decompose()
    title_node = soup.find("title")
    page_title = clean_text(title_node.get_text(" ", strip=True)) if title_node else None
    page_text = soup.get_text("\n", strip=True)

    apply_url = None
    notification_pdfs = []
    for anchor in soup.select("a[href]"):
        href = anchor.get("href", "").strip()
        candidate = urljoin(final_url, href)
        parsed = urlparse(candidate)
        label = clean_text(anchor.get_text(" ", strip=True))
        if parsed.scheme != "https" or not looks_like_recruiter_host(parsed.hostname or ""):
            continue
        if not same_official_host(candidate, final_url):
            continue
        if not robots_check(candidate)[0]:
            continue
        if re.search(r"apply online|online application|register|application portal", label, re.I):
            apply_url = candidate
        if parsed.path.lower().endswith(".pdf") and re.search(r"notification|advertisement|recruitment|vacancy|career|advt", f"{label} {parsed.path}", re.I):
            notification_pdfs.append(candidate)

    # If the official HTML page links to a specific notification PDF, the PDF
    # is the primary evidence; do not verify from a generic career landing page.
    if notification_pdfs:
        last_error = None
        for pdf_url in notification_pdfs[:3]:
            try:
                pdf_allowed, reason = robots_check(pdf_url)
                if not pdf_allowed:
                    last_error = PermissionError(reason)
                    continue
                pdf_raw, pdf_final, pdf_type = fetch_limited(pdf_url)
                if "pdf" not in pdf_type and not pdf_final.lower().endswith(".pdf") and not pdf_raw.startswith(b"%PDF"):
                    continue
                if not looks_like_recruiter_host(urlparse(pdf_final).hostname or ""):
                    continue
                text, pdf_title, extraction_method = pdf_text(pdf_raw)
                method = (
                    "official_pdf_linked_from_official_page"
                    if extraction_method == "pypdf_text"
                    else "official_pdf_ocr_linked_from_official_page"
                )
                return text, pdf_final, method, apply_url, pdf_title or page_title
            except Exception as exc:
                last_error = exc
        if last_error:
            raise last_error

    if len(clean_text(page_text)) < 300 or not RECRUITMENT_DOC_RE.search(page_text):
        raise ValueError("Official page is not a readable, specific recruitment notification.")
    return page_text[:180000], final_url, "official_notice_page", apply_url, page_title



OFFICIAL_LINK_KEYWORDS = re.compile(
    r"\b(recruitment|recruit|notification|advertisement|advt|vacanc(?:y|ies)|"
    r"career|careers|job|jobs|notice|announcements?|circular|employment|"
    r"apply|application|posts?|download)\b",
    re.I,
)


def relevant_official_links_from_html(html: str, page_url: str, item: dict) -> list[dict]:
    """Identify notice links in a same-host official page using nearby job context."""
    soup = BeautifulSoup(html, "html.parser")
    tokens = identity_tokens(item)
    candidates: dict[str, dict] = {}

    for anchor in soup.select("a[href]"):
        href = anchor.get("href", "").strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        candidate_url = urljoin(page_url, href)
        parsed = urlparse(candidate_url)
        if parsed.scheme != "https" or not parsed.hostname:
            continue
        if not same_official_host(candidate_url, page_url):
            continue
        if not looks_like_recruiter_host(parsed.hostname):
            continue

        label = clean_text(anchor.get_text(" ", strip=True))
        parent_context = label
        for parent in anchor.parents:
            if getattr(parent, "name", None) in {"tr", "li", "article"}:
                text = clean_text(parent.get_text(" ", strip=True))
                if 20 <= len(text) <= 1800:
                    parent_context = text
                    break
        if parent_context == label:
            for parent in anchor.parents:
                if getattr(parent, "name", None) in {"div", "section"}:
                    text = clean_text(parent.get_text(" ", strip=True))
                    if 40 <= len(text) <= 900:
                        parent_context = text
                        break

        path_text = re.sub(r"[-_/]+", " ", parsed.path.lower())
        evidence_text = f"{label} {path_text} {parent_context}".lower()
        matched = [token for token in tokens if token in evidence_text]
        # Requiring title-specific terms prevents generic "careers" links from
        # being attached to unrelated vacancies on a large notice directory.
        required = 1 if len(tokens) <= 2 else 2
        if len(set(matched)) < required:
            continue
        if not OFFICIAL_LINK_KEYWORDS.search(f"{label} {parsed.path}") and not parsed.path.lower().endswith(".pdf"):
            continue

        score = len(set(matched)) * 3
        if parsed.path.lower().endswith(".pdf"):
            score += 5
        if re.search(r"notification|advertisement|advt|recruitment|vacancy", f"{label} {parsed.path}", re.I):
            score += 3
        if re.search(r"apply online|online application|register", label, re.I):
            score -= 3

        candidates[candidate_url] = {
            "url": candidate_url,
            "label": label or parsed.path.rsplit("/", 1)[-1] or "Official notice link",
            "host": parsed.hostname,
            "score": score,
            "matchedContextTerms": sorted(set(matched)),
            "parentContext": parent_context[:260],
        }

    return sorted(candidates.values(), key=lambda x: x["score"], reverse=True)[:6]


def discover_same_host_notice_links(url: str, item: dict) -> tuple[list[dict], str | None]:
    """Read a permitted official landing/list page and locate job-specific links."""
    allowed, note = robots_check(url)
    if not allowed:
        raise PermissionError(note)
    raw, final_url, content_type = fetch_limited(url)
    if not looks_like_recruiter_host(urlparse(final_url).hostname or ""):
        raise ValueError("Official link redirected outside an approved issuing-organisation domain.")
    if "html" not in content_type and "xhtml" not in content_type:
        raise ValueError("Link is not an HTML listing page for further same-host discovery.")
    links = relevant_official_links_from_html(raw.decode("utf-8", errors="replace"), final_url, item)
    return links, final_url


def validate_document(item: dict, document_text: str, document_url: str) -> tuple[dict | None, str]:
    if is_application_form_document(document_url, text=document_text):
        return None, "Qualification cannot be verified because the linked PDF appears to be an application form, not the recruitment notification."
    matched, matched_tokens, reason = match_identity(item, document_text)
    if not matched:
        return None, reason
    if item.get("source_type") == "aggregator":
        title_tokens = identity_tokens({"title": item.get("title") or ""})
        title_matches = [token for token in title_tokens if token in clean_text(document_text).lower()]
        required_title_matches = max(2, (len(title_tokens) + 1) // 2) if len(title_tokens) > 1 else 1
        if len(title_matches) < required_title_matches:
            return None, "The official notification does not sufficiently corroborate the aggregator's post title."
    recruitment_evidence = document_text
    if item.get("source_type") == "official":
        recruitment_evidence += " " + " ".join([
            str(item.get("title") or ""),
            str(item.get("source_context") or ""),
        ])
    if not RECRUITMENT_DOC_RE.search(recruitment_evidence):
        return None, "Official notice and its linked district listing do not establish a recruitment opportunity."

    document_start, document_end = extract_application_dates(document_text)
    start, end = document_start, document_end
    date_source = "official_notification"
    if item.get("source_type") == "official":
        listing_start = parse_date(str(item.get("source_opening_date") or ""))
        listing_end = parse_date(str(item.get("source_last_date") or ""))
        if document_start and listing_start and document_start != listing_start:
            return None, "The application opening date conflicts between the official notification and district recruitment listing."
        if document_end and listing_end and document_end != listing_end:
            return None, "The application closing date conflicts between the official notification and district recruitment listing."
        if not start and listing_start:
            start = listing_start
        if not end and listing_end:
            end = listing_end
        if (document_start or document_end) and (listing_start or listing_end):
            date_source = "official_notification_and_official_listing"
        elif listing_start or listing_end:
            date_source = "official_district_listing"
    if not end:
        return None, "An official application closing date could not be established from the notification or official listing."
    # Some offline and contract recruitments do not state a separate opening date.
    # They remain eligible for publication, but must not be labelled open automatically.
    if start and start > end:
        return None, "Official notice has an invalid application date range."

    qualification = extract_qualification(document_text)
    if not qualification:
        return None, "Qualification could not be corroborated from the official notification."
    if not is_substantive_qualification(qualification):
        return None, "The linked document did not provide a substantive educational qualification; extracted text may be an application-form or document-checklist field."

    district = infer_tn_district(item, document_text)
    region = item.get("region") or "Not specified"
    if district and region == "Tamil Nadu":
        region = f"{district}, Tamil Nadu"
    if region == "Not specified":
        region = "All India" if re.search(r"all india|anywhere in india|across india", document_text, re.I) else "Not specified"
    if region == "Not specified":
        return None, "Recruitment location could not be established from the notice."
    if item.get("source_type") == "aggregator" and not has_location_evidence(region, district, document_text):
        return None, "The official notification does not corroborate the location inferred from the aggregator listing."

    organisation = extract_organisation(document_text, urlparse(document_url).hostname or "", item)
    if district and organisation and organisation.lower() in {
        "district child protection unit", "district health society",
        "district child protection office", "district social welfare office",
    }:
        organisation = f"{organisation}, {district}"
    if not organisation and item.get("source_type") == "official":
        organisation = extract_organisation(
            " ".join([str(item.get("title") or ""), str(item.get("source_context") or "")]),
            urlparse(document_url).hostname or "",
            item,
        )
    if not organisation or not is_credible_organisation(organisation):
        return None, "Issuing organisation could not be reliably identified; extracted text may be an application-form or document-checklist fragment."

    document_count = extract_vacancy_count(document_text)
    # Counts from aggregators are leads only. The issuing organisation's
    # notification must state the count before it is shown as a confirmed total.
    official_listing = item.get("source_type") == "official"
    title_count = quality_extract_vacancy_count(item.get("title")) if official_listing else None
    listing_count = quality_extract_vacancy_count(item.get("source_context")) if official_listing else None
    known_counts = {count for count in (document_count, title_count, listing_count) if count}
    if len(known_counts) > 1:
        return None, "The vacancy count conflicts between the official notification and recruitment listing/title."
    vacancy_count = document_count or title_count or listing_count
    notification_number = extract_notification_number(document_text)
    field_evidence = build_field_evidence(
        item=item,
        document_text=document_text,
        document_url=document_url,
        title=clean_text(item.get("title") or "")[:180],
        organisation=organisation,
        location=region,
        qualification=qualification,
        vacancy_count=vacancy_count,
        application_end=end,
        date_source=date_source,
        district=district,
    )
    return {
        "id": hashlib.sha256(document_url.encode("utf-8")).hexdigest()[:20],
        "title": clean_text(item.get("title") or "")[:180],
        "organisation": organisation,
        "sector": classify_sector(document_text, region),
        "location": region,
        "district": district,
        "qualification": qualification,
        "vacancyCount": vacancy_count,
        "salary": None,
        "notificationNumber": notification_number,
        "applicationStart": start,
        "applicationEnd": end,
        "publishedDate": None,
        "officialNotificationUrl": document_url,
        "applicationUrl": None,
        "applicationFormUrl": item.get("application_form_url"),
        "verificationStatus": "verified",
        "qualityStatus": "passed",
        "fieldEvidence": field_evidence,
        "verifiedAt": now_utc(),
        "verificationMethod": "Automated check of issuing-organisation notification",
        "verificationEvidence": {
            "matchedTitleTerms": matched_tokens,
            "applicationDatesSource": date_source,
            "qualificationSource": "official_notification_or_cross_checked_source_value",
            "documentMethod": None,
        },
        "sourceDiscoveryId": item.get("id"),
        "discoverySourceUrl": item.get("source_article_url"),
    }, "Official notice matched and required fields were corroborated."



def verification_candidates(item: dict) -> list[dict]:
    """Return notification candidates, excluding links explicitly labelled as forms."""
    if item.get("source_type") == "official":
        candidates = item.get("candidate_issuing_links") or []
        if not candidates:
            url = item.get("official_url")
            candidates = [{"label": "Issuing-organisation notice", "url": url}] if url else []
    else:
        candidates = item.get("candidate_issuing_links") or []
    return [
        candidate for candidate in candidates
        if not is_application_form_document(
            candidate.get("url", ""), candidate.get("label", "")
        )
    ]


def recover_article_candidates(item: dict) -> tuple[list[dict], str | None]:
    """Recover missing official links from a known aggregator article, safely."""
    article_url = item.get("source_article_url") or ""
    parsed = urlparse(article_url)
    host = official_host_root(parsed.hostname or "")
    allowed_hosts = tuple(official_host_root(value) for value in AGGREGATOR_HOSTS)
    if parsed.scheme != "https" or not host or not any(
        host == allowed or host.endswith("." + allowed) for allowed in allowed_hosts
    ):
        return [], "No trusted aggregator article URL was available for candidate recovery."
    allowed, note = robots_check(article_url)
    if not allowed:
        return [], f"Aggregator article access not permitted: {note}"
    try:
        raw, final_url, content_type = fetch_limited(article_url)
        final_host = official_host_root(urlparse(final_url).hostname or "")
        if final_host != host and not final_host.endswith("." + host):
            return [], "Aggregator article redirected to a different host; recovery stopped."
        if "html" not in content_type and "xhtml" not in content_type:
            return [], f"Aggregator article is not HTML ({content_type or 'unknown content type'})."
        candidates, _ = extract_article_candidates(raw.decode("utf-8", errors="replace"), final_url)
        return candidates, None if candidates else "No issuing-organisation links found in the aggregator article."
    except Exception as exc:
        return [], f"Article candidate recovery failed: {type(exc).__name__}: {str(exc)[:140]}"


def pending_review_entry(item: dict, reason: str, status: str = "pending_review") -> dict:
    entry = {
        "id": item.get("id"), "title": item.get("title"),
        "sourceName": item.get("source_name"), "sourceType": item.get("source_type"),
        "sourceArticleUrl": item.get("source_article_url") or item.get("official_url"),
        "status": status, "reason": reason, "candidateChecks": [],
    }
    if status == "queued":
        entry["queuedAt"] = now_utc()
    else:
        entry["checkedAt"] = now_utc()
    return entry


def evaluate_lead(item: dict) -> tuple[dict | None, dict]:
    candidate_results = []
    candidates = verification_candidates(item)
    recovery_note = None
    if not candidates and item.get("source_type") == "aggregator":
        candidates, recovery_note = recover_article_candidates(item)
    if not candidates:
        review = pending_review_entry(
            item,
            recovery_note or "No candidate issuing-organisation link was extracted.",
        )
        if recovery_note:
            review["candidateRecovery"] = recovery_note
        return None, review

    for candidate in candidates[:MAX_CANDIDATES_PER_LEAD]:
        url = candidate.get("url", "")
        parsed = urlparse(url)
        if parsed.scheme != "https" or not looks_like_recruiter_host(parsed.hostname or ""):
            candidate_results.append({"url": url, "status": "rejected", "reason": "Not an approved HTTPS public-sector domain."})
            continue

        candidate_urls = [url]
        nested_discoveries = []
        # First try the exact candidate. If it is only a landing/list page,
        # inspect relevant links on that same host, obeying robots.txt at each hop.
        try:
            direct_document = extract_official_document(url)
        except (ValueError, requests.RequestException) as direct_error:
            direct_document = None
            try:
                nested_discoveries, listing_url = discover_same_host_notice_links(url, item)
                candidate_urls.extend(x["url"] for x in nested_discoveries)
            except PermissionError as exc:
                candidate_results.append({"url": url, "status": "pending_review", "reason": str(exc)})
                continue
            except (ValueError, requests.RequestException) as exc:
                candidate_results.append({
                    "url": url,
                    "status": "pending_review",
                    "reason": f"{type(exc).__name__}: {str(exc)[:160]}",
                    "directCheck": f"{type(direct_error).__name__}: {str(direct_error)[:120]}",
                })
                continue
        except PermissionError as exc:
            candidate_results.append({"url": url, "status": "pending_review", "reason": str(exc)})
            continue

        documents_to_check = []
        if direct_document:
            documents_to_check.append((url, direct_document, None))
        else:
            nested_by_url = {x["url"]: x for x in nested_discoveries}
            for nested_url in candidate_urls[1:]:
                documents_to_check.append((nested_url, None, nested_by_url.get(nested_url)))

        for document_candidate_url, preloaded, link_metadata in documents_to_check[:6]:
            try:
                document = preloaded or extract_official_document(document_candidate_url)
                text, document_url, method, apply_url, page_title = document
                vacancy, reason = validate_document(item, text, document_url)
                if not vacancy:
                    candidate_results.append({
                        "url": document_candidate_url,
                        "status": "pending_review",
                        "reason": reason,
                        "discoveredFrom": url if document_candidate_url != url else None,
                        "linkEvidence": link_metadata,
                    })
                    continue
                vacancy["applicationUrl"] = apply_url
                vacancy["verificationEvidence"]["documentMethod"] = method
                vacancy["verificationEvidence"]["officialPageTitle"] = page_title
                candidate_results.append({
                    "url": document_candidate_url,
                    "status": "verified",
                    "documentUrl": document_url,
                    "reason": reason,
                    "discoveredFrom": url if document_candidate_url != url else None,
                })
                return vacancy, {
                    "id": item.get("id"), "title": item.get("title"),
                    "sourceName": item.get("source_name"),
                    "sourceType": item.get("source_type"),
                    "sourceArticleUrl": item.get("source_article_url") or item.get("official_url"),
                    "status": "verified",
                    "reason": reason, "checkedAt": now_utc(),
                    "candidateChecks": candidate_results,
                }
            except PermissionError as exc:
                candidate_results.append({"url": document_candidate_url, "status": "pending_review", "reason": str(exc)})
            except Exception as exc:
                candidate_results.append({
                    "url": document_candidate_url,
                    "status": "pending_review",
                    "reason": f"{type(exc).__name__}: {str(exc)[:160]}",
                    "discoveredFrom": url if document_candidate_url != url else None,
                })
            time.sleep(REQUEST_DELAY_SECONDS)

        # A direct official HTML/career/listing page may link to several PDFs.
        # If its first linked PDF did not match this lead, still inspect other
        # matching same-host links discovered from the official page.
        if direct_document and direct_document[2] in {
            "official_notice_page",
            "official_pdf_linked_from_official_page",
            "official_pdf_ocr_linked_from_official_page",
        }:
            try:
                nested_discoveries, _ = discover_same_host_notice_links(url, item)
            except PermissionError as exc:
                candidate_results.append({
                    "url": url,
                    "status": "pending_review",
                    "reason": f"Could not expand official page: {exc}",
                })
                nested_discoveries = []
            except Exception as exc:
                candidate_results.append({
                    "url": url,
                    "status": "pending_review",
                    "reason": f"Could not expand official page: {type(exc).__name__}: {str(exc)[:140]}",
                })
                nested_discoveries = []

            for nested in nested_discoveries[:5]:
                nested_url = nested["url"]
                try:
                    document = extract_official_document(nested_url)
                    text, document_url, method, apply_url, page_title = document
                    vacancy, reason = validate_document(item, text, document_url)
                    if not vacancy:
                        candidate_results.append({
                            "url": nested_url,
                            "status": "pending_review",
                            "reason": reason,
                            "discoveredFrom": url,
                            "linkEvidence": nested,
                        })
                        continue
                    vacancy["applicationUrl"] = apply_url
                    vacancy["verificationEvidence"]["documentMethod"] = method
                    vacancy["verificationEvidence"]["officialPageTitle"] = page_title
                    candidate_results.append({
                        "url": nested_url,
                        "status": "verified",
                        "documentUrl": document_url,
                        "reason": reason,
                        "discoveredFrom": url,
                    })
                    return vacancy, {
                        "id": item.get("id"), "title": item.get("title"),
                        "sourceName": item.get("source_name"),
                        "sourceType": item.get("source_type"),
                        "sourceArticleUrl": item.get("source_article_url") or item.get("official_url"),
                        "status": "verified",
                        "reason": reason,
                        "checkedAt": now_utc(),
                        "candidateChecks": candidate_results,
                    }
                except Exception as exc:
                    candidate_results.append({
                        "url": nested_url,
                        "status": "pending_review",
                        "reason": f"{type(exc).__name__}: {str(exc)[:140]}",
                        "discoveredFrom": url,
                    })
                time.sleep(REQUEST_DELAY_SECONDS)

    final_status = "rejected" if candidate_results and all(x["status"] == "rejected" for x in candidate_results) else "pending_review"
    return None, {
        "id": item.get("id"), "title": item.get("title"),
        "sourceName": item.get("source_name"),
        "sourceType": item.get("source_type"),
        "sourceArticleUrl": item.get("source_article_url") or item.get("official_url"),
        "status": final_status,
        "reason": "No candidate passed the automatic verification threshold.",
        "checkedAt": now_utc(), "candidateChecks": candidate_results,
    }


def load_json(path: Path, fallback):
    if not path.exists():
        return fallback
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def publication_record_quality(vacancy: dict, require_evidence: bool = True) -> tuple[bool, str]:
    """Final field-level gate shared by new and previously published records."""
    valid, issues = validate_quality_record(vacancy, require_evidence=require_evidence)
    if not valid:
        return False, "; ".join(issues)
    official_url = urlparse(str(vacancy.get("officialNotificationUrl") or ""))
    if official_url.scheme != "https" or not looks_like_recruiter_host(official_url.hostname or ""):
        return False, "official_notification_url_not_on_approved_issuer_domain"
    return True, "Field-level publication checks passed."
def select_leads_for_verification(
    all_leads: list[dict],
    previous_review_entries: list[dict],
    limit: int = MAX_LEADS_PER_RUN,
    priority_ids: set[str] | None = None,
) -> tuple[list[dict], list[dict]]:
    """Prioritise unchecked, actionable leads and near deadlines."""
    last_checked = {}
    priority_ids = priority_ids or set()
    for entry in previous_review_entries:
        lead_id = entry.get("id")
        if not lead_id or entry.get("status") == "queued":
            continue
        if "Verification queue limit reached" in entry.get("reason", ""):
            continue
        checked_at = entry.get("checkedAt")
        if checked_at:
            last_checked[lead_id] = checked_at
    today = datetime.now(timezone.utc).astimezone(ZoneInfo("Asia/Kolkata")).date().isoformat()

    def sort_key(item: dict):
        checked_at = last_checked.get(item.get("id"), "")
        region = item.get("region", "")
        region_rank = 0 if region == "Tamil Nadu" else 1 if region == "All India" else 2
        candidates = verification_candidates(item)
        if candidates:
            candidate_rank = 0
        elif item.get("source_type") == "aggregator" and item.get("source_article_url"):
            candidate_rank = 1
        else:
            candidate_rank = 2
        source_rank = 0 if item.get("source_type") == "official" else 1
        deadline = str(item.get("source_last_date") or "")
        deadline_rank = 0 if deadline and deadline >= today else 1 if not deadline else 2
        detected = item.get("detected_at") or ""
        try:
            detected_timestamp = datetime.fromisoformat(detected.replace("Z", "+00:00")).timestamp()
        except (TypeError, ValueError, OverflowError):
            detected_timestamp = 0
        return (
            0 if item.get("id") in priority_ids else 1,
            1 if checked_at else 0, checked_at, region_rank, candidate_rank,
            source_rank, deadline_rank, deadline or "9999-12-31", -detected_timestamp,
        )

    ordered = sorted(all_leads, key=sort_key)
    return ordered[:limit], ordered[limit:]
def main() -> int:
    discovered = load_json(DISCOVERED_FILE, {"notices": []})
    previous_verified = load_json(VERIFIED_FILE, {"version": 1, "vacancies": []})
    previous_review = load_json(REVIEW_FILE, {"entries": []})
    all_leads = [
        item for item in discovered.get("notices", [])
        if item.get("notice_type") == "Recruitment notice"
        and item.get("discovery_status", "recent") != "archive"
        and item.get("source_type") in {"official", "aggregator"}
    ]

    # Prioritise never-checked leads, Tamil Nadu vacancies and near deadlines.
    # Queue placeholders have no checkedAt timestamp, so the backlog advances.
    candidate_leads = [item for item in all_leads if verification_candidates(item)]
    no_candidate_leads = [item for item in all_leads if not verification_candidates(item)]
    previously_published_lead_ids = {
        str(item.get("sourceDiscoveryId"))
        for item in previous_verified.get("vacancies", [])
        if item.get("sourceDiscoveryId")
    }
    leads_to_check, queued_leads = select_leads_for_verification(
        all_leads,
        previous_review.get("entries", []),
        MAX_LEADS_PER_RUN,
        priority_ids=previously_published_lead_ids,
    )

    verified_by_id = {}
    review_entries = []
    quality_removed = 0
    for existing in previous_verified.get("vacancies", []):
        if not existing.get("id") or existing.get("verificationStatus") != "verified":
            continue
        existing = backfill_manual_review_evidence(existing)
        quality_ok, quality_reason = publication_record_quality(existing, require_evidence=True)
        if quality_ok:
            if existing.get("qualityStatus") != "manual-approved":
                existing["qualityStatus"] = "passed"
            verified_by_id[existing["id"]] = existing
            continue
        quality_removed += 1
        review_entries.append({
            "id": existing.get("sourceDiscoveryId") or existing["id"],
            "title": existing.get("title"),
            "sourceName": existing.get("organisation"),
            "sourceType": "previously_published",
            "sourceArticleUrl": existing.get("officialNotificationUrl"),
            "status": "pending_review",
            "reason": "Removed from the published board by the data-quality gate: " + quality_reason,
            "checkedAt": now_utc(),
            "candidateChecks": [],
        })
    newly_verified = 0

    for item in leads_to_check:
        vacancy, review = evaluate_lead(item)
        review_entries.append(review)
        if vacancy:
            quality_ok, quality_reason = publication_record_quality(vacancy, require_evidence=True)
            if not quality_ok:
                review["status"] = "pending_review"
                review["reason"] = "Official notice matched, but publication data-quality checks failed: " + quality_reason
                vacancy = None
            else:
                existing = verified_by_id.get(vacancy["id"])
                if existing:
                    if str(existing.get("verificationMethod") or "").lower().startswith("manual"):
                        vacancy = {**vacancy, **existing}
                    vacancy["verifiedAt"] = existing.get("verifiedAt") or vacancy["verifiedAt"]
                else:
                    newly_verified += 1
                verified_by_id[vacancy["id"]] = vacancy
        if review.get("status") == "pending_review" and review not in review_entries:
            review_entries.append(review)

    for item in queued_leads:
        review_entries.append(pending_review_entry(
            item,
            "Verification queue limit reached; this lead will be checked in a later run.",
            status="queued",
        ))

    # Keep previously verified records in the closed tab after their deadline;
    # never delete a formerly valid record solely because a source is unavailable.
    vacancies = sorted(
        verified_by_id.values(),
        key=lambda item: (item.get("applicationEnd", ""), item.get("title", "")),
        reverse=True,
    )
    generated = now_utc()
    review_by_id = {entry.get("id"): entry for entry in review_entries if entry.get("id")}
    review_entries = list(review_by_id.values())
    verified_run = {
        "checked_at": generated,
        "leads_checked": len(leads_to_check),
        "leads_with_candidates": len(candidate_leads),
        "leads_without_candidates": sum(
            not verification_candidates(item)
            and not review_by_id.get(item.get("id"), {}).get("candidateChecks")
            for item in leads_to_check
        ),
        "queued_not_checked": len(queued_leads),
        "newly_verified": newly_verified,
        "pending_review": sum(x["status"] == "pending_review" for x in review_entries),
        "rejected": sum(x["status"] == "rejected" for x in review_entries),
        "removed_by_data_quality_gate": quality_removed,
    }
    verified_output = {
        "version": 1,
        "generated_at": generated,
        "policy": "Published only after a matching official issuing-organisation notification or official district listing corroborates the recruitment, qualification and application closing date. Each record identifies whether it was checked automatically or manually. Aggregator-only claims are never treated as verification.",
        "verification_run": verified_run,
        "vacancies": vacancies,
    }
    REVIEW_FILE.write_text(json.dumps({
        "version": 1,
        "generated_at": generated,
        "summary": verified_run,
        "entries": review_entries,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    VERIFIED_FILE.write_text(json.dumps(verified_output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print("## Dheena's Compass — automated verification")
    print(f"- Candidate notices checked: **{len(leads_to_check)}**")
    print(f"- Official/aggregator recruitment leads with candidates: **{len(candidate_leads)}**")
    print(f"- Leads without candidate issuing links before recovery: **{len(no_candidate_leads)}**")
    print(f"- Newly verified: **{newly_verified}**")
    print(f"- Pending review: **{verified_run['pending_review']}**")
    print(f"- Rejected candidate groups: **{verified_run['rejected']}**")
    print(f"- Verified vacancies on home board: **{len(vacancies)}**")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
