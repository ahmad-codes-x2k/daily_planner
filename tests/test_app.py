import unittest
from datetime import date
from unittest.mock import patch

from app import create_app
from app.services.sheets_service import GoogleSheetsStore


class MemorySheetsStore:
    def __init__(self):
        self.tasks = {}
        self.categories = {}
        self.summaries = {}
        self.settings = {
            "timezone": "Asia/Karachi",
            "theme": "light",
            "notification_enabled": "true",
            "reminder_minutes": "15",
        }

    def list_tasks(self):
        return [dict(row) for row in self.tasks.values()]

    def get_task(self, task_id):
        row = self.tasks.get(str(task_id))
        return dict(row) if row else None

    def save_task(self, task):
        self.tasks[str(task["task_id"])] = dict(task)
        return dict(task)

    def save_tasks(self, tasks):
        for task in tasks:
            self.save_task(task)

    def delete_task(self, task_id):
        return self.tasks.pop(str(task_id), None) is not None

    def list_categories(self):
        if not self.categories:
            for category_id, name, color in [
                ("seed-work", "Work", "#4f46e5"),
                ("seed-study", "Study", "#0ea5e9"),
            ]:
                self.save_category({
                    "category_id": category_id,
                    "category_name": name,
                    "category_color": color,
                })
        return [dict(row, id=row["category_id"]) for row in self.categories.values()]

    def get_category(self, category_id):
        row = self.categories.get(str(category_id))
        return dict(row, id=row["category_id"]) if row else None

    def save_category(self, category):
        self.categories[str(category["category_id"])] = dict(category)
        return dict(category, id=category["category_id"])

    def list_summaries(self):
        return [dict(row) for row in self.summaries.values()]

    def save_summary(self, summary):
        self.summaries[summary["summary_id"]] = dict(summary)
        return dict(summary)

    def save_summaries(self, summaries):
        for summary in summaries:
            self.save_summary(summary)

    def list_settings(self):
        return dict(self.settings)

    def save_settings(self, changes):
        self.settings.update({key: str(value).lower() if isinstance(value, bool) else str(value) for key, value in changes.items()})
        return dict(self.settings)

    def ping(self):
        return {
            "tasks": len(self.tasks),
            "categories": len(self.categories),
            "summaries": len(self.summaries),
        }


class MemoryWorksheet:
    def __init__(self, title):
        self.title = title
        self.rows = []

    def row_values(self, row_number):
        if row_number > len(self.rows):
            return []
        return list(self.rows[row_number - 1])

    def get_all_values(self):
        return [list(row) for row in self.rows]

    def _column_index(self, label):
        result = 0
        for character in label:
            result = result * 26 + ord(character.upper()) - 64
        return result - 1

    def update(self, range_name, values, value_input_option=None):
        start, _, end = range_name.partition(":")
        column_label = "".join(character for character in start if character.isalpha())
        row_number = int("".join(character for character in start if character.isdigit()))
        start_column = self._column_index(column_label)
        end_column_label = "".join(character for character in end if character.isalpha()) if end else column_label
        end_column = self._column_index(end_column_label)
        while len(self.rows) < row_number:
            self.rows.append([])
        for offset, value in enumerate(values[0]):
            column = start_column + offset
            while len(self.rows[row_number - 1]) <= column:
                self.rows[row_number - 1].append("")
            self.rows[row_number - 1][column] = str(value)
        while len(self.rows[row_number - 1]) <= end_column:
            self.rows[row_number - 1].append("")

    def append_rows(self, rows, value_input_option=None):
        self.rows.extend([[str(value) for value in row] for row in rows])

    def batch_update(self, updates, value_input_option=None):
        for update in updates:
            self.update(update["range"], update["values"], value_input_option)

    def delete_rows(self, row_number):
        del self.rows[row_number - 1]


class MemorySpreadsheet:
    def __init__(self):
        self.worksheets = {}

    def worksheet(self, title):
        if title not in self.worksheets:
            from gspread.exceptions import WorksheetNotFound
            raise WorksheetNotFound(title)
        return self.worksheets[title]

    def add_worksheet(self, title, rows, cols):
        worksheet = MemoryWorksheet(title)
        self.worksheets[title] = worksheet
        return worksheet


class TestConfig:
    TESTING = True
    SECRET_KEY = "test"


