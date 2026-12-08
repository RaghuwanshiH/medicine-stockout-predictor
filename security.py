"""Security controls: CSRF protection, security headers, rate limiting, and error handlers."""

from __future__ import annotations

import hmac
import logging
import os
import secrets
import time
from collections import defaultdict, deque
from typing import Any

from flask import Flask, Response, jsonify, render_template, request, session

import config

logger = logging.getLogger("medistock.security")

# In-memory sliding window store for POST rate limiting: {client_ip: deque[timestamps]}
_POST_TIMESTAMPS: dict[str, deque[float]] = defaultdict(deque)


def reset_rate_limiter() -> None:
    """Clear in-memory rate limit buckets (primarily used in tests)."""
    _POST_TIMESTAMPS.clear()


def get_csrf_token() -> str:
    """Return the session's CSRF token, creating one if absent."""
    token = session.get("_csrf_token")
    if not isinstance(token, str) or not token:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token


def _extract_submitted_csrf() -> str:
    """Read CSRF token from form body, JSON body, or X-CSRF-Token header."""
    header_token = request.headers.get("X-CSRF-Token", "")
    if header_token:
        return header_token.strip()
    form_token = request.form.get("csrf_token", "")
    if form_token:
        return form_token.strip()
    if request.is_json:
        payload = request.get_json(silent=True) or {}
        if isinstance(payload, dict):
            return str(payload.get("csrf_token", "")).strip()
    return ""


def validate_csrf_token() -> bool:
    """Verify submitted CSRF token against session token in constant time."""
    expected = session.get("_csrf_token")
    submitted = _extract_submitted_csrf()
    if not isinstance(expected, str) or not expected or not submitted:
        return False
    return hmac.compare_digest(expected, submitted)


def _is_rate_limited(client_ip: str, max_posts: int, window_seconds: int) -> bool:
    """Return True if client_ip has exceeded max_posts within window_seconds."""
    now = time.monotonic()
    bucket = _POST_TIMESTAMPS[client_ip]
    cutoff = now - window_seconds
    while bucket and bucket[0] < cutoff:
        bucket.popleft()
    if len(bucket) >= max_posts:
        return True
    bucket.append(now)
    return False


def _wants_json_error() -> bool:
    """Return True if the request targets an API endpoint or prefers JSON."""
    if request.path.startswith("/api/"):
        return True
    accept = request.headers.get("Accept", "")
    return "application/json" in accept and "text/html" not in accept


def _render_error(status_code: int, title: str, message: str) -> tuple[Response | str, int]:
    """Render a safe error response without exposing internal stack traces."""
    if _wants_json_error():
        return jsonify({"error": message, "status": status_code}), status_code
    template = "404.html" if status_code == 404 else "500.html"
    return (
        render_template(
            template,
            error_code=status_code,
            error_title=title,
            error_message=message,
        ),
        status_code,
    )


def configure_security(app: Flask) -> None:
    """Attach CSRF checks, rate limiting, security headers, and error handlers."""
    is_production = bool(os.environ.get("RENDER") or os.environ.get("FORCE_HTTPS"))
    app.config.setdefault("MAX_CONTENT_LENGTH", config.MAX_CONTENT_LENGTH)
    app.config.setdefault("SESSION_COOKIE_HTTPONLY", True)
    app.config.setdefault("SESSION_COOKIE_SAMESITE", "Lax")
    app.config.setdefault("SESSION_COOKIE_SECURE", is_production)
    app.config.setdefault("RATE_LIMIT_MAX_POSTS", config.RATE_LIMIT_MAX_POSTS)
    app.config.setdefault("RATE_LIMIT_WINDOW_SECONDS", config.RATE_LIMIT_WINDOW_SECONDS)

    @app.context_processor
    def inject_csrf_token() -> dict[str, Any]:
        return {"csrf_token": get_csrf_token}

    @app.before_request
    def enforce_post_protections() -> Any:
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            client_ip = (request.remote_addr or "unknown").split(",")[0].strip()
            max_posts = int(app.config.get("RATE_LIMIT_MAX_POSTS", config.RATE_LIMIT_MAX_POSTS))
            window = int(
                app.config.get("RATE_LIMIT_WINDOW_SECONDS", config.RATE_LIMIT_WINDOW_SECONDS)
            )
            if max_posts > 0 and _is_rate_limited(client_ip, max_posts, window):
                logger.warning("Rate limit exceeded on %s", request.path)
                return _render_error(
                    429,
                    "Too Many Requests",
                    "Too many submissions in a short time. Please wait a moment and try again.",
                )

            if not validate_csrf_token():
                logger.warning("CSRF validation failed on %s", request.path)
                return _render_error(
                    403,
                    "Invalid Security Token",
                    "Your session security token is missing or expired. Please reload the page and try again.",
                )
        return None

    @app.after_request
    def add_security_headers(response: Response) -> Response:
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self'; "
            "style-src 'self'; "
            "img-src 'self' data:; "
            "font-src 'self'; "
            "object-src 'none'; "
            "base-uri 'self'; "
            "frame-ancestors 'none'; "
            "form-action 'self'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"

        if request.path.startswith("/static/"):
            response.headers["Cache-Control"] = "public, max-age=86400"
        else:
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            response.headers["Pragma"] = "no-cache"
        return response

    @app.errorhandler(400)
    def handle_400(_err: Exception) -> tuple[Response | str, int]:
        return _render_error(400, "Bad Request", "The submitted request could not be processed.")

    @app.errorhandler(403)
    def handle_403(_err: Exception) -> tuple[Response | str, int]:
        return _render_error(403, "Forbidden", "You do not have permission to perform that action.")

    @app.errorhandler(404)
    def handle_404(_err: Exception) -> tuple[Response | str, int]:
        return _render_error(404, "Page Not Found", "The requested MediStock page was not found.")

    @app.errorhandler(405)
    def handle_405(_err: Exception) -> tuple[Response | str, int]:
        return _render_error(405, "Method Not Allowed", "This action is not supported via that HTTP method.")

    @app.errorhandler(429)
    def handle_429(_err: Exception) -> tuple[Response | str, int]:
        return _render_error(429, "Too Many Requests", "Please slow down and try again shortly.")

    @app.errorhandler(500)
    def handle_500(err: Exception) -> tuple[Response | str, int]:
        logger.error("Unhandled application error: %s", type(err).__name__)
        return _render_error(
            500,
            "Unexpected Server Error",
            "An internal error occurred while processing your request. Please try again.",
        )
