# Changelog

## 2.5.2 – 2026-12-21
- **Fix: silently blocked searches were marked done.** When every engine is blocked, the search library raises "No results found." Discovery now treats that as unconfirmed: a search is only marked done after it returns results, or after it comes back empty in two runs where other searches worked.
- **Stops early when blocked:** after 8 searches in a row get nothing, discovery stops (nothing is marked done) and continues with the companies already found. Run again later or from another network.
- **Real search engines:** queries go to Brave, Mojeek, Yahoo, Startpage, DuckDuckGo (and Bing/Google/Yandex where the library has them), in random order. The library's "auto" mode, which tries Wikipedia/Grokipedia first, is no longer used.

## 2.5.1 – 2026-12-21
- Saving progress retries when the file is briefly locked (OneDrive, antivirus on Windows) instead of crashing.

## 2.5.0 – 2026-12-21
- `--batches N`: run N batches back to back in one command (stops when no new companies are left).

## 2.4.1 – 2026-12-21
- Lead discovery prints progress every 5 searches (was 20), with the sector and city just searched.

## 2.4.0 – 2026-12-21
- **`--webhook`**: sends results straight into a Google Sheet through a small Apps Script web app (`extras/google_sheet_receiver.gs`). No Google Cloud project or OAuth needed. One tab per batch, with Hot/Warm/Cold colours. Large batches are sent in chunks.
- **`--out none`**: keep nothing on the local computer (with `--webhook`).

## 2.3.0 – 2026-12-21
- **Batch mode** (`--batch-size N`): each run delivers N companies not delivered before, as `…_batchN.xlsx`. With `--gsheet`, each batch becomes a new tab in the same Google Sheet (created on the first batch and remembered in the cache).
- Google Sheets now uses the Sheets API too (enable it in the setup). The Drive scope was widened so the sheet can be put into a folder you created. New token file, so you're asked to log in once again.

## 2.2.2 – 2026-12-21
- Companies saved by an earlier discovery run are re-checked against the current `--exclude` files.
- Missing input or `--exclude` files give a clear "file not found / you are in …" message.

## 2.2.1 – 2026-12-21
- Lead discovery: when the search engine rate-limits ("excessive load"), it now waits (30s, 60s, 120s), retries, and slows down for the rest of the run, instead of counting the search as done with no results. Blocked searches are retried on the next run.
- Searches made by 2.2.0 are redone once, because some may have been silently blocked. Companies already found are kept.
- Default `--search-delay` raised to 4s.

## 2.2.0 – 2026-12-21
- **Lead discovery** (`--discover REGION`): builds the company list by web search across CBAM sectors × cities. Presets for Andhra Pradesh, Telangana, Karnataka and Tamil Nadu. Skips directories, news, government and data-broker sites. Andhra Pradesh results that mention Hyderabad/Telangana are dropped. Stops at `--target`, and resumes.
- `--exclude FILE` skips companies already in your existing lists.
- **Google Sheets** (`--gsheet`): uploads the report to Drive as a Google Sheet (OAuth, `drive.file` scope).
- Prints the Hot/Warm lead counts at the end of a run.

## 2.1.0 – 2026-12-21
- **Lead scoring:** detects Europe/EU-country, export, certification (CE, EN 10204, ISO 14001, TÜV…) and CBAM/carbon signals on each website. Adds a Lead Score (0–100), Hot/Warm/Cold priority and a plain-English *Why* column.
- The crawler now also reads "global presence", "markets", "certifications" and "sustainability" pages.
- `--where COLUMN=V1,V2` row filter (e.g. by city) and `--sort lead|contact`.
- Summary sheet shows Hot/Warm/Cold counts and explains the scoring.
- Cache format v3 (older caches are rebuilt automatically).

## 2.0.0 – 2026-12-18
- Now an installable package with a `contact-scraper` command (`pip install git+https://…`).
- **More sources:** Cloudflare-protected emails, schema.org JSON-LD and microdata, WhatsApp links, and company LinkedIn / Facebook / Instagram / X / YouTube pages. Address taken from structured data.
- **Smarter crawling:** contact pages ranked by how likely they are to hold contacts (multi-language), with `sitemap.xml` and common-path fallbacks. `--max-pages` setting.
- **JavaScript sites:** `--render auto|always` uses a headless browser (Playwright).
- **Verification:** 0–100 confidence score for every email and phone. Email type (company / free / other, role / personal). Optional `--smtp-verify` mailbox and catch-all check.
- **Finds missing websites** with `--find-websites` (web search, skips directories).
- **Phones** now matched with libphonenumber's `PhoneNumberMatcher`, which gives far fewer false matches.
- **Reliability:** retries with backoff, page-size cap, www/http fallbacks, atomic cache saves, Ctrl+C keeps progress.
- **Output:** Excel with Companies / All Contacts / Summary sheets, plus `.csv` and `.json`.
- Offline test suite against a local test website, including browser mode.

## 1.0.0 – 2026-12-18
- First public release.
- Reads `.xlsx` / `.csv` and auto-detects the website column.
- Scrapes the home page plus up to 3 contact/about pages per site.
- Email checks: mail (MX) records, company vs free-mail labelling, `[at]`/`[dot]` de-obfuscation.
- Phone checks: validity, international format, Mobile/Landline/Toll-free type.
- Colour-coded Excel output with a Summary sheet.
- Respects robots.txt, adds a delay per site, resumes from cache.
