from contact_scraper.extractors import clean_email, decode_cfemail, extract, social_kind


def test_cloudflare_email_decoding():
    assert decode_cfemail("2c45424a436c4d4f4149015f58494940024542") == "info@acme-steel.in"


def test_clean_email_filters_junk():
    assert clean_email("Export@Acme.in.") == "export@acme.in"
    assert clean_email("logo@2x.png") is None
    assert clean_email("noreply@acme.in") is None
    assert clean_email("user@example.com") is None


def test_social_links():
    assert social_kind("https://www.linkedin.com/company/acme") == "linkedin"
    assert social_kind("https://www.linkedin.com/in/some-person") is None
    assert social_kind("https://www.facebook.com/sharer/sharer.php?u=x") is None
    assert social_kind("https://x.com/acme") == "x"
    assert social_kind("https://facebook.com/") is None


def test_extract_everything():
    html = """
    <script type="application/ld+json">{"@type":"Organization","name":"Acme",
      "email":"mailto:office@acme.in","telephone":"022 4000 1234",
      "address":{"streetAddress":"1 Road","addressLocality":"Pune"}}</script>
    <a href="mailto:export@acme.in,sales@acme.in?subject=x">mail</a>
    <a href="tel:+91-98765-43210">call</a>
    <a href="https://api.whatsapp.com/send?phone=919812345678">wa</a>
    <span itemprop="email">info@acme.in</span>
    <p>write to accounts (at) acme (dot) in or call 020 2712 3456. Order 2024 123 456 789.</p>
    <a href="/contact">Contact</a>
    """
    p = extract(html, "https://acme.in/", "IN")
    assert set(p["emails"]) == {"office@acme.in", "export@acme.in", "sales@acme.in",
                                "info@acme.in", "accounts@acme.in"}
    assert p["emails"]["office@acme.in"] == {"structured data"}
    assert set(p["phones"]) == {"+912240001234", "+919876543210", "+919812345678",
                                "+912027123456"}
    assert "whatsapp" in p["phones"]["+919812345678"]
    assert p["address"] == "1 Road, Pune"
    assert p["org_name"] == "Acme"
    assert ("https://acme.in/contact", "Contact") in p["links"]


def test_phone_region_for_local_numbers():
    p = extract("<p>Call 030 12345678</p>", "https://firma.de/", "DE")
    assert "+493012345678" in p["phones"]


def test_export_signals():
    from contact_scraper.extractors import find_signals
    s = find_signals("We EXPORT to Germany and Poland. CE marked products. CBAM-ready. "
                     "Spaniel breeding")
    assert s["europe"] == ["germany", "poland"]
    assert s["export"] == ["export"]
    assert s["certification"] == ["ce marked"]
    assert s["sustainability"] == ["cbam"]
