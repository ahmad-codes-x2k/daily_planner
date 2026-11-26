import json
import logging
import os
from datetime import datetime

import gspread
from google.oauth2.service_account import Credentials


LOGGER = logging.getLogger(__name__)
SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]

WORKSHEETS = {
    "Tasks": [
        "task_id", "title", "description", "task_name", "task_date",
        "start_time", "end_time", "category_id", "category", "category_color",
        "priority", "status", "recurrence", "completed_at", "created_at",
        "updated_at",
    ],
    "Categories": ["category_id", "category_name", "category_color", "created_at"],
    "Settings": ["setting_key", "setting_value"],
    "Daily_Summary": [
        "summary_id", "summary_date", "total_tasks", "completed_tasks",
        "pending_tasks", "missed_tasks", "productivity_percentage",
        "created_at", "updated_at",
    ],
    "Legacy_Sync_Queue": [
        "queue_id", "record_type", "record_id", "operation", "sync_status",
        "retry_count", "last_error", "created_at",
    ],
}

DEFAULT_SETTINGS = {
    "timezone": "Asia/Karachi",
    "theme": "light",
    "notification_enabled": "true",
    "reminder_minutes": "15",
}


class SheetsError(Exception):
    """A safe-to-display Google Sheets storage error."""


class SheetsUnavailable(SheetsError):
    pass


def _column_name(index):
    result = ""
    while index:
        index, remainder = divmod(index - 1, 26)
        result = chr(65 + remainder) + result
    return result


