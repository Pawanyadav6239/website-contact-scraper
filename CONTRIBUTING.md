# Contributing

Thanks for helping improve Website Contact Scraper.

1. Fork the repo and create a branch.
2. Install: `pip install -e ".[dev]"` (add `playwright` and run `playwright install chromium` to run the browser test)
3. Make your change and add a test in `tests/` if you can.
4. Run `pytest -q`. The tests work offline.
5. Open a pull request explaining what changed and why.

**Please don't** include real lead lists, scraped contacts or personal data in issues, tests or pull requests.

Ideas that would help:
- More languages in the contact-page ranking (`contact_scraper/crawler.py`)
- More countries' phone formats in the tests
- A Google Sheets input/output option
- Email pattern detection (e.g. firstname.lastname@) for named contacts
