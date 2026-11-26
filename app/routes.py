from flask import render_template


def register_routes(app):
    @app.get("/manifest.json")
    def manifest():
        return app.response_class(
            """{
  "name": "Ahmad Khan",
  "short_name": "Ahmad Khan",
  "description": "Daily routine and productivity management",
  "start_url": "/",
  "scope": "/",
  "display": "standalone",
  "orientation": "portrait-primary",
  "background_color": "#f5f7fb",
  "theme_color": "#5b5bd6",
  "icons": [
    {"src": "/static/icons/ahmad-khan-icon.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"}
  ]
}""",
            mimetype="application/manifest+json",
        )

    @app.get("/offline")
    def offline():
        return render_template("offline.html")

    @app.context_processor
    def utility_processor():
        return {
            "settings": {
                "theme": "light",
                "notification_enabled": True,
                "reminder_minutes": 15,
            }
        }

    @app.get("/")
    def dashboard():
        return render_template("dashboard.html")

    @app.get("/tasks")
    def tasks_page():
        return render_template("tasks.html")

    @app.get("/schedule")
    def schedule_page():
        return render_template("schedule.html")

    @app.get("/analytics")
    def analytics_page():
        return render_template("analytics.html")

    @app.get("/history")
    def history_page():
        return render_template("history.html")

    @app.get("/settings")
    def settings_page():
        return render_template("settings.html")

