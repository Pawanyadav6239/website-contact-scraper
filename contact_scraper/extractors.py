"""Pull emails, phones, social links, address and internal links out of one HTML page."""
import html as htmllib
import json
import re
from urllib.parse import parse_qs, unquote, urljoin, urlparse

import phonenumbers
from bs4 import BeautifulSoup

EMAIL_RE = re.compile(
    r"(?<![\w.+-])[A-Za-z0-9][A-Za-z0-9._%+-]{0,63}@(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,24}(?![\w-])")
FILE_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".js", ".css", ".ico",
                 ".pdf", ".mp4", ".woff", ".woff2", ".ttf")
BAD_EMAIL_PARTS = ("example.", "sentry", "wixpress", "@2x", "@3x", "domain.com", "yourname",
                   "youremail", "email.com", "godaddy", "@sentry", "noreply", "no-reply",
                   "donotreply", "u003e", "placeholder")
OBFUSCATIONS = [
    (re.compile(r"\s*[\[\(\{]\s*at\s*[\]\)\}]\s*", re.I), "@"),
    (re.compile(r"\s*[\[\(\{]\s*dot\s*[\]\)\}]\s*", re.I), "."),
    (re.compile(r"\s+@\s+"), "@"),
]
SOCIAL_HOSTS = {
    "linkedin": ("linkedin.com",),
    "facebook": ("facebook.com", "fb.com"),
    "instagram": ("instagram.com",),
    "x": ("twitter.com", "x.com"),
    "youtube": ("youtube.com",),
}
SOCIAL_SKIP = ("share", "sharer", "intent", "plugins", "dialog", "login", "signup", "/hashtag/",
               "watch?v=", "/p/", "/posts/", "/status/")
WHATSAPP_RE = re.compile(r"(?:wa\.me/|whatsapp\.com/send\?phone=|whatsapp://send\?phone=)\+?(\d{8,15})",
                         re.I)


EU_COUNTRIES = ("austria", "belgium", "bulgaria", "croatia", "cyprus", "czech", "denmark", "estonia",
                "finland", "france", "germany", "greece", "hungary", "ireland", "italy", "latvia",
                "lithuania", "luxembourg", "malta", "netherlands", "holland", "poland",
                "portugal", "romania", "slovakia", "slovenia", "spain", "sweden")
SIGNALS = {
    "europe": EU_COUNTRIES + ("europe", "european", "eu market", "eu customers"),
    "export": ("export", "exporter", "exporters", "exporting", "exported", "overseas",
               "worldwide", "global presence", "international markets", "international clients",
               "countries", "global customers"),
    "certification": ("ce mark", "ce marked", "ce certified", "ce certification", "en 10204",
                      "iso 14001", "iso 50001", "iso 9001", "ped 2014/68", "ad 2000", "tuv",
                      "tüv", "rohs", "en 1090", "iatf 16949", "din en"),
    "sustainability": ("cbam", "carbon border", "carbon footprint", "ghg", "greenhouse gas",
                       "emission", "emissions", "net zero", "net-zero", "decarbon",
                       "sustainability report", "esg", "scope 1", "scope 3", "epd",
                       "environmental product declaration"),
}
_SIGNAL_RE = {k: re.compile(r"(?<![a-z])(" + "|".join(re.escape(w) for w in v) + r")(?![a-z])")
              for k, v in SIGNALS.items()}


def find_signals(text):
    """Which export / Europe / certification / sustainability words appear in the text."""
    low = text.lower()
    return {k: sorted(set(rx.findall(low))) for k, rx in _SIGNAL_RE.items()}


def decode_cfemail(hexstr):
    """Decode a Cloudflare 'email protection' string."""
    try:
        key = int(hexstr[:2], 16)
        return "".join(chr(int(hexstr[i:i + 2], 16) ^ key) for i in range(2, len(hexstr), 2))
    except ValueError:
        return ""


def clean_email(raw):
    e = unquote(htmllib.unescape(raw or "")).strip().strip(".,;:<>()[]'\"").lower()
    e = e.split("?")[0]
    if not EMAIL_RE.fullmatch(e):
        return None
    if e.endswith(FILE_SUFFIXES) or any(b in e for b in BAD_EMAIL_PARTS):
        return None
    return e


def _walk_jsonld(node, out):
    if isinstance(node, list):
        for n in node:
            _walk_jsonld(n, out)
        return
    if not isinstance(node, dict):
        return
    for key in ("email",):
        v = node.get(key)
        for item in (v if isinstance(v, list) else [v]):
            if isinstance(item, str):
                out["emails"].append(item.replace("mailto:", ""))
    for key in ("telephone",):
        v = node.get(key)
        for item in (v if isinstance(v, list) else [v]):
            if isinstance(item, str):
                out["phones"].append(item)
    same = node.get("sameAs")
    for item in (same if isinstance(same, list) else [same]):
        if isinstance(item, str):
            out["links"].append(item)
    addr = node.get("address")
    if isinstance(addr, dict) and not out["address"]:
        parts = [addr.get(k) for k in ("streetAddress", "addressLocality", "addressRegion",
                                       "postalCode", "addressCountry")]
        parts = [p if isinstance(p, str) else (p.get("name") if isinstance(p, dict) else None)
                 for p in parts]
        out["address"] = ", ".join(p.strip() for p in parts if p and p.strip()) or None
    elif isinstance(addr, str) and not out["address"]:
        out["address"] = addr.strip()
    if node.get("@type") in ("Organization", "Corporation", "LocalBusiness") and not out["name"]:
        if isinstance(node.get("name"), str):
            out["name"] = node["name"].strip()
    for v in node.values():
        if isinstance(v, (dict, list)):
            _walk_jsonld(v, out)


