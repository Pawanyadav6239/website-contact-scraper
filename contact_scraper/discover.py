"""Find a company's website when the input row doesn't have one (optional, uses web search)."""
import re
import time
from urllib.parse import urlparse

SKIP_HOSTS = ("kompass.", "indiamart.", "tradeindia.", "justdial.", "exportersindia.",
              "yellowpages.", "linkedin.", "facebook.", "instagram.", "twitter.", "x.com",
              "youtube.", "wikipedia.", "zaubacorp.", "tofler.", "falconebiz.", "dnb.com",
              "crunchbase.", "glassdoor.", "ambitionbox.", "bloomberg.", "zoominfo.",
              "volza.", "seair.", "eximpedia.", "google.", "amazon.", "alibaba.", "made-in-")
STOP_WORDS = {"pvt", "private", "ltd", "limited", "llp", "inc", "co", "company", "the", "and",
              "industries", "industry", "international", "enterprises", "india", "group",
              "corporation", "corp", "gmbh", "llc", "sa", "spa", "bv"}


def name_tokens(name):
    return [t for t in re.findall(r"[a-z0-9]+", (name or "").lower())
            if len(t) >= 3 and t not in STOP_WORDS]


class WebsiteFinder:
    def __init__(self, delay=2.0):
        try:
            from ddgs import DDGS
        except ImportError as e:
            raise RuntimeError("Website search needs the 'ddgs' package:  "
                               "pip install ddgs") from e
        self._ddgs = DDGS()
        self.delay = delay

    def find(self, name, city=None):
        """Return (homepage_url, confidence 0-100) or (None, 0)."""
        tokens = name_tokens(name)
        if not tokens:
            return None, 0
        query = f"{name} {city or ''} official website".strip()
        try:
            results = self._ddgs.text(query, max_results=8) or []
        except Exception:
            results = []
        time.sleep(self.delay)
        for r in results:
            url = r.get("href") or r.get("url") or ""
            p = urlparse(url)
            host = p.netloc.lower().removeprefix("www.")
            if not host or any(s in host for s in SKIP_HOSTS):
                continue
            host_hits = sum(t in host.replace("-", "") for t in tokens)
            title_hits = sum(t in (r.get("title") or "").lower() for t in tokens)
            if host_hits == 0 and title_hits < max(1, len(tokens) - 1):
                continue
            conf = min(95, 40 + 25 * host_hits + 10 * title_hits)
            return f"{p.scheme}://{p.netloc}", conf
        return None, 0