class DailyPlannerTests(unittest.TestCase):
    def setUp(self):
        self.store = MemorySheetsStore()
        TestConfig.SHEETS_STORE_FACTORY = staticmethod(lambda: self.store)
        self.app = create_app(TestConfig)
        self.client = self.app.test_client()

    def test_secret_key_is_required(self):
        class MissingSecretConfig:
            pass

        with self.assertRaisesRegex(RuntimeError, "SECRET_KEY"):
            create_app(MissingSecretConfig)

        class DefaultSecretConfig:
            SECRET_KEY = "change-this-in-production"

        with self.assertRaisesRegex(RuntimeError, "SECRET_KEY"):
            create_app(DefaultSecretConfig)

    def test_personal_branding_and_photo_assets_are_served(self):
        dashboard = self.client.get("/")
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn(b"Dashboard | Ahmad Khan", dashboard.data)
        self.assertIn(b"/static/images/ahmad-khan.png", dashboard.data)
        self.assertIn(b"/static/icons/ahmad-khan-icon.png", dashboard.data)

        with self.client.get("/static/images/ahmad-khan.png") as avatar:
            self.assertEqual(avatar.status_code, 200)
            self.assertEqual(avatar.mimetype, "image/png")

        manifest = self.client.get("/manifest.json").get_json()
        self.assertEqual(manifest["name"], "Ahmad Khan")
        with self.client.get(manifest["icons"][0]["src"]) as icon:
            self.assertEqual(icon.mimetype, "image/png")

    def test_create_edit_complete_refresh_history_and_delete(self):
        category_id = self.store.list_categories()[0]["category_id"]
        create = self.client.post("/api/tasks", json={
            "task_id": "idempotent-task-1",
            "task_name": "Write tests",
            "description": "Test persistence",
            "category_id": category_id,
            "task_date": date.today().isoformat(),
            "start_time": "09:00",
            "end_time": "10:00",
            "priority": "High",
        })
        self.assertEqual(create.status_code, 201)
        task_id = create.get_json()["created"][0]

        edit = self.client.put(f"/api/tasks/{task_id}", json={
            "task_name": "Write better tests",
            "task_date": date.today().isoformat(),
            "start_time": "10:00",
            "end_time": "11:00",
            "category_id": category_id,
            "priority": "Medium",
        })
        self.assertEqual(edit.status_code, 200)
        self.assertEqual(edit.get_json()["task_name"], "Write better tests")

        complete = self.client.patch(
            f"/api/tasks/{task_id}/complete", json={"completed": True}
        )
        self.assertEqual(complete.status_code, 200)
        self.assertEqual(complete.get_json()["summary"]["productivity_percentage"], 100)

        refreshed_app = create_app(TestConfig)
        refreshed = refreshed_app.test_client().get("/api/tasks").get_json()
        self.assertEqual(len(refreshed), 1)
        self.assertEqual(refreshed[0]["status"], "Completed")
        self.assertEqual(
            self.client.get(f"/api/history?range=custom&start={date.today()}&end={date.today()}").get_json()["days"][0]["completed_tasks"],
            1,
        )
        self.assertEqual(self.client.get("/api/analytics/weekly").status_code, 200)
        self.assertEqual(
            self.client.get(f"/api/analytics/monthly?month={date.today():%Y-%m}").status_code,
            200,
        )

        delete = self.client.delete(f"/api/tasks/{task_id}")
        self.assertEqual(delete.status_code, 200)
        self.assertEqual(self.client.get("/api/tasks").get_json(), [])
        self.assertEqual(self.client.get("/api/dashboard/stats").get_json()["total_tasks"], 0)

    def test_duplicate_create_is_idempotent(self):
        payload = {
            "task_id": "offline-retry-id",
            "task_name": "Retry-safe task",
            "task_date": date.today().isoformat(),
        }
        first = self.client.post("/api/tasks", json=payload)
        second = self.client.post("/api/tasks", json=payload)
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(len(self.store.tasks), 1)

    def test_rejects_invalid_time_and_schedule_overlap(self):
        invalid = self.client.post("/api/tasks", json={
            "task_name": "Invalid",
            "task_date": date.today().isoformat(),
            "start_time": "11:00",
            "end_time": "10:00",
        })
        self.assertEqual(invalid.status_code, 400)
        first = self.client.post("/api/tasks", json={
            "task_name": "First",
            "task_date": date.today().isoformat(),
            "start_time": "09:00",
            "end_time": "10:00",
        })
        self.assertEqual(first.status_code, 201)
        overlap = self.client.post("/api/tasks", json={
            "task_name": "Overlap",
            "task_date": date.today().isoformat(),
            "start_time": "09:30",
            "end_time": "10:30",
        })
        self.assertEqual(overlap.status_code, 409)

    def test_sheets_connection_failure_is_graceful(self):
        class BadSheetsConfig:
            TESTING = True
            SECRET_KEY = "test"
            GOOGLE_SHEET_ID = "test-id"
            GOOGLE_SERVICE_ACCOUNT_JSON = "not-json"

        response = create_app(BadSheetsConfig).test_client().get("/api/database/status")
        self.assertEqual(response.status_code, 503)
        self.assertIn("Google Sheets", response.get_json()["error"])

    def test_settings_and_categories_use_store(self):
        create = self.client.post("/api/categories", json={
            "category_name": "Fitness",
            "category_color": "#123456",
        })
        self.assertEqual(create.status_code, 201)
        saved = self.client.post("/api/settings", json={"theme": "dark"})
        self.assertEqual(saved.get_json()["theme"], "dark")
        self.assertEqual(self.client.get("/api/settings").get_json()["theme"], "dark")

    def test_google_sheets_store_crud_and_worksheet_headers(self):
        spreadsheet = MemorySpreadsheet()
        store = GoogleSheetsStore(sheet_id="sheet-id", service_account_json="{}")
        store._spreadsheet = spreadsheet
        store.ensure_structure()
        category = store.save_category({
            "category_id": "category-1",
            "category_name": "Work",
            "category_color": "#123456",
        })
        task = {
            "task_id": "task-1",
            "task_name": "Persist in Sheets",
            "task_date": date.today().isoformat(),
            "category_id": category["category_id"],
            "priority": "High",
            "status": "Pending",
        }
        store.save_task(task)
        self.assertEqual(store.get_task("task-1")["task_name"], "Persist in Sheets")
        task["status"] = "Completed"
        store.save_task(task)
        self.assertEqual(store.get_task("task-1")["status"], "Completed")
        self.assertEqual(
            spreadsheet.worksheet("Tasks").row_values(1)[0],
            "task_id",
        )
        self.assertTrue(store.delete_task("task-1"))
        reopened = GoogleSheetsStore(sheet_id="sheet-id", service_account_json="{}")
        reopened._spreadsheet = spreadsheet
        self.assertIsNone(reopened.get_task("task-1"))

    def test_legacy_import_is_idempotent(self):
        store = GoogleSheetsStore(sheet_id="sheet-id", service_account_json="{}")
        store._spreadsheet = MemorySpreadsheet()
        category = {
            "category_id": "sqlite-category-1",
            "category_name": "Imported",
            "category_color": "#123456",
            "created_at": "2026-01-01",
        }
        task = {
            "task_id": "sqlite-task-1",
            "title": "Imported task",
            "task_name": "Imported task",
            "description": "legacy row",
            "task_date": "2026-01-01",
            "start_time": "09:00",
            "end_time": "09:30",
            "category_id": category["category_id"],
            "category": category["category_name"],
            "category_color": category["category_color"],
            "priority": "High",
            "status": "Completed",
            "recurrence": "None",
            "completed_at": "2026-01-01T09:30:00",
            "created_at": "2026-01-01",
            "updated_at": "2026-01-01",
        }
        summary = {
            "summary_id": "sqlite-summary-1",
            "summary_date": "2026-01-01",
            "total_tasks": 1,
            "completed_tasks": 1,
            "pending_tasks": 0,
            "missed_tasks": 0,
            "productivity_percentage": 100.0,
            "created_at": "2026-01-01",
            "updated_at": "2026-01-01",
        }
        queue = {
            "queue_id": "sqlite-sync-1",
            "record_type": "Task",
            "record_id": 1,
            "operation": "Create",
            "sync_status": "Pending",
            "retry_count": 0,
            "last_error": "",
            "created_at": "2026-01-01",
        }
        args = ([category], [task], [summary], {"theme": "dark"})
        first = store.import_legacy_data(*args, sync_queue=[queue])
        second = store.import_legacy_data(*args, sync_queue=[queue])
        self.assertEqual(first["tasks_added"], 1)
        self.assertEqual(first["summaries_added"], 1)
        self.assertEqual(first["legacy_queue_rows_added"], 1)
        self.assertEqual(second["tasks_added"], 0)
        self.assertEqual(second["categories_added"], 0)
        self.assertEqual(second["summaries_added"], 0)
        self.assertEqual(second["legacy_queue_rows_added"], 0)

    def test_google_api_outage_returns_safe_service_unavailable(self):
        from app.services.sheets_service import GoogleSheetsStore

        class OutageConfig:
            TESTING = True
            SECRET_KEY = "test"

        store = GoogleSheetsStore(
            sheet_id="sheet-id",
            service_account_json='{"client_email":"private@example.test"}',
        )
        OutageConfig.SHEETS_STORE_FACTORY = staticmethod(lambda: store)
        with patch(
            "app.services.sheets_service.Credentials.from_service_account_info",
            return_value=object(),
        ) as parse_credentials, patch(
            "app.services.sheets_service.gspread.authorize"
        ) as authorize:
            authorize.return_value.open_by_key.side_effect = RuntimeError(
                "private remote transport details"
            )
            with self.assertLogs(
                "app.services.sheets_service", level="ERROR"
            ) as logged:
                response = create_app(OutageConfig).test_client().get(
                    "/api/database/status"
                )
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private@example.test", response.get_data(as_text=True))
        self.assertNotIn("private remote transport details", response.get_data(as_text=True))
        log_output = "\n".join(logged.output)
        self.assertNotIn("private@example.test", log_output)
        self.assertNotIn("private remote transport details", log_output)
        parse_credentials.assert_called_once()
