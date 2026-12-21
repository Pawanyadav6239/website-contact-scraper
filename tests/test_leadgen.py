import sys
import types

import openpyxl
import pytest

from contact_scraper import leadgen


class FakeDDGS:
    calls = []
    pages = {}

    def text(self, query, region=None, max_results=20):
        FakeDDGS.calls.append(query)
        return FakeDDGS.pages.get(query.split()[0], [])


@pytest.fixture
def fake_search(monkeypatch):
    FakeDDGS.calls = []
    monkeypatch.setitem(sys.modules, "ddgs", types.SimpleNamespace(DDGS=FakeDDGS))
    return FakeDDGS


RESULTS = [
    {"href": "https://www.vizagsteelforge.com/about", "title": "Vizag Steel Forge Pvt Ltd | Forgings",
     "body": "Forgings manufacturer in Visakhapatnam exporting to Germany"},
    {"href": "https://www.indiamart.com/x/", "title": "Forgings in Visakhapatnam", "body": "Visakhapatnam"},
    {"href": "https://www.thehindu.com/news/x", "title": "Steel news", "body": "Visakhapatnam plant"},
    {"href": "https://apiic.ap.gov.in/", "title": "APIIC", "body": "Andhra Pradesh industries"},
    {"href": "https://hydforge.in/", "title": "Hyd Forge", "body": "Forgings, Hyderabad, Telangana"},
    {"href": "https://faraway.com/", "title": "Far Away Steels", "body": "Steel in Pune"},
    {"href": "https://knownco.in/", "title": "Known Co", "body": "Visakhapatnam steel"},
    {"href": "https://ap-castings.in/", "title": "Home - AP Castings Limited",
     "body": "Iron castings, Andhra Pradesh"},
]


def test_filters_and_names(fake_search):
    fake_search.pages = {"forgings": RESULTS}
    g = leadgen.LeadGenerator("andhra-pradesh", sectors=["forgings"], cities=["Visakhapatnam"],
                              exclude_domains={"knownco.in"}, delay=0)
    leads = g.run(target=100, state={}, log=lambda *a: None)
    sites = {ld["Website"]: ld for ld in leads}
    assert set(sites) == {"https://www.vizagsteelforge.com", "https://ap-castings.in"}
    assert sites["https://www.vizagsteelforge.com"]["Company Name"] == "Vizag Steel Forge Pvt Ltd"
    assert sites["https://ap-castings.in"]["Company Name"] == "AP Castings Limited"
    assert sites["https://ap-castings.in"]["State"] == "Andhra Pradesh"


def test_target_and_resume(fake_search):
    fake_search.pages = {"forgings": RESULTS, "cement": RESULTS}
    state = {}
    g = leadgen.LeadGenerator("andhra-pradesh", sectors=["forgings", "cement"],
                              cities=["Visakhapatnam"], delay=0)
    g.run(target=1, state=state, log=lambda *a: None)
    first_calls = len(fake_search.calls)
    assert first_calls == 1                      # stopped once the target was reached
    g.run(target=100, state=state, log=lambda *a: None)
    assert len(fake_search.calls) == 4           # 4 queries in total, none repeated
    assert len(state["leads"]) == 3


def test_unknown_region_needs_cities(fake_search):
    with pytest.raises(RuntimeError):
        leadgen.LeadGenerator("atlantis")
    g = leadgen.LeadGenerator("Odisha", cities=["Cuttack"], delay=0)
    assert g.state == "Odisha" and g.cities == ["Cuttack"]


