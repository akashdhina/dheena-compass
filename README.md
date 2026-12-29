# Dheena's Compass

An English-first information portal for government recruitment, official notices, exam updates and preparation resources.

## Current website

- `index.html` — homepage and recruitment search interface
- `notices.html` / `notices.js` — searchable official notice tracker
- `styles.css` — responsive design system
- `app.js` — current sample-data search, filters and status calculation
- `editorial-policy.html` — editorial and verification policy
- `data/recruitment-sources.json` — monitored official source pages
- `data/discovered-notices.json` — machine-discovered source links shown on the notice tracker

## Automatic official-source discovery

A GitHub Actions workflow runs daily at **07:00 India time** and can also be started manually from the repository's Actions tab.

The first release monitors public notice pages for:
- Tamil Nadu Public Service Commission (TNPSC)
- Teachers Recruitment Board, Tamil Nadu (TRB)
- Union Public Service Commission (UPSC): active examinations, recruitment advertisements and recruitment-test notices
- Staff Selection Commission (SSC)
- Institute of Banking Personnel Selection (IBPS): recent updates and ongoing recruitments

The collector:
1. Checks the source site's `robots.txt` before fetching a page.
2. Reads public HTML pages only; it does not log in, bypass CAPTCHAs or evade access controls.
3. Finds likely recruitment, examination, correction, result and exam-stage notice links.
4. Stores the official link and limited surrounding page text, with a detection timestamp.
5. Retains previously discovered records if one source is unavailable.
6. Runs parser tests before the scheduled scan.

## Editorial and accuracy safeguards

**Discovery is not verification.** A result on `notices.html` is a link detected on an official source page. It is not automatically an open vacancy, and the collector does not invent or infer vacancy counts, qualifications, age limits, salary, fees or application dates.

Before a notice is promoted to the main vacancy board, a person must inspect the original notification and addenda, verify eligibility and application dates, record the official application link, and set the correct status. Results, corrigenda, admit cards and examination notices must not be presented as fresh vacancies.

Expired vacancy records should be retained in the archive rather than deleted.

## Run locally

Install the collector dependencies and run:

```bash
python -m pip install requests beautifulsoup4
python -m unittest discover -s tests -v
python scripts/discover_recruitment.py
```

Then open `index.html` or `notices.html` in a local static web server. The notice tracker fetches `/data/discovered-notices.json`, so it should be served over HTTP rather than opened as a `file://` URL.

## Hosting

The current preview is deployed as a Cloudflare static-assets Worker. Do not change the production DNS for `dheena.in` until the complete website and deployment workflow have been tested.

No paid AI API or third-party job aggregator is required for this first discovery system. Source monitoring is automated; editorial verification remains a deliberate human step.
