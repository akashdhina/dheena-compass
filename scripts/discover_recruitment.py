#!/usr/bin/env python3
"""Discover official recruitment/examination notice links.

Discovery is not verification. This collector never invents vacancy details or
application status, never logs in, and never bypasses robots.txt or access controls.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from pathlib import Path
from urllib.parse import parse_qsl, urldefrag, urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
SOURCES_FILE = ROOT / "data" / "recruitment-sources.json"
OUTPUT_FILE = ROOT / "data" / "discovered-notices.json"
USER_AGENT = "DheenasCompassBot/1.0 (+https://dheena.in; public recruitment notice discovery)"
TIMEOUT = 12
MAX_RESPONSE_BYTES = 8 * 1024 * 1024
MAX_NOTICES = 5000
MAX_AGGREGATOR_DETAIL_PAGES = 10
REQUEST_DELAY_SECONDS = 0.6

MATCH_RE = re.compile(
    r"\b(recruitment|notification|advertisement|vacanc(?:y|ies)|vacant posts?|"
    r"applications? (?:are )?invited|invites? applications|application invited|"
    r"direct recruitment|filling up|appointment to the post|deputation basis|"
    r"exam(?:ination)?|tntet|posts? of|engagement|selection|admit card|hall ticket|"
    r"answer key|result|corrigendum|addendum|allotment|application|notice|"
    r"updated vacancies|scores? of|window notification)\b",
    re.IGNORECASE,
)
AGGREGATOR_HEADLINE_RE = re.compile(
    r"\b(recruitment|vacanc(?:y|ies)|notification|government jobs?|govt jobs?|"
    r"admit card|hall ticket|answer key|result|exam date|exam calendar|"
    r"merit list|selection list|cut.?off|score card|response sheet|"
    r"document verification|interview|syllabus)\b",
    re.IGNORECASE,
)
IBPS_NOTICE_RE = re.compile(
    r"\b(corrigendum|updated vacancies|scores? of|provisional allotment|"
    r"notification for common recruitment process|window notification|notice dated)\b",
    re.IGNORECASE,
)
EXCLUDE_RE = re.compile(
    r"\b(tender|procurement|quotation|auction|sitemap|privacy policy|"
    r"fraudulent websites|iso 9001|trade mark|trademark|caution notice|"
    r"non-genuine scores|standard operating procedure|normated standards|hindi version)\b",
    re.IGNORECASE,
)
INSTITUTIONAL_NOISE_RE = re.compile(
    r"\b(admissions?|e[- ]?sanad|e[- ]?governance|wi[- ]?fi|vision(?: 2030)?|mission|"
    r"conference|symposium|seminar|workshop|faculty development|student|hostel|library|"
    r"pension(?:er)?|alumni|convocation|scholarship|campus tour|registration portal|login)\b",
    re.I,
)
INSTITUTIONAL_RECRUITMENT_RE = re.compile(
    r"\b(recruitment|vacanc(?:y|ies)|applications? (?:are )?invited|invites? applications|"
    r"direct recruitment|appointment (?:to|of|for)|engagement (?:of|for|to)|"
    r"walk[- ]?in(?: interview)?|advertisement (?:for|no\.?|number)|"
    r"project (?:assistant|associate|fellow|staff|scientist|technical support)|"
    r"research (?:assistant|associate|fellow)|junior research fellow|senior research fellow|"
    r"guest faculty|guest lecturer|assistant professor|scientist|technical assistant|"
    r"field assistant|temporary (?:posts?|positions?|staff|faculty)|"
    r"contractual (?:posts?|positions?|staff|faculty))\b",
    re.I,
)


NOISE_TITLES = {
    "notifications", "notification", "view", "read more", "click here",
    "apply online", "home", "recruitment", "examination", "results", "result",
    "archives", "view all", "download", "more",
}
CORRECTION_RE = re.compile(r"\b(corrigendum|addendum|amendment|revised|revision)\b|திருத்த(?:ம்|ுவதற்கான)?", re.I)
RESULT_RE = re.compile(
    r"\b(result|merit list|selection list|selected candidates?|provisional allotment|allotment)\b", re.I
)
EXAM_UPDATE_RE = re.compile(
    r"\b(admit card|hall ticket|answer key|response sheet|scores? of|"
    r"exam(?:ination)? date|exam schedule|city intimation|skill test|"
    r"document verification|certificate verification)\b",
    re.I,
)
RECRUITMENT_RE = re.compile(
    r"\b(recruitment|vacanc(?:y|ies)|direct recruitment|posts? of|engagement to|"
    r"applications? (?:are )?invited|invites? applications|application invited|"
    r"common recruitment process|updated vacancies|window notification|"
    r"government jobs?|govt jobs?|job vacancies|jobs alert)\b",
    re.I,
)
EXAM_RE = re.compile(r"\b(exam(?:ination)?|tntet|eligibility test|annual planner)\b", re.I)
DATE_PREFIX_RE = re.compile(
    r"^(?P<day>\d{1,2})\s+(?P<month>Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"
    r"\s+(?P<year>\d{2,4})\b",
    re.IGNORECASE,
)
MONTHS = {name.lower(): number for number, name in enumerate(
    ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"), 1
)}

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-IN,en;q=0.9",
})
# Public recruitment sites are intermittently slow. Retry safe GET requests on
# transient network/server failures; never retry or bypass robots.txt denials.
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

_retry = Retry(
    total=3, connect=3, read=2, status=3,
    backoff_factor=0.6,
    status_forcelist=(429, 500, 502, 503, 504),
    allowed_methods=frozenset({"GET"}),
    respect_retry_after_header=True,
)
SESSION.mount("https://", HTTPAdapter(max_retries=_retry))
SESSION.mount("http://", HTTPAdapter(max_retries=_retry))
_robots_cache: dict[str, tuple[RobotFileParser | None, str]] = {}


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def official_host_root(host: str) -> str:
    host = (host or "").lower().strip(".")
    return host[4:] if host.startswith("www.") else host


def same_official_host(url: str, source_url: str) -> bool:
    host = official_host_root(urlparse(url).hostname or "")
    source_host = official_host_root(urlparse(source_url).hostname or "")
    return bool(host and source_host and (host == source_host or host.endswith("." + source_host)))


def robots_check(url: str) -> tuple[bool, str]:
    parsed = urlparse(url)
    root = f"{parsed.scheme}://{parsed.netloc}"
    if root not in _robots_cache:
        robots_url = root + "/robots.txt"
        parser = RobotFileParser()
        try:
            response = requests.get(
                robots_url,
                headers={"User-Agent": USER_AGENT},
                timeout=(4, 6),
                allow_redirects=True,
            )
            if response.status_code in (401, 403):
                _robots_cache[root] = (None, f"robots.txt returned HTTP {response.status_code}")
            elif response.status_code == 404:
                parser.parse([])
                _robots_cache[root] = (parser, "robots.txt not found (404)")
            elif response.ok:
                parser.parse(response.text.splitlines())
                _robots_cache[root] = (parser, "robots.txt checked")
            else:
                _robots_cache[root] = (None, f"robots.txt returned HTTP {response.status_code}")
        except requests.RequestException as exc:
            _robots_cache[root] = (None, f"robots.txt check failed: {type(exc).__name__}")

    parser, note = _robots_cache[root]
    if parser is None:
        return False, note
    allowed = parser.can_fetch(USER_AGENT, url)
    return allowed, note if allowed else "disallowed by robots.txt"


def fetch_page(url: str) -> tuple[str, str]:
    response = SESSION.get(url, timeout=TIMEOUT, allow_redirects=True, stream=True)
    response.raise_for_status()
    content_type = response.headers.get("Content-Type", "").lower()
    if "html" not in content_type and "xhtml" not in content_type:
        raise ValueError(f"non-HTML response ({content_type or 'unknown content type'})")
    chunks = []
    total = 0
    for chunk in response.iter_content(chunk_size=65536):
        if not chunk:
            continue
        total += len(chunk)
        if total > MAX_RESPONSE_BYTES:
            raise ValueError("response exceeded 8 MiB safety limit")
        chunks.append(chunk)
    body = b"".join(chunks).decode(response.encoding or "utf-8", errors="replace")
    return body, response.url


def parse_date_value(value: str) -> str | None:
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
    textual = re.search(
        r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?[,]?\s+(\d{4})\b",
        value, re.I,
    )
    if textual:
        day_text, month_name, year_text = textual.groups()
        try:
            return date(int(year_text), MONTHS[month_name[:3].lower()], int(day_text)).isoformat()
        except ValueError:
            return None
    textual = re.search(
        r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?[,]?\s+(\d{4})\b",
        value, re.I,
    )
    if textual:
        month_name, day_text, year_text = textual.groups()
        try:
            return date(int(year_text), MONTHS[month_name[:3].lower()], int(day_text)).isoformat()
        except ValueError:
            return None
    return None


def labeled_date(context: str, label_pattern: str) -> str | None:
    date_token = (
        r"(20\d{2}-\d{1,2}-\d{1,2}|"
        r"\d{1,2}\s*[./-]\s*\d{1,2}\s*[./-]\s*\d{4}|"
        r"\d{1,2}(?:st|nd|rd|th)?\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?[,]?\s+\d{4}|"
        r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2}(?:st|nd|rd|th)?[,]?\s+\d{4})"
    )
    match = re.search(rf"(?:{label_pattern})\s*:?[ ]*{date_token}", context, re.IGNORECASE)
    return parse_date_value(match.group(1)) if match else None


def row_context(anchor, source_id: str) -> tuple[str, str]:
    linked_title = clean_text(anchor.get_text(" ", strip=True))
    row = anchor.find_parent("tr")

    institutional_sources = {
        "tn-state-archaeology-recruitment", "tnjfu-careers",
        "cmrl-job-notifications", "anna-university-recruitments",
        "nlc-current-openings", "bharathidasan-university-opportunities",
        "university-of-madras-appointments", "tanuvas-vacancies",
        "sbi-current-openings", "tnpdcl-recruitment",
        "iitm-icsr-careers", "nitt-job-opportunities", "iimtrichy-careers", "aiims-madurai-vacancies", "tn-coop-srb-notifications", "hpcl-job-openings", "ntpc-jobs", "iocl-job-openings", "bhel-careers",
        "csir-cecri-opportunities", "csir-clri-careers", "icmr-nie-careers", "indian-bank-careers", "canara-bank-recruitment", "union-bank-recruitment", "rbi-vacancies", "bank-of-baroda-opportunities", "uco-bank-job-opportunities", "tnpl-work-with-us",
    }
    if source_id in institutional_sources:
        if row:
            raw_cells = [clean_text(cell.get_text(" ", strip=True)) for cell in row.find_all(["td", "th"], recursive=False)]
            table = row.find_parent("table")
            header_row = table.find("tr") if table else None
            headers = [clean_text(cell.get_text(" ", strip=True)).lower() for cell in header_row.find_all(["th", "td"], recursive=False)] if header_row else []
            title = ""
            if source_id == "cmrl-job-notifications":
                post_index = next((i for i, value in enumerate(headers) if "post name" in value), None)
                if post_index is not None and post_index < len(raw_cells):
                    title = raw_cells[post_index]
            if not title:
                title = next((cell for cell in raw_cells if len(cell) >= 8 and any(
                    term in cell.lower() for term in ("recruitment", "post", "assistant", "manager", "engineer", "scientist", "research", "technician", "staff", "intern", "vacancy", "project associate", "field worker", "walk-in", "interview", "associate", "fellow", "medical", "faculty", "executive")
                )), "")
            context_parts = []
            for index, cell in enumerate(raw_cells):
                if not cell:
                    continue
                label = headers[index].title() if index < len(headers) and headers[index] else "Column " + str(index + 1)
                context_parts.append(label + ": " + cell)
            context_parts.extend(clean_text(a.get_text(" ", strip=True)) for a in row.select("a[href]"))
            context = clean_text(" | ".join(context_parts))
            if title and any(term in context.lower() for term in ("last date", "end date", "application", "recruitment", "contractual", "notification", "vacancy")):
                return title, context[:1400]

        for node in anchor.parents:
            if getattr(node, "name", None) not in {"div", "li", "article", "section"}:
                continue
            context = clean_text(node.get_text(" ", strip=True))
            if len(context) > 1800:
                break
            if not (45 <= len(context) <= 1800):
                continue
            if not any(term in context.lower() for term in ("last date", "closing date", "due date", "deadline", "cut-off", "apply on or before", "applications invited", "contractual", "vacancy", "posts")):
                continue
            title = ""
            for heading in node.find_all(["h2", "h3", "h4", "h5"]):
                candidate = clean_text(heading.get_text(" ", strip=True))
                if len(candidate) >= 8 and candidate.lower() not in {"current openings", "recruitment directory", "career notices"}:
                    title = candidate
                    break
            if title:
                return title, context[:1400]

    if source_id.startswith("agg-tamilanjobs-"):
        for node in anchor.parents:
            if getattr(node, "name", None) not in {"div", "li", "article", "section"}:
                continue
            context = clean_text(node.get_text(" ", strip=True))
            if not (25 <= len(context) <= 1600):
                continue
            title = ""
            for heading in node.find_all(["h2", "h3", "h4", "h5"]):
                candidate = clean_text(heading.get_text(" ", strip=True))
                if len(candidate) > 10 and AGGREGATOR_HEADLINE_RE.search(candidate):
                    title = candidate
                    break
            if not title and len(linked_title) > 10 and AGGREGATOR_HEADLINE_RE.search(linked_title):
                title = linked_title
            if title:
                return title, context[:900]

    if row:
        raw_cells = [
            clean_text(cell.get_text(" ", strip=True))
            for cell in row.find_all(["td", "th"], recursive=False)
        ]

        if source_id == "isro-current-opportunities" and raw_cells:
            table = row.find_parent("table")
            header_row = table.find("tr") if table else None
            headers = [
                clean_text(cell.get_text(" ", strip=True)).lower()
                for cell in header_row.find_all(["th", "td"], recursive=False)
            ] if header_row else []
            post_index = next((i for i, name in enumerate(headers) if name == "post"), None)
            title = raw_cells[post_index] if post_index is not None and post_index < len(raw_cells) else ""
            if not title:
                title = next((cell for cell in raw_cells if len(cell) > 12 and MATCH_RE.search(cell)), linked_title)
            context_parts = []
            for index, cell in enumerate(raw_cells):
                if not cell:
                    continue
                label = headers[index].title() if index < len(headers) and headers[index] else f"Column {index + 1}"
                context_parts.append(f"{label}: {cell}")
            return clean_text(title), clean_text(" | ".join(context_parts))[:900]

        cells = [cell for cell in raw_cells if cell]
        context = clean_text(" | ".join(cells))
        if source_id.startswith("agg-") and raw_cells:
            table = row.find_parent("table")
            header_row = None
            if table:
                thead = table.find("thead")
                if thead:
                    header_row = thead.find("tr")
                if header_row is None:
                    for candidate_row in table.find_all("tr"):
                        if candidate_row.find("th"):
                            header_row = candidate_row
                            break
            headers = [
                clean_text(cell.get_text(" ", strip=True))
                for cell in header_row.find_all(["th", "td"], recursive=False)
            ] if header_row else []
            if headers and len(headers) == len(raw_cells):
                context = clean_text(" | ".join(
                    f"{headers[index] or 'Column ' + str(index + 1)}: {cell}"
                    for index, cell in enumerate(raw_cells) if cell
                ))
        if 0 < len(context) <= 900:
            if len(linked_title) < 10 or linked_title.lower() in NOISE_TITLES:
                candidate = next((cell for cell in cells if len(cell) > 12 and MATCH_RE.search(cell)), "")
                return candidate or linked_title, context
            return linked_title, context

    # India Post, MHA and DRDO put the title and date fields in cards,
    # while the clickable control may be only "View" or "Download".
    if source_id in {"indiapost-recruitments", "mha-vacancies", "drdo-vacancies"}:
        for node in anchor.parents:
            if getattr(node, "name", None) not in {"div", "li", "article", "section"}:
                continue
            context = clean_text(node.get_text(" ", strip=True))
            if not (25 <= len(context) <= 1200):
                continue
            if not re.search(r"\b(Published Date|Published|Publish Date|Last Date|Opening Date|Start Date|End Date)\b", context, re.I):
                continue

            title = ""
            for heading in node.find_all(["h2", "h3", "h4", "h5"]):
                candidate = clean_text(heading.get_text(" ", strip=True))
                if len(candidate) > 10 and MATCH_RE.search(candidate):
                    title = candidate
                    break
            if not title:
                prefix = re.split(
                    r"\b(?:Published Date|Published|Publish Date|Last Date|Opening Date|Start Date|End Date|Type/Size|View|Download)\b",
                    context,
                    maxsplit=1,
                    flags=re.IGNORECASE,
                )[0]
                title = re.sub(r"^(?:Title\s*:\s*)", "", prefix, flags=re.IGNORECASE).strip(" :|-")
                words = title.split()
                if len(words) >= 8 and len(words) % 2 == 0:
                    midpoint = len(words) // 2
                    if words[:midpoint] == words[midpoint:]:
                        title = " ".join(words[:midpoint])
            if len(title) > 10 and (MATCH_RE.search(title) or source_id == "isro-current-opportunities"):
                return clean_text(title), context[:900]

    if len(linked_title) >= 10 and linked_title.lower() not in NOISE_TITLES:
        for node in anchor.parents:
            if getattr(node, "name", None) in {"li", "article", "p"}:
                context = clean_text(node.get_text(" ", strip=True))
                if 0 < len(context) <= 350:
                    return linked_title, context
    return linked_title, linked_title


def notice_date_from_title(title: str) -> str | None:
    match = DATE_PREFIX_RE.match(title)
    if not match:
        return None
    day = int(match.group("day"))
    month = MONTHS[match.group("month").lower()]
    year = int(match.group("year"))
    if year < 100:
        year += 2000
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def extract_source_dates(context: str) -> dict:
    return {
        "source_published_date": labeled_date(context, r"Published Date|Publish Date|Published|Issued Date"),
        "source_opening_date": labeled_date(context, r"Opening Date|Start Date|Appl[.]?[ ]*Start Date|Application Start Date"),
        "source_last_date": labeled_date(context, r"Last Date of Submission|Last Date|End Date|Appl[.]?[ ]*End Date|Application End Date|Application Cut-Off Date|Cut-Off Date"),
    }


def extract_isro_table_rows(html: str, source: dict, page_url: str, detected_at: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    found = {}

    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        if len(rows) < 2:
            continue

        header_position = None
        headers = []
        post_index = None
        for row_position, row in enumerate(rows):
            candidate_headers = [
                clean_text(cell.get_text(" ", strip=True)).lower()
                for cell in row.find_all(["th", "td"], recursive=False)
            ]
            candidate_post_index = next(
                (i for i, value in enumerate(candidate_headers) if value == "post"),
                None,
            )
            if candidate_post_index is not None:
                header_position = row_position
                headers = candidate_headers
                post_index = candidate_post_index
                break

        if header_position is None or post_index is None:
            continue

        ad_index = next((i for i, value in enumerate(headers) if "advertisement number" in value), None)
        opening_index = next((i for i, value in enumerate(headers) if "opening date" in value), None)
        closing_index = next((i for i, value in enumerate(headers) if "last date" in value), None)
        location_index = next((i for i, value in enumerate(headers) if value == "location"), None)

        for row in rows[header_position + 1:]:
            cells = [
                clean_text(cell.get_text(" ", strip=True))
                for cell in row.find_all(["td", "th"], recursive=False)
            ]
            if post_index >= len(cells):
                continue
            title = cells[post_index]
            if len(title) < 10 or title.lower() in NOISE_TITLES:
                continue

            def value_at(index):
                return cells[index] if index is not None and index < len(cells) else ""

            advertisement = value_at(ad_index)
            location = value_at(location_index)
            opening = parse_date_value(value_at(opening_index))
            closing = parse_date_value(value_at(closing_index))
            context_parts = []
            for index, value in enumerate(cells):
                if not value:
                    continue
                label = headers[index].title() if index < len(headers) else f"Column {index + 1}"
                context_parts.append(f"{label}: {value}")
            if location:
                context_parts.insert(0, f"Centre: {location}")
            context = clean_text(" | ".join(context_parts))[:900]

            detail_url = page_url
            for anchor in row.select("a[href]"):
                candidate = urldefrag(urljoin(page_url, anchor.get("href", "").strip()))[0]
                if urlparse(candidate).scheme in ("http", "https") and same_official_host(candidate, source["url"]):
                    detail_url = candidate
                    break

            identity = f"{advertisement}|{title}|{location}" if advertisement else f"{title}|{location}"
            notice_id = stable_id(source["id"], page_url + "#" + identity)
            found[notice_id] = {
                "id": notice_id,
                "title": title[:240],
                "notice_type": "Recruitment notice",
                "source_id": source["id"],
                "source_name": source["name"],
                "region": source.get("region", "All India"),
                "official_url": detail_url,
                "source_page": page_url,
                "source_context": context,
                "notice_date": opening,
                "source_published_date": None,
                "source_opening_date": opening,
                "source_last_date": closing,
                "detected_at": detected_at,
                "verification_status": "unverified",
            }

    return list(found.values())


def extract_indiapost_cards(html: str, source: dict, page_url: str, detected_at: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    found = {}

    for node in soup.find_all(["div", "li", "article", "section"]):
        context = clean_text(node.get_text(" ", strip=True))
        if not (25 <= len(context) <= 1600):
            continue
        if not re.search(r"\bPublished\s*:?\s*", context, re.I):
            continue

        source_dates = extract_source_dates(context)
        published = source_dates["source_published_date"]
        if not published:
            continue

        title = ""
        for heading in node.find_all(["h2", "h3", "h4", "h5"]):
            candidate = clean_text(heading.get_text(" ", strip=True))
            if len(candidate) > 10:
                title = candidate
                break

        if not title:
            title_match = re.search(
                r"\bTitle\s*:?\s*(.*?)\s+\bPublished\s*:?",
                context,
                re.IGNORECASE,
            )
            if title_match:
                title = clean_text(title_match.group(1))

        title = re.sub(r"\s+English Version$", "", title, flags=re.I).strip()
        if not title or len(title) < 10 or not is_relevant_notice(source["id"], title):
            continue
        if re.search(r"Hindi Version", title, re.I):
            continue

        official_url = page_url
        for anchor in node.select("a[href]"):
            candidate = urldefrag(urljoin(page_url, anchor.get("href", "").strip()))[0]
            if urlparse(candidate).scheme in ("http", "https") and same_official_host(candidate, source["url"]):
                official_url = candidate
                break

        identity = f"{title}|{published}"
        notice_id = stable_id(source["id"], official_url + "#" + identity)
        found[notice_id] = {
            "id": notice_id,
            "title": title[:240],
            "notice_type": classify_notice(title, source["id"], context),
            "source_id": source["id"],
            "source_name": source["name"],
            "region": source.get("region", "India"),
            "official_url": official_url,
            "source_page": page_url,
            "source_context": context[:900],
            "notice_date": published,
            **source_dates,
            "detected_at": detected_at,
            "verification_status": "unverified",
        }

    return list(found.values())


def is_relevant_notice(source_id: str, title: str) -> bool:
    if not title or EXCLUDE_RE.search(title):
        return False
    if source_id.startswith("tn-district-"):
        return bool(re.search(
            r"\b(recruitment|vacanc(?:y|ies)|applications? (?:are )?invited|"
            r"invites? applications|post for which applications|engagement of|"
            r"direct recruitment|support person|case worker|social worker|"
            r"walk[- ]?in(?:[- ]interview)?|project (?:staff|associate|assistant|fellow|technical support)|"
            r"temporary (?:staff|posts?|positions?)|contract(?:ual)? (?:staff|posts?|positions?)|"
            r"appointment of|hiring|engagement for|filling up|technical assistant|"
            r"research assistant|field worker)\b",
            title, re.I,
        ))
    # Structured career cards sometimes use only a post title rather than a
    # generic "recruitment" headline. Keep narrowly-scoped source exceptions.
    if source_id == "cmrl-job-notifications" and re.search(r"\\b(?:DGM|DM|AM)\\b", title, re.I) and "/" in title:
        return True
    if source_id == "tnjfu-careers" and re.search(
        r"\\b(manager|officer|assistant|associate|technician|scientist|fellow|faculty|professor|intern)\\b",
        title, re.I,
    ) and re.search(r"\\b(contractual|temporary|project|post|posts|walk[- ]?in|interview|recruitment)\\b", title, re.I):
        return True

    if source_id in {
        "tn-state-archaeology-recruitment", "tnjfu-careers",
        "cmrl-job-notifications", "anna-university-recruitments",
        "nlc-current-openings", "bharathidasan-university-opportunities",
        "university-of-madras-appointments", "tanuvas-vacancies",
        "sbi-current-openings", "tnpdcl-recruitment",
        "iitm-icsr-careers", "nitt-job-opportunities", "iimtrichy-careers", "aiims-madurai-vacancies", "tn-coop-srb-notifications", "hpcl-job-openings", "ntpc-jobs", "iocl-job-openings", "bhel-careers",
        "csir-cecri-opportunities", "csir-clri-careers", "icmr-nie-careers", "indian-bank-careers", "canara-bank-recruitment", "union-bank-recruitment", "rbi-vacancies", "bank-of-baroda-opportunities", "uco-bank-job-opportunities", "tnpl-work-with-us",
    }:
        if INSTITUTIONAL_NOISE_RE.search(title):
            return False
        return bool(INSTITUTIONAL_RECRUITMENT_RE.search(title))
    if source_id in {"isro-current-opportunities", "drdo-vacancies"}:
        return len(title) > 10
    if not MATCH_RE.search(title):
        return False
    if source_id.startswith("agg-") and not AGGREGATOR_HEADLINE_RE.search(title):
        return False
    if source_id.startswith("ibps-"):
        return bool(IBPS_NOTICE_RE.search(title))
    return True


def classify_notice(title: str, source_id: str = "", context: str = "") -> str:
    searchable = " ".join((title or "", context or ""))
    if CORRECTION_RE.search(searchable):
        return "Correction / addendum"
    if RESULT_RE.search(searchable):
        return "Result / selection update"
    if EXAM_UPDATE_RE.search(searchable):
        return "Exam-stage update"
    if (
        RECRUITMENT_RE.search(searchable)
        or source_id in {
            "isro-current-opportunities", "indiapost-recruitments", "mha-vacancies", "drdo-vacancies"
        }
        or source_id.startswith("tn-district-")
        or source_id in {
            "tn-state-archaeology-recruitment", "tnjfu-careers",
            "cmrl-job-notifications", "anna-university-recruitments",
            "nlc-current-openings", "bharathidasan-university-opportunities",
            "university-of-madras-appointments", "tanuvas-vacancies",
        "sbi-current-openings", "tnpdcl-recruitment",
        "iitm-icsr-careers", "nitt-job-opportunities", "iimtrichy-careers", "aiims-madurai-vacancies", "tn-coop-srb-notifications", "hpcl-job-openings", "ntpc-jobs", "iocl-job-openings", "bhel-careers",
        "csir-cecri-opportunities", "csir-clri-careers", "icmr-nie-careers", "indian-bank-careers", "canara-bank-recruitment", "union-bank-recruitment", "rbi-vacancies", "bank-of-baroda-opportunities", "uco-bank-job-opportunities", "tnpl-work-with-us",
        }
        or (
            source_id.startswith("agg-tamilanguide")
            and re.search(r"வேலைவாய்ப்பு|வேலை|காலி இடங்கள்|கல்வி தகுதி", searchable)
        )
    ):
        return "Recruitment notice"
    if EXAM_RE.search(searchable):
        return "Examination notice"
    return "Official notice"



TN_DISTRICT_RE = re.compile(
    r"\b(ariyalur|chengalpattu|chennai|coimbatore|cuddalore|dharmapuri|"
    r"dindigul|erode|kallakurichi|kancheepuram|kanchipuram|karur|krishnagiri|"
    r"madurai|mayiladuthurai|nagapattinam|namakkal|nilgiris|ooty|perambalur|"
    r"pudukkottai|ramanathapuram|ranipet|salem|sivaganga|tenkasi|thanjavur|"
    r"theni|thoothukudi|tuticorin|tiruchirappalli|trichy|tirunelveli|tiruppur|"
    r"tiruvallur|tiruvannamalai|tiruvarur|vellore|viluppuram|virudhunagar|"
    r"madras|kalpakkam)\b|தமிழ்நாடு|தமிழக|விருதுநகர்|தூத்துக்குடி|கோயம்புத்தூர்|"
    r"திருப்பூர்|சென்னை|மதுரை|நெய்வேலி",
    re.I,
)
TN_SCOPE_RE = re.compile(
    r"\b(tamil\s*nadu|tamilnadu|tnpsc|tn trb|tnrd|tamil nadu government|"
    r"tamil nadu state|madras high court|tn health|tn forest department)\b|தமிழ்நாடு|தமிழக அரசு",
    re.I,
)
NATIONAL_SCOPE_RE = re.compile(
    r"\b(all india|central government|central govt|pan india|national level|"
    r"crpf|capf|bsf|cisf|itbp|ssb|sebi|nabard|upsc|ssc|ibps|rrb|railway recruitment|"
    r"indian army|indian navy|indian air force|indian coast guard|"
    r"tata memorial|barc|npcil|isro|drdo|esic|pfrda|lic housing finance|"
    r"union bank|bank of baroda|bank of india|oil india|bharat electronics|"
    r"hindustan aeronautics|nml|national metallurgical|cpri|cpcb|pgimer)\b|மத்திய அரசு",
    re.I,
)
OTHER_STATE_RE = re.compile(
    r"\b(west bengal|wbprb|uttar pradesh|uppsc|upsssc|bihar|rajasthan|"
    r"madhya pradesh|gujarat|maharashtra|odisha|orissa|karnataka|kerala|"
    r"andhra pradesh|telangana|punjab|haryana|himachal pradesh|"
    r"uttarakhand|jharkhand|assam|manipur|meghalaya|mizoram|nagaland|"
    r"tripura|goa|sikkim|chhattisgarh|jammu and kashmir|ladakh|delhi|"
    r"puducherry)\b",
    re.I,
)


def infer_region(
    title: str,
    context: str = "",
    source_type: str = "official",
    fallback_region: str | None = None,
    source_url: str = "",
) -> str:
    """Infer region from the notice itself, never from an aggregator's feed scope."""
    if source_type != "aggregator":
        if fallback_region == "India":
            return "All India"
        return fallback_region or "Not specified"

    text = " ".join((title or "", context or "", source_url or ""))
    # Explicit Tamil Nadu employer/state and district references are specific.
    if TN_SCOPE_RE.search(text) or TN_DISTRICT_RE.search(text):
        return "Tamil Nadu"
    if NATIONAL_SCOPE_RE.search(text):
        return "All India"
    if OTHER_STATE_RE.search(text):
        return "Other state"
    return "Not specified"