def _as_text(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


class GoogleSheetsStore:
    def __init__(self, sheet_id=None, service_account_json=None):
        self.sheet_id = sheet_id or os.getenv("GOOGLE_SHEET_ID")
        self.service_account_json = (
            service_account_json or os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON")
        )
        self._spreadsheet = None
        self._worksheets = {}

    def _connect(self):
        if self._spreadsheet is not None:
            return self._spreadsheet
        if not self.sheet_id or not self.service_account_json:
            raise SheetsUnavailable(
                "Google Sheets is not configured. Set GOOGLE_SHEET_ID and "
                "GOOGLE_SERVICE_ACCOUNT_JSON."
            )
        try:
            account_info = json.loads(self.service_account_json)
            credentials = Credentials.from_service_account_info(
                account_info, scopes=SCOPES
            )
            client = gspread.authorize(credentials)
            self._spreadsheet = client.open_by_key(self.sheet_id)
            return self._spreadsheet
        except Exception as exc:
            LOGGER.error("Google Sheets connection failed.")
            raise SheetsUnavailable(
                "Google Sheets is temporarily unavailable. Check the configured "
                "spreadsheet ID, service account access, and server logs."
            ) from exc

    def _worksheet(self, title):
        if title in self._worksheets:
            return self._worksheets[title]
        spreadsheet = self._connect()
        try:
            worksheet = spreadsheet.worksheet(title)
        except gspread.WorksheetNotFound:
            try:
                worksheet = spreadsheet.add_worksheet(
                    title=title, rows=1000, cols=max(20, len(WORKSHEETS[title]))
                )
            except Exception as exc:
                LOGGER.error("Unable to create a Google Sheets worksheet.")
                raise SheetsUnavailable(
                    "Google Sheets could not prepare the planner worksheets."
                ) from exc
        except Exception as exc:
            LOGGER.error("Unable to open a Google Sheets worksheet.")
            raise SheetsUnavailable(
                "Google Sheets could not open a required worksheet."
            ) from exc

        try:
            headers = worksheet.row_values(1)
            if not headers:
                worksheet.update(
                    "A1",
                    [WORKSHEETS[title]],
                    value_input_option="RAW",
                )
                headers = list(WORKSHEETS[title])
            else:
                headers = [header.strip() for header in headers]
                for required in WORKSHEETS[title]:
                    if required not in headers:
                        headers.append(required)
                worksheet.update(
                    f"A1:{_column_name(len(headers))}1",
                    [headers],
                    value_input_option="RAW",
                )
            self._worksheets[title] = worksheet
            return worksheet
        except SheetsError:
            raise
        except Exception as exc:
            LOGGER.error("Unable to initialize Google Sheets worksheet headers.")
            raise SheetsUnavailable(
                "Google Sheets could not initialize the planner worksheet headers."
            ) from exc

    def _records(self, title):
        worksheet = self._worksheet(title)
        try:
            values = worksheet.get_all_values()
        except Exception as exc:
            LOGGER.error("Unable to read a Google Sheets worksheet.")
            raise SheetsUnavailable(
                "Google Sheets could not read planner records."
            ) from exc
        if not values:
            return []
        headers = [header.strip() for header in values[0]]
        records = []
        for row in values[1:]:
            if not any(cell.strip() for cell in row):
                continue
            record = {
                header: row[index] if index < len(row) else ""
                for index, header in enumerate(headers)
                if header
            }
            records.append(record)
        return records

    def _append(self, title, records):
        if not records:
            return
        worksheet = self._worksheet(title)
        headers = worksheet.row_values(1)
        rows = [[_as_text(record.get(header)) for header in headers] for record in records]
        try:
            worksheet.append_rows(rows, value_input_option="RAW")
        except Exception as exc:
            LOGGER.error("Unable to append records to a Google Sheets worksheet.")
            raise SheetsUnavailable(
                "Google Sheets could not save planner records."
            ) from exc

    def _find_row(self, title, key, value):
        matches = [
            (row_number, record)
            for row_number, record in enumerate(self._records(title), start=2)
            if record.get(key) == _as_text(value)
        ]
        if len(matches) > 1:
            raise SheetsError(
                f"Duplicate {key} values were found in the {title} worksheet. "
                "Resolve duplicates before continuing."
            )
        return matches[0] if matches else None

    def _upsert(self, title, key, record):
        existing = self._find_row(title, key, record[key])
        if not existing:
            self._append(title, [record])
            return record
        row_number, previous = existing
        merged = dict(previous)
        merged.update(record)
        worksheet = self._worksheet(title)
        headers = worksheet.row_values(1)
        row = [_as_text(merged.get(header)) for header in headers]
        try:
            worksheet.update(
                f"A{row_number}:{_column_name(len(headers))}{row_number}",
                [row],
                value_input_option="RAW",
            )
        except Exception as exc:
            LOGGER.error("Unable to update a record in a Google Sheets worksheet.")
            raise SheetsUnavailable(
                "Google Sheets could not update a planner record."
            ) from exc
        return merged

    def _bulk_upsert(self, title, key, records):
        if not records:
            return
        worksheet = self._worksheet(title)
        headers = worksheet.row_values(1)
        existing = {}
        for row_number, record in enumerate(self._records(title), start=2):
            record_key = record.get(key)
            if not record_key:
                continue
            if record_key in existing:
                raise SheetsError(f"Duplicate {key} values were found in {title}.")
            existing[record_key] = (row_number, record)

        seen = set()
        updates = []
        additions = []
        for record in records:
            record_key = _as_text(record.get(key))
            if not record_key or record_key in seen:
                raise SheetsError(f"Missing or duplicate {key} in submitted records.")
            seen.add(record_key)
            prior = existing.get(record_key)
            merged = dict(prior[1]) if prior else {}
            merged.update(record)
            row = [_as_text(merged.get(header)) for header in headers]
            if prior:
                updates.append({
                    "range": f"A{prior[0]}:{_column_name(len(headers))}{prior[0]}",
                    "values": [row],
                })
            else:
                additions.append(row)
        try:
            if updates:
                worksheet.batch_update(updates, value_input_option="RAW")
            if additions:
                worksheet.append_rows(additions, value_input_option="RAW")
        except Exception as exc:
            LOGGER.error("Unable to batch save records to a Google Sheets worksheet.")
            raise SheetsUnavailable(
                "Google Sheets could not save planner records."
            ) from exc

    def _remove(self, title, key, value):
        existing = self._find_row(title, key, value)
        if not existing:
            return False
        try:
            self._worksheet(title).delete_rows(existing[0])
        except Exception as exc:
            LOGGER.error("Unable to delete a record from a Google Sheets worksheet.")
            raise SheetsUnavailable(
                "Google Sheets could not delete a planner record."
            ) from exc
        return True

    def _normalize_task(self, record):
        task_name = record.get("task_name") or record.get("title") or ""
        return {
            "id": record.get("task_id", ""),
            "task_id": record.get("task_id", ""),
            "task_name": task_name,
            "title": record.get("title") or task_name,
            "description": record.get("description", ""),
            "task_date": record.get("task_date", ""),
            "start_time": record.get("start_time", ""),
            "end_time": record.get("end_time", ""),
            "category_id": record.get("category_id", ""),
            "category": record.get("category", "") or "Uncategorized",
            "category_color": record.get("category_color", "") or "#64748b",
            "priority": record.get("priority", "") or "Medium",
            "status": record.get("status", "") or "Pending",
            "recurrence": record.get("recurrence", "") or "None",
            "completed_at": record.get("completed_at", "") or None,
            "created_at": record.get("created_at", ""),
            "updated_at": record.get("updated_at", ""),
        }

    def list_tasks(self):
        tasks = [
            self._normalize_task(record)
            for record in self._records("Tasks")
            if record.get("task_id")
        ]
        ids = [task["task_id"] for task in tasks]
        if len(ids) != len(set(ids)):
            raise SheetsError(
                "Duplicate task IDs were found in the Tasks worksheet. "
                "Resolve duplicates before continuing."
            )
        return tasks

    def get_task(self, task_id):
        task_id = _as_text(task_id)
        for task in self.list_tasks():
            if task["task_id"] == task_id:
                return task
        return None

    def save_task(self, task):
        task = self._normalize_task(task)
        task["task_id"] = _as_text(task.get("task_id"))
        task["id"] = task["task_id"]
        task["title"] = task["task_name"]
        if not task["task_id"]:
            raise SheetsError("A task ID is required.")
        return self._normalize_task(self._upsert("Tasks", "task_id", task))

    def save_tasks(self, tasks):
        normalized = []
        for task in tasks:
            record = self._normalize_task(task)
            record["task_id"] = _as_text(record.get("task_id"))
            record["id"] = record["task_id"]
            record["title"] = record["task_name"]
            normalized.append(record)
        self._bulk_upsert("Tasks", "task_id", normalized)

    def delete_task(self, task_id):
        return self._remove("Tasks", "task_id", _as_text(task_id))

    def list_categories(self):
        records = self._records("Categories")
        if not any(row.get("category_id") for row in records):
            now = datetime.now().isoformat()
            defaults = [
                ("seed-work", "Work", "#4f46e5"),
                ("seed-study", "Study", "#0ea5e9"),
                ("seed-health", "Health", "#10b981"),
                ("seed-personal", "Personal", "#f59e0b"),
                ("seed-spiritual", "Spiritual", "#8b5cf6"),
            ]
            self._append(
                "Categories",
                [
                    {
                        "category_id": category_id,
                        "category_name": name,
                        "category_color": color,
                        "created_at": now,
                    }
                    for category_id, name, color in defaults
                ],
            )
            records = self._records("Categories")
        ids = [row.get("category_id") for row in records if row.get("category_id")]
        if len(ids) != len(set(ids)):
            raise SheetsError(
                "Duplicate category IDs were found in the Categories worksheet."
            )
        return [
            {
                "id": row.get("category_id", ""),
                "category_id": row.get("category_id", ""),
                "category_name": row.get("category_name", ""),
                "category_color": row.get("category_color", "") or "#4f46e5",
                "created_at": row.get("created_at", ""),
            }
            for row in records
            if row.get("category_id")
        ]

    def get_category(self, category_id):
        category_id = _as_text(category_id)
        return next(
            (row for row in self.list_categories() if row["category_id"] == category_id),
            None,
        )

    def save_category(self, category):
        category_id = _as_text(category.get("category_id") or category.get("id"))
        if not category_id:
            raise SheetsError("A category ID is required.")
        record = {
            "category_id": category_id,
            "category_name": category.get("category_name", "").strip(),
            "category_color": category.get("category_color") or "#4f46e5",
            "created_at": category.get("created_at") or datetime.now().isoformat(),
        }
        self._upsert("Categories", "category_id", record)
        return {**record, "id": category_id}

    def list_settings(self):
        settings = dict(DEFAULT_SETTINGS)
        for record in self._records("Settings"):
            key = record.get("setting_key")
            if key:
                settings[key] = record.get("setting_value", "")
        return settings

    def save_settings(self, changes):
        settings = self.list_settings()
        settings.update({key: _as_text(value) for key, value in changes.items()})
        records = [
            {"setting_key": key, "setting_value": value}
            for key, value in settings.items()
        ]
        self._bulk_upsert("Settings", "setting_key", records)
        return settings

    def list_summaries(self):
        records = self._records("Daily_Summary")
        return [
            {
                **record,
                "summary_id": record.get("summary_id", ""),
                "summary_date": record.get("summary_date", ""),
                "total_tasks": int(record.get("total_tasks") or 0),
                "completed_tasks": int(record.get("completed_tasks") or 0),
                "pending_tasks": int(record.get("pending_tasks") or 0),
                "missed_tasks": int(record.get("missed_tasks") or 0),
                "productivity_percentage": float(
                    record.get("productivity_percentage") or 0
                ),
            }
            for record in records
            if record.get("summary_date")
        ]

    def save_summary(self, summary):
        summary = dict(summary)
        summary_id = _as_text(
            summary.get("summary_id") or summary.get("summary_date")
        )
        record = {
            "summary_id": summary_id,
            "summary_date": _as_text(summary.get("summary_date")),
            "total_tasks": summary.get("total_tasks", 0),
            "completed_tasks": summary.get("completed_tasks", 0),
            "pending_tasks": summary.get("pending_tasks", 0),
            "missed_tasks": summary.get("missed_tasks", 0),
            "productivity_percentage": summary.get("productivity_percentage", 0),
            "created_at": summary.get("created_at") or datetime.now().isoformat(),
            "updated_at": summary.get("updated_at") or datetime.now().isoformat(),
        }
        self._upsert("Daily_Summary", "summary_id", record)
        return record

    def save_summaries(self, summaries):
        records = []
        for summary in summaries:
            summary = dict(summary)
            records.append({
                "summary_id": _as_text(
                    summary.get("summary_id") or summary.get("summary_date")
                ),
                "summary_date": _as_text(summary.get("summary_date")),
                "total_tasks": summary.get("total_tasks", 0),
                "completed_tasks": summary.get("completed_tasks", 0),
                "pending_tasks": summary.get("pending_tasks", 0),
                "missed_tasks": summary.get("missed_tasks", 0),
                "productivity_percentage": summary.get("productivity_percentage", 0),
                "created_at": summary.get("created_at") or datetime.now().isoformat(),
                "updated_at": summary.get("updated_at") or datetime.now().isoformat(),
            })
        self._bulk_upsert("Daily_Summary", "summary_id", records)

    def import_legacy_data(self, categories, tasks, summaries, settings, sync_queue=()):
        self.ensure_structure()
        existing_categories = {
            row.get("category_id"): row for row in self._records("Categories")
        }
        existing_tasks = {row.get("task_id"): row for row in self._records("Tasks")}
        existing_summaries = {
            row.get("summary_id"): row for row in self._records("Daily_Summary")
        }
        existing_queue = {
            row.get("queue_id"): row for row in self._records("Legacy_Sync_Queue")
        }
        existing_settings = {
            row.get("setting_key"): row.get("setting_value", "")
            for row in self._records("Settings")
        }

        def append_or_verify(title, key, existing, records):
            missing = []
            for record in records:
                record_key = _as_text(record.get(key))
                prior = existing.get(record_key)
                if prior is None:
                    missing.append(record)
                    continue
                for field, value in record.items():
                    if field in prior and _as_text(prior.get(field)) != _as_text(value):
                        raise SheetsError(
                            f"Migration conflict for {title} record {record_key}; "
                            "no conflicting record was changed."
                        )
            self._append(title, missing)
            return len(missing)

        category_count = append_or_verify(
            "Categories", "category_id", existing_categories, categories
        )
        task_count = append_or_verify("Tasks", "task_id", existing_tasks, tasks)
        summary_count = append_or_verify(
            "Daily_Summary", "summary_id", existing_summaries, summaries
        )
        queue_count = append_or_verify(
            "Legacy_Sync_Queue", "queue_id", existing_queue, list(sync_queue)
        )
        setting_count = 0
        new_settings = []
        for key, value in settings.items():
            target_key = key
            if target_key in existing_settings and existing_settings[target_key] != _as_text(value):
                target_key = f"sqlite_legacy_{key}"
            if target_key not in existing_settings:
                new_settings.append(
                    {"setting_key": target_key, "setting_value": _as_text(value)}
                )
                existing_settings[target_key] = _as_text(value)
        if new_settings:
            self._append("Settings", new_settings)
            setting_count = len(new_settings)
        return {
            "categories_added": category_count,
            "tasks_added": task_count,
            "summaries_added": summary_count,
            "legacy_queue_rows_added": queue_count,
            "settings_added": setting_count,
        }

    def counts(self):
        return {
            "tasks": len(self.list_tasks()),
            "categories": len(self.list_categories()),
            "summaries": len(self.list_summaries()),
        }

    def ping(self):
        self._connect()
        return self.counts()

    def ensure_structure(self):
        for title in WORKSHEETS:
            self._worksheet(title)
