"""
Website Contact Scraper

Reads a list of companies (Excel .xlsx or .csv) that has a website column,
visits each company's own website (home page + up to 3 contact/about pages),
extracts public business emails and phone numbers, checks them, and writes
an Excel file with a status for every row.

    pip install -r requirements.txt
    python contact_scraper.py companies.xlsx --limit 50

See README.md for all options.
"""
import argparse
import csv
import json
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import dns.resolver
import openpyxl
import phonenumbers
import requests
from bs4 import BeautifulSoup
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

USER_AGENT = ("Mozilla/5.0 (compatible; WebsiteContactScraper/1.0; "
              "+https://github.com/Pawanyadav6239/website-contact-scraper)")
CONTACT_WORDS = ("contact", "reach", "enquiry", "inquiry", "about", "connect", "support")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"\+?\d[\d\s\-.()]{8,18}\d")
BAD_EMAIL_PARTS = ("example.", "sentry", "wixpress", "@2x", ".png", ".jpg", ".jpeg", ".gif",
                   ".webp", ".svg", "domain.com", "yourname", "email.com", "godaddy")
FREE_MAIL = ("gmail.", "yahoo.", "hotmail.", "outlook.", "rediffmail.", "live.", "aol.", "icloud.")
DIRECTORY_HOSTS = ("kompass.", "indiamart.", "tradeindia.", "justdial.", "exportersindia.",
                   "yellowpages.", "linkedin.", "facebook.")
ROLE_PRIORITY = ("export", "sales", "marketing", "info", "contact", "enquiry", "inquiry", "business")
WEBSITE_HEADERS = ("website", "web site", "url", "domain", "site")
NAME_HEADERS = ("company name", "company", "organisation", "organization", "name")

_mx_cache, _robots_cache, _lock = {}, {}, threading.Lock()


# ---------------------------------------------------------------- checks

def has_mail_server(domain):
    """True if the domain publishes MX (or at least A) DNS records."""
    with _lock:
        if domain in _mx_cache:
            return _mx_cache[domain]
    ok = False
    for rtype in ("MX", "A"):
        try:
            ok = bool(dns.resolver.resolve(domain, rtype, lifetime=6))
            break
        except Exception:
            continue
    with _lock:
        _mx_cache[domain] = ok
    return ok


def robots_allows(url, enabled):
    if not enabled:
        return True
    p = urlparse(url)
    base = f"{p.scheme}://{p.netloc}"
    with _lock:
        rp = _robots_cache.get(base)
    if rp is None:
        rp = RobotFileParser()
        try:
            r = requests.get(base + "/robots.txt", headers={"User-Agent": USER_AGENT}, timeout=8)
            rp.parse(r.text.splitlines() if r.ok else [])
        except requests.RequestException:
            rp.parse([])
        with _lock:
            _robots_cache[base] = rp
    return rp.can_fetch(USER_AGENT, url)


# ---------------------------------------------------------------- scraping

def norm_url(site):
    site = (site or "").strip()
    if not site:
        return None
    return site if site.startswith("http") else "https://" + site


def fetch(url, timeout, respect_robots):
    for u in (url, url.replace("https://", "http://", 1)):
        if not robots_allows(u, respect_robots):
            return None, None, "Blocked by robots.txt"
        try:
            r = requests.get(u, headers={"User-Agent": USER_AGENT}, timeout=timeout,
                             allow_redirects=True)
            if r.ok and "html" in r.headers.get("content-type", "text/html"):
                return r.url, r.text, None
        except requests.RequestException:
            continue
    return None, None, "Website not reachable"


def extract(html):
    soup = BeautifulSoup(html, "html.parser")
    emails, phones = set(), set()
    for a in soup.select("a[href]"):
        h = a["href"].strip()
        if h.lower().startswith("mailto:"):
            emails.add(h[7:].split("?")[0])
        elif h.lower().startswith("tel:"):
            phones.add(h[4:])
    text = soup.get_text(" ", strip=True)
    deob = re.sub(r"\s*[\[\(]\s*at\s*[\]\)]\s*", "@", text, flags=re.I)
    deob = re.sub(r"\s*[\[\(]\s*dot\s*[\]\)]\s*", ".", deob, flags=re.I)
    emails.update(EMAIL_RE.findall(deob))
    phones.update(PHONE_RE.findall(text))
    return soup, emails, phones


