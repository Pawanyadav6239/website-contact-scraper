import sys
import types

from contact_scraper import discover


class FakeDDGS:
    results = []

    def text(self, query, max_results=8):
        return self.results


def make_finder(monkeypatch, results):
    FakeDDGS.results = results
    monkeypatch.setitem(sys.modules, "ddgs", types.SimpleNamespace(DDGS=FakeDDGS))
    return discover.WebsiteFinder(delay=0)


def test_skips_directories_and_picks_matching_site(monkeypatch):
    f = make_finder(monkeypatch, [
        {"href": "https://www.indiamart.com/acme-steel/", "title": "Acme Steel - IndiaMART"},
        {"href": "https://www.linkedin.com/company/acme", "title": "Acme Steel | LinkedIn"},
        {"href": "https://acmesteel.co.in/products", "title": "Acme Steel Pvt Ltd"},
    ])
    url, conf = f.find("Acme Steel Private Limited", "Pune")
    assert url == "https://acmesteel.co.in" and conf >= 60


def test_rejects_unrelated_results(monkeypatch):
    f = make_finder(monkeypatch, [{"href": "https://randomblog.com/x", "title": "Top 10 pumps"}])
    assert f.find("Acme Steel Pvt Ltd") == (None, 0)


def test_name_tokens_drop_legal_words():
    assert discover.name_tokens("Shree Ram Industries Pvt. Ltd.") == ["shree", "ram"]
