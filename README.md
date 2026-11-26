# My Daily Planner

Flask daily routine and productivity app. Google Sheets is the primary and only live application datastore. It stores tasks, categories, settings, and daily summaries; no local database file is required at runtime.

## Requirements

- Python 3.10+
- A Google Cloud service account with the Google Sheets API enabled
- A Google spreadsheet shared with the service account email as an Editor

## Google Sheets preparation

1. Create a spreadsheet in Google Sheets and copy its spreadsheet ID from the URL.
2. In Google Cloud, enable the **Google Sheets API** and create a service account.
3. Share the spreadsheet with the service account's `client_email` as an Editor.
4. Configure `GOOGLE_SHEET_ID` with the spreadsheet ID.
5. Configure `GOOGLE_SERVICE_ACCOUNT_JSON` with the complete service account JSON object. The application reads this value using `json.loads()` and never sends it to the browser.

The app creates the `Tasks`, `Categories`, `Settings`, `Daily_Summary`, and `Legacy_Sync_Queue` worksheets and headers when first accessed. Existing worksheet headers and additional columns are preserved; required missing columns are appended.

### Local PowerShell setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:GOOGLE_SHEET_ID = "paste-your-spreadsheet-id"
$env:GOOGLE_SERVICE_ACCOUNT_JSON = (Get-Content .\service-account.json -Raw | ConvertFrom-Json | ConvertTo-Json -Compress)
$env:SECRET_KEY = (python -c "import secrets; print(secrets.token_hex(32))")
```

Keep `service-account.json` outside the repository. `.gitignore` also excludes common credential JSON filenames and `.env` files.

The SQLite migration is optional. Run it locally only if you need to import existing SQLite data into Google Sheets; it is not part of application startup or deployment:

```powershell
python migrate_sqlite_to_sheets.py
```

The migration script:

- Creates a SQLite backup at `instance\daily_planner_pre_sheets_backup_20261125.db` if one does not already exist.
- Uses stable, namespaced IDs so rerunning does not duplicate imported tasks/categories/summaries.
- Maps existing same-name categories rather than creating duplicate default categories.
- Verifies imported IDs, task fields, and source/remote record counts.
- Leaves both the original `instance\daily_planner.db` and its backup untouched.

If the backup already exists, the script does not overwrite it. Use `--backup` to select another backup path if you need a new snapshot.

Start the local server:

```powershell
python run.py
```

Open `http://127.0.0.1:5000`. The app starts without connecting to Google at process startup; data API requests show a clear `503` response if Sheets credentials or access are not configured.

## Render deployment

Create a Render **Web Service** for this project root and configure:

- **Build Command:** `pip install -r requirements.txt`
- **Start Command:** `gunicorn run:app --bind 0.0.0.0:$PORT`

`run.py` exports the Flask application as `app`, so the Gunicorn target is `run:app`. The existing `requirements.txt` already includes Gunicorn and the Google Sheets dependencies; no additional production packages are required. Flask serves the existing `app/templates` and `app/static` directories directly, so no separate frontend build step is needed.

Add these variables under the Render service's **Environment** settings:

| Name | Value |
| --- | --- |
| `GOOGLE_SHEET_ID` | The ID of your Google spreadsheet. |
| `GOOGLE_SERVICE_ACCOUNT_JSON` | The complete service-account JSON. Paste it as a secret environment value; do not upload or commit a credential file. |
| `SECRET_KEY` | A strong, unique secret. Generate one with `python -c "import secrets; print(secrets.token_hex(32))"` and save it directly in Render. |

Enable the Google Sheets API and share the spreadsheet with the service account's `client_email` as an Editor before deploying. `DEBUG` is set to `False`; do not enable Flask debug mode in production. Startup fails if `SECRET_KEY` is missing or still has the insecure default.

Google Sheets is the only server-side application datastore. The deployed app does not use SQLite or require a Render persistent disk, so the Free instance's ephemeral filesystem does not affect planner data. The optional migration script uses SQLite only as a local import source; do not run it as part of the Render build or start command. The existing browser offline queue and service-worker cache remain client-side features, not the server's data store.

Google Sheets failures return generic messages to the browser. The app's Google Sheets error logs use generic operation messages and do not log raw exception strings or credential contents. The same spreadsheet ID and service account must be configured for each deployment/device.

## Data migration and verification

Do not delete the original SQLite database. After configuring the Google variables locally, run:

```powershell
python migrate_sqlite_to_sheets.py
```

Review the printed `Imported or already present` and `Verified` counts, then open the spreadsheet and inspect the Tasks, Categories, Settings, and Daily_Summary tabs. The migration is safe to rerun. Keep the SQLite database and backup until you have confirmed the imported records in Google Sheets.

The migration includes task recurrence and completion timestamps, category colors, historical daily summaries, settings, and the old synchronization queue as `Legacy_Sync_Queue`.

## Existing features

- CRUD task management, completion, recurrence, time conflict checks, search, filters, and sorting.
- Daily schedule, dashboard statistics, permanent summaries, and daily/weekly/monthly analytics calculated from Sheets records.
- Category management, theme and reminder settings, CSV export, and print reports.
- Responsive mobile layout, installable PWA, service worker, and offline mutation queue. Offline edits are sent to Google Sheets after connectivity returns.

