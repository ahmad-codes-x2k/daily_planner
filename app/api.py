from datetime import date, timedelta
from uuid import uuid4

from flask import jsonify, request

from . import get_store
from .services.analytics_service import category_data, monthly_data, weekly_data
from .services.task_service import (
    calculate_summary,
    calculate_summaries,
    find_overlaps,
    now_karachi,
    parse_date,
    parse_time,
    validate_priority,
)


def _json_task(task, store, categories=None):
    task = dict(task)
    category_map = categories
    if category_map is None:
        category_map = {row["category_id"]: row for row in store.list_categories()}
    category = category_map.get(task.get("category_id"))
    task["id"] = task["task_id"]
    task["category"] = category["category_name"] if category else task.get("category") or "Uncategorized"
    task["category_color"] = category["category_color"] if category else task.get("category_color") or "#64748b"
    return task


def _request_error(message, status=400):
    return jsonify({"error": message}), status


def register_api(app):
    @app.get("/api/tasks")
    def get_tasks():
        store = get_store()
        tasks = store.list_tasks()
        target = request.args.get("date")
        if target:
            target = parse_date(target).isoformat()
            tasks = [task for task in tasks if task.get("task_date") == target]
        search = request.args.get("search", "").strip().casefold()
        category_id = request.args.get("category")
        priority = request.args.get("priority")
        status = request.args.get("status")
        if search:
            tasks = [
                task for task in tasks
                if search in task.get("task_name", "").casefold()
                or search in task.get("description", "").casefold()
            ]
        if category_id:
            tasks = [task for task in tasks if task.get("category_id") == category_id]
        if priority:
            tasks = [task for task in tasks if task.get("priority") == priority]
        if status:
            tasks = [task for task in tasks if task.get("status") == status]
        if request.args.get("sort") == "priority":
            priority_order = {"High": 0, "Medium": 1, "Low": 2}
            tasks.sort(key=lambda task: (priority_order.get(task.get("priority"), 3), task.get("start_time") or ""))
        else:
            tasks.sort(key=lambda task: (not bool(task.get("start_time")), task.get("start_time") or "", task.get("task_date", "")))
        category_map = {row["category_id"]: row for row in store.list_categories()}
        return jsonify([_json_task(task, store, category_map) for task in tasks])

    @app.post("/api/tasks")
    def create_task():
        store = get_store()
        data = request.get_json(silent=True) or {}
        name = (data.get("task_name") or data.get("title") or "").strip()
        if not name:
            return _request_error("Task name is required.")
        target = parse_date(data.get("task_date"))
        start = parse_time(data.get("start_time"))
        end = parse_time(data.get("end_time"))
        if start and end and end <= start:
            return _request_error("End time must be later than start time.")
        priority = data.get("priority", "Medium")
        validate_priority(priority)
        recurrence = data.get("recurrence", "None")
        if recurrence not in ("None", "Daily", "Weekly"):
            recurrence = "None"
        category_id = str(data.get("category_id") or "")
        category = store.get_category(category_id) if category_id else None
        if category_id and not category:
            return _request_error("The selected category does not exist.")
        first_id = str(data.get("task_id") or uuid4())
        existing = store.get_task(first_id)
        if existing:
            return jsonify({"created": [first_id], "count": 1, "existing": True}), 200

        occurrences = [target]
        if recurrence == "Daily":
            occurrences = [target + timedelta(days=offset) for offset in range(30)]
        elif recurrence == "Weekly":
            occurrences = [target + timedelta(days=7 * offset) for offset in range(12)]
        created = []
        new_tasks = []
        for index, occurrence in enumerate(occurrences):
            if find_overlaps(store, occurrence, start, end):
                if index == 0:
                    return _request_error("The selected time overlaps another task.", 409)
                continue
            now = now_karachi().isoformat()
            task_id = first_id if index == 0 else str(uuid4())
            task = {
                "task_id": task_id,
                "task_name": name,
                "title": name,
                "description": (data.get("description") or "").strip(),
                "task_date": occurrence.isoformat(),
                "start_time": start or "",
                "end_time": end or "",
                "category_id": category_id,
                "category": category["category_name"] if category else "Uncategorized",
                "category_color": category["category_color"] if category else "#64748b",
                "priority": priority,
                "status": "Pending",
                "recurrence": recurrence,
                "completed_at": "",
                "created_at": now,
                "updated_at": now,
            }
            new_tasks.append(task)
            created.append(task_id)
        store.save_tasks(new_tasks)
        calculate_summaries(store, occurrences)
        return jsonify({"created": created, "count": len(created)}), 201

    @app.put("/api/tasks/<task_id>")
    def update_task(task_id):
        store = get_store()
        task = store.get_task(task_id)
        if not task:
            return _request_error("Task not found.", 404)
        data = request.get_json(silent=True) or {}
        name = (data.get("task_name", data.get("title", task["task_name"])) or "").strip()
        if not name:
            return _request_error("Task name is required.")
        old_date = parse_date(task["task_date"])
        target = parse_date(data.get("task_date", task["task_date"]))
        start = parse_time(data.get("start_time", task.get("start_time")))
        end = parse_time(data.get("end_time", task.get("end_time")))
        if start and end and end <= start:
            return _request_error("End time must be later than start time.")
        overlaps = find_overlaps(store, target, start, end, excluded_id=task_id)
        if overlaps:
            return _request_error("The selected time overlaps another task.", 409)
        priority = data.get("priority", task["priority"])
        validate_priority(priority)
        category_id = str(data.get("category_id", task.get("category_id")) or "")
        category = store.get_category(category_id) if category_id else None
        if category_id and not category:
            return _request_error("The selected category does not exist.")
        task.update({
            "task_name": name,
            "title": name,
            "description": (data.get("description", task.get("description")) or "").strip(),
            "task_date": target.isoformat(),
            "start_time": start or "",
            "end_time": end or "",
            "category_id": category_id,
            "category": category["category_name"] if category else "Uncategorized",
            "category_color": category["category_color"] if category else "#64748b",
            "priority": priority,
            "recurrence": data.get("recurrence", task.get("recurrence", "None")),
            "updated_at": now_karachi().isoformat(),
        })
        store.save_task(task)
        calculate_summary(store, old_date)
        calculate_summary(store, target)
        return jsonify(_json_task(task, store))

    @app.delete("/api/tasks/<task_id>")
    def delete_task(task_id):
        store = get_store()
        task = store.get_task(task_id)
        if not task:
            return jsonify({"deleted": task_id, "already_deleted": True})
        target = parse_date(task["task_date"])
        store.delete_task(task_id)
        calculate_summary(store, target)
        return jsonify({"deleted": task_id})

    @app.patch("/api/tasks/<task_id>/complete")
    def complete_task(task_id):
        store = get_store()
        task = store.get_task(task_id)
        if not task:
            return _request_error("Task not found.", 404)
        data = request.get_json(silent=True) or {}
        completed = data.get("completed")
        if completed is None:
            completed = task.get("status") != "Completed"
        task["status"] = "Completed" if completed else "Pending"
        task["completed_at"] = now_karachi().isoformat() if completed else ""
        task["updated_at"] = now_karachi().isoformat()
        store.save_task(task)
        summary = calculate_summary(store, parse_date(task["task_date"]))
        return jsonify({
            "task": _json_task(task, store),
            "summary": {
                key: summary[key]
                for key in (
                    "total_tasks", "completed_tasks", "pending_tasks",
                    "missed_tasks", "productivity_percentage",
                )
            },
        })

    @app.get("/api/dashboard/stats")
    def dashboard_stats():
        store = get_store()
        target = parse_date(request.args.get("date"))
        summary = calculate_summary(store, target)
        return jsonify({
            "date": target.isoformat(),
            "day": target.strftime("%A"),
            **{
                key: summary[key]
                for key in (
                    "total_tasks", "completed_tasks", "pending_tasks",
                    "missed_tasks", "productivity_percentage",
                )
            },
        })

    @app.get("/api/analytics/daily")
    def analytics_daily():
        summary = calculate_summary(get_store(), parse_date(request.args.get("date")))
        return jsonify({
            "labels": ["Completed", "Pending", "Missed"],
            "values": [
                summary["completed_tasks"],
                summary["pending_tasks"],
                summary["missed_tasks"],
            ],
            "productivity": summary["productivity_percentage"],
        })

    @app.get("/api/analytics/weekly")
    def analytics_weekly():
        store = get_store()
        end = parse_date(request.args.get("date")) if request.args.get("date") else now_karachi().date()
        return jsonify(weekly_data(store, end))

    @app.get("/api/analytics/monthly")
    def analytics_monthly():
        store = get_store()
        month_value = request.args.get("month")
        if month_value:
            year, month = (int(part) for part in month_value.split("-"))
            date(year, month, 1)
        else:
            today = now_karachi().date()
            year, month = today.year, today.month
        return jsonify(monthly_data(store, year, month))

    @app.get("/api/analytics/categories")
    def analytics_categories():
        return jsonify(category_data(get_store()))

    @app.get("/api/history")
    def history():
        store = get_store()
        preset = request.args.get("range", "today")
        today = now_karachi().date()
        if preset == "yesterday":
            start = end = today - timedelta(days=1)
        elif preset == "7days":
            start, end = today - timedelta(days=6), today
        elif preset == "30days":
            start, end = today - timedelta(days=29), today
        else:
            start = parse_date(request.args.get("start", today.isoformat()))
            end = parse_date(request.args.get("end", today.isoformat()))
        if start > end:
            return _request_error("Start date must be on or before end date.")
        rows = []
        day = start
        while day <= end:
            summary = None
            rows.append({
                "summary_date": day.isoformat(),
                "date": day.isoformat(),
                "total_tasks": 0,
                "completed_tasks": 0,
                "pending_tasks": 0,
                "missed_tasks": 0,
                "productivity_percentage": 0,
            })
            day += timedelta(days=1)
        summary_rows = calculate_summaries(
            store, [parse_date(row["date"]) for row in rows]
        )
        for row, summary in zip(rows, summary_rows):
            row.update({
                key: summary[key]
                for key in (
                    "total_tasks", "completed_tasks", "pending_tasks",
                    "missed_tasks", "productivity_percentage",
                )
            })
        categories = {row["category_id"]: row for row in store.list_categories()}
        tasks = [
            _json_task(task, store, categories)
            for task in store.list_tasks()
            if start.isoformat() <= task.get("task_date", "") <= end.isoformat()
        ]
        tasks.sort(key=lambda task: (task["task_date"], task.get("start_time") or ""))
        return jsonify({
            "range": {"start": start.isoformat(), "end": end.isoformat()},
            "days": rows,
            "tasks": tasks,
        })

    @app.get("/api/categories")
    def get_categories():
        return jsonify(get_store().list_categories())

    @app.post("/api/categories")
    def create_category():
        store = get_store()
        data = request.get_json(silent=True) or {}
        name = (data.get("category_name") or "").strip()
        color = data.get("category_color") or "#4f46e5"
        if not name:
            return _request_error("Category name is required.")
        if any(category["category_name"].casefold() == name.casefold() for category in store.list_categories()):
            return _request_error("Category already exists.", 409)
        category = store.save_category({
            "category_id": str(uuid4()),
            "category_name": name,
            "category_color": color,
            "created_at": now_karachi().isoformat(),
        })
        return jsonify(category), 201

    @app.get("/api/settings")
    def get_settings():
        settings = get_store().list_settings()
        return jsonify({
            "theme": settings.get("theme", "light"),
            "notification_enabled": settings.get("notification_enabled", "true").lower() == "true",
            "reminder_minutes": int(settings.get("reminder_minutes", "15")),
        })

    @app.post("/api/settings")
    def update_settings():
        data = request.get_json(silent=True) or {}
        changes = {}
        if "theme" in data:
            changes["theme"] = "dark" if data["theme"] == "dark" else "light"
        if "notification_enabled" in data:
            changes["notification_enabled"] = bool(data["notification_enabled"])
        if "reminder_minutes" in data:
            changes["reminder_minutes"] = max(1, int(data["reminder_minutes"]))
        settings = get_store().save_settings(changes)
        return jsonify({
            "theme": settings.get("theme", "light"),
            "notification_enabled": settings.get("notification_enabled", "true").lower() == "true",
            "reminder_minutes": int(settings.get("reminder_minutes", "15")),
        })

    @app.get("/api/database/status")
    def database_status():
        counts = get_store().ping()
        return jsonify({
            "database": "Google Sheets",
            "status": "Connected",
            "task_count": counts["tasks"],
            "category_count": counts["categories"],
            "summary_count": counts["summaries"],
        })
