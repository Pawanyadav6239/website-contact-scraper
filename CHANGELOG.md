# Changelog

## 1.0.0 – 2026-12-18
- First public release.
- Reads `.xlsx` / `.csv` and auto-detects the website column.
- Scrapes the home page plus up to 3 contact/about pages per site.
- Email checks: mail (MX) records, company vs free-mail labelling, `[at]`/`[dot]` de-obfuscation.
- Phone checks: validity, international format, Mobile/Landline/Toll-free type.
- Colour-coded Excel output with a Summary sheet.
- Respects robots.txt, adds a delay per site, resumes from cache.