def classify_discovery_item(item: dict) -> str:
    title = item.get("title", "")
    context = item.get("source_context", "")
    source_id = item.get("source_id", "")
    category = classify_notice(title, source_id, context)
    if (
        item.get("source_type") == "aggregator"
        and category == "Official notice"
        and (
            item.get("aggregator_vacancy_count")
            or item.get("aggregator_qualification")
            or item.get("source_last_date")
            or re.search(r"வேலைவாய்ப்பு|வேலை|காலி இடங்கள்|கல்வி தகுதி", context)
        )
    ):
        return "Recruitment notice"
    return category


def discovery_archive_state(item: dict, as_of: date) -> tuple[str, str | None]:
    """Archive expired leads from every source while retaining their records."""
    source_id = item.get("source_id", "")
    source_type = item.get("source_type", "official")
    last_date = item.get("source_last_date")

    if last_date:
        try:
            if date.fromisoformat(str(last_date)[:10]) < as_of:
                if source_id.startswith("tn-district-"):
                    return "archive", "Official district recruitment deadline has passed"
                if source_type == "aggregator":
                    return "archive", "Aggregator-listed deadline has passed"
                return "archive", "Official source deadline has passed"
        except ValueError:
            pass

    if source_id.startswith("tn-district-"):
        return "recent", None
    if source_type != "aggregator":
        return "recent", None

    title_years = [int(value) for value in re.findall(r"\b(20\d{2})\b", item.get("title", ""))]
    old_years = [year for year in title_years if year < as_of.year]
    if old_years:
        return "archive", f"Recruitment year {min(old_years)}"

    published = item.get("article_published_at") or item.get("source_published_date")
    if published:
        try:
            published_date = datetime.fromisoformat(str(published).replace("Z", "+00:00")).date()
            if published_date < as_of - timedelta(days=365):
                return "archive", "Source publication date is over one year old"
        except (TypeError, ValueError):
            pass
    return "recent", None

