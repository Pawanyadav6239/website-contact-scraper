# Website Contact Scraper

[![tests](https://github.com/Pawanyadav6239/website-contact-scraper/actions/workflows/tests.yml/badge.svg)](https://github.com/Pawanyadav6239/website-contact-scraper/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

Turn a list of company websites into an Excel sheet of **public business emails and phone numbers**, with each contact checked and every row given a status.

Built for B2B lead research (for example, finding exporters affected by the EU CBAM), but it works with any list of companies.

## What it does

For each website in your file it:

1. Opens the home page and up to 3 contact/about pages on the same site.
2. Collects emails (including `name [at] company [dot] com` style) and phone numbers.
3. Checks them:
   - **Email:** the domain must accept mail (MX record). Company-domain addresses such as `export@` or `sales@` are listed first; Gmail/Yahoo are labelled *Free mail*.
   - **Phone:** must be a valid number. It's formatted internationally (`+91 98xxx xxxxx`) and labelled Mobile, Landline or Toll-free.
4. Writes an Excel file with all your original columns plus the found contacts, and a colour-coded status:

| Status | Meaning |
|---|---|
| 🟢 Verified | Email **and** phone found |
| 🟡 Partial | Only one of them found |
| 🔴 Not found | Site down, blocked by robots.txt, or no contacts published |

It respects `robots.txt` and waits between pages on the same site by default.

## How it works

```
companies.xlsx ──► read rows ──► for each website (8 in parallel)
                                   ├─ check robots.txt
                                   ├─ home page + up to 3 contact/about pages
                                   ├─ pull emails & phones
                                   └─ check: email domain has mail server · phone is valid
                                 ──► contacts_verified.xlsx (+ Summary sheet)
```

## Example output

| Company Name | Website | Primary Email | Email Type | Primary Phone | Phone Type | Overall Status |
|---|---|---|---|---|---|---|
| Acme Steel Pvt Ltd | acme-steel.in | export@acme-steel.in | Company domain | +91 11 4710 8000 | Landline/Other | 🟢 Verified |
| Bright Alloys | brightalloys.in | info@brightalloys.in | Company domain | | | 🟡 Partial |
| Old Foundry Co | oldfoundry.in | | | | | 🔴 Not found |

*(Made-up rows for illustration.)* Extra columns: Other Emails, Other Phones, Website Status, Source Pages.

## Install

Python 3.10+

```bash
pip install -r requirements.txt
```

## Use

Your file needs a column with the website (named `Website`, `URL`, `Domain` or similar). Any other columns are kept as they are.

```bash
# try it on the first 50 rows
python contact_scraper.py companies.xlsx --limit 50

# full run
python contact_scraper.py companies.xlsx

# CSV works too
python contact_scraper.py example_companies.csv
```

The output is `contacts_verified.xlsx` (sheets: **Contacts** and **Summary**).

If the run stops, run the same command again. It resumes from `scrape_cache.json`.

### Options

| Option | Default | What it does |
|---|---|---|
| `--sheet NAME` | first sheet | Excel tab to read |
| `--website-col NAME` | auto-detect | Header of the website column |
| `--region CC` | `IN` | Country for phone numbers written without `+code` (e.g. `DE`, `US`) |
| `--limit N` | all | Only process the first N rows |
| `--workers N` | 8 | Websites scraped in parallel |
| `--delay S` | 1 | Seconds between pages on the same site |
| `--timeout S` | 15 | Seconds to wait for a page |
| `--out FILE` | `contacts_verified.xlsx` | Output file |
| `--ignore-robots` | off | Skip the robots.txt check (not recommended) |

## Limits

- "Verified" means the email's **domain** accepts mail. It doesn't prove the exact mailbox exists, because testing that without sending an email gets you blocked.
- Sites that load their contacts with JavaScript, or hide them behind a form, return *Not found*.
- Expect roughly 50–70% of rows to come back Verified or Partial.

## FAQ

**Can it find a named person, like the export manager?**
No. It only collects what's published on the company's own website, which is usually general addresses like `info@` or `sales@`. For named decision-makers, use a data provider such as Apollo or ZoomInfo.

**It's slow. Can I speed it up?**
Raise `--workers` (for example 16). Keep `--delay` at 1 or more so you don't overload small company sites.

**Many rows say "Website not reachable".**
Some sites are down, very slow (raise `--timeout`), or block scripts. Re-running only retries sites that aren't in the cache, so delete `scrape_cache.json` to retry everything.

**My file has the website in a column called "Link".**
Pass `--website-col "Link"`.

## Use it responsibly

- Only collect contacts that companies publish for business enquiries, and follow each site's terms.
- If you email people in the EU/UK, GDPR applies. Have a legitimate-interest basis and include an opt-out in every email. Check India's DPDP Act and other local laws too.
- Don't commit your input lists or scraped results to a public repo. `.gitignore` blocks `.xlsx`/`.csv` files for that reason.

## Contributing

Issues and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md). Tests run offline with `pytest -q`.

## License

MIT. See [LICENSE](LICENSE).
