#!/usr/bin/env python3
# Copyright Greybard Diagnostic and Design. AGPL-3.0 with an attribution term: see NOTICE.
"""Focused regression tests for security utility helpers (app/security/utils.py)."""

import unittest

from flask import Flask
# app/security/utils.py is the live copy; the root security_utils.py was a dead
# duplicate (imported only by the legacy app.py) and now lives in docs/history/.
from app.security.utils import get_client_ip, is_safe_redirect_url, safe_path_join

app = Flask(__name__)


class SecurityUtilsTestCase(unittest.TestCase):
    """Validate safety checks used across authentication and file handling."""

    def test_safe_path_join_rejects_prefix_traversal(self):
        """Ensure prefix-matching bypasses are blocked."""
        with app.test_request_context("/"):
            result = safe_path_join("/tmp/app", "../app_evil/secret.txt")
            self.assertIsNone(result)

    def test_safe_path_join_accepts_child_path(self):
        """Ensure valid child paths still work."""
        with app.test_request_context("/"):
            result = safe_path_join("/tmp/app", "images/photo.jpg")
            self.assertTrue(result.endswith("/tmp/app/images/photo.jpg"))

    def test_get_client_ip_validates_header_value(self):
        """Fallback to remote_addr when forwarded value is invalid."""
        with app.test_request_context(
            "/",
            headers={"X-Forwarded-For": "not-an-ip"},
            environ_base={"REMOTE_ADDR": "10.0.0.7"},
        ):
            self.assertEqual(get_client_ip(), "10.0.0.7")

    def test_get_client_ip_ignores_forwarded_for(self):
        """X-Forwarded-For is never believed: any client can send it (F-23, Step 5.2)."""
        with app.test_request_context(
            "/",
            headers={"X-Forwarded-For": "203.0.113.8, 10.0.0.1"},
            environ_base={"REMOTE_ADDR": "10.0.0.7"},
        ):
            self.assertEqual(get_client_ip(), "10.0.0.7")

    def test_get_client_ip_takes_cloudflares_header_from_the_tunnel(self):
        """The tunnel connects from loopback; Cloudflare's edge sets CF-Connecting-IP."""
        with app.test_request_context(
            "/",
            headers={"CF-Connecting-IP": "203.0.113.8"},
            environ_base={"REMOTE_ADDR": "127.0.0.1"},
        ):
            self.assertEqual(get_client_ip(), "203.0.113.8")

    def test_safe_redirect_rejects_protocol_relative(self):
        """Prevent open redirects via protocol-relative targets."""
        self.assertFalse(is_safe_redirect_url("//evil.example"))
        self.assertTrue(is_safe_redirect_url("/dashboard"))


if __name__ == "__main__":
    unittest.main()