def normalize_discovery_item(item: dict, as_of: date) -> None:
    item["notice_type"] = classify_discovery_item(item)
    item["region"] = infer_region(
        item.get("title", ""),
        item.get("source_context", ""),
        item.get("source_type", "official"),
        item.get("region"),
        item.get("source_article_url") or item.get("official_url") or "",
    )
    status, reason = discovery_archive_state(item, as_of)
    item["discovery_status"] = status
    if reason:
        item["archive_reason"] = reason
    else:
        item.pop("archive_reason", None)



DUPLICATE_SLUG_STOPWORDS = {
    "recruitment", "recruit", "notification", "notifications", "vacancy", "vacancies",
    "job", "jobs", "government", "govt", "latest", "apply", "online", "form",
    "posts", "post", "announced", "announcement", "official", "opening",
    "career", "careers", "employment", "opportunity", "opportunities",
    "2020", "2021", "2022", "2023", "2024", "2025", "2026", "2027", "2028", "2029",
    "tamil", "nadu", "india", "the", "for", "and", "of", "in", "at", "to",
}


def canonical_notice_identity(item: dict) -> tuple[str, ...]:
    """Use the aggregator article slug as a language-neutral notice identity.

    Tamil and English Telegram titles can differ while both link to an English
    article slug. Strip generic recruitment wording and year suffixes, but keep
    employer, district and role tokens to avoid merging unrelated posts.
    """
    article_url = item.get("source_article_url") or item.get("official_url") or ""
    slug = urlparse(article_url).path.rstrip("/").split("/")[-1].lower()
    slug = slug.replace("district-health-services", "dhs")
    slug = slug.replace("district-health-department", "dhs")
    slug = slug.replace("health-department", "dhs")
    slug = slug.replace("tamil-nadu-public-service-commission", "tnpsc")
    tokens = re.findall(r"[a-z]+|[0-9]+[a-z]*", slug)
    meaningful_tokens = set()
    numbered_exam_terms = {"group", "class", "level", "grade", "phase", "paper", "stage", "tier", "part", "series"}
    for index, token in enumerate(tokens):
        if token in DUPLICATE_SLUG_STOPWORDS:
            continue
        if token.isdigit():
            # Strip calendar years and vacancy counts, but keep identifiers such as Group 2/4.
            previous = tokens[index - 1] if index else ""
            if len(token) == 4 and token.startswith(("19", "20")):
                continue
            if previous not in numbered_exam_terms:
                continue
        elif len(token) < 2:
            continue
        meaningful_tokens.add(token)
    meaningful = sorted(meaningful_tokens)
    return tuple(meaningful) if len(meaningful) >= 2 else ()


