"""HTTP fetching: retries, robots.txt, size cap, and an optional headless browser."""
import threading
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from . import __version__

USER_AGENT = (f"Mozilla/5.0 (compatible; WebsiteContactScraper/{__version__}; "
              "+https://github.com/Pawanyadav6239/website-contact-scraper)")
MAX_BYTES = 3_000_000  # stop reading a page after ~3 MB


def site_candidates(site):
    """URLs to try for a website value like 'acme.com', 'www.acme.com' or 'https://acme.com/'."""
    site = (site or "").strip().rstrip("/")
    if not site:
        return []
    if site.startswith(("http://", "https://")):
        urls = [site]
        if site.startswith("https://"):
            urls.append("http://" + site[8:])
        return urls
    urls = [f"https://{site}", f"http://{site}"]
    if not site.lower().startswith("www."):
        urls.insert(1, f"https://www.{site}")
    return urls


class Fetcher:
    """Thread-safe page fetcher shared by all workers."""

    reads_sitemaps = True

    def __init__(self, timeout=15, respect_robots=True, user_agent=USER_AGENT):
        self.timeout = timeout
        self.respect_robots = respect_robots
        self.user_agent = user_agent
        self.session = requests.Session()
        retry = Retry(total=2, connect=2, read=1, backoff_factor=0.6,
                      status_forcelist=(429, 500, 502, 503, 504),
                      allowed_methods=("GET", "HEAD"), respect_retry_after_header=True)
        adapter = HTTPAdapter(max_retries=retry, pool_connections=64, pool_maxsize=64)
        self.session.mount("http://", adapter)
        self.session.mount("https://", adapter)
        self.session.headers.update({
            "User-Agent": user_agent,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en;q=0.9",
        })
        self._robots = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------ robots.txt
    def allowed(self, url):
        if not self.respect_robots:
            return True
        p = urlparse(url)
        base = f"{p.scheme}://{p.netloc}"
        with self._lock:
            rp = self._robots.get(base)
        if rp is None:
            rp = RobotFileParser()
            try:
                r = self.session.get(base + "/robots.txt", timeout=8)
                rp.parse(r.text.splitlines() if r.status_code == 200 else [])
            except requests.RequestException:
                rp.parse([])
            with self._lock:
                self._robots[base] = rp
        return rp.can_fetch(self.user_agent, url)

    # ------------------------------------------------------------ fetching
    def get(self, url, timeout=None):
        """Return (final_url, html, error). Exactly one of html / error is set."""
        if not self.allowed(url):
            return None, None, "Blocked by robots.txt"
        try:
            with self.session.get(url, timeout=timeout or self.timeout, stream=True,
                                  allow_redirects=True) as r:
                if r.status_code >= 400:
                    return None, None, f"HTTP {r.status_code}"
                ctype = r.headers.get("content-type", "").lower()
                if ctype and "html" not in ctype and "xml" not in ctype:
                    return None, None, "Not an HTML page"
                body = bytearray()
                for chunk in r.iter_content(65536):
                    body.extend(chunk)
                    if len(body) > MAX_BYTES:
                        break
                return r.url, bytes(body).decode(r.encoding or "utf-8", errors="replace"), None
        except requests.exceptions.SSLError:
            return None, None, "SSL error"
        except requests.exceptions.Timeout:
            return None, None, "Timed out"
        except requests.RequestException:
            return None, None, "Website not reachable"

    def get_site(self, site):
        """Try https, www and http variants of a website until one loads."""
        err = "No website"
        for url in site_candidates(site):
            final, html, err = self.get(url)
            if html:
                return final, html, None
            if err == "Blocked by robots.txt":
                break
        return None, None, err


class Renderer:
    """Headless Chromium (Playwright) for sites that build their contact details with JavaScript.

    Not thread-safe: use from one thread only.
    """

    def __init__(self, fetcher, timeout=20, executable_path=None):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as e:
            raise RuntimeError("Browser mode needs Playwright:  pip install playwright  "
                               "and then  playwright install chromium") from e
        self.fetcher = fetcher
        self.timeout_ms = timeout * 1000
        self._pw = sync_playwright().start()
        kwargs = {"executable_path": executable_path} if executable_path else {}
        self._browser = self._pw.chromium.launch(**kwargs)
        self._context = self._browser.new_context(user_agent=fetcher.user_agent)

    def get(self, url, timeout=None):
        if not self.fetcher.allowed(url):
            return None, None, "Blocked by robots.txt"
        page = self._context.new_page()
        try:
            resp = page.goto(url, timeout=self.timeout_ms, wait_until="domcontentloaded")
            if resp is not None and resp.status >= 400:
                return None, None, f"HTTP {resp.status}"
            try:
                page.wait_for_load_state("networkidle", timeout=5000)
            except Exception:
                pass
            return page.url, page.content(), None
        except Exception:
            return None, None, "Render failed"
        finally:
            page.close()

    def get_site(self, site):
        err = "No website"
        for url in site_candidates(site):
            final, html, err = self.get(url)
            if html:
                return final, html, None
        return None, None, err

    def close(self):
        try:
            self._context.close()
            self._browser.close()
        finally:
            self._pw.stop()