def test_domains_in_file(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Company", "Website", "Note"])
    ws.append(["A", "www.knownco.in", "Bars, stainless steel"])
    ws.append(["B", "https://other.co.in/about", "x@y.com"])
    wb.create_sheet("Two").append(["kompass.in/garg-inox"])
    f = tmp_path / "old.xlsx"
    wb.save(f)
    assert leadgen.domains_in_file(str(f)) == {"knownco.in", "other.co.in", "kompass.in"}


class FlakyDDGS:
    calls = 0

    def text(self, query, region=None, max_results=20):
        FlakyDDGS.calls += 1
        if FlakyDDGS.calls in (1, 3, 4, 5, 6):
            raise RuntimeError("Ratelimit: detected excessive load")
        return RESULTS


def test_rate_limit_retries_and_never_marks_blocked_search_done(monkeypatch):
    FlakyDDGS.calls = 0
    monkeypatch.setitem(sys.modules, "ddgs", types.SimpleNamespace(DDGS=FlakyDDGS))
    monkeypatch.setattr(leadgen.time, "sleep", lambda s: None)
    g = leadgen.LeadGenerator("andhra-pradesh", sectors=["forgings"], cities=["Visakhapatnam"],
                              delay=0, backoff=0)
    state = {}
    leads = g.run(target=100, state=state, log=lambda *a: None)
    # query 1: blocked once then OK; query 2: blocked on all 4 tries -> skipped, not done
    assert len(leads) == 3                       # vizag forge, known co, ap castings
    assert len(state["done"]) == 1


def test_old_cache_without_version_is_redone(fake_search):
    fake_search.pages = {"forgings": RESULTS}
    state = {"done": ["forgings Visakhapatnam Andhra Pradesh",
                      "forgings exporter Visakhapatnam"], "leads": {}}
    g = leadgen.LeadGenerator("andhra-pradesh", sectors=["forgings"], cities=["Visakhapatnam"],
                              delay=0)
    g.run(target=100, state=state, log=lambda *a: None)
    assert len(fake_search.calls) == 2 and state["v"] == 2


def test_saved_leads_are_rechecked_against_new_excludes(fake_search):
    fake_search.pages = {}
    state = {"v": 2, "done": [], "leads": {
        "old-hyd.com": {"Company Name": "Old Hyd", "Website": "https://old-hyd.com"},
        "vizagco.in": {"Company Name": "Vizag Co", "Website": "https://vizagco.in"}}}
    g = leadgen.LeadGenerator("andhra-pradesh", sectors=["x"], cities=["Visakhapatnam"],
                              exclude_domains={"old-hyd.com"}, delay=0)
    leads = g.run(target=100, state=state, log=lambda *a: None)
    assert [ld["Company Name"] for ld in leads] == ["Vizag Co"]


class SilentBlockDDGS:
    """Like ddgs when every engine is silently blocked: raises 'No results found.'"""
    calls = []
    answer = {}

    def text(self, query, region=None, max_results=20, backend="auto"):
        SilentBlockDDGS.calls.append((query, backend))
        word = query.split()[0]
        if word in SilentBlockDDGS.answer:
            return SilentBlockDDGS.answer[word]
        raise RuntimeError("DDGSException: No results found.")


@pytest.fixture
def silent(monkeypatch):
    SilentBlockDDGS.calls, SilentBlockDDGS.answer = [], {}
    monkeypatch.setitem(sys.modules, "ddgs", types.SimpleNamespace(DDGS=SilentBlockDDGS))
    monkeypatch.setattr(leadgen.time, "sleep", lambda s: None)
    return SilentBlockDDGS


def test_silent_block_marks_nothing_done_and_stops_early(silent):
    g = leadgen.LeadGenerator("andhra-pradesh", sectors=["forgings", "castings"], delay=0)
    state = {"v": 2, "done": [], "leads": {}}
    logs = []
    g.run(target=100, state=state, log=logs.append)
    assert state["done"] == []                                  # nothing wasted
    assert len(silent.calls) == leadgen.BLOCK_STREAK            # stopped after the streak
    assert any("probably blocking this network" in m for m in logs)


def test_uses_real_engines_not_auto(silent):
    silent.answer = {"forgings": RESULTS}
    g = leadgen.LeadGenerator("andhra-pradesh", sectors=["forgings"], cities=["Visakhapatnam"],
                              delay=0)
    g.run(target=100, state={}, log=lambda *a: None)
    backend = silent.calls[0][1]
    assert "auto" not in backend and "wikipedia" not in backend
    assert set(backend.split(",")) <= set(leadgen.WEB_ENGINES) and "bing" in backend


def test_empty_search_is_done_only_after_two_runs(silent):
    # "cement" really has no results; "forgings" works, proving the engines answer
    silent.answer = {"forgings": RESULTS}
    g = leadgen.LeadGenerator("andhra-pradesh", sectors=["cement", "forgings"],
                              cities=["Visakhapatnam"], delay=0)
    state = {}
    g.run(target=100, state=state, log=lambda *a: None)
    cement = [q for q in state["empty"] if q.startswith("cement")]
    assert len(cement) == 2 and not any(q.startswith("cement") for q in state["done"])
    # a second run with no working search at all must not trust the empties
    g.run(target=100, state=state, log=lambda *a: None)
    assert not any(q.startswith("cement") for q in state["done"])
    # a later run where the engines do answer confirms them
    silent.answer = {"castings": RESULTS}
    g2 = leadgen.LeadGenerator("andhra-pradesh", sectors=["cement", "castings"],
                               cities=["Visakhapatnam"], delay=0)
    g2.run(target=100, state=state, log=lambda *a: None)
    assert sum(q.startswith("cement") for q in state["done"]) == 2
