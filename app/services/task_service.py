from datetime import date, datetime
from zoneinfo import ZoneInfo

KARACHI = ZoneInfo("Asia/Karachi")


def now_karachi():
    return datetime.now(KARACHI).replace(tzinfo=None)


def parse_date(value):
    if isinstance(value, date):
        return value
    return date.fromisoformat(value) if value else now_karachi().date()


def parse_time(value):
    if not value:
        return None
    if hasattr(value, "strftime"):
        return value.strftime("%H:%M")
    return datetime.strptime(value, "%H:%M").strftime("%H:%M")


def _task_date(task):
    try:
        return date.fromisoformat(task.get("task_date", ""))
    except ValueError:
        return None


def update_missed_tasks(store, target_date=None):
    target_day = parse_date(target_date) if target_date else None
    today = now_karachi().date()
    now = now_karachi().strftime("%H:%M")
    tasks = store.list_tasks()
    changed = []
    for task in tasks:
        task_day = _task_date(task)
        if task.get("status") != "Pending" or not task_day:
            continue
        if target_day and task_day != target_day:
            continue
        ended = task.get("end_time") and task["end_time"] < now
        if task_day < today or (task_day == today and ended):
            task["status"] = "Missed"
            task["updated_at"] = now_karachi().isoformat()
            changed.append(task)
    if changed:
        store.save_tasks(changed)
    return [task for task in tasks if not target_day or _task_date(task) == target_day]


def calculate_summary(store, target_date):
    target_date = parse_date(target_date)
    return calculate_summaries(store, [target_date])[0]


def calculate_summaries(store, target_dates):
    dates = sorted({parse_date(day) for day in target_dates})
    if not dates:
        return []
    today = now_karachi().date()
    now = now_karachi().strftime("%H:%M")
    tasks = store.list_tasks()
    changed = []
    for task in tasks:
        task_day = _task_date(task)
        if not task_day or task.get("status") != "Pending" or task_day not in dates:
            continue
        ended = task.get("end_time") and task["end_time"] < now
        if task_day < today or (task_day == today and ended):
            task["status"] = "Missed"
            task["updated_at"] = now_karachi().isoformat()
            changed.append(task)
    if changed:
        store.save_tasks(changed)

    tasks_by_date = {day.isoformat(): [] for day in dates}
    for task in tasks:
        task_day = task.get("task_date")
        if task_day in tasks_by_date:
            tasks_by_date[task_day].append(task)
    old_summaries = {
        row.get("summary_date"): row for row in store.list_summaries()
        if row.get("summary_date")
    }
    now_text = now_karachi().isoformat()
    summaries = []
    changed_summaries = []
    for day in dates:
        date_text = day.isoformat()
        day_tasks = tasks_by_date[date_text]
        total = len(day_tasks)
        completed = sum(task.get("status") == "Completed" for task in day_tasks)
        missed = sum(task.get("status") == "Missed" for task in day_tasks)
        pending = sum(task.get("status") == "Pending" for task in day_tasks)
        old = old_summaries.get(date_text)
        summary = {
            "summary_id": date_text,
            "summary_date": date_text,
            "total_tasks": total,
            "completed_tasks": completed,
            "pending_tasks": pending,
            "missed_tasks": missed,
            "productivity_percentage": round(completed / total * 100, 1) if total else 0.0,
            "created_at": old.get("created_at", now_text) if old else now_text,
            "updated_at": now_text,
        }
        compared_fields = (
            "total_tasks", "completed_tasks", "pending_tasks",
            "missed_tasks", "productivity_percentage",
        )
        if old and all(
            old.get(field) == summary[field] for field in compared_fields
        ):
            summaries.append(old)
        else:
            summaries.append(summary)
            changed_summaries.append(summary)
    if changed_summaries:
        store.save_summaries(changed_summaries)
    return summaries


def find_overlaps(store, task_date, start_time, end_time, excluded_id=None):
    if not start_time or not end_time:
        return []
    target = parse_date(task_date).isoformat()
    overlaps = []
    for task in store.list_tasks():
        if task.get("task_date") != target or task.get("task_id") == str(excluded_id):
            continue
        existing_start = task.get("start_time")
        existing_end = task.get("end_time")
        if existing_start and existing_end and existing_start < end_time and existing_end > start_time:
            overlaps.append(task)
    return overlaps


def validate_priority(priority):
    if priority not in ("Low", "Medium", "High"):
        raise ValueError("Priority must be Low, Medium, or High.")