def _listing_snapshot(item: dict) -> dict:
    return {
        "source_id": item.get("source_id"),
        "source_name": item.get("source_name"),
        "title": item.get("title"),
        "source_article_url": item.get("source_article_url"),
        "vacancy_count": item.get("aggregator_vacancy_count"),
        "qualification": item.get("aggregator_qualification"),
        "last_date": item.get("source_last_date"),
        "article_published_at": item.get("article_published_at"),
        "candidate_issuing_links": item.get("candidate_issuing_links", []),
    }


def _notice_detail_score(item: dict) -> tuple[int, int, str]:
    populated = sum(bool(item.get(key)) for key in (
        "aggregator_vacancy_count", "aggregator_qualification",
        "source_last_date", "article_published_at",
    ))
    title_is_english = bool(re.search(r"[A-Za-z]", item.get("title", "")))
    return populated, int(title_is_english), item.get("article_published_at") or ""


def deduplicate_discovery_notices(notices: list[dict]) -> list[dict]:
    """Collapse language/source variants into one card while retaining provenance.

    Merge only aggregator recruitment leads with the same normalized article
    slug identity, compatible region and compatible deadline. Distinct role
    slugs or conflicting deadlines remain separate records.
    """
    groups: list[list[dict]] = []
    group_keys: list[tuple[tuple[str, ...], str, str | None]] = []

    for item in notices:
        identity = canonical_notice_identity(item)
        if item.get("source_type") != "aggregator" or not identity:
            groups.append([item])
            group_keys.append(((), "", "", None))
            continue

        region = item.get("region") or "Not specified"
        deadline = item.get("source_last_date")
        match_index = None
        for index, (known_identity, known_type, known_region, known_deadline) in enumerate(group_keys):
            if known_identity != identity or known_type != item.get("notice_type"):
                continue
            if not groups[index] or groups[index][0].get("source_type") != "aggregator":
                continue
            if known_region != region and "Not specified" not in {known_region, region}:
                continue
            if known_deadline and deadline and known_deadline != deadline:
                continue
            match_index = index
            break

        if match_index is None:
            groups.append([item])
            group_keys.append((identity, item.get("notice_type", ""), region, deadline))
        else:
            groups[match_index].append(item)
            old_identity, old_type, old_region, old_deadline = group_keys[match_index]
            group_keys[match_index] = (
                old_identity,
                old_type,
                region if old_region == "Not specified" else old_region,
                old_deadline or deadline,
            )

    output = []
    for group in groups:
        if len(group) == 1:
            output.append(group[0])
            continue

        ordered = sorted(group, key=_notice_detail_score, reverse=True)
        primary = dict(ordered[0])
        all_listings = [_listing_snapshot(item) for item in ordered]
        candidate_links = {}
        for item in ordered:
            for candidate in item.get("candidate_issuing_links") or []:
                candidate_url = candidate.get("url")
                if candidate_url:
                    candidate_links[candidate_url] = candidate
        if candidate_links:
            primary["candidate_issuing_links"] = list(candidate_links.values())[:24]
        primary["listing_count"] = len(ordered)
        primary["duplicate_listings"] = all_listings[1:]

        vacancy_values = []
        for listing in all_listings:
            value = listing.get("vacancy_count")
            if value and value not in vacancy_values:
                vacancy_values.append(value)
        if vacancy_values:
            primary["reported_vacancy_counts"] = vacancy_values

        qualification_values = []
        for listing in all_listings:
            value = clean_text(listing.get("qualification") or "")
            if value and value not in qualification_values:
                qualification_values.append(value)
        if qualification_values:
            primary["reported_qualifications"] = qualification_values

        deadline_values = []
        for listing in all_listings:
            value = listing.get("last_date")
            if value and value not in deadline_values:
                deadline_values.append(value)
        if deadline_values:
            primary["reported_last_dates"] = deadline_values

        output.append(primary)

    return output



