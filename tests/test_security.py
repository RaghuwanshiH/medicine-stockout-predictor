"""Static security verification tests for source code and app configuration."""

from __future__ import annotations

import os
import re
import tempfile
import unittest

import config
from app import create_app


class TestSecurity(unittest.TestCase):
    """Ensure no f-string SQL, no debug=True, no external CDNs, and no inline script/style."""

    def test_debug_is_off_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            app = create_app(
                {
                    "DATABASE": os.path.join(tmp_dir, "sec.db"),
                    "SEED_DEFAULT_DATA": False,
                }
            )
            self.assertFalse(app.debug)

    def test_no_fstring_sql_or_unsafe_formatting_in_python_sources(self) -> None:
        base = config.BASE_DIR
        py_files = []
        for root, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if d not in {".venv", "__pycache__", ".git", "tests"}]
            for fname in files:
                if fname.endswith(".py"):
                    py_files.append(os.path.join(root, fname))

        unsafe_sql = re.compile(r'execute\s*\(\s*f["\']', re.IGNORECASE)
        for path in py_files:
            with open(path, "r", encoding="utf-8") as fh:
                content = fh.read()
            self.assertIsNone(
                unsafe_sql.search(content),
                f"Unsafe f-string SQL detected in {path}",
            )
            self.assertNotIn("debug=True", content, f"debug=True found in {path}")

    def test_templates_have_no_inline_scripts_styles_cdn_or_safe_filter(self) -> None:
        templates_dir = os.path.join(config.BASE_DIR, "templates")
        for fname in os.listdir(templates_dir):
            if not fname.endswith(".html"):
                continue
            path = os.path.join(templates_dir, fname)
            with open(path, "r", encoding="utf-8") as fh:
                html = fh.read()
            self.assertNotRegex(html, r"<script(?![^>]*\bsrc=)", f"Inline <script> in {fname}")
            self.assertNotIn("<style", html.lower(), f"Inline <style> in {fname}")
            self.assertNotIn("|safe", html, f"|safe filter found in {fname}")
            self.assertNotIn("http://", html, f"External HTTP URL in {fname}")
            self.assertNotIn("https://", html, f"External HTTPS URL in {fname}")


if __name__ == "__main__":
    unittest.main()
