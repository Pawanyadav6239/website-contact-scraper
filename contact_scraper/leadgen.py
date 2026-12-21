"""Generate a fresh company list by searching the web (sector x city), no input file needed."""
import re
import time
from urllib.parse import urlparse

from .discover import SKIP_HOSTS as DIRECTORY_HOSTS

# Sectors covered by the EU CBAM, phrased the way Indian manufacturers describe themselves.
CBAM_SECTORS = [
    "steel manufacturer", "iron castings foundry", "steel forgings", "fasteners bolts nuts",
    "steel pipes tubes", "steel wire manufacturer", "structural steel fabrication",
    "TMT bars rolling mill", "sponge iron plant", "ferro alloys", "stainless steel products",
    "aluminium extrusion", "aluminium castings", "aluminium conductors", "cement plant",
    "fertilizer manufacturer", "steel flanges fittings", "engineering exporter",
]

REGIONS = {
    "andhra-pradesh": {
        "state": "Andhra Pradesh",
        "cities": ["Visakhapatnam", "Vijayawada", "Guntur", "Nellore", "Tirupati", "Sri City",
                   "Kurnool", "Anantapur", "Kakinada", "Rajahmundry", "Chittoor", "Kadapa",
                   "Ongole", "Srikakulam", "Vizianagaram", "Eluru", "Hindupur",
                   "Machilipatnam", "Bhimavaram", "Nandyal", "Anakapalli", "Gajuwaka",
                   "Tadepalligudem", "Proddatur", "Madanapalle"],
        "exclude_words": ["hyderabad", "secunderabad", "telangana", "rangareddy", "medchal",
                          "sangareddy"],
    },
    "telangana": {
        "state": "Telangana",
        "cities": ["Hyderabad", "Secunderabad", "Medchal", "Sangareddy", "Patancheru",
                   "Warangal", "Karimnagar", "Nizamabad", "Khammam", "Mahbubnagar",
                   "Nalgonda", "Siddipet", "Jeedimetla", "Cherlapally", "Shamshabad"],
        "exclude_words": [],
    },
    "karnataka": {
        "state": "Karnataka",
        "cities": ["Bengaluru", "Peenya", "Bommasandra", "Hosakote", "Tumakuru", "Mysuru",
                   "Belagavi", "Hubballi", "Dharwad", "Ballari", "Mangaluru", "Shivamogga",
                   "Davanagere", "Kalaburagi", "Koppal", "Hospet", "Doddaballapur"],
        "exclude_words": [],
    },
    "tamil-nadu": {
        "state": "Tamil Nadu",
        "cities": ["Chennai", "Coimbatore", "Hosur", "Tiruppur", "Salem", "Trichy", "Madurai",
                   "Sriperumbudur", "Oragadam", "Ambattur", "Karur", "Erode", "Tuticorin",
                   "Ranipet", "Gummidipoondi"],
        "exclude_words": [],
    },
}

NOT_COMPANY_HOSTS = DIRECTORY_HOSTS + (
    "wikipedia.", "thehindu.", "timesofindia.", "economictimes.", "business-standard.",
    "deccanchronicle.", "newindianexpress.", "hindustantimes.", "livemint.", "moneycontrol.",
    "ndtv.", "news18.", "naukri.", "indeed.", "shine.com", "monster", "quikr.", "olx.",
    "sulekha.", "dial4trade.", "exportersindia", "tradekey.", "go4worldbusiness.",
    "connect2india.", "infoisinfo.", "grotal.", "asklaila.", "magicbricks.", "99acres.",
    "housing.com", "mapsofindia.", "pinterest.", "quora.", "reddit.", "medium.com",
    "blogspot.", "wordpress.com", "slideshare.", "scribd.", "researchgate.", "github.",
    "zauba", "companycheck", "thecompanycheck", "instafinancials", "indiafilings",
    "cleartax.", "vakilsearch", "fundoodata", "opencorporates", "corporatedir", "allbiz",
    "mappls.", "bing.", "duckduckgo.", "yahoo.", "apollo.io", "rocketreach.", "signalhire.",
    "lusha.", "dnb.", "ibef.org", "investindia.", "steelmint", "bigmint")
NOT_COMPANY_TLDS = (".gov.in", ".nic.in", ".gov", ".edu", ".ac.in", ".edu.in", ".org.in")
TITLE_SPLIT = re.compile(r"\s+[|\-–—:•»]\s+|\s*\|\s*")
GENERIC_TITLES = {"home", "home page", "welcome", "index", "contact us", "about us"}


def company_name_from(title, host):
    parts = [p.strip() for p in TITLE_SPLIT.split(title or "") if p.strip()]
    parts = [p for p in parts if p.lower() not in GENERIC_TITLES and len(p) <= 80]
    # prefer the part that looks like a company name
    for p in parts:
        if re.search(r"\b(pvt|private|ltd|limited|llp|industries|steels?|alloys?|cements?|"
                     r"castings?|forgings?|metals?|engineering|enterprises|works|udyog|"
                     r"fertili[sz]ers?)\b", p, re.I):
            return p
    if parts:
        return parts[0]
    return host.split(".")[0].replace("-", " ").title()