def expand_duplicate_listings(stored: dict) -> list[dict]:
    """Restore previously combined variants before each scan/re-deduplication."""
    primary = dict(stored)
    variants = primary.pop("duplicate_listings", [])
    primary.pop("listing_count", None)
    for key in ("reported_vacancy_counts", "reported_qualifications", "reported_last_dates"):
        primary.pop(key, None)
    records = [primary]

    for variant in variants if isinstance(variants, list) else []:
        article_url = variant.get("source_article_url")
        source_id = variant.get("source_id")
        title = variant.get("title")
        if not article_url or not source_id or not title:
            continue
        restored = dict(primary)
        restored.update({
            "id": stable_id(source_id, article_url),
            "title": title,
            "source_id": source_id,
            "source_name": variant.get("source_name") or primary.get("source_name"),
            "source_type": "aggregator",
            "notice_type": primary.get("notice_type") or "Recruitment notice",
            "region": primary.get("region") or "Not specified",
            "official_url": None,
            "source_article_url": article_url,
            "source_context": "",
            "notice_date": None,
            "source_last_date": variant.get("last_date"),
            "aggregator_vacancy_count": variant.get("vacancy_count"),
            "aggregator_qualification": variant.get("qualification"),
            "article_published_at": variant.get("article_published_at"),
            "candidate_issuing_links": variant.get("candidate_issuing_links", []),
            "verification_status": "unverified",
        })
        records.append(restored)

    return records


def stable_id(source_id: str, url: str) -> str:
    digest = hashlib.sha256(f"{source_id}|{url}".encode("utf-8")).hexdigest()[:16]
    return f"{source_id}-{digest}"


def fetch_rss(url: str) -> tuple[bytes, str]:
    response = SESSION.get(url, timeout=TIMEOUT, allow_redirects=True, stream=True)
    response.raise_for_status()
    chunks = []
    total = 0
    for chunk in response.iter_content(chunk_size=65536):
        if not chunk:
            continue
        total += len(chunk)
        if total > MAX_RESPONSE_BYTES:
            raise ValueError("RSS response exceeded 8 MiB safety limit")
        chunks.append(chunk)
    return b"".join(chunks), response.url


def parse_feed_date(value: str) -> tuple[str | None, str | None]:
    value = clean_text(value)
    if not value:
        return None, None
    try:
        parsed = parsedate_to_datetime(value)
        return parsed.date().isoformat(), parsed.isoformat()
    except (TypeError, ValueError, OverflowError):
        pass
    parsed_date = parse_date_value(value)
    return parsed_date, value[:60] if value else None


def extract_rss_notices(xml_bytes: bytes, source: dict, feed_url: str, detected_at: str) -> list[dict]:
    root = ET.fromstring(xml_bytes)
    entries = root.findall(".//item")
    atom_ns = "{http://www.w3.org/2005/Atom}"
    if not entries:
        entries = root.findall(f".//{atom_ns}entry")

    notices = {}
    for entry in entries:
        title_node = entry.find("title")
        if title_node is None:
            title_node = entry.find(f"{atom_ns}title")
        title = clean_text(" ".join(title_node.itertext())) if title_node is not None else ""
        if not title or not is_relevant_notice(source["id"], title):
            continue

        link = ""
        link_node = entry.find("link")
        if link_node is not None:
            link = clean_text(link_node.text or link_node.get("href", ""))
        if not link:
            atom_link = entry.find(f"{atom_ns}link")
            if atom_link is not None:
                link = clean_text(atom_link.get("href", "") or atom_link.text or "")
        if not link:
            guid = entry.find("guid")
            if guid is not None and guid.get("isPermaLink", "true").lower() != "false":
                link = clean_text(guid.text or "")

        article_url = urldefrag(urljoin(feed_url, link))[0]
        parsed_url = urlparse(article_url)
        if parsed_url.scheme != "https" or not same_official_host(article_url, source["url"]):
            continue

        pub_node = entry.find("pubDate")
        if pub_node is None:
            pub_node = entry.find(f"{atom_ns}published")
        if pub_node is None:
            pub_node = entry.find(f"{atom_ns}updated")
        pub_value = clean_text(" ".join(pub_node.itertext())) if pub_node is not None else ""
        notice_date, published_at = parse_feed_date(pub_value)

        notice_id = stable_id(source["id"], article_url)
        notices[notice_id] = {
            "id": notice_id,
            "title": title[:240],
            "notice_type": classify_notice(title, source["id"], ""),
            "source_id": source["id"],
            "source_name": source["name"],
            "source_type": "aggregator",
            "region": infer_region(title, "", "aggregator", source.get("region"), article_url),
            "official_url": None,
            "source_article_url": article_url,
            "source_page": feed_url,
            "source_context": "",
            "notice_date": notice_date,
            "article_published_at": published_at,
            "detected_at": detected_at,
            "verification_status": "unverified",
        }

    return list(notices.values())


