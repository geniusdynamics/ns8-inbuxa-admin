import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "imageroot" / "pypkg"))

import inbuxa_admin_conf as conf
from inbuxa_admin_jmap import Client, CORE, INBUXA, JmapError, NoRedirect


class SettingsTests(unittest.TestCase):
    def test_replica_uses_distinct_backend_and_shared_https_origin(self):
        defaults = conf.settings({})
        request = {
            "replica": True, "host": "backend.example.org", "server_mode": "manual",
            "server_url": "https://mail.example.org", "admin_url": "https://admin.example.org",
        }
        self.assertFalse(defaults["replica"])
        self.assertEqual(conf.validate(request, defaults, {})["admin_url"], request["admin_url"])
        for changes, code in (
            ({"admin_url": ""}, "invalid_origin"),
            ({"admin_url": "http://admin.example.org"}, "admin_requires_https"),
            ({"admin_url": "https://backend.example.org"}, "replica_needs_distinct_host"),
            ({"pairing_mode": "api_key"}, "replica_read_only"),
            ({"pairing_mode": "bootstrap"}, "replica_read_only"),
        ):
            with self.subTest(changes=changes), self.assertRaisesRegex(conf.ConfigError, code):
                conf.validate({**request, **changes}, defaults, {})

    def test_origin_is_canonical_and_can_be_rendered_verbatim(self):
        self.assertEqual(conf.origin("https://Mail.example.org:443/"), "https://mail.example.org")
        self.assertEqual(conf.origin("http://[2001:db8::1]:8080"), "http://[2001:db8::1]:8080")

    def test_reject_non_origin_and_nginx_injection_characters(self):
        for value in (
            "https://mail.example.org/path", "https://mail.example.org/?secret=value",
            "https://user:pass@mail.example.org", "https://mail.example.org#x",
            "https://mail.example.org:65536", "https://mail.example.org:0",
            "https://mail.example.org\n", "https://mail.example.org;default-src", "file:///etc/passwd",
        ):
            with self.subTest(value=value), self.assertRaises(conf.ConfigError):
                conf.origin(value)

    def test_use_discovered_origin_over_client_supplied_url(self):
        uuid = "82f14443-a7f8-4391-9a79-11af7472957b"
        config = conf.validate(
            {"host": "admin.example.org", "mail_server": uuid, "server_url": "https://other.example.org"},
            conf.settings({}), {uuid: {"url": "https://mail.example.org"}},
        )
        self.assertEqual(config["server_url"], "https://mail.example.org")
        self.assertEqual(config["admin_url"], "https://admin.example.org")
        self.assertEqual(config, conf.settings(conf.environment(config)))

    def test_reject_mixed_content_and_mismatched_console_origin(self):
        defaults = conf.settings({})
        request = {"host": "admin.example.org", "server_mode": "manual", "server_url": "http://mail.example.org"}
        with self.assertRaisesRegex(conf.ConfigError, "mixed_content"):
            conf.validate(request, defaults, {})
        with self.assertRaisesRegex(conf.ConfigError, "admin_host_mismatch"):
            conf.validate({**request, "admin_url": "https://other.example.org"}, defaults, {})

    def test_api_base_url_alias(self):
        defaults = conf.settings({})
        request = {
            "host": "admin.example.org", "server_mode": "manual", "api_base_url": "https://mail.example.org",
        }
        self.assertEqual(conf.validate(request, defaults, {})["mail_server"], "")
        with self.assertRaisesRegex(conf.ConfigError, "conflicting_server_urls"):
            conf.validate({**request, "server_url": "https://other.example.org"}, defaults, {})

    def test_credential_files_are_private_and_scoped_to_origin(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"AGENT_STATE_DIR": directory}):
            conf.write_private("api_key", "https://mail.example.org\nfixture-only")
            self.assertEqual((conf.state() / "api_key").stat().st_mode & 0o777, 0o600)
            self.assertEqual(conf.credential("api_key", "https://other.example.org"), "")
            self.assertEqual(conf.credential("api_key", "https://mail.example.org"), "fixture-only")
        with self.assertRaises(conf.ConfigError):
            conf.validate_credential("recovery_admin", "missing-colon")
        with self.assertRaises(conf.ConfigError):
            conf.validate_credential("api_key", "a\nb")


