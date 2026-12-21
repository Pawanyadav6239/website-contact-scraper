from contact_scraper.verify import email_type, finalize


def _res(emails=(), phones=()):
    return {"final_url": "https://www.acme-steel.in/",
            "emails": [{"email": e, "sources": s, "pages": 1, "contact_page": c}
                       for e, s, c in emails],
            "phones": [{"number": n, "sources": s, "pages": 1, "contact_page": c}
                       for n, s, c in phones]}


def test_email_types():
    assert email_type("export@acme-steel.in", "acme-steel.in") == ("Company domain", "Role")
    assert email_type("ravi@acme-steel.com", "acme-steel.in") == ("Company domain", "Personal")
    assert email_type("acme123@gmail.com", "acme-steel.in") == ("Free mail", "Personal")
    assert email_type("info@other.in", "acme-steel.in") == ("Other domain", "Role")


def test_scoring_orders_best_first_and_drops_bad_domains():
    r = finalize(_res(emails=[("jobs@acme-steel.in", ["page text"], False),
                              ("export@acme-steel.in", ["mailto"], True),
                              ("x@nowhere.invalid", ["mailto"], True),
                              ("acme@gmail.com", ["page text"], False)]))
    emails = [e["email"] for e in r["emails"]]
    assert emails[0] == "export@acme-steel.in"
    assert "x@nowhere.invalid" not in emails
    assert r["emails"][0]["score"] >= 80
    assert emails[-1] in ("jobs@acme-steel.in", "acme@gmail.com")


def test_phone_scoring_and_format():
    r = finalize(_res(phones=[("+912027123456", ["page text"], False),
                              ("+919876543210", ["tel", "whatsapp"], True)]))
    best = r["phones"][0]
    assert best["display"] == "+91 98765 43210"
    assert best["type"] == "Mobile" and best["whatsapp"]
    assert best["score"] > r["phones"][1]["score"]


def test_lead_score():
    from contact_scraper.output import lead_score
    hot = {"pages": ["x"], "signals": {"europe": ["germany", "italy"], "export": ["export"],
                                       "certification": ["ce marked"]},
           "emails": [{"score": 90}], "phones": [{"score": 60}]}
    score, prio, why = lead_score(hot)
    assert score >= 90 and prio == "Hot" and "Germany" in why
    assert lead_score({"pages": ["x"], "signals": {}, "emails": [], "phones": []})[1] == "Cold"
    assert lead_score({})[1] == "Unknown"
