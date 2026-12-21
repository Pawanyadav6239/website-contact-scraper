# Website Contact Scraper

[![tests](https://github.com/Pawanyadav6239/website-contact-scraper/actions/workflows/tests.yml/badge.svg)](https://github.com/Pawanyadav6239/website-contact-scraper/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

Give it an Excel or CSV list of companies and it returns a report of their **public business emails, phone numbers, WhatsApp numbers, social profiles and address**. Every contact is checked and given a **confidence score from 0 to 100**.

Built for B2B lead research (for example, finding exporters affected by the EU CBAM), but it works with any company list in any country.

## Features

| | |
|---|---|
| 🔎 **Smart crawling** | Home page, then the most promising contact/about/enquiry pages (ranked), with `sitemap.xml` and common-path fallbacks. Works in English, German, Spanish and Portuguese. |
| 📧 **Hard-to-find emails** | `mailto:` links, Cloudflare-protected emails, schema.org / JSON-LD data, microdata, and `name [at] company [dot] com` text. |
| 📞 **Phones done right** | `tel:` links, structured data and page text, matched with Google's `libphonenumber`. Formatted internationally and labelled Mobile, Landline or Toll-free. |
| 💬 **WhatsApp & socials** | WhatsApp numbers plus company LinkedIn, Facebook, Instagram, X and YouTube pages. |
| 🏢 **Address** | Taken from the site's structured data when it's published. |
| 🖥️ **JavaScript sites** | `--render auto` opens sites that came back empty in a headless browser. |
| ✅ **Verification** | Every email's domain must have a mail server. `--smtp-verify` also asks the mail server whether the mailbox exists and spots catch-all domains. |
| 🎯 **Confidence scores** | Each email and phone gets 0–100, and the best one per company is picked for you. |
| 🌐 **Finds missing websites** | `--find-websites` searches the web for rows with no website. Directories such as IndiaMART and LinkedIn are skipped. |
| 🤝 **Polite & robust** | Respects `robots.txt`, waits between pages on the same site, retries on errors, caps page size, and resumes after a stop. |
| 🔥 **Lead scoring** | Spots Europe/EU countries, export language, certifications (CE, EN 10204, ISO 14001…) and CBAM/carbon mentions on each site, then rates every company **Hot / Warm / Cold** with the reasons. |
| 🧲 **Lead discovery** | No list? `--discover andhra-pradesh` searches the web for CBAM-sector manufacturers city by city, skips directories, news and government sites, and builds the list for you. Presets: `andhra-pradesh`, `telangana`, `karnataka`, `tamil-nadu`, or any cities you name. |
| 📤 **Google Sheets** | `--gsheet` uploads the finished report to your Google Drive as a Google Sheet. |
| 🎛️ **Filters** | `--where "City=Bengaluru,Vijayawada"` processes only the rows you want, and `--sort lead` puts the best leads on top. |
| 📊 **Clear output** | Excel with *Companies*, *All Contacts* and *Summary* sheets, or CSV / JSON. |

## Install

Python 3.10+

```bash
pip install git+https://github.com/Pawanyadav6239/website-contact-scraper
```

Optional extras:

```bash
pip install playwright && playwright install chromium   # for --render
pip install ddgs                                         # for --discover and --find-websites
pip install google-api-python-client google-auth-oauthlib  # for --gsheet
```

Or clone the repo and run `pip install -e .`

## Quick start

```bash
# try 50 rows first
contact-scraper companies.xlsx --limit 50

# the full list
contact-scraper companies.xlsx

# only Bengaluru + Andhra Pradesh, best export leads first
contact-scraper companies.xlsx --where "City=Bengaluru,Visakhapatnam,Vijayawada,Guntur" --sort lead

# no input file: find ~1000 CBAM-sector companies in Andhra Pradesh, skip ones you already have,
# scrape them, rank them, and upload to Google Sheets
contact-scraper --discover andhra-pradesh --target 1000 --exclude old_leads.xlsx --render auto --sort lead --gsheet

# everything switched on
contact-scraper companies.xlsx --render auto --find-websites --smtp-verify
```

Your file just needs a website column (`Website`, `URL`, `Domain`, …). The company name and city columns are found automatically, and all your other columns are kept.

If a run stops, run the same command again. It carries on from `scrape_cache.json`.

## Lead discovery

`--discover REGION` builds the company list by web search, so you don't need an input file:

- It searches every **sector × city** pair, for example *"steel forgings Visakhapatnam Andhra Pradesh"* and *"steel forgings exporter Visakhapatnam"*.
- It keeps only company websites. Directories (IndiaMART, Kompass, JustDial…), news, job, government and data-broker sites are skipped.
- A result must mention the city or state. For `andhra-pradesh`, results that mention Hyderabad or Telangana (and not the AP city) are dropped.
- `--exclude file.xlsx` (repeatable) skips every website already in your old lists.
- It stops at `--target` companies (default 1000), then scrapes, verifies and scores them as usual.
- It resumes: if you stop it, run the same command again.

Default sectors are the CBAM ones: steel, castings, forgings, fasteners, pipes and tubes, wire, structural steel, TMT bars, sponge iron, ferro alloys, stainless steel, aluminium extrusions, castings and conductors, cement, fertilizer, flanges and fittings, and engineering exporters. Change them with `--discover-sectors "a,b,c"`, and set cities with `--discover-cities "a,b"`.

Searches go to several real web engines in random order. If 8 searches in a row get nothing, the network is probably being blocked, so discovery stops without marking anything done and goes on with what it found. Search engines rate-limit heavy use. If results dry up, wait a while and run the same command again, or raise `--search-delay`. A full 1,000-company run takes a few hours: searching takes about 1 hour, and scraping takes 1–2 hours.

## Batches

Big lists are easier to work in batches:

```bash
contact-scraper --discover andhra-pradesh --batch-size 300 --render auto --sort lead --gsheet "AP CBAM Leads"
```

Each run delivers **300 companies you haven't had before**. It writes `…_batch1.xlsx`, `…_batch2.xlsx`, … and, with `--gsheet`, adds a new tab (**Batch 1 – 21 Dec 2026**, **Batch 2 – …**) to the **same** Google Sheet. Run the same command again for the next batch. The cache file remembers what was delivered and which sheet to use. A batch only counts as delivered once it's saved and uploaded, so if the upload fails, the next run delivers it again. This works with an input file too.

## Straight into Google Sheets (no Google Cloud setup)

The easiest way to get results into a Google Sheet, with nothing saved on your computer:

1. Open your Google Sheet, then go to **Extensions → Apps Script**.
2. Paste in [`extras/google_sheet_receiver.gs`](extras/google_sheet_receiver.gs) and change `KEY` to any secret word.
3. **Deploy → New deployment → Web app**. Set *Execute as*: **Me** and *Who has access*: **Anyone**. Click Deploy, allow access, and copy the **Web app URL**.
4. Run:

```bash
contact-scraper --discover andhra-pradesh --batch-size 300 --out none --webhook "WEB_APP_URL" --webhook-key "YOUR_KEY"
```

Each batch arrives as its own tab, with the header styled and Hot/Warm/Cold colour-coded. Only someone with both the URL and the key can write to the sheet. A batch counts as delivered only after the sheet accepts it.

## Google Sheets upload (Google Cloud OAuth)

`--gsheet` (optionally `--gsheet "My title"` and `--drive-folder FOLDER_ID`, the ID from the folder's URL) uploads the Excel report to your Drive as a Google Sheet. In batch mode it adds one tab per batch instead. It uses your own OAuth app and keeps the login token on your computer (`~/.contact_scraper/`). Drive access is needed so it can write into a folder it didn't create.

One-time setup, about 5 minutes:

1. Go to [console.cloud.google.com](https://console.cloud.google.com/) and create a project.
2. **APIs & Services → Library**, then enable **Google Drive API** and **Google Sheets API**.
3. **OAuth consent screen**: choose External and add your own email as a test user.
4. **Credentials → Create credentials → OAuth client ID → Desktop app**, then download the JSON.
5. Save it as `credentials.json` in the folder you run the command from, or in `~/.contact_scraper/`.

On the first upload a browser window asks you to allow access. After that it's automatic.

*Simpler alternative:* if you use **Google Drive for desktop**, set `--out` to a file inside your Drive folder (e.g. `--out "G:\My Drive\Leads\ap_leads.xlsx"`). It syncs, and opens in Google Sheets with one click.

## Example output

**Companies sheet:** one row per company. Your columns, then:

| Company Name | Best Email | Email Score | Email Type | Best Phone | Phone Type | WhatsApp | LinkedIn | Overall Status |
|---|---|---|---|---|---|---|---|---|
| Acme Steel Pvt Ltd | export@acme-steel.in | 95 | Company domain / Role | +91 22 4000 1234 | Landline | +91 98765 43210 | linkedin.com/company/acme-steel | 🟢 Verified |
| Bright Alloys | info@brightalloys.in | 70 | Company domain / Role | | | | | 🟡 Partial |
| Old Foundry Co | | | | | | | | 🔴 Not found |

*(Made-up rows.)* Other columns: Lead Score, Lead Priority, Why, Europe Signals, Export Signals, Certifications, Sustainability / CBAM Signals, Other Emails, Phone Score, Other Phones, Facebook, Instagram, X / Twitter, YouTube, Address, Website Used, Website Source, Website Status, Method, Pages Scanned.

**All Contacts sheet:** one row per email or phone found, with its score, type and where it was found. Useful when a company has several departments.

**Summary sheet:** totals, success rates, and how the scores are built.

### Status

| Status | Meaning |
|---|---|
| 🟢 Verified | Best email scored 60+ **and** best phone scored 50+ |
| 🟡 Partial | Some contact found, but not both at that confidence |
| 🔴 Not found | Site down, blocked, or no contacts published |

### Lead score (0–100)

Shows how likely a company sells into Europe (and so may need CBAM reporting), and whether you can reach it:

| Signal on the website | Points |
|---|---|
| Mentions Europe or EU countries | +30, plus 5 per country (max +15) |
| Export / overseas / worldwide | +20 |
| Certifications such as CE, EN 10204, ISO 14001 or TÜV | +10 |
| CBAM, carbon footprint, emissions or ESG | +5 |
| A good email / weaker email / phone | +12 / +6 / +8 |

**Hot** 70+ · **Warm** 40–69 · **Cold** under 40. The *Why* column explains each score, e.g. *"Mentions Germany, Italy; exporter; CE marked"*. The signals come only from the website's text, so confirm them before outreach.

### How contact scores work

- **Email:** on the company's own domain +30, a `mailto` link or structured data +15, on a contact page +10, an `export@` or `sales@` style address +10, mailbox confirmed by SMTP +15. Free mail −5, HR/jobs addresses −10.
- **Phone:** a `tel:` link or structured data +20, on a contact page +15, on several pages +10, a WhatsApp link +10. Only found in body text −10.

## All options

| Option | Default | What it does |
|---|---|---|
| `--sheet NAME` | first tab | Excel tab to read |
| `--website-col NAME` | auto | Website column |
| `--name-col NAME` | auto | Company name column |
| `--city-col NAME` | auto | City column (improves `--find-websites`) |
| `--where COL=V1,V2` | | Only rows whose column contains one of the values. Repeat for more filters |
| `--limit N` | all | Only the first N rows |
| `--exclude FILE` | | Skip websites already in this .xlsx/.csv. Repeatable |
| `--discover REGION` | | Find companies by web search instead of an input file |
| `--discover-cities "A,B"` | preset | Cities to search |
| `--discover-sectors "A,B"` | CBAM sectors | Sectors to search |
| `--target N` | 1000 | Companies to find with `--discover` |
| `--batch-size N` | | Deliver N new companies per run, each as its own batch/tab |
| `--batches N` | 1 | Run N batches one after another in a single command |
| `--search-delay S` | 4 | Seconds between web searches |
| `--workers N` | 8 | Sites crawled in parallel |
| `--max-pages N` | 6 | Pages read per site |
| `--delay S` | 1 | Seconds between pages of the same site |
| `--timeout S` | 15 | Seconds to wait for a page |
| `--region CC` | `IN` | Country for phone numbers written without `+code` (`DE`, `US`, `GB`, …) |
| `--render off/auto/always` | off | Headless browser: `auto` = only for sites where nothing was found |
| `--chromium-path PATH` | | Use your own Chrome/Chromium for `--render` |
| `--smtp-verify` | off | Ask mail servers whether each mailbox exists (needs outbound port 25) |
| `--find-websites` | off | Search the web for rows with no website |
| `--out FILE` | `contacts_verified.xlsx` | `.xlsx`, `.csv` or `.json` |
| `--cache FILE` | `scrape_cache.json` | Progress file used for resuming |
| `--refresh` | | Ignore the cache and scrape again |
| `--sort input/lead/contact` | input | Row order in the output |
| `--webhook URL` | | Send results to a Google Sheet via its Apps Script web app |
| `--webhook-key KEY` | | The `KEY` set in that script |
| `--out none` | | Save nothing locally (with `--webhook`) |
| `--gsheet [TITLE]` | | Also upload the report as a Google Sheet (Google Cloud OAuth) |
| `--google-credentials FILE` | | OAuth client file for `--gsheet` |
| `--drive-folder ID` | | Drive folder for the Google Sheet |
| `--ignore-robots` | | Skip the `robots.txt` check (not recommended) |

Also runs as `python -m contact_scraper …`.

## How it works

```
companies.xlsx  — or —  --discover andhra-pradesh (sector × city web search)
   │
   ├─ 1. (optional) search the web for missing websites
   ├─ 2. crawl each site, 8 in parallel
   │      robots.txt → home page → ranked contact pages / sitemap / common paths
   │      extract: mailto · tel · JSON-LD · microdata · Cloudflare · WhatsApp · socials · text
   ├─ 3. (optional) headless browser for JavaScript sites that came back empty
   ├─ 4. verify: mail server (MX) · SMTP mailbox (optional) · phone validity → score 0–100
   └─ 5. contacts_verified.xlsx  (Companies · All Contacts · Summary)  → optional Google Sheet
```

Code layout: `contact_scraper/` has `leadgen.py` (lead discovery), `fetcher.py` (HTTP and browser), `extractors.py`, `crawler.py`, `verify.py`, `discover.py`, `output.py`, `gsheets.py` and `cli.py`.

## FAQ

**Can it find a named person, like the export manager?**
Only if the company publishes it. Most sites list general addresses (`info@`, `sales@`). For named decision-makers, use a data provider such as Apollo or ZoomInfo.

**`--smtp-verify` says "unknown" for everything.**
Most home and office internet connections block outbound port 25. Run it from a cloud server that allows port 25, or leave it off. The mail-server (MX) check still runs either way.

**Many rows say "Website not reachable".**
The site is down, very slow (raise `--timeout`), or blocks scripts. Try `--render auto`. Use `--refresh` to retry sites that are already cached.

**It's slow.**
Raise `--workers` (for example 16), but keep `--delay` at 1 or more so you don't overload small company sites.

## Use it responsibly

- Only collect contacts that companies publish for business enquiries, and follow each site's terms.
- If you email people in the EU or UK, GDPR applies. Have a legitimate-interest basis and include an opt-out in every email. Check India's DPDP Act and other local laws too.
- `--smtp-verify` connects to other companies' mail servers. Use it sparingly.
- Don't commit your lead lists or results to a public repo. `.gitignore` blocks `.xlsx` and `.csv` files for that reason.

## Contributing

Issues and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md). The tests run offline against a small local test website: `pip install -e ".[dev]" && pytest -q`.

## License

MIT. See [LICENSE](LICENSE).
