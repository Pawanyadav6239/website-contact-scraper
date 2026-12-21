import csv
import os
import importlib.util
import json

import openpyxl
import pytest

from contact_scraper.cli import main
from contact_scraper.crawler import crawl_site
from contact_scraper.fetcher import Fetcher


def test_crawl_fixture_site(site_url):
    res = crawl_site(site_url, Fetcher(timeout=5), "IN", max_pages=6, delay=0)
    emails = {e["email"] for e in res["emails"]}
    assert {"info@acme-steel.in", "export@acme-steel.in", "sales@acme-steel.in",
            "jobs@acme-steel.in"} <= emails
    assert "secret@acme-steel.in" not in emails          # robots.txt blocked /private/
    assert "nobody@tracker.io" not in emails             # inside <script>
    phones = {p["number"] for p in res["phones"]}
    assert {"+912240001234", "+912027123456", "+919876543210"} <= phones
    assert res["socials"]["linkedin"].endswith("/company/acme-steel")
    assert res["socials"]["facebook"].endswith("/acmesteel")
    assert "instagram" in res["socials"]
    assert res["address"].startswith("12 MIDC Road, Pune")
    assert not any(p.endswith(".pdf") for p in res["pages"])
    assert any("contact-us" in p for p in res["pages"])


def test_robots_can_be_ignored(site_url):
    f = Fetcher(timeout=5, respect_robots=False)
    assert f.allowed(site_url + "/private/office.html")


def test_unreachable_site():
    res = crawl_site("http://127.0.0.1:9", Fetcher(timeout=2), delay=0)
    assert res["status"] == "Website not reachable" and res["emails"] == []


def _input(tmp_path, site_url):
    f = tmp_path / "leads.csv"
    with open(f, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["City", "Company Name", "Web Site"])
        w.writerow(["Pune", "Acme Steel", site_url])
        w.writerow(["Delhi", "Ghost Ltd", "http://127.0.0.1:9"])
        w.writerow(["Mumbai", "No Site Co", ""])
    return f


def test_cli_excel_report(tmp_path, site_url):
    out = tmp_path / "out.xlsx"
    main([str(_input(tmp_path, site_url)), "--out", str(out), "--cache",
          str(tmp_path / "c.json"), "--delay", "0", "--timeout", "5"])
    wb = openpyxl.load_workbook(out)
    assert wb.sheetnames == ["Companies", "All Contacts", "Summary"]
    rows = list(wb["Companies"].iter_rows(values_only=True))
    head = rows[0]
    assert head[0] == "Company Name"                     # name column moved first
    acme = dict(zip(head, rows[1]))
    assert acme["Best Email"] == "export@acme-steel.in"
    assert acme["Overall Status"] in ("Verified", "Partial")
    assert acme["WhatsApp"] == "+91 98765 43210"
    assert acme["LinkedIn"]
    ghost, nosite = dict(zip(head, rows[2])), dict(zip(head, rows[3]))
    assert ghost["Overall Status"] == "Not found"
    assert nosite["Website Status"] == "No website"
    contacts = list(wb["All Contacts"].iter_rows(values_only=True))
    assert len(contacts) > 5


def test_cli_json_and_resume(tmp_path, site_url, capsys):
    args = [str(_input(tmp_path, site_url)), "--cache", str(tmp_path / "c.json"),
            "--delay", "0", "--timeout", "5"]
    main(args + ["--out", str(tmp_path / "a.json")])
    capsys.readouterr()
    main(args + ["--out", str(tmp_path / "b.json")])
    assert "0 websites to scrape" in capsys.readouterr().out
    data = json.load(open(tmp_path / "b.json"))
    assert data["companies"][0]["Best Email"] == "export@acme-steel.in"


@pytest.mark.skipif(importlib.util.find_spec("playwright") is None, reason="playwright not installed")
def test_render_mode_finds_js_contacts(site_url):
    import os
    from contact_scraper.fetcher import Renderer
    fetcher = Fetcher(timeout=5)
    static = crawl_site(site_url + "/js/", fetcher, delay=0)
    assert "info@js-only.in" not in {e["email"] for e in static["emails"]}
    r = Renderer(fetcher, timeout=15, executable_path=os.environ.get("CHROMIUM_PATH"))
    try:
        res = crawl_site(site_url + "/js/", r, delay=0, method="rendered")
    finally:
        r.close()
    assert "info@js-only.in" in {e["email"] for e in res["emails"]}


