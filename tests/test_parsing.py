"""Offline tests: no network needed."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import contact_scraper as cs  # noqa: E402

cs.has_mail_server = lambda domain: True  # skip DNS in tests

HTML = """
<a href="mailto:export@acme-steel.in">Export desk</a>
<a href="tel:+91 98730 31507">Call</a>
<p>Office: 011-4710 8000. Write to info [at] acme-steel [dot] in</p>
<img src="logo@2x.png">
"""


def test_extracts_emails_and_obfuscated_email():
    _, emails, _ = cs.extract(HTML)
    found = [e for e, _ in cs.clean_emails(emails, "acme-steel.in")]
    assert found == ["export@acme-steel.in", "info@acme-steel.in"]


def test_ignores_image_names_that_look_like_emails():
    _, emails, _ = cs.extract(HTML)
    assert not any("2x" in e for e, _ in cs.clean_emails(emails, "acme-steel.in"))


def test_free_mail_is_labelled():
    res = cs.clean_emails({"owner@gmail.com"}, "acme-steel.in")
    assert res == [("owner@gmail.com", "Free mail")]


def test_phones_are_validated_and_formatted():
    _, _, phones = cs.extract(HTML)
    res = cs.clean_phones(phones, "IN")
    assert ("+91 98730 31507", "Mobile") in res
    assert ("+91 11 4710 8000", "Landline/Other") in res


def test_rejects_short_numbers():
    assert cs.clean_phones({"12345"}, "IN") == []


def test_reads_csv_and_finds_website_column(tmp_path):
    f = tmp_path / "c.csv"
    f.write_text("Company Name,City,Web Site\nAcme,Pune,acme-steel.in\n", encoding="utf-8")
    header, rows = cs.read_input(str(f), None, None)
    assert cs.find_col(header, cs.WEBSITE_HEADERS, None) == 2
    assert rows == [["Acme", "Pune", "acme-steel.in"]]


def test_writes_excel_with_status(tmp_path):
    header, rows = ["Company", "Website"], [["Acme", "acme-steel.in"], ["Nobody", "none.in"]]
    cache = {"acme-steel.in": {"site_status": "Scraped",
                               "emails": [("info@acme-steel.in", "Company domain")],
                               "phones": [("+91 11 4710 8000", "Landline/Other")],
                               "pages": ["https://acme-steel.in"]}}
    counts = cs.write_excel(header, rows, 1, cache, str(tmp_path / "out.xlsx"))
    assert counts == {"Verified": 1, "Partial": 0, "Not found": 1}
