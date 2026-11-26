from calendar import monthrange
from datetime import date, timedelta

from .task_service import calculate_summaries, now_karachi


def weekly_data(store, end_date=None):
    end = end_date or now_karachi().date()
    start = end - timedelta(days=6)
    days = [start + timedelta(days=offset) for offset in range(7)]
    calculate_summaries(store, days)
    summaries = {
        row["summary_date"]: row for row in store.list_summaries()
        if row.get("summary_date")
    }
    labels, values = [], []
    for offset in range(7):
        day = start + timedelta(days=offset)
        summary = summaries.get(day.isoformat())
        labels.append(day.isoformat())
        values.append(float(summary["productivity_percentage"]) if summary else 0)
    return {"labels": labels, "values": values}


def monthly_data(store, year, month):
    start = date(year, month, 1)
    days_in_month = monthrange(year, month)[1]
    days = [start + timedelta(days=offset) for offset in range(days_in_month)]
    calculate_summaries(store, days)
    summaries = {
        row["summary_date"]: row for row in store.list_summaries()
        if row.get("summary_date")
    }
    labels, values = [], []
    for offset in range(days_in_month):
        day = start + timedelta(days=offset)
        summary = summaries.get(day.isoformat())
        labels.append(day.isoformat())
        values.append(float(summary["productivity_percentage"]) if summary else 0)
    return {"labels": labels, "values": values}


def category_data(store):
    categories = store.list_categories()
    tasks = store.list_tasks()
    counts = {}
    for task in tasks:
        category_id = task.get("category_id", "")
        counts[category_id] = counts.get(category_id, 0) + 1
    return {
        "labels": [category["category_name"] for category in categories],
        "values": [counts.get(category["category_id"], 0) for category in categories],
    }
