"""Crawl one company website: home page, then the most promising contact pages."""
import re
import time
from urllib.parse import urlparse

from .extractors import extract

LINK_HINTS = {
    "contact": 10, "contact-us": 10, "contactus": 10, "get-in-touch": 8, "reach-us": 8,
    "enquiry": 7, "inquiry": 7, "enquire": 7, "touch": 4, "support": 3, "office": 3,
    "location": 3, "branch": 3, "about": 4, "about-us": 4, "company": 2, "who-we-are": 3,
    "export": 3, "sales": 3, "team": 2, "connect": 3, "address": 4, "imprint": 6,
    "impressum": 6, "kontakt": 9, "contacto": 9, "contato": 9,
    # pages that show who they sell to (used for lead signals)
    "global": 2, "presence": 2, "international": 2, "markets": 2, "clients": 1,
    "certificat": 2, "quality": 1, "sustainab": 2,
}
COMMON_PATHS = ("/contact", "/contact-us", "/contactus", "/contact.html", "/contact-us.html",
                "/about-us")
SKIP_EXT = (".pdf", ".jpg", ".jpeg", ".png", ".gif", ".zip", ".doc", ".docx", ".xls", ".xlsx",
            ".mp4", ".svg", ".webp")
LOC_RE = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>", re.I)


def host_of(url):
    return urlparse(url).netloc.lower().split(":")[0].removeprefix("www.")


def link_score(url, text):
    hay = (urlparse(url).path + " " + (text or "")).lower().replace(" ", "-")
    return sum(w for k, w in LINK_HINTS.items() if k in hay)


def rank_links(links, host):
    best = {}
    for url, text in links:
        if host_of(url) != host or url.lower().endswith(SKIP_EXT):
            continue
        u = url.rstrip("/")
        s = link_score(u, text)
        if s > 0 and s > best.get(u, 0):
            best[u] = s
    return [u for u, _ in sorted(best.items(), key=lambda kv: (-kv[1], len(kv[0])))]


class Aggregate:
    def __init__(self):
        self.emails, self.phones, self.socials = {}, {}, {}
        self.address = self.org_name = None
        self.pages = []
        self.signals = {}

    def add(self, page, url, contact_page):
        self.pages.append(url)
        for kind, store in (("emails", self.emails), ("phones", self.phones)):
            for value, sources in page[kind].items():
                e = store.setdefault(value, {"sources": set(), "pages": 0, "contact_page": False})
                e["sources"] |= sources
                e["pages"] += 1
                e["contact_page"] = e["contact_page"] or contact_page
        for k, v in page["socials"].items():
            self.socials.setdefault(k, v)
        for k, words in page.get("signals", {}).items():
            self.signals.setdefault(k, set()).update(words)
        self.address = self.address or page["address"]
        self.org_name = self.org_name or page["org_name"]

    def result(self, status, method, final_url):
        def ser(store, key):
            return [{key: v, "sources": sorted(d["sources"]), "pages": d["pages"],
                     "contact_page": d["contact_page"]} for v, d in store.items()]
        return {"status": status, "method": method, "final_url": final_url,
                "pages": self.pages, "emails": ser(self.emails, "email"),
                "phones": ser(self.phones, "number"), "socials": self.socials,
                "address": self.address, "org_name": self.org_name,
                "signals": {k: sorted(v) for k, v in self.signals.items()}}


def empty_result(status, method="static"):
    return {"status": status, "method": method, "final_url": None, "pages": [], "emails": [],
            "phones": [], "socials": {}, "address": None, "org_name": None, "signals": {}}


def crawl_site(site, client, region="IN", max_pages=6, delay=1.0, method="static"):
    """client is a Fetcher or Renderer (anything with get() and get_site())."""
    final, html, err = client.get_site(site)
    if not html:
        return empty_result(err, method)
    host = host_of(final)
    base = f"{urlparse(final).scheme}://{urlparse(final).netloc}"
    agg = Aggregate()
    home = extract(html, final, region)
    agg.add(home, final, contact_page=False)

    queue = rank_links(home["links"], host)
    if not queue:  # no contact-looking links: try the sitemap, then common paths
        sm = None
        if getattr(client, "reads_sitemaps", False):
            _, sm, _ = client.get(base + "/sitemap.xml")
        if sm:
            locs = [(u, "") for u in LOC_RE.findall(sm)]
            queue = rank_links(locs, host)
        if not queue:
            queue = [base + p for p in COMMON_PATHS[:3]]

    seen = {final.rstrip("/")}
    for url in queue:
        if len(agg.pages) >= max_pages:
            break
        if url in seen:
            continue
        seen.add(url)
        time.sleep(delay)
        f, h, _ = client.get(url)
        if h:
            agg.add(extract(h, f, region), f, contact_page=True)
    return agg.result("Scraped", method, final)
