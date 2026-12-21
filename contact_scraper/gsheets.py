"""Google Sheets output (optional): upload a report, or add each batch as a new tab."""
import os

# Full Drive access is needed to put files into a folder the tool didn't create.
# The OAuth client is your own, and the token stays on your computer.
SCOPES = ["https://www.googleapis.com/auth/drive"]
CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".contact_scraper")
TOKEN_FILE = "google_token_v2.json"
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
SHEET_MIME = "application/vnd.google-apps.spreadsheet"

SETUP_HELP = """Google Sheets upload needs a one-time setup (about 5 minutes):
  1. Open https://console.cloud.google.com/ and create a project (any name).
  2. APIs & Services > Library > enable "Google Drive API" AND "Google Sheets API".
  3. APIs & Services > OAuth consent screen > External > add your own email as a test user.
  4. APIs & Services > Credentials > Create credentials > OAuth client ID > Desktop app.
  5. Download the JSON and save it as credentials.json in this folder, or as:  {path}
Then run the command again. Your report is already saved, and scraped sites are cached,
so the rerun is quick. A browser window asks you to allow access once
(Google says the app is unverified: it's your own app, click Advanced > Go to ...)."""


def default_credentials_path():
    local = os.path.abspath("credentials.json")
    return local if os.path.exists(local) else os.path.join(CONFIG_DIR, "credentials.json")


def _libs():
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaFileUpload
    except ImportError as e:
        raise RuntimeError("Google Sheets upload needs:  pip install google-api-python-client "
                           "google-auth-oauthlib") from e
    return Request, Credentials, InstalledAppFlow, build, MediaFileUpload


def _creds(credentials_path=None):
    Request, Credentials, InstalledAppFlow, _, _ = _libs()
    credentials_path = credentials_path or default_credentials_path()
    token_path = os.path.join(CONFIG_DIR, TOKEN_FILE)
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
    return creds


def upload_as_sheet(xlsx_path, title, credentials_path=None, folder_id=None):
    """Upload an .xlsx to Drive, converted to a Google Sheet. Returns its link."""
    _, _, _, build, MediaFileUpload = _libs()
    drive = build("drive", "v3", credentials=_creds(credentials_path), cache_discovery=False)
    meta = {"name": title, "mimeType": SHEET_MIME}
    if folder_id:
        meta["parents"] = [folder_id]
    media = MediaFileUpload(xlsx_path, mimetype=XLSX_MIME, resumable=True)
    created = drive.files().create(body=meta, media_body=media,
                                   fields="id,webViewLink").execute()
    return created.get("webViewLink") or f"https://docs.google.com/spreadsheets/d/{created['id']}"


def _cell(v):
    if v is None:
        return ""
    if isinstance(v, (int, float, bool)):
        return v
    return str(v)


def add_batch_tab(records, tab_title, spreadsheet_id=None, book_title="Leads",
                  credentials_path=None, folder_id=None):
    """Write records (list of dicts) to a new tab. Creates the spreadsheet the first time.

    Returns (spreadsheet_id, link)."""
    _, _, _, build, _ = _libs()
    creds = _creds(credentials_path)
    sheets = build("sheets", "v4", credentials=creds, cache_discovery=False)
    drive = build("drive", "v3", credentials=creds, cache_discovery=False)

    if spreadsheet_id:
        try:
            meta = sheets.spreadsheets().get(spreadsheetId=spreadsheet_id,
                                             fields="sheets.properties.title").execute()
        except Exception:
            spreadsheet_id = None  # deleted or no access: start a new one
    if not spreadsheet_id:
        body = {"name": book_title, "mimeType": SHEET_MIME}
        if folder_id:
            body["parents"] = [folder_id]
        spreadsheet_id = drive.files().create(body=body, fields="id").execute()["id"]
        meta = sheets.spreadsheets().get(spreadsheetId=spreadsheet_id,
                                         fields="sheets.properties").execute()
        first = meta["sheets"][0]["properties"]
        requests = [{"updateSheetProperties": {
            "properties": {"sheetId": first["sheetId"], "title": tab_title,
                           "gridProperties": {"frozenRowCount": 1}},
            "fields": "title,gridProperties.frozenRowCount"}}]
        sheet_id = first["sheetId"]
    else:
        existing = {s["properties"]["title"] for s in meta.get("sheets", [])}
        base, n = tab_title, 2
        while tab_title in existing:
            tab_title = f"{base} ({n})"
            n += 1
        reply = sheets.spreadsheets().batchUpdate(spreadsheetId=spreadsheet_id, body={
            "requests": [{"addSheet": {"properties": {
                "title": tab_title, "gridProperties": {"frozenRowCount": 1}}}}]}).execute()
        sheet_id = reply["replies"][0]["addSheet"]["properties"]["sheetId"]
        requests = []

    cols = list(records[0].keys()) if records else ["No new companies in this batch"]
    values = [cols] + [[_cell(r.get(c)) for c in cols] for r in records]
    requests.append({"repeatCell": {
        "range": {"sheetId": sheet_id, "startRowIndex": 0, "endRowIndex": 1},
        "cell": {"userEnteredFormat": {"textFormat": {"bold": True}}},
        "fields": "userEnteredFormat.textFormat.bold"}})
    sheets.spreadsheets().batchUpdate(spreadsheetId=spreadsheet_id,
                                      body={"requests": requests}).execute()
    sheets.spreadsheets().values().update(
        spreadsheetId=spreadsheet_id, range=f"'{tab_title}'!A1", valueInputOption="RAW",
        body={"values": values}).execute()
    return spreadsheet_id, f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}"


def post_to_webhook(url, key, tab, records, chunk=400, timeout=120):
    """Send records to the Apps Script receiver (extras/google_sheet_receiver.gs).
    No Google Cloud setup needed. Returns the sheet URL."""
    import requests
    cols = list(records[0].keys()) if records else ["No new companies in this batch"]
    rows = [[_cell(r.get(c)) for c in cols] for r in records]
    parts = [rows[i:i + chunk] for i in range(0, len(rows), chunk)] or [[]]
    sheet_url = None
    for n, part in enumerate(parts):
        payload = {"key": key, "tab": tab, "header": cols, "rows": part,
                   "reset": n == 0, "last": n == len(parts) - 1}
        try:
            r = requests.post(url, json=payload, timeout=timeout)
            data = r.json()
        except (requests.RequestException, ValueError) as e:
            raise RuntimeError(f"Could not send to the Google Sheet ({type(e).__name__}). Check "
                               "the --webhook URL is the Web app URL and access is 'Anyone'.") from e
        if not data.get("ok"):
            raise RuntimeError(f"Google Sheet refused the data: {data.get('error', data)}. "
                               "Check --webhook-key matches KEY in the script.")
        sheet_url = data.get("url") or sheet_url
    return sheet_url
