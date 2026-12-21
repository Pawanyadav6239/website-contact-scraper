"""Command line: read a company list, crawl every website, write the report."""
import argparse
import csv
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import openpyxl

from . import __version__
from .crawler import crawl_site
from .fetcher import Fetcher, Renderer
from .output import build_records, write_csv, write_json, write_xlsx
from .verify import finalize

WEBSITE_HEADERS = ("website", "web site", "url", "domain", "site", "homepage", "web")
NAME_HEADERS = ("company name", "company", "organisation", "organization", "business name",
                "name")
CITY_HEADERS = ("city", "town", "location")
CACHE_VERSION = 3


# ---------------------------------------------------------------- input
def find_col(header, wanted, override=None):
    low = [str(h or "").strip().lower() for h in header]
    if override:
        if override.strip().lower() in low:
            return low.index(override.strip().lower())
        sys.exit(f"Column '{override}' not found. Columns are: {header}")
    for w in wanted:
        if w in low:
            return low.index(w)
    for w in wanted:
        for i, h in enumerate(low):
            if w in h:
                return i
    return None


def read_input(path, sheet=None, website_col=None):
    """Return (header, rows). The header is the first of the top 15 rows with a website column."""
    if path.lower().endswith(".csv"):
        with open(path, newline="", encoding="utf-8-sig") as f:
            table = list(csv.reader(f))
    else:
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        if sheet and sheet not in wb.sheetnames:
            sys.exit(f"Sheet '{sheet}' not found. Sheets are: {wb.sheetnames}")
        ws = wb[sheet] if sheet else wb.worksheets[0]
        table = [list(r) for r in ws.iter_rows(values_only=True)]
    for hi, row in enumerate(table[:15]):
        if find_col(row, WEBSITE_HEADERS) is not None or (
                website_col and website_col.strip().lower() in [str(c or "").strip().lower()
                                                                for c in row]):
            break
    else:
        sys.exit("Could not find a website column. Use --website-col \"Column Name\" "
                 "(and --sheet \"Tab Name\" for Excel files with several tabs).")
    header = [str(h).strip() if h is not None else "" for h in table[hi]]
    while header and not header[-1]:
        header.pop()
    n = len(header)
    rows = []
    for r in table[hi + 1:]:
        r = list(r[:n]) + [None] * (n - len(r[:n]))
        if any(c not in (None, "") for c in r):
            rows.append(r)
    return header, rows


# ---------------------------------------------------------------- cache
def load_cache(path, refresh):
    if refresh or not os.path.exists(path):
        return {"version": CACHE_VERSION, "sites": {}, "found": {}}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if data.get("version") == CACHE_VERSION:
            return data
    except (ValueError, OSError):
        pass
    print("Cache is from an older version; starting fresh.")
    return {"version": CACHE_VERSION, "sites": {}, "found": {}}


def save_cache(cache, path):
    """Write atomically; retry when OneDrive/antivirus briefly locks the file (Windows)."""
    tmp = path + ".tmp"
    for attempt in range(10):
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(cache, f)
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.5 * (attempt + 1))
    print(f"Warning: could not save progress to {path} (file locked); will try again later.")


