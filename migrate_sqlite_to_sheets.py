import argparse
import sqlite3
import sys
from pathlib import Path

from config import BASE_DIR
from app.services.sheets_service import GoogleSheetsStore, SheetsError


DEFAULT_DATABASE = BASE_DIR / "instance" / "daily_planner.db"
DEFAULT_BACKUP = BASE_DIR / "instance" / "daily_planner_pre_sheets_backup_20261125.db"


def create_backup(database_path, backup_path):
    if not database_path.is_file():
        raise FileNotFoundError(f"SQLite database not found: {database_path}")
    backup_path.parent.mkdir(parents=True, exist_ok=True)
    if backup_path.exists():
        return "existing"
    source = sqlite3.connect(str(database_path))
    destination = sqlite3.connect(str(backup_path))
    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()
    return "created"


def read_sqlite_data(database_path):
    connection = sqlite3.connect(str(database_path))
    connection.row_factory = sqlite3.Row
    try:
        categories = [
            dict(row)
            for row in connection.execute(
                "SELECT id, category_name, category_color, created_at FROM categories"
            )
        ]
        category_by_id = {row["id"]: row for row in categories}
        tasks = []
        for row in connection.execute("SELECT * FROM tasks ORDER BY id"):
            source = dict(row)
            category = category_by_id.get(source.get("category_id"))
            start = source.get("start_time") or ""
            end = source.get("end_time") or ""
            tasks.append({
                "task_id": f"sqlite-task-{source['id']}",
                "title": source["task_name"],
                "task_name": source["task_name"],
                "description": source.get("description") or "",
                "task_date": source["task_date"],
                "start_time": start[:5],
                "end_time": end[:5],
                "category_id": (
                    f"sqlite-category-{source['category_id']}"
                    if source.get("category_id") is not None else ""
                ),
                "category": category["category_name"] if category else "Uncategorized",
                "category_color": category["category_color"] if category else "#64748b",
                "priority": source.get("priority") or "Medium",
                "status": source.get("status") or "Pending",
                "recurrence": source.get("recurrence") or "None",
                "completed_at": source.get("completed_at") or "",
                "created_at": source.get("created_at") or "",
                "updated_at": source.get("updated_at") or "",
            })
        categories = [
            {
                "category_id": f"sqlite-category-{row['id']}",
                "category_name": row["category_name"],
                "category_color": row["category_color"],
                "created_at": row["created_at"],
            }
            for row in categories
        ]
        summaries = []
        for row in connection.execute("SELECT * FROM daily_summary ORDER BY id"):
            source = dict(row)
            summaries.append({
                "summary_id": f"sqlite-summary-{source['id']}",
                "summary_date": source["summary_date"],
                "total_tasks": source["total_tasks"],
                "completed_tasks": source["completed_tasks"],
                "pending_tasks": source["pending_tasks"],
                "missed_tasks": source["missed_tasks"],
                "productivity_percentage": source["productivity_percentage"],
                "created_at": source["created_at"],
                "updated_at": source["updated_at"],
            })
        settings_rows = connection.execute("SELECT * FROM user_settings ORDER BY id").fetchall()
        settings = {}
        if settings_rows:
            row = dict(settings_rows[0])
            settings = {
                "timezone": row["timezone"],
                "theme": row["theme"],
                "notification_enabled": "true" if row["notification_enabled"] else "false",
                "reminder_minutes": str(row["reminder_minutes"]),
            }
        queue = []
        for row in connection.execute("SELECT * FROM sync_queue ORDER BY id"):
            source = dict(row)
            queue.append({
                "queue_id": f"sqlite-sync-{source['id']}",
                "record_type": source["record_type"],
                "record_id": source["record_id"],
                "operation": source["operation"],
                "sync_status": source["sync_status"],
                "retry_count": source["retry_count"],
                "last_error": source["last_error"] or "",
                "created_at": source["created_at"],
            })
        source_counts = {
            "categories": len(categories),
            "tasks": len(tasks),
            "summaries": len(summaries),
            "settings": len(settings),
            "legacy_queue_rows": len(queue),
        }
        return categories, tasks, summaries, settings, queue, source_counts
    finally:
        connection.close()


