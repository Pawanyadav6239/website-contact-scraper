"""Upload the finished Excel report to Google Drive as a Google Sheet (optional)."""
import os

SCOPES = ["https://www.googleapis.com/auth/drive.file"]  # only files this tool creates
CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".contact_scraper")
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

SETUP_HELP = """Google Sheets upload needs a one-time setup (about 5 minutes):
  1. Open https://console.cloud.google.com/ and create a project (any name).
  2. APIs & Services > Library > enable "Google Drive API".
  3. APIs & Services > OAuth consent screen > External > add your own email as a test user.
  4. APIs & Services > Credentials > Create credentials > OAuth client ID > Desktop app.
  5. Download the JSON and save it as:  {path}
Then run the command again. A browser window asks you to allow access once."""


def default_credentials_path():
    local = os.path.abspath("credentials.json")
    return local if os.path.exists(local) else os.path.join(CONFIG_DIR, "credentials.json")


def upload_as_sheet(xlsx_path, title, credentials_path=None, folder_id=None):
    """Upload xlsx_path to Drive, converted to a Google Sheet. Returns its link."""
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaFileUpload
    except ImportError as e:
        raise RuntimeError("Google Sheets upload needs:  pip install google-api-python-client "
                           "google-auth-oauthlib") from e

    credentials_path = credentials_path or default_credentials_path()
    token_path = os.path.join(CONFIG_DIR, "google_token.json")
    creds = None
    if os.path.exists(token_path):
        creds = Credentials.from_authorized_user_file(token_path, SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not os.path.exists(credentials_path):
                raise RuntimeError(SETUP_HELP.format(path=os.path.join(CONFIG_DIR,
                                                                       "credentials.json")))
            flow = InstalledAppFlow.from_client_secrets_file(credentials_path, SCOPES)
            creds = flow.run_local_server(port=0)
        os.makedirs(CONFIG_DIR, exist_ok=True)
        with open(token_path, "w", encoding="utf-8") as f:
            f.write(creds.to_json())

    drive = build("drive", "v3", credentials=creds, cache_discovery=False)
    meta = {"name": title, "mimeType": "application/vnd.google-apps.spreadsheet"}
    if folder_id:
        meta["parents"] = [folder_id]
    media = MediaFileUpload(xlsx_path, mimetype=XLSX_MIME, resumable=True)
    created = drive.files().create(body=meta, media_body=media,
                                   fields="id,webViewLink").execute()
    return created.get("webViewLink") or f"https://docs.google.com/spreadsheets/d/{created['id']}"