# ---------------------------------------------------------------- main
def parse_args(argv=None):
    ap = argparse.ArgumentParser(
        prog="contact-scraper",
        description="Find public business emails, phone numbers and social links on company "
                    "websites listed in an Excel/CSV file (or discovered by web search), "
                    "verify them, score them as leads and write a report.")
    ap.add_argument("input", nargs="?",
                    help=".xlsx or .csv file with a website column (not needed with --discover)")
    g = ap.add_argument_group("input")
    g.add_argument("--sheet", help="Excel tab to read (default: first)")
    g.add_argument("--website-col", help="website column header (default: auto-detect)")
    g.add_argument("--name-col", help="company name column (default: auto-detect)")
    g.add_argument("--city-col", help="city column, used by --find-websites (default: auto)")
    g.add_argument("--where", action="append", default=[], metavar="COLUMN=VALUE1,VALUE2",
                   help="only rows whose COLUMN contains one of the values (case-insensitive). "
                        "Repeat for more filters, e.g. --where \"City=Bengaluru,Vijayawada\"")
    g.add_argument("--limit", type=int, default=0, help="only the first N rows")
    g.add_argument("--exclude", action="append", default=[], metavar="FILE",
                   help="skip companies whose website appears in this .xlsx/.csv (e.g. leads you "
                        "already have). Repeat for several files")
    g = ap.add_argument_group("lead discovery (no input file needed)")
    g.add_argument("--discover", metavar="REGION",
                   help="build the company list by web search. Presets: andhra-pradesh, "
                        "telangana, karnataka, tamil-nadu (or any state name with "
                        "--discover-cities)")
    g.add_argument("--discover-cities", help="comma-separated cities (default: preset list)")
    g.add_argument("--discover-sectors",
                   help="comma-separated sectors (default: CBAM sectors: steel, castings, "
                        "forgings, fasteners, pipes, aluminium, cement, fertilizer...)")
    g.add_argument("--batch-size", type=int, default=0, metavar="N",
                   help="deliver N NEW companies per run (ones not delivered by earlier runs "
                        "with the same --cache). Each run is one batch: its own Excel file "
                        "and, with --gsheet, a new tab in the same Google Sheet")
    g.add_argument("--batches", type=int, default=1, metavar="N",
                   help="with --batch-size: run N batches one after another (stops early when "
                        "no new companies are left)")
    g.add_argument("--target", type=int, default=1000,
                   help="stop searching after this many companies (default 1000)")
    g.add_argument("--search-delay", type=float, default=4.0,
                   help="seconds between web searches (default 4; it slows down automatically "
                        "if the search engine pushes back)")
    g = ap.add_argument_group("crawling")
    g.add_argument("--workers", type=int, default=8, help="sites in parallel (default 8)")
    g.add_argument("--max-pages", type=int, default=6, help="pages per site (default 6)")
    g.add_argument("--delay", type=float, default=1.0,
                   help="seconds between pages of the same site (default 1)")
    g.add_argument("--timeout", type=int, default=15, help="seconds per page (default 15)")
    g.add_argument("--region", default="IN",
                   help="country for phone numbers without +code, e.g. IN, DE, US (default IN)")
    g.add_argument("--render", choices=("off", "auto", "always"), default="off",
                   help="use a headless browser: 'auto' = only for sites where nothing was "
                        "found, 'always' = every site (needs the [render] extra)")
    g.add_argument("--chromium-path", help="use this Chromium binary for --render")
    g.add_argument("--ignore-robots", dest="respect_robots", action="store_false",
                   help="don't check robots.txt (not recommended)")
    g = ap.add_argument_group("verification and enrichment")
    g.add_argument("--smtp-verify", action="store_true",
                   help="ask each mail server whether the mailbox exists (needs outbound port 25)")
    g.add_argument("--find-websites", action="store_true",
                   help="search the web for rows with no website (needs the [discover] extra)")
    g = ap.add_argument_group("output")
    g.add_argument("--out", default="contacts_verified.xlsx",
                   help="output file: .xlsx, .csv or .json (default contacts_verified.xlsx), "
                        "or 'none' to save nothing on this computer (use with --webhook)")
    g.add_argument("--cache", default="scrape_cache.json",
                   help="progress file; run the same command again to resume")
    g.add_argument("--refresh", action="store_true", help="ignore the cache and re-scrape")
    g.add_argument("--sort", choices=("input", "lead", "contact"), default="input",
                   help="row order: as in the input, best lead first, or best contact first")
    g.add_argument("--gsheet", nargs="?", const="", metavar="TITLE",
                   help="also upload the report to Google Drive as a Google Sheet "
                        "(one-time setup, see README)")
    g.add_argument("--webhook", metavar="URL",
                   help="send results straight to a Google Sheet through its Apps Script web app "
                        "(extras/google_sheet_receiver.gs) - no Google Cloud setup needed")
    g.add_argument("--webhook-key", default="", help="KEY set in the Apps Script")
    g.add_argument("--google-credentials", metavar="FILE",
                   help="OAuth client file for --gsheet (default: credentials.json here or "
                        "in ~/.contact_scraper/)")
    g.add_argument("--drive-folder", metavar="FOLDER_ID",
                   help="put the Google Sheet in this Drive folder (ID from the folder's URL)")
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return ap.parse_args(argv)