def _norm_phone(raw, region):
    try:
        num = phonenumbers.parse(raw, region)
    except phonenumbers.NumberParseException:
        return None
    if not phonenumbers.is_valid_number(num):
        return None
    return phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.E164)


def social_kind(url):
    p = urlparse(url)
    host = p.netloc.lower().removeprefix("www.").removeprefix("m.")
    full = url.lower()
    for kind, hosts in SOCIAL_HOSTS.items():
        if any(host == h or host.endswith("." + h) for h in hosts):
            if any(s in full for s in SOCIAL_SKIP) or p.path.strip("/") == "":
                return None
            if kind == "linkedin" and not ("/company/" in full or "/showcase/" in full):
                return None
            return kind
    return None


def extract(html, base_url, region="IN"):
    """Return a dict describing everything useful found on one page.

    emails / phones map a value to the set of places it was found:
    'mailto', 'tel', 'structured data', 'cloudflare', 'whatsapp', 'page text'.
    """
    soup = BeautifulSoup(html, "html.parser")
    emails, phones, socials = {}, {}, {}
    links = []

    def add_email(raw, src):
        e = clean_email(raw)
        if e:
            emails.setdefault(e, set()).add(src)

    def add_phone(raw, src):
        e164 = _norm_phone(raw, region)
        if e164:
            phones.setdefault(e164, set()).add(src)

    # Cloudflare-protected emails
    for el in soup.select("[data-cfemail]"):
        add_email(decode_cfemail(el["data-cfemail"]), "cloudflare")

    # links: mailto / tel / whatsapp / social / internal
    for a in soup.select("a[href]"):
        href = a["href"].strip()
        low = href.lower()
        if low.startswith("mailto:"):
            for part in href[7:].split("?")[0].split(","):
                add_email(part, "mailto")
            continue
        if low.startswith(("tel:", "callto:")):
            add_phone(unquote(href.split(":", 1)[1]), "tel")
            continue
        if "/cdn-cgi/l/email-protection#" in low:
            add_email(decode_cfemail(href.split("#", 1)[1]), "cloudflare")
            continue
        wa = WHATSAPP_RE.search(href)
        if wa:
            add_phone("+" + wa.group(1), "whatsapp")
            continue
        url = urljoin(base_url, href).split("#")[0]
        kind = social_kind(url)
        if kind:
            socials.setdefault(kind, url)
            continue
        if url.startswith(("http://", "https://")):
            links.append((url, a.get_text(" ", strip=True)[:80]))

    # schema.org JSON-LD
    ld = {"emails": [], "phones": [], "links": [], "address": None, "name": None}
    for s in soup.select('script[type="application/ld+json"]'):
        try:
            _walk_jsonld(json.loads(s.string or s.get_text() or "null", strict=False), ld)
        except (ValueError, TypeError):
            continue
    # microdata
    for el in soup.select('[itemprop="email"]'):
        ld["emails"].append(el.get("content") or el.get_text(" ", strip=True))
    for el in soup.select('[itemprop="telephone"]'):
        ld["phones"].append(el.get("content") or el.get_text(" ", strip=True))
    for e in ld["emails"]:
        add_email(e, "structured data")
    for p in ld["phones"]:
        add_phone(p, "structured data")
    for u in ld["links"]:
        kind = social_kind(u)
        if kind:
            socials.setdefault(kind, u)

    # visible text (scripts/styles removed)
    for tag in soup(["script", "style", "noscript", "template"]):
        tag.decompose()
    text = soup.get_text(" ", strip=True)
    deob = text
    for rx, rep in OBFUSCATIONS:
        deob = rx.sub(rep, deob)
    for e in EMAIL_RE.findall(deob):
        add_email(e, "page text")
    for m in phonenumbers.PhoneNumberMatcher(text[:300_000], region,
                                             leniency=phonenumbers.Leniency.VALID):
        e164 = phonenumbers.format_number(m.number, phonenumbers.PhoneNumberFormat.E164)
        phones.setdefault(e164, set()).add("page text")

    title = soup.title.get_text(strip=True) if soup.title else None
    return {"emails": emails, "phones": phones, "socials": socials, "links": links,
            "address": ld["address"], "org_name": ld["name"] or title,
            "signals": find_signals(text[:300_000])}