class LeadGenerator:
    def __init__(self, region, sectors=None, cities=None, extra_exclude_words=(),
                 exclude_domains=(), delay=2.0, results_per_query=20, backoff=30):
        try:
            from ddgs import DDGS
        except ImportError as e:
            raise RuntimeError("Lead discovery needs the 'ddgs' package:  pip install ddgs") from e
        preset = REGIONS.get(region, {"state": region, "cities": [], "exclude_words": []})
        self.state = preset["state"]
        self.cities = list(cities or preset["cities"])
        if not self.cities:
            raise RuntimeError(f"No cities for region '{region}'. Use one of {list(REGIONS)} "
                               "or pass --discover-cities.")
        self.sectors = list(sectors or CBAM_SECTORS)
        self.exclude_words = [w.lower() for w in preset["exclude_words"] + list(extra_exclude_words)]
        self.exclude_domains = {d.lower().removeprefix("www.") for d in exclude_domains if d}
        self.delay = delay
        self.backoff = backoff
        self.n = results_per_query
        self._ddgs = DDGS()

    def queries(self):
        for sector in self.sectors:
            for city in self.cities:
                yield sector, city, f"{sector} {city} {self.state}"
                yield sector, city, f"{sector} exporter {city}"

    def _search(self, q):
        """Results list, [] if the search genuinely found nothing, None if we were blocked."""
        try:
            try:
                return self._ddgs.text(q, region="in-en", max_results=self.n) or []
            except TypeError:
                return self._ddgs.text(q, max_results=self.n) or []
        except Exception as e:
            msg = f"{type(e).__name__} {e}".lower()
            if "no results" in msg and "ratelimit" not in msg:
                return []
            return None  # rate limit, timeout, connection reset...

    def accept(self, r, city):
        """Return (homepage, host) if the search result looks like a company in this region."""
        url = r.get("href") or r.get("url") or ""
        p = urlparse(url)
        host = p.netloc.lower().split(":")[0].removeprefix("www.")
        if not host or p.path.lower().endswith(".pdf"):
            return None
        if any(s in host for s in NOT_COMPANY_HOSTS) or host.endswith(NOT_COMPANY_TLDS):
            return None
        if host in self.exclude_domains:
            return None
        text = f"{r.get('title', '')} {r.get('body', '')} {url}".lower()
        if any(w in text for w in self.exclude_words) and city.lower() not in text:
            return None
        if city.lower() not in text and self.state.lower() not in text:
            return None
        return f"{p.scheme or 'https'}://{p.netloc}", host

    def run(self, target, state, save=None, log=print):
        """Search until `target` unique companies are found. `state` (a dict) makes it resumable:
        state['done'] = finished queries, state['leads'] = {host: lead}."""
        if state.get("v") != 2:  # older versions marked blocked searches as done: redo them
            state["done"], state["v"] = [], 2
        done = set(state.setdefault("done", []))
        leads = state.setdefault("leads", {})
        delay, failures = self.delay, 0
        all_q = list(self.queries())
        log(f"Lead discovery: {len(self.sectors)} sectors x {len(self.cities)} cities "
            f"= {len(all_q)} searches, target {target} companies ({len(leads)} already found)")
        for i, (sector, city, q) in enumerate(all_q, 1):
            if len(leads) >= target:
                break
            if q in done:
                continue
            results = self._search(q)
            tries = 0
            while results is None and tries < 3:
                failures += 1
                tries += 1
                wait = min(300, self.backoff * 2 ** (tries - 1))
                log(f"  Search engine is limiting us - waiting {wait:.0f}s before retrying...")
                time.sleep(wait)
                delay = min(delay * 1.5 + 1, 15)  # and search more slowly from now on
                results = self._search(q)
            if results is None:
                log("  Still blocked; skipping this search for now (it is retried next run).")
                continue
            for r in results:
                ok = self.accept(r, city)
                if not ok:
                    continue
                home, host = ok
                if host in leads:
                    continue
                leads[host] = {"Company Name": company_name_from(r.get("title", ""), host),
                               "City": city, "State": self.state,
                               "Sector (search)": sector.title(), "Website": home,
                               "Search Snippet": (r.get("body") or "")[:200]}
            done.add(q)
            state["done"] = sorted(done)
            if save and i % 5 == 0:
                save()
            if i % 5 == 0:
                log(f"  {i}/{len(all_q)} searches, {len(leads)} companies "
                    f"(last: {sector} in {city})")
            time.sleep(delay)
        if save:
            save()
        left = len(all_q) - len(done)
        log(f"Found {len(leads)} companies"
            + (f" ({left} searches still to do: run the same command again later to continue)"
               if left and len(leads) < target else ""))
        # leads saved by an earlier run are re-checked against today's --exclude files
        kept = [ld for host, ld in leads.items() if host not in self.exclude_domains]
        return kept[:target]


def domains_in_file(path):
    """All website domains in an existing .xlsx/.csv (every sheet), to skip known companies."""
    import csv

    import openpyxl
    vals = []
    if path.lower().endswith(".csv"):
        with open(path, newline="", encoding="utf-8-sig") as f:
            for row in csv.reader(f):
                vals.extend(row)
    else:
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        for ws in wb.worksheets:
            for row in ws.iter_rows(values_only=True):
                vals.extend(c for c in row if isinstance(c, str))
    out = set()
    for v in vals:
        v = v.strip().lower()
        if " " in v or "." not in v or "@" in v:
            continue
        host = urlparse(v if v.startswith("http") else "https://" + v).netloc
        host = host.split(":")[0].removeprefix("www.")
        if re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", host or ""):
            out.add(host)
    return out
