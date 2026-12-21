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
    (tmp_path / "google_token.json").write_text("{}")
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
