# MediStock Security Controls

MediStock implements defense-in-depth protections suitable for public healthcare decision-support deployments:

1. **CSRF Protection (`security.py`)**: Every state-changing request (`POST`, `PUT`, `PATCH`, `DELETE`) validates a per-session random CSRF token (`secrets.token_urlsafe(32)`) using constant-time `hmac.compare_digest`.
2. **Parameterized SQL Only (`db.py`, `routes.py`)**: Every SQLite query uses `?` placeholders. No string interpolation (`f-strings`, `%`, `.format`) is used in SQL queries. Dynamic sort keys are whitelisted in `validators.py`.
3. **Strict Input Validation (`validators.py`)**: Validates medicine and facility names (1-100 characters, safe character whitelist rejecting script tags and SQL-injection tokens), finite numeric ranges (`0` to `100,000`), ISO dates (`YYYY-MM-DD`), valid facility IDs, and lead times (`0` to `365`). Invalid requests return HTTP 400.
4. **Content Security Policy & HTTP Headers (`security.py`)**: Sets `Content-Security-Policy` (`default-src 'self'`, no inline scripts or styles), `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Permissions-Policy`, and `Cache-Control: no-store` on dynamic responses.
5. **Cookie & Payload Hardening (`app.py`, `security.py`)**: `SECRET_KEY` is loaded from environment (`SECRET_KEY`) with a random fallback; `debug=False`; `MAX_CONTENT_LENGTH` is capped at 1 MB; session cookies enforce `HttpOnly`, `SameSite=Lax`, and `Secure` in production.
6. **Rate Limiting & Safe Error Handling (`security.py`)**: In-memory sliding-window rate limiting protects `POST` routes (`429`), and custom `400`, `403`, `404`, `405`, `429`, and `500` handlers never expose stack traces or secrets.
7. **Atomic Stock Transfers (`routes.py`)**: Transfer approvals execute inside a `BEGIN IMMEDIATE` SQLite transaction with surplus verification and double-approval prevention.
