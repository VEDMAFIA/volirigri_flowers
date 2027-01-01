from flask import Flask, jsonify, render_template, request
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.middleware.proxy_fix import ProxyFix

from .auth import LoginRateLimiter
from .db import close_db, content_version, get_db, init_db, public_settings
from .seed import seed_demo_varieties


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__)
    from .config import build_config
    app.config.update(build_config())
    if test_config:
        app.config.update(test_config)

    app.config["UPLOAD_DIR"].mkdir(parents=True, exist_ok=True)
    if app.config.get("TRUST_PROXY"):
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    init_db(app)
    seed_demo_varieties(app)

    app.extensions["login_limiter"] = LoginRateLimiter()
    app.teardown_appcontext(close_db)

    from .routes_admin import bp as admin_bp
    from .routes_public import bp as public_bp
    app.register_blueprint(public_bp)
    app.register_blueprint(admin_bp)

    import re
    app.template_filter("paragraphs")(lambda text: [p.strip() for p in re.split(r"\n\s*\n", text or "") if p.strip()])

    @app.context_processor
    def inject_site_context():
        settings = public_settings(get_db())
        return {"site_settings": settings, "site_name": settings["site_name"], "initial_version": content_version(get_db())}

    @app.after_request
    def add_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=()"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data: blob:; style-src 'self'; script-src 'self'; "
            "connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'self'; "
            "frame-ancestors 'none'; form-action 'self'"
        )
        if request.path.startswith("/api/") or response.mimetype == "text/html":
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(RequestEntityTooLarge)
    def too_large(_error):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Слишком большой общий размер загрузки (максимум 80 МБ за один раз)"}), 413
        return render_template("404.html", message="Файл слишком большой"), 413

    @app.errorhandler(404)
    def not_found(_error):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Страница или ресурс не найдены"}), 404
        return render_template("404.html", message="Такой страницы нет или сорт был удалён"), 404

    return app
