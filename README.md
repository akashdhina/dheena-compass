# Dheena's Compass

An English-first information portal for government recruitment, official notices, exam updates and preparation resources.

## Current website
- `index.html` — verified vacancy search interface
- `notices.html` / `notices.js` — searchable official notice discovery feed and source-health report
- `styles.css` — responsive design system
- `app.js` — verified vacancy search, filters and status calculation
- `editorial-policy.html` — editorial and verification policy
- `data/recruitment-sources.json` — configured official source pages
- `data/discovered-notices.json` — source links discovered by automation
- `data/verified-vacancies.json` — manually verified vacancies eligible for the main job board

## Automatic official-source discovery
GitHub Actions attempts a scan daily at **07:00 India time** and can also be started manually from the repository's Actions tab.

The configured sources include TNPSC, Tamil Nadu TRB, UPSC examinations/recruitment, SSC, IBPS, ISRO, India Post, MHA, RRB Chennai and DRDO. The Employment News and National Career Service official directories are linked as additional discovery references, not scraped as vacancy feeds. Automated access is conditional: the collector first checks `robots.txt`, then reads only publicly accessible HTML pages. It does not log in, bypass CAPTCHAs, evade access controls or override a source site's access policy.

**Source coverage is currently incomplete.** The first live test could read the IBPS public notice page; the next run encountered timeouts or access-denied/TLS responses on all configured sites. The latest status is recorded in the notice feed and shown on `notices.html`. These failures do not mean the official websites are down; they mean the scheduled runner could not access them at that time. The collector preserves its last stored results and retries on the next schedule.

## What the collector does
1. Checks source access rules.
2. Reads permitted public HTML pages only.
3. Extracts links whose own titles resemble recruitment or examination notices.
4. Separates recruitment notices, corrections, results and exam-stage updates.
5. Deduplicates identical official URLs and retains source/date metadata.
6. Records source availability and warnings for each run.

The current implementation has regression tests for link extraction, off-domain filtering, notice classification, IBPS navigation false positives, ISRO table rows, India Post vacancy cards, MHA vacancy cards and date extraction.

## Editorial safeguards
**Discovery is not verification.** Aggregator pages are discovery leads only. Dheena's Compass stores their headline and source link, not copied article text. A notice link is not automatically an open vacancy. The collector does not infer vacancy counts, eligibility, age, salary, fees, application dates or active/closed status.

Only human-verified entries belong in `data/verified-vacancies.json`. Before publication, inspect the original notification and any corrigenda; verify posts, vacancies, qualification, age, salary, application window and official application URL; then set `verificationStatus` to `verified`. Results, corrigenda and exam-stage notices must not be passed off as fresh vacancies. Expired listings should remain in the archive.

## Run locally
```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python scripts/discover_recruitment.py
```

Serve the repository root over HTTP to test `notices.html`; its JavaScript fetches the JSON feed.

## Hosting
The current preview is a Cloudflare static-assets Worker at `dheena-compass.akashdhina.workers.dev`. Do not change production DNS for `dheena.in` until the current build and domain migration plan have been checked.
