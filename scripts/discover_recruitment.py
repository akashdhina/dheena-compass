#!/usr/bin/env python3
"""Discover links from configured official recruitment/exam notice pages.

This collector is intentionally a discovery tool, not an auto-publisher.
It stores source links and surrounding context; it does not infer eligibility,
vacancy counts, salary, or application status.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urldefrag, urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
SOURCES_FILE = ROOT / "data" / "recruitment-sources.json"
OUTPUT_FILE = ROOT / "data" / "discovered-notices.json"
USER_AGENT = "DheenasCompassBot/1.0 (+https://dheena.in; public recruitment notice discovery)"
TIMEOUT = 25
MAX_RESPONSE_BYTES = 8 * 1024 * 1024
MAX_NOTICES = 1200

MATCH_RE = re.compile(
    r"\b(recruitment|notification|advertisement|vacanc(?:y|ies)|direct recruitment|"
    r"exam(?:ination)?|tntet|crp(?:[-/ ]|\b)|cen(?:[-/ ]|\b)|posts? of|"
    r"engagement|selection|admit card|hall ticket|answer key|result|corrigendum|"
    r"addendum|allotment|application|notice)\b",
    re.IGNORECASE,
)
EXCLUDE_RE = re.compile(r"\b(tender|procurement|quotation|auction|sitemap|privacy policy)\b", re.I)
NOISE_TITLES = {
    "notifications", "notification", "view", "read more", "click here",
    "apply online", "home", "recruitment", "examination", "results", "result",
    "archives", "view all", "download", "more",
}
CORRECTION_RE = re.compile(r"\b(corrigendum|addendum|amendment|revised|revision)\b", re.I)
RESULT_RE = re.compile(r"\b(result|merit list|selection list|provisional allotment|allotment)\b", re.I)
EXAM_UPDATE_RE = re.compile(
    r"\b(admit card|hall ticket|answer key|response sheet|exam(?:ination)? date|"
    r"exam schedule|city intimation|skill test|document verification|certificate verification)\b",
    re.I,
)
RECRUITMENT_RE = re.compile(
    r"\b(recruitment|vacanc(?:y|ies)|direct recruitment|posts? of|engagement to|"
    r"common recruitment process|crp[-/ ]|cen[-/ ])\b",
    re.I,
)
EXAM_RE = re.compile(r"\b(exam(?:ination)?|tntet|eligibility test|annual planner)\b", re.I)

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
})


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def same_official_host(url: str, source_url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    source_host = (urlparse(source_url).hostname or "").lower()
    return bool(host and source_host and (host == source_host or host.endswith("." + source_host)))


_robots_cache: dict[str, RobotFileParser | None] = {}


def robots_allow(url: str) -> bool:
    parsed = urlparse(url)
    root = f"{parsed.scheme}://{parsed.netloc}"
    if root not in _robots_cache:
        robots_url = root + "/robots.txt"
        parser = RobotFileParser()
        try:
            response = SESSION.get(robots_url, timeout=TIMEOUT)
            if response.status_code in (401, 403):
                _robots_cache[root] = None
                return False
            if response.status_code == 404:
                _robots_cache[root] = parser
                parser.parse([])
            elif response.ok:
                parser.set_url(robots_url)
                parser.parse(response.text.splitlines())
                _robots_cache[root] = parser
            else:
                _robots_cache[root] = None
                return False
        except requests.RequestException:
            # Fail closed when access rules cannot be checked.
            _robots_cache[root] = None
            return False
    parser = _robots_cache[root]
    return bool(parser and parser.can_fetch(USER_AGENT, url))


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


def row_context(anchor) -> tuple[str, str]:
    # Always keep the clickable anchor text as the title. Some official CMS pages
    # place many notices in one large table cell; using that parent text mixes rows.
    title = clean_text(anchor.get_text(" ", strip=True))
    row = anchor.find_parent("tr")
    if row:
        cells = [
            clean_text(cell.get_text(" ", strip=True))
            for cell in row.find_all(["td", "th"], recursive=False)
        ]
        cells = [cell for cell in cells if cell]
        context = clean_text(" | ".join(cells))
        if 0 < len(context) <= 350:
            return title, context

    for node in anchor.parents:
        if getattr(node, "name", None) in ("li", "article", "p"):
            context = clean_text(node.get_text(" ", strip=True))
            if 0 < len(context) <= 350:
                return title, context
    return title, title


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
        return f"{year:04d}-{month:02d}-{day:02d}"
    except ValueError:
        return None


def is_relevant_notice(source_id: str, title: str) -> bool:
    if not MATCH_RE.search(title) or EXCLUDE_RE.search(title):
        return False
    if source_id.startswith("ibps-"):
        return bool(IBPS_NOTICE_RE.search(title))
    return True


def classify_notice(text: str) -> str:
    if CORRECTION_RE.search(text):
        return "Correction / addendum"
    if RESULT_RE.search(text):
        return "Result / selection update"
    if EXAM_UPDATE_RE.search(text):
        return "Exam-stage update"
    if RECRUITMENT_RE.search(text):
        return "Recruitment notice"
    if EXAM_RE.search(text):
        return "Examination notice"
    return "Official notice"


def stable_id(source_id: str, url: str) -> str:
    digest = hashlib.sha256(f"{source_id}|{url}".encode("utf-8")).hexdigest()[:16]
    return f"{source_id}-{digest}"


def extract_notices(html: str, source: dict, page_url: str, detected_at: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    notices: dict[str, dict] = {}

    for anchor in soup.select("a[href]"):
        label = clean_text(anchor.get_text(" ", strip=True))
        raw_href = anchor.get("href", "").strip()
        if not raw_href or raw_href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue

        absolute = urldefrag(urljoin(page_url, raw_href))[0]
        parsed = urlparse(absolute)
        if parsed.scheme not in ("http", "https") or not same_official_host(absolute, source["url"]):
            continue

        title, context = row_context(anchor)
        title = clean_text(title)
        # The source anchor must itself name a notice. Do not classify an item
        # from unrelated keywords elsewhere on the same page.
        if len(title) < 10 or title.lower() in NOISE_TITLES:
            continue
        if not is_relevant_notice(source["id"], title):
            continue
        if absolute.rstrip("/") == page_url.rstrip("/"):
            continue

        notice_id = stable_id(source["id"], absolute)
        notices[notice_id] = {
            "id": notice_id,
            "title": title[:240],
            "notice_type": classify_notice(evidence),
            "source_id": source["id"],
            "source_name": source["name"],
            "region": source.get("region", "India"),
            "official_url": absolute,
            "source_page": page_url,
            "source_context": context[:350],
            "notice_date": notice_date_from_title(title),
            "detected_at": detected_at,
            "verification_status": "unverified",
        }

    return list(notices.values())


def load_json(path: Path, fallback):
    if not path.exists():
        return fallback
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def main() -> int:
    config = load_json(SOURCES_FILE, {"sources": []})
    previous = load_json(OUTPUT_FILE, {"version": 1, "notices": []})
    # Clean previously stored false positives and duplicate cross-page links.
    existing = {}
    seen_urls = set()
    for item in previous.get("notices", []):
        if not item.get("id") or not is_relevant_notice(item.get("source_id", ""), item.get("title", "")):
            continue
        url_key = item.get("official_url", "").split("#", 1)[0].rstrip("/")
        if not url_key or url_key in seen_urls:
            continue
        seen_urls.add(url_key)
        item["notice_type"] = classify_notice(item.get("title", ""))
        item.setdefault("notice_date", notice_date_from_title(item.get("title", "")))
        existing[item["id"]] = item
    detected_at = utc_now()
    source_results = []
    added = 0
    failures = 0

    for source in config.get("sources", []):
        if not source.get("enabled", False):
            continue
        url = source["url"]
        try:
            if not robots_allow(url):
                raise PermissionError("robots.txt denied the automated access check; source skipped")
            html, final_url = fetch_page(url)
            found = extract_notices(html, source, final_url, detected_at)
            source_added = 0
            for item in found:
                old = existing.get(item["id"])
                if old is None:
                    existing[item["id"]] = item
                    source_added += 1
                else:
                    # Refresh mutable source wording/context without changing first detection date.
                    changed = False
                    for key in ("title", "notice_type", "source_context", "official_url", "source_page"):
                        if old.get(key) != item.get(key):
                            old[key] = item[key]
                            changed = True
                    if changed:
                        old["last_changed_at"] = detected_at
            added += source_added
            source_results.append((source["name"], "OK", len(found), source_added, ""))
        except Exception as exc:  # A single source failure must not erase other results.
            failures += 1
            source_results.append((source["name"], "WARN", 0, 0, str(exc)[:220]))
        time.sleep(1.2)

    notices = sorted(
        existing.values(),
        key=lambda item: (item.get("detected_at", ""), item.get("title", "")),
        reverse=True,
    )[:MAX_NOTICES]

    previous_notices = previous.get("notices", [])
    changed = notices != previous_notices
    output = {
        "version": 1,
        "generated_at": detected_at if changed else previous.get("generated_at"),
        "notice_count": len(notices),
        "notices": notices,
    }
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_FILE.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    lines = [
        "## Dheena's Compass — official notice discovery",
        f"- Sources configured: {len([s for s in config.get('sources', []) if s.get('enabled')])}",
        f"- New notice links discovered this run: **{added}**",
        f"- Notices retained in discovery feed: **{len(notices)}**",
        f"- Sources with warnings: **{failures}**",
        "",
        "| Official source | Result | Links found | New links | Note |",
        "|---|---:|---:|---:|---|",
    ]
    for name, status, found_count, new_count, note in source_results:
        safe_name = name.replace("|", "\\|")
        safe_note = note.replace("|", "\\|")
        lines.append(f"| {safe_name} | {status} | {found_count} | {new_count} | {safe_note} |")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")

    print("\n".join(lines))
    if failures == len(source_results) and failures:
        print("All configured sources failed; retained the previous notice records.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