def extract_tamilanjobs_pagination(html: str, page_url: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    parsed_base = urlparse(page_url)
    candidates = []
    seen = {page_url}
    for anchor in soup.select("a[href]"):
        candidate = urldefrag(urljoin(page_url, anchor.get("href", "").strip()))[0]
        parsed = urlparse(candidate)
        if parsed.scheme != "https" or not same_official_host(candidate, page_url):
            continue
        if parsed.path.rstrip("/") != parsed_base.path.rstrip("/"):
            continue
        query = dict(parse_qsl(parsed.query))
        page_value = query.get("page")
        if not page_value or not page_value.isdigit():
            continue
        page_number = int(page_value)
        if page_number < 2 or page_number > 5 or candidate in seen:
            continue
        seen.add(candidate)
        candidates.append((page_number, candidate))
    return [url for _, url in sorted(candidates)[:3]]


TAMILANGUIDE_NON_JOB_ROW_RE = re.compile(
    r"\b(quiz|answer key|result|admit card|hall ticket|exam date|"
    r"syllabus|scholarship|admission|merit list|cut.?off)\b",
    re.IGNORECASE,
)


def extract_tamilanguide_tables(html: str, source: dict, page_url: str, detected_at: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    notices = {}

    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        if len(rows) < 2:
            continue

        header_index = None
        headers = []
        indexes = {}
        for row_index, row in enumerate(rows):
            candidate_headers = [
                clean_text(cell.get_text(" ", strip=True)).lower()
                for cell in row.find_all(["th", "td"], recursive=False)
            ]
            if not candidate_headers:
                continue
            joined = " | ".join(candidate_headers)
            if "qualification" in joined and "last date" in joined and (
                "post" in joined or "exam" in joined
            ):
                header_index = row_index
                headers = candidate_headers
                indexes = {
                    "organisation": next((i for i, value in enumerate(headers) if value in {"exam", "organisation", "organization", "employer"}), 0),
                    "vacancies": next((i for i, value in enumerate(headers) if value in {"post", "posts", "vacancy", "vacancies", "no. of posts"}), None),
                    "qualification": next((i for i, value in enumerate(headers) if "qualification" in value), None),
                    "last_date": next((i for i, value in enumerate(headers) if "last date" in value), None),
                    "link": next((i for i, value in enumerate(headers) if value == "link"), None),
                }
                break
        if header_index is None:
            continue

        for row in rows[header_index + 1:]:
            cells = [
                clean_text(cell.get_text(" ", strip=True))
                for cell in row.find_all(["td", "th"], recursive=False)
            ]
            if not cells or indexes["organisation"] >= len(cells):
                continue

            organisation = cells[indexes["organisation"]]
            if not organisation or organisation.lower() in {"exam", "post", "qualification", "last date"}:
                continue

            vacancy_count = cells[indexes["vacancies"]] if indexes["vacancies"] is not None and indexes["vacancies"] < len(cells) else ""
            qualification = cells[indexes["qualification"]] if indexes["qualification"] is not None and indexes["qualification"] < len(cells) else ""
            last_date_text = cells[indexes["last_date"]] if indexes["last_date"] is not None and indexes["last_date"] < len(cells) else ""
            last_date = parse_date_value(last_date_text)

            row_node = row
            anchors = row_node.select("a[href]")
            if not anchors:
                continue
            article_url = ""
            for anchor in anchors:
                candidate = urldefrag(urljoin(page_url, anchor.get("href", "").strip()))[0]
                if urlparse(candidate).scheme == "https" and same_official_host(candidate, source["url"]):
                    article_url = candidate
                    break
            if not article_url or article_url.rstrip("/") == page_url.rstrip("/"):
                continue
            if TAMILANGUIDE_NON_JOB_ROW_RE.search(
                " ".join((organisation, vacancy_count, qualification, article_url))
            ):
                continue

            context_parts = [
                f"Organisation: {organisation}",
            ]
            if vacancy_count:
                context_parts.append(f"Vacancies: {vacancy_count}")
            if qualification:
                context_parts.append(f"Qualification: {qualification}")
            if last_date_text:
                context_parts.append(f"Last Date: {last_date_text}")
            context = " | ".join(context_parts)

            vacancy_label = f"{vacancy_count} vacancies" if vacancy_count else "recruitment"
            title = f"{organisation} — {vacancy_label}"
            notice_id = stable_id(source["id"], article_url)
            notices[notice_id] = {
                "id": notice_id,
                "title": title[:240],
                "notice_type": "Recruitment notice",
                "source_id": source["id"],
                "source_name": source["name"],
                "source_type": "aggregator",
                "region": infer_region(title, context, "aggregator", source.get("region"), article_url),
                "official_url": None,
                "source_article_url": article_url,
                "source_page": page_url,
                "source_context": context[:500],
                "notice_date": None,
                "source_last_date": last_date,
                "aggregator_vacancy_count": vacancy_count or None,
                "aggregator_qualification": qualification or None,
                "detected_at": detected_at,
                "verification_status": "unverified",
            }

    return list(notices.values())


def extract_tn_district_notice_rows(html: str, source: dict, page_url: str, detected_at: str) -> list[dict]:
    """Extract recruitment rows from official Tamil Nadu district notice tables."""
    soup = BeautifulSoup(html, "html.parser")
    found = {}
    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        header_index, headers = None, []
        for index, row in enumerate(rows):
            candidate = [clean_text(cell.get_text(" ", strip=True)).lower() for cell in row.find_all(["th", "td"], recursive=False)]
            if any(value in {"title", "subject", "notice"} for value in candidate) and any("end date" in value or "last date" in value for value in candidate):
                header_index, headers = index, candidate
                break
        if header_index is None:
            continue
        title_index = next((i for i, value in enumerate(headers) if value in {"title", "subject", "notice"}), None)
        description_index = next((i for i, value in enumerate(headers) if "description" in value or "details" in value), None)
        start_index = next((i for i, value in enumerate(headers) if "start date" in value or "opening date" in value), None)
        end_index = next((i for i, value in enumerate(headers) if "end date" in value or "last date" in value), None)
        if title_index is None or end_index is None:
            continue
        for row in rows[header_index + 1:]:
            cells = [clean_text(cell.get_text(" ", strip=True)) for cell in row.find_all(["td", "th"], recursive=False)]
            if title_index >= len(cells):
                continue
            title = cells[title_index]
            if len(title) < 8 or not is_relevant_notice(source["id"], title):
                continue
            description = cells[description_index] if description_index is not None and description_index < len(cells) else ""
            opening = parse_date_value(cells[start_index]) if start_index is not None and start_index < len(cells) else None
            closing = parse_date_value(cells[end_index]) if end_index < len(cells) else None
            documents = []
            for anchor in row.select("a[href]"):
                candidate_url = urldefrag(urljoin(page_url, anchor.get("href", "").strip()))[0]
                parsed = urlparse(candidate_url)
                if parsed.scheme != "https" or not parsed.hostname or not looks_like_recruiter_host(parsed.hostname):
                    continue
                label = clean_text(anchor.get_text(" ", strip=True)) or "Official document"
                path_label = (label + " " + parsed.path).lower()
                if parsed.path.lower().endswith(".pdf") or re.search(r"\b(view|download|notification|application)\b", label, re.I):
                    if re.search(r"notification|advertisement|recruitment|advt", path_label, re.I):
                        rank = 0
                    elif re.search(r"\b(view|download)\b", label, re.I):
                        rank = 1
                    else:
                        rank = 2
                    if re.search(r"application|form|format|proforma", path_label):
                        rank += 5
                    documents.append({"url": candidate_url, "label": label[:120], "host": parsed.hostname, "rank": rank})
            documents.sort(key=lambda entry: (entry["rank"], entry["url"]))
            if not documents:
                continue
            context_parts = [f"Title: {title}"]
            if description:
                context_parts.append(f"Description: {description}")
            if opening:
                context_parts.append(f"Start Date: {opening}")
            if closing:
                context_parts.append(f"End Date: {closing}")
            context = clean_text(" | ".join(context_parts))
            identity = f"{title}|{opening or ''}|{closing or ''}"
            notice_id = stable_id(source["id"], page_url + "#" + identity)
            found[notice_id] = {
                "id": notice_id, "title": title[:240],
                "notice_type": classify_notice(title, source["id"], context),
                "source_id": source["id"], "source_name": source["name"],
                "source_type": "official", "region": "Tamil Nadu",
                "official_url": documents[0]["url"],
                "application_form_url": next((
                    entry["url"] for entry in documents
                    if re.search(r"application|form|proforma", (entry["label"] + " " + entry["url"]), re.I)
                ), None),
                "candidate_issuing_links": [
                    {"url": entry["url"], "label": entry["label"], "host": entry["host"], "verification_status": "unverified"}
                    for entry in documents[:8]
                ],
                "source_page": page_url, "source_context": context[:1200],
                "notice_date": opening, "source_published_date": None,
                "source_opening_date": opening, "source_last_date": closing,
                "detected_at": detected_at, "verification_status": "unverified",
            }
    return list(found.values())


def extract_notices(html: str, source: dict, page_url: str, detected_at: str) -> list[dict]:
    if source["id"].startswith("tn-district-"):
        return extract_tn_district_notice_rows(html, source, page_url, detected_at)
    if source["id"] == "agg-tamilanguide-telegram":
        return extract_tamilanguide_telegram(html, source, page_url, detected_at)
    if source["id"] in {"agg-tamilanguide-tn-jobs", "agg-tamilanguide-latest"}:
        return extract_tamilanguide_tables(html, source, page_url, detected_at)
    if source["id"] == "isro-current-opportunities":
        return extract_isro_table_rows(html, source, page_url, detected_at)
    if source["id"] == "indiapost-recruitments":
        return extract_indiapost_cards(html, source, page_url, detected_at)

    soup = BeautifulSoup(html, "html.parser")
    notices: dict[str, dict] = {}

    for anchor in soup.select("a[href]"):
        raw_href = anchor.get("href", "").strip()
        if not raw_href or raw_href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue

        if source["id"] in {
            "tn-state-archaeology-recruitment", "tnjfu-careers",
            "cmrl-job-notifications", "anna-university-recruitments",
            "nlc-current-openings", "bharathidasan-university-opportunities",
            "university-of-madras-appointments", "tanuvas-vacancies",
        "sbi-current-openings", "tnpdcl-recruitment",
        "iitm-icsr-careers", "nitt-job-opportunities", "iimtrichy-careers", "aiims-madurai-vacancies", "tn-coop-srb-notifications", "hpcl-job-openings", "ntpc-jobs", "iocl-job-openings", "bhel-careers",
        "csir-cecri-opportunities", "csir-clri-careers", "icmr-nie-careers", "indian-bank-careers", "canara-bank-recruitment", "union-bank-recruitment", "rbi-vacancies", "bank-of-baroda-opportunities", "uco-bank-job-opportunities", "tnpl-work-with-us",
        } and re.search(r"\b(apply\s*now|apply\s*online|online application|login|register)\b", clean_text(anchor.get_text(" ", strip=True)), re.I):
            continue
        absolute = urldefrag(urljoin(page_url, raw_href))[0]
        parsed = urlparse(absolute)
        if parsed.scheme not in ("http", "https") or not same_official_host(absolute, source["url"]):
            continue

        title, context = row_context(anchor, source["id"])
        title = clean_text(title)
        if len(title) < 10 or title.lower() in NOISE_TITLES:
            continue
        if not is_relevant_notice(source["id"], title):
            continue
        if absolute.rstrip("/") == page_url.rstrip("/"):
            continue

        source_dates = extract_source_dates(context)
        # India Post's page contains a navigation menu and a dated notice list.
        # Only retain card entries with an explicit source publication date.
        if source["id"] in {"indiapost-recruitments", "drdo-vacancies"}:
            if not source_dates["source_published_date"]:
                continue
        if re.search(r"Hindi Version", title, re.I):
            continue
        notice_id = stable_id(source["id"], absolute)
        notice_date = notice_date_from_title(title) or source_dates["source_published_date"] or source_dates["source_opening_date"]
        is_aggregator = source.get("source_type") == "aggregator"
        notices[notice_id] = {
            "id": notice_id,
            "title": title[:240],
            "notice_type": classify_notice(title, source["id"], context),
            "source_id": source["id"],
            "source_name": source["name"],
            "source_type": "aggregator" if is_aggregator else "official",
            "region": infer_region(title, context, "aggregator" if is_aggregator else "official", source.get("region"), absolute),
            "official_url": None if is_aggregator else absolute,
            "source_article_url": absolute if is_aggregator else None,
            "source_page": page_url,
            "source_context": context[:350],
            "notice_date": notice_date,
            **source_dates,
            "detected_at": detected_at,
            "verification_status": "unverified",
        }

    return list(notices.values())


AGGREGATOR_HOSTS = (
    "jagranjosh.com", "adda247.com", "sarkarijobs.com", "freejobalert.com", "tamilanjobs.com", "tamilanguide.in",
)
KNOWN_PUBLIC_RECRUITER_HOSTS = (
    "ibps.in", "sbi.co.in", "sbi.bank.in", "tnpdcl.org", "orientalinsurance.org.in",
    "licindia.in", "bharatpetroleum.com", "iocl.com", "ongcindia.com",
    "gailonline.com", "bel-india.in", "hal-india.co.in", "cochinshipyard.in",
    "nmdc.co.in", "ecil.co.in", "careerpower.in", "nlcindia.in", "chennaimetrorail.org",
    "cecri.res.in", "clri.org", "nie.gov.in", "indianbank.bank.in",
    "canarabank.bank.in", "unionbankofindia.bank.in", "rbi.org.in", "opportunities.rbi.org.in",
    "bankofbaroda.bank.in", "uco.bank.in", "tnpl.com",
    "nitt.edu", "annauniv.edu", "tncoopsrb.in", "hindustanpetroleum.com", "ntpc.co.in", "bhel.in",
)
CANDIDATE_LINK_RE = re.compile(
    r"\b(official|notification|advertisement|recruitment|career|careers|"
    r"vacancy|vacancies|apply|application|job|jobs|download|website|district|portal)\b",
    re.IGNORECASE,
)


def looks_like_recruiter_host(host: str) -> bool:
    host = official_host_root(host)
    return (
        host.endswith(".gov.in")
        or host.endswith(".nic.in")
        or host.endswith(".ac.in")
        or host.endswith(".edu.in")
        or any(host == item or host.endswith("." + item) for item in KNOWN_PUBLIC_RECRUITER_HOSTS)
    )


def extract_article_candidates(html: str, article_url: str) -> tuple[list[dict], str | None]:
    soup = BeautifulSoup(html, "html.parser")
    article_host = official_host_root(urlparse(article_url).hostname or "")
    candidates = {}

    for anchor in soup.select("a[href]"):
        raw_href = anchor.get("href", "").strip()
        if not raw_href or raw_href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue

        absolute = urldefrag(urljoin(article_url, raw_href))[0]
        parsed = urlparse(absolute)
        if parsed.scheme != "https" or not parsed.hostname:
            continue

        host = official_host_root(parsed.hostname)
        if host == article_host or any(host == item or host.endswith("." + item) for item in AGGREGATOR_HOSTS):
            continue
        if not looks_like_recruiter_host(host):
            continue

        label = clean_text(anchor.get_text(" ", strip=True)) or "External recruitment link"
        path_and_label = f"{parsed.path} {label}"
        if not CANDIDATE_LINK_RE.search(path_and_label) and not parsed.path.lower().endswith(".pdf"):
            continue

        candidates[absolute] = {
            "label": label[:100],
            "url": absolute,
            "host": host,
            "verification_status": "unverified",
        }

    published_at = None
    meta = soup.find("meta", attrs={"property": "article:published_time"})
    if meta and meta.get("content"):
        published_at = clean_text(meta["content"])[:60]
    if not published_at:
        meta = soup.find("meta", attrs={"name": "date"})
        if meta and meta.get("content"):
            published_at = clean_text(meta["content"])[:60]
    if not published_at:
        time_node = soup.find("time", attrs={"datetime": True})
        if time_node:
            published_at = clean_text(time_node.get("datetime", ""))[:60]

    return list(candidates.values())[:12], published_at



def telegram_text_and_anchors(node) -> tuple[str, list[tuple[int, int, object]]]:
    """Flatten Telegram rich text while preserving each anchor's text position."""
    parts: list[str] = []
    anchors: list[tuple[int, int, object]] = []
    offset = 0

    def append(value: str) -> None:
        nonlocal offset
        parts.append(value)
        offset += len(value)

    def walk(parent) -> None:
        for child in parent.children:
            if getattr(child, "name", None) is None:
                append(str(child))
            elif child.name == "br":
                append("\n")
            elif child.name == "a":
                label = clean_text(child.get_text(" ", strip=True))
                start = offset
                append(label)
                anchors.append((start, offset, child))
            else:
                walk(child)

    walk(node)
    return "".join(parts), anchors


def telegram_segment_ranges(text: str) -> list[tuple[int, int, str]]:
    ranges = []
    start = 0
    for match in re.finditer(r"(?m)^\s*(?:-{3,}|—{3,}|–{3,})\s*$", text):
        segment = text[start:match.start()]
        if segment.strip():
            ranges.append((start, match.start(), segment.strip()))
        start = match.end()
    segment = text[start:]
    if segment.strip():
        ranges.append((start, len(text), segment.strip()))
    return ranges


def telegram_candidate_links(
    page_url: str,
    segment_anchor_entries: list[tuple[int, int, object]],
    segment_index: int,
    article_anchor,
) -> list[dict]:
    article_entries = [
        (start, end, anchor)
        for start, end, anchor in segment_anchor_entries
        if same_official_host(
            urldefrag(urljoin(page_url, anchor.get("href", "").strip()))[0],
            "https://tamilanguide.in/",
        )
    ]
    # If a message section contains multiple TamilanGuide article links and no
    # reliable visual separator, the official links cannot safely be assigned.
    if len(article_entries) != 1 or article_entries[0][2] is not article_anchor:
        return []

    candidates = {}
    for _, _, anchor in segment_anchor_entries:
        if anchor is article_anchor:
            continue
        candidate_url = urldefrag(urljoin(page_url, anchor.get("href", "").strip()))[0]
        parsed = urlparse(candidate_url)
        host = parsed.hostname or ""
        if parsed.scheme != "https" or not looks_like_recruiter_host(host):
            continue
        if same_official_host(candidate_url, "https://tamilanguide.in/"):
            continue
        label = clean_text(anchor.get_text(" ", strip=True)) or "Official recruitment link"
        candidates[candidate_url] = {
            "label": label[:100],
            "url": candidate_url,
            "host": official_host_root(host),
            "verification_status": "unverified",
            "association": "same Telegram message segment as this job link",
        }
    return list(candidates.values())[:8]


def extract_tamilanguide_telegram(html: str, source: dict, page_url: str, detected_at: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    notices = {}

    for message in soup.select(".tgme_widget_message"):
        text_node = message.select_one(".tgme_widget_message_text")
        if not text_node:
            continue
        full_text, anchor_entries = telegram_text_and_anchors(text_node)
        if not full_text:
            continue

        segment_ranges = telegram_segment_ranges(full_text)
        for anchor_start, anchor_end, anchor in anchor_entries:
            article_url = urldefrag(urljoin(page_url, anchor.get("href", "").strip()))[0]
            if urlparse(article_url).scheme != "https" or not same_official_host(article_url, "https://tamilanguide.in/"):
                continue

            segment_index = next(
                (index for index, (start, end, _) in enumerate(segment_ranges) if start <= anchor_start <= end),
                -1,
            )
            if segment_index < 0:
                continue
            segment_start, segment_end, segment = segment_ranges[segment_index]
            parsed_path = urlparse(article_url).path.strip("/")
            slug_title = re.sub(r"[-_]+", " ", parsed_path.split("/")[-1]).strip().title()
            entries_for_segment = [
                entry for entry in anchor_entries
                if segment_start <= entry[0] <= segment_end
            ]

            lines = [clean_text(line) for line in segment.splitlines() if clean_text(line)]
            title = ""
            for line in lines:
                if re.search(r"(?:Recruitment|Notification|Government Jobs?|Govt Jobs?|Vacancies|வேலை|வேலைவாய்ப்பு)", line, re.I):
                    if not re.search(r"(?:காலி இடங்கள்|Vacancies|Qualification|கல்வி தகுதி|Last Date|இறுதி நாள்|Apply|விண்ணப்பிக்க)", line, re.I):
                        title = re.sub(r"^[✅•\-\s]+", "", line).strip()
                        break
            if not title:
                title = slug_title

            vacancy_match = re.search(
                r"(?:vacanc(?:y|ies)|காலி இடங்கள்)\s*[:：]\s*([\d,]+)",
                segment,
                re.IGNORECASE,
            )
            vacancy_count = vacancy_match.group(1).replace(",", "") if vacancy_match else None

            qualification_match = re.search(
                r"(?:qualification|கல்வி தகுதி)\s*[:：]\s*([^\n]+)",
                segment,
                re.IGNORECASE,
            )
            qualification = clean_text(qualification_match.group(1)) if qualification_match else None

            deadline_match = re.search(
                r"(?:last date|இறுதி நாள்)\s*[:：]\s*([^\n]+)",
                segment,
                re.IGNORECASE,
            )
            deadline_text = clean_text(deadline_match.group(1)) if deadline_match else ""
            deadline = parse_date_value(deadline_text) if deadline_text else None

            time_node = message.select_one(".tgme_widget_message_date time[datetime]")
            published_at = clean_text(time_node.get("datetime", "")) if time_node else None

            # Assign only official links from the same unambiguous message segment.
            candidate_links = {
                item["url"]: item
                for item in telegram_candidate_links(
                    page_url, entries_for_segment, segment_index, anchor
                )
            }

            context_parts = []
            if vacancy_count:
                context_parts.append(f"Aggregator-listed vacancies: {vacancy_count}")
            if qualification:
                context_parts.append(f"Aggregator-listed qualification: {qualification}")
            if deadline_text:
                context_parts.append(f"Aggregator-listed last date: {deadline_text}")
            context = " | ".join(context_parts) or segment[:600]

            notice_id = stable_id(source["id"], article_url)
            notices[notice_id] = {
                "id": notice_id,
                "title": title[:240],
                "notice_type": classify_notice(title, source["id"], segment),
                "source_id": source["id"],
                "source_name": source["name"],
                "source_type": "aggregator",
                "region": infer_region(title, segment, "aggregator", source.get("region"), article_url),
                "official_url": None,
                "source_article_url": article_url,
                "source_page": page_url,
                "source_context": context[:600],
                "notice_date": None,
                "source_last_date": deadline,
                "aggregator_vacancy_count": vacancy_count,
                "aggregator_qualification": qualification,
                "candidate_issuing_links": list(candidate_links.values())[:8],
                "article_published_at": published_at,
                "detected_at": detected_at,
                "verification_status": "unverified",
            }

    return list(notices.values())


def enrich_aggregator_items(items: list[dict], detected_at: str) -> tuple[int, int]:
    checked = 0
    failed = 0
    for item in items[:MAX_AGGREGATOR_DETAIL_PAGES]:
        article_url = item.get("source_article_url")
        if not article_url:
            continue
        allowed, note = robots_check(article_url)
        if not allowed:
            item["detail_fetch_status"] = "not_allowed"
            continue
        try:
            html, final_url = fetch_page(article_url)
            if not same_official_host(final_url, article_url):
                raise ValueError("article redirected outside aggregator host")
            candidates, published_at = extract_article_candidates(html, final_url)
            item["candidate_issuing_links"] = candidates
            item["article_published_at"] = published_at
            item["detail_checked_at"] = detected_at
            item["detail_fetch_status"] = "checked"
            checked += 1
        except Exception as exc:
            item["detail_fetch_status"] = "warning"
            item["detail_fetch_note"] = str(exc)[:160]
            failed += 1
        time.sleep(0.25)
    return checked, failed


NOTICE_UPDATE_FIELDS = (
    "title", "notice_type", "source_context", "official_url",
    "source_page", "notice_date", "source_published_date",
    "source_opening_date", "source_last_date", "candidate_issuing_links",
    "article_published_at", "aggregator_vacancy_count",
    "aggregator_qualification", "discovery_status", "archive_reason",
    "region", "detail_checked_at", "detail_fetch_status", "detail_fetch_note",
)


def merge_notice_item(old: dict, new: dict) -> bool:
    """Merge fields actually present in a fresh scrape without KeyError or data loss."""
    changed = False
    for key in NOTICE_UPDATE_FIELDS:
        if key == "detail_fetch_note" and new.get("detail_fetch_status") != "warning":
            if key in old:
                old.pop(key, None)
                changed = True
            continue
        if key not in new:
            continue
        if old.get(key) != new[key]:
            old[key] = new[key]
            changed = True
    return changed


def load_json(path: Path, fallback):
    if not path.exists():
        return fallback
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def main() -> int:
    config = load_json(SOURCES_FILE, {"sources": []})
    previous = load_json(OUTPUT_FILE, {"version": 1, "notices": []})

    # Reclassify and region-correct retained records, while preserving historical leads.
    detected_at = utc_now()
    as_of = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    existing = {}
    for item in (restored for stored in previous.get("notices", []) for restored in expand_duplicate_listings(stored)):
        if not item.get("id") or not is_relevant_notice(item.get("source_id", ""), item.get("title", "")):
            continue
        if item.get("source_id") == "indiapost-recruitments" and not item.get("source_published_date"):
            continue
        if re.search(r"Hindi Version", item.get("title", ""), re.I):
            continue
        item.setdefault("source_type", "official")
        url_key = (item.get("official_url") or item.get("source_article_url") or "").split("#", 1)[0].rstrip("/")
        if not url_key:
            continue
        item.setdefault("source_context", "")
        item["notice_date"] = item.get("notice_date") or notice_date_from_title(item.get("title", ""))
        normalize_discovery_item(item, as_of)
        existing[item["id"]] = item
    source_results = []
    added = 0
    failures = 0
    successful_sources = 0

    for source in config.get("sources", []):
        if not source.get("enabled", False):
            continue
        url = source["url"]
        try:
            allowed, robots_note = robots_check(url)
            if not allowed:
                raise PermissionError(robots_note)
            if source.get("feed_format") == "rss":
                feed_bytes, final_url = fetch_rss(url)
                found = extract_rss_notices(feed_bytes, source, final_url, detected_at)
            else:
                html, final_url = fetch_page(url)
                found = extract_notices(html, source, final_url, detected_at)
                if source.get("pagination") == "same-path":
                    for page_url in extract_tamilanjobs_pagination(html, final_url):
                        page_allowed, _ = robots_check(page_url)
                        if not page_allowed:
                            continue
                        page_html, page_final_url = fetch_page(page_url)
                        found.extend(extract_notices(page_html, source, page_final_url, detected_at))
                        time.sleep(REQUEST_DELAY_SECONDS)
            detail_checked = 0
            detail_failures = 0
            if source.get("source_type") == "aggregator" and source["id"] != "agg-tamilanguide-telegram":
                # Telegram messages already include summaries and candidate official links.
                # Do not refetch blocked TamilanGuide article pages from this channel.
                detail_checked, detail_failures = enrich_aggregator_items(found, detected_at)
            source_added = 0
            for item in found:
                normalize_discovery_item(item, as_of)
                old = existing.get(item["id"])
                if old is None:
                    existing[item["id"]] = item
                    source_added += 1
                else:
                    changed = merge_notice_item(old, item)
                    if changed:
                        old["last_changed_at"] = detected_at
            added += source_added
            successful_sources += 1
            note = "Source page scanned successfully."
            if source.get("source_type") == "aggregator":
                note += f" Checked {detail_checked} article pages for candidate issuing-organisation links."
                if detail_failures:
                    note += f" {detail_failures} article detail fetches had warnings."
            source_results.append({
                "id": source["id"], "name": source["name"],
                "source_type": source.get("source_type", "official"),
                "status": "ok", "found": len(found), "new": source_added,
                "note": note
            })
        except Exception as exc:
            failures += 1
            source_results.append({
                "id": source["id"], "name": source["name"],
                "source_type": source.get("source_type", "official"),
                "status": "warning", "found": 0, "new": 0, "note": str(exc)[:220]
            })
        time.sleep(REQUEST_DELAY_SECONDS)

    notices = sorted(
        existing.values(),
        key=lambda item: (
            item.get("discovery_status") != "archive",
            item.get("source_type") == "official",
            item.get("detected_at", ""),
            item.get("title", ""),
        ),
        reverse=True,
    )
    notices = deduplicate_discovery_notices(notices)[:MAX_NOTICES]

    previous_notices = previous.get("notices", [])
    changed = notices != previous_notices

    if successful_sources == 0 and source_results:
        scan_status = "unavailable"
    elif failures:
        scan_status = "partial"
    else:
        scan_status = "success"

    output = {
        "version": 1,
        "generated_at": detected_at if changed else previous.get("generated_at"),
        "last_attempt_at": detected_at,
        "last_successful_scan_at": detected_at if successful_sources else previous.get("last_successful_scan_at"),
        "scan_status": scan_status,
        "source_status": source_results,
        "notice_count": len(notices),
        "notices": notices,
    }
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_FILE.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    lines = [
        "## Dheena's Compass — official notice discovery",
        f"- Sources configured: **{len(source_results)}**",
        f"- Successful sources this run: **{successful_sources}**",
        f"- Sources with warnings: **{failures}**",
        f"- New notice links discovered this run: **{added}**",
        f"- Notices retained in discovery feed: **{len(notices)}**",
        f"- Scan status: **{scan_status.upper()}**",
        "",
        "| Source | Layer | Result | Links found | New links | Note |",
        "|---|---|---:|---:|---:|---|",
    ]
    for result in source_results:
        safe_name = result["name"].replace("|", "\\|")
        safe_note = result["note"].replace("|", "\\|")
        lines.append(
            f"| {safe_name} | {result.get('source_type', 'official')} | "
            f"{result['status'].upper()} | {result['found']} | "
            f"{result['new']} | {safe_note} |"
        )

    if scan_status == "unavailable":
        lines += ["", "**No configured source was accessible.** The previous discovery feed was preserved; no new notices were asserted."]
    elif scan_status == "partial":
        lines += ["", "Some official sources were unavailable. Results from successful sources were retained; warnings are recorded above."]

    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")

    print("\n".join(lines))
    # Network/source failures are operational warnings, not parser failures.
    # Keep the previous feed and let the next scheduled run retry.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
