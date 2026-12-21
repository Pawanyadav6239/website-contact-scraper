import sys
import types

import pytest

from contact_scraper import gsheets


def install_fake_google(monkeypatch, created):
    class Creds:
        valid = True
        expired = False

        @classmethod
        def from_authorized_user_file(cls, path, scopes):
            return cls()

        def to_json(self):
            return "{}"

    class Files:
        def create(self, body, media_body, fields):
            created.update(body)
            return types.SimpleNamespace(execute=lambda: {"id": "abc", "webViewLink": "https://sheet/abc"})

    drive = types.SimpleNamespace(files=lambda: Files())
    mods = {
        "google": types.ModuleType("google"),
        "google.auth": types.ModuleType("google.auth"),
        "google.auth.transport": types.ModuleType("google.auth.transport"),
        "google.auth.transport.requests": types.SimpleNamespace(Request=object),
        "google.oauth2": types.ModuleType("google.oauth2"),
        "google.oauth2.credentials": types.SimpleNamespace(Credentials=Creds),
        "google_auth_oauthlib": types.ModuleType("google_auth_oauthlib"),
        "google_auth_oauthlib.flow": types.SimpleNamespace(InstalledAppFlow=None),
        "googleapiclient": types.ModuleType("googleapiclient"),
        "googleapiclient.discovery": types.SimpleNamespace(build=lambda *a, **k: drive),
        "googleapiclient.http": types.SimpleNamespace(MediaFileUpload=lambda *a, **k: None),
    }
    for name, mod in mods.items():
        monkeypatch.setitem(sys.modules, name, mod)


def test_upload_uses_saved_token(monkeypatch, tmp_path):
    created = {}
    install_fake_google(monkeypatch, created)
    monkeypatch.setattr(gsheets, "CONFIG_DIR", str(tmp_path))
    (tmp_path / gsheets.TOKEN_FILE).write_text("{}")
    link = gsheets.upload_as_sheet("x.xlsx", "Leads", folder_id="F1")
    assert link == "https://sheet/abc"
    assert created == {"name": "Leads", "mimeType": "application/vnd.google-apps.spreadsheet",
                       "parents": ["F1"]}


def test_missing_credentials_explains_setup(monkeypatch, tmp_path):
    install_fake_google(monkeypatch, {})
    monkeypatch.setattr(gsheets, "CONFIG_DIR", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    with pytest.raises(RuntimeError, match="one-time setup"):
        gsheets.upload_as_sheet("x.xlsx", "Leads")


class FakeSheetsService:
    """Records calls to a fake Sheets/Drive API."""

    def __init__(self):
        self.tabs = {}          # spreadsheet id -> {title: values}
        self.parents = {}

    # drive
    def files(self):
        svc = self

        class Files:
            def create(self, body, fields, media_body=None):
                sid = f"S{len(svc.tabs) + 1}"
                svc.tabs[sid] = {"Sheet1": None}
                svc.parents[sid] = body.get("parents")
                return types.SimpleNamespace(execute=lambda: {"id": sid})
        return Files()

    # sheets
    def spreadsheets(self):
        svc = self

        class Values:
            def update(self, spreadsheetId, range, valueInputOption, body):
                tab = range.split("'")[1]
                svc.tabs[spreadsheetId][tab] = body["values"]
                return types.SimpleNamespace(execute=lambda: {})

        class Book:
            def get(self, spreadsheetId, fields):
                if spreadsheetId not in svc.tabs:
                    raise KeyError(spreadsheetId)
                props = [{"properties": {"title": t, "sheetId": i}}
                         for i, t in enumerate(svc.tabs[spreadsheetId])]
                return types.SimpleNamespace(execute=lambda: {"sheets": props})

            def batchUpdate(self, spreadsheetId, body):
                tabs = svc.tabs[spreadsheetId]
                reply = {"replies": []}
                for r in body["requests"]:
                    if "updateSheetProperties" in r:
                        new = r["updateSheetProperties"]["properties"]["title"]
                        old = list(tabs)[r["updateSheetProperties"]["properties"]["sheetId"]]
                        tabs[new] = tabs.pop(old)
                    if "addSheet" in r:
                        t = r["addSheet"]["properties"]["title"]
                        tabs[t] = None
                        reply["replies"].append({"addSheet": {"properties": {"sheetId": len(tabs) - 1}}})
                return types.SimpleNamespace(execute=lambda: reply)

            def values(self):
                return Values()
        return Book()


def test_batches_become_tabs_in_one_sheet(monkeypatch, tmp_path):
    install_fake_google(monkeypatch, {})
    svc = FakeSheetsService()
    monkeypatch.setitem(sys.modules, "googleapiclient.discovery",
                        types.SimpleNamespace(build=lambda *a, **k: svc))
    monkeypatch.setattr(gsheets, "CONFIG_DIR", str(tmp_path))
    (tmp_path / gsheets.TOKEN_FILE).write_text("{}")
    sid, link = gsheets.add_batch_tab([{"Company": "A", "Score": 90}], "Batch 1",
                                      None, "AP Leads", folder_id="F1")
    sid2, _ = gsheets.add_batch_tab([{"Company": "B", "Score": None}], "Batch 2", sid, "AP Leads")
    sid3, _ = gsheets.add_batch_tab([{"Company": "C"}], "Batch 2", sid, "AP Leads")
    assert sid == sid2 == sid3 and svc.parents[sid] == ["F1"]
    assert list(svc.tabs[sid]) == ["Batch 1", "Batch 2", "Batch 2 (2)"]
    assert svc.tabs[sid]["Batch 1"] == [["Company", "Score"], ["A", 90]]
    assert svc.tabs[sid]["Batch 2"] == [["Company", "Score"], ["B", ""]]
    assert link.endswith(sid)