def test_where_filter_and_lead_sort(tmp_path, site_url):
    out = tmp_path / "leads.xlsx"
    main([str(_input(tmp_path, site_url)), "--where", "City=pune,mumbai", "--sort", "lead",
          "--out", str(out), "--cache", str(tmp_path / "c.json"), "--delay", "0"])
    rows = list(openpyxl.load_workbook(out)["Companies"].iter_rows(values_only=True))
    head = rows[0]
    recs = [dict(zip(head, r)) for r in rows[1:]]
    assert [r["Company Name"] for r in recs] == ["Acme Steel", "No Site Co"]   # Delhi dropped
    acme = recs[0]
    assert acme["Lead Priority"] == "Hot"
    assert "germany" in acme["Europe Signals"] and "ce marked" in acme["Certifications"]
    assert recs[1]["Lead Priority"] == "Unknown"


def test_cli_discover_mode(tmp_path, site_url, monkeypatch):
    import sys
    import types

    class FakeDDGS:
        def text(self, query, region=None, max_results=20):
            return [{"href": site_url + "/", "title": "Acme Steel Pvt Ltd | Wire",
                     "body": "Steel wire exporter, Visakhapatnam, Andhra Pradesh"}]

    monkeypatch.setitem(sys.modules, "ddgs", types.SimpleNamespace(DDGS=FakeDDGS))
    out = tmp_path / "ap.xlsx"
    main(["--discover", "andhra-pradesh", "--discover-cities", "Visakhapatnam",
          "--discover-sectors", "steel wire", "--target", "5", "--search-delay", "0",
          "--sort", "lead", "--out", str(out), "--cache", str(tmp_path / "c.json"),
          "--delay", "0"])
    rows = list(openpyxl.load_workbook(out)["Companies"].iter_rows(values_only=True))
    rec = dict(zip(rows[0], rows[1]))
    assert rec["Company Name"] == "Acme Steel Pvt Ltd"
    assert rec["City"] == "Visakhapatnam" and rec["State"] == "Andhra Pradesh"
    assert rec["Best Email"] == "export@acme-steel.in" and rec["Lead Priority"] == "Hot"


def test_missing_file_gives_clear_message(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit) as e:
        main(["nope.xlsx"])
    assert "File not found: nope.xlsx" in str(e.value) and str(tmp_path) in str(e.value)
    with pytest.raises(SystemExit) as e:
        main(["--discover", "andhra-pradesh", "--exclude", "old.xlsx"])
    assert "File not found: old.xlsx" in str(e.value)


def test_batches_deliver_new_companies_each_run(tmp_path, site_url, monkeypatch, capsys):
    f = tmp_path / "many.csv"
    with open(f, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["City", "Company Name", "Website"])
        w.writerow(["Pune", "Acme Steel", site_url])
        w.writerow(["Delhi", "Ghost One", "http://127.0.0.1:9/a"])
        w.writerow(["Delhi", "No Site Co", ""])
    uploads = []
    import contact_scraper.gsheets as gs
    monkeypatch.setattr(gs, "add_batch_tab",
                        lambda recs, tab, sid, book, *a: (uploads.append((tab, sid, len(recs)))
                                                          or ("SHEET1", "link")))
    args = [str(f), "--batch-size", "2", "--out", str(tmp_path / "leads.xlsx"),
            "--cache", str(tmp_path / "c.json"), "--delay", "0", "--timeout", "3", "--gsheet", "AP"]
    main(args)
    main(args)
    with pytest.raises(SystemExit, match="No new companies"):
        main(args)
    assert (tmp_path / "leads_batch1.xlsx").exists() and (tmp_path / "leads_batch2.xlsx").exists()
    assert [(u[0].split(" - ")[0], u[1], u[2]) for u in uploads] == \
        [("Batch 1", None, 2), ("Batch 2", "SHEET1", 1)]
    b2 = list(openpyxl.load_workbook(tmp_path / "leads_batch2.xlsx")["Companies"]
              .iter_rows(values_only=True))
    assert [r[0] for r in b2[1:]] == ["No Site Co"]