def clean_emails(emails, site_domain):
    out = []
    for e in emails:
        e = e.strip().strip(".,;:").lower()
        if not EMAIL_RE.fullmatch(e) or any(b in e for b in BAD_EMAIL_PARTS):
            continue
        dom = e.split("@", 1)[1]
        if not has_mail_server(dom):
            continue
        on_site = bool(site_domain) and (dom == site_domain or dom.endswith("." + site_domain)
                                         or site_domain.endswith("." + dom))
        kind = "Company domain" if on_site else ("Free mail" if dom.startswith(FREE_MAIL)
                                                 else "Other domain")
        prio = next((i for i, p in enumerate(ROLE_PRIORITY) if e.startswith(p)), 99)
        out.append((0 if on_site else 1, prio, e, kind))
    out.sort()
    seen, res = set(), []
    for _, _, e, k in out:
        if e not in seen:
            seen.add(e)
            res.append((e, k))
    return res


def clean_phones(phones, region):
    res, seen = [], set()
    for p in phones:
        digits = re.sub(r"\D", "", p)
        if not 8 <= len(digits) <= 15:
            continue
        try:
            num = phonenumbers.parse(p, region)
        except phonenumbers.NumberParseException:
            continue
        if not phonenumbers.is_valid_number(num):
            continue
        fmt = phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.INTERNATIONAL)
        if fmt in seen:
            continue
        seen.add(fmt)
        t = phonenumbers.number_type(num)
        kind = {phonenumbers.PhoneNumberType.MOBILE: "Mobile",
                phonenumbers.PhoneNumberType.TOLL_FREE: "Toll-free"}.get(t, "Landline/Other")
        res.append((fmt, kind))
    res.sort(key=lambda x: {"Landline/Other": 0, "Mobile": 1, "Toll-free": 2}[x[1]])
    return res


def scrape_company(site, opts):
    start = norm_url(site)
    if not start:
        return {"site_status": "No website"}
    host = urlparse(start).netloc.lower().removeprefix("www.")
    directory = any(d in host for d in DIRECTORY_HOSTS)
    final, html, err = fetch(start, opts.timeout, opts.respect_robots)
    if not html:
        return {"site_status": err}
    site_domain = urlparse(final).netloc.lower().removeprefix("www.")
    soup, emails, phones = extract(html)
    pages, links = [final], []
    for a in soup.select("a[href]"):
        label = (a.get_text() + " " + a["href"]).lower()
        if any(w in label for w in CONTACT_WORDS):
            u = urljoin(final, a["href"]).split("#")[0]
            if urlparse(u).netloc.lower().removeprefix("www.") == site_domain and u not in links:
                links.append(u)
    for u in links[:3]:
        time.sleep(opts.delay)
        _, h, _ = fetch(u, opts.timeout, opts.respect_robots)
        if h:
            _, e2, p2 = extract(h)
            emails |= e2
            phones |= p2
            pages.append(u)
    return {"site_status": "Directory listing (not company site)" if directory else "Scraped",
            "emails": clean_emails(emails, site_domain),
            "phones": clean_phones(phones, opts.region),
            "pages": pages}


# ---------------------------------------------------------------- input / output

def find_col(header, wanted, override):
    low = [str(h or "").strip().lower() for h in header]
    if override:
        if override.lower() in low:
            return low.index(override.lower())
        sys.exit(f"Column '{override}' not found. Columns are: {header}")
    for w in wanted:
        for i, h in enumerate(low):
            if h == w:
                return i
    for w in wanted:
        for i, h in enumerate(low):
            if w in h:
                return i
    return None


def read_input(path, sheet, website_col):
    if path.lower().endswith(".csv"):
        with open(path, newline="", encoding="utf-8-sig") as f:
            table = [r for r in csv.reader(f)]
    else:
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        ws = wb[sheet] if sheet else wb.worksheets[0]
        table = [list(r) for r in ws.iter_rows(values_only=True)]
    # header = first row (of the first 15) that has a website-like column
    for hi, row in enumerate(table[:15]):
        if find_col(row, WEBSITE_HEADERS, None) is not None or (
                website_col and website_col.lower() in [str(c or "").lower() for c in row]):
            break
    else:
        sys.exit("Could not find a website column. Pass --website-col \"Your Column Name\" "
                 "(and --sheet for Excel files with several tabs).")
    header = [str(h).strip() if h is not None else "" for h in table[hi]]
    while header and not header[-1]:
        header.pop()
    rows = [list(r[:len(header)]) + [None] * (len(header) - len(r[:len(header)]))
            for r in table[hi + 1:] if any(c not in (None, "") for c in r)]
    return header, rows


