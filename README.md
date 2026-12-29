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
- `scripts/verify_recruitment.py` — automated checks against original issuing-organisation notifications
- `data/verified-vacancies.json` — only vacancies that pass the official-notice verification threshold
- `data/verification-review.json` — leads that were blocked, ambiguous or missing required official evidence

## Multi-source recruitment discovery

GitHub Actions attempts a scan daily at **07:00 India time** and can also be started manually from the repository's Actions tab.

The source network has two layers:

- **Issuing organisations:** TNPSC, Tamil Nadu TRB, UPSC, SSC, IBPS, ISRO, India Post, MHA, RRB Chennai and DRDO.
- **Discovery aggregators:** Jagran Josh, Adda247, SarkariJobs (India-wide and Tamil Nadu), FreeJobAlert RSS, SarkariResult RSS, JobRojgar, TamilanJobs and TamilanGuide (including its public Telegram jobs-alert channel).

Aggregator records are stored with `source_type: "aggregator"` and a `source_article_url`. RSS and Atom feeds are supported. For a limited number of the newest aggregator entries, the collector follows the article page only when that page is permitted by `robots.txt`. It extracts candidate outbound links to government, education and selected public-sector recruitment domains. Those links are marked unverified; a domain match is not proof that a particular vacancy or application link is genuine.

TamilanGuide's website pages returned HTTP 403 from the GitHub Actions runner. Those pages remain available as human reference links; automated discovery is switched to the site's public Telegram jobs-alert channel instead. The Rojgar With Ankit sitemap source was disabled after a live scan returned thousands of historical/unrelated links; it is not suitable as a latest-jobs feed.

The scanner checks `robots.txt` before reading any source page or aggregator article. It uses public pages and feeds only. It does not log in, bypass CAPTCHAs, evade access controls or ignore a source site's robots rules. If an aggregator or official site blocks or times out the collector, that source is shown as unavailable and retried on the next run.

## What the collector does

1. Reads permitted official and aggregator HTML/RSS/Atom pages.
2. Collects short notice headlines, publication dates where exposed, and source article links.
3. Classifies recruitment notifications, examination notices, results, corrigenda and exam-stage updates separately.
4. Follows a small number of newest aggregator articles to record possible issuing-organisation links.
5. Deduplicates repeated links from the same source and records source availability.
6. Keeps aggregator-discovered notices separate from the verified vacancy database.
7. Runs a second verification pass against candidate issuing-organisation notices and searchable PDFs.
8. Publishes to the home board only when the original notice matches the lead and independently exposes both application dates and qualification evidence; ambiguous records stay in a review queue.

The collector stores headlines, dates and URLs only. It does **not** copy the body of an aggregator article onto Dheena's Compass.

## Editorial safeguards
**Discovery is not verification.** Aggregator pages are discovery leads only. Dheena's Compass stores their headline and source link, not copied article text. A notice link is not automatically an open vacancy. The collector does not infer vacancy counts, eligibility, age, salary, fees, application dates or active/closed status.

Only records that pass the automated verification threshold belong in `data/verified-vacancies.json`. The bot must read a robots-permitted, trusted issuing-organisation notice (HTML or text-readable PDF), match it to the discovered organisation/post, and corroborate qualification plus both application dates from that official document. A trusted domain or a link label alone is never sufficient. Image-only PDFs, unclear dates, ambiguous identity, missing qualification and inaccessible sources remain in `data/verification-review.json`; they are not published automatically. Vacancy counts are published only when found in the official document. The discovery article is never treated as proof. Results, corrigenda and exam-stage notices never enter the vacancy board. Expired verified listings remain visible as closed records.

## Run locally
```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python scripts/discover_recruitment.py
```

Serve the repository root over HTTP to test `notices.html`; its JavaScript fetches the JSON feed.

## Hosting
The current preview is a Cloudflare static-assets Worker at `dheena-compass.akashdhina.workers.dev`. Do not change production DNS for `dheena.in` until the current build and domain migration plan have been checked.