@pytest.fixture
def fake_sheet():
    """A local stand-in for the Apps Script web app."""
    import http.server
    import threading

    sheet = {"tabs": {}, "calls": 0}

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            sheet["calls"] += 1
            if d["key"] != "s3cret":
                body = {"ok": False, "error": "wrong key"}
            else:
                tab = sheet["tabs"].setdefault(d["tab"], [])
                if d["reset"]:
                    tab.clear()
                if not tab:
                    tab.append(d["header"])
                tab.extend(d["rows"])
                body = {"ok": True, "url": "https://docs.google.com/spreadsheets/d/X"}
            out = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(out)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    sheet["url"] = f"http://127.0.0.1:{srv.server_address[1]}/exec"
    yield sheet
    srv.shutdown()


def test_webhook_batches_without_local_file(tmp_path, site_url, fake_sheet, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    args = [str(_input(tmp_path, site_url)), "--batch-size", "2", "--out", "none",
            "--webhook", fake_sheet["url"], "--webhook-key", "s3cret",
            "--cache", str(tmp_path / "c.json"), "--delay", "0", "--timeout", "3"]
    main(args)
    main(args)
    assert not list(tmp_path.glob("*.xlsx"))                  # nothing saved locally
    tabs = fake_sheet["tabs"]
    assert [t.split(" - ")[0] for t in tabs] == ["Batch 1", "Batch 2"]
    b1 = list(tabs.values())[0]
    assert b1[0][0] == "Company Name" and len(b1) == 3       # header + 2 companies
    assert "Sent to Google Sheet" in capsys.readouterr().out


def test_webhook_wrong_key_keeps_batch_undelivered(tmp_path, site_url, fake_sheet):
    args = [str(_input(tmp_path, site_url)), "--batch-size", "2", "--out", "none",
            "--webhook", fake_sheet["url"], "--webhook-key", "nope",
            "--cache", str(tmp_path / "c.json"), "--delay", "0", "--timeout", "3"]
    with pytest.raises(SystemExit, match="wrong key"):
        main(args)
    cache = json.load(open(tmp_path / "c.json"))
    assert cache.get("delivered", []) == []


def test_webhook_sends_in_chunks(fake_sheet):
    from contact_scraper.gsheets import post_to_webhook
    recs = [{"Company": f"C{i}", "Score": i} for i in range(5)]
    post_to_webhook(fake_sheet["url"], "s3cret", "T", recs, chunk=2)
    assert fake_sheet["calls"] == 3
    assert fake_sheet["tabs"]["T"] == [["Company", "Score"]] + [[f"C{i}", i] for i in range(5)]


def test_out_none_requires_webhook(tmp_path, site_url):
    with pytest.raises(SystemExit, match="needs --webhook"):
        main([str(_input(tmp_path, site_url)), "--out", "none"])


def test_several_batches_in_one_command(tmp_path, site_url, fake_sheet, capsys):
    args = [str(_input(tmp_path, site_url)), "--batch-size", "1", "--batches", "5",
            "--out", "none", "--webhook", fake_sheet["url"], "--webhook-key", "s3cret",
            "--cache", str(tmp_path / "c.json"), "--delay", "0", "--timeout", "3"]
    main(args)
    # Acme and Ghost share the host 127.0.0.1, so they count as one company
    assert [t.split(" - ")[0] for t in fake_sheet["tabs"]] == ["Batch 1", "Batch 2"]
    assert "No new companies left - stopping." in capsys.readouterr().out


def test_save_cache_retries_when_file_is_locked(tmp_path, monkeypatch):
    from contact_scraper import cli
    calls = {"n": 0}
    real_replace = os.replace

    def flaky_replace(a, b):
        calls["n"] += 1
        if calls["n"] < 3:
            raise PermissionError("locked by OneDrive")
        real_replace(a, b)

    monkeypatch.setattr(cli.os, "replace", flaky_replace)
    monkeypatch.setattr(cli.time, "sleep", lambda s: None)
    cli.save_cache({"version": 3, "x": 1}, str(tmp_path / "c.json"))
    assert json.load(open(tmp_path / "c.json"))["x"] == 1 and calls["n"] == 3
