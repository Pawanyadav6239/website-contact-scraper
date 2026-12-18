"""Check and score what the crawler found."""
import random
import smtplib
import socket
import string
import threading

import dns.resolver
import phonenumbers

FREE_MAIL = ("gmail.", "googlemail.", "yahoo.", "ymail.", "hotmail.", "outlook.", "live.",
             "rediffmail.", "aol.", "icloud.", "me.com", "proton", "zoho.com", "yandex.",
             "mail.com", "gmx.")
ROLE_WORDS = ("export", "sales", "marketing", "info", "contact", "enquiry", "enquiries", "inquiry",
              "business", "office", "admin", "support", "mail", "hello", "accounts", "purchase",
              "hr", "careers", "jobs", "service", "help", "trade", "import", "md", "ceo", "director")
TOP_ROLES = ("export", "sales", "business", "trade", "marketing")
GOOD_ROLES = ("info", "contact", "enquiry", "enquiries", "inquiry", "office", "hello", "mail")
LOW_ROLES = ("hr", "careers", "jobs", "support", "help", "accounts")

_lock = threading.Lock()
_mx_cache, _catchall_cache = {}, {}


def mx_hosts(domain):
    """Mail servers for a domain, best first. [] if the domain can't receive mail."""
    with _lock:
        if domain in _mx_cache:
            return _mx_cache[domain]
    hosts = []
    try:
        answers = dns.resolver.resolve(domain, "MX", lifetime=6)
        hosts = [str(r.exchange).rstrip(".") for r in sorted(answers, key=lambda r: r.preference)]
        hosts = [h for h in hosts if h]
    except Exception:
        try:
            if dns.resolver.resolve(domain, "A", lifetime=6):
                hosts = [domain]
        except Exception:
            hosts = []
    with _lock:
        _mx_cache[domain] = hosts
    return hosts


def _rcpt(mx, address, timeout=10):
    """SMTP RCPT TO probe. Returns the reply code, or None if we couldn't ask."""
    try:
        with smtplib.SMTP(mx, 25, timeout=timeout) as s:
            s.ehlo_or_helo_if_needed()
            s.mail("")
            code, _ = s.rcpt(address)
            return code
    except (smtplib.SMTPException, socket.error, OSError):
        return None


def smtp_check(email):
    """'valid', 'invalid', 'catch-all' or 'unknown'. Needs outbound port 25."""
    domain = email.split("@", 1)[1]
    hosts = mx_hosts(domain)
    if not hosts:
        return "invalid"
    mx = hosts[0]
    with _lock:
        catch = _catchall_cache.get(domain)
    if catch is None:
        fake = "".join(random.choices(string.ascii_lowercase, k=14)) + "@" + domain
        code = _rcpt(mx, fake)
        catch = None if code is None else (code < 300)
        with _lock:
            _catchall_cache[domain] = catch
    if catch is None:
        return "unknown"
    if catch:
        return "catch-all"
    code = _rcpt(mx, email)
    if code is None or 400 <= code < 500:
        return "unknown"
    return "valid" if code < 300 else "invalid"


def _same_company(email_domain, site_host):
    if not site_host:
        return False
    if email_domain == site_host or email_domain.endswith("." + site_host) \
            or site_host.endswith("." + email_domain):
        return True
    # acme.com vs acme.co.in: same brand on another TLD
    return email_domain.split(".")[0] == site_host.split(".")[0] and len(site_host.split(".")[0]) > 3


def email_type(email, site_host):
    domain = email.split("@", 1)[1]
    if _same_company(domain, site_host):
        where = "Company domain"
    elif domain.startswith(FREE_MAIL):
        where = "Free mail"
    else:
        where = "Other domain"
    local = email.split("@", 1)[0]
    who = "Role" if any(local == w or local.startswith(w) for w in ROLE_WORDS) else "Personal"
    return where, who


def score_email(entry, where, who, smtp):
    local = entry["email"].split("@", 1)[0]
    s = 30
    s += {"Company domain": 30, "Other domain": 5, "Free mail": -5}[where]
    src = set(entry["sources"])
    if src & {"mailto", "structured data"}:
        s += 15
    elif "cloudflare" in src:
        s += 10
    if entry["contact_page"]:
        s += 10
    if entry["pages"] > 1:
        s += 5
    if any(local.startswith(r) for r in TOP_ROLES):
        s += 10
    elif any(local.startswith(r) for r in GOOD_ROLES):
        s += 5
    elif any(local.startswith(r) for r in LOW_ROLES):
        s -= 10
    s += {"valid": 15, "catch-all": 0, "unknown": 0, None: 0}.get(smtp, 0)
    return max(0, min(100, s))


def phone_type(e164):
    num = phonenumbers.parse(e164)
    t = phonenumbers.number_type(num)
    if t == phonenumbers.PhoneNumberType.MOBILE:
        return "Mobile"
    if t == phonenumbers.PhoneNumberType.TOLL_FREE:
        return "Toll-free"
    if t == phonenumbers.PhoneNumberType.FIXED_LINE_OR_MOBILE:
        return "Landline/Mobile"
    return "Landline"


def score_phone(entry):
    src = set(entry["sources"])
    s = 30
    if src & {"tel", "structured data"}:
        s += 20
    if "whatsapp" in src:
        s += 10
    if entry["contact_page"]:
        s += 15
    if entry["pages"] > 1:
        s += 10
    if src == {"page text"} and not entry["contact_page"]:
        s -= 10
    return max(0, min(100, s))


def finalize(result, smtp_verify=False):
    """Drop undeliverable emails, add type + score, sort best first. Mutates and returns result."""
    from .crawler import host_of
    site_host = host_of(result["final_url"]) if result.get("final_url") else ""
    emails = []
    for e in result["emails"]:
        domain = e["email"].split("@", 1)[1]
        if not mx_hosts(domain):
            continue
        smtp = smtp_check(e["email"]) if smtp_verify else None
        if smtp == "invalid":
            continue
        where, who = email_type(e["email"], site_host)
        e.update(type=where, kind=who, smtp=smtp, score=score_email(e, where, who, smtp))
        emails.append(e)
    emails.sort(key=lambda e: (-e["score"], e["email"]))
    phones = []
    for p in result["phones"]:
        num = phonenumbers.parse(p["number"])
        p.update(display=phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.INTERNATIONAL),
                 type=phone_type(p["number"]), whatsapp="whatsapp" in p["sources"],
                 score=score_phone(p))
        phones.append(p)
    phones.sort(key=lambda p: (-p["score"], p["type"] == "Toll-free", p["number"]))
    result["emails"], result["phones"] = emails, phones
    result["verified"] = True
    return result