def write_excel(header, rows, wcol, cache, out):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Contacts"
    new = ["Primary Email", "Email Type", "Other Emails", "Primary Phone", "Phone Type",
           "Other Phones", "Website Status", "Overall Status", "Source Pages"]
    ws.append(header + new)
    fills = {"Verified": "C6EFCE", "Partial": "FFEB9C", "Not found": "FFC7CE"}
    status_col = len(header) + 8
    counts = {k: 0 for k in fills}
    for r in rows:
        c = cache.get(str(r[wcol] or "").strip(), {})
        em, ph = c.get("emails", []), c.get("phones", [])
        overall = "Verified" if em and ph else ("Partial" if em or ph else "Not found")
        counts[overall] += 1
        ws.append(list(r) + [
            em[0][0] if em else "", em[0][1] if em else "", ", ".join(e[0] for e in em[1:5]),
            ph[0][0] if ph else "", ph[0][1] if ph else "", ", ".join(p[0] for p in ph[1:5]),
            c.get("site_status", "Not scraped"), overall, " | ".join(c.get("pages", []))])
        ws.cell(ws.max_row, status_col).fill = PatternFill("solid", fgColor=fills[overall])
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E78")
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    for i in range(1, ws.max_column + 1):
        ws.column_dimensions[get_column_letter(i)].width = 22
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = ws.dimensions

    s = wb.create_sheet("Summary")
    s.append(["Metric", "Count"])
    s.append(["Total rows", len(rows)])
    for k, v in counts.items():
        s.append([k, v])
    s.append([])
    s.append(["Status", "Meaning"])
    s.append(["Verified", "Email (domain accepts mail) AND valid phone found on the website"])
    s.append(["Partial", "Only an email or only a phone was found"])
    s.append(["Not found", "Site unreachable, blocked by robots.txt, or no contacts published"])
    s.append(["Email check", "The email's domain has mail (MX) records. The mailbox itself is not tested."])
    s.column_dimensions["A"].width = 16
    s.column_dimensions["B"].width = 80
    wb.save(out)
    return counts


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description="Scrape public business emails and phone numbers "
                                             "from company websites listed in an Excel/CSV file.")
    ap.add_argument("input", help=".xlsx or .csv file with a website column")
    ap.add_argument("--sheet", help="Excel sheet name (default: first sheet)")
    ap.add_argument("--website-col", help="website column header (default: auto-detect)")
    ap.add_argument("--region", default="IN",
                    help="default country code for phone numbers without +prefix (default: IN)")
    ap.add_argument("--limit", type=int, default=0, help="only process the first N rows")
    ap.add_argument("--workers", type=int, default=8, help="parallel websites (default: 8)")
    ap.add_argument("--timeout", type=int, default=15, help="seconds per page (default: 15)")
    ap.add_argument("--delay", type=float, default=1.0,
                    help="seconds between pages on the same site (default: 1)")
    ap.add_argument("--ignore-robots", dest="respect_robots", action="store_false",
                    help="do not check robots.txt (not recommended)")
    ap.add_argument("--out", default="contacts_verified.xlsx", help="output Excel file")
    ap.add_argument("--cache", default="scrape_cache.json",
                    help="progress file; rerun the same command to resume")
    opts = ap.parse_args()

    header, rows = read_input(opts.input, opts.sheet, opts.website_col)
    wcol = find_col(header, WEBSITE_HEADERS, opts.website_col)
    if opts.limit:
        rows = rows[:opts.limit]
    cache = {}
    if os.path.exists(opts.cache):
        with open(opts.cache, encoding="utf-8") as f:
            cache = json.load(f)
    todo = sorted({str(r[wcol] or "").strip() for r in rows} - set(cache) - {""})
    print(f"{len(rows)} rows | website column: '{header[wcol]}' | "
          f"{len(todo)} sites to scrape ({len(cache)} already cached)")

    with ThreadPoolExecutor(opts.workers) as ex:
        futs = {ex.submit(scrape_company, s, opts): s for s in todo}
        for i, f in enumerate(as_completed(futs), 1):
            try:
                res = f.result()
            except Exception as e:  # keep going on any single-site failure
                res = {"site_status": f"Error: {type(e).__name__}"}
            cache[futs[f]] = res
            if i % 25 == 0 or i == len(todo):
                with open(opts.cache, "w", encoding="utf-8") as fh:
                    json.dump(cache, fh)
                print(f"  {i}/{len(todo)} sites done")

    counts = write_excel(header, rows, wcol, cache, opts.out)
    print(f"Saved {opts.out}: {counts}")


if __name__ == "__main__":
    main()