def verify_import(
    store, categories, tasks, summaries, settings, queue,
    source_counts, category_id_map,
):
    store.ensure_structure()
    remote_tasks = {row["task_id"]: row for row in store.list_tasks()}
    remote_categories = {
        row["category_id"]: row for row in store.list_categories()
    }
    remote_summaries = {
        row["summary_id"]: row for row in store.list_summaries()
    }
    remote_queue = {
        row.get("queue_id"): row
        for row in store._records("Legacy_Sync_Queue")
        if row.get("queue_id")
    }
    missing = {
        "tasks": [row["task_id"] for row in tasks if row["task_id"] not in remote_tasks],
        "categories": [
            category_id_map[row["category_id"]]
            for row in categories
            if category_id_map[row["category_id"]] not in remote_categories
        ],
        "summaries": [
            row["summary_id"] for row in summaries
            if row["summary_id"] not in remote_summaries
        ],
        "legacy_queue": [
            row["queue_id"] for row in queue
            if row["queue_id"] not in remote_queue
        ],
    }
    if any(missing.values()):
        raise SheetsError(f"Migration verification found missing records: {missing}")
    for source in tasks:
        remote = remote_tasks[source["task_id"]]
        for field in (
            "title", "description", "task_date", "start_time", "end_time",
            "category_id", "category", "category_color", "priority", "status",
            "recurrence", "completed_at", "created_at", "updated_at",
        ):
            if remote.get(field) != str(source.get(field) or ""):
                raise SheetsError(
                    f"Migration verification failed for task {source['task_id']} field {field}."
                )
    for source in categories:
        remote = remote_categories[category_id_map[source["category_id"]]]
        if (
            remote.get("category_name") != source["category_name"]
            or remote.get("category_color") != source["category_color"]
        ):
            raise SheetsError(
                f"Migration verification failed for category {source['category_name']}."
            )
    imported_settings = store.list_settings()
    for key, value in settings.items():
        if imported_settings.get(key) != str(value):
            legacy_value = imported_settings.get(f"sqlite_legacy_{key}")
            if legacy_value != str(value):
                raise SheetsError(f"Migration verification failed for setting {key}.")
    for source in summaries:
        remote = remote_summaries[source["summary_id"]]
        for field in (
            "summary_date", "total_tasks", "completed_tasks", "pending_tasks",
            "missed_tasks", "productivity_percentage",
        ):
            if str(remote.get(field)) != str(source.get(field)):
                raise SheetsError(
                    f"Migration verification failed for summary {source['summary_id']} field {field}."
                )
    return {
        "tasks_verified": len(tasks),
        "categories_verified": len(categories),
        "summaries_verified": len(summaries),
        **{
            f"source_{key}": value
            for key, value in source_counts.items()
        },
    }


def align_categories(store, categories, tasks):
    existing = store.list_categories()
    existing_by_name = {
        row["category_name"].casefold(): row for row in existing
    }
    category_id_map = {}
    categories_to_import = []
    for category in categories:
        match = existing_by_name.get(category["category_name"].casefold())
        if match:
            category_id_map[category["category_id"]] = match["category_id"]
        else:
            category_id_map[category["category_id"]] = category["category_id"]
            categories_to_import.append(category)
    for task in tasks:
        old_category_id = task.get("category_id")
        if old_category_id:
            task["category_id"] = category_id_map[old_category_id]
    return categories_to_import, category_id_map


def main():
    parser = argparse.ArgumentParser(
        description="Back up and idempotently migrate the existing planner SQLite data to Google Sheets."
    )
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE)
    parser.add_argument("--backup", type=Path, default=DEFAULT_BACKUP)
    args = parser.parse_args()

    backup_state = create_backup(args.database, args.backup)
    categories, tasks, summaries, settings, queue, source_counts = read_sqlite_data(args.database)
    store = GoogleSheetsStore()
    categories_to_import, category_id_map = align_categories(store, categories, tasks)
    imported = store.import_legacy_data(
        categories_to_import, tasks, summaries, settings, sync_queue=queue
    )
    verification = verify_import(
        store, categories, tasks, summaries, settings, queue,
        source_counts, category_id_map
    )
    verification["categories_mapped"] = len(category_id_map)
    print(f"SQLite backup {backup_state}: {args.backup}")
    print(f"Imported or already present: {imported}")
    print(f"Verified: {verification}")
    print("Original SQLite database and backup were not deleted.")


if __name__ == "__main__":
    try:
        main()
    except (SheetsError, OSError, sqlite3.Error) as error:
        print(f"Migration stopped safely: {error}", file=sys.stderr)
        raise SystemExit(1)
