from flask import Flask, current_app, jsonify
from .services.sheets_service import SheetsError, SheetsUnavailable


def create_app(config_object="config.Config"):
    app = Flask(__name__)
    app.config.from_object(config_object)
    secret_key = app.config.get("SECRET_KEY")
    if not secret_key or str(secret_key).strip() in {
        "",
        "change-this-in-production",
    }:
        raise RuntimeError("Set a non-default SECRET_KEY before starting the application.")

    from .routes import register_routes
    from .api import register_api

    register_routes(app)
    register_api(app)

    @app.errorhandler(SheetsUnavailable)
    def handle_sheets_unavailable(error):
        return jsonify({"error": str(error)}), 503

    @app.errorhandler(SheetsError)
    def handle_sheets_error(error):
        return jsonify({"error": str(error)}), 409

    @app.errorhandler(ValueError)
    def handle_invalid_value(error):
        return jsonify({"error": str(error) or "Invalid request value."}), 400

    @app.context_processor
    def template_settings():
        return {
            "settings": {
                "theme": "light",
                "notification_enabled": True,
                "reminder_minutes": 15,
            }
        }
    return app


def get_store():
    store = current_app.extensions.get("planner_store")
    if store is not None:
        return store
    factory = current_app.config.get("SHEETS_STORE_FACTORY")
    if factory:
        store = factory()
    else:
        from .services.sheets_service import GoogleSheetsStore

        store = GoogleSheetsStore(
            sheet_id=current_app.config.get("GOOGLE_SHEET_ID"),
            service_account_json=current_app.config.get(
                "GOOGLE_SERVICE_ACCOUNT_JSON"
            ),
        )
    current_app.extensions["planner_store"] = store
    return store