def main(argv=None):
    opts = parse_args(argv)
    if opts.batches > 1 and not opts.batch_size:
        sys.exit("--batches needs --batch-size.")
    try:
        for n in range(max(1, opts.batches)):
            if n:
                print(f"\n=== Starting batch run {n + 1} of {opts.batches} ===")
                opts.refresh = False
            try:
                run(opts)
            except SystemExit as e:
                if n and "No new companies" in str(e.code):
                    print("No new companies left - stopping.")
                    break
                raise
    except RuntimeError as e:
        sys.exit(f"Error: {e}")
    except KeyboardInterrupt:
        sys.exit("\nStopped. Progress is saved; run the same command again to resume.")


def website_host(value):
    from urllib.parse import urlparse
    v = str(value or "").strip().lower()
    if not v:
        return ""
    return urlparse(v if v.startswith("http") else "https://" + v).netloc.split(":")[0] \
        .removeprefix("www.")


def run(opts):
    if not opts.input and not opts.discover:
        sys.exit("Give an input file, or use --discover REGION to find companies by web search.")
    for path in ([opts.input] if opts.input else []) + opts.exclude:
        if not os.path.exists(path):
            sys.exit(f"File not found: {path}\nYou are in: {os.getcwd()}\n"
                     "Move to the folder that holds the file first (e.g. cd %USERPROFILE%\\Downloads "
                     "on Windows), or give the full path.")
    no_file = opts.out.strip().lower() == "none"
    if no_file and not opts.webhook:
        sys.exit("--out none needs --webhook, otherwise the results would go nowhere.")
    if opts.gsheet is not None and not opts.out.lower().endswith(".xlsx"):
        sys.exit("--gsheet needs an .xlsx --out file.")
    cache = load_cache(opts.cache, opts.refresh)
    excluded = set()
    if opts.exclude:
        from .leadgen import domains_in_file
        for path in opts.exclude:
            excluded |= domains_in_file(path)
        print(f"Excluding {len(excluded)} websites from {len(opts.exclude)} file(s)")

    if opts.discover:
        from .leadgen import LeadGenerator
        split = (lambda v: [x.strip() for x in v.split(",") if x.strip()] if v else None)
        gen = LeadGenerator(opts.discover.strip().lower(), split(opts.discover_sectors),
                            split(opts.discover_cities), exclude_domains=excluded,
                            delay=opts.search_delay)
        delivered_n = len(cache.get("delivered", []))
        target = delivered_n + opts.batch_size if opts.batch_size else opts.target
        leads = gen.run(target, cache.setdefault("discovery", {}),
                        save=lambda: save_cache(cache, opts.cache))
        if not leads:
            sys.exit("Web search found no companies. Check your internet connection, or try "
                     "again later (search engines sometimes rate-limit).")
        header = list(leads[0].keys())
        rows = [[ld.get(k, "") for k in header] for ld in leads]
    else:
        header, rows = read_input(opts.input, opts.sheet, opts.website_col)
    wcol = find_col(header, WEBSITE_HEADERS, opts.website_col)
    ncol = find_col(header, NAME_HEADERS, opts.name_col)
    ccol = find_col(header, CITY_HEADERS, opts.city_col)
    for cond in opts.where:
        if "=" not in cond:
            sys.exit(f"--where needs COLUMN=VALUE, got: {cond}")
        col, vals = cond.split("=", 1)
        ci = find_col(header, (), col)
        wanted = [v.strip().lower() for v in vals.split(",") if v.strip()]
        rows = [r for r in rows if any(w in str(r[ci] or "").lower() for w in wanted)]
        print(f"Filter {col.strip()} = {', '.join(wanted)}: {len(rows)} rows")
    if excluded and not opts.discover:
        before = len(rows)
        rows = [r for r in rows if website_host(r[wcol]) not in excluded]
        print(f"Excluded {before - len(rows)} rows already in --exclude files")
    def delivery_key(r):
        return website_host(r[wcol]) or ("name:" + str(r[ncol] if ncol is not None else r).lower())

    batch_no = None
    if opts.batch_size:
        delivered = set(cache.setdefault("delivered", []))
        rows = [r for r in rows if delivery_key(r) not in delivered][:opts.batch_size]
        batch_no = cache.get("batch_no", 0) + 1
        print(f"Batch {batch_no}: {len(rows)} new companies "
              f"({len(delivered)} delivered in earlier batches)")
        if not rows:
            sys.exit("No new companies left for this batch."
                     + (" Search more by running again later (blocked searches are retried)."
                        if opts.discover else ""))
    if opts.limit:
        rows = rows[:opts.limit]
    if not rows:
        sys.exit("No rows to process.")
    batch_keys = {delivery_key(r) for r in rows}  # before columns are reordered for the report
    results, found = cache["sites"], cache["found"]

    sites = [str(r[wcol] or "").strip() for r in rows]
    sources = ["Input file" if s else "" for s in sites]
    print(f"{len(rows)} rows | website column: '{header[wcol]}'"
          + (f" | name column: '{header[ncol]}'" if ncol is not None else ""))

    # 1. find missing websites
    if opts.find_websites:
        if ncol is None:
            sys.exit("--find-websites needs a company name column (use --name-col).")
        from .discover import WebsiteFinder
        missing = [i for i, s in enumerate(sites) if not s and rows[i][ncol]]
        print(f"Searching the web for {len(missing)} missing websites...")
        finder = None
        for n, i in enumerate(missing, 1):
            name = str(rows[i][ncol]).strip()
            city = str(rows[i][ccol]).strip() if ccol is not None and rows[i][ccol] else ""
            key = f"{name}|{city}".lower()
            if key not in found:
                finder = finder or WebsiteFinder()
                url, conf = finder.find(name, city)
                found[key] = {"url": url, "confidence": conf}
                save_cache(cache, opts.cache)
            if found[key]["url"]:
                sites[i] = found[key]["url"]
                sources[i] = "Found by search"
            if n % 10 == 0:
                print(f"  {n}/{len(missing)} searched")

    # 2. static crawl, in parallel
    fetcher = Fetcher(timeout=opts.timeout, respect_robots=opts.respect_robots)
    todo = sorted({s for s in sites if s} - set(results))
    if opts.render == "always":
        static_todo = []
    else:
        static_todo = todo
    print(f"{len(todo)} websites to scrape ({len(set(results))} already in cache)")
    started = time.time()

    def job(site):
        res = crawl_site(site, fetcher, opts.region, opts.max_pages, opts.delay, "static")
        return finalize(res, opts.smtp_verify)

    with ThreadPoolExecutor(max(1, opts.workers)) as ex:
        futs = {ex.submit(job, s): s for s in static_todo}
        for n, f in enumerate(as_completed(futs), 1):
            try:
                results[futs[f]] = f.result()
            except Exception as e:  # one bad site must not stop the run
                results[futs[f]] = {"status": f"Error: {type(e).__name__}", "emails": [],
                                    "phones": [], "socials": {}, "pages": [], "method": "static"}
            if n % 25 == 0 or n == len(static_todo):
                save_cache(cache, opts.cache)
                rate = n / max(time.time() - started, 1)
                print(f"  {n}/{len(static_todo)} sites  ({rate:.1f}/s)")

    # 3. browser pass
    if opts.render != "off":
        retry = [s for s in sorted({s for s in sites if s})
                 if opts.render == "always" and results.get(s, {}).get("method") != "rendered"
                 or opts.render == "auto" and not results.get(s, {}).get("emails")
                 and not results.get(s, {}).get("phones")
                 and results.get(s, {}).get("status") != "Blocked by robots.txt"
                 and results.get(s, {}).get("method") != "rendered"]
        if retry:
            print(f"Rendering {len(retry)} sites in a headless browser...")
            renderer = Renderer(fetcher, timeout=opts.timeout + 5,
                                executable_path=opts.chromium_path)
            try:
                for n, s in enumerate(retry, 1):
                    try:
                        res = finalize(crawl_site(s, renderer, opts.region, opts.max_pages,
                                                  opts.delay, "rendered"), opts.smtp_verify)
                    except Exception as e:
                        res = {"status": f"Error: {type(e).__name__}", "emails": [], "phones": [],
                               "socials": {}, "pages": [], "method": "rendered"}
                    old = results.get(s)
                    if (not old or res.get("emails") or res.get("phones")
                            or not (old.get("emails") or old.get("phones"))):
                        results[s] = res
                    if n % 10 == 0 or n == len(retry):
                        save_cache(cache, opts.cache)
                        print(f"  {n}/{len(retry)} rendered")
            finally:
                renderer.close()

    save_cache(cache, opts.cache)

    # 4. report
    if ncol is not None and ncol != 0:  # put the company name first for the contacts sheet
        order = [ncol] + [i for i in range(len(header)) if i != ncol]
        header = [header[i] for i in order]
        rows = [[r[i] for i in order] for r in rows]
    companies, contacts = build_records(header, rows, sites, sources, results)
    if opts.sort == "lead":
        companies.sort(key=lambda c: -(c["Lead Score"] or -1))
    elif opts.sort == "contact":
        companies.sort(key=lambda c: (-(c["Email Score"] or -1), -(c["Phone Score"] or -1)))
    out = opts.out
    if batch_no and not no_file:
        stem, ext = os.path.splitext(out)
        out = f"{stem}_batch{batch_no}{ext}"
    hot = sum(1 for c in companies if c["Lead Priority"] == "Hot")
    warm = sum(1 for c in companies if c["Lead Priority"] == "Warm")
    if no_file:
        print(f"Leads: Hot {hot} | Warm {warm}  ({len(contacts)} contacts from "
              f"{len(companies)} companies)")
    elif out.lower().endswith(".csv"):
        write_csv(companies, out)
    elif out.lower().endswith(".json"):
        write_json(companies, contacts, out)
    else:
        counts = write_xlsx(companies, contacts, out)
        print(f"Verified {counts['Verified']} | Partial {counts['Partial']} | "
              f"Not found {counts['Not found']}")
        print(f"Leads: Hot {hot} | Warm {warm}")
    if not no_file:
        print(f"Saved {out}  ({len(contacts)} contacts from {len(companies)} companies)")
    if opts.webhook:
        from .gsheets import post_to_webhook
        tab = (f"Batch {batch_no} - " if batch_no else "Leads - ") + time.strftime("%d %b %Y")
        link = post_to_webhook(opts.webhook, opts.webhook_key, tab, companies)
        print(f"Sent to Google Sheet: {link}  (tab: {tab})")
    if opts.gsheet is not None and batch_no:
        from .gsheets import add_batch_tab
        book = opts.gsheet or os.path.splitext(os.path.basename(opts.out))[0]
        tab = f"Batch {batch_no} - " + time.strftime("%d %b %Y")
        sid, link = add_batch_tab(companies, tab, cache.get("gsheet_id"), book,
                                  opts.google_credentials, opts.drive_folder)
        cache["gsheet_id"] = sid
        print(f"Google Sheet: {link}  (new tab: {tab})")
    elif opts.gsheet is not None:
        from .gsheets import upload_as_sheet
        title = opts.gsheet or os.path.splitext(os.path.basename(out))[0] \
            + time.strftime(" (%Y-%m-%d %H:%M)")
        link = upload_as_sheet(out, title, opts.google_credentials, opts.drive_folder)
        print(f"Google Sheet: {link}")
    if batch_no:  # only now: a failed upload means the batch is delivered again next run
        cache["delivered"] = sorted(set(cache.get("delivered", [])) | batch_keys)
        cache["batch_no"] = batch_no
        save_cache(cache, opts.cache)
        print(f"Batch {batch_no} done. Run the same command again for the next "
              f"{opts.batch_size} companies.")


if __name__ == "__main__":
    main()