class PairingTests(unittest.TestCase):
    def setUp(self):
        self.client = Client("https://mail.example.org", api_key="fixture-only")

    def test_credentials_never_travel_over_http_or_follow_redirects(self):
        with self.assertRaisesRegex(JmapError, "credentials_require_https"):
            Client("http://mail.example.org", api_key="fixture-only")
        self.assertIsNone(NoRedirect().redirect_request(None, None, 302, "", {}, "https://other.example.org"))

    def test_validate_capability_before_registering(self):
        with patch.object(self.client, "request", return_value={"capabilities": {CORE: {}}}):
            self.client.session(require_inbuxa=False)
            with self.assertRaisesRegex(JmapError, "not_inbuxa"):
                self.client.register("https://admin.example.org")

    def test_register_uses_account_and_only_updates_admin_origin(self):
        account = {"capabilities": {INBUXA: {}}, "primaryAccounts": {INBUXA: "a1"}}
        replies = [
            account, {"methodResponses": [["inbuxa:FrontEnds/get", {"list": [{"adminUrl": None}]}, "0"]]},
            {"methodResponses": [["inbuxa:FrontEnds/set", {"updated": {"singleton": None}}, "0"]]},
        ]
        with patch.object(self.client, "request", side_effect=replies) as request:
            self.client.register("https://admin.example.org")
        call = request.call_args.kwargs["body"]["methodCalls"][0]
        self.assertEqual(call, ["inbuxa:FrontEnds/set", {
            "accountId": "a1", "update": {"singleton": {"adminUrl": "https://admin.example.org"}},
        }, "0"])

    def test_existing_console_requires_explicit_replacement(self):
        with patch.object(self.client, "account", return_value="a1"), patch.object(
            self.client, "call", return_value={"list": [{"adminUrl": "https://old.example.org"}]},
        ) as call:
            with self.assertRaisesRegex(conf.ConfigError, "existing_admin_url"):
                self.client.register("https://admin.example.org")
            self.assertEqual(call.call_count, 1)

    def test_server_managed_origin_is_never_overwritten(self):
        with patch.object(self.client, "account", return_value="a1"), patch.object(
            self.client, "call", return_value={"list": [{"environmentAdminUrl": "https://admin.example.org/"}]},
        ) as call:
            self.client.register("https://admin.example.org")
            with self.assertRaisesRegex(conf.ConfigError, "managed_admin_url"):
                self.client.register("https://other.example.org", replace=True)
            self.assertEqual([args.args[0] for args in call.call_args_list], ["inbuxa:FrontEnds/get"] * 2)

    def test_remote_errors_are_redacted(self):
        with patch.object(self.client, "request", return_value={
            "methodResponses": [["x:ApiKey/set", {"notCreated": {"key": {"description": "fixture-only"}}}, "0"]],
        }):
            with self.assertRaises(JmapError) as result:
                self.client.temporary_key()
        self.assertNotIn("fixture-only", json.dumps(result.exception.args))

    def test_cors_requires_the_exact_console_origin(self):
        with patch.object(self.client, "request", return_value={"Access-Control-Allow-Origin": "*"}):
            with self.assertRaisesRegex(JmapError, "cors_not_allowed"):
                self.client.verify_cors("https://admin.example.org")

    def test_bootstrap_detection_only_accepts_the_registry_method(self):
        with patch.object(self.client, "request", return_value={
            "methodResponses": [["x:Bootstrap/get", {"list": [{"id": "singleton"}]}, "0"]],
        }):
            self.assertTrue(self.client.bootstrap_pending())
        with patch.object(self.client, "request", return_value={
            "methodResponses": [["error", {"type": "unknownMethod"}, "0"]],
        }):
            self.assertFalse(self.client.bootstrap_pending())
        with patch.object(self.client, "request", return_value={
            "methodResponses": [["x:Bootstrap/get", {"list": [], "notFound": ["singleton"]}, "0"]],
        }):
            self.assertFalse(self.client.bootstrap_pending())
